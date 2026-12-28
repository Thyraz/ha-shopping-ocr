"""Read one Bring! snapshot and expose only scan-local references."""

from dataclasses import dataclass

from homeassistant.components.todo import TodoItemStatus
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, Unauthorized

from .const import DOMAIN


@dataclass(frozen=True, slots=True)
class Candidate:
    uid: str
    name: str
    description: str
    status: TodoItemStatus

    @property
    def key(self) -> tuple[str, str]:
        """Ignore whitespace differences only when comparing suggestions."""
        return " ".join(self.name.split()), " ".join(self.description.split())

    @property
    def priority(self) -> tuple[bool, bool]:
        """Prefer open items, then clean text. Keep the first UID on ties."""
        return (
            self.status == TodoItemStatus.NEEDS_ACTION,
            (self.name, self.description) == self.key,
        )


class Candidates:
    """Keep every UID for write recovery, but expose only distinct choices."""

    def __init__(self, items: list[Candidate]) -> None:
        self.items = items
        choices: dict[tuple[str, str], Candidate] = {}
        for item in items:
            key = item.key
            previous = choices.get(key)
            if previous is None or item.priority > previous.priority:
                choices[key] = item

        self.by_ref: dict[str, Candidate] = {}
        counters = {"O": 0, "R": 0}
        for item in choices.values():
            prefix = "O" if item.status == TodoItemStatus.NEEDS_ACTION else "R"
            counters[prefix] += 1
            self.by_ref[f"{prefix}{counters[prefix]}"] = item


def _snapshot(items: list) -> Candidates:
    """Validate every row, including duplicates, before sharing the list."""
    if not isinstance(items, list):
        raise ValueError
    result = []
    for row in items:
        uid, name = row["uid"], row["summary"]
        description = row.get("description")
        if description is None:
            description = ""
        if (
            not isinstance(uid, str)
            or not uid.strip()
            or not isinstance(name, str)
            or not name.strip()
            or not isinstance(description, str)
        ):
            raise ValueError
        name.encode("utf-8")
        description.encode("utf-8")
        status = TodoItemStatus(row["status"])
        result.append(Candidate(uid, name, description, status))
    return Candidates(result)


async def async_read_candidates(
    hass: HomeAssistant, context: Context, entity_id: str
) -> Candidates:
    """Fail the scan if the selected list cannot supply a complete snapshot."""
    try:
        result = await hass.services.async_call(
            "todo",
            "get_items",
            {"entity_id": entity_id, "status": ["needs_action", "completed"]},
            blocking=True,
            return_response=True,
            context=context,
        )
        return _snapshot(result[entity_id]["items"])
    except Unauthorized, TimeoutError:
        raise
    except HomeAssistantError, KeyError, TypeError, ValueError:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="list_unavailable"
        ) from None


def public_candidates(candidates: Candidates) -> dict[str, list[dict[str, str]]]:
    """Use the same safe projection for the AI task and the owner's review."""
    groups = {"open_items": [], "recent_items": []}
    for ref, item in candidates.by_ref.items():
        group = (
            "open_items"
            if item.status == TodoItemStatus.NEEDS_ACTION
            else "recent_items"
        )
        groups[group].append(
            {"ref": ref, "name": item.name, "description": item.description}
        )
    return groups
