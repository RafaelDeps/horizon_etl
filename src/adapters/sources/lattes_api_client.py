"""HTTP client for the CNPq Lattes API (spec 043, contracts/lattes-api.md).

One curriculum is nine GET requests: ``estrutura`` plus eight XML sections.
The attempts are counted per curriculum, so the early stop of spec 024 keeps
counting one outcome per curriculum. Nothing is returned unless every request
worked (FR-009). Logs name ids and counts only, never curriculum content
(spec 029).
"""

import json
import os
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable, Optional

import requests
from loguru import logger

from src.core.logic.lattes_bundle import curriculum_document, looks_like_html
from src.core.ports.lattes_source import (
    SECTION_NAMES,
    AccessCheckPage,
    CurriculumUnavailable,
    LattesBundle,
    LattesDownloadError,
)

DEFAULT_API_BASE = (
    "https://busca-cv-lattes-api.cnpq.br/busca-textual-api/v1/busca-curriculo"
)
API_BASE_ENV = "HORIZON_LATTES_API_BASE"
MAX_ATTEMPTS_ENV = "HORIZON_LATTES_DOWNLOAD_MAX_ATTEMPTS"
RETRY_SLEEP_ENV = "HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S"
DEFAULT_MAX_ATTEMPTS = 2
DEFAULT_RETRY_SLEEP_S = 30
RETRY_AFTER_CAP_S = 300
TIMEOUT = (10, 60)  # connect, read
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0",
    "Accept": "application/json, application/xml, */*",
}


class _Transient(Exception):
    """A failed attempt that is worth repeating (429, 5xx, timeout, connection)."""

    def __init__(self, reason: str, retry_after: float = 0.0):
        super().__init__(reason)
        self.retry_after = retry_after


def _int_env(name: str, default: int, minimum: int) -> int:
    value = os.environ.get(name)
    if not value:
        return default
    try:
        number = int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if number < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return number


def parse_retry_after(value: Optional[str], now: Optional[datetime] = None) -> float:
    """Seconds to wait from a ``Retry-After`` header (seconds or HTTP date),
    capped at 300 s; 0 when absent or unreadable."""
    if not value:
        return 0.0
    text = value.strip()
    try:
        seconds = float(text)
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return 0.0
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        seconds = (when - (now or datetime.now(timezone.utc))).total_seconds()
    return max(0.0, min(seconds, float(RETRY_AFTER_CAP_S)))


def _is_empty_xml(text: str) -> bool:
    """An empty body, or a root element with no children and no attributes
    (``<premios-titulos/>``): a section the curriculum has nothing in."""
    if not text.strip():
        return True
    root = ET.fromstring(text)
    return len(root) == 0 and not root.attrib and not (root.text or "").strip()


class LattesApiClient:
    """Implements ``ILattesCurriculumSource`` over ``requests``."""

    def __init__(
        self,
        base: Optional[str] = None,
        session=None,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: Optional[int] = None,
        retry_sleep_s: Optional[float] = None,
    ):
        self.base = (base or os.environ.get(API_BASE_ENV) or DEFAULT_API_BASE).rstrip(
            "/"
        )
        self._session = session
        self._sleep = sleep
        self.max_attempts = (
            max_attempts
            if max_attempts is not None
            else _int_env(MAX_ATTEMPTS_ENV, DEFAULT_MAX_ATTEMPTS, 1)
        )
        self.retry_sleep_s = (
            retry_sleep_s
            if retry_sleep_s is not None
            else _int_env(RETRY_SLEEP_ENV, DEFAULT_RETRY_SLEEP_S, 0)
        )

    # -- public ---------------------------------------------------------

    def fetch(self, lattes_id: str) -> LattesBundle:
        session = self._session if self._session is not None else requests.Session()
        for attempt in range(1, self.max_attempts + 1):
            try:
                return self._fetch_once(session, lattes_id)
            except _Transient as exc:
                if attempt >= self.max_attempts:
                    raise LattesDownloadError(
                        f"Lattes {lattes_id}: {exc} (after {attempt} attempt(s))"
                    ) from exc
                wait = max(float(self.retry_sleep_s), exc.retry_after)
                logger.warning(
                    f"Lattes {lattes_id}: {exc} (attempt {attempt}/"
                    f"{self.max_attempts}), retrying in {wait:g}s."
                )
                self._sleep(wait)
        raise LattesDownloadError(f"Lattes {lattes_id}: no attempt was made")

    # -- one pass over the nine requests --------------------------------

    def _fetch_once(self, session, lattes_id: str) -> LattesBundle:
        calls = 0
        received = 0
        status = {}

        def get(url: str):
            nonlocal calls, received
            calls += 1
            try:
                response = session.get(url, headers=HEADERS, timeout=TIMEOUT)
            except requests.exceptions.RequestException as exc:
                raise _Transient(f"request failed ({exc.__class__.__name__})") from exc
            received += len(response.content or b"")
            return response

        base = f"{self.base}/cv/{lattes_id}"
        response = get(f"{base}/estrutura")
        text = self._body(response, lattes_id)
        estrutura = self._parse_estrutura(text, lattes_id)
        status["estrutura"] = response.status_code

        sections = {}
        for name in SECTION_NAMES:
            response = get(f"{base}/secao.xml?secao={name}")
            sections[name] = self._section_text(response, name, lattes_id)
            status[name] = response.status_code

        if all(_is_empty_xml(text) for text in sections.values()):
            raise CurriculumUnavailable(f"Lattes {lattes_id}: no curriculum content")

        return LattesBundle(
            lattes_id=lattes_id,
            downloaded_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            estrutura=estrutura,
            sections=sections,
            source=self.base,
            status=status,
            calls=calls,
            bytes_received=received,
        )

    # -- classification -------------------------------------------------

    @staticmethod
    def _access_check(response, text: str) -> bool:
        content_type = (response.headers.get("Content-Type") or "").lower()
        return "text/html" in content_type or looks_like_html(text)

    def _body(self, response, lattes_id: str) -> str:
        """The body of a 200/204 answer, or the exception for any other class."""
        text = response.text or ""
        status = response.status_code
        if self._access_check(response, text):
            raise AccessCheckPage(
                f"Lattes {lattes_id}: the API served an access check page"
            )
        if status == 429 or status >= 500:
            raise _Transient(
                f"HTTP {status}",
                parse_retry_after(response.headers.get("Retry-After")),
            )
        if status >= 400:
            raise CurriculumUnavailable(f"Lattes {lattes_id}: HTTP {status}")
        return text

    def _section_text(self, response, name: str, lattes_id: str) -> str:
        text = self._body(response, lattes_id)
        if response.status_code == 204 or not text.strip():
            return ""
        try:
            ET.fromstring(text)
        except ET.ParseError as exc:
            if "recaptcha" in text.lower():
                raise AccessCheckPage(
                    f"Lattes {lattes_id}: the API served an access check page"
                ) from exc
            raise CurriculumUnavailable(
                f"Lattes {lattes_id}: section {name} is not valid XML"
            ) from exc
        return text

    @staticmethod
    def _parse_estrutura(text: str, lattes_id: str) -> dict:
        try:
            estrutura = json.loads(text)
        except ValueError as exc:
            if "recaptcha" in text.lower():
                raise AccessCheckPage(
                    f"Lattes {lattes_id}: the API served an access check page"
                ) from exc
            raise CurriculumUnavailable(
                f"Lattes {lattes_id}: estrutura is not valid JSON"
            ) from exc
        if not isinstance(estrutura, dict) or not estrutura.get("cvdoc"):
            raise CurriculumUnavailable(f"Lattes {lattes_id}: estrutura has no cvdoc")
        probe = LattesBundle(lattes_id, "", estrutura, {})
        cvdoc = curriculum_document(probe)
        if cvdoc is None:
            raise CurriculumUnavailable(f"Lattes {lattes_id}: cvdoc is not readable")
        if cvdoc.get("NUMERO-IDENTIFICADOR") != lattes_id:
            raise CurriculumUnavailable(f"Lattes {lattes_id}: the id does not match")
        name = (cvdoc.get("DADOS-GERAIS") or {}).get("NOME-COMPLETO")
        if not isinstance(name, str) or not name.strip():
            raise CurriculumUnavailable(f"Lattes {lattes_id}: the CV has no name")
        return estrutura
