"""Distinguish temporary AI inputs, HA service events and persisted state."""

import asyncio
import logging
import sqlite3
from base64 import b64encode
from contextlib import closing
from importlib.util import find_spec

import pytest
from homeassistant.components import ai_task
from homeassistant.components.todo.const import DATA_COMPONENT
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import callback

from custom_components.shopping_ocr import const

from .instance import SyntheticTask, configure, instance
from .photos import LIST, authenticated_shoppers, clean_core_files, jpeg

pytestmark = pytest.mark.allow_hosts(["127.0.0.1"])


async def test_scan_payload_lifetime(config_dir, monkeypatch, caplog):
    """Trace distinct synthetic markers without logging any request or response."""
    prompt = "InstructionsMarker752"
    candidate = "CandidateMarker623"
    reading = "UneditedMarker811"
    approved = "ReviewedMarker901"
    description = "SpecificationMarker186"
    photo = jpeg(42, (57, 32))
    markers = [prompt, candidate, reading, b64encode(photo).decode()]
    files = []
    writes = []

    @callback
    def observe(event):
        if event.data["domain"] == "todo" and event.data["service"] == "add_item":
            writes.append(event.data["service_data"]["item"])

    async def generate(self, task, chat_log):
        files.append(task.attachments[0].path)
        assert prompt in task.instructions and candidate in task.instructions
        assert task.instructions in chat_log.content[-1].content
        assert await asyncio.to_thread(files[-1].read_bytes) == photo
        if len(files) == 1:
            raise ValueError(reading)
        line = dict(
            raw=reading,
            name=reading,
            specification="",
            match="new",
            ref="NONE",
            uncertain=False,
            crossed_out=False,
        )
        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id, data={"lines": [line]}
        )

    # An explicitly saved prompt belongs in the config entry. Mark the bundled
    # default instead, so any stored copy would be unexpected.
    monkeypatch.setattr(const, "DEFAULT_PROMPT", prompt)
    monkeypatch.setattr(SyntheticTask, "_async_generate_data", generate)
    caplog.set_level(logging.DEBUG, logger="custom_components.shopping_ocr")
    async with instance(config_dir, recorder=True) as hass:
        assert "recorder" in hass.config.components
        entry = await configure(hass)
        items = hass.data[DATA_COMPONENT].get_entity(LIST).bring_list.content.items
        items.purchase[0].itemId = candidate
        unsubscribe = hass.bus.async_listen(EVENT_CALL_SERVICE, observe)
        async with authenticated_shoppers(hass) as (shopper, _):
            failure = await shopper.upload(photo)
            assert failure.status == 502 and reading not in await failure.text()
            response = await shopper.upload(photo)
            assert response.status == 201
            draft = await response.json()
            markers.append(draft["scan_id"])
            assert draft["lines"][0]["raw"] == reading
            result = await shopper.submit(
                draft,
                rows=[
                    {"selected": True, "name": approved, "specification": description}
                ],
            )
            assert (await result.json())["import"]["state"] == "complete"
            assert (await shopper.delete(draft["scan_id"])).status == 204
            assert (
                entry.runtime_data.drafts.lookup(draft["scan_id"], shopper.user.id)
                is None
            )
        unsubscribe()
        assert writes == [approved]
        assert len(files) == 2
        await clean_core_files(hass, files)
        assert find_spec("custom_components.shopping_ocr.diagnostics") is None
        assert not any(
            state.domain == const.DOMAIN for state in hass.states.async_all()
        )
        assert not any(token in str((entry.data, entry.options)) for token in markers)

    tokens = [*markers, approved, description]
    assert not any(
        token in record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components.shopping_ocr")
        for token in tokens
    )
    assert not any(token in caplog.text for token in markers)

    # Inspect the closed recorder and storage files after HA has flushed writes.
    def inspect_storage():
        database = config_dir / "home-assistant_v2.db"
        assert database.stat().st_size > 0
        for path in config_dir.rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                forbidden = markers if path == database else tokens
                assert not any(token.encode() in data for token in forbidden)
                assert photo not in data
        # HA records the approved to-do action separately from the scan.
        with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as db:
            events = db.execute(
                """SELECT event_types.event_type FROM events
                   JOIN event_data USING (data_id) JOIN event_types USING (event_type_id)
                   WHERE instr(shared_data, ?) AND instr(shared_data, ?)""",
                (approved, description),
            )
            assert events.fetchall() == [(EVENT_CALL_SERVICE,)]

    await asyncio.to_thread(inspect_storage)
