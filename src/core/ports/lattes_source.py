"""Port for the Lattes curriculum source (spec 043).

The source gives one curriculum as a ``LattesBundle``: the ``estrutura`` JSON
and the eight XML sections of the CNPq API, kept as received. The adapter in
``src/adapters/sources/lattes_api_client.py`` implements it over HTTP.
"""

from dataclasses import dataclass, field
from typing import Dict, Protocol

BUNDLE_FORMAT = "horizon-lattes-api/1"

# The sections requested per curriculum, in request order (contracts/lattes-api.md).
# An unknown section name answers 204, so these names are constants.
SECTION_NAMES = (
    "formacao",
    "atuacoes",
    "producoes",
    "orientacoes",
    "premios-titulos",
    "idiomas",
    "areas-atuacao",
    "bancas",
)


class LattesDownloadError(RuntimeError):
    """A curriculum could not be downloaded (transient failure after the
    last attempt, or any other reason that leaves no stored copy)."""


class AccessCheckPage(LattesDownloadError):
    """The portal served its access check page instead of the curriculum.
    Told apart from the other failures so it can be asked again later in the
    same run (spec 025, research R1)."""


class CurriculumUnavailable(LattesDownloadError):
    """The API has no usable curriculum for the id: unknown id, 4xx answer,
    unparseable or mismatching payload, or no content at all."""


@dataclass
class LattesBundle:
    lattes_id: str
    downloaded_at: str
    estrutura: dict
    sections: Dict[str, str]
    source: str = ""
    status: Dict[str, int] = field(default_factory=dict)
    # Diagnostics of the download that made this bundle (spec 043, sample run);
    # not stored in the bundle file.
    calls: int = 0
    bytes_received: int = 0


class ILattesCurriculumSource(Protocol):
    def fetch(self, lattes_id: str) -> LattesBundle:
        """Downloads one whole curriculum, or raises ``LattesDownloadError``
        (``AccessCheckPage``, ``CurriculumUnavailable``). Never returns a
        partial bundle."""
        ...
