"""Spec 043: the Lattes API client, offline over a scripted session."""

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest
import requests

from src.adapters.sources.lattes_api_client import (
    DEFAULT_API_BASE,
    LattesApiClient,
    parse_retry_after,
)
from src.core.ports.lattes_source import (
    SECTION_NAMES,
    AccessCheckPage,
    CurriculumUnavailable,
    LattesDownloadError,
)
from tests.lattes_api_fakes import (
    EMPTY_ID,
    FIXTURE_ID,
    FIXTURES,
    JSON_HEADERS,
    XML_HEADERS,
    FakeResponse,
    FakeSession,
    fixture_script,
    fixture_text,
)


def make_client(session, sleeps=None, **kwargs):
    sleeps = [] if sleeps is None else sleeps
    kwargs.setdefault("max_attempts", 2)
    kwargs.setdefault("retry_sleep_s", 30)
    return LattesApiClient(session=session, sleep=sleeps.append, **kwargs)


def test_ok_makes_nine_requests_in_order_and_returns_the_bundle():
    session = FakeSession(fixture_script())
    bundle = make_client(session).fetch(FIXTURE_ID)

    assert session.keys_called() == ["estrutura", *SECTION_NAMES]
    assert len(session.calls) == 9
    assert session.calls[0][1] == f"{DEFAULT_API_BASE}/cv/{FIXTURE_ID}/estrutura"
    assert session.calls[1][1].endswith(f"/cv/{FIXTURE_ID}/secao.xml?secao=formacao")
    assert bundle.lattes_id == FIXTURE_ID
    assert bundle.calls == 9
    assert bundle.bytes_received > 0
    assert set(bundle.sections) == set(SECTION_NAMES)
    assert bundle.sections["idiomas"].startswith("<?xml")
    # cvdoc stays the original JSON string (byte-faithful raw input)
    assert isinstance(bundle.estrutura["cvdoc"], str)
    assert all(code == 200 for code in bundle.status.values())


def test_a_204_section_is_kept_as_an_empty_string():
    script = fixture_script()
    script["bancas"] = FakeResponse(204, "", {})
    bundle = make_client(FakeSession(script)).fetch(FIXTURE_ID)
    assert bundle.sections["bancas"] == ""
    assert bundle.status["bancas"] == 204


def test_a_200_empty_root_is_kept():
    script = fixture_script()
    script["premios-titulos"] = FakeResponse(200, "<premios-titulos/>", XML_HEADERS)
    bundle = make_client(FakeSession(script)).fetch(FIXTURE_ID)
    assert bundle.sections["premios-titulos"] == "<premios-titulos/>"


def test_html_content_type_is_the_access_check_page():
    script = fixture_script()
    page = (FIXTURES / "html_access_check.html").read_text(encoding="utf-8")
    script["producoes"] = FakeResponse(200, page, {"Content-Type": "text/html"})
    with pytest.raises(AccessCheckPage):
        make_client(FakeSession(script)).fetch(FIXTURE_ID)


def test_html_body_with_recaptcha_is_the_access_check_page():
    script = fixture_script()
    page = (FIXTURES / "html_access_check.html").read_text(encoding="utf-8")
    script["estrutura"] = FakeResponse(200, page, {})
    session = FakeSession(script)
    with pytest.raises(AccessCheckPage):
        make_client(session).fetch(FIXTURE_ID)
    assert session.keys_called() == ["estrutura"]  # no retry


def test_a_non_html_body_that_mentions_recaptcha_is_the_access_check_page():
    script = fixture_script()
    script["idiomas"] = FakeResponse(200, "blocked by recaptcha {", {})
    with pytest.raises(AccessCheckPage):
        make_client(FakeSession(script)).fetch(FIXTURE_ID)


def test_429_with_retry_after_seconds_waits_then_succeeds():
    script = fixture_script()
    script["formacao"] = [
        FakeResponse(429, "", {"Retry-After": "120"}),
        fixture_script()["formacao"],
    ]
    sleeps = []
    bundle = make_client(FakeSession(script), sleeps).fetch(FIXTURE_ID)
    assert sleeps == [120.0]  # max(30, 120)
    assert bundle.lattes_id == FIXTURE_ID


def test_retry_after_is_capped_at_300_seconds():
    script = fixture_script()
    script["formacao"] = [
        FakeResponse(429, "", {"Retry-After": "9999"}),
        fixture_script()["formacao"],
    ]
    sleeps = []
    make_client(FakeSession(script), sleeps).fetch(FIXTURE_ID)
    assert sleeps == [300.0]


def test_short_retry_after_never_shortens_the_retry_sleep():
    script = fixture_script()
    script["formacao"] = [
        FakeResponse(429, "", {"Retry-After": "2"}),
        fixture_script()["formacao"],
    ]
    sleeps = []
    make_client(FakeSession(script), sleeps).fetch(FIXTURE_ID)
    assert sleeps == [30.0]


def test_parse_retry_after_reads_seconds_and_http_dates():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    later = format_datetime(now + timedelta(seconds=45), usegmt=True)
    assert parse_retry_after("7") == 7.0
    assert parse_retry_after(later, now=now) == 45.0
    assert parse_retry_after("garbage") == 0.0
    assert parse_retry_after(None) == 0.0
    past = format_datetime(now - timedelta(seconds=45), usegmt=True)
    assert parse_retry_after(past, now=now) == 0.0


def test_5xx_is_retried_for_the_whole_curriculum_then_fails():
    script = fixture_script()
    script["estrutura"] = FakeResponse(500, '{"status":500}', JSON_HEADERS)
    session = FakeSession(script)
    sleeps = []
    with pytest.raises(LattesDownloadError) as caught:
        make_client(session, sleeps).fetch(FIXTURE_ID)
    assert not isinstance(caught.value, (AccessCheckPage, CurriculumUnavailable))
    assert session.keys_called() == ["estrutura", "estrutura"]
    assert sleeps == [30.0]


def test_a_timeout_is_retried_and_may_recover():
    script = fixture_script()
    script["atuacoes"] = [
        requests.exceptions.ReadTimeout("slow"),
        fixture_script()["atuacoes"],
    ]
    session = FakeSession(script)
    bundle = make_client(session).fetch(FIXTURE_ID)
    assert bundle.lattes_id == FIXTURE_ID
    # the whole curriculum is asked again: estrutura + formacao + atuacoes (fail),
    # then all nine
    assert len(session.calls) == 3 + 9


def test_attempts_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S", "0")
    script = fixture_script()
    script["estrutura"] = requests.exceptions.ConnectionError("down")
    session = FakeSession(script)
    client = LattesApiClient(session=session, sleep=lambda s: None)
    with pytest.raises(LattesDownloadError):
        client.fetch(FIXTURE_ID)
    assert len(session.calls) == 3


@pytest.mark.parametrize("status", [400, 403, 404])
def test_4xx_other_than_429_is_unavailable_without_retry(status):
    script = fixture_script()
    script["estrutura"] = FakeResponse(status, "", {})
    session = FakeSession(script)
    with pytest.raises(CurriculumUnavailable):
        make_client(session).fetch(FIXTURE_ID)
    assert len(session.calls) == 1


def test_an_unparseable_section_is_unavailable():
    script = fixture_script()
    script["formacao"] = FakeResponse(200, "<formacao><broken", XML_HEADERS)
    with pytest.raises(CurriculumUnavailable):
        make_client(FakeSession(script)).fetch(FIXTURE_ID)


def test_estrutura_that_is_not_json_is_unavailable():
    script = fixture_script()
    script["estrutura"] = FakeResponse(200, "not json", JSON_HEADERS)
    with pytest.raises(CurriculumUnavailable):
        make_client(FakeSession(script)).fetch(FIXTURE_ID)


def test_estrutura_without_cvdoc_is_unavailable():
    script = fixture_script()
    script["estrutura"] = FakeResponse(200, '{"cvid": "x"}', JSON_HEADERS)
    with pytest.raises(CurriculumUnavailable):
        make_client(FakeSession(script)).fetch(FIXTURE_ID)


def test_an_id_mismatch_is_unavailable():
    script = fixture_script(lattes_id=FIXTURE_ID)
    with pytest.raises(CurriculumUnavailable):
        make_client(FakeSession(script)).fetch("0000000000000002")


def test_an_empty_name_is_unavailable():
    script = fixture_script()
    text = fixture_text(FIXTURE_ID, "estrutura.json").replace("Pessoa Exemplo Um", "")
    script["estrutura"] = FakeResponse(200, text, JSON_HEADERS)
    with pytest.raises(CurriculumUnavailable):
        make_client(FakeSession(script)).fetch(FIXTURE_ID)


def test_the_unknown_id_answer_fails_without_data():
    script = {
        "estrutura": FakeResponse(
            500,
            (FIXTURES / "estrutura_500.json").read_text(encoding="utf-8"),
            JSON_HEADERS,
        )
    }
    script.update({name: FakeResponse(204, "", {}) for name in SECTION_NAMES})
    with pytest.raises(LattesDownloadError):
        make_client(FakeSession(script)).fetch(EMPTY_ID)


def test_all_eight_sections_empty_is_unavailable():
    session = FakeSession(fixture_script(EMPTY_ID, EMPTY_ID))
    with pytest.raises(CurriculumUnavailable, match="no curriculum content"):
        make_client(session).fetch(EMPTY_ID)


def test_a_failure_in_the_last_request_returns_nothing():
    script = fixture_script()
    script["bancas"] = FakeResponse(503, "", {})
    session = FakeSession(script)
    with pytest.raises(LattesDownloadError):
        make_client(session).fetch(FIXTURE_ID)
    # eight good answers were not enough: no bundle comes out of a partial pass
    assert session.keys_called().count("bancas") == 2


def test_the_api_base_can_be_overridden(monkeypatch):
    monkeypatch.setenv("HORIZON_LATTES_API_BASE", "https://example.invalid/api/")
    session = FakeSession(fixture_script())
    bundle = make_client(session).fetch(FIXTURE_ID)
    assert (
        session.calls[0][1] == f"https://example.invalid/api/cv/{FIXTURE_ID}/estrutura"
    )
    assert bundle.source == "https://example.invalid/api"


def test_section_names_are_the_eight_known_ones():
    assert SECTION_NAMES == (
        "formacao",
        "atuacoes",
        "producoes",
        "orientacoes",
        "premios-titulos",
        "idiomas",
        "areas-atuacao",
        "bancas",
    )
