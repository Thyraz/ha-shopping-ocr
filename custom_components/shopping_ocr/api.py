"""Authenticated photo upload and owner-only draft access."""

import asyncio
from http import HTTPStatus
from io import BytesIO
from time import time
from typing import TYPE_CHECKING

from aiohttp import web
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import ai_task
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.core import Context, valid_entity_id
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import entity_registry as er
from PIL import Image

from .candidates import async_read_candidates, public_candidates
from .const import CONF_LOG_FIELDS_UNTIL, DOMAIN
from .drafts import Draft, DraftConflict
from .importer import async_import
from .media_source import JPEG, async_get_media_source
from .recognition import (
    InvalidResponse,
    Recognition,
    instructions,
    response_structure,
    validate_response,
)
from .review import InvalidReview

if TYPE_CHECKING:
    from . import ShoppingOCR

MAX_BYTES = 5 * 1024 * 1024
MAX_SIDE = 4096
MAX_PIXELS = 12_000_000
SCAN_TIMEOUT = 90
NO_STORE = {"Cache-Control": "no-store"}


def _runtime(request: web.Request) -> ShoppingOCR:
    entries = request.app[KEY_HASS].config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise web.HTTPServiceUnavailable(headers=NO_STORE)
    return entries[0].runtime_data


def _validate_jpeg(body: BytesIO) -> bytes:
    """Decode off the event loop, checking dimensions before allocating pixels."""
    data = body.getvalue()
    if not data.endswith(b"\xff\xd9"):
        raise web.HTTPBadRequest(text="Invalid JPEG")
    try:
        with Image.open(body, formats=["JPEG"]) as image:
            if max(image.size) > MAX_SIDE or image.width * image.height > MAX_PIXELS:
                raise web.HTTPRequestEntityTooLarge(
                    max_size=MAX_PIXELS,
                    actual_size=image.width * image.height,
                    text="Image dimensions exceed the limit",
                )
            image.load()
    except Image.DecompressionBombError:
        raise web.HTTPRequestEntityTooLarge(
            max_size=MAX_PIXELS, actual_size=0, text="Image dimensions exceed the limit"
        ) from None
    except OSError, ValueError, SyntaxError:
        raise web.HTTPBadRequest(text="Invalid JPEG") from None
    return data


async def _read_photo(request: web.Request) -> bytes:
    if (
        request.content_type != JPEG
        or request.headers.get("Content-Encoding", "identity") != "identity"
    ):
        raise web.HTTPUnsupportedMediaType()
    if request.content_length and request.content_length > MAX_BYTES:
        raise web.HTTPRequestEntityTooLarge(
            max_size=MAX_BYTES, actual_size=request.content_length
        )
    body = BytesIO()
    async for chunk in request.content.iter_chunked(64 * 1024):
        size = body.tell() + len(chunk)
        if size > MAX_BYTES:
            raise web.HTTPRequestEntityTooLarge(max_size=MAX_BYTES, actual_size=size)
        body.write(chunk)
    return await request.app[KEY_HASS].async_add_executor_job(_validate_jpeg, body)


async def _analyze(
    request: web.Request, runtime: ShoppingOCR, context: Context, entity_id: str
) -> Recognition:
    task_id = await runtime.async_check_access(context, entity_id)
    matching = runtime.send_items
    log_until = runtime.entry.options.get(CONF_LOG_FIELDS_UNTIL, 0)
    # A card may have been open while the household changed its sharing options.
    if (
        request.query.get("task_id", task_id) != task_id
        or request.query.get("send_items", str(matching).lower())
        != str(matching).lower()
    ):
        raise web.HTTPConflict(headers=NO_STORE)
    photo = await _read_photo(request)

    async def check_settings() -> None:
        # Changes during the upload or list read must not redirect a scan or
        # disclose list data that the user opted out of sharing.
        if (
            await runtime.async_check_access(context, entity_id) != task_id
            or runtime.send_items != matching
        ):
            raise web.HTTPServiceUnavailable()

    await check_settings()
    candidates = None
    if matching:
        candidates = await async_read_candidates(runtime.hass, context, entity_id)
        await check_settings()
    source = await async_get_media_source(runtime.hass)
    media_id = source.offer(photo)
    del photo
    try:
        result = await ai_task.async_generate_data(
            runtime.hass,
            task_name=DOMAIN,
            entity_id=task_id,
            instructions=instructions(runtime.prompt, candidates),
            structure=response_structure(candidates),
            attachments=[{"media_content_id": media_id, "media_content_type": JPEG}],
            context=context,
        )
    except Unauthorized, TimeoutError:
        raise
    except Exception:
        # Provider exceptions may contain the request or parts of the response.
        raise web.HTTPBadGateway(text="Analysis failed") from None
    finally:
        source.discard()
    data = getattr(result, "data", None)
    try:
        return validate_response(data, candidates)
    except InvalidResponse as err:
        # A settings change cannot opt in an in-flight scan or override expiry.
        current = runtime.entry.options.get(CONF_LOG_FIELDS_UNTIL, 0)
        err.log(data, candidates, include_fields=min(log_until, current) > time())
        raise


def _preview(draft: Draft, status: HTTPStatus = HTTPStatus.OK) -> web.Response:
    candidates = draft.recognition.candidates
    return HomeAssistantView.json(
        {
            "scan_id": draft.scan_id,
            "revision": draft.revision,
            "entity_id": draft.entity_id,
            "lines": draft.recognition.lines,
            **({"import": draft.batch.public()} if draft.batch else {}),
            "candidates": public_candidates(candidates)
            if candidates is not None
            else None,
        },
        status,
        headers=NO_STORE,
    )


class CardSettingsView(HomeAssistantView):
    """Expose the current sharing choice and permitted entities, without list contents."""

    url = f"/api/{DOMAIN}/config"
    name = "api:shopping_ocr:config"

    async def get(self, request: web.Request) -> web.Response:
        runtime = _runtime(request)
        hass = runtime.hass
        user = await hass.auth.async_get_user(self.context(request).user_id)
        if not user or not user.is_active:
            raise web.HTTPForbidden(headers=NO_STORE)
        permitted = user.permissions.check_entity
        task_id = runtime.task_id
        if not permitted(task_id, POLICY_READ) or not permitted(
            task_id, POLICY_CONTROL
        ):
            raise web.HTTPForbidden(headers=NO_STORE)
        registry = er.async_get(hass)
        lists = sorted(
            entity_id
            for entity_id in hass.states.async_entity_ids("todo")
            if (entry := registry.async_get(entity_id))
            and entry.platform == "bring"
            and permitted(entity_id, POLICY_READ)
            and permitted(entity_id, POLICY_CONTROL)
        )
        return self.json(
            {"lists": lists, "task_id": task_id, "send_items": runtime.send_items},
            headers=NO_STORE,
        )


class ScanView(HomeAssistantView):
    """Run one scan under the request's HA identity."""

    url = f"/api/{DOMAIN}/scans"
    name = "api:shopping_ocr:scans"

    async def post(self, request: web.Request) -> web.Response:
        runtime = _runtime(request)
        context = self.context(request)
        entity_id = request.query.get("entity_id", "")
        if not valid_entity_id(entity_id) or not entity_id.startswith("todo."):
            raise web.HTTPBadRequest(text="Invalid destination")
        try:
            async with asyncio.timeout(SCAN_TIMEOUT) as deadline:
                recognition = await runtime.entry.async_create_background_task(
                    runtime.hass,
                    _analyze(request, runtime, context, entity_id),
                    "Shopping OCR scan",
                )
                await runtime.async_check_access(context, entity_id)
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            # Entry unload cancelled the child while the HTTP client is connected.
            raise web.HTTPServiceUnavailable() from None
        except Unauthorized:
            raise web.HTTPForbidden() from None
        except InvalidResponse:
            return self.json(
                {"error": "invalid_response"}, HTTPStatus.BAD_GATEWAY, headers=NO_STORE
            )
        except HomeAssistantError:
            raise web.HTTPServiceUnavailable() from None
        except TimeoutError:
            raise web.HTTPGatewayTimeout() from None
        if deadline.expired():
            raise web.HTTPGatewayTimeout()
        # A provider may swallow cancellation and return a late result.
        if asyncio.current_task().cancelling():
            raise asyncio.CancelledError
        if _runtime(request) is not runtime:
            raise web.HTTPServiceUnavailable()
        if not recognition.lines:
            return self.json(
                {"error": "no_products"},
                HTTPStatus.UNPROCESSABLE_ENTITY,
                headers=NO_STORE,
            )
        return _preview(
            runtime.drafts.create(context.user_id, entity_id, recognition),
            HTTPStatus.CREATED,
        )


async def _owned_draft(runtime: ShoppingOCR, context: Context, scan_id: str) -> Draft:
    draft = runtime.drafts.lookup(scan_id, context.user_id)
    if draft is None:
        raise web.HTTPNotFound(headers=NO_STORE)
    try:
        await runtime.async_check_access(context, draft.entity_id)
    except Unauthorized:
        raise web.HTTPForbidden(headers=NO_STORE) from None
    except HomeAssistantError:
        raise web.HTTPServiceUnavailable(headers=NO_STORE) from None
    if runtime.drafts.lookup(scan_id, context.user_id) is not draft:
        raise web.HTTPNotFound(headers=NO_STORE)
    return draft


class DraftView(HomeAssistantView):
    """A missing draft and another user's draft are indistinguishable."""

    url = f"/api/{DOMAIN}/scans/{{scan_id}}"
    name = "api:shopping_ocr:draft"

    async def get(self, request: web.Request, scan_id: str) -> web.Response:
        draft = await _owned_draft(_runtime(request), self.context(request), scan_id)
        return _preview(draft)

    async def delete(self, request: web.Request, scan_id: str) -> web.Response:
        drafts = _runtime(request).drafts
        draft = drafts.lookup(scan_id, self.context(request).user_id)
        if draft is None:
            raise web.HTTPNotFound(headers=NO_STORE)
        if draft.batch and draft.batch.running:
            raise web.HTTPConflict(headers=NO_STORE)
        drafts.discard(scan_id)
        return web.Response(status=HTTPStatus.NO_CONTENT, headers=NO_STORE)


class ImportView(HomeAssistantView):
    """Accept an explicit review or a targeted retry for a claimed draft."""

    url = f"/api/{DOMAIN}/scans/{{scan_id}}/{{operation:apply|retry}}"
    name = "api:shopping_ocr:import"
    max_body_size = 1024 * 1024

    async def post(
        self, request: web.Request, scan_id: str, operation: str
    ) -> web.Response:
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType(headers=NO_STORE)
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest(headers=NO_STORE) from None
        runtime = _runtime(request)
        context = self.context(request)
        draft = await _owned_draft(runtime, context, scan_id)
        try:
            indices = draft.claim(body, retry=operation == "retry")
        except DraftConflict:
            raise web.HTTPConflict(headers=NO_STORE) from None
        except InvalidReview:
            raise web.HTTPBadRequest(headers=NO_STORE) from None
        # An approved import belongs to the entry. A lost HTTP response must
        # not cancel it or cause a second submission to repeat any row.
        task = runtime.entry.async_create_background_task(
            runtime.hass,
            async_import(runtime, context, draft, indices),
            "Shopping OCR import",
        )
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            raise web.HTTPServiceUnavailable(headers=NO_STORE) from None
        return _preview(await _owned_draft(runtime, context, scan_id))
