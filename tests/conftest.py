"""Shared pytest configuration for the Horizon ETL test suite."""

import os

# Default test-only HMAC key for the LGPD PII anonymizer. Real runs load
# HORIZON_PII_HMAC_KEY from .env (app.py / flows); tests must not depend on
# machine-local secrets. Individual test modules may override it explicitly.
TEST_HMAC_KEY = "test-only-horizon-pii-hmac-key"


def pytest_configure(config) -> None:
    os.environ.setdefault("HORIZON_PII_HMAC_KEY", TEST_HMAC_KEY)


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _phase_summary_in_tmp(tmp_path, monkeypatch):
    """Spec 040: run_weekly writes its phase summary for the Slack notice;
    every test that runs it writes to its own folder, never data/reports/."""
    import src.flows.pipelines.weekly_orchestrator as orchestrator

    path = tmp_path / "weekly_phase_summary.json"
    monkeypatch.setattr(orchestrator, "PHASE_SUMMARY_PATH", str(path))
    return path


@pytest.fixture(autouse=True)
def _no_rule_version_reset(monkeypatch, tmp_path_factory):
    """run_weekly may rebuild DATABASE_URL when its rule version differs
    (spec 020, FR-024). Tests fake the phases: never let that touch the
    repository's db/horizon.db. Yields the real guard for the tests of it."""
    import src.flows.pipelines.weekly_orchestrator as orchestrator

    real = orchestrator._reset_if_rule_version_changed
    monkeypatch.setattr(orchestrator, "_reset_if_rule_version_changed", lambda: None)
    # Spec 021: the migrations run at weekly start; same protection.
    monkeypatch.setattr(orchestrator, "_run_pending_migrations", lambda: None)
    # Spec 021: the phases' report goes to the test's own folder.
    import src.core.logic.document_skip as document_skip

    monkeypatch.setattr(
        document_skip,
        "REPORT_PATH",
        str(tmp_path_factory.mktemp("reports") / "source_document_states_report.json"),
    )
    # Spec 023: raw stores of in-process tests never touch the repository's
    # data/raw (the stored CNPq pages and the Lattes manifest).
    import src.adapters.sources.raw_store as raw_store

    raw_dir = tmp_path_factory.mktemp("raw")
    monkeypatch.setattr(raw_store, "CNPQ_PAGES", str(raw_dir / "cnpq"))
    monkeypatch.setattr(
        raw_store, "LATTES_MANIFEST", str(raw_dir / "lattes" / "download_manifest.json")
    )
    # Spec 024: the report of the portals given up.
    import src.flows.portal_stops as portal_stops

    monkeypatch.setattr(
        portal_stops,
        "PORTAL_STOPS_PATH",
        str(tmp_path_factory.mktemp("stops") / "portal_stops.json"),
    )
    # Spec 029: the archive build's scan report goes to the test's own folder.
    import src.flows.exports.canonical_data as canonical_data

    monkeypatch.setattr(
        canonical_data,
        "SCAN_REPORT_PATH",
        str(tmp_path_factory.mktemp("scan") / "export_scan_report.json"),
    )
    # Spec 025: the spec 023 and spec 024 tests describe the Lattes download
    # without the second try for access check pages (research R7); the tests
    # of spec 025 turn it on themselves.
    monkeypatch.setenv("HORIZON_LATTES_RETRY_WORKERS", "0")
    # run_weekly sets the weekly start for its phases; restored after the test.
    monkeypatch.setenv("HORIZON_WEEKLY_STARTED_AT", "")
    yield real


# Flow modules that open a ``document_phase`` (spec 021). Tests call these flows
# in-process with mocked controllers; the real document_phase would migrate and
# open DATABASE_URL (the repository's db/horizon.db). Tests of the real thing
# run in subprocesses on temporary databases and are not affected.
DOCUMENT_PHASE_MODULES = (
    "src.flows.lattes.projects",
    "src.flows.lattes.advisorships",
    "src.flows.cnpq.groups",
    "src.flows.sigpesq.groups",
    "src.flows.sigpesq.projects",
    "src.flows.sigpesq.advisorships",
    "src.flows.sigpesq.enrich_projects",
)


class _MemoryDocumentStore:
    """A document state store that keeps nothing: every document is new."""

    def load(self, source_system):
        return {}

    def references(self, source_system, document_key):
        return []

    def delta(self, state):
        from src.core.ports.document_state_store import Delta

        return Delta()

    def target_keys(self, after_person_id=0, after_initiative_id=0):
        return set(), set(), 0, 0

    def begin_document(self):
        pass

    def commit_document(self):
        pass

    def rollback_document(self):
        pass

    def commit_processed(self, outcome):
        pass

    def record_failure(self, source_system, document_key, reason):
        pass

    def clear_failure(self, source_system, document_key):
        pass

    def set_downloaded(self, source_system, document_key, downloaded_at):
        pass

    def mark_listing(self, source_system, listed_keys, complete):
        from src.core.ports.document_state_store import ListingResult

        return ListingResult(listed=len(list(listed_keys)))


@pytest.fixture(autouse=True)
def _no_real_document_phase(monkeypatch):
    import importlib
    from contextlib import contextmanager

    from src.core.logic.document_skip import DocumentSkip

    @contextmanager
    def memory_phase(source_system, database_url=None):
        yield DocumentSkip(_MemoryDocumentStore(), source_system)

    @contextmanager
    def memory_phases(*source_systems, database_url=None):
        store = _MemoryDocumentStore()
        yield {s: DocumentSkip(store, s) for s in source_systems}

    # The parent-project recalculation (spec 021) writes DATABASE_URL too; the
    # in-process pipelines call it after their (mocked) source steps.
    for name in ("src.flows.pipelines.weekly", "src.flows.pipelines.unified"):
        module = importlib.import_module(name)
        monkeypatch.setattr(
            module, "recalculate_parent_projects_flow", lambda *a, **k: None
        )

    for name in DOCUMENT_PHASE_MODULES:
        module = importlib.import_module(name)
        if hasattr(module, "document_phase"):
            monkeypatch.setattr(module, "document_phase", memory_phase)
        if hasattr(module, "document_phases"):
            monkeypatch.setattr(module, "document_phases", memory_phases)
    yield


_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "0.0.0.0", ""}


def _is_loopback(host) -> bool:
    return str(host).strip("[]").lower() in _LOOPBACK_HOSTS


@pytest.fixture(autouse=True)
def _block_real_http(request, monkeypatch):
    """Spec 043 (FR-010, SC-004): unit tests never reach the network. Real
    HTTP through ``requests`` and any socket connection to a non-loopback
    host raise a clear error. Loopback stays open (the local Prefect server).
    A test that needs the network says so with ``@pytest.mark.allow_network``."""
    if request.node.get_closest_marker("allow_network"):
        yield
        return

    import socket
    from urllib.parse import urlparse

    import requests.sessions

    real_connect = socket.socket.connect
    real_send = requests.sessions.Session.send

    def guarded_connect(self, address, *args, **kwargs):
        if isinstance(address, tuple) and address and not _is_loopback(address[0]):
            raise RuntimeError(
                f"Real network access is blocked in unit tests: {address[0]}"
            )
        return real_connect(self, address, *args, **kwargs)

    def guarded_send(self, request_obj, **kwargs):
        host = urlparse(request_obj.url).hostname
        if not _is_loopback(host):
            raise RuntimeError(f"Real HTTP is blocked in unit tests: {request_obj.url}")
        return real_send(self, request_obj, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(requests.sessions.Session, "send", guarded_send)
    yield
