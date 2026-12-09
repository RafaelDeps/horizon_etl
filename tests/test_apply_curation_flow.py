"""Spec 046: the weekly phase ``apply_curation`` (tasks T016)."""

import json
import sqlite3

import pytest

from src.flows.maintenance import apply_curation as phase
from tests.test_horizon_id_assigner import _assign, _build


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "w.db"
    _build(path, order_seed=1)
    _assign(path)
    return path


def _write(tmp_path, data):
    path = tmp_path / "curations.json"
    path.write_text(
        data if isinstance(data, str) else json.dumps(data), encoding="utf-8"
    )
    return str(path)


def _snapshot(db):
    con = sqlite3.connect(db)
    tables = [
        r[0]
        for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
    ]
    data = {t: con.execute(f"SELECT * FROM {t}").fetchall() for t in tables}
    con.close()
    return data


def _run(tmp_path, db, curation_path):
    outcomes = str(tmp_path / "reports" / "curation_merge_outcomes.json")
    result = phase.apply_curation(curation_path, f"sqlite:///{db}", outcomes)
    return result, json.load(open(outcomes, encoding="utf-8"))


def test_no_file(tmp_path, db):
    before = _snapshot(db)
    result, report = _run(tmp_path, db, str(tmp_path / "none.json"))
    assert report == {"file": {"status": "missing", "reason": None}, "operations": []}
    assert result["file_status"] == "missing"
    assert _snapshot(db) == before


def test_rejected_file(tmp_path, db):
    before = _snapshot(db)
    _, report = _run(tmp_path, db, _write(tmp_path, "{broken"))
    assert report["file"] == {"status": "rejected", "reason": "not valid JSON"}
    assert _snapshot(db) == before


def test_set_field_only_changes_nothing(tmp_path, db, monkeypatch):
    called = []
    monkeypatch.setattr(phase, "_current_ids", lambda *a: called.append(a))
    before = _snapshot(db)
    op = {
        "op_id": "s",
        "op": "set_field",
        "entity_type": "person",
        "horizon_id": "person:h:x",
        "field": "name",
        "old_value": None,
        "new_value": "Nome",
        "reason": "r",
        "author": "a",
        "created_at": "2026-12-09T14:00:00Z",
    }
    _, report = _run(
        tmp_path, db, _write(tmp_path, {"format_version": 1, "operations": [op]})
    )
    assert report["operations"] == []
    assert called == []  # no id derivation without a merge
    assert _snapshot(db) == before


def test_merges_resolve_ids_derived_in_memory(tmp_path, db, monkeypatch):
    seen = {}

    def fake_merges(db_path, parse, ids, person_hooks=()):
        seen["karin"] = ids.resolve("person:lattes:9860697624155451")
        seen["hooks"] = len(person_hooks)
        return [{"op_id": "m", "outcome": "applied"}]

    monkeypatch.setattr(phase, "apply_curation_merges", fake_merges)
    op = {
        "op_id": "m",
        "op": "merge",
        "entity_type": "person",
        "keep_horizon_id": "person:lattes:9860697624155451",
        "merged_horizon_ids": ["person:h:abc"],
        "reason": "r",
        "author": "a",
        "created_at": "2026-12-09T14:00:00Z",
    }
    before = _snapshot(db)
    result, report = _run(
        tmp_path, db, _write(tmp_path, {"format_version": 1, "operations": [op]})
    )
    assert seen["karin"][0] == "person"
    assert seen["karin"][2] == "person:lattes:9860697624155451"
    assert seen["hooks"] == 2
    assert report["operations"] == [{"op_id": "m", "outcome": "applied"}]
    assert result["counts"] == {"applied": 1}
    # The derivation itself wrote nothing.
    assert _snapshot(db) == before


def test_an_unexpected_error_never_raises(tmp_path, db, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("x")

    monkeypatch.setattr(phase, "apply_curation_merges", boom)
    op = {
        "op_id": "m",
        "op": "merge",
        "entity_type": "person",
        "keep_horizon_id": "person:a",
        "merged_horizon_ids": ["person:b"],
        "reason": "r",
        "author": "a",
        "created_at": "2026-12-09T14:00:00Z",
    }
    result, report = _run(
        tmp_path, db, _write(tmp_path, {"format_version": 1, "operations": [op]})
    )
    assert result["error"] == "RuntimeError"
    assert report["operations"] == []
