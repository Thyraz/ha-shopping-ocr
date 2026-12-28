"""One-shot JPEG handoff to the HA AI Task attachment resolver."""

import asyncio
import secrets

from homeassistant.components import media_source
from homeassistant.components.media_player import MediaClass, MediaType
from homeassistant.core import HomeAssistant
from homeassistant.helpers.singleton import singleton
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

JPEG = "image/jpeg"


class PhotoSource(media_source.MediaSource):
    """Only the coroutine running the authenticated scan may claim its image."""

    name = "Shopping OCR"

    def __init__(self) -> None:
        super().__init__(DOMAIN)
        self._pending: dict[asyncio.Task, tuple[str, bytes]] = {}

    def offer(self, photo: bytes) -> str:
        task = asyncio.current_task()
        if task is None:
            raise RuntimeError("Photo handoff requires an active scan")
        identifier = secrets.token_urlsafe(24)
        self._pending[task] = (identifier, photo)
        return media_source.generate_media_source_id(DOMAIN, identifier)

    def discard(self) -> None:
        self._pending.pop(asyncio.current_task(), None)

    async def async_get_media_image(
        self, item: media_source.MediaSourceItem
    ) -> media_source.MediaImage:
        # Core passes no user identity here. A copied URL, even in a child
        # task that inherited the request context, confers no access.
        pending = self._pending.get(asyncio.current_task())
        if pending is None or pending[0] != item.identifier:
            raise media_source.Unresolvable("Photo unavailable")
        self.discard()
        return media_source.MediaImage(content=pending[1], mime_type=JPEG)

    async def async_resolve_media(
        self, item: media_source.MediaSourceItem
    ) -> media_source.PlayMedia:
        raise media_source.Unresolvable("Photo unavailable")

    async def async_browse_media(
        self, item: media_source.MediaSourceItem
    ) -> media_source.BrowseMediaSource:
        return media_source.BrowseMediaSource(
            domain=DOMAIN,
            identifier=None,
            media_class=MediaClass.APP,
            media_content_type=MediaType.APP,
            title=self.name,
            can_play=False,
            can_expand=False,
            children=[],
        )


@singleton(HassKey("shopping_ocr_media"), async_=True)
async def async_get_media_source(hass: HomeAssistant) -> PhotoSource:
    """Share the same resolver with Core's lazy media platform loader."""
    return PhotoSource()
