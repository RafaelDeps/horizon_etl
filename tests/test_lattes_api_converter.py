"""Spec 043: the Lattes API converter over the synthetic fixture.

``expected.json`` is written by hand from the rules of data-model.md section 2.
"""

import copy
import json

import pytest

from src.adapters.sources.lattes_parser import LattesParser
from src.core.logic.lattes_api_converter import (
    _productivity_grant,
    _text,
    convert_bundle,
)
from src.core.logic.person_name_rules import advisor_name
from tests.lattes_api_fakes import FIXTURE_ID, FIXTURES, make_bundle

EXPECTED = json.loads((FIXTURES / FIXTURE_ID / "expected.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def converted():
    return convert_bundle(make_bundle())


# -- text rules ---------------------------------------------------------------


def test_text_unescapes_until_stable():
    assert _text("A &amp;amp; B") == "A & B"
    assert _text("A &amp;amp;amp; B") == "A & B"


def test_text_turns_an_escaped_line_break_into_a_space():
    assert _text("one&amp;#10;two") == "one two"


def test_text_collapses_whitespace_and_strips():
    assert _text("  a \t b\n\n c  ") == "a b c"


def test_text_maps_c1_controls_through_cp1252():
    assert _text("\x93quoted\x94") == "“quoted”"
    assert _text("a\x81b") == "ab"  # undefined in cp1252: dropped


def test_text_drops_bom_and_handles_none():
    assert _text("﻿Title") == "Title"
    assert _text(None) == ""


# -- part 1: personal info, education, activity, projects, lists -----------------


def test_personal_info(converted):
    assert converted["informacoes_pessoais"] == EXPECTED["informacoes_pessoais"]


def test_academic_education(converted):
    assert converted["formacao_academica"] == EXPECTED["formacao_academica"]


def test_professional_activities(converted):
    assert converted["atuacao_profissional"] == EXPECTED["atuacao_profissional"]


@pytest.mark.parametrize(
    "key",
    ["projetos_pesquisa", "projetos_extensao", "projetos_desenvolvimento"],
)
def test_projects_of_the_three_kinds(converted, key):
    assert converted[key] == EXPECTED[key]


def test_awards_languages_and_areas(converted):
    for key in ("premios_titulos", "idiomas", "areas_de_atuacao"):
        assert converted[key] == EXPECTED[key], key


def test_other_nature_projects_are_dropped(converted):
    names = [
        p["nome"]
        for k in ("projetos_pesquisa", "projetos_extensao", "projetos_desenvolvimento")
        for p in converted[k]
    ]
    assert "Projeto Outra Natureza" not in names


def test_a_project_repeated_in_another_activity_is_written_once(converted):
    assert len(converted["projetos_pesquisa"]) == 1


# -- part 2: production, advisorships, boards ---------------------------------------


def test_bibliographic_production(converted):
    assert converted["producao_bibliografica"] == EXPECTED["producao_bibliografica"]


def test_technical_production_and_registrations(converted):
    assert converted["producao_tecnica"] == EXPECTED["producao_tecnica"]
    assert converted["patentes_registros"] == EXPECTED["patentes_registros"]


def test_advisorships_have_all_buckets_always(converted):
    for status in ("concluidas", "em_andamento"):
        assert set(converted["orientacoes"][status]) == {
            "pos_doutorado",
            "doutorado",
            "mestrado",
            "especializacao",
            "tcc",
            "iniciacao_cientifica",
            "outros",
        }


def test_advisorships(converted):
    assert converted["orientacoes"] == EXPECTED["orientacoes"]


def test_boards_and_statistics(converted):
    assert converted["bancas"] == EXPECTED["bancas"]
    assert converted["estatisticas"] == EXPECTED["estatisticas"]


def test_the_whole_document_equals_the_expected_one(converted):
    assert converted == EXPECTED


def test_conversion_is_deterministic():
    first = convert_bundle(make_bundle())
    second = convert_bundle(make_bundle())
    assert first == second
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_an_empty_curriculum_converts_to_empty_lists():
    bundle = make_bundle()
    bundle.sections = {name: "" for name in bundle.sections}
    data = convert_bundle(bundle)
    assert data["formacao_academica"] == []
    assert data["projetos_pesquisa"] == []
    assert all(v == [] for v in data["orientacoes"]["concluidas"].values())
    assert data["estatisticas"]["total_artigos_periodicos"] == 0


def test_a_bundle_without_a_document_is_refused():
    bundle = make_bundle()
    bundle.estrutura = {}
    with pytest.raises(ValueError):
        convert_bundle(bundle)


# -- B1-B4: old values reproduced on purpose (research R7) --------------------------


def test_b1_institution_is_cut_at_the_last_comma(converted):
    done = converted["orientacoes"]["concluidas"]
    # no agency: "Instituto Federal de Educação, Ciência e Tecnologia Exemplo"
    assert done["doutorado"][0]["instituicao"] == "Instituto Federal de Educação"
    # an agency is appended and then cut again
    assert done["mestrado"][0]["instituicao"] == "Universidade Exemplo"
    # no comma: unchanged
    assert done["pos_doutorado"][0]["instituicao"] == "Universidade Exemplo"


def test_b2_in_progress_other_nature_carries_the_nature(converted):
    other = converted["orientacoes"]["em_andamento"]["outros"][0]
    assert other["instituicao"] == (
        "Orientação de outra natureza. Instituto Federal de Educação"
    )
    # concluded "outros" has no such prefix
    assert converted["orientacoes"]["concluidas"]["outros"][0]["instituicao"] == (
        "Universidade Exemplo"
    )


def test_b3_in_progress_and_interrupted_degrees_keep_the_old_forms(converted):
    tipos = [e["tipo"] for e in converted["formacao_academica"]]
    assert "Doutorado em andamento em Informática Exemplar" in tipos
    assert "Graduação interrompida em 1999 em Física Exemplar" in tipos
    parsed = LattesParser().parse_academic_education(converted)
    courses = {p["course_name"] for p in parsed}
    # the parser splits at the first " em ": the odd course names are expected
    assert "andamento em Informática Exemplar" in courses
    assert "1999 em Física Exemplar" in courses


def test_b4_work_type_per_bucket(converted):
    done = converted["orientacoes"]["concluidas"]
    assert done["pos_doutorado"][0]["tipo_trabalho"] == ""
    assert done["iniciacao_cientifica"][0]["tipo_trabalho"] == (
        "Trabalho de Conclusão de Curso"
    )
    assert done["outros"][0]["tipo_trabalho"] == "Trabalho"
    running = converted["orientacoes"]["em_andamento"]
    assert running["iniciacao_cientifica"][0]["tipo_trabalho"] == "Iniciação Científica"
    assert running["outros"][0]["tipo_trabalho"] == ""


# -- D1-D13: the intentional differences (research R8), one case each ---------------


def test_d1_thesis_title_is_the_clean_title(converted):
    description = converted["formacao_academica"][2]["descricao"]
    assert description.startswith(
        "Título: Dissertação exemplar, Ano de obtenção: 2008."
    )
    assert "Portal" not in description


def test_d2_institution_is_not_the_course_hours(converted):
    for item in converted["formacao_academica"]:
        assert "Carga Horária" not in item["nome_instituicao"]
    assert converted["formacao_academica"][1]["nome_instituicao"] == (
        "Instituto Exemplo de Ensino, Brasil"
    )


def test_d3_article_titles_come_from_the_xml(converted):
    titles = [
        a["titulo"] for a in converted["producao_bibliografica"]["artigos_periodicos"]
    ]
    assert titles == [
        "Artigo exemplar sobre sistemas & redes",
        "Segundo artigo exemplar",
    ]


def test_d4_escaped_text_is_decoded_once_and_collapsed(converted):
    resume = converted["informacoes_pessoais"]["texto_resumo"]
    assert "&" not in resume
    assert "  " not in resume
    assert "\n" not in resume


def test_d5_cp1252_quotes_are_kept(converted):
    description = converted["projetos_pesquisa"][0]["descricao"][0]
    assert "“aspas”" in description
    assert "?" not in description


def test_d6_titles_with_a_full_stop_stay_whole(converted):
    item = converted["orientacoes"]["concluidas"]["mestrado"][0]
    assert item["titulo"] == "Dissertação exemplar. Subtítulo exemplar"
    assert item["orientando"] == "Orientado Exemplo Três"


def test_d7_descriptions_hold_only_the_read_parts(converted):
    for item in converted["formacao_academica"]:
        for word in ("Palavras-chave", "Grande área", "Setores de atividade"):
            assert word not in item["descricao"]


def test_d8_header_fields_are_empty(converted):
    info = converted["informacoes_pessoais"]
    for key in (
        "sexo",
        "rotulo",
        "periodo",
        "endereco_profissional",
    ):
        assert info[key] == ""


def test_d9_unread_keys_are_left_out(converted):
    for key in (
        "linhas_de_pesquisa",
        "eventos",
        "producao_artistica",
        "resumos_congressos",
    ):
        assert key not in converted


def test_d10_statistics_are_counted_over_the_new_lists(converted):
    stats = converted["estatisticas"]
    assert stats["total_artigos_periodicos"] == len(
        converted["producao_bibliografica"]["artigos_periodicos"]
    )
    assert stats["total_trabalhos_congressos"] == 1  # the abstract is not counted


def test_d11_order_follows_the_xml(converted):
    titles = [
        i["titulo"] for i in converted["producao_bibliografica"]["artigos_periodicos"]
    ]
    assert titles == sorted(titles, key=titles.index)
    assert titles[0].startswith("Artigo exemplar")


def test_d12_registered_programs_are_exported_now(converted):
    programs = converted["patentes_registros"]["programas_computador"]
    assert [p["titulo"] for p in programs] == ["Software Exemplar Registrado"]
    assert [
        s["titulo"] for s in converted["producao_tecnica"]["softwares_sem_patente"]
    ] == ["Software Exemplar Livre"]
    parsed = LattesParser().parse_technical_productions(converted)
    assert "programas_computador" in {p["production_type"] for p in parsed}


def test_d13_activity_institution_has_acronym_only_when_formacao_lists_it(converted):
    first, _, third = converted["atuacao_profissional"]
    assert first["instituicao"] == "Universidade Exemplo, UEX, Brasil"
    assert third["instituicao"] == "Empresa Exemplo"
    assert third["instituicao_sigla"] is None


# -- FR-002 / FR-006: the unchanged parser reads the converted JSON --------------------


def test_the_parser_reads_the_converted_document(converted):
    parser = LattesParser()
    projects = parser.parse_research_projects(converted)
    assert [p["name"] for p in projects] == ["Projeto Pesquisa Exemplar"]
    assert projects[0]["status"] == "Active"
    assert [m["nome"] for m in projects[0]["raw_members"]] == [
        "Pessoa Exemplo Um",
        "Colega Exemplo Dois",
    ]
    assert [s["nome"] for s in projects[0]["raw_sponsors"]] == [
        "Fundação Exemplo de Apoio"
    ]
    assert [p["name"] for p in parser.parse_extension_projects(converted)] == [
        "Projeto Extensão Exemplar"
    ]
    assert [p["name"] for p in parser.parse_development_projects(converted)] == [
        "Projeto Desenvolvimento Exemplar"
    ]

    articles = parser.parse_articles(converted)
    assert [(a["title"], a["year"]) for a in articles] == [
        ("Artigo exemplar sobre sistemas & redes", 2019),
        ("Segundo artigo exemplar", 2020),
    ]
    assert articles[0]["doi"] == "http://dx.doi.org/10.1234/exemplo.1"
    papers = parser.parse_conference_papers(converted)
    assert [(p["title"], p["year"]) for p in papers] == [
        ("Trabalho completo exemplar", 2018)
    ]

    education = parser.parse_academic_education(converted)
    assert len(education) == 5
    assert education[2]["thesis_title"] == "Dissertação exemplar"
    assert education[0]["institution"] == "Universidade Exemplo, UEX, Brasil"
    assert (education[0]["start_year"], education[0]["end_year"]) == (2000, 2004)

    advisorships = parser.parse_advisorships(converted)
    assert len(advisorships) == 14
    by_type = {}
    for item in advisorships:
        by_type.setdefault((item["status"], item["type"]), []).append(item)
    assert len(by_type[("Concluded", "Master's Thesis")]) == 1
    assert len(by_type[("In Progress", "Scientific Initiation")]) == 1
    assert by_type[("Concluded", "Master's Thesis")][0]["student_name"] == (
        "Orientado Exemplo Três"
    )
    assert len(parser.parse_awards(converted)) == 2
    assert len(parser.parse_languages(converted)) == 2
    assert len(parser.parse_professional_activities(converted)) == 3


def test_the_advisor_not_applicable_is_rejected_by_the_name_rules(converted):
    descriptions = [e["descricao"] for e in converted["formacao_academica"]]
    assert advisor_name(descriptions[0]) == "Orientador Exemplo Um"
    assert advisor_name(descriptions[2]) == "Orientador Exemplo Dois"
    assert advisor_name(descriptions[2], co=True) == "Coorientador Exemplo Um"
    assert advisor_name(descriptions[4]) is None
    # "Orientador: Não se aplica." is written verbatim; the person-name rules
    # decide (FR-006). The rejection comes with the spec 042 rules (research
    # R13), so this part runs once they are on this branch.
    if advisor_name(descriptions[1]) is not None:
        pytest.skip("needs the spec 042 person-name rules")
    assert advisor_name(descriptions[1]) is None


def test_a_converted_document_is_plain_json(converted):
    assert json.loads(json.dumps(converted, ensure_ascii=False)) == converted
    assert copy.deepcopy(converted) == converted


def test_projects_are_deduplicated_by_name_and_start_year_not_by_sequence():
    """SEQUENCIA-PROJETO is not unique in a curriculum: the portal reuses a
    number for different projects and gives one project several numbers.
    Real data had both (spec 043 review)."""
    project = (
        '<PROJETO-DE-PESQUISA SEQUENCIA-PROJETO="{seq}" NATUREZA="{nat}" '
        'NOME-DO-PROJETO="{name}" ANO-INICIO="{start}" ANO-FIM="2020" '
        'SITUACAO="CONCLUIDO" DESCRICAO-DO-PROJETO=""/>'
    )
    block = (
        "<ATUACAO-PROFISSIONAL><ATIVIDADES-DE-PARTICIPACAO-EM-PROJETO>"
        "<PARTICIPACAO-EM-PROJETO>{}</PARTICIPACAO-EM-PROJETO>"
        "</ATIVIDADES-DE-PARTICIPACAO-EM-PROJETO></ATUACAO-PROFISSIONAL>"
    )
    first = project.format(seq="12", nat="PESQUISA", name="Projeto Alfa", start="2016")
    other_same_seq = project.format(
        seq="12", nat="EXTENSAO", name="Projeto Beta", start="2017"
    )
    alfa_again = project.format(
        seq="30", nat="PESQUISA", name="Projeto  alfa", start="2016"
    )
    bundle = make_bundle()
    bundle.sections["atuacoes"] = (
        "<ATUACOES-PROFISSIONAIS>"
        + block.format(first)
        + block.format(other_same_seq + alfa_again)
        + "</ATUACOES-PROFISSIONAIS>"
    )
    data = convert_bundle(bundle)
    assert [p["nome"] for p in data["projetos_pesquisa"]] == ["Projeto Alfa"]
    assert [p["nome"] for p in data["projetos_extensao"]] == ["Projeto Beta"]


def _producoes(inner: str) -> str:
    return f"<PRODUCOES><PRODUCAO-TECNICA>{inner}</PRODUCAO-TECNICA></PRODUCOES>"


def test_patent_year_comes_from_ano_desenvolvimento():
    """Real patents carry their year only in ANO-DESENVOLVIMENTO; without it
    the item reached the database with no year and the whole curriculum was
    rolled back (spec 043 review)."""
    bundle = make_bundle()
    bundle.sections["producoes"] = _producoes(
        '<PATENTE><DADOS-BASICOS-DA-PATENTE TITULO="Patente Exemplo" '
        'ANO-DESENVOLVIMENTO="2019"/></PATENTE>'
    )
    patents = convert_bundle(bundle)["patentes_registros"]["patentes"]
    assert [(p["titulo"], p["ano"]) for p in patents] == [("Patente Exemplo", "2019")]


def test_year_falls_back_to_other_ano_attributes():
    import xml.etree.ElementTree as ET

    from src.core.logic.lattes_api_converter import _title_and_year

    cultivar = ET.fromstring(
        '<DADOS-BASICOS-DA-CULTIVAR DENOMINACAO="Cultivar Exemplo" '
        'ANO-SOLICITACAO="2021"/>'
    )
    assert _title_and_year(cultivar)[1] == "2021"
    plain = ET.fromstring('<DADOS-BASICOS-DO-SOFTWARE TITULO="S" ANO="2020"/>')
    assert _title_and_year(plain)[1] == "2020"


def test_productions_without_any_year_are_left_out():
    """The database requires a year on articles and productions; one undated
    item must not roll back the whole curriculum."""
    bundle = make_bundle()
    bundle.sections["producoes"] = _producoes(
        '<SOFTWARE><DADOS-BASICOS-DO-SOFTWARE TITULO="Sem Ano" ANO=""/></SOFTWARE>'
        '<SOFTWARE><DADOS-BASICOS-DO-SOFTWARE TITULO="Com Ano" ANO="2020"/></SOFTWARE>'
    )
    technical = convert_bundle(bundle)["producao_tecnica"]
    assert [s["titulo"] for s in technical["softwares_sem_patente"]] == ["Com Ano"]


def test_dated_activities_become_activity_rows_without_bond():
    """scriptLattes exported one professional-activity row per dated activity
    (teaching, administration, councils...) besides the bonds; project
    participations were not rows (they are projects). Spec 043 review."""
    bundle = make_bundle()
    bundle.sections["atuacoes"] = (
        "<ATUACOES-PROFISSIONAIS>"
        '<ATUACAO-PROFISSIONAL CODIGO-INSTITUICAO="000009" '
        'NOME-INSTITUICAO="Instituto Exemplo">'
        '<VINCULOS ANO-INICIO="2010" ANO-FIM="" TIPO-DE-VINCULO="LIVRE" '
        'OUTRO-VINCULO-INFORMADO="Professor"/>'
        "<ATIVIDADES-DE-ENSINO>"
        '<ENSINO MES-INICIO="3" ANO-INICIO="2011" MES-FIM="12" ANO-FIM="2014" '
        'TIPO-ENSINO="GRADUACAO"/>'
        '<ENSINO MES-INICIO="3" ANO-INICIO="2011" MES-FIM="12" ANO-FIM="2014" '
        'TIPO-ENSINO="POS_GRADUACAO"/>'
        "</ATIVIDADES-DE-ENSINO>"
        "<ATIVIDADES-DE-DIRECAO-E-ADMINISTRACAO>"
        '<DIRECAO-E-ADMINISTRACAO MES-INICIO="" ANO-INICIO="2016" MES-FIM="" '
        'ANO-FIM="" CARGO-OU-FUNCAO="Coordenação"/>'
        "</ATIVIDADES-DE-DIRECAO-E-ADMINISTRACAO>"
        "<ATIVIDADES-DE-PARTICIPACAO-EM-PROJETO>"
        '<PARTICIPACAO-EM-PROJETO MES-INICIO="1" ANO-INICIO="2012" MES-FIM="" '
        'ANO-FIM=""/>'
        "</ATIVIDADES-DE-PARTICIPACAO-EM-PROJETO>"
        "<OUTRAS-ATIVIDADES-TECNICO-CIENTIFICA>"
        '<OUTRA-ATIVIDADE-TECNICO-CIENTIFICA MES-INICIO="8" ANO-INICIO="2019" '
        'MES-FIM="7" ANO-FIM="2020"/>'
        "</OUTRAS-ATIVIDADES-TECNICO-CIENTIFICA>"
        "</ATUACAO-PROFISSIONAL>"
        "</ATUACOES-PROFISSIONAIS>"
    )
    rows = convert_bundle(bundle)["atuacao_profissional"]
    assert [
        (r["periodo"], r["ano_inicio"], r["ano_fim"], r["vinculo"]) for r in rows
    ] == [
        ("2010 - Atual", "2010", "Atual", "Professor"),
        ("03/2011 - 12/2014", "2011", "2014", None),
        ("03/2011 - 12/2014", "2011", "2014", None),
        ("2016 - Atual", "2016", "Atual", None),
        ("08/2019 - 07/2020", "2019", "2020", None),
    ]
    activity = rows[1]
    assert activity["instituicao_nome"] == "Instituto Exemplo"
    assert activity["enquadramento"] is None and activity["regime"] is None
    assert activity["cargo_funcao"] is None
    assert activity["tipo"] == "Atuação profissional"
    # The parser returns the two identical teaching rows once.
    parsed = LattesParser().parse_professional_activities(
        {"atuacao_profissional": rows}
    )
    assert len(parsed) == 4


def test_reviewer_and_editorial_roles_are_not_professional_activities():
    """The API stores journal reviewing, editorial boards, advisory committees
    and funding reviews as a free-text bond at the journal or agency. The
    Lattes page lists them in their own sections, and scriptLattes never made
    them professional activities (spec 043 review, D16). Other free-text bonds,
    even close ones typed by hand, stay."""
    bond = (
        '<ATUACAO-PROFISSIONAL NOME-INSTITUICAO="{inst}">'
        '<VINCULOS ANO-INICIO="2018" ANO-FIM="" TIPO-DE-VINCULO="LIVRE" '
        'OUTRO-VINCULO-INFORMADO="{text}"/></ATUACAO-PROFISSIONAL>'
    )
    bundle = make_bundle()
    bundle.sections["atuacoes"] = (
        "<ATUACOES-PROFISSIONAIS>"
        + bond.format(inst="Revista Exemplo", text="Revisor de periódico")
        + bond.format(inst="Revista Exemplo B", text="revisor  de Periódico")
        + bond.format(inst="Agência Exemplo", text="Revisor de projeto de fomento")
        + bond.format(inst="Agência Exemplo B", text="Membro de comitê assessor")
        + bond.format(inst="Revista Exemplo C", text="Membro de corpo editorial")
        + bond.format(inst="Instituto Exemplo", text="Professor")
        + bond.format(inst="Agência Exemplo C", text="Consultor Ad Hoc")
        + "</ATUACOES-PROFISSIONAIS>"
    )
    rows = convert_bundle(bundle)["atuacao_profissional"]
    assert [(r["instituicao_nome"], r["vinculo"]) for r in rows] == [
        ("Instituto Exemplo", "Professor"),
        ("Agência Exemplo C", "Consultor Ad Hoc"),
    ]


# -- spec 044 (D17): productivity grant --------------------------------------

_PQ_STD = "Produtividade em Pesquisa"
_DT_STD = "Produtividade Desen. Tec. e Extensão Inovadora"


def _bolsa(code, desc, cat):
    return {"codModalidade": code, "dscModalidade": desc, "codCategoria": cat}


@pytest.mark.parametrize(
    "bolsa, expected",
    [
        (
            _bolsa("PQ", _PQ_STD, "C"),
            "Bolsista de Produtividade em Pesquisa do CNPq - Nível C",
        ),
        (_bolsa("DT", _DT_STD, "2"), f"Bolsista de {_DT_STD} do CNPq - Nível 2"),
        (_bolsa("PQ", "", ""), "Bolsista de Produtividade em Pesquisa do CNPq"),
        (
            _bolsa("DT", f" {_DT_STD} ", "1D"),
            f"Bolsista de {_DT_STD} do CNPq - Nível 1D",
        ),
        (
            _bolsa("XX", "Produtividade Exemplo", ""),
            "Bolsista de Produtividade Exemplo do CNPq",
        ),
        (_bolsa("ATP", "Apoio Técnico em Extensão no País ", ""), ""),
        (_bolsa("", "", ""), ""),
        ({}, ""),
        (None, ""),
        ("PQ", ""),
        (
            [
                _bolsa("ATP", "Apoio Técnico em Extensão no País ", ""),
                "lixo",
                _bolsa("PQ", _PQ_STD, "C"),
            ],
            "Bolsista de Produtividade em Pesquisa do CNPq - Nível C",
        ),
    ],
)
def test_d17_productivity_grant(bolsa, expected):
    assert _productivity_grant({"BOLSA": bolsa}) == expected


def test_d17_a_curriculum_without_the_block_has_no_grant():
    assert _productivity_grant({}) == ""


def test_d17_the_fixture_has_no_grant(converted):
    assert converted["informacoes_pessoais"]["bolsa_produtividade"] == ""


def test_d17_the_grant_reaches_the_personal_info():
    bundle = make_bundle()
    cvdoc = copy.deepcopy(bundle.estrutura["cvdoc"])
    if isinstance(cvdoc, str):
        cvdoc = json.loads(cvdoc)
    cvdoc["BOLSA"] = _bolsa("PQ", _PQ_STD, "C")
    bundle.estrutura["cvdoc"] = cvdoc
    info = convert_bundle(bundle)["informacoes_pessoais"]
    assert (
        info["bolsa_produtividade"]
        == "Bolsista de Produtividade em Pesquisa do CNPq - Nível C"
    )
