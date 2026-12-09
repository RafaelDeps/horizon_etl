"""Spec 046: the export overlay of field corrections (contracts/curation-file.md
sections 1 and 2). Pure: payloads in, payloads out."""

import copy
import json

from src.core.logic.curation_overlay import CurationOverlay
from src.core.logic.curation_rules import parse_curations

ID_ROWS = [
    {"entity_type": "person", "entity_id": 10, "horizon_id": "person:lattes:10"},
    {"entity_type": "person", "entity_id": 11, "horizon_id": "person:h:11"},
    {"entity_type": "person", "entity_id": 12, "horizon_id": "person:h:12"},
    {"entity_type": "campus", "entity_id": 1, "horizon_id": "campus:serra"},
    {"entity_type": "campus", "entity_id": 2, "horizon_id": "campus:vitoria"},
    {"entity_type": "campus", "entity_id": 3, "horizon_id": "campus:cariacica"},
    {"entity_type": "research_group", "entity_id": 30, "horizon_id": "group:cnpq:30"},
    {"entity_type": "initiative", "entity_id": 40, "horizon_id": "initiative:h:40"},
    {"entity_type": "organization", "entity_id": 50, "horizon_id": "organization:ufes"},
]
ALIASES = [
    {"alias_horizon_id": "person:old-10", "horizon_id": "person:lattes:10"},
    {"alias_horizon_id": "person:gone", "horizon_id": None},
]
CAMPUSES = [
    {"id": 1, "name": "Serra", "description": None, "short_name": None},
    {"id": 2, "name": "Vitória", "description": None, "short_name": None},
    {"id": 3, "name": "Cariacica", "description": None, "short_name": None},
]
STATUSES = {"Active", "Concluded", "Cancelled"}


def _op(
    op_id,
    entity_type,
    horizon_id,
    field,
    new_value,
    old_value=None,
    at="2026-12-09T14:00:00Z",
):
    return {
        "op_id": op_id,
        "op": "set_field",
        "entity_type": entity_type,
        "horizon_id": horizon_id,
        "field": field,
        "old_value": old_value,
        "new_value": new_value,
        "reason": "correção",
        "author": "curador1",
        "created_at": at,
    }


def _overlay(*ops):
    text = json.dumps({"format_version": 1, "operations": list(ops)})
    return CurationOverlay.build(
        parse_curations(text), ID_ROWS, ALIASES, CAMPUSES, STATUSES
    )


def _researchers(campus_id=1, name="Ana Lima"):
    campus = {
        "id": campus_id,
        "name": {1: "Serra", 2: "Vitória", 3: "Cariacica"}[campus_id],
    }
    return [
        {
            "id": 10,
            "name": name,
            "campus": campus,
            "initiatives": [
                {"id": 40, "name": "Projeto", "status": "Active", "campus": None}
            ],
            "research_groups": [
                {"id": 30, "name": "Grupo", "campus": {"id": 1, "name": "Serra"}}
            ],
            "advisorships": [{"id": 99, "person_id": 11, "person_name": "Bia"}],
        },
        {
            "id": 11,
            "name": "Bia",
            "campus": None,
            "initiatives": [],
            "research_groups": [],
        },
    ]


def _outcome(overlay, op_id):
    return next(o for o in overlay.outcomes() if o["op_id"] == op_id)


# --- researcher campus ------------------------------------------------------


def test_campus_applied():
    overlay = _overlay(
        _op(
            "c",
            "person",
            "person:lattes:10",
            "campus",
            "campus:vitoria",
            "campus:serra",
        )
    )
    payload = _researchers()
    assert overlay.apply("researchers_canonical.json", payload) == 1
    assert payload[0]["campus"] == {"id": 2, "name": "Vitória"}
    out = _outcome(overlay, "c")
    assert out["outcome"] == "applied"
    assert out["source_value"] == "campus:serra"
    assert out["resolved_horizon_id"] == "person:lattes:10"


def test_campus_already_matched():
    overlay = _overlay(
        _op(
            "c",
            "person",
            "person:lattes:10",
            "campus",
            "campus:vitoria",
            "campus:serra",
        )
    )
    payload = _researchers(campus_id=2)
    assert overlay.apply("researchers_canonical.json", payload) == 0
    assert _outcome(overlay, "c")["outcome"] == "already_matched"


def test_campus_conflict_still_wins():
    overlay = _overlay(
        _op(
            "c",
            "person",
            "person:lattes:10",
            "campus",
            "campus:vitoria",
            "campus:serra",
        )
    )
    payload = _researchers(campus_id=3)
    overlay.apply("researchers_canonical.json", payload)
    assert payload[0]["campus"] == {"id": 2, "name": "Vitória"}
    out = _outcome(overlay, "c")
    assert (out["outcome"], out["source_value"]) == ("conflict", "campus:cariacica")
    assert out["reason"] == "source changed after the correction"


def test_unknown_campus_is_invalid():
    overlay = _overlay(_op("c", "person", "person:lattes:10", "campus", "campus:marte"))
    payload = _researchers()
    assert overlay.apply("researchers_canonical.json", payload) == 0
    out = _outcome(overlay, "c")
    assert (out["outcome"], out["reason"]) == (
        "invalid",
        "new_value is not a campus id",
    )


def test_other_person_files_follow():
    overlay = _overlay(
        _op("c", "person", "person:lattes:10", "campus", "campus:vitoria")
    )
    for name in ("researchers_only", "students", "null_researchers", "outside_ifes"):
        payload = _researchers()
        overlay.apply(f"{name}_canonical.json", payload)
        assert payload[0]["campus"]["name"] == "Vitória"


# --- resolution -------------------------------------------------------------


def test_alias_is_followed():
    overlay = _overlay(
        _op("c", "person", "person:old-10", "campus", "campus:vitoria", "campus:serra")
    )
    payload = _researchers()
    overlay.apply("researchers_canonical.json", payload)
    assert payload[0]["campus"]["name"] == "Vitória"
    out = _outcome(overlay, "c")
    assert (out["horizon_id"], out["resolved_horizon_id"]) == (
        "person:old-10",
        "person:lattes:10",
    )


def test_retired_and_unknown_are_missing():
    overlay = _overlay(
        _op("a", "person", "person:gone", "campus", "campus:vitoria"),
        _op("b", "person", "person:nobody", "campus", "campus:vitoria"),
    )
    overlay.apply("researchers_canonical.json", _researchers())
    for op_id in ("a", "b"):
        out = _outcome(overlay, op_id)
        assert (out["outcome"], out["reason"]) == (
            "missing_record",
            "unknown or retired horizon_id",
        )


def test_id_of_another_type_is_invalid():
    overlay = _overlay(_op("c", "person", "group:cnpq:30", "campus", "campus:vitoria"))
    overlay.apply("researchers_canonical.json", _researchers())
    out = _outcome(overlay, "c")
    assert (out["outcome"], out["reason"]) == ("invalid", "horizon_id is not a person")


def test_record_not_in_export_is_missing():
    overlay = _overlay(_op("c", "person", "person:h:12", "campus", "campus:vitoria"))
    overlay.apply("researchers_canonical.json", _researchers())
    out = _outcome(overlay, "c")
    assert (out["outcome"], out["reason"]) == ("missing_record", "not in the export")


def test_two_ids_of_the_same_record_later_wins():
    overlay = _overlay(
        _op(
            "early",
            "person",
            "person:old-10",
            "campus",
            "campus:cariacica",
            at="2026-12-09T10:00:00Z",
        ),
        _op(
            "late",
            "person",
            "person:lattes:10",
            "campus",
            "campus:vitoria",
            at="2026-12-10T10:00:00Z",
        ),
    )
    payload = _researchers()
    overlay.apply("researchers_canonical.json", payload)
    assert payload[0]["campus"]["name"] == "Vitória"
    out = _outcome(overlay, "early")
    assert (out["outcome"], out["reason"]) == ("superseded", "superseded by late")


# --- names, statuses, nested ------------------------------------------------


def test_person_name_everywhere():
    overlay = _overlay(
        _op("n", "person", "person:h:11", "name", "Beatriz Souza", "Bia"),
    )
    researchers = _researchers()
    overlay.apply("researchers_canonical.json", researchers)
    assert researchers[1]["name"] == "Beatriz Souza"
    assert researchers[0]["advisorships"][0]["person_name"] == "Beatriz Souza"

    initiatives = [
        {
            "id": 40,
            "status": "Active",
            "campus": None,
            "team": [{"person_id": 11, "person_name": "Bia"}],
        }
    ]
    overlay.apply("initiatives_canonical.json", initiatives)
    assert initiatives[0]["team"][0]["person_name"] == "Beatriz Souza"

    groups = [
        {
            "id": 30,
            "campus": None,
            "members": [{"id": 11, "name": "Bia"}],
            "leaders": [{"id": 11, "name": "Bia"}],
        }
    ]
    overlay.apply("research_groups_canonical.json", groups)
    assert (
        groups[0]["members"][0]["name"]
        == groups[0]["leaders"][0]["name"]
        == "Beatriz Souza"
    )

    advisorships = [
        {
            "id": 40,
            "status": "Active",
            "advisorships": [
                {
                    "id": 7,
                    "person_id": 10,
                    "person_name": "Ana",
                    "supervisor_id": 11,
                    "supervisor_name": "Bia",
                }
            ],
        }
    ]
    overlay.apply("advisorships_canonical.json", advisorships)
    assert advisorships[0]["advisorships"][0]["supervisor_name"] == "Beatriz Souza"
    assert advisorships[0]["advisorships"][0]["person_name"] == "Ana"
    assert _outcome(overlay, "n")["outcome"] == "applied"


def test_initiative_status_and_campus_root_and_nested():
    overlay = _overlay(
        _op("s", "initiative", "initiative:h:40", "status", "Concluded", "Active"),
        _op("c", "initiative", "initiative:h:40", "campus", "campus:vitoria"),
    )
    initiatives = [{"id": 40, "status": "Active", "campus": None, "team": []}]
    overlay.apply("initiatives_canonical.json", initiatives)
    assert initiatives[0]["status"] == "Concluded"
    assert initiatives[0]["campus"] == {"id": 2, "name": "Vitória"}
    researchers = _researchers()
    overlay.apply("researchers_canonical.json", researchers)
    nested = researchers[0]["initiatives"][0]
    assert (nested["status"], nested["campus"]["name"]) == ("Concluded", "Vitória")
    assert _outcome(overlay, "s")["outcome"] == "applied"
    assert _outcome(overlay, "c")["source_value"] is None


def test_unknown_status_is_invalid():
    overlay = _overlay(_op("s", "initiative", "initiative:h:40", "status", "Pausado"))
    overlay.apply(
        "initiatives_canonical.json", [{"id": 40, "status": "Active", "team": []}]
    )
    out = _outcome(overlay, "s")
    assert (out["outcome"], out["reason"]) == (
        "invalid",
        "new_value is not a known status",
    )


def test_group_campus_root_and_nested():
    overlay = _overlay(
        _op(
            "g",
            "research_group",
            "group:cnpq:30",
            "campus",
            "campus:vitoria",
            "campus:serra",
        )
    )
    groups = [
        {"id": 30, "campus": {"id": 1, "name": "Serra"}, "members": [], "leaders": []}
    ]
    overlay.apply("research_groups_canonical.json", groups)
    assert groups[0]["campus"]["name"] == "Vitória"
    initiatives = [
        {
            "id": 41,
            "status": "Active",
            "research_group": {"id": 30, "campus": {"id": 1, "name": "Serra"}},
            "team": [],
        }
    ]
    overlay.apply("initiatives_canonical.json", initiatives)
    assert initiatives[0]["research_group"]["campus"]["name"] == "Vitória"
    researchers = _researchers()
    overlay.apply("researchers_canonical.json", researchers)
    assert researchers[0]["research_groups"][0]["campus"]["name"] == "Vitória"
    assert _outcome(overlay, "g")["outcome"] == "applied"


def test_organization_name_everywhere():
    overlay = _overlay(
        _op(
            "o",
            "organization",
            "organization:ufes",
            "name",
            "Universidade Federal do Espírito Santo",
            "UFES",
        )
    )
    organizations = [{"id": 50, "name": "UFES"}]
    overlay.apply("organizations_canonical.json", organizations)
    assert organizations[0]["name"] == "Universidade Federal do Espírito Santo"
    initiatives = [
        {
            "id": 41,
            "status": "Active",
            "organization": {"id": 50, "name": "UFES"},
            "team": [],
        }
    ]
    overlay.apply("initiatives_canonical.json", initiatives)
    assert initiatives[0]["organization"]["name"].startswith("Universidade")
    groups = [
        {
            "id": 31,
            "organization": {"id": 50, "name": "UFES"},
            "members": [],
            "leaders": [],
        }
    ]
    overlay.apply("research_groups_canonical.json", groups)
    assert groups[0]["organization"]["name"].startswith("Universidade")
    activities = [
        {
            "id": 1,
            "organization_id": 50,
            "institution": "UFES, Brasil",
            "institution_name": "UFES",
        },
        {
            "id": 2,
            "organization_id": None,
            "institution": "UFES, Brasil",
            "institution_name": "UFES",
        },
    ]
    overlay.apply("professional_activities_canonical.json", activities)
    assert activities[0]["institution_name"].startswith("Universidade")
    assert activities[1]["institution_name"] == "UFES"
    assert _outcome(overlay, "o")["outcome"] == "applied"


def test_nothing_to_do_changes_nothing():
    overlay = _overlay()
    payload = _researchers()
    before = copy.deepcopy(payload)
    assert overlay.apply("researchers_canonical.json", payload) == 0
    assert payload == before
    assert overlay.outcomes() == []
