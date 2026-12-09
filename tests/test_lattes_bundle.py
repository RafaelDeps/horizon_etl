"""Spec 043: the stored Lattes API bundle and its validity check."""

import json

import pytest

from src.core.logic.lattes_bundle import (
    bundle_to_dict,
    is_curriculum_bundle,
    lattes_json_file_name,
    read_bundle,
    write_bundle,
)
from src.core.ports.lattes_source import SECTION_NAMES
from tests.lattes_api_fakes import FIXTURE_ID, make_bundle, write_fake_bundle


def _rewrite(path, change):
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_a_written_bundle_reads_back_and_is_valid(tmp_path):
    path = write_fake_bundle(tmp_path)
    assert path == tmp_path / FIXTURE_ID
    bundle = read_bundle(path)
    assert bundle_to_dict(bundle) == bundle_to_dict(make_bundle())
    assert is_curriculum_bundle(path, FIXTURE_ID)


def test_write_leaves_no_temporary_file(tmp_path):
    write_fake_bundle(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == [FIXTURE_ID]


def test_a_failed_write_keeps_the_previous_bundle(tmp_path, monkeypatch):
    path = write_fake_bundle(tmp_path)
    before = path.read_bytes()

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("src.core.logic.lattes_bundle.os.replace", boom)
    with pytest.raises(OSError):
        write_bundle(str(tmp_path), make_bundle())
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == [FIXTURE_ID]


def test_a_bundle_of_another_id_is_not_valid(tmp_path):
    path = write_fake_bundle(tmp_path)
    assert not is_curriculum_bundle(path, "0000000000000002")


def test_a_bundle_with_a_wrong_cv_id_inside_is_not_valid(tmp_path):
    path = write_fake_bundle(tmp_path)

    def change(data):
        cvdoc = json.loads(data["estrutura"]["cvdoc"])
        cvdoc["NUMERO-IDENTIFICADOR"] = "0000000000000002"
        data["estrutura"]["cvdoc"] = json.dumps(cvdoc)

    _rewrite(path, change)
    assert not is_curriculum_bundle(path, FIXTURE_ID)


def test_a_missing_section_is_not_valid(tmp_path):
    path = write_fake_bundle(tmp_path)
    _rewrite(path, lambda d: d["sections"].pop("bancas"))
    assert not is_curriculum_bundle(path, FIXTURE_ID)


def test_an_empty_name_is_not_valid(tmp_path):
    path = write_fake_bundle(tmp_path)

    def change(data):
        cvdoc = json.loads(data["estrutura"]["cvdoc"])
        cvdoc["DADOS-GERAIS"]["NOME-COMPLETO"] = "  "
        data["estrutura"]["cvdoc"] = json.dumps(cvdoc)

    _rewrite(path, change)
    assert not is_curriculum_bundle(path, FIXTURE_ID)


def test_all_sections_empty_is_not_valid(tmp_path):
    path = write_fake_bundle(tmp_path)

    def change(data):
        for name in SECTION_NAMES:
            data["sections"][name] = ""

    _rewrite(path, change)
    assert not is_curriculum_bundle(path, FIXTURE_ID)


def test_some_empty_sections_are_still_valid(tmp_path):
    path = write_fake_bundle(tmp_path)
    _rewrite(path, lambda d: d["sections"].update({"idiomas": ""}))
    assert is_curriculum_bundle(path, FIXTURE_ID)


def test_an_html_section_is_not_valid(tmp_path):
    path = write_fake_bundle(tmp_path)
    _rewrite(path, lambda d: d["sections"].update({"idiomas": "<!DOCTYPE html><html>"}))
    assert not is_curriculum_bundle(path, FIXTURE_ID)


def test_a_wrong_format_is_not_valid(tmp_path):
    path = write_fake_bundle(tmp_path)
    _rewrite(path, lambda d: d.update({"format": "other/2"}))
    assert not is_curriculum_bundle(path, FIXTURE_ID)


def test_a_corrupt_file_is_not_valid(tmp_path):
    path = tmp_path / FIXTURE_ID
    path.write_text("{not json", encoding="utf-8")
    assert not is_curriculum_bundle(path, FIXTURE_ID)
    with pytest.raises(ValueError):
        read_bundle(path)


def test_an_access_check_page_is_not_valid(tmp_path):
    path = tmp_path / FIXTURE_ID
    path.write_text("<!doctype html><html><script>recaptcha</script>", "utf-8")
    assert not is_curriculum_bundle(path, FIXTURE_ID)


def test_an_absent_file_is_not_valid(tmp_path):
    assert not is_curriculum_bundle(tmp_path / FIXTURE_ID, FIXTURE_ID)


def test_json_file_name_follows_the_old_rule():
    assert (
        lattes_json_file_name(3, "Pessoa  Exemplo-Um, Jr.", "0000000000000001")
        == "03_Pessoa-Exemplo-Um-Jr_0000000000000001.json"
    )
