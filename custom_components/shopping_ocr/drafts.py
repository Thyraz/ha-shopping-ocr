"""Short-lived, user-owned review sessions."""

import asyncio
import secrets
from contextvars import Context
from dataclasses import dataclass

from homeassistant.core import HomeAssistant

from .recognition import Recognition
from .review import Batch, InvalidReview, prepare_review

DRAFT_LIFETIME = 15 * 60


class DraftConflict(ValueError):
    """The draft has changed or already has an approved import."""


@dataclass(slots=True)
class Draft:
    scan_id: str
    owner: str
    entity_id: str
    recognition: Recognition
    expiry: asyncio.TimerHandle
    revision: int = 1
    batch: Batch | None = None

    def claim(self, body: dict, *, retry: bool) -> list[int]:
        """Consume this revision synchronously before scheduling the first write."""
        if not isinstance(body, dict) or type(body.get("revision")) is not int:
            raise InvalidReview
        if body["revision"] != self.revision or body.get("entity_id") != self.entity_id:
            raise DraftConflict
        if retry:
            if not self.batch or self.batch.running:
                raise DraftConflict
            indices = body.get("indices")
            if (
                body.keys() != {"revision", "entity_id", "indices"}
                or not isinstance(indices, list)
                or not indices
                or any(type(i) is not int for i in indices)
                or len(set(indices)) != len(indices)
                or not set(indices).issubset(self.batch.retryable)
            ):
                raise InvalidReview
            indices = sorted(indices)
        else:
            if self.batch is not None:
                raise DraftConflict
            choices = {
                k: v for k, v in body.items() if k not in ("entity_id", "revision")
            }
            self.batch = prepare_review(self.recognition, choices)
            indices = self.batch.retryable
        self.revision += 1
        self.batch.running = True
        return indices


class Drafts:
    """Keep drafts in memory for the lifetime of a single config entry."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._loop = hass.loop
        self._drafts: dict[str, Draft] = {}

    def create(self, owner: str, entity_id: str, recognition: Recognition) -> Draft:
        scan_id = secrets.token_urlsafe(24)
        # Avoid retaining HA's HTTP request context for the entire review.
        expiry = self._loop.call_later(
            DRAFT_LIFETIME, self.discard, scan_id, context=Context()
        )
        draft = Draft(scan_id, owner, entity_id, recognition, expiry)
        self._drafts[scan_id] = draft
        return draft

    def lookup(self, scan_id: str, owner: str) -> Draft | None:
        draft = self._drafts.get(scan_id)
        if draft is None or draft.owner != owner:
            return None
        if self._loop.time() >= draft.expiry.when():
            self.discard(scan_id)
            return None
        return draft

    def discard(self, scan_id: str) -> None:
        if draft := self._drafts.pop(scan_id, None):
            draft.expiry.cancel()

    def clear(self) -> None:
        for draft in self._drafts.values():
            draft.expiry.cancel()
        self._drafts.clear()
