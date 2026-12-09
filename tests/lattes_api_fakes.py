"""Shared fakes for the Lattes API tests (spec 043): a scripted HTTP session
and bundle builders over the synthetic fixtures. Nothing here touches the
network."""

import json
from pathlib import Path
from typing import Dict, List, Optional, Union

from src.core.logic.lattes_bundle import write_bundle
from src.core.ports.lattes_source import SECTION_NAMES, LattesBundle

FIXTURES = Path(__file__).parent / "fixtures" / "lattes_api"
FIXTURE_ID = "0000000000000001"
EMPTY_ID = "0000000000000002"
XML_HEADERS = {"Content-Type": "application/xml"}
JSON_HEADERS = {"Content-Type": "application/json"}


class FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        text: str = "",
        headers: Optional[Dict[str, str]] = None,
    ):
        self.status_code = status_code
        self.text = text
        self.content = text.encode("utf-8")
        self.headers = headers if headers is not None else {}


Outcome = Union[FakeResponse, BaseException]


class FakeSession:
    """Answers ``get`` from a script. Keys are ``"estrutura"`` or a section
    name; each value is one outcome or a list of outcomes used in order (the
    last one repeats). An exception outcome is raised. Calls are recorded as
    (key, url)."""

    def __init__(self, script: Dict[str, Union[Outcome, List[Outcome]]]):
        self.script = {
            k: list(v) if isinstance(v, list) else [v] for k, v in script.items()
        }
        self.calls: List[tuple] = []

    @staticmethod
    def key_of(url: str) -> str:
        if url.endswith("/estrutura"):
            return "estrutura"
        return url.split("secao=", 1)[1]

    def get(self, url, headers=None, timeout=None, **kwargs):
        key = self.key_of(url)
        self.calls.append((key, url))
        queue = self.script[key]
        outcome = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def keys_called(self) -> List[str]:
        return [key for key, _ in self.calls]


def fixture_text(lattes_id: str, name: str) -> str:
    return (FIXTURES / lattes_id / name).read_text(encoding="utf-8")


def _estrutura_for(lattes_id: str, source_id: str) -> str:
    raw = fixture_text(source_id, "estrutura.json")
    return raw.replace(source_id, lattes_id)


def fixture_script(
    lattes_id: str = FIXTURE_ID, source_id: str = FIXTURE_ID
) -> Dict[str, FakeResponse]:
    """A full, successful script for one curriculum, from the fixtures."""
    script = {
        "estrutura": FakeResponse(
            200, _estrutura_for(lattes_id, source_id), JSON_HEADERS
        )
    }
    for name in SECTION_NAMES:
        text = fixture_text(source_id, f"{name}.xml")
        if text.strip():
            script[name] = FakeResponse(200, text, XML_HEADERS)
        else:
            script[name] = FakeResponse(204, "", {})
    return script


def make_bundle(lattes_id: str = FIXTURE_ID) -> LattesBundle:
    """A valid bundle for any id, built from the fixture of the invented CV."""
    estrutura = json.loads(_estrutura_for(lattes_id, FIXTURE_ID))
    sections = {n: fixture_text(FIXTURE_ID, f"{n}.xml") for n in SECTION_NAMES}
    return LattesBundle(
        lattes_id=lattes_id,
        downloaded_at="2026-01-01T00:00:00Z",
        estrutura=estrutura,
        sections=sections,
        source="https://example.invalid/api",
        status={n: 200 for n in SECTION_NAMES},
    )


def write_fake_bundle(directory, lattes_id: str = FIXTURE_ID) -> Path:
    return write_bundle(str(directory), make_bundle(lattes_id))


def fake_downloader(lattes_id: str, directory: str) -> None:
    """A ``LattesDownloader`` that stores a valid fake bundle."""
    write_fake_bundle(directory, lattes_id)


class MultiCvSession:
    """A session for flows that fetch several curricula: answers every id from
    the fixture of the invented CV (with the id replaced). Ids in
    ``fail_with`` get that status on ``estrutura`` instead. Thread-safe enough
    for the tests (list appends)."""

    def __init__(self, fail_with: Optional[Dict[str, int]] = None):
        self.fail_with = dict(fail_with or {})
        self.calls: List[str] = []

    @staticmethod
    def id_of(url: str) -> str:
        return url.split("/cv/", 1)[1].split("/", 1)[0]

    def get(self, url, headers=None, timeout=None, **kwargs):
        lattes_id = self.id_of(url)
        self.calls.append(url)
        if lattes_id in self.fail_with and url.endswith("/estrutura"):
            return FakeResponse(self.fail_with[lattes_id], '{"status": 500}', {})
        script = fixture_script(lattes_id)
        return script[FakeSession.key_of(url)]

    def ids_called(self) -> List[str]:
        return sorted({self.id_of(u) for u in self.calls})
