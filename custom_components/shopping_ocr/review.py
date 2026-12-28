"""Translate the owner's choices into a fixed sequence of approved changes."""

from dataclasses import dataclass
from typing import Literal

import probatio
from homeassistant.components.todo import TodoItemStatus

from .recognition import MAX_NAME, MAX_TEXT, Line, Recognition

type Operation = Literal["add", "update", "reactivate", "existing", "exclude"]
type Outcome = Literal[
    "skipped", "pending", "writing", "succeeded", "observed", "failed", "uncertain"
]

_REVIEW = probatio.Schema(
    {
        probatio.Required("rows"): [
            {
                probatio.Required("selected"): bool,
                probatio.Optional("confirmed"): bool,
                probatio.Optional("name"): str,
                probatio.Optional("specification"): str,
                probatio.Optional("target_ref"): str,
            }
        ],
        probatio.Optional("manual"): [
            {
                probatio.Required("name"): str,
                probatio.Optional("specification"): str,
            }
        ],
    }
)


class InvalidReview(ValueError):
    """The submitted choices cannot be applied to this preview."""


@dataclass(slots=True)
class ImportRow:
    operation: Operation
    name: str
    specification: str
    uid: str | None = None
    target_ref: str = "NONE"
    status: Outcome = "pending"

    def public(self) -> dict:
        """Only the integration needs the Bring! UID."""
        return {
            "operation": self.operation,
            "name": self.name,
            "specification": self.specification,
            "target_ref": self.target_ref,
            "status": self.status,
        }


@dataclass(slots=True)
class Batch:
    rows: list[ImportRow]
    running: bool = False

    @property
    def retryable(self) -> list[int]:
        if self.running:
            return []
        return [
            i for i, row in enumerate(self.rows) if row.status in ("failed", "pending")
        ]

    def public(self) -> dict:
        state = "complete"
        if self.running:
            state = "running"
        elif self.retryable or any(row.status == "uncertain" for row in self.rows):
            state = "partial"
        done = [row for row in self.rows if row.status in ("succeeded", "observed")]
        return {
            "state": state,
            "rows": [row.public() for row in self.rows],
            "retryable": self.retryable,
            "counts": {
                "added": sum(row.operation in ("add", "reactivate") for row in done),
                "updated": sum(row.operation == "update" for row in done),
                "existing": sum(row.operation == "existing" for row in self.rows),
            },
        }


def _validate_text(name: str, specification: str) -> None:
    if not name.strip() or len(name) > MAX_NAME or len(specification) > MAX_TEXT:
        raise InvalidReview
    try:
        name.encode("utf-8")
        specification.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidReview from None


def _review_line(recognition: Recognition, line: Line, choice: dict) -> ImportRow:
    match = line["match"]
    if not choice["selected"]:
        if len(choice) != 1:
            raise InvalidReview
        operation = "existing" if match == "existing" else "exclude"
        return ImportRow(
            operation,
            line["name"],
            line["specification"],
            target_ref=line["ref"] if match == "existing" else "NONE",
            status="skipped",
        )

    if (line["uncertain"] or match == "ambiguous") and not choice.get("confirmed"):
        raise InvalidReview
    targets = (
        recognition.candidates.by_ref if recognition.candidates is not None else {}
    )
    if match == "ambiguous" and targets and "target_ref" not in choice:
        raise InvalidReview

    name = choice.get("name", line["name"])
    spec = choice.get("specification", line["specification"])
    _validate_text(name, spec)

    # A variant's AI reference is context only. A name edit breaks an old link.
    ref = "NONE"
    if name == line["name"] and match in ("existing", "quantity_change", "reactivate"):
        ref = line["ref"]
    ref = choice.get("target_ref", ref)
    if ref == "NONE":
        return ImportRow("add", name.strip(), spec)

    target = targets.get(ref)
    if not target or target.name != name:
        raise InvalidReview
    if target.status == TodoItemStatus.COMPLETED:
        return ImportRow(
            "reactivate", target.name, spec, uid=target.uid, target_ref=ref
        )
    if (
        match == "existing" and ref == line["ref"] and "specification" not in choice
    ) or spec == target.description:
        return ImportRow(
            "existing",
            target.name,
            target.description,
            target_ref=ref,
            status="skipped",
        )
    return ImportRow("update", target.name, spec, uid=target.uid, target_ref=ref)


def prepare_review(recognition: Recognition, choices: dict) -> Batch:
    """Validate all rows, including edits and manual additions, before any write."""
    try:
        data = _REVIEW(choices)
    except probatio.Invalid:
        raise InvalidReview from None
    if len(data["rows"]) != len(recognition.lines):
        raise InvalidReview
    rows = [
        _review_line(recognition, line, choice)
        for line, choice in zip(recognition.lines, data["rows"], strict=True)
    ]
    for item in data.get("manual", []):
        name, spec = item["name"], item.get("specification", "")
        _validate_text(name, spec)
        rows.append(ImportRow("add", name.strip(), spec))
    # A single approval cannot replace the same stored item twice.
    targets = [row.uid for row in rows if row.uid is not None]
    if len(set(targets)) != len(targets) or not any(
        row.status == "pending" for row in rows
    ):
        raise InvalidReview
    return Batch(rows)
