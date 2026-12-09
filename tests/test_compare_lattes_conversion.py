"""Spec 043: the local comparison script, run on the synthetic fixture only."""

import io
import json

from src.scripts.compare_lattes_conversion import compare_documents, main, run
from tests.lattes_api_fakes import FIXTURE_ID, FIXTURES, write_fake_bundle

EXPECTED = json.loads((FIXTURES / FIXTURE_ID / "expected.json").read_text("utf-8"))


def test_equal_documents_have_no_differences():
    counts = compare_documents(EXPECTED, EXPECTED)
    assert counts["informacoes_pessoais"]["equal"] == 5
    assert all(v["only_old"] == 0 and v["only_new"] == 0 for v in counts.values())
    assert counts["artigos_periodicos"]["equal"] == 2
    assert counts["orientacoes"]["equal"] == 14


def test_a_changed_title_is_counted_on_both_sides():
    old = json.loads(json.dumps(EXPECTED))
    old["producao_bibliografica"]["artigos_periodicos"][0]["titulo"] = "Outro"
    shown = []
    counts = compare_documents(old, EXPECTED, shown)
    assert counts["artigos_periodicos"] == {"equal": 1, "only_old": 1, "only_new": 1}
    assert len(shown) == 2


def _setup(tmp_path):
    cache = tmp_path / "cache"
    write_fake_bundle(cache, FIXTURE_ID)
    old = tmp_path / "old"
    old.mkdir()
    (old / f"00_Pessoa-Exemplo-Um_{FIXTURE_ID}.json").write_text(
        json.dumps(EXPECTED), encoding="utf-8"
    )
    return cache, old


def test_run_prints_counts_and_no_values_by_default(tmp_path):
    cache, old = _setup(tmp_path)
    out = io.StringIO()
    assert run(cache, old, out=out) == 0
    text = out.getvalue()
    assert "curricula compared=1 edited_since=0 without_new_bundle=0" in text
    assert "artigos_periodicos: equal=2 only_old=0 only_new=0" in text
    assert "Pessoa Exemplo" not in text  # no values unless --show


def test_a_cv_edited_since_is_reported_apart(tmp_path):
    cache, old = _setup(tmp_path)
    older = json.loads(json.dumps(EXPECTED))
    older["informacoes_pessoais"]["atualizacao_cv"] = "01/01/2020"
    (old / f"00_Pessoa-Exemplo-Um_{FIXTURE_ID}.json").write_text(
        json.dumps(older), encoding="utf-8"
    )
    out = io.StringIO()
    run(cache, old, out=out)
    assert "compared=0 edited_since=1" in out.getvalue()


def test_a_missing_bundle_is_counted(tmp_path):
    _, old = _setup(tmp_path)
    out = io.StringIO()
    run(tmp_path / "empty-cache", old, out=out)
    assert "without_new_bundle=1" in out.getvalue()


def test_main_writes_nothing_under_the_exports_or_reports(
    tmp_path, monkeypatch, capsys
):
    cache, old = _setup(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert main(["--cache", str(cache), "--old", str(old)]) == 0
    assert "compared=1" in capsys.readouterr().out
    assert not (tmp_path / "data").exists()
