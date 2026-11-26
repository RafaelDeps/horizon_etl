"""Spec 043 (FR-010): the Lattes API fixtures hold only invented data."""

import re
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "lattes_api"
ALLOWED_IDS = {"0000000000000001", "0000000000000002"}
SIXTEEN_DIGITS = re.compile(r"(?<!\d)\d{16}(?!\d)")
CPF_LIKE = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")


def test_fixture_directories_use_only_the_invented_ids():
    ids = {p.name for p in FIXTURES.iterdir() if p.is_dir()}
    assert ids == ALLOWED_IDS


def test_no_fixture_file_holds_another_id_or_a_cpf_like_number():
    files = [p for p in FIXTURES.rglob("*") if p.is_file()]
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert set(SIXTEEN_DIGITS.findall(text)) <= ALLOWED_IDS, path
        assert not CPF_LIKE.search(text), path
