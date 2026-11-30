"""Spec 044: technical and patent productions are matched by the normalized
title, year and type, so one production is stored once."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from src.flows.lattes.projects import (
    _find_production,
    ingest_technical_productions_task,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as con:
        con.execute(
            text(
                "CREATE TABLE research_productions (id INTEGER PRIMARY KEY, "
                "title TEXT, year INTEGER, production_type_id INTEGER)"
            )
        )
        con.execute(
            text("CREATE TABLE production_types (id INTEGER PRIMARY KEY, name TEXT)")
        )
        con.execute(
            text(
                "CREATE TABLE production_authors (production_id INTEGER, "
                "researcher_id INTEGER)"
            )
        )
    db = sessionmaker(bind=engine)()
    yield db
    db.close()


def _add(session, row_id, title, year, type_id=1):
    session.execute(
        text(
            "INSERT INTO research_productions (id, title, year, production_type_id) "
            "VALUES (:i, :t, :y, :p)"
        ),
        {"i": row_id, "t": title, "y": year, "p": type_id},
    )
    session.commit()


def test_title_differing_in_case_accents_or_punctuation_matches(session):
    _add(session, 1, "Sistema Exemplo: Versão 2", 2020)

    assert _find_production(session, "SISTEMA EXEMPLO - VERSAO 2", 2020, 1) == 1
    assert _find_production(session, "sistema exemplo versao 2.", 2020, 1) == 1


def test_the_lowest_id_wins(session):
    _add(session, 5, "Processo Exemplo", 2020)
    _add(session, 3, "processo exemplo.", 2020)

    assert _find_production(session, "Processo Exemplo", 2020, 1) == 3


def test_other_year_or_type_does_not_match(session):
    _add(session, 1, "Processo Exemplo", 2020, 1)

    assert _find_production(session, "Processo Exemplo", 2021, 1) is None
    assert _find_production(session, "Processo Exemplo", 2020, 2) is None


def test_a_title_that_normalizes_to_empty_never_matches(session):
    _add(session, 1, "...", 2020)
    _add(session, 2, "   ", 2020)

    for title in ("", "   ", "...", None):
        assert _find_production(session, title, 2020, 1) is None


def test_no_fuzzy_prefix_or_containment_match(session):
    _add(session, 1, "Processo Exemplo Completo", 2020)

    assert _find_production(session, "Processo Exemplo", 2020, 1) is None
    assert _find_production(session, "Processo Exemplo Completo Dois", 2020, 1) is None


# -- the ingest task ------------------------------------------------------------


def _run(session, productions, researcher_id):
    """Runs the task with real SQL on the in-memory schema; the controllers
    are stubbed: create_production inserts a row."""

    def create_production(title, year, production_type_id):
        cur = session.execute(
            text(
                "INSERT INTO research_productions (title, year, production_type_id) "
                "VALUES (:t, :y, :p)"
            ),
            {"t": title, "y": year, "p": production_type_id},
        )
        session.commit()
        return SimpleNamespace(id=cur.lastrowid)

    type_ctrl = MagicMock()
    type_ctrl.get_all.return_value = [
        SimpleNamespace(id=1, name="Software"),
        SimpleNamespace(id=2, name="Patente"),
    ]
    prod_ctrl = MagicMock()
    prod_ctrl.create_production.side_effect = create_production
    with (
        patch(
            "src.flows.lattes.projects.ProductionTypeController",
            return_value=type_ctrl,
        ),
        patch(
            "src.flows.lattes.projects.ResearchProductionController",
            return_value=prod_ctrl,
        ),
        patch("src.flows.lattes.projects.carry"),
        patch("src.flows.lattes.projects.mark_partial"),
    ):
        ingest_technical_productions_task(
            productions,
            SimpleNamespace(id=researcher_id, name="Pessoa Exemplo"),
            session,
        )


def _count(session, table):
    return session.execute(text(f"SELECT count(*) FROM {table}")).scalar()


def _item(title, year=2020, kind="Software"):
    return {"title": title, "year": year, "production_type": kind}


def test_two_authors_with_differently_typed_titles_share_one_production(session):
    _run(session, [_item("Sistema Exemplo: Versão 2")], 1)
    _run(session, [_item("SISTEMA EXEMPLO - VERSAO 2")], 2)

    assert _count(session, "research_productions") == 1
    assert _count(session, "production_authors") == 2


def test_other_year_or_type_makes_another_production(session):
    _run(session, [_item("Processo Exemplo")], 1)
    _run(session, [_item("Processo Exemplo", year=2021)], 2)
    _run(session, [_item("Processo Exemplo", kind="Patente")], 3)

    assert _count(session, "research_productions") == 3


def test_one_cv_listing_the_title_twice_links_the_author_once(session):
    _run(session, [_item("Processo exemplo"), _item("Processo Exemplo.")], 1)

    assert _count(session, "research_productions") == 1
    assert _count(session, "production_authors") == 1


def test_blank_titles_create_a_production_each_time(session):
    _run(session, [_item("..."), _item("...")], 1)

    assert _count(session, "research_productions") == 2


def test_a_rerun_for_the_same_author_writes_nothing(session):
    items = [_item("Processo Exemplo")]
    _run(session, items, 1)
    _run(session, items, 1)

    assert _count(session, "research_productions") == 1
    assert _count(session, "production_authors") == 1
