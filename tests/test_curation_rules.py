"""Spec 046: rules of the research_hub curation file (contracts/curation-file.md,
section 1) and the id resolver."""

import json

import pytest

from src.core.logic.curation_rules import (
    ALREADY_MATCHED,
    APPLIED,
    CONFLICT,
    INVALID,
    SUPERSEDED,
    CurationIds,
    parse_curations,
    set_field_outcome,
)

FAKE_CPF = "123.456.789-09"
FAKE_PHONE = "(27) 99999-0000"


def _set_field(op_id="op-1", **overrides):
    op = {
        "op_id": op_id,
        "op": "set_field",
        "entity_type": "person",
        "horizon_id": "person:lattes:0059221043399777",
        "field": "campus",
        "old_value": "campus:serra",
        "new_value": "campus:vitoria",
        "reason": "Lotado no campus Vitória",
        "author": "curador1",
        "created_at": "2026-12-09T14:00:00Z",
    }
    op.update(overrides)
    return op


def _merge(op_id="op-m", **overrides):
    op = {
        "op_id": op_id,
        "op": "merge",
        "entity_type": "organization",
        "keep_horizon_id": "organization:ufes-completo",
        "merged_horizon_ids": ["organization:ufes"],
        "reason": "Mesma instituição",
        "author": "curador1",
        "created_at": "2026-12-09T14:05:00Z",
    }
    op.update(overrides)
    return op


def _text(*operations, version=1):
    return json.dumps({"format_version": version, "operations": list(operations)})


def _entry(result, op_id):
    return next(e for e in result.entries if e.op_id == op_id)


# --- file level -------------------------------------------------------------


def test_no_file_is_missing():
    result = parse_curations(None)
    assert result.file_status == "missing"
    assert result.operations == []


@pytest.mark.parametrize(
    "text, reason",
    [
        ("not json {", "not valid JSON"),
        ("[1, 2]", "not a JSON object"),
        (
            json.dumps({"format_version": 2, "operations": []}),
            "unknown format_version 2",
        ),
        (json.dumps({"format_version": 1}), "operations is not a list"),
    ],
)
def test_rejected_file(text, reason):
    result = parse_curations(text)
    assert result.file_status == "rejected"
    assert result.file_reason == reason
    assert result.operations == [] and result.entries == []


def test_empty_file_is_read():
    result = parse_curations(_text())
    assert result.file_status == "read"
    assert result.operations == []


def test_valid_operations_pass():
    result = parse_curations(_text(_set_field(), _merge()))
    assert result.file_status == "read"
    assert [op["op_id"] for op in result.operations] == ["op-1", "op-m"]
    assert all(e.outcome is None for e in result.entries)


# --- invalid operations -----------------------------------------------------


@pytest.mark.parametrize(
    "missing",
    [
        "op_id",
        "op",
        "entity_type",
        "reason",
        "author",
        "created_at",
        "horizon_id",
        "field",
        "new_value",
    ],
)
def test_missing_field_of_set_field(missing):
    op = _set_field()
    del op[missing]
    if missing == "op_id":
        result = parse_curations(_text(op))
        entry = result.entries[0]
    else:
        result = parse_curations(_text(op))
        entry = _entry(result, "op-1")
    assert entry.outcome == INVALID
    assert entry.reason == f"missing field: {missing}"
    assert result.operations == []


def test_empty_reason_is_missing():
    entry = parse_curations(_text(_set_field(reason="  "))).entries[0]
    assert (entry.outcome, entry.reason) == (INVALID, "missing field: reason")


@pytest.mark.parametrize("missing", ["keep_horizon_id", "merged_horizon_ids"])
def test_missing_field_of_merge(missing):
    op = _merge()
    del op[missing]
    entry = parse_curations(_text(op)).entries[0]
    assert (entry.outcome, entry.reason) == (INVALID, f"missing field: {missing}")


def test_old_value_may_be_absent_or_null():
    op = _set_field()
    del op["old_value"]
    assert parse_curations(_text(op)).operations[0]["old_value"] is None
    assert parse_curations(_text(_set_field(old_value=None))).operations


@pytest.mark.parametrize(
    "overrides, reason",
    [
        ({"op": "delete"}, "unknown op: delete"),
        ({"entity_type": "article"}, "unknown entity_type: article"),
        ({"field": "email"}, "field not accepted: person.email"),
        (
            {"entity_type": "organization", "field": "campus"},
            "field not accepted: organization.campus",
        ),
        ({"new_value": "Vitória"}, "new_value is not a campus id"),
        ({"new_value": ""}, "missing field: new_value"),
        ({"created_at": "ontem"}, "bad created_at"),
        ({"created_at": "2026-12-09"}, "bad created_at"),
    ],
)
def test_invalid_set_field(overrides, reason):
    entry = parse_curations(_text(_set_field(**overrides))).entries[0]
    assert (entry.outcome, entry.reason) == (INVALID, reason)


@pytest.mark.parametrize(
    "entity_type, field",
    [
        ("person", "campus"),
        ("research_group", "campus"),
        ("initiative", "campus"),
        ("person", "name"),
        ("initiative", "status"),
        ("organization", "name"),
    ],
)
def test_accepted_fields(entity_type, field):
    value = "campus:vitoria" if field == "campus" else "Novo valor"
    op = _set_field(entity_type=entity_type, field=field, new_value=value)
    assert parse_curations(_text(op)).operations


@pytest.mark.parametrize(
    "overrides, reason",
    [
        ({"entity_type": "initiative"}, "merge not accepted: initiative"),
        ({"merged_horizon_ids": []}, "missing field: merged_horizon_ids"),
        (
            {"merged_horizon_ids": "organization:ufes"},
            "merged_horizon_ids is not a list of ids",
        ),
        (
            {"merged_horizon_ids": ["organization:ufes-completo"]},
            "keep_horizon_id among merged_horizon_ids",
        ),
        (
            {"merged_horizon_ids": ["organization:a", "organization:a"]},
            "repeated merged_horizon_ids",
        ),
    ],
)
def test_invalid_merge(overrides, reason):
    entry = parse_curations(_text(_merge(**overrides))).entries[0]
    assert (entry.outcome, entry.reason) == (INVALID, reason)


@pytest.mark.parametrize("entity_type", ["person", "organization", "research_group"])
def test_accepted_merge_types(entity_type):
    op = _merge(
        entity_type=entity_type,
        keep_horizon_id=f"{entity_type}:a",
        merged_horizon_ids=[f"{entity_type}:b"],
    )
    assert parse_curations(_text(op)).operations


def test_duplicate_op_id_invalidates_both():
    result = parse_curations(_text(_set_field("dup"), _merge("dup")))
    assert [(e.outcome, e.reason) for e in result.entries] == [
        (INVALID, "duplicate op_id"),
        (INVALID, "duplicate op_id"),
    ]
    assert result.operations == []


@pytest.mark.parametrize("field", ["reason", "new_value", "author"])
@pytest.mark.parametrize("value", [FAKE_CPF, FAKE_PHONE])
def test_personal_data_is_rejected_and_never_copied(field, value):
    op = _set_field(
        entity_type="person", field="name", **{field: f"texto {value} texto"}
    )
    result = parse_curations(_text(op))
    entry = result.entries[0]
    assert (entry.outcome, entry.reason) == (INVALID, "personal data")
    assert value not in repr(entry)
    assert value not in json.dumps(entry.safe_view())


# --- order and supersede ----------------------------------------------------


def test_order_is_created_at_then_op_id():
    ops = [
        _set_field("b", created_at="2026-12-09T15:00:00Z", horizon_id="person:h:1"),
        _set_field("c", created_at="2026-12-09T14:00:00Z", horizon_id="person:h:2"),
        _set_field("a", created_at="2026-12-09T15:00:00Z", horizon_id="person:h:3"),
    ]
    result = parse_curations(_text(*ops))
    assert [op["op_id"] for op in result.operations] == ["c", "a", "b"]
    assert [e.op_id for e in result.entries] == ["b", "c", "a"]  # file order


def test_later_set_field_supersedes_earlier():
    ops = [
        _set_field(
            "late", created_at="2026-12-10T10:00:00Z", new_value="campus:alegre"
        ),
        _set_field("early", created_at="2026-12-09T10:00:00Z"),
        _set_field("other", field="name", new_value="Outro Nome"),
    ]
    result = parse_curations(_text(*ops))
    assert _entry(result, "early").outcome == SUPERSEDED
    assert _entry(result, "early").reason == "superseded by late"
    assert [op["op_id"] for op in result.operations] == ["other", "late"]


# --- set_field outcome ------------------------------------------------------


@pytest.mark.parametrize(
    "source, old, new, outcome",
    [
        ("campus:serra", "campus:serra", "campus:vitoria", APPLIED),
        ("campus:vitoria", "campus:serra", "campus:vitoria", ALREADY_MATCHED),
        ("campus:cariacica", "campus:serra", "campus:vitoria", CONFLICT),
        (None, None, "campus:vitoria", APPLIED),
        (None, "campus:serra", "campus:vitoria", CONFLICT),
    ],
)
def test_set_field_outcome(source, old, new, outcome):
    assert set_field_outcome(source, old, new) == outcome


# --- id resolver ------------------------------------------------------------


def _ids():
    rows = [
        {"entity_type": "person", "id": 1, "horizon_id": "person:a"},
        {"entity_type": "person", "id": 2, "horizon_id": "person:b"},
        {"entity_type": "person", "id": 3, "horizon_id": "person:c"},
    ]
    aliases = [
        {"alias_horizon_id": "person:old-a", "horizon_id": "person:a"},
        {"alias_horizon_id": "person:older", "horizon_id": "person:old-a"},
        {"alias_horizon_id": "person:gone", "horizon_id": None},
    ]
    return CurationIds(rows, aliases)


def test_resolve_current_id():
    assert _ids().resolve("person:b") == ("person", 2, "person:b")


def test_resolve_follows_aliases_and_chains():
    ids = _ids()
    assert ids.resolve("person:old-a") == ("person", 1, "person:a")
    assert ids.resolve("person:older") == ("person", 1, "person:a")


def test_retired_or_unknown_is_missing():
    ids = _ids()
    assert ids.resolve("person:gone") is None
    assert ids.resolve("person:nobody") is None


def test_register_merge_points_merged_ids_to_kept():
    ids = _ids()
    ids.register_merge("person:a", ["person:b"])
    assert ids.resolve("person:b") == ("person", 1, "person:a")
    ids.register_merge("person:c", ["person:a"])
    assert ids.resolve("person:b") == ("person", 3, "person:c")
    assert ids.resolve("person:old-a") == ("person", 3, "person:c")


# --- report (contracts/curation-file.md section 3) --------------------------

from src.core.logic.curation_rules import build_report  # noqa: E402


def _report(*ops, merge_outcomes=None, set_field_outcomes=None, text=None):
    parse = parse_curations(text if text is not None else _text(*ops))
    return build_report(
        parse,
        merge_outcomes or [],
        set_field_outcomes or [],
        "data/curation/horizon_curations.json",
    )


def test_report_lists_every_operation_once_in_file_order():
    ops = [
        _set_field("b", created_at="2026-12-09T15:00:00Z", horizon_id="person:h:2"),
        _merge("m"),
        _set_field("bad", field="email"),
        _set_field("a", created_at="2026-12-09T14:00:00Z", horizon_id="person:h:3"),
    ]
    report = _report(
        *ops,
        merge_outcomes=[
            {
                "op_id": "m",
                "outcome": "applied",
                "reason": None,
                "resolved_horizon_id": "organization:ufes-completo",
            }
        ],
        set_field_outcomes=[
            {
                "op_id": "a",
                "outcome": "conflict",
                "reason": "source changed after the correction",
                "source_value": "campus:cariacica",
                "resolved_horizon_id": "person:h:3",
            },
            {
                "op_id": "b",
                "outcome": "applied",
                "reason": None,
                "source_value": "campus:serra",
                "resolved_horizon_id": "person:h:2",
            },
        ],
    )
    assert report["format_version"] == 1
    assert report["file"] == {
        "status": "read",
        "reason": None,
        "path": "data/curation/horizon_curations.json",
        "operations": 4,
    }
    assert [o["op_id"] for o in report["operations"]] == ["b", "m", "bad", "a"]
    assert [o["outcome"] for o in report["operations"]] == [
        "applied",
        "applied",
        "invalid",
        "conflict",
    ]
    assert report["operations"][2]["reason"] == "field not accepted: person.email"
    assert report["operations"][3]["source_value"] == "campus:cariacica"
    assert report["counts"] == {
        "applied": 2,
        "already_matched": 0,
        "conflict": 1,
        "invalid": 1,
        "missing_record": 0,
        "superseded": 0,
    }
    assert "generated_at" in report


def test_report_without_an_outcome_says_the_step_did_not_run():
    report = _report(_merge("m"), _set_field("s"))
    assert {o["op_id"]: (o["outcome"], o["reason"]) for o in report["operations"]} == {
        "m": ("invalid", "not applied: the curation step did not run"),
        "s": ("invalid", "not applied: the curation step did not run"),
    }


def test_report_of_missing_and_rejected_files():
    assert _report(text="x")["file"]["status"] == "rejected"
    missing = build_report(parse_curations(None), [], [], "p")
    assert missing["file"] == {
        "status": "missing",
        "reason": None,
        "path": "p",
        "operations": 0,
    }
    assert missing["operations"] == []


def test_report_never_holds_personal_data():
    op = _set_field(
        "p",
        field="name",
        entity_type="person",
        reason=f"cpf {FAKE_CPF} tel {FAKE_PHONE}",
    )
    report = _report(op)
    text = json.dumps(report, ensure_ascii=False)
    assert FAKE_CPF not in text and FAKE_PHONE not in text
    assert report["operations"][0]["outcome"] == "invalid"
    assert "author" not in report["operations"][0]


def test_report_never_copies_reason_or_author():
    report = _report(
        _set_field("s"),
        set_field_outcomes=[
            {
                "op_id": "s",
                "outcome": "applied",
                "reason": None,
                "source_value": "campus:serra",
                "resolved_horizon_id": "x",
            }
        ],
    )
    entry = report["operations"][0]
    assert "author" not in entry
    assert entry["reason"] is None  # the outcome reason, not the curator's
    assert "new_value" not in entry and "old_value" not in entry
