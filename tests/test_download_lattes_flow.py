import os

import pytest
from loguru import logger

import src.flows.lattes.download as download
from src.adapters.sources.lattes_api_client import LattesApiClient as RealClient
from src.core.logic.lattes_bundle import is_curriculum_bundle
from src.flows.lattes.download import (
    api_downloader,
    clean_lattes_json_output,
    collect_lattes_ids_from_list,
    download_lattes_flow,
    lattes_sample_size,
    prefetch_lattes_cache,
    rotate_lattes_downloads,
)
from tests.lattes_api_fakes import (
    MultiCvSession,
    fake_downloader,
    write_fake_bundle,
)

ID_A = "1000000000000001"
ID_B = "1000000000000002"


def test_clean_lattes_json_output_removes_only_json_files(tmp_path):
    output_dir = tmp_path / "lattes_json"
    output_dir.mkdir()
    stale_json = output_dir / "old.json"
    keep_text = output_dir / "notes.txt"
    nested_dir = output_dir / "nested"
    nested_dir.mkdir()
    nested_json = nested_dir / "nested.json"

    stale_json.write_text("{}")
    keep_text.write_text("keep")
    nested_json.write_text("{}")

    removed = clean_lattes_json_output(str(output_dir))

    assert removed == 1
    assert not stale_json.exists()
    assert keep_text.exists()
    assert nested_json.exists()


def test_collect_lattes_ids_from_list_reads_16_digit_ids(tmp_path):
    list_path = tmp_path / "lattes.list"
    list_path.write_text(
        "\n".join(
            [
                "8400407353673370 , Paulo Sergio dos Santos Junior",
                "http://lattes.cnpq.br/9583314331960942 Daniel Cruz Cavalieri",
                "invalid line",
            ]
        )
    )

    assert collect_lattes_ids_from_list(str(list_path)) == [
        "8400407353673370",
        "9583314331960942",
    ]


def test_prefetch_lattes_cache_downloads_only_missing_ids(tmp_path):
    cache_dir = tmp_path / "cache"
    cached_id = "8400407353673370"
    missing_ids = ["9583314331960942", "8826584877205264"]
    downloaded = []

    cache_dir.mkdir()
    write_fake_bundle(cache_dir, cached_id)

    def recording_downloader(lattes_id, target_cache_dir):
        downloaded.append((lattes_id, target_cache_dir))
        fake_downloader(lattes_id, target_cache_dir)

    result = prefetch_lattes_cache(
        [cached_id, *missing_ids],
        str(cache_dir),
        max_workers=2,
        downloader=recording_downloader,
    )

    assert result == missing_ids
    assert sorted(downloaded) == sorted(
        (lattes_id, str(cache_dir)) for lattes_id in missing_ids
    )


# -- spec 043: the API downloader and the conversion step ---------------------------


@pytest.fixture
def log_lines():
    lines = []
    sink = logger.add(lambda message: lines.append(str(message)), level="INFO")
    yield lines
    logger.remove(sink)


def _use_session(monkeypatch, session):
    """The flow's default downloader builds its client here: give it a client
    over the scripted session (no network, no sleeping)."""
    monkeypatch.setattr(
        download,
        "LattesApiClient",
        lambda: RealClient(session=session, sleep=lambda seconds: None),
    )


def _write_list(tmp_path, ids):
    list_dir = tmp_path / "data" / "lattes_run"
    list_dir.mkdir(parents=True)
    (list_dir / "lattes.list").write_text(
        "\n".join(f"{lattes_id} , Pessoa Exemplo" for lattes_id in ids)
    )


def test_the_default_downloader_writes_a_bundle_to_the_api_cache(tmp_path, monkeypatch):
    _use_session(monkeypatch, MultiCvSession())
    api_downloader(ID_A, str(tmp_path / "cache" / "lattes_api"))
    assert is_curriculum_bundle(tmp_path / "cache" / "lattes_api" / ID_A, ID_A)


def test_the_flow_converts_every_stored_bundle(tmp_path, monkeypatch, log_lines):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_WORKERS", "1")
    _write_list(tmp_path, [ID_A, ID_B])
    stale = tmp_path / "data" / "lattes_json" / "old.json"
    stale.parent.mkdir(parents=True)
    stale.write_text("{}")
    session = MultiCvSession()
    _use_session(monkeypatch, session)

    download_lattes_flow()

    assert (tmp_path / "cache" / "lattes_api" / ID_A).exists()
    assert (tmp_path / "cache" / "lattes_api" / ID_B).exists()
    names = sorted(os.listdir("data/lattes_json"))
    assert names == [
        f"00_Pessoa-Exemplo-Um_{ID_A}.json",
        f"01_Pessoa-Exemplo-Um_{ID_B}.json",
    ]  # the stale file is gone
    assert any("converted lattes: files=2 skipped=0" in line for line in log_lines)
    assert any("downloads lattes: new=2" in line for line in log_lines)
    assert len(session.calls) == 18


def test_a_conversion_error_skips_only_that_curriculum(
    tmp_path, monkeypatch, log_lines
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_WORKERS", "1")
    _write_list(tmp_path, [ID_A, ID_B])
    _use_session(monkeypatch, MultiCvSession())
    real_convert = download.convert_bundle

    def convert(bundle):
        if bundle.lattes_id == ID_A:
            raise ValueError("cannot convert")
        return real_convert(bundle)

    monkeypatch.setattr(download, "convert_bundle", convert)

    download_lattes_flow()

    assert os.listdir("data/lattes_json") == [f"01_Pessoa-Exemplo-Um_{ID_B}.json"]
    assert any("converted lattes: files=1 skipped=1" in line for line in log_lines)
    assert any(ID_A in line and "not converted" in line for line in log_lines)


def test_the_old_html_goes_only_after_its_new_bundle_is_stored(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_WORKERS", "1")
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S", "0")
    _write_list(tmp_path, [ID_A, ID_B])
    (tmp_path / "cache").mkdir()
    for lattes_id in (ID_A, ID_B):
        (tmp_path / "cache" / lattes_id).write_text(
            "<html>old scriptLattes page</html>"
        )
    _use_session(monkeypatch, MultiCvSession(fail_with={ID_B: 500}))

    download_lattes_flow()  # one success: not a total failure

    assert not (tmp_path / "cache" / ID_A).exists()  # replaced by its bundle
    assert (tmp_path / "cache" / ID_B).exists()  # no new bundle: old copy stays
    assert (tmp_path / "cache" / "lattes_api" / ID_A).exists()
    assert not (tmp_path / "cache" / "lattes_api" / ID_B).exists()


def test_prefetch_disabled_only_converts_the_cache(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HORIZON_LATTES_PREFETCH", "0")
    _write_list(tmp_path, [ID_A, ID_B])
    write_fake_bundle(tmp_path / "cache" / "lattes_api", ID_A)
    session = MultiCvSession()
    _use_session(monkeypatch, session)

    download_lattes_flow()

    assert session.calls == []
    assert os.listdir("data/lattes_json") == [f"00_Pessoa-Exemplo-Um_{ID_A}.json"]


# -- HORIZON_LATTES_SAMPLE ---------------------------------------------------------------


def _manifest(tmp_path, cache):
    from src.adapters.sources.raw_store import JsonDownloadManifest

    return JsonDownloadManifest(
        str(tmp_path / "raw" / "lattes" / "manifest.json"), str(cache)
    )


def test_the_sample_caps_the_downloads_to_the_first_n(tmp_path, monkeypatch):
    monkeypatch.setenv("HORIZON_LATTES_SAMPLE", "2")
    ids = [f"{i:016d}" for i in range(1, 6)]
    cache = tmp_path / "cache"
    calls = []

    def downloader(lattes_id, directory):
        calls.append(lattes_id)
        fake_downloader(lattes_id, directory)

    counts = rotate_lattes_downloads(
        ids,
        str(cache),
        _manifest(tmp_path, cache),
        0.25,
        False,
        max_workers=1,
        downloader=downloader,
    )

    assert sorted(calls) == ids[:2]
    assert counts["new"] == 2


@pytest.mark.parametrize("value", ["11", "0", "x", "-1", "2.5"])
def test_an_invalid_sample_is_ignored_with_a_warning(monkeypatch, value):
    monkeypatch.setenv("HORIZON_LATTES_SAMPLE", value)
    messages = []
    sink = logger.add(lambda m: messages.append(str(m)), level="WARNING")
    try:
        assert lattes_sample_size() is None
    finally:
        logger.remove(sink)
    assert any("HORIZON_LATTES_SAMPLE" in m for m in messages)


def test_the_sample_is_off_by_default(monkeypatch):
    monkeypatch.delenv("HORIZON_LATTES_SAMPLE", raising=False)
    assert lattes_sample_size() is None


def test_a_sample_run_logs_calls_bytes_and_seconds_per_curriculum(
    tmp_path, monkeypatch, log_lines
):
    monkeypatch.setenv("HORIZON_LATTES_SAMPLE", "3")
    _use_session(monkeypatch, MultiCvSession())
    api_downloader(ID_A, str(tmp_path))
    line = next(line for line in log_lines if "Lattes sample" in line)
    assert ID_A in line and "calls=9" in line and "bytes=" in line
    assert "seconds=" in line


# -- spec 043, US3: the safeguards on the new path ---------------------------------------


def test_an_unchanged_stored_bundle_is_reused_without_a_request(tmp_path, monkeypatch):
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S", "0")
    ids = [f"{i:016d}" for i in range(1, 5)]
    cache = tmp_path / "cache" / "lattes_api"
    manifest = _manifest(tmp_path, cache)
    for lattes_id in ids:
        write_fake_bundle(cache, lattes_id)
        manifest.record(lattes_id, "2026-01-01T00:00:00Z")
    manifest.save()
    session = MultiCvSession()
    _use_session(monkeypatch, session)

    counts = rotate_lattes_downloads(
        ids, str(cache), _manifest(tmp_path, cache), 0.25, False, max_workers=1
    )

    assert counts["refreshed"] == 1 and counts["reused"] == 3
    assert session.ids_called() == [ids[0]]  # only the oldest quarter is asked
    assert len(session.calls) == 9


def test_exhausted_attempts_count_as_one_failed_curriculum_towards_the_stop(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S", "0")
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("HORIZON_LATTES_STOP_AFTER_FAILURES", "3")
    ids = [f"{i:016d}" for i in range(1, 7)]
    cache = tmp_path / "cache" / "lattes_api"
    session = MultiCvSession(fail_with={lattes_id: 503 for lattes_id in ids})
    _use_session(monkeypatch, session)

    counts = rotate_lattes_downloads(
        ids, str(cache), _manifest(tmp_path, cache), 0.25, False, max_workers=1
    )

    # three curricula failed (two attempts each), then the stop kept the rest
    assert counts["failed"] == 3
    assert counts["stopped"] == 3
    assert len(session.calls) == 3 * 2


def test_a_429_that_recovers_is_not_a_failure(tmp_path, monkeypatch):
    from tests.lattes_api_fakes import FakeResponse

    class Throttled(MultiCvSession):
        throttled = False

        def get(self, url, **kwargs):
            if url.endswith("/estrutura") and not self.throttled:
                self.throttled = True
                self.calls.append(url)
                return FakeResponse(429, "", {"Retry-After": "1"})
            return super().get(url, **kwargs)

    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S", "0")
    cache = tmp_path / "cache" / "lattes_api"
    _use_session(monkeypatch, Throttled())
    counts = rotate_lattes_downloads(
        [ID_A], str(cache), _manifest(tmp_path, cache), 0.25, False, max_workers=1
    )
    assert counts["new"] == 1 and counts["failed"] == 0
