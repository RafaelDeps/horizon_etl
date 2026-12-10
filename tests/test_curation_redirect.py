"""Spec 047: the curated redirect (contracts/curation-redirect.md sections 1,
2 and 5)."""

import json
import sqlite3

import pytest

from src.core.logic.curation_redirect import (
    CurationRedirect,
    active_redirect,
    clear_active_redirect,
    organization_candidates,
    person_candidates,
    research_group_candidates,
    set_active_redirect,
)
from src.core.logic.curation_rules import parse_curations
from src.core.logic.horizon_identity import (
    hash12,
    person_decision,
    reference_decision,
    research_group_decision,
)

KOMATTI = "Karin Satie Komatti"
UFES_LONG = "Universidade Federal do Espí­rito Santo, UFES, Brasil"


@pytest.fixture(autouse=True)
def _no_active_redirect():
    clear_active_redirect()
    yield
    clear_active_redirect()


def _merge(op_id, entity_type, keep, merged, at="2026-12-09T14:00:00Z"):
    return {
        "op_id": op_id,
        "op": "merge",
        "entity_type": entity_type,
        "keep_horizon_id": keep,
        "merged_horizon_ids": merged,
        "reason": "same record",
        "author": "curator",
        "created_at": at,
    }


def _parse(*ops):
    return parse_curations(json.dumps({"format_version": 1, "operations": list(ops)}))


def _ids(*rows):
    return [{"entity_type": t, "entity_id": i, "horizon_id": h} for t, i, h in rows]


def _build(parse, ids=(), aliases=(), exists=lambda t, i: True):
    return CurationRedirect.build(parse, list(ids), list(aliases), exists)


PERSON_IDS = _ids(("person", 10, "person:lattes:1"))


# --- section 1: lookup ------------------------------------------------------


def test_merged_id_resolves_to_the_kept_row():
    r = _build(
        _parse(_merge("m1", "person", "person:lattes:1", ["person:h:aaa"])), PERSON_IDS
    )
    assert r.lookup("person", ["person:h:aaa"]) == 10
    assert r.lookup("person", ["person:h:zzz", "person:h:aaa"]) == 10
    assert r.lookup("person", ["person:h:zzz"]) is None


def test_an_alias_of_a_merged_id_resolves_too():
    aliases = [
        {
            "alias_horizon_id": "person:h:old",
            "horizon_id": "person:h:aaa",
            "reason": "x",
        }
    ]
    r = _build(
        _parse(_merge("m1", "person", "person:lattes:1", ["person:h:aaa"])),
        PERSON_IDS,
        aliases,
    )
    assert r.lookup("person", ["person:h:old"]) == 10


def test_a_chain_ends_on_the_last_kept_record():
    ids = _ids(("person", 10, "person:lattes:1"), ("person", 11, "person:h:bbb"))
    r = _build(
        _parse(
            _merge(
                "m1", "person", "person:h:bbb", ["person:h:aaa"], "2026-12-09T10:00:00Z"
            ),
            _merge(
                "m2",
                "person",
                "person:lattes:1",
                ["person:h:bbb"],
                "2026-12-09T11:00:00Z",
            ),
        ),
        ids,
    )
    assert r.lookup("person", ["person:h:aaa"]) == 10
    assert r.lookup("person", ["person:h:bbb"]) == 10


@pytest.mark.parametrize(
    "ids,aliases",
    [
        ([], []),  # unknown kept id
        (
            [],
            [
                {
                    "alias_horizon_id": "person:lattes:1",
                    "horizon_id": None,
                    "reason": "x",
                }
            ],
        ),  # retired
        (_ids(("organization", 10, "person:lattes:1")), []),  # another type
    ],
)
def test_an_unresolved_kept_id_gives_no_entry(ids, aliases):
    r = _build(
        _parse(_merge("m1", "person", "person:lattes:1", ["person:h:aaa"])),
        ids,
        aliases,
    )
    assert r.lookup("person", ["person:h:aaa"]) is None
    assert r.counts()["person"]["entries"] == 0


def test_a_kept_row_that_no_longer_exists_gives_none():
    r = _build(
        _parse(_merge("m1", "person", "person:lattes:1", ["person:h:aaa"])),
        PERSON_IDS,
        exists=lambda t, i: False,
    )
    assert r.lookup("person", ["person:h:aaa"]) is None


def test_invalid_and_set_field_operations_are_ignored():
    set_field = {
        "op_id": "s1",
        "op": "set_field",
        "entity_type": "person",
        "horizon_id": "person:h:aaa",
        "field": "campus",
        "old_value": None,
        "new_value": "campus:serra",
        "reason": "campus",
        "author": "curator",
        "created_at": "2026-12-09T14:00:00Z",
    }
    into_itself = _merge("m1", "person", "person:lattes:1", ["person:lattes:1"])
    r = _build(_parse(set_field, into_itself), PERSON_IDS)
    assert r.lookup("person", ["person:h:aaa"]) is None
    assert r.lookup("person", ["person:lattes:1"]) is None


def test_each_entity_type_resolves_only_its_own_ids():
    ids = _ids(
        ("person", 10, "person:lattes:1"),
        ("organization", 20, "organization:ufes"),
        ("research_group", 30, "group:cnpq:X"),
    )
    r = _build(
        _parse(
            _merge("m1", "person", "person:lattes:1", ["person:h:aaa"]),
            _merge(
                "m2",
                "organization",
                "organization:ufes",
                ["organization:universidade-federal-do-espirito-santo-ufes-brasil"],
            ),
            _merge("m3", "research_group", "group:cnpq:X", ["group:sigpesq:h:ccc"]),
        ),
        ids,
    )
    org = "organization:universidade-federal-do-espirito-santo-ufes-brasil"
    assert r.lookup("organization", [org]) == 20
    assert r.lookup("research_group", ["group:sigpesq:h:ccc"]) == 30
    assert r.lookup("person", [org]) is None
    assert r.lookup("organization", ["person:h:aaa"]) is None


def test_the_kept_id_itself_is_not_an_entry():
    r = _build(
        _parse(_merge("m1", "person", "person:lattes:1", ["person:h:aaa"])), PERSON_IDS
    )
    assert r.lookup("person", ["person:lattes:1"]) is None


@pytest.mark.parametrize(
    "text", [None, "not json", '{"format_version": 1, "operations": []}']
)
def test_no_file_or_an_empty_one_gives_an_empty_redirect(text):
    r = _build(parse_curations(text), PERSON_IDS)
    assert r.lookup("person", ["person:h:aaa"]) is None
    assert all(c == {"entries": 0, "used": 0} for c in r.counts().values())


def test_no_stored_ids_gives_an_empty_redirect():
    r = _build(_parse(_merge("m1", "person", "person:lattes:1", ["person:h:aaa"])))
    assert r.lookup("person", ["person:h:aaa"]) is None


def test_counts_entries_and_uses():
    r = _build(
        _parse(
            _merge("m1", "person", "person:lattes:1", ["person:h:aaa", "person:h:bbb"])
        ),
        PERSON_IDS,
    )
    assert r.counts()["person"] == {"entries": 2, "used": 0}
    r.lookup("person", ["person:h:aaa"])
    r.lookup("person", ["person:h:zzz"])
    assert r.counts()["person"] == {"entries": 2, "used": 1}


@pytest.mark.parametrize("candidates", [None, "person:h:aaa", [None], [1]])
def test_lookup_never_raises(candidates):
    r = _build(
        _parse(_merge("m1", "person", "person:lattes:1", ["person:h:aaa"])), PERSON_IDS
    )
    assert r.lookup("person", candidates) is None
    assert r.lookup(None, ["person:h:aaa"]) is None


def test_active_redirect_defaults_to_an_empty_one():
    assert active_redirect().lookup("person", ["person:h:aaa"]) is None
    r = _build(
        _parse(_merge("m1", "person", "person:lattes:1", ["person:h:aaa"])), PERSON_IDS
    )
    set_active_redirect(r)
    assert active_redirect().lookup("person", ["person:h:aaa"]) == 10
    clear_active_redirect()
    assert active_redirect().lookup("person", ["person:h:aaa"]) is None


# --- candidate helpers -------------------------------------------------------


def test_person_candidates_equal_the_horizon_ids():
    by_name = person_decision({"id": 1, "name": KOMATTI, "cnpq_url": None}).candidates[
        0
    ]
    assert person_candidates(KOMATTI) == [by_name]
    assert person_candidates("karin satie KOMATTI") == [by_name]
    assert person_candidates(KOMATTI, "1234567890123456") == [
        by_name,
        "person:lattes:1234567890123456",
    ]
    assert person_candidates(KOMATTI, "not-an-id") == [by_name]
    assert person_candidates("") == [] and person_candidates("   ") == []
    assert person_candidates(None) == []


def test_organization_candidates_equal_the_horizon_ids():
    expected = reference_decision(
        "organization", {"id": 1, "name": UFES_LONG}
    ).horizon_id
    assert organization_candidates(UFES_LONG) == [expected]
    assert organization_candidates("") == []


def test_research_group_candidates_equal_the_horizon_ids():
    url = "http://dgp.cnpq.br/dgp/espelhogrupo/1234567890123456"
    decision = research_group_decision({"id": 1, "name": "Grupo X", "cnpq_url": url})
    by_name = f"group:sigpesq:h:{hash12('Grupo X')}"
    assert by_name in decision.candidates
    assert research_group_candidates("Grupo X") == [by_name]
    with_url = research_group_candidates("Grupo X", url)
    assert with_url[0] == by_name
    assert decision.horizon_id in with_url
    assert research_group_candidates("") == []


# --- section 2 and 5: loader -------------------------------------------------


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "horizon.db"
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE persons (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE organizations (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE research_groups (id INTEGER PRIMARY KEY, cnpq_url TEXT);
        CREATE TABLE horizon_ids (entity_type TEXT, entity_id INTEGER,
            horizon_id TEXT, rule TEXT, natural_key TEXT, parent_horizon_id TEXT);
        CREATE TABLE horizon_id_aliases (alias_horizon_id TEXT, horizon_id TEXT,
            reason TEXT, created_at TEXT);
        INSERT INTO persons VALUES (10, 'Karin Satie Komati');
        INSERT INTO horizon_ids VALUES
            ('person', 10, 'person:lattes:1', 'lattes_id', NULL, NULL);
        """
    )
    con.commit()
    con.close()
    return str(path)


def _file(tmp_path, *ops):
    path = tmp_path / "curations.json"
    path.write_text(json.dumps({"format_version": 1, "operations": list(ops)}))
    return str(path)


def test_loader_builds_from_the_file_and_the_tables(tmp_path, db):
    from src.flows.curation_redirect import load_curation_redirect

    merged = person_candidates(KOMATTI)[0]
    path = _file(tmp_path, _merge("m1", "person", "person:lattes:1", [merged]))
    r = load_curation_redirect(db, path)
    assert r.lookup("person", person_candidates(KOMATTI)) == 10


def test_loader_checks_that_the_kept_row_exists(tmp_path, db):
    from src.flows.curation_redirect import load_curation_redirect

    con = sqlite3.connect(db)
    con.execute("DELETE FROM persons")
    con.commit()
    con.close()
    merged = person_candidates(KOMATTI)[0]
    path = _file(tmp_path, _merge("m1", "person", "person:lattes:1", [merged]))
    assert load_curation_redirect(db, path).lookup("person", [merged]) is None


def test_loader_never_raises(tmp_path, db):
    from src.flows.curation_redirect import load_curation_redirect

    bad = tmp_path / "bad.json"
    bad.write_text("not json")
    no_tables = tmp_path / "empty.db"
    sqlite3.connect(no_tables).close()
    path = _file(tmp_path, _merge("m1", "person", "person:lattes:1", ["person:h:aaa"]))
    for db_path, curation_path in [
        (db, str(tmp_path / "missing.json")),
        (db, str(bad)),
        (str(no_tables), path),
        (str(tmp_path / "nowhere" / "x.db"), path),
    ]:
        r = load_curation_redirect(db_path, curation_path)
        assert r.lookup("person", ["person:h:aaa"]) is None


def test_loader_caches_per_process(tmp_path, db, monkeypatch):
    from src.flows import curation_redirect as loader

    path = _file(tmp_path, _merge("m1", "person", "person:lattes:1", ["person:h:aaa"]))
    reads = []
    real = loader._read_text
    monkeypatch.setattr(loader, "_read_text", lambda p: reads.append(p) or real(p))
    first = loader.load_curation_redirect(db, path)
    second = loader.load_curation_redirect(db, path)
    assert first is second and len(reads) == 1


def test_activate_and_log_hold_counts_only(tmp_path, db):
    from loguru import logger

    from src.flows.curation_redirect import (
        activate_curation_redirect,
        log_curation_redirect_counts,
    )

    merged = person_candidates(KOMATTI)[0]
    path = _file(tmp_path, _merge("m1", "person", "person:lattes:1", [merged]))
    activate_curation_redirect(db, path)
    assert active_redirect().lookup("person", person_candidates(KOMATTI)) == 10
    lines = []
    handler = logger.add(lines.append, format="{message}")
    try:
        log_curation_redirect_counts("sigpesq")
    finally:
        logger.remove(handler)
    text = "".join(lines)
    assert "curation redirect" in text and "person entries=1 used=1" in text
    assert "Komat" not in text and "person:" not in text.replace("person entries", "")


def test_a_merge_removed_from_the_file_stops_redirecting():
    """Task T021 (FR-008): the stored aliases still map the old id to the kept
    record, but without the operation in the file nothing is redirected."""
    aliases = [
        {
            "alias_horizon_id": "person:h:aaa",
            "horizon_id": "person:lattes:1",
            "reason": "merge",
        }
    ]
    other = _merge("m2", "person", "person:lattes:1", ["person:h:zzz"])
    r = _build(_parse(other), PERSON_IDS, aliases)
    assert r.lookup("person", ["person:h:aaa"]) is None
    assert r.lookup("person", ["person:h:zzz"]) == 10
