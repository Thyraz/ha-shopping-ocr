"""Exercise an installed bundle and its upgrade in isolated Core processes."""

import asyncio
import json
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.components.lovelace import LOVELACE_DATA
from homeassistant.components.marketplace.repositories.base import _check_archive_size
from homeassistant.components.marketplace.repositories.integration import (
    _check_loadable_manifest,
)
from homeassistant.components.marketplace.utils.validate import (
    REPOSITORY_MANIFEST_VALUES,
)
from homeassistant.components.todo.const import DATA_COMPONENT
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import callback
from homeassistant.helpers import chat_session

from custom_components.shopping_ocr import CARD, CARD_PATH, DOMAIN

from .demo import _local_only, demo
from .instance import SyntheticTask

COMPONENT = Path("custom_components") / DOMAIN
PREVIOUS = "0.0.1"


def run():
    """Install the actual release archive in a temporary configuration."""
    browser = Path("frontend/tests/dashboard.mjs").resolve()
    bundle = COMPONENT / "www" / CARD
    marketplace = json.loads(Path("hacs.json").read_text())
    for key, value in marketplace.items():
        REPOSITORY_MANIFEST_VALUES[key](value)
    assert marketplace["zip_release"] is True
    package = Path("dist") / marketplace["filename"]
    password = secrets.token_urlsafe(24)
    with TemporaryDirectory(prefix="shopping-ocr-install-") as directory:
        root = Path(directory)
        (root / "tests").mkdir()
        for name in ("__init__.py", "e2e.py", "instance.py", "demo.py"):
            shutil.copyfile(Path("tests") / name, root / "tests" / name)
        shutil.copytree("tests/fixtures", root / "tests/fixtures")
        for stage in ("install", "upgrade"):
            with ZipFile(package) as archive:
                _check_archive_size(archive)
                assert archive.testzip() is None
                assert archive.read(f"www/{CARD}") == bundle.read_bytes()
                assert (
                    archive.read("manifest.json")
                    == (COMPONENT / "manifest.json").read_bytes()
                )
                archive.extractall(root / COMPONENT)
            _check_loadable_manifest(root / COMPONENT, DOMAIN)
            if stage == "install":
                # Mark a synthetic predecessor so the browser can detect a stale build.
                manifest = root / COMPONENT / "manifest.json"
                data = json.loads(manifest.read_text())
                data["version"] = PREVIOUS
                manifest.write_text(json.dumps(data))
                with (root / bundle).open("a") as out:
                    out.write("\nwindow.previousShoppingBuild = true;\n")
            subprocess.run(
                [sys.executable, "-m", "tests.e2e", stage, str(browser)],
                cwd=root,
                input=password + "\n",
                text=True,
                check=True,
                timeout=180,
            )


async def exercise(stage, browser, password):
    root = Path.cwd()
    if not root.name.startswith("shopping-ocr-install-") or stage not in (
        "install",
        "upgrade",
    ):
        raise RuntimeError("Run python -m tests.e2e without arguments")
    version = json.loads((COMPONENT / "manifest.json").read_text())["version"]
    expected = f"{CARD_PATH}?v={version}"
    sys.addaudithook(_local_only)

    async def visit(mode):
        child = await asyncio.create_subprocess_exec(
            "node", browser, mode, version, stdin=asyncio.subprocess.PIPE
        )
        try:
            async with asyncio.timeout(120):
                await child.communicate((password + "\n").encode())
            assert child.returncode == 0, f"Browser check failed during {mode}"
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()

    installed = stage == "install"
    async with demo(root, password, card=installed) as hass:
        (entry,) = hass.config_entries.async_loaded_entries(DOMAIN)

        def modules():
            return [
                url
                for url in hass.data[DATA_EXTRA_MODULE_URL].urls
                if url.startswith(CARD_PATH)
            ]

        assert modules() == [expected]
        if not installed:
            assert version != PREVIOUS
            assert await hass.config_entries.async_reload(entry.entry_id)
            assert modules() == [expected]
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, "send_items": False}
            )

        calls = []
        users = {u.name: u for u in await hass.auth.async_get_users()}
        shopper = users["Shopper A" if installed else "Shopper B"]
        assert not shopper.is_admin

        @callback
        def observe(event):
            if event.data["domain"] == "todo":
                calls.append((event.data["service"], event.context.user_id))

        generate = SyntheticTask._async_generate_data
        requests = []

        async def slow_task(self, task, chat_log):
            requests.append(
                (
                    chat_session.current_session.get().user_id,
                    "Candidate JSON\n" in task.instructions,
                )
            )
            # The first scan is cancelled once the browser observes AI activity.
            await asyncio.sleep(3 if len(requests) == 1 else 0.3)
            return await generate(self, task, chat_log)

        unsubscribe = hass.bus.async_listen(EVENT_CALL_SERVICE, observe)
        with patch.object(SyntheticTask, "_async_generate_data", slow_task):
            await visit(stage)
        unsubscribe()
        assert requests == [(shopper.id, installed)] * 3
        assert all(user_id == shopper.id for _, user_id in calls)
        services = [service for service, _ in calls]
        assert services.count("get_items") == (len(requests) if installed else 0)
        assert [s for s in services if s != "get_items"] == [
            "update_item" if installed else "add_item",
            "add_item",
            "add_item",
            "add_item",
            "add_item",
        ]
        items = (
            hass.data[DATA_COMPONENT]
            .get_entity("todo.practice")
            .bring_list.content.items
        )
        milk = [item.specification for item in items.purchase if item.itemId == "Milch"]
        assert milk == (["3 Lactose"] if installed else ["2 Lactose", "3 Lactose"])
        assert len(items.purchase) == (5 if installed else 6)
        assert not entry.runtime_data.drafts._drafts, "Dismissed draft retained"
        if not installed:
            await hass.config_entries.async_remove(entry.entry_id)
            assert not modules()
            assert not hass.config_entries.async_entries(DOMAIN)
            assert not any(
                CARD_PATH in item["url"]
                for item in hass.data[LOVELACE_DATA].resources.async_items()
            )
            await visit("removed")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        run()
    else:
        asyncio.run(exercise(*sys.argv[1:], input()))
