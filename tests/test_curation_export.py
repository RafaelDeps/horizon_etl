"""Spec 046: the export step that applies the field corrections to the exported
files (tasks T008, T009)."""

import json
import os

from src.flows.exports.curation_overlay import apply_curation_overlay

ID_ROWS = [
    {"entity_type": "person", "entity_id": 11, "horizon_id": "person:h:11"},
    {"entity_type": "person", "entity_id": 12, "horizon_id": "person:lattes:12"},
    {"entity_type": "campus", "entity_id": 1, "horizon_id": "campus:serra"},
    {"entity_type": "campus", "entity_id": 2, "horizon_id": "campus:vitoria"},
    {"entity_type": "initiative", "entity_id": 40, "horizon_id": "initiative:h:40"},
    {"entity_type": "organization", "entity_id": 50, "horizon_id": "organization:ufes"},
]

OLD = "Bia Souza"
NEW = "Beatriz Souza Lima"
ORG_OLD = "UFES"
ORG_NEW = "Universidade Federal do Espírito Santo"


def _write(folder, name, data):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=4, ensure_ascii=False)
    return path


def _person(pid, name, campus=None):
    return {
        "id": pid,
        "name": name,
        "campus": campus,
        "initiatives": [
            {"id": 40, "name": "Projeto", "status": "Active", "campus": None}
        ],
        "research_groups": [],
        "advisorships": [{"id": 70, "person_id": 11, "person_name": OLD}],
    }


def _exports(folder):
    people = [_person(11, OLD), _person(12, "Caio", {"id": 1, "name": "Serra"})]
    for name in (
        "researchers_canonical.json",
        "researchers_only_canonical.json",
        "students_canonical.json",
        "null_researchers_canonical.json",
        "outside_ifes_canonical.json",
    ):
        _write(folder, name, people)
    _write(
        folder,
        "initiatives_canonical.json",
        [
            {
                "id": 40,
                "name": "Projeto",
                "status": "Active",
                "campus": None,
                "organization": {"id": 50, "name": ORG_OLD},
                "research_group": None,
                "team": [
                    {"person_id": 11, "person_name": OLD, "roles": ["Coordinator"]}
                ],
            },
            # Another initiative, so "Concluded" is a status the run uses.
            {
                "id": 42,
                "name": "Outro",
                "status": "Concluded",
                "campus": None,
                "organization": None,
                "research_group": None,
                "team": [],
            },
        ],
    )
    _write(
        folder,
        "advisorships_canonical.json",
        [
            {
                "id": 41,
                "name": "Projeto pai",
                "status": "Active",
                "campus": None,
                "team": [],
                "advisorships": [
                    {
                        "id": 71,
                        "person_id": 12,
                        "person_name": "Caio",
                        "supervisor_id": 11,
                        "supervisor_name": OLD,
                    }
                ],
            },
        ],
    )
    _write(
        folder,
        "research_groups_canonical.json",
        [
            {
                "id": 30,
                "name": "Grupo",
                "campus": None,
                "organization": {"id": 50, "name": ORG_OLD},
                "members": [{"id": 11, "name": OLD, "role": "Leader"}],
                "leaders": [{"id": 11, "name": OLD, "role": "Leader"}],
            },
        ],
    )
    _write(folder, "organizations_canonical.json", [{"id": 50, "name": ORG_OLD}])
    _write(
        folder,
        "professional_activities_canonical.json",
        [
            {
                "id": 1,
                "researcher_id": 12,
                "organization_id": 50,
                "institution": "UFES, Brasil",
                "institution_name": ORG_OLD,
            },
        ],
    )
    _write(
        folder,
        "campuses_canonical.json",
        [
            {"id": 1, "name": "Serra"},
            {"id": 2, "name": "Vitória"},
        ],
    )
    _write(folder, "horizon_ids_canonical.json", {"rule_version": 10, "ids": ID_ROWS})


def _curation(path, *ops):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"format_version": 1, "operations": list(ops)}, handle)
    return path


def _op(op_id, entity_type, horizon_id, field, new_value, old_value=None):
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
        "created_at": "2026-12-09T14:00:00Z",
    }


OPS = (
    _op("n", "person", "person:h:11", "name", NEW, OLD),
    _op("c", "person", "person:lattes:12", "campus", "campus:vitoria", "campus:serra"),
    _op("o", "organization", "organization:ufes", "name", ORG_NEW, ORG_OLD),
    _op("s", "initiative", "initiative:h:40", "status", "Concluded", "Active"),
)


def _run(tmp_path, *ops):
    exports = tmp_path / "exports"
    exports.mkdir(exist_ok=True)
    if not (exports / "researchers_canonical.json").exists():
        _exports(str(exports))
    curation = _curation(str(tmp_path / "curations.json"), *ops)
    outcomes = str(tmp_path / "reports" / "curation_set_field_outcomes.json")
    summary = apply_curation_overlay(str(exports), curation, ID_ROWS, [], outcomes)
    return exports, outcomes, summary


def _load(folder, name):
    with open(os.path.join(folder, name), encoding="utf-8") as handle:
        return json.load(handle)


def _all_text(folder):
    texts = {}
    for name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, name), encoding="utf-8") as handle:
            texts[name] = handle.read()
    return texts


def test_every_occurrence_is_corrected(tmp_path):
    exports, outcomes, summary = _run(tmp_path, *OPS)
    folder = str(exports)
    for name in (
        "researchers_canonical.json",
        "researchers_only_canonical.json",
        "students_canonical.json",
        "null_researchers_canonical.json",
        "outside_ifes_canonical.json",
    ):
        people = _load(folder, name)
        assert people[0]["name"] == NEW
        assert people[0]["advisorships"][0]["person_name"] == NEW
        assert people[0]["initiatives"][0]["status"] == "Concluded"
        assert people[1]["campus"] == {"id": 2, "name": "Vitória"}
    initiative = _load(folder, "initiatives_canonical.json")[0]
    assert initiative["status"] == "Concluded"
    assert initiative["team"][0]["person_name"] == NEW
    assert initiative["organization"]["name"] == ORG_NEW
    advisorship = _load(folder, "advisorships_canonical.json")[0]["advisorships"][0]
    assert (advisorship["supervisor_name"], advisorship["person_name"]) == (NEW, "Caio")
    group = _load(folder, "research_groups_canonical.json")[0]
    assert group["members"][0]["name"] == group["leaders"][0]["name"] == NEW
    assert group["organization"]["name"] == ORG_NEW
    assert _load(folder, "organizations_canonical.json")[0]["name"] == ORG_NEW
    assert (
        _load(folder, "professional_activities_canonical.json")[0]["institution_name"]
        == ORG_NEW
    )

    for text in _all_text(folder).values():
        assert OLD not in text
    # FR-005a: the ids are untouched.
    assert _load(folder, "horizon_ids_canonical.json")["ids"] == ID_ROWS

    report = json.load(open(outcomes, encoding="utf-8"))
    assert {o["op_id"]: o["outcome"] for o in report["operations"]} == {
        "n": "applied",
        "c": "applied",
        "o": "applied",
        "s": "applied",
    }
    assert summary["changed_files"] > 0


def test_second_run_is_byte_equal(tmp_path):
    exports, _, _ = _run(tmp_path, *OPS)
    first = _all_text(str(exports))
    exports, _, summary = _run(tmp_path, *OPS)
    assert _all_text(str(exports)) == first
    assert summary["changed_files"] == 0


def test_empty_file_rewrites_nothing(tmp_path):
    exports = tmp_path / "exports"
    exports.mkdir()
    _exports(str(exports))
    before = {p: os.stat(exports / p).st_mtime_ns for p in os.listdir(exports)}
    _, outcomes, summary = _run(tmp_path)
    after = {p: os.stat(exports / p).st_mtime_ns for p in os.listdir(exports)}
    assert after == before
    assert summary["changed_files"] == 0
    assert json.load(open(outcomes))["operations"] == []


def test_missing_curation_file_is_fine(tmp_path):
    exports = tmp_path / "exports"
    exports.mkdir()
    _exports(str(exports))
    outcomes = str(tmp_path / "out.json")
    summary = apply_curation_overlay(
        str(exports), str(tmp_path / "none.json"), ID_ROWS, [], outcomes
    )
    assert summary["file_status"] == "missing"
    assert json.load(open(outcomes))["file"]["status"] == "missing"


def test_a_broken_export_file_never_raises(tmp_path):
    exports = tmp_path / "exports"
    exports.mkdir()
    _exports(str(exports))
    (exports / "organizations_canonical.json").write_text("{broken", encoding="utf-8")
    curation = _curation(str(tmp_path / "c.json"), *OPS)
    summary = apply_curation_overlay(
        str(exports), curation, ID_ROWS, [], str(tmp_path / "o.json")
    )
    assert summary["file_status"] == "read"
    assert _load(str(exports), "initiatives_canonical.json")[0]["status"] == "Concluded"


# --- report (T027) ----------------------------------------------------------

from src.flows.exports.curation_overlay import write_curation_report  # noqa: E402


def test_report_joins_merges_and_field_corrections(tmp_path):
    merge = {
        "op_id": "m",
        "op": "merge",
        "entity_type": "organization",
        "keep_horizon_id": "organization:ufes",
        "merged_horizon_ids": ["organization:x"],
        "reason": "dup",
        "author": "curador1",
        "created_at": "2026-12-09T15:00:00Z",
    }
    exports, outcomes, _ = _run(tmp_path, *OPS, merge)
    merge_path = tmp_path / "reports" / "curation_merge_outcomes.json"
    merge_path.write_text(
        json.dumps(
            {
                "file": {"status": "read", "reason": None},
                "operations": [
                    {
                        "op_id": "m",
                        "outcome": "applied",
                        "reason": None,
                        "resolved_horizon_id": "organization:ufes",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    path = write_curation_report(
        str(exports), str(tmp_path / "curations.json"), str(merge_path), outcomes
    )
    assert path == os.path.join(str(exports), "curation_report.json")
    report = _load(str(exports), "curation_report.json")
    assert [o["op_id"] for o in report["operations"]] == ["n", "c", "o", "s", "m"]
    assert report["counts"]["applied"] == 5


def test_report_without_the_partial_files(tmp_path):
    exports, _, _ = _run(tmp_path, *OPS)
    write_curation_report(
        str(exports),
        str(tmp_path / "curations.json"),
        str(tmp_path / "no-merges.json"),
        str(tmp_path / "no-fields.json"),
    )
    report = _load(str(exports), "curation_report.json")
    assert {o["outcome"] for o in report["operations"]} == {"invalid"}
