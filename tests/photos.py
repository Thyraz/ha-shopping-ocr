"""Synthetic scan requests and the local Core attachment lifecycle."""

import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from io import BytesIO

from aiohttp import test_utils
from homeassistant.helpers import chat_session
from homeassistant.util import dt as dt_util
from PIL import Image

SCANS = "/api/shopping_ocr/scans"
LIST = "todo.practice"


def jpeg(color=0, size=(32, 24)):
    photo = BytesIO()
    Image.new("L", size, color).save(photo, "JPEG")
    return photo.getvalue()


class Shopper:
    def __init__(self, client, user, token):
        self.client = client
        self.user = user
        self._auth = {"Authorization": f"Bearer {token}"}

    async def settings(self):
        return await self.client.get("/api/shopping_ocr/config", headers=self._auth)

    async def upload(self, data, destination=LIST, mime="image/jpeg", **disclosure):
        return await self.client.post(
            SCANS,
            params={"entity_id": destination, **disclosure},
            data=data,
            headers={**self._auth, "Content-Type": mime},
        )

    async def get(self, scan_id):
        return await self.client.get(f"{SCANS}/{scan_id}", headers=self._auth)

    async def delete(self, scan_id):
        return await self.client.delete(f"{SCANS}/{scan_id}", headers=self._auth)

    async def submit(self, preview, *, retry=False, **choices):
        operation = "retry" if retry else "apply"
        body = {
            "revision": preview["revision"],
            "entity_id": preview["entity_id"],
            **choices,
        }
        return await self.client.post(
            f"{SCANS}/{preview['scan_id']}/{operation}", json=body, headers=self._auth
        )


async def clean_core_files(hass, paths):
    """Run Core's actual cleanup with a simulated ten minutes of inactivity."""
    for path in paths:
        assert await hass.async_add_executor_job(path.is_file)
    cleanup = hass.data[chat_session.DATA_CHAT_SESSION_CLEANUP]
    cleanup._cleanup(dt_util.utcnow() + timedelta(minutes=10))
    async with asyncio.timeout(3):
        await hass.async_block_till_done(wait_background_tasks=True)
    for path in paths:
        assert not await hass.async_add_executor_job(path.exists)


@asynccontextmanager
async def authenticated_shoppers(hass):
    async with test_utils.TestClient(test_utils.TestServer(hass.http.app)) as client:
        users = {u.name: u for u in await hass.auth.async_get_users()}
        result = []
        for name in ("Shopper A", "Shopper B"):
            user = users[name]
            assert not user.is_admin
            refresh = await hass.auth.async_create_refresh_token(
                user, client_id="http://127.0.0.1/"
            )
            result.append(
                Shopper(client, user, hass.auth.async_create_access_token(refresh))
            )
        yield result
