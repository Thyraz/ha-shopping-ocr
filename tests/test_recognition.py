"""Contract examples and structural validation independent of any model."""

import probatio
import pytest
from homeassistant.components.todo import TodoItemStatus
from homeassistant.helpers import llm

from custom_components.shopping_ocr.candidates import Candidate, Candidates
from custom_components.shopping_ocr.const import DEFAULT_PROMPT
from custom_components.shopping_ocr.recognition import (
    MAX_NAME,
    MAX_TEXT,
    InvalidResponse,
    response_structure,
    validate_response,
)

OPEN = TodoItemStatus.NEEDS_ACTION
RECENT = TodoItemStatus.COMPLETED
SNAPSHOT = Candidates(
    [
        Candidate("open-id", "Milch", "2 Lactose", OPEN),
        Candidate("recent-id", "Milch", "1,5 %", RECENT),
    ]
)
BASE = {
    "raw": "3 Milch Lactose",
    "name": "Milch",
    "specification": "3 Lactose",
    "ref": "O1",
    "match": "quantity_change",
    "uncertain": False,
    "crossed_out": False,
}


@pytest.mark.parametrize(
    ("candidate", "handwriting", "name", "specification", "match"),
    [
        ("None", "Coca Cola Zero 6er", "Coca Cola Zero", "6er", "new"),
        ("None", "3x Milch 1,5 %", "Milch", "3x 1,5 %", "new"),
        (
            "Open Milch (2 Lactose)",
            "3 Milch Lactose",
            "Milch",
            "3 Lactose",
            "quantity_change",
        ),
        ("Open Milch (2 Liter)", "Milch", "Milch", "2 Liter", "existing"),
        ("Open Butter (250 g)", "500 g Butter", "Butter", "500 g", "quantity_change"),
        ("Open Milch (1,5 %)", "Milch 3,5 %", "Milch", "3,5 %", "different_variant"),
        ("Open Äpfel (Gala)", "Äpfel Boskop", "Äpfel", "Boskop", "different_variant"),
        ("Recent Möhren (1 kg)", "Karotten", "Möhren", "", "reactivate"),
        ("Recent Eier (10)", "Eier", "Eier", "", "reactivate"),
        ("Recent Eier (10)", "6 Eier", "Eier", "6", "reactivate"),
        ("Two plausible varieties of Milch", "3 Milch", "Milch", "3", "ambiguous"),
    ],
)
def test_default_prompt_teaches_worked_example(
    candidate, handwriting, name, specification, match
):
    """Keep evaluation targets independent of the simulated provider's reply."""
    spec = specification or '""'
    assert f"{candidate} | {handwriting} → {name} | {spec} | {match}" in DEFAULT_PROMPT


@pytest.mark.parametrize("version", ["3.0", "3.1.0"])
@pytest.mark.parametrize(
    ("candidates", "refs"),
    [(None, ["NONE"]), (Candidates([]), ["NONE"]), (SNAPSHOT, ["NONE", "O1", "R1"])],
)
def test_structure_survives_provider_serialization(version, candidates, refs):
    schema = probatio.to_openapi(
        response_structure(candidates),
        openapi_version=version,
        custom_serializer=llm.selector_serializer,
    )
    assert schema["required"] == ["lines"]
    assert schema["additionalProperties"] is False
    array = schema["properties"]["lines"]
    assert array["type"] == "array"
    item = array["items"]
    assert set(item["required"]) == set(item["properties"]) == set(BASE)
    assert item["additionalProperties"] is False
    fields = item["properties"]
    for key in BASE:
        assert fields[key]["type"] == (
            "boolean" if key in ("uncertain", "crossed_out") else "string"
        )
    allowed = {"new", "ambiguous"}
    if candidates is not None:
        allowed.update(
            {"existing", "reactivate", "quantity_change", "different_variant"}
        )
    assert fields["ref"]["enum"] == refs
    assert set(fields["match"]["enum"]) == allowed


def test_ambiguous_ref_is_scoped_to_the_current_scan():
    line = {**BASE, "match": "ambiguous", "uncertain": True}
    both = response_structure(SNAPSHOT)
    only_open = response_structure(Candidates([SNAPSHOT.by_ref["O1"]]))
    for ref in ("NONE", "R1", "O1", "R?", "R2", "recent-id"):
        data = {"lines": [{**line, "ref": ref}]}
        for schema, allowed in (
            (both, {"NONE", "O1", "R1"}),
            (only_open, {"NONE", "O1"}),
        ):
            if ref in allowed:
                assert schema(data) == data
            else:
                with pytest.raises(probatio.Invalid):
                    schema(data)


@pytest.mark.parametrize(
    ("match", "refs"),
    [
        ("new", {"NONE"}),
        ("existing", {"O1"}),
        ("quantity_change", {"O1"}),
        ("reactivate", {"R1"}),
        ("different_variant", {"O1", "R1"}),
        ("ambiguous", {"O1", "R1", "NONE"}),
    ],
)
def test_allowed_references_for_each_mode(match, refs):
    for ref in ("NONE", "O1", "R1", "R99", "open-id"):
        line = {**BASE, "ref": ref, "match": match}
        for candidates in (SNAPSHOT, Candidates([]), None):
            available = candidates.by_ref if candidates is not None else {}
            if ref in refs and (ref == "NONE" or ref in available):
                assert validate_response({"lines": [line]}, candidates).lines == [line]
            else:
                with pytest.raises(InvalidResponse):
                    validate_response({"lines": [line]}, candidates)


def test_open_match_wins_even_if_recent_label_is_cleaner():
    recent = Candidate("recent", "Green Tea", "2 packs", RECENT)
    active = Candidate("open", "Green  Tea", "2 packs ", OPEN)
    candidates = Candidates([recent, active])
    assert candidates.by_ref == {"O1": active}
    assert candidates.items == [recent, active]
    with pytest.raises(InvalidResponse):
        validate_response(
            {
                "lines": [
                    {**BASE, "name": "Green Tea", "ref": "R1", "match": "reactivate"}
                ]
            },
            candidates,
        )


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "{}",
        [],
        {},
        {"lines": None},
        {"lines": {}},
        {"lines": "[]"},
        {"lines": [BASE], "entity_id": "todo.other"},
        {"lines": [None]},
        {"lines": [{}]},
        {"lines": [BASE, "bad"]},
    ],
)
def test_reject_malformed_data(bad):
    with pytest.raises(InvalidResponse):
        validate_response(bad, SNAPSHOT)


@pytest.mark.parametrize(
    "change",
    [
        {"raw": None},
        {"raw": "a" * (MAX_TEXT + 1)},
        {"name": "  "},
        {"name": "a" * (MAX_NAME + 1), "match": "new", "ref": "NONE"},
        {"name": "Renamed"},
        {"specification": 3},
        {"specification": "a" * (MAX_TEXT + 1)},
        {"uncertain": "false"},
        {"crossed_out": 1},
        {"ref": 1},
        {"match": []},
        {"match": "remove"},
        {"uid": "open-id"},
        {"action": "todo.add_item"},
        {"entity_id": "todo.other"},
    ],
)
def test_one_bad_line_rejects_the_entire_result(change):
    with pytest.raises(InvalidResponse):
        validate_response({"lines": [BASE, {**BASE, **change}]}, SNAPSHOT)


@pytest.mark.parametrize("field", BASE)
def test_all_seven_fields_are_required(field):
    with pytest.raises(InvalidResponse):
        validate_response(
            {"lines": [{k: v for k, v in BASE.items() if k != field}]}, SNAPSHOT
        )
