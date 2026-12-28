"""Use the actual HTTP middleware, media resolver and AI Task with local doubles."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from homeassistant.components import ai_task, media_source
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.helpers import chat_session

from custom_components.shopping_ocr import api, drafts
from custom_components.shopping_ocr.media_source import async_get_media_source
from custom_components.shopping_ocr.recognition import Recognition

from .instance import SyntheticTask
from .photos import LIST, SCANS, clean_core_files, jpeg

pytestmark = pytest.mark.allow_hosts(["127.0.0.1"])

LINES = [
    {
        "raw": "Bread",
        "name": "Bread",
        "specification": "",
        "match": "new",
        "ref": "NONE",
        "uncertain": False,
        "crossed_out": False,
    }
]


async def test_upload_and_discard(hass, shoppers, monkeypatch):
    shopper, other = shoppers
    calls = []

    async def generate(self, task, chat_log):
        (attachment,) = task.attachments
        calls.append(
            (chat_session.current_session.get().user_id, self.entity_id, attachment)
        )
        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id, data={"lines": LINES}
        )

    monkeypatch.setattr(SyntheticTask, "_async_generate_data", generate)
    photo = jpeg()
    response = await shopper.upload(photo)
    assert response.status == 201, await response.text()
    assert response.headers["Cache-Control"] == "no-store"
    draft = await response.json()
    scan_id = draft["scan_id"]
    assert draft == {
        "scan_id": scan_id,
        "entity_id": LIST,
        "revision": 1,
        "lines": LINES,
        "candidates": {
            "open_items": [{"ref": "O1", "name": "Tea", "description": "2"}],
            "recent_items": [{"ref": "R1", "name": "Rice", "description": "1 kg"}],
        },
    }
    ((owner, entity, attachment),) = calls
    assert owner == shopper.user.id
    assert entity == "ai_task.practice_vision"
    assert attachment.mime_type == "image/jpeg"
    assert await hass.async_add_executor_job(attachment.path.read_bytes) == photo
    assert not (await async_get_media_source(hass))._pending
    with pytest.raises(media_source.Unresolvable):
        await media_source.async_get_media_image(hass, attachment.media_content_id)
    assert (await other.get(scan_id)).status == 404
    assert (await other.delete(scan_id)).status == 404
    assert await (await shopper.get(scan_id)).json() == draft
    assert (await shopper.delete(scan_id)).status == 204
    assert (await shopper.get(scan_id)).status == 404
    await clean_core_files(hass, [attachment.path])


async def test_concurrent_scans_are_private(hass, shoppers, monkeypatch):
    resolve = ai_task.async_generate_data
    ready = asyncio.Barrier(2)
    references = {}
    deliveries = {}

    async def before_resolution(hass, **kwargs):
        owner = kwargs["context"].user_id
        own = kwargs["attachments"][0]["media_content_id"]
        references[owner] = own
        await ready.wait()
        (foreign,) = [ref for user, ref in references.items() if user != owner]
        assert own != foreign
        with pytest.raises(media_source.Unresolvable):
            await media_source.async_get_media_image(hass, foreign)
        with pytest.raises(media_source.Unresolvable):
            await asyncio.create_task(media_source.async_get_media_image(hass, own))
        with pytest.raises(media_source.Unresolvable):
            await media_source.async_resolve_media(hass, own, None)
        assert not (await media_source.async_browse_media(hass, own)).children
        await ready.wait()
        return await resolve(hass, **kwargs)

    async def generate(self, task, chat_log):
        owner = chat_session.current_session.get().user_id
        (attachment,) = task.attachments
        with pytest.raises(media_source.Unresolvable):
            await media_source.async_get_media_image(hass, references[owner])
        deliveries[owner] = attachment.path
        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id, data={"lines": LINES}
        )

    monkeypatch.setattr(ai_task, "async_generate_data", before_resolution)
    monkeypatch.setattr(SyntheticTask, "_async_generate_data", generate)
    photos = [jpeg(0), jpeg(255)]
    async with asyncio.timeout(5):
        responses = await asyncio.gather(
            *(
                shopper.upload(photo)
                for shopper, photo in zip(shoppers, photos, strict=True)
            )
        )
    assert [r.status for r in responses] == [201, 201]
    assert len(set(deliveries.values())) == 2
    for i, shopper in enumerate(shoppers):
        path = deliveries[shopper.user.id]
        assert await hass.async_add_executor_job(path.read_bytes) == photos[i]
        scan_id = (await responses[i].json())["scan_id"]
        assert (await shoppers[1 - i].get(scan_id)).status == 404
        assert (await shoppers[1 - i].delete(scan_id)).status == 404
        assert (await shopper.get(scan_id)).status == 200
    assert not (await async_get_media_source(hass))._pending
    await clean_core_files(hass, deliveries.values())


@pytest.fixture
def no_ai(monkeypatch):
    task = AsyncMock()
    monkeypatch.setattr(ai_task, "async_generate_data", task)
    yield
    task.assert_not_awaited()


async def test_invalid_uploads_never_reach_ai(hass, shoppers, no_ai):
    shopper, _ = shoppers
    assert (await shopper.client.post(SCANS, data=jpeg())).status == 401
    assert (await shopper.upload(jpeg(), mime="image/png")).status == 415
    for data in (b"", b"invalid\xff\xd9", jpeg()[:-20], jpeg() + b"trailing"):
        assert (await shopper.upload(data)).status == 400
    for size in ((4097, 1), (3001, 4000)):
        assert (await shopper.upload(jpeg(size=size))).status == 413
    oversized = bytes(api.MAX_BYTES + 1)
    assert (await shopper.upload(oversized)).status == 413

    async def chunks():
        yield oversized[:-1]
        yield oversized[-1:]

    assert (await shopper.upload(chunks())).status == 413
    assert not (await async_get_media_source(hass))._pending


async def test_denied_uploads_never_reach_ai(hass, shoppers, no_ai):
    shopper, _ = shoppers
    assert (await shopper.upload(jpeg(), "invalid")).status == 400
    assert (await shopper.upload(jpeg(), "todo.missing")).status == 503
    hass.states.async_set("todo.other", "0")
    assert (await shopper.upload(jpeg(), "todo.other")).status == 503
    hass.states.async_set(LIST, STATE_UNAVAILABLE)
    assert (await shopper.upload(jpeg())).status == 503
    hass.states.async_set(LIST, "1")
    await hass.auth.async_update_user(shopper.user, group_ids=[])
    assert (await shopper.upload(jpeg())).status == 403
    hass.states.async_set("ai_task.practice_vision", STATE_UNAVAILABLE)
    assert (await shoppers[1].upload(jpeg())).status == 503


async def test_revoke_during_upload(hass, shoppers, monkeypatch, no_ai):
    shopper, _ = shoppers
    reader = api._read_photo

    async def revoke(request):
        body = await reader(request)
        await hass.auth.async_update_user(shopper.user, group_ids=[])
        return body

    monkeypatch.setattr(api, "_read_photo", revoke)
    assert (await shopper.upload(jpeg())).status == 403


@pytest.mark.parametrize("stage", ["resolver", "provider"])
@pytest.mark.parametrize(
    "outcome", ["error", "timeout", "disconnect", "late", "unload"]
)
async def test_failed_scan_cleanup(
    hass, entry, shoppers, monkeypatch, caplog, stage, outcome
):
    shopper, _ = shoppers
    source = await async_get_media_source(hass)
    runtime = entry.runtime_data
    entered, exited = asyncio.Event(), asyncio.Event()
    files = []
    calls = []

    async def interrupt(*args, **kwargs):
        calls.append(True)
        if stage == "provider":
            files.append(args[1].attachments[0].path)
        entered.set()
        try:
            if outcome == "error":
                raise RuntimeError("sensitive provider payload")
            await asyncio.Future()
        except asyncio.CancelledError:
            if outcome == "late":
                return ai_task.GenDataTaskResult(
                    conversation_id="late", data={"lines": LINES}
                )
            raise
        finally:
            exited.set()

    if stage == "resolver":
        monkeypatch.setattr(ai_task, "async_generate_data", interrupt)
    else:
        monkeypatch.setattr(SyntheticTask, "_async_generate_data", interrupt)
    if outcome == "timeout":
        monkeypatch.setattr(api, "SCAN_TIMEOUT", 0.3)

    async with asyncio.timeout(5):
        upload = asyncio.create_task(shopper.upload(jpeg()))
        await entered.wait()
        if outcome != "error":
            assert bool(source._pending) == (stage == "resolver")
        if outcome in ("disconnect", "late"):
            upload.cancel()
            with pytest.raises(asyncio.CancelledError):
                await upload
        else:
            if outcome == "unload":
                assert await hass.config_entries.async_unload(entry.entry_id)
            response = await upload
            assert (
                response.status
                == {"error": 502, "timeout": 504, "unload": 503}[outcome]
            )
            assert "sensitive provider payload" not in await response.text()
        await exited.wait()
        await asyncio.sleep(0)
    assert "sensitive provider payload" not in caplog.text
    assert calls == [True]
    assert not source._pending
    assert not runtime.drafts._drafts
    if stage == "provider":
        await clean_core_files(hass, files)


async def test_permission_loss_blocks_read_but_allows_discard(hass, entry, shoppers):
    shopper, _ = shoppers
    draft = entry.runtime_data.drafts.create(
        shopper.user.id, LIST, Recognition(None, LINES)
    )
    await hass.auth.async_update_user(shopper.user, group_ids=[])
    assert (await shopper.get(draft.scan_id)).status == 403
    assert (await shopper.delete(draft.scan_id)).status == 204
    assert draft.expiry.cancelled()


async def test_expiry_and_reload(hass, entry, shoppers, monkeypatch):
    shopper, _ = shoppers
    store = entry.runtime_data.drafts
    assert drafts.DRAFT_LIFETIME == 900
    monkeypatch.setattr(drafts, "DRAFT_LIFETIME", 0.01)
    short = store.create(shopper.user.id, LIST, Recognition(None, LINES))
    await asyncio.sleep(0.03)
    assert short.expiry.cancelled()
    assert (await shopper.get(short.scan_id)).status == 404
    monkeypatch.setattr(drafts, "DRAFT_LIFETIME", 900)
    draft = store.create(shopper.user.id, LIST, Recognition(None, LINES))
    assert (await shopper.get(draft.scan_id)).status == 200
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert draft.expiry.cancelled()
    assert not store._drafts
    assert (await shopper.get(draft.scan_id)).status == 503
    assert (await shopper.upload(jpeg())).status == 503
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert (await shopper.get(draft.scan_id)).status == 404
