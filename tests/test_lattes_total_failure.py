"""Spec 043, US2: a download phase where every attempt failed is loud (exit 1,
Failed flow), after the stored copies were converted, and stays non-critical."""

import json
import os
import sys

import pytest
from loguru import logger

import src.flows.lattes.download as download
from src.adapters.sources.lattes_api_client import LattesApiClient as RealClient
from src.core.logic.raw_rotation import is_total_failure
from src.core.ports.lattes_source import LattesDownloadError
from src.flows.lattes.download import LattesTotalFailure, download_lattes_flow
from tests.lattes_api_fakes import MultiCvSession, fake_downloader, write_fake_bundle

ID_A = "1000000000000001"
ID_B = "1000000000000002"
ID_C = "1000000000000003"


# -- the rule ------------------------------------------------------------------------


def _counts(new=0, refreshed=0, failed=0, **extra):
    return {"new": new, "refreshed": refreshed, "failed": failed, **extra}


def test_all_failed_is_a_total_failure():
    assert is_total_failure(_counts(failed=7))


def test_all_failed_with_an_early_stop_is_still_a_total_failure():
    assert is_total_failure(_counts(failed=5, stopped=430, stopped_ids=["x"]))


def test_a_failed_refresh_with_nothing_else_is_a_total_failure():
    assert is_total_failure(_counts(failed=2, reused_after_failure=2, reused=9))


def test_everything_reused_is_not_a_total_failure():
    assert not is_total_failure(_counts(reused=435))


def test_some_failed_some_succeeded_is_not_a_total_failure():
    assert not is_total_failure(_counts(new=1, failed=6))
    assert not is_total_failure(_counts(refreshed=1, failed=6))


def test_nothing_attempted_is_not_a_total_failure():
    assert not is_total_failure(_counts())
    assert not is_total_failure(_counts(stopped=3, stopped_ids=["a", "b", "c"]))


def test_counts_of_rotate_lattes_downloads_have_the_shape_the_rule_reads(tmp_path):
    from src.adapters.sources.raw_store import JsonDownloadManifest
    from src.flows.lattes.download import rotate_lattes_downloads

    def always_fails(lattes_id, directory):
        raise LattesDownloadError("down")

    cache = tmp_path / "cache"
    counts = rotate_lattes_downloads(
        [ID_A, ID_B],
        str(cache),
        JsonDownloadManifest(str(tmp_path / "m.json"), str(cache)),
        0.25,
        False,
        max_workers=1,
        downloader=always_fails,
    )
    assert counts["failed"] == 2 and counts["new"] == 0
    assert is_total_failure(counts)


# -- the flow --------------------------------------------------------------------------


@pytest.fixture
def log_lines():
    lines = []
    sink = logger.add(lambda message: lines.append(str(message)), level="INFO")
    yield lines
    logger.remove(sink)


def _use_session(monkeypatch, session):
    monkeypatch.setattr(
        download,
        "LattesApiClient",
        lambda: RealClient(session=session, sleep=lambda seconds: None),
    )


def _setup(tmp_path, monkeypatch, ids):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_WORKERS", "1")
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("HORIZON_REFRESH_SHARE", "1")
    folder = tmp_path / "data" / "lattes_run"
    folder.mkdir(parents=True)
    (folder / "lattes.list").write_text(
        "\n".join(f"{lattes_id} , Pessoa Exemplo" for lattes_id in ids)
    )


def test_total_failure_raises_after_the_stored_copies_are_converted(
    tmp_path, monkeypatch, log_lines
):
    _setup(tmp_path, monkeypatch, [ID_A, ID_B])
    write_fake_bundle(tmp_path / "cache" / "lattes_api", ID_A)  # stored copy
    _use_session(monkeypatch, MultiCvSession(fail_with={ID_A: 500, ID_B: 500}))

    with pytest.raises(LattesTotalFailure):
        download_lattes_flow()

    # the JSON of the stored copy was written before the raise
    assert os.listdir("data/lattes_json") == [f"00_Pessoa-Exemplo-Um_{ID_A}.json"]
    assert any(
        "downloads lattes: new=0 refreshed=0 reused=0 failed=2 "
        "reused_after_failure=1" in line
        for line in log_lines
    )
    assert any(
        "Lattes total failure: 2 attempted, 0 succeeded (failed=2 not_tried=0); "
        "later phases use the stored copies" in line
        for line in log_lines
    )


def test_total_failure_with_an_early_stop_names_the_not_tried(
    tmp_path, monkeypatch, log_lines
):
    ids = [f"{i:016d}" for i in range(1, 7)]
    _setup(tmp_path, monkeypatch, ids)
    monkeypatch.setenv("HORIZON_LATTES_STOP_AFTER_FAILURES", "2")
    _use_session(monkeypatch, MultiCvSession(fail_with={i: 503 for i in ids}))

    with pytest.raises(LattesTotalFailure):
        download_lattes_flow()

    assert any(
        "Lattes total failure: 2 attempted, 0 succeeded (failed=2 not_tried=4)" in line
        for line in log_lines
    )


def test_a_partial_failure_does_not_raise(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ID_A, ID_B])
    _use_session(monkeypatch, MultiCvSession(fail_with={ID_B: 500}))

    download_lattes_flow()

    assert os.listdir("data/lattes_json") == [f"00_Pessoa-Exemplo-Um_{ID_A}.json"]


def test_a_successful_refresh_does_not_raise(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ID_A])
    monkeypatch.setenv("HORIZON_REFRESH_SHARE", "0.01")
    write_fake_bundle(tmp_path / "cache" / "lattes_api", ID_A)
    session = MultiCvSession()
    _use_session(monkeypatch, session)
    download_lattes_flow()
    assert os.listdir("data/lattes_json") == [f"00_Pessoa-Exemplo-Um_{ID_A}.json"]


def test_prefetch_disabled_never_raises(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ID_A])
    monkeypatch.setenv("HORIZON_LATTES_PREFETCH", "0")
    download_lattes_flow()
    assert os.listdir("data/lattes_json") == []


# -- the process ---------------------------------------------------------------------------


def _run_app(monkeypatch, tmp_path):
    import app

    monkeypatch.setattr(sys, "argv", ["app.py", "lattes_download"])
    try:
        app.main()
    except SystemExit as exit_:
        return exit_.code
    return 0


def test_the_process_exits_1_on_a_total_failure(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ID_A])

    def failing(lattes_id, directory):
        raise LattesDownloadError("down")

    monkeypatch.setattr(download, "api_downloader", failing)
    assert _run_app(monkeypatch, tmp_path) == 1


def test_the_process_exits_0_when_a_download_worked(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, [ID_A])
    monkeypatch.setattr(download, "api_downloader", fake_downloader)
    assert _run_app(monkeypatch, tmp_path) == 0
    assert (
        json.loads(
            open(
                f"data/lattes_json/00_Pessoa-Exemplo-Um_{ID_A}.json", encoding="utf-8"
            ).read()
        )["informacoes_pessoais"]["id_lattes"]
        == ID_A
    )


# -- the weekly keeps it non-critical (T035, T038) --------------------------------------------


def test_the_weekly_phase_stays_non_critical_and_outside_the_archive_gate():
    import src.flows.pipelines.weekly_orchestrator as wo

    entry = next(p for p in wo._PHASES if p[0] == "lattes_download")
    assert entry == ("lattes_download", ["lattes_download"], 5400, False, "app")
    assert "lattes_download" not in wo._ARCHIVE_GATE


def test_a_failed_lattes_download_is_reported_failed_without_failing_the_weekly(
    _phase_summary_in_tmp,
):
    from tests.test_weekly_orchestrator import _run_weekly_with

    seen = []
    rc = _run_weekly_with(fail=["lattes_download"], seen=seen)

    assert rc == 0  # the weekly's own exit code does not change
    assert "zip_exports" in seen and "ingest_lattes_projects" in seen
    summary = json.loads(_phase_summary_in_tmp.read_text(encoding="utf-8"))
    assert "lattes_download" in summary["failed"]
    assert summary["critical_failed"] == []
    phase = next(p for p in summary["phases"] if p["name"] == "lattes_download")
    assert phase["ok"] is False and phase["critical"] is False and phase["rc"] == 1
