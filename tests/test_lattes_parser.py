import pytest

from src.adapters.sources.lattes_parser import LattesParser


@pytest.fixture
def parser():
    return LattesParser()


@pytest.fixture
def sample_data():
    return {
        "projetos_pesquisa": [
            {
                "nome": "Projeto Pesquisa 1",
                "ano_inicio": "2020",
                "ano_conclusao": "Atual",
                "descricao": [
                    "Descrição: Descricao do projeto. Situação: Em andamento; Natureza: Pesquisa."
                ],
                "integrantes": [{"nome": "Pesquisador A", "papel": "Coordenador"}],
            }
        ],
        "projetos_extensao": [
            {
                "nome": "Projeto Extensao 1",
                "ano_inicio": "2021",
                "ano_conclusao": "2022",
                "descricao": [
                    "Descrição: Descricao extensao. Situação: Concluído; Natureza: Extensão."
                ],
                "integrantes": [],
            }
        ],
        "projetos_desenvolvimento": [
            {
                "nome": "Projeto Dev 1",
                "ano_inicio": "2019",
                "ano_conclusao": "2019",
                "descricao": [
                    "Descrição: Descricao dev. Situação: Concluído; Natureza: Desenvolvimento."
                ],
                "integrantes": [],
            }
        ],
        "producao_bibliografica": {
            "artigos_periodicos": [
                {
                    "titulo": "Artigo Periodico 1",
                    "ano": 2022,
                    "autores": "Autor A; Autor B",
                    "revista": "Revista Cientifica",
                    "volume": "10",
                    "paginas": "1-10",
                    "doi": "10.1234/artigo1",
                }
            ],
            "trabalhos_completos_congressos": [
                {
                    "titulo": "Trabalho Congresso 1",
                    "ano": 2023,
                    "autores": "Autor C; Autor D",
                    "evento": "Congresso Internacional",
                    "paginas": "100-110",
                }
            ],
        },
    }


def test_parse_research_projects(parser, sample_data):
    projects = parser.parse_research_projects(sample_data)
    assert len(projects) == 1
    p = projects[0]
    assert p["name"] == "Projeto Pesquisa 1"
    assert p["start_year"] == 2020
    assert p["end_year"] is None
    assert p["status"] == "Active"
    assert p["initiative_type_name"] == "Research Project"
    assert "Descricao do projeto" in p["description"]


def test_parse_extension_projects(parser, sample_data):
    projects = parser.parse_extension_projects(sample_data)
    assert len(projects) == 1
    p = projects[0]
    assert p["name"] == "Projeto Extensao 1"
    assert p["start_year"] == 2021
    assert p["end_year"] == 2022
    assert p["status"] == "Concluded"
    assert p["initiative_type_name"] == "Extension Project"


def test_parse_development_projects(parser, sample_data):
    projects = parser.parse_development_projects(sample_data)
    assert len(projects) == 1
    p = projects[0]
    assert p["name"] == "Projeto Dev 1"
    assert p["initiative_type_name"] == "Development Project"


def test_parse_articles(parser, sample_data):
    articles = parser.parse_articles(sample_data)
    assert len(articles) == 1
    a = articles[0]
    assert a["title"] == "Artigo Periodico 1"
    assert a["year"] == 2022
    assert a["journal_conference"] == "Revista Cientifica"
    assert a["doi"] == "10.1234/artigo1"
    assert a["type"] == "Journal"


def test_parse_conference_papers(parser, sample_data):
    papers = parser.parse_conference_papers(sample_data)
    assert len(papers) == 1
    p = papers[0]
    assert p["title"] == "Trabalho Congresso 1"
    assert p["year"] == 2023
    assert p["journal_conference"] == "Congresso Internacional"
    assert p["type"] == "Conference Event"


def test_clean_description(parser):
    raw = "Descrição: Minha descrição aqui. Situação: Em andamento; Natureza: Pesquisa."
    clean = parser._clean_description(raw)
    assert clean == "Minha descrição aqui"

    raw2 = "Descrição: Apenas descrição."
    clean2 = parser._clean_description(raw2)
    assert clean2 == "Apenas descrição"


# --- awards / languages / professional activities / technical productions ---


@pytest.fixture
def extras_data():
    return {
        "premios_titulos": [
            {"descricao": "1o Lugar Innova 2014", "ano": 2014},
            {"descricao": "", "ano": 2020},  # sem titulo -> ignorado
            "nao-dict",  # ignorado
        ],
        "idiomas": [
            {
                "nome": "Inglês",
                "compreende": "Bem",
                "fala": "Bem",
                "le": "Bem",
                "escreve": "Bem",
            },
            {"nome": "", "compreende": "Pouco"},  # sem nome -> ignorado
        ],
        "atuacao_profissional": [
            {
                "instituicao": "IFES, Brasil.",
                "instituicao_sigla": "IFES",
                "periodo": "2014 - Atual",
                "ano_inicio": "2014",
                "ano_fim": "Atual",
                "vinculo": "Servidor",
                "tipo": "Atuação profissional",
            },
            {"instituicao": "UFES", "ano_inicio": "2010", "ano_fim": "2013"},
            {"instituicao": ""},  # sem instituicao -> ignorado
        ],
        "producao_tecnica": {
            "softwares_sem_patente": [
                {"titulo": "Sincap", "ano": 2015, "autores": "FULANO, F."},
                {"titulo": ""},  # ignorado
            ],
            "entrevistas": "nao-lista",  # ignorado
        },
        "patentes_registros": {
            "patentes": [{"titulo": "Patente X", "ano": 2018}],
        },
    }


def test_parse_awards(parser, extras_data):
    r = parser.parse_awards(extras_data)
    assert len(r) == 1
    assert r[0] == {"title": "1o Lugar Innova 2014", "year": 2014}


def test_parse_languages(parser, extras_data):
    r = parser.parse_languages(extras_data)
    assert len(r) == 1
    assert r[0]["language"] == "Inglês"
    assert r[0]["comprehension"] == "Bem" and r[0]["writing"] == "Bem"


def test_parse_professional_activities_current_and_closed(parser, extras_data):
    r = parser.parse_professional_activities(extras_data)
    assert len(r) == 2
    current, closed = r[0], r[1]
    assert current["current"] is True and current["end_year"] is None
    assert current["start_year"] == 2014
    assert closed["current"] is False and closed["end_year"] == 2013


def test_parse_technical_productions_includes_patents(parser, extras_data):
    r = parser.parse_technical_productions(extras_data)
    titles = {x["title"] for x in r}
    assert titles == {"Sincap", "Patente X"}
    by_title = {x["title"]: x for x in r}
    assert by_title["Sincap"]["production_type"] == "softwares_sem_patente"
    assert by_title["Patente X"]["production_type"] == "patentes"


def test_parse_extras_empty_when_sections_absent(parser):
    assert parser.parse_awards({}) == []
    assert parser.parse_languages({}) == []
    assert parser.parse_professional_activities({}) == []
    assert parser.parse_technical_productions({}) == []


def test_project_status_inference(parser):
    from datetime import date

    current_year = date.today().year
    data = {
        "projetos_pesquisa": [
            {
                "nome": "Projeto Ano Corrente",
                "ano_inicio": str(current_year - 1),
                "ano_conclusao": str(current_year),
            },
            {
                "nome": "Projeto Futuro",
                "ano_inicio": str(current_year),
                "ano_conclusao": str(current_year + 1),
            },
            {
                "nome": "Projeto Passado",
                "ano_inicio": str(current_year - 3),
                "ano_conclusao": str(current_year - 1),
            },
        ]
    }
    projects = parser.parse_research_projects(data)
    by_name = {p["name"]: p for p in projects}

    assert by_name["Projeto Ano Corrente"]["status"] == "Active"
    assert by_name["Projeto Futuro"]["status"] == "Active"
    assert by_name["Projeto Passado"]["status"] == "Concluded"


# --- spec 034: every different activity is parsed, with the right institution ---

IFES_NAME = "Instituto Federal de Educação, Ciência e Tecnologia do Espírito Santo"


def _activity(**fields):
    item = {"instituicao": "Universidade X, UX, Brasil", "tipo": "Atuação profissional"}
    item.update(fields)
    return item


def _activities(parser, *items):
    return parser.parse_professional_activities({"atuacao_profissional": list(items)})


def test_activities_that_differ_only_in_the_period_are_both_parsed(parser):
    r = _activities(
        parser,
        _activity(ano_inicio="2010", ano_fim="2012", periodo="2010 - 2012"),
        _activity(ano_inicio="2010", ano_fim="2015", periodo="2010 - 2015"),
    )
    assert [a["period"] for a in r] == ["2010 - 2012", "2010 - 2015"]


def test_an_exact_repeat_is_parsed_once(parser):
    item = _activity(ano_inicio="2010", periodo="2010 - 2012", vinculo="Servidor")
    assert len(_activities(parser, item, dict(item))) == 1


def test_institution_only_items_give_one_item(parser):
    r = _activities(parser, _activity(), _activity(), _activity())
    assert len(r) == 1 and r[0]["period"] is None


def test_an_institution_only_item_beside_a_filled_one_is_dropped(parser):
    r = _activities(parser, _activity(), _activity(ano_inicio="2010", vinculo="CLT"))
    assert len(r) == 1 and r[0]["bond"] == "CLT"


def test_an_institution_only_item_at_another_institution_is_kept(parser):
    r = _activities(
        parser,
        _activity(ano_inicio="2010"),
        _activity(instituicao="Empresa Y, EY, Brasil"),
    )
    assert [a["institution_acronym"] for a in r] == ["UX", "EY"]


def test_institution_fields_come_from_the_full_text(parser):
    r = _activities(
        parser,
        _activity(
            instituicao=f"{IFES_NAME}, IFES, Brasil",
            instituicao_nome="Instituto Federal de Educação",
            instituicao_sigla="Ciência e Tecnologia do Espírito Santo",
            instituicao_pais="IFES",
            periodo="2014 - Atual",
            ano_inicio="2014",
            ano_fim="Atual",
        ),
    )
    assert r[0]["institution"] == f"{IFES_NAME}, IFES, Brasil"
    assert r[0]["institution_name"] == IFES_NAME
    assert r[0]["institution_acronym"] == "IFES"
    assert r[0]["institution_country"] == "Brasil"


def test_a_final_full_stop_does_not_make_another_activity(parser):
    r = _activities(
        parser,
        _activity(instituicao="Universidade X, UX, Brasil.", ano_inicio="2010"),
        _activity(instituicao="Universidade X, UX, Brasil", ano_inicio="2010"),
    )
    assert len(r) == 1 and r[0]["institution"] == "Universidade X, UX, Brasil"


# --- Spec 036: the student of an advisorship item is stored under the name ---

WORK_TITLE = "Guilherme Lopes de Oliveira. Uso do método OTA (PT 10550)"
SEVERAL = "Rafael Scopel Paviotti/Sidarta Barroso Veloso"


def _advisorship_items():
    return [
        {"titulo": "A", "orientando": WORK_TITLE, "ano_inicio": 2022},
        {"titulo": "B", "orientando": "Dr. Hamilton Carvalho Tolosa"},
        {"titulo": "C", "orientando": "Maria da Silva"},
        {"titulo": "D", "orientando": SEVERAL},
        {"titulo": "E", "orientando": "Acadêmicos do 6 periodo"},
        {"titulo": "F"},
        {"titulo": "G", "orientando": "   "},
    ]


def _nested(items):
    return {"orientacoes": {"concluidas": {"iniciacao_cientifica": items}}}


def _flat(items):
    return {"dados_complementares": {"orientacoes_concluidas": items}}


@pytest.mark.parametrize("shape", [_nested, _flat])
def test_advisorship_student_is_cleaned_in_both_paths(parser, shape):
    parsed = {
        row["title"]: row
        for row in parser.parse_advisorships(shape(_advisorship_items()))
    }

    assert parsed["A"]["student_name"] == "Guilherme Lopes de Oliveira"
    assert parsed["A"]["student_name_kinds"] == ("work_title",)
    assert parsed["B"]["student_name"] == "Hamilton Carvalho Tolosa"
    assert parsed["B"]["student_name_kinds"] == ("title",)
    assert parsed["C"]["student_name"] == "Maria da Silva"
    assert parsed["C"]["student_name_kinds"] == ()
    # Branch 041: a field with several students joined by "/" is split.
    assert parsed["D"]["student_name"] == "Rafael Scopel Paviotti"
    assert parsed["D"]["student_name_kinds"] == ("split",)


@pytest.mark.parametrize("shape", [_nested, _flat])
def test_advisorship_gives_every_student(parser, shape):
    parsed = {
        row["title"]: row
        for row in parser.parse_advisorships(shape(_advisorship_items()))
    }

    assert parsed["D"]["student_names"] == [
        "Rafael Scopel Paviotti",
        "Sidarta Barroso Veloso",
    ]
    assert parsed["C"]["student_names"] == ["Maria da Silva"]
    assert parsed["A"]["student_names"] == ["Guilherme Lopes de Oliveira"]
    assert parsed["E"]["student_names"] == []


@pytest.mark.parametrize("shape", [_nested, _flat])
def test_advisorship_whose_student_text_is_not_a_name_is_kept(parser, shape):
    parsed = {
        row["title"]: row
        for row in parser.parse_advisorships(shape(_advisorship_items()))
    }

    assert parsed["E"]["student_name"] is None
    assert "not_a_name" in parsed["E"]["student_name_kinds"]


@pytest.mark.parametrize("shape", [_nested, _flat])
def test_advisorship_with_no_student_text_is_still_dropped(parser, shape):
    titles = [
        row["title"] for row in parser.parse_advisorships(shape(_advisorship_items()))
    ]

    assert titles == ["A", "B", "C", "D", "E"]


@pytest.mark.parametrize("shape", [_nested, _flat])
def test_advisorship_parsing_does_not_change_the_curriculum_item(parser, shape):
    items = _advisorship_items()
    parser.parse_advisorships(shape(items))

    assert items == _advisorship_items()


# --- Spec 041: lost dashes in titles, implausible years ----------------------

LOST = "Laboratório no Ifes ? Campus Ibatiba"
FIXED = "Laboratório no Ifes – Campus Ibatiba"
QUESTION = "Ifes Portas Abertas: por qual delas entrar?"


def test_project_titles_get_their_dash(parser):
    data = {
        "projetos_pesquisa": [{"nome": LOST, "ano_inicio": "2020"}],
        "projetos_extensao": [{"nome": QUESTION, "ano_inicio": "2020"}],
    }
    assert parser.parse_research_projects(data)[0]["name"] == FIXED
    assert parser.parse_extension_projects(data)[0]["name"] == QUESTION


@pytest.mark.parametrize("shape", [_nested, _flat])
def test_advisorship_titles_get_their_dash(parser, shape):
    items = [
        {"titulo": LOST, "orientando": "Maria da Silva"},
        {"titulo": QUESTION, "orientando": "Ana Lima"},
    ]
    titles = [row["title"] for row in parser.parse_advisorships(shape(items))]
    assert titles == [FIXED, QUESTION]


def test_article_and_conference_titles_and_years(parser):
    data = {
        "producao_bibliografica": {
            "artigos_periodicos": [
                {"titulo": LOST, "ano": "2015"},
                {"titulo": "Artigo antigo", "ano": "1890"},
            ],
            "trabalhos_completos_congressos": [
                {"titulo": QUESTION, "ano": 2019},
                {"titulo": "R.. ", "ano": 0},
            ],
        }
    }
    articles = parser.parse_articles(data)
    papers = parser.parse_conference_papers(data)

    assert articles[0]["title"] == FIXED
    assert articles[0]["normalized_title"] == parser.normalize_title(LOST)
    assert articles[0]["year"] == 2015
    # The database keeps the year as the source wrote it (articles.year is
    # NOT NULL); the export blanks implausible years (canonical_exporter).
    assert articles[1]["year"] == 1890
    assert papers[0]["title"] == QUESTION
    assert papers[0]["year"] == 2019
    assert papers[1]["year"] == 0


def test_technical_production_titles_get_their_dash(parser):
    data = {"producao_tecnica": {"outras": [{"titulo": LOST, "ano": "2018"}]}}
    assert parser.parse_technical_productions(data)[0]["title"] == FIXED


def test_parse_awards_drops_an_award_listed_twice_with_the_same_year(parser):
    """Some CVs list the same award twice. The ingest dedupes on
    (researcher, title, year) against the database only, so both copies of
    one CV were written. The same award in another year is kept."""
    data = {
        "premios_titulos": [
            {"ano": "2014", "descricao": "Professor homenageado, Exemplo."},
            {"ano": "2014", "descricao": "Professor homenageado, Exemplo. "},
            {"ano": "2015", "descricao": "Professor homenageado, Exemplo."},
        ]
    }
    assert parser.parse_awards(data) == [
        {"title": "Professor homenageado, Exemplo.", "year": 2014},
        {"title": "Professor homenageado, Exemplo.", "year": 2015},
    ]
