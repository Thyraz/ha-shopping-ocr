"""Apply a reviewed batch in order through Home Assistant's to-do actions."""

import asyncio
from typing import TYPE_CHECKING

from aiohttp import ClientResponseError
from homeassistant.components.todo import TodoItemStatus
from homeassistant.core import Context
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)

from .candidates import Candidates, async_read_candidates
from .drafts import Draft
from .review import ImportRow

if TYPE_CHECKING:
    from . import ShoppingOCR

ACTION_TIMEOUT = 30


async def _write(
    runtime: ShoppingOCR, context: Context, entity_id: str, row: ImportRow
) -> None:
    # Explicitly include an empty description to clear a recent item's old quantity.
    data = {"entity_id": entity_id, "description": row.specification}
    if row.operation == "add":
        service = "add_item"
        data["item"] = row.name
    else:
        assert row.uid is not None
        service = "update_item"
        data["item"] = row.uid
        if row.operation == "reactivate":
            data["status"] = "needs_action"
    await runtime.hass.services.async_call(
        "todo", service, data, blocking=True, context=context
    )


def _definite_failure(error: Exception) -> bool:
    """Bring! wraps transport failures. Only clear rejections are safe to retry."""
    if isinstance(error, (ServiceValidationError, Unauthorized)):
        return True
    cause = error
    while cause.__cause__ is not None:
        cause = cause.__cause__
    return (
        isinstance(cause, ClientResponseError)
        and 400 <= cause.status < 500
        and cause.status != 408
    )


def _observed(draft: Draft, row: ImportRow, current: Candidates) -> bool:
    """Check only the exact desired postcondition of an unacknowledged write."""
    matches = [
        item
        for item in current.items
        if item.status == TodoItemStatus.NEEDS_ACTION
        and item.name == row.name
        and item.description == row.specification
    ]
    if row.uid is not None:
        return any(item.uid == row.uid for item in matches)

    # HA generates an ID for an addition and does not return it. Do not count
    # pre-existing items or an identical addition from an earlier row as proof.
    assert draft.recognition.candidates is not None and draft.batch is not None
    previous = {item.uid for item in draft.recognition.candidates.items}
    if any(
        other.operation == "add"
        and other.name == row.name
        and other.specification == row.specification
        and other.status in ("succeeded", "observed", "uncertain")
        for other in draft.batch.rows
        if other is not row
    ):
        return False
    return sum(item.uid not in previous for item in matches) == 1


async def _check_outcome(
    runtime: ShoppingOCR, context: Context, draft: Draft, row: ImportRow
) -> None:
    # Without a baseline there is no way to distinguish a new addition.
    if draft.recognition.candidates is None:
        return
    try:
        async with asyncio.timeout(ACTION_TIMEOUT):
            await runtime.async_check_access(context, draft.entity_id)
            current = await async_read_candidates(
                runtime.hass, context, draft.entity_id
            )
    except Exception:
        # A stale or unavailable list can never establish that a write failed.
        return
    if _observed(draft, row, current):
        row.status = "observed"


async def async_import(
    runtime: ShoppingOCR, context: Context, draft: Draft, indices: list[int]
) -> None:
    """Stop at the first interruption. Never repeat a write automatically."""
    batch = draft.batch
    assert batch is not None
    try:
        for index in indices:
            row = batch.rows[index]
            try:
                await runtime.async_check_access(context, draft.entity_id)
            except HomeAssistantError:
                row.status = "failed"
                return
            if runtime.drafts.lookup(draft.scan_id, context.user_id) is not draft:
                return
            row.status = "writing"
            try:
                async with asyncio.timeout(ACTION_TIMEOUT):
                    await _write(runtime, context, draft.entity_id, row)
            except asyncio.CancelledError:
                row.status = "uncertain"
                raise
            except Exception as error:
                if _definite_failure(error):
                    row.status = "failed"
                else:
                    row.status = "uncertain"
                    await _check_outcome(runtime, context, draft, row)
                return
            row.status = "succeeded"
    finally:
        batch.running = False
