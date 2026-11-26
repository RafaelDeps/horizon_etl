"""Contract of the person name rules (spec 041, contracts/dashboard-fixes.md,
sections 1 and 2)."""

import pytest

from src.core.logic.person_name_rules import (
    advisor_name,
    is_name_fragment,
    is_no_advisor,
    is_role_label,
)

FRAGMENTS = [
    None,
    "",
    "  ",
    "..",
    "Dr",
    "Dr.",
    "Dra",
    "Drª",
    "Prof",
    "PROF",
    "Profa",
    "Profª",
    "Pro",
    "Ph",
    "PhD",
    "MSc",
    "M",
    "D",
    "DSc",
    "Me",
    "Ma",
    "J",
    "H",
    "1",
    "2",
    "-",
    "xxx",
    "Licenciatura",
    "Esp",
    "Eng",
    "Ing",
]

NAMES = [
    "Graciela",
    "Alan",
    "Adélia",
    "Rhian",
    "Elson",
    "José Antônio da Silva",
    "C. Silva",
]


@pytest.mark.parametrize("text", FRAGMENTS)
def test_fragments(text):
    assert is_name_fragment(text) is True


@pytest.mark.parametrize("text", NAMES)
def test_names_are_not_fragments(text):
    assert is_name_fragment(text) is False


ADVISORS = [
    (
        "Orientador: Prof. Dr. José Antônio da Silva. Bolsista do(a): Fundação "
        "de Amparo à Pesquisa do Estado de Minas Gerais.",
        "José Antônio da Silva",
        None,
    ),
    (
        "Orientador: Dr. José Rafael Cápua Proveti. Coorientador: Dr. Wanderley "
        "Cardoso Celeste. Bolsista do(a): Coordenação de Aperfeiçoamento.",
        "José Rafael Cápua Proveti",
        "Wanderley Cardoso Celeste",
    ),
    (
        "Orientador: Ph.D. Alberto Ferreira de Souza, Ph.D. Hansjorg Schneebeli.",
        "Alberto Ferreira de Souza",
        None,
    ),
    (
        "Orientador: M.Sc. Rostan Piccoli, D.Sc. Sergio Antônio Andrade de Freita.",
        "Rostan Piccoli",
        None,
    ),
    (
        "Orientador: Profa. DSc. Luciana Rodrigues Cardoso Trigueiro.",
        "Luciana Rodrigues Cardoso Trigueiro",
        None,
    ),
    (
        "Orientador: Profa. Michèle Schubert Pfeil. Coorientador: Prof. Ronaldo "
        "C. Battista e Prof. Romildo D. Toledo Filho.",
        "Michèle Schubert Pfeil",
        "Ronaldo C. Battista",
    ),
    (
        "Orientador: PROF. DR. CREDINE SILVA DE MENEZES. Grande área: Engenharias",
        "CREDINE SILVA DE MENEZES",
        None,
    ),
    (
        "Orientador: Profª. Drª. Isabel Ferin Cunha). Título: A modalização",
        "Isabel Ferin Cunha",
        None,
    ),
    (
        "Orientador: 1.Zilma Rodrigues da Silva. 2.Margarida M. A. de Vasconcelos.",
        "Zilma Rodrigues da Silva",
        None,
    ),
    (
        "Orientador: Pro. Dr. Jorge Luiz Viesenteiner. Coorientador: Não Definido. "
        "Palavras-chave: Affordances; Emoções.",
        "Jorge Luiz Viesenteiner",
        None,
    ),
    ("Orientador: Edson Terra.", "Edson Terra", None),
    ("Orientador: -.", None, None),
    ("Orientador: ..", None, None),
    ("Orientador: xxx.", None, None),
    ("Orientador: Licenciatura.", None, None),
    ("Orientador: Alan.", "Alan", None),
    ("Coorientador: Maria Souza. Orientador: João Lima.", "João Lima", "Maria Souza"),
    ("Título: Um estudo, Ano de obtenção: 2010.", None, None),
    # Found on the curricula of 2026-11-17 (branch 041, T014).
    (
        "Orientador: Msc: Talita Miranda Teixeira Xavier.",
        "Talita Miranda Teixeira Xavier",
        None,
    ),
    (
        "Orientador: Paulo Faria Santos Amaral http://lattes.cnpq.br/9805377939.",
        "Paulo Faria Santos Amaral",
        None,
    ),
    ("Orientador: Esp. Ana Maria Souza.", "Ana Maria Souza", None),
    ("Orientador: Ing. Fulano de Tal.", "Fulano de Tal", None),
    ("Orientador: . Ano de interrupção: 2005.", None, None),
    ("Orientador: Engracia Souza Lima.", "Engracia Souza Lima", None),
    ("", None, None),
    (None, None, None),
]


@pytest.mark.parametrize("description, advisor, co_advisor", ADVISORS)
def test_advisor_name(description, advisor, co_advisor):
    assert advisor_name(description) == advisor
    assert advisor_name(description, co=True) == co_advisor


@pytest.mark.parametrize("description, advisor, co_advisor", ADVISORS)
def test_an_advisor_is_never_a_fragment(description, advisor, co_advisor):
    for name in (advisor_name(description), advisor_name(description, co=True)):
        assert name is None or not is_name_fragment(name)


# Spec 042, contracts/person-name-rules.md, section 1 (honorific ordinals).
ORDINALS = [
    ("Coorientador: Dr.ª Andréa Pontes Viana.", False, None),
    ("Coorientador: Dr.ª Andréa Pontes Viana.", True, "Andréa Pontes Viana"),
    ("Orientador: Prof.ª Maria Souza.", False, "Maria Souza"),
    ("Orientador: Prof.ª Maria Souza.", True, None),
    ("Orientador: Dr.a Maria Souza.", False, "Maria Souza"),
    ("Orientador: Dr.ªMaria Souza.", False, "Maria Souza"),
    ("Orientador: Dr. ª Maria Souza.", False, "Maria Souza"),
    ("Orientador: Prof. Dr.º Hélio Rosetti Júnior.", False, "Hélio Rosetti Júnior"),
    ("Orientador: Prof.º Drº Cherlio Scandian.", False, "Cherlio Scandian"),
    ("Orientador: Dr. José Souza.", False, "José Souza"),
    ("Orientador: Drª Ana Souza.", False, "Ana Souza"),
    ("Orientador: Dra Ana Souza.", False, "Ana Souza"),
    ("Orientador: Prof. José Souza.", False, "José Souza"),
    ("Orientador: Dr.Ana Souza.", False, "Ana Souza"),
    ("Orientador: Dr. A. Souza.", False, "A. Souza"),
    ("Orientador: Drumond Silva.", False, "Drumond Silva"),
    ("Orientador: Profeta Lima.", False, "Profeta Lima"),
    ("Orientador: Draghi Lima.", False, "Draghi Lima"),
    ("Orientador: Drumond Silva.", True, None),
]


@pytest.mark.parametrize("description,co,expected", ORDINALS)
def test_honorific_ordinals(description, co, expected):
    assert advisor_name(description, co=co) == expected


# Section 2 ("no advisor" statements).
NO_ADVISOR_TEXTS = [
    ("Orientador: Não aplica.", None),
    ("Título: não houve. Orientador: não consta.", None),
    ("Título: Não exigida. Orientador: Não exigido.", None),
    ("Título: NÃO TEVE.. Orientador: NÃO EXISTE..", None),
    ("Orientador: Não se aplica..", None),
    ("Título: Não se Aplicou. Orientador: Não se Aplicou.", None),
    ("Orientador: Não Houve Orientador.", None),
    ("Orientador: Nao houve necessidade de monografia.", None),
    ("Orientador: NAO HOUVE.", None),
    ("Orientador: Sem orientador.", None),
    ("Orientador: sem orientador", None),
    ("Orientador: Nenhum.", None),
    ("Orientador: Inexistente.", None),
    ("Orientador: N/A.", None),
    ("Orientador: -.", None),
    ("Orientador: Naomi Souza.", "Naomi Souza"),
    ("Orientador: Nao Nguyen.", "Nao Nguyen"),
    ("Orientador: Maria da Silva e Souza.", "Maria da Silva e Souza"),
    ("Orientador: Curso sem orientador.", "Curso sem orientador"),
]


@pytest.mark.parametrize("description,expected", NO_ADVISOR_TEXTS)
def test_no_advisor_statements(description, expected):
    assert advisor_name(description) == expected


def test_co_advisor_not_defined():
    assert advisor_name("Coorientador: Não Definido.", co=True) is None


@pytest.mark.parametrize(
    "text",
    [
        "Não houve",
        "NÃO EXISTE",
        "não consta",
        "nÃo sei",
        "Nao houve necessidade",
        "NAO HOUVE",
        "sem orientador",
        "SEM ORIENTADOR",
        "Inexistente",
        "n/a",
        "N/A",
        "-",
        "Nenhum",
        "Não há",
        "nao definida",
    ],
)
def test_is_no_advisor_true(text):
    assert is_no_advisor(text) is True


@pytest.mark.parametrize("text", ["Nao Nguyen", "Naomi Souza", "Nao", "Ana Não"])
def test_is_no_advisor_false(text):
    assert is_no_advisor(text) is False


# Section 3 (role labels).
@pytest.mark.parametrize(
    "text",
    [
        "- Integrante",
        "- Coordenador",
        "coordenador",
        "Coordenadora",
        "INTEGRANTE",
        "Bolsista",
        "estudante",
        "Colaborador",
        "colaboradora",
        "Pesquisador",
        "PESQUISADORA",
        "- Estudante.",
        "  bolsista  ",
    ],
)
def test_role_labels(text):
    assert is_role_label(text) is True


@pytest.mark.parametrize(
    "text",
    ["João Integrante", "Coordenador do projeto", "Pesquisador(a)", None, ""] + NAMES,
)
def test_not_role_labels(text):
    assert is_role_label(text) is False


@pytest.mark.parametrize(
    "description,expected",
    [
        ("Orientador: Coordenador.", None),
        ("Orientador: - Integrante.", None),
        ("Orientador: João Integrante.", "João Integrante"),
    ],
)
def test_advisor_role_labels(description, expected):
    assert advisor_name(description) == expected
