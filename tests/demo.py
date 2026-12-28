"""Run the disposable test environment with the real local HA frontend."""

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from getpass import getpass
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import hass_frontend
from homeassistant.components import ai_task, brands
from homeassistant.components.http.config import async_get_and_load_store

from .instance import SyntheticTask, configure, instance

PORT = 18123


def _local_only(event, args):
    """Prevent outbound connections and reject a bind to any fallback address."""
    if event == "socket.connect" or (
        event == "socket.bind" and args[1] != ("127.0.0.1", PORT)
    ):
        raise PermissionError("The test instance only accepts local connections")


def demo_response():
    """Provide deterministic review cases for either list without reading a photo."""
    data = json.loads(
        (Path(__file__).parent / "fixtures/german-response.json").read_text()
    )

    async def generate(self, task, chat_log):
        lines = [{**line, "match": "new", "ref": "NONE"} for line in data["lines"]]
        lines[3].update(name="Karotten", match="ambiguous", uncertain=True)
        if "Candidate JSON\n" in task.instructions:
            snapshot = json.loads(task.instructions.rsplit("Candidate JSON\n", 1)[1])
            for item in snapshot["open_items"]:
                if item["name"] == "Milch":
                    lines[0].update(
                        ref=item["ref"],
                        match="existing"
                        if item["description"] == lines[0]["specification"]
                        else "quantity_change",
                    )
            for item in snapshot["recent_items"]:
                if item["name"] == "Möhren":
                    lines[3].update(ref=item["ref"])
        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id, data={"lines": lines}
        )

    return generate


@asynccontextmanager
async def demo(directory: Path, password: str, *, card=False):
    """Start an isolated HA frontend with disposable test users."""
    icon = (hass_frontend.where() / "static/icons/favicon-32x32.png").read_bytes()
    with (
        patch.object(brands._BrandsBaseView, "_fetch_and_cache", return_value=icon),
        patch.object(SyntheticTask, "_async_generate_data", demo_response()),
        patch("tempfile.tempdir", str(directory)),
    ):
        async with instance(directory, port=PORT) as hass:
            if "frontend" not in hass.config.components:
                raise RuntimeError("The local frontend failed to start")
            if card:
                await configure(hass)
            store = await async_get_and_load_store(hass)
            if store.revert_deadline:
                await store.async_promote_pending()
            provider = hass.auth.get_auth_providers("homeassistant")[0]
            for user in await hass.auth.async_get_users():
                if user.system_generated or user.credentials:
                    continue
                username = user.name.replace(" ", "").lower()
                await provider.async_add_auth(username, password)
                credentials = await provider.async_get_or_create_credentials(
                    {"username": username}
                )
                await hass.auth.async_link_user(user, credentials)
            yield hass


async def main(password: str, *, card=False):
    if not password:
        raise ValueError("A temporary password is required")
    sys.addaudithook(_local_only)
    with TemporaryDirectory(prefix="shopping-ocr-") as directory:
        async with demo(Path(directory), password, card=card):
            print(f"Demo ready at http://127.0.0.1:{PORT} (Ctrl+C to stop)", flush=True)
            await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        password = (
            getpass("Temporary demo password: ") if sys.stdin.isatty() else input()
        )
        asyncio.run(main(password, card="--card" in sys.argv))
    except KeyboardInterrupt:
        pass
