"""Spec 046: merges asked by the research_hub curation (tasks T015)."""

import json
import sqlite3

import pytest

from src.core.logic.curation_merge import apply_curation_merges
from src.core.logic.curation_rules import CurationIds, parse_curations
from tests.test_person_consolidator import SCHEMA_SQL

EXTRA_SCHEMA = """
CREATE TABLE organizations (id INTEGER PRIMARY KEY, name TEXT, description TEXT, short_name TEXT);
CREATE TABLE organizational_units (id INTEGER PRIMARY KEY, name TEXT, organization_id INTEGER);
CREATE TABLE teams (id INTEGER PRIMARY KEY, name TEXT, description TEXT, short_name TEXT, organization_id INTEGER);
CREATE TABLE research_groups (id INTEGER PRIMARY KEY, campus_id INTEGER, cnpq_url TEXT, site TEXT, start_date TEXT);
CREATE TABLE initiatives (id INTEGER PRIMARY KEY, name TEXT, organization_id INTEGER);
CREATE TABLE initiative_teams (initiative_id INTEGER, team_id INTEGER, PRIMARY KEY (initiative_id, team_id));
CREATE TABLE group_knowledge_areas (group_id INTEGER, area_id INTEGER, PRIMARY KEY (group_id, area_id));
CREATE TABLE professional_activities (id INTEGER PRIMARY KEY, researcher_id INTEGER, organization_id INTEGER);
CREATE TABLE initiative_demandantes (initiative_id INTEGER, organization_id INTEGER, PRIMARY KEY (initiative_id, organization_id));
CREATE TABLE source_document_items (source_system TEXT, document_key TEXT, item_type TEXT, item_ref TEXT, is_subject INTEGER,
    PRIMARY KEY (source_system, document_key, item_type, item_ref));
CREATE TABLE horizon_merge_log (id INTEGER PRIMARY KEY, entity_type TEXT NOT NULL, loser_candidate_ids TEXT NOT NULL,
    winner_entity_id INTEGER NOT NULL, ingestion_run_id INTEGER, merged_at TEXT NOT NULL, consumed_at TEXT,
    pinned_horizon_id TEXT);
"""


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "c.db"
    con = sqlite3.connect(path)
    con.executescript(SCHEMA_SQL + EXTRA_SCHEMA)
    con.executescript(
        """
        INSERT INTO persons (id, name) VALUES (1, 'Ana Maria Lima'), (2, 'Ana M. Lima'), (3, 'Ana Lima');
        INSERT INTO researchers (id) VALUES (1), (2), (3);
        INSERT INTO team_members (person_id, team_id) VALUES (2, 100), (1, 100), (2, 101);
        INSERT INTO article_authors VALUES (10, 2), (10, 1), (11, 2);
        INSERT INTO advisorships (id) VALUES (5);
        INSERT INTO advisorship_members (advisorship_id, person_id, role_name) VALUES (5, 2, 'Supervisor');

        INSERT INTO organizations (id, name) VALUES (50, 'Universidade Federal do Espírito Santo'), (51, 'UFES');
        INSERT INTO organizational_units (id, name, organization_id) VALUES (7, 'Campus', 51);
        INSERT INTO initiatives (id, name, organization_id) VALUES (40, 'P1', 51), (41, 'P2', 50);
        INSERT INTO initiative_demandantes VALUES (40, 51), (40, 50);
        INSERT INTO professional_activities (id, researcher_id, organization_id) VALUES (1, 1, 51);
        INSERT INTO organization_persons VALUES (51, 1), (50, 1);
        INSERT INTO academic_educations (id, researcher_id, education_type_id, title, start_year, institution_id)
            VALUES (1, 1, 1, 'Mestrado', 2010, 51);

        INSERT INTO teams (id, name) VALUES (100, 'Grupo A'), (101, 'Grupo A (dup)'), (102, 'Grupo C');
        INSERT INTO research_groups (id, campus_id) VALUES (100, 7), (101, 7), (102, 7);
        INSERT INTO initiative_teams VALUES (40, 101), (41, 100), (41, 101);
        INSERT INTO group_knowledge_areas VALUES (100, 1), (101, 1), (101, 2);
        INSERT INTO source_document_items VALUES ('cnpq', 'g101', 'research_group', '101', 1);
        """
    )
    con.commit()
    con.close()
    return str(path)


def _ids():
    rows = [
        {"entity_type": "person", "entity_id": 1, "horizon_id": "person:h:ana-maria"},
        {"entity_type": "person", "entity_id": 2, "horizon_id": "person:lattes:2"},
        {"entity_type": "person", "entity_id": 3, "horizon_id": "person:h:ana"},
        {
            "entity_type": "organization",
            "entity_id": 50,
            "horizon_id": "organization:ufes-completo",
        },
        {
            "entity_type": "organization",
            "entity_id": 51,
            "horizon_id": "organization:ufes",
        },
        {
            "entity_type": "research_group",
            "entity_id": 100,
            "horizon_id": "group:cnpq:100",
        },
        {
            "entity_type": "research_group",
            "entity_id": 101,
            "horizon_id": "group:cnpq:101",
        },
        {
            "entity_type": "research_group",
            "entity_id": 102,
            "horizon_id": "group:cnpq:102",
        },
    ]
    aliases = [{"alias_horizon_id": "person:gone", "horizon_id": None}]
    return CurationIds(rows, aliases)


def _merge(op_id, entity_type, keep, merged, at="2026-12-09T14:00:00Z"):
    return {
        "op_id": op_id,
        "op": "merge",
        "entity_type": entity_type,
        "keep_horizon_id": keep,
        "merged_horizon_ids": merged,
        "reason": "duplicata",
        "author": "curador1",
        "created_at": at,
    }


def _parse(*ops):
    return parse_curations(json.dumps({"format_version": 1, "operations": list(ops)}))


def _rows(db, sql, *args):
    con = sqlite3.connect(db)
    rows = con.execute(sql, args).fetchall()
    con.close()
    return rows


def _by_op(outcomes):
    return {o["op_id"]: o for o in outcomes}


def test_person_merge_moves_links_and_logs_the_pinned_id(db):
    out = _by_op(
        apply_curation_merges(
            db,
            _parse(_merge("m", "person", "person:h:ana-maria", ["person:lattes:2"])),
            _ids(),
        )
    )
    assert out["m"]["outcome"] == "applied"
    assert _rows(db, "SELECT id FROM persons WHERE id = 2") == []
    assert sorted(
        _rows(db, "SELECT team_id FROM team_members WHERE person_id = 1")
    ) == [(100,), (101,)]
    assert sorted(
        _rows(db, "SELECT article_id FROM article_authors WHERE researcher_id = 1")
    ) == [(10,), (11,)]
    assert _rows(
        db, "SELECT person_id FROM advisorship_members WHERE advisorship_id = 5"
    ) == [(1,)]
    (log,) = _rows(
        db,
        "SELECT entity_type, winner_entity_id, pinned_horizon_id, loser_candidate_ids FROM horizon_merge_log",
    )
    assert log[:3] == ("person", 1, "person:h:ana-maria")
    assert "person:lattes:2" in json.loads(log[3])


def test_organization_merge_moves_every_reference(db):
    out = _by_op(
        apply_curation_merges(
            db,
            _parse(
                _merge(
                    "o",
                    "organization",
                    "organization:ufes-completo",
                    ["organization:ufes"],
                )
            ),
            _ids(),
        )
    )
    assert out["o"]["outcome"] == "applied"
    assert _rows(db, "SELECT id FROM organizations WHERE id = 51") == []
    assert _rows(db, "SELECT organization_id FROM initiatives ORDER BY id") == [
        (50,),
        (50,),
    ]
    assert _rows(db, "SELECT organization_id FROM organizational_units") == [(50,)]
    assert _rows(db, "SELECT organization_id FROM professional_activities") == [(50,)]
    assert _rows(db, "SELECT institution_id FROM academic_educations") == [(50,)]
    assert _rows(db, "SELECT * FROM initiative_demandantes") == [(40, 50)]
    assert _rows(db, "SELECT * FROM organization_persons") == [(50, 1)]
    (log,) = _rows(
        db,
        "SELECT entity_type, winner_entity_id, pinned_horizon_id FROM horizon_merge_log",
    )
    assert log == ("organization", 50, "organization:ufes-completo")


def test_research_group_merge_moves_members_projects_and_areas(db):
    out = _by_op(
        apply_curation_merges(
            db,
            _parse(_merge("g", "research_group", "group:cnpq:100", ["group:cnpq:101"])),
            _ids(),
        )
    )
    assert out["g"]["outcome"] == "applied"
    assert _rows(db, "SELECT id FROM research_groups WHERE id = 101") == []
    assert _rows(db, "SELECT id FROM teams WHERE id = 101") == []
    assert sorted(
        _rows(db, "SELECT person_id FROM team_members WHERE team_id = 100")
    ) == [(1,), (2,)]
    assert _rows(db, "SELECT COUNT(*) FROM team_members WHERE team_id = 101") == [(0,)]
    assert sorted(_rows(db, "SELECT * FROM initiative_teams")) == [(40, 100), (41, 100)]
    assert sorted(_rows(db, "SELECT * FROM group_knowledge_areas")) == [
        (100, 1),
        (100, 2),
    ]
    assert _rows(db, "SELECT item_ref FROM source_document_items") == [("100",)]


def test_chain_follows_the_kept_record(db):
    out = _by_op(
        apply_curation_merges(
            db,
            _parse(
                _merge(
                    "first",
                    "research_group",
                    "group:cnpq:100",
                    ["group:cnpq:101"],
                    at="2026-12-09T10:00:00Z",
                ),
                _merge(
                    "second",
                    "research_group",
                    "group:cnpq:102",
                    ["group:cnpq:100"],
                    at="2026-12-09T11:00:00Z",
                ),
            ),
            _ids(),
        )
    )
    assert out["first"]["outcome"] == out["second"]["outcome"] == "applied"
    assert _rows(db, "SELECT id FROM research_groups") == [(102,)]
    assert sorted(_rows(db, "SELECT * FROM initiative_teams")) == [(40, 102), (41, 102)]


def test_already_merged_is_already_matched_and_writes_nothing(db):
    ids = _ids()
    ids.register_merge("person:h:ana-maria", ["person:lattes:2"])
    before = _rows(db, "SELECT COUNT(*) FROM horizon_merge_log")
    out = _by_op(
        apply_curation_merges(
            db,
            _parse(_merge("m", "person", "person:h:ana-maria", ["person:lattes:2"])),
            ids,
        )
    )
    assert out["m"]["outcome"] == "already_matched"
    assert _rows(db, "SELECT COUNT(*) FROM horizon_merge_log") == before
    assert _rows(db, "SELECT id FROM persons WHERE id = 2") == [(2,)]


def test_missing_records(db):
    out = _by_op(
        apply_curation_merges(
            db,
            _parse(
                _merge("k", "person", "person:gone", ["person:h:ana"]),
                _merge("m", "person", "person:h:ana-maria", ["person:nobody"]),
            ),
            _ids(),
        )
    )
    assert (out["k"]["outcome"], out["k"]["reason"]) == (
        "missing_record",
        "unknown or retired keep_horizon_id",
    )
    assert (out["m"]["outcome"], out["m"]["reason"]) == (
        "missing_record",
        "unknown or retired id: person:nobody",
    )


def test_id_of_another_type_is_invalid(db):
    out = _by_op(
        apply_curation_merges(
            db,
            _parse(_merge("m", "person", "person:h:ana-maria", ["group:cnpq:101"])),
            _ids(),
        )
    )
    assert (out["m"]["outcome"], out["m"]["reason"]) == (
        "invalid",
        "group:cnpq:101 is not a person",
    )


def test_a_failing_merge_is_rolled_back_and_the_next_runs(db):
    ids = CurationIds(
        [
            {
                "entity_type": "person",
                "entity_id": 1,
                "horizon_id": "person:h:ana-maria",
            },
            {"entity_type": "person", "entity_id": 999, "horizon_id": "person:h:ghost"},
            {
                "entity_type": "organization",
                "entity_id": 50,
                "horizon_id": "organization:ufes-completo",
            },
            {
                "entity_type": "organization",
                "entity_id": 51,
                "horizon_id": "organization:ufes",
            },
        ],
        [],
    )
    out = _by_op(
        apply_curation_merges(
            db,
            _parse(
                _merge(
                    "bad",
                    "person",
                    "person:h:ana-maria",
                    ["person:h:ghost"],
                    at="2026-12-09T10:00:00Z",
                ),
                _merge(
                    "good",
                    "organization",
                    "organization:ufes-completo",
                    ["organization:ufes"],
                    at="2026-12-09T11:00:00Z",
                ),
            ),
            ids,
        )
    )
    assert (out["bad"]["outcome"], out["bad"]["reason"]) == (
        "invalid",
        "merge failed: ValueError",
    )
    assert out["good"]["outcome"] == "applied"
    assert _rows(db, "SELECT COUNT(*) FROM persons") == [(3,)]
    assert _rows(db, "SELECT entity_type FROM horizon_merge_log") == [("organization",)]


def test_set_field_operations_are_ignored(db):
    op = {
        "op_id": "s",
        "op": "set_field",
        "entity_type": "person",
        "horizon_id": "person:h:ana",
        "field": "name",
        "old_value": None,
        "new_value": "Ana",
        "reason": "r",
        "author": "a",
        "created_at": "2026-12-09T14:00:00Z",
    }
    assert apply_curation_merges(db, _parse(op), _ids()) == []


# --- Spec 047: the merge holds on the next run (tasks T011, T019) -----------

_IDS_SCHEMA = """
CREATE TABLE horizon_ids (entity_type TEXT, entity_id INTEGER, horizon_id TEXT,
    rule TEXT, natural_key TEXT, parent_horizon_id TEXT);
CREATE TABLE horizon_id_aliases (alias_horizon_id TEXT, horizon_id TEXT,
    reason TEXT, created_at TEXT);
"""


def _redirect_case():
    """Ids as ``assign_horizon_ids`` gives them before the merges: the merged
    records' ids are their name ids, so the redirect can recognise them."""
    from src.core.logic.curation_redirect import (
        organization_candidates,
        person_candidates,
        research_group_candidates,
    )

    merged = {
        "person": person_candidates("Ana M. Lima")[0],
        "organization": organization_candidates(
            "Universidade Federal do Espírito Santo"
        )[0],
        "research_group": research_group_candidates("Grupo A (dup)")[0],
    }
    rows = [
        ("person", 1, "person:lattes:1"),
        ("person", 2, merged["person"]),
        ("person", 3, "person:h:ana"),
        ("organization", 51, "organization:ufes"),
        ("organization", 50, merged["organization"]),
        ("research_group", 100, "group:cnpq:100"),
        ("research_group", 101, merged["research_group"]),
        ("research_group", 102, "group:cnpq:102"),
    ]
    ops = [
        _merge("p", "person", "person:lattes:1", [merged["person"]]),
        _merge("o", "organization", "organization:ufes", [merged["organization"]]),
        _merge("g", "research_group", "group:cnpq:100", [merged["research_group"]]),
    ]
    return merged, rows, ops


def _store_ids(db, rows, merged_ids, keep_of):
    """What ``assign_horizon_ids`` stores after the merges: the kept ids are
    current; each merged id is an alias of its kept id with reason merge."""
    con = sqlite3.connect(db)
    con.executescript(_IDS_SCHEMA.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS"))
    con.execute("DELETE FROM horizon_ids")
    con.execute("DELETE FROM horizon_id_aliases")
    con.executemany(
        "INSERT INTO horizon_ids (entity_type, entity_id, horizon_id) VALUES (?, ?, ?)",
        [r for r in rows if r[2] not in merged_ids],
    )
    con.executemany(
        "INSERT INTO horizon_id_aliases VALUES (?, ?, 'merge', '2026-12-10')",
        [(m, keep_of[m]) for m in merged_ids],
    )
    con.commit()
    con.close()


def _stored_ids(db):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM horizon_ids")]
    aliases = [dict(r) for r in con.execute("SELECT * FROM horizon_id_aliases")]
    con.close()
    return rows, aliases


def _fingerprint(db):
    con = sqlite3.connect(db)
    tables = [
        r[0]
        for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        )
    ]
    out = {t: sorted(map(repr, con.execute(f'SELECT * FROM "{t}"'))) for t in tables}
    con.close()
    return out


def _write_file(tmp_path, ops):
    path = tmp_path / "curations.json"
    path.write_text(json.dumps({"format_version": 1, "operations": ops}))
    return str(path)


def _first_run(db, tmp_path):
    merged, rows, ops = _redirect_case()
    parse = _parse(*ops)
    first = _by_op(
        apply_curation_merges(
            db,
            parse,
            CurationIds(
                [
                    {"entity_type": t, "entity_id": i, "horizon_id": h}
                    for t, i, h in rows
                ],
                [],
            ),
        )
    )
    keep_of = {
        merged["person"]: "person:lattes:1",
        merged["organization"]: "organization:ufes",
        merged["research_group"]: "group:cnpq:100",
    }
    _store_ids(db, rows, set(keep_of), keep_of)
    return merged, ops, parse, first


def test_second_run_redirects_and_writes_nothing(db, tmp_path):
    from src.core.logic.curation_redirect import (
        organization_candidates,
        person_candidates,
        research_group_candidates,
    )
    from src.flows.curation_redirect import load_curation_redirect

    merged, ops, parse, first = _first_run(db, tmp_path)
    assert {o["outcome"] for o in first.values()} == {"applied"}
    before = _fingerprint(db)

    # Next run, ingestion: every merged name resolves to the kept record.
    redirect = load_curation_redirect(db, _write_file(tmp_path, ops))
    assert redirect.lookup("person", person_candidates("Ana M. Lima")) == 1
    assert (
        redirect.lookup(
            "organization",
            organization_candidates("Universidade Federal do Espírito Santo"),
        )
        == 51
    )
    assert (
        redirect.lookup("research_group", research_group_candidates("Grupo A (dup)"))
        == 100
    )

    # Next run, curation step: the merges already hold and nothing is written.
    rows, aliases = _stored_ids(db)
    second = _by_op(apply_curation_merges(db, parse, CurationIds(rows, aliases)))
    assert {o["outcome"] for o in second.values()} == {"already_matched"}
    assert _fingerprint(db) == before


def _entities(db):
    con = sqlite3.connect(db)
    out = {
        "persons": sorted(con.execute("SELECT id, name FROM persons")),
        "organizations": sorted(con.execute("SELECT id, name FROM organizations")),
        "teams": sorted(con.execute("SELECT id, name FROM teams")),
        "ids": sorted(
            con.execute("SELECT entity_type, entity_id, horizon_id FROM horizon_ids")
        ),
        "aliases": sorted(
            con.execute(
                "SELECT alias_horizon_id, horizon_id, reason FROM horizon_id_aliases"
            )
        ),
        "team_members": sorted(
            con.execute("SELECT person_id, team_id FROM team_members")
        ),
        "initiative_teams": sorted(con.execute("SELECT * FROM initiative_teams")),
    }
    con.close()
    return out


def test_a_rebuild_gives_the_same_result(db, tmp_path):
    """Spec 047 (task T019): on a fresh database the redirect is empty, the
    merged records exist and the curation step merges them; the result equals
    the incremental database, and the next pass writes nothing."""
    import shutil

    from src.flows.curation_redirect import load_curation_redirect

    fresh = str(tmp_path / "fresh.db")
    shutil.copy(db, fresh)
    _, _, ops = _redirect_case()
    path = _write_file(tmp_path, ops)
    empty = load_curation_redirect(fresh, path)
    assert all(c["entries"] == 0 for c in empty.counts().values())

    incremental_dir = tmp_path / "inc"
    incremental_dir.mkdir()
    rebuilt_dir = tmp_path / "reb"
    rebuilt_dir.mkdir()
    _, _, parse, first = _first_run(fresh, rebuilt_dir)
    assert {o["outcome"] for o in first.values()} == {"applied"}
    before = _fingerprint(fresh)
    rows, aliases = _stored_ids(fresh)
    again = _by_op(apply_curation_merges(fresh, parse, CurationIds(rows, aliases)))
    assert {o["outcome"] for o in again.values()} == {"already_matched"}
    assert _fingerprint(fresh) == before

    _first_run(db, incremental_dir)
    rows, aliases = _stored_ids(db)
    apply_curation_merges(db, parse, CurationIds(rows, aliases))
    assert _entities(fresh) == _entities(db)
