"""Spec 047: every ingestion call site that can create a person, an
organization or a research group resolves a curated merged identity to the
kept record and creates nothing (contracts/curation-redirect.md section 3)."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest

from src.core.logic import researcher_resolution
from src.core.logic.curation_redirect import (
    CurationRedirect,
    clear_active_redirect,
    organization_candidates,
    person_candidates,
    research_group_candidates,
    set_active_redirect,
)
from src.core.logic.curation_rules import parse_curations
from src.core.logic.horizon_identity import person_reference_key

KOMATI = "Karin Satie Komati"
KOMATTI = "Karin Satie Komatti"
UFES_LONG = "Universidade Federal do Espí­rito Santo, UFES, Brasil"
GROUP_MERGED = "Grupo de Pesquisa em Visao Computacional"


def _merge(op_id, entity_type, keep, merged):
    return {
        "op_id": op_id,
        "op": "merge",
        "entity_type": entity_type,
        "keep_horizon_id": keep,
        "merged_horizon_ids": merged,
        "reason": "same record",
        "author": "curator",
        "created_at": "2026-12-09T14:00:00Z",
    }


@pytest.fixture
def redirect():
    """Person 10 (Komati), organization 20 and group 30 kept; the merged
    identities are the ids the merged names would get."""
    ops = [
        _merge("m1", "person", "person:lattes:1", person_candidates(KOMATTI)),
        _merge("m1b", "person", "person:lattes:1", ["person:lattes:2222222222222222"]),
        _merge(
            "m2",
            "organization",
            "organization:ufes",
            organization_candidates(UFES_LONG),
        ),
        _merge(
            "m3",
            "research_group",
            "group:cnpq:X",
            research_group_candidates(GROUP_MERGED),
        ),
    ]
    ids = [
        {"entity_type": "person", "entity_id": 10, "horizon_id": "person:lattes:1"},
        {
            "entity_type": "organization",
            "entity_id": 20,
            "horizon_id": "organization:ufes",
        },
        {
            "entity_type": "research_group",
            "entity_id": 30,
            "horizon_id": "group:cnpq:X",
        },
    ]
    parse = parse_curations(json.dumps({"format_version": 1, "operations": ops}))
    built = CurationRedirect.build(parse, ids, [], lambda t, i: True)
    set_active_redirect(built)
    yield built
    clear_active_redirect()


@pytest.fixture(autouse=True)
def _clear():
    clear_active_redirect()
    yield
    clear_active_redirect()


# --- T007: PersonMatcher -----------------------------------------------------


def _person_matcher(existing):
    from src.core.logic.person_matcher import PersonMatcher

    controller = MagicMock()
    controller.get_by_id.side_effect = lambda pid: existing.get(pid)
    controller.create_person.side_effect = lambda name, emails: SimpleNamespace(
        id=99, name=name, emails=emails, identification_id=None
    )
    return PersonMatcher(controller), controller


def test_person_matcher_returns_the_kept_person(redirect):
    kept = SimpleNamespace(id=10, name=KOMATI, emails=[], identification_id=None)
    matcher, controller = _person_matcher({10: kept})
    assert matcher.match_or_create(KOMATTI) is kept
    assert matcher.match_or_create(KOMATTI) is kept
    controller.create_person.assert_not_called()
    assert controller.get_by_id.call_count == 1  # the second call hits the cache
    assert redirect.counts()["person"]["used"] == 1


def test_person_matcher_without_redirect_creates_as_today():
    matcher, controller = _person_matcher({})
    created = matcher.match_or_create(KOMATTI)
    assert created.id == 99
    controller.create_person.assert_called_once()


def test_person_matcher_falls_back_when_the_kept_person_cannot_be_loaded(redirect):
    matcher, controller = _person_matcher({})
    assert matcher.match_or_create(KOMATTI).id == 99


def test_person_matcher_records_the_kept_reference(redirect, monkeypatch):
    from src.core.logic import document_skip

    kept = SimpleNamespace(id=10, name=KOMATI, emails=[], identification_id=None)
    matcher, _ = _person_matcher({10: kept})
    recorded = []
    monkeypatch.setattr(document_skip, "current", lambda: object())
    monkeypatch.setattr(
        document_skip, "document_reference", lambda *args: recorded.append(args)
    )
    monkeypatch.setattr(document_skip, "carry", lambda *args: None)
    matcher.match_or_create(KOMATTI)
    assert recorded[-1][2] == person_reference_key(KOMATI)


# --- T008: resolve_or_create_researcher -------------------------------------


def _no_create(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("a merged researcher must not be created")

    monkeypatch.setattr(
        researcher_resolution, "create_researcher_with_resume_fallback", fail
    )


def test_researcher_merged_name_returns_the_kept_one(redirect, monkeypatch):
    _no_create(monkeypatch)
    kept = SimpleNamespace(id=10, name=KOMATI, identification_id="1")
    other = SimpleNamespace(id=11, name="Outra Pessoa", identification_id=None)
    ctrl = MagicMock()
    found = researcher_resolution.resolve_or_create_researcher(
        ctrl, [other, kept], name=KOMATTI
    )
    assert found is kept
    ctrl.get_by_id.assert_not_called()


def test_researcher_merged_lattes_id_loads_the_kept_one(redirect, monkeypatch):
    _no_create(monkeypatch)
    kept = SimpleNamespace(id=10, name=KOMATI, identification_id="1")
    ctrl = MagicMock()
    ctrl.get_by_id.return_value = kept
    found = researcher_resolution.resolve_or_create_researcher(
        ctrl, [], name="Nome Qualquer", identification_id="2222222222222222"
    )
    assert found is kept
    ctrl.get_by_id.assert_called_once_with(10)


def test_researcher_not_merged_follows_today_path(redirect, monkeypatch):
    created = SimpleNamespace(id=50, name="Outra Pessoa", identification_id=None)
    monkeypatch.setattr(
        researcher_resolution,
        "create_researcher_with_resume_fallback",
        lambda *a, **k: created,
    )
    found = researcher_resolution.resolve_or_create_researcher(
        MagicMock(), [], name="Outra Pessoa"
    )
    assert found is created


# --- T009: EntityManager.ensure_organization --------------------------------


def _entity_manager(orgs):
    from src.core.logic.entity_manager import EntityManager

    manager = EntityManager.__new__(EntityManager)
    manager.uni_controller = MagicMock()
    manager.uni_controller.get_all.return_value = orgs
    manager.uni_controller.create_university.return_value = SimpleNamespace(id=77)
    return manager


def test_organization_merged_name_returns_the_kept_id(redirect):
    manager = _entity_manager([SimpleNamespace(id=20, name="UFES", short_name=None)])
    assert manager.ensure_organization(name=UFES_LONG) == 20
    manager.uni_controller.create_university.assert_not_called()


def test_organization_not_merged_follows_today_path(redirect):
    manager = _entity_manager([SimpleNamespace(id=20, name="UFES", short_name=None)])
    assert manager.ensure_organization(name="UFES") == 20
    assert manager.ensure_organization(name="Outra Universidade") == 77


def test_organization_kept_row_missing_creates_as_today(redirect):
    manager = _entity_manager([])
    assert manager.ensure_organization(name=UFES_LONG) == 77


# --- T010: research group sites ---------------------------------------------


def _group_loader(groups, kept):
    from src.core.logic.research_group_loader import ResearchGroupLoader

    loader = ResearchGroupLoader.__new__(ResearchGroupLoader)
    loader.document_skip = None
    loader._existing_groups_map = {}
    loader._area_cache = {}
    loader._campus_cache = {}
    loader._report_date = None
    loader.rg_ctrl = MagicMock()
    loader.rg_ctrl.get_all.return_value = groups
    loader.rg_ctrl.get_by_id.side_effect = lambda gid: kept if gid == 30 else None
    loader.rg_ctrl.create_research_group.return_value = SimpleNamespace(
        id=88, name="new", cnpq_url=None
    )
    loader.mapping_strategy = MagicMock()
    loader.mapping_strategy.map_row.side_effect = lambda row: {
        "name": row["name"],
        "short_name": None,
        "campus_name": "Serra",
        "area_name": None,
        "site_url": row.get("site"),
        "leaders_raw": None,
    }
    loader.mapping_strategy.parse_leaders.return_value = []
    loader.ensure_leader_role = lambda: None
    loader.ensure_organization = lambda: 1
    loader.ensure_campus = lambda name, org: 5
    return loader


def _run_loader(loader, monkeypatch, rows):
    monkeypatch.setattr(pd, "read_excel", lambda path: pd.DataFrame(rows))
    loader.process_file("groups.xlsx")


def test_group_loader_uses_the_kept_group(redirect, monkeypatch):
    kept = SimpleNamespace(id=30, name="Grupo VC", cnpq_url="http://kept")
    loader = _group_loader([kept], kept)
    _run_loader(loader, monkeypatch, [{"name": GROUP_MERGED, "site": "http://merged"}])
    loader.rg_ctrl.create_research_group.assert_not_called()
    # The kept record's value wins (FR-003a): its URL is not overwritten.
    loader.rg_ctrl.update.assert_not_called()
    assert kept.cnpq_url == "http://kept"


def test_group_loader_fills_an_empty_url_of_the_kept_group(redirect, monkeypatch):
    kept = SimpleNamespace(id=30, name="Grupo VC", cnpq_url=None)
    loader = _group_loader([kept], kept)
    _run_loader(loader, monkeypatch, [{"name": GROUP_MERGED, "site": "http://merged"}])
    loader.rg_ctrl.create_research_group.assert_not_called()
    assert kept.cnpq_url == "http://merged"


def test_group_loader_not_merged_creates_as_today(redirect, monkeypatch):
    loader = _group_loader([], None)
    _run_loader(loader, monkeypatch, [{"name": "Grupo Novo", "site": None}])
    loader.rg_ctrl.create_research_group.assert_called_once()


def _linker(groups, kept):
    from src.core.logic.initiative_linker import InitiativeLinker

    linker = InitiativeLinker.__new__(InitiativeLinker)
    linker.rg_controller = MagicMock()
    linker.rg_controller.get_all.return_value = groups
    linker.rg_controller.get_by_id.side_effect = lambda gid: kept if gid == 30 else None
    linker.rg_controller.create_research_group.return_value = SimpleNamespace(
        id=88, name="new"
    )
    linker.entity_manager = MagicMock()
    linker.entity_manager.resolve_campus.return_value = 5
    linker.linked = []
    linker._link_initiative_to_group_team = (
        lambda ini, group, name: linker.linked.append(group)
    )
    linker._populate_group_members = lambda *args: None
    return linker


def test_initiative_linker_uses_the_kept_group(redirect):
    kept = SimpleNamespace(id=30, name="Grupo VC")
    linker = _linker([kept], kept)
    linker.link_research_group(SimpleNamespace(id=1), GROUP_MERGED, {}, "Serra", 1)
    linker.rg_controller.create_research_group.assert_not_called()
    assert linker.linked == [kept]


def test_initiative_linker_not_merged_creates_as_today(redirect):
    linker = _linker([], None)
    linker.link_research_group(SimpleNamespace(id=1), "Grupo Novo", {}, "Serra", 1)
    linker.rg_controller.create_research_group.assert_called_once()


# --- T017: the ingestion flows activate the redirect ------------------------


def test_with_curation_redirect_activates_and_logs_even_on_failure(monkeypatch):
    from src.flows import curation_redirect as loader

    calls = []
    monkeypatch.setattr(
        loader, "activate_curation_redirect", lambda: calls.append("on")
    )
    monkeypatch.setattr(
        loader, "log_curation_redirect_counts", lambda phase: calls.append(phase)
    )

    @loader.with_curation_redirect("demo")
    def ok(x, y=2):
        calls.append("run")
        return x + y

    @loader.with_curation_redirect("boom")
    def boom():
        raise RuntimeError("x")

    assert ok(1) == 3
    with pytest.raises(RuntimeError):
        boom()
    assert calls == ["on", "run", "demo", "on", "boom"]


@pytest.mark.parametrize(
    "module,name",
    [
        ("src.flows.sigpesq.all", "ingest_sigpesq_flow"),
        ("src.flows.cnpq.groups", "sync_cnpq_groups_flow"),
        ("src.flows.lattes.projects", "ingest_lattes_projects_flow"),
        ("src.flows.lattes.advisorships", "ingest_lattes_advisorships_flow"),
        ("src.flows.sigpesq.enrich_projects", "enrich_projects_flow"),
    ],
)
def test_each_ingestion_flow_uses_the_redirect(module, name):
    import importlib

    flow = getattr(importlib.import_module(module), name)
    fn = getattr(flow, "fn", flow)
    assert getattr(fn, "__wrapped__", None) is not None
    assert fn.__code__.co_filename.endswith("src/flows/curation_redirect.py")
