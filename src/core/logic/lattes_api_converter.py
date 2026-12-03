"""Converts a Lattes API bundle into the scriptLattes-shaped JSON (spec 043).

``convert_bundle`` is pure and deterministic: the same bundle gives the same
dict, and nothing in the output depends on the clock. The shape is the one in
``specs/043-lattes-new-portal/contracts/lattes-json.md`` that the parser
(``LattesParser``) and the report scripts read, so no reader changes.

Where an old scriptLattes value was a deterministic function of the source and
feeds an identity key, it is reproduced on purpose (research R7, B1-B4), even
when odd, so horizon ids stay stable. Values that came from broken text
splitting are written correctly (D1-D6).
"""

import html
import re
import unicodedata
import xml.etree.ElementTree as ET
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.core.logic.initiative_identity import normalize_text
from src.core.logic.lattes_bundle import curriculum_document
from src.core.ports.lattes_source import LattesBundle

# --------------------------------------------------------------------------
# Text rules (research R6)
# --------------------------------------------------------------------------

# C1 control characters are cp1252 characters that came through as controls
# (smart quotes); bytes that cp1252 leaves undefined are dropped.
_C1_MAP = {
    code: bytes([code]).decode("cp1252", errors="ignore") for code in range(0x80, 0xA0)
}
_INVISIBLE = {0xFEFF: None, 0x200B: None}


def _text(value: Optional[str]) -> str:
    """Unescape until stable (the API escapes twice), map C1 characters
    through cp1252, drop BOM and zero-width spaces, collapse whitespace."""
    if not value:
        return ""
    text = value
    for _ in range(3):
        unescaped = html.unescape(text)
        if unescaped == text:
            break
        text = unescaped
    text = text.translate(_C1_MAP).translate(_INVISIBLE)
    return " ".join(text.split())


def _attr(element: Optional[ET.Element], name: str) -> str:
    if element is None:
        return ""
    return _text(element.get(name))


def _first_attr(element: Optional[ET.Element], names: Iterable[str]) -> str:
    for name in names:
        value = _attr(element, name)
        if value:
            return value
    return ""


def _child(element: Optional[ET.Element], prefix: str) -> Optional[ET.Element]:
    """The first direct child whose tag starts with ``prefix``."""
    if element is None:
        return None
    for child in element:
        if child.tag.startswith(prefix):
            return child
    return None


def _root(text: str) -> Optional[ET.Element]:
    if not text or not text.strip():
        return None
    return ET.fromstring(text)


def _iter(root: Optional[ET.Element], tag: str) -> List[ET.Element]:
    return [] if root is None else list(root.iter(tag))


def _order(element: ET.Element, name: str) -> int:
    value = (element.get(name) or "").strip()
    return int(value) if value.isdigit() else 10**9


def _normalize_enum(value: str) -> str:
    plain = unicodedata.normalize("NFKD", value or "")
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    return re.sub(r"[^A-Z0-9]+", "_", plain.upper()).strip("_")


def _enum_label(value: str) -> str:
    """``PROFESSOR_TITULAR`` -> ``Professor titular``."""
    return value.replace("_", " ").capitalize() if value else ""


# --------------------------------------------------------------------------
# Label tables
# --------------------------------------------------------------------------

# Degree label and the gender of "interrompid-" per tag (data-model 2.2).
_DEGREE_LABELS = {
    "ENSINO-FUNDAMENTAL-PRIMEIRO-GRAU": ("Ensino Fundamental (1º grau)", "o"),
    "ENSINO-MEDIO-SEGUNDO-GRAU": ("Ensino Médio (2º grau)", "o"),
    "CURSO-TECNICO-PROFISSIONALIZANTE": ("Curso técnico/profissionalizante", "o"),
    "GRADUACAO": ("Graduação", "a"),
    "APERFEICOAMENTO": ("Aperfeiçoamento", "o"),
    "ESPECIALIZACAO": ("Especialização", "a"),
    "RESIDENCIA-MEDICA": ("Especialização - Residência médica", "a"),
    "MESTRADO": ("Mestrado", "o"),
    "MESTRADO-PROFISSIONALIZANTE": ("Mestrado profissional", "o"),
    "DOUTORADO": ("Doutorado", "o"),
}
_SKIPPED_DEGREES = {"POS-DOUTORADO", "LIVRE-DOCENCIA"}

_SUPPORT_LABELS = {
    "BOLSA": "Bolsa",
    "AUXILIO_FINANCEIRO": "Auxílio financeiro",
    "REMUNERACAO": "Remuneração",
    "COOPERACAO": "Cooperação",
    "OUTRO": "Outra",
    "OUTRA": "Outra",
}

_BOND_LABELS = {
    "SERVIDOR_PUBLICO": "Servidor Público",
    "CELETISTA": "Celetista",
    "COLABORADOR": "Colaborador",
    "BOLSISTA": "Bolsista",
    "PROFESSOR_VISITANTE": "Professor Visitante",
}

# D16: the labels the Lattes form writes for reviewing and editorial roles.
# The API keeps them as a free-text bond at the journal or agency; the Lattes
# page lists them in their own sections, and they never were professional
# activities. Compared with whitespace collapsed and case ignored.
_NOT_A_BOND = frozenset(
    {
        "revisor de periódico",
        "revisor de projeto de fomento",
        "membro de comitê assessor",
        "membro de corpo editorial",
    }
)

_PROJECT_NATURES = {
    "PESQUISA": ("projetos_pesquisa", "Projeto de pesquisa"),
    "EXTENSAO": ("projetos_extensao", "Projeto de extensão"),
    "DESENVOLVIMENTO": ("projetos_desenvolvimento", "Projeto de desenvolvimento"),
}

_PROFICIENCY = {"BEM": "Bem", "RAZOAVELMENTE": "Razoavelmente", "POUCO": "Pouco"}

_GREAT_AREAS = {
    "CIENCIAS_EXATAS_E_DA_TERRA": "Ciências Exatas e da Terra",
    "CIENCIAS_BIOLOGICAS": "Ciências Biológicas",
    "ENGENHARIAS": "Engenharias",
    "CIENCIAS_DA_SAUDE": "Ciências da Saúde",
    "CIENCIAS_AGRARIAS": "Ciências Agrárias",
    "CIENCIAS_SOCIAIS_APLICADAS": "Ciências Sociais Aplicadas",
    "CIENCIAS_HUMANAS": "Ciências Humanas",
    "LINGUISTICA_LETRAS_E_ARTES": "Linguística, Letras e Artes",
    "OUTROS": "Outros",
}

ADVISORSHIP_BUCKETS = (
    "pos_doutorado",
    "doutorado",
    "mestrado",
    "especializacao",
    "tcc",
    "iniciacao_cientifica",
    "outros",
)

# B4: tipo_trabalho as scriptLattes produced it for well-formed pages.
_WORK_TYPE_CONCLUDED = {
    "pos_doutorado": "",
    "doutorado": "Tese",
    "mestrado": "Dissertação",
    "especializacao": "Monografia",
    "tcc": "Trabalho de Conclusão de Curso",
    "iniciacao_cientifica": "Trabalho de Conclusão de Curso",
    "outros": "Trabalho",
}
_WORK_TYPE_IN_PROGRESS = {
    "pos_doutorado": "",
    "doutorado": "Tese",
    "mestrado": "Dissertação",
    "especializacao": "Monografia",
    "tcc": "Trabalho de Conclusão de Curso",
    "iniciacao_cientifica": "Iniciação Científica",
    "outros": "",
}

_CONCLUDED_TAGS = {
    "ORIENTACOES-CONCLUIDAS-PARA-POS-DOUTORADO": "pos_doutorado",
    "ORIENTACOES-CONCLUIDAS-PARA-DOUTORADO": "doutorado",
    "ORIENTACOES-CONCLUIDAS-PARA-MESTRADO": "mestrado",
    "OUTRAS-ORIENTACOES-CONCLUIDAS": None,  # decided by NATUREZA
}
_IN_PROGRESS_TAGS = {
    "ORIENTACAO-EM-ANDAMENTO-DE-POS-DOUTORADO": "pos_doutorado",
    "ORIENTACAO-EM-ANDAMENTO-DE-DOUTORADO": "doutorado",
    "ORIENTACAO-EM-ANDAMENTO-DE-MESTRADO": "mestrado",
    "ORIENTACAO-EM-ANDAMENTO-DE-APERFEICOAMENTO-ESPECIALIZACAO": "especializacao",
    "ORIENTACAO-EM-ANDAMENTO-DE-GRADUACAO": "tcc",
    "ORIENTACAO-EM-ANDAMENTO-DE-INICIACAO-CIENTIFICA": "iniciacao_cientifica",
    "OUTRAS-ORIENTACOES-EM-ANDAMENTO": None,  # decided by NATUREZA
}

BANCA_BUCKETS = (
    "mestrado",
    "doutorado",
    "qualificacao_doutorado",
    "qualificacao_mestrado",
    "graduacao",
    "outras",
)

TECHNICAL_CATEGORIES = (
    "softwares_sem_patente",
    "softwares_com_patente",
    "produtos_tecnologicos",
    "processos_tecnicas",
    "trabalhos_tecnicos",
    "outras_producoes_tecnicas",
    "entrevistas",
)
PATENT_CATEGORIES = ("programas_computador", "patentes", "desenhos_industriais")

_NOT_OTHER_TECHNICAL = {
    "APRESENTACAO-DE-TRABALHO",
    "PROGRAMA-DE-RADIO-OU-TV",
    "ORGANIZACAO-DE-EVENTO",
}


# --------------------------------------------------------------------------
# Institutions
# --------------------------------------------------------------------------


def _institution_info(formacao: Optional[ET.Element]) -> Dict[str, Tuple[str, str]]:
    """code -> (acronym, country) from the INFORMACOES-ADICIONAIS block."""
    info = {}
    for item in _iter(formacao, "INFORMACAO-ADICIONAL-INSTITUICAO"):
        code = _attr(item, "CODIGO-INSTITUICAO")
        if code:
            info[code] = (
                _attr(item, "SIGLA-INSTITUICAO"),
                _attr(item, "NOME-PAIS-INSTITUICAO"),
            )
    return info


def _institution_label(
    name: str, code: str, info: Dict[str, Tuple[str, str]]
) -> Tuple[str, str, str]:
    """``name, SIGLA, País`` with empty parts left out; returns the label and
    the acronym and country found for the code."""
    acronym, country = info.get(code, ("", ""))
    label = ", ".join(part for part in (name, acronym, country) if part)
    return label, acronym, country


# --------------------------------------------------------------------------
# Sections
# --------------------------------------------------------------------------


_STANDARD_GRANTS = {
    "PQ": "Produtividade em Pesquisa",
    "DT": "Produtividade Desen. Tec. e Extensão Inovadora",
}


def _productivity_grant(cvdoc: Dict[str, Any]) -> str:
    """Spec 044 (D17): the CNPq productivity grant of ``BOLSA`` in the legacy
    scriptLattes text, or "" for any other grant or none.

    ``BOLSA`` is a dict (the only form seen) or, defensively, a list: the first
    qualifying entry wins."""
    block = cvdoc.get("BOLSA")
    entries = block if isinstance(block, list) else [block]
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        code = _text(entry.get("codModalidade")).upper()
        desc = _text(entry.get("dscModalidade"))
        cat = _text(entry.get("codCategoria"))
        if code not in _STANDARD_GRANTS and not normalize_text(desc).startswith(
            "produtividade"
        ):
            continue
        desc = desc or _STANDARD_GRANTS.get(code, "")
        return f"Bolsista de {desc} do CNPq" + (f" - Nível {cat}" if cat else "")
    return ""


def _personal_info(cvdoc: Dict[str, Any], lattes_id: str) -> Dict[str, str]:
    general = cvdoc.get("DADOS-GERAIS") or {}
    date = str(cvdoc.get("DATA-ATUALIZACAO") or "")
    updated = (
        f"{date[:2]}/{date[2:4]}/{date[4:]}" if re.fullmatch(r"\d{8}", date) else ""
    )
    resume = _text((general.get("RESUMO-CV") or {}).get("TEXTO-RESUMO-CV-RH"))
    return {
        "id_lattes": str(cvdoc.get("NUMERO-IDENTIFICADOR") or lattes_id),
        "nome_completo": _text(general.get("NOME-COMPLETO")),
        "nome_citacoes": _text(general.get("NOME-EM-CITACOES-BIBLIOGRAFICAS")),
        "atualizacao_cv": updated,
        "url": f"http://lattes.cnpq.br/{lattes_id}",
        "texto_resumo": f"{resume} (Texto informado pelo autor)" if resume else "",
        # From estrutura.cvdoc.BOLSA (spec 044, D17); the fields below are not
        # in any fetched section (research R12, D8).
        "bolsa_produtividade": _productivity_grant(cvdoc),
        "sexo": "",
        "rotulo": "",
        "periodo": "",
        "endereco_profissional": "",
    }


def _education(
    formacao: Optional[ET.Element], info: Dict[str, Tuple[str, str]]
) -> List[Dict[str, str]]:
    items = []
    for block in _iter(formacao, "FORMACAO-ACADEMICA-TITULACAO"):
        for degree in block:
            if degree.tag in _SKIPPED_DEGREES:
                continue
            label, gender = _DEGREE_LABELS.get(
                degree.tag, (degree.tag.replace("-", " ").capitalize(), "o")
            )
            status = _attr(degree, "STATUS-DO-CURSO")
            course = _attr(degree, "NOME-CURSO")
            end_year = _attr(degree, "ANO-DE-CONCLUSAO")
            if status == "EM_ANDAMENTO":
                kind = f"{label} em andamento"
                end_year = ""
            elif status == "INCOMPLETO":
                # B3: the parser splits at the first " em ", so this exact
                # form keeps the course name the old payload gave.
                kind = f"{label} interrompid{gender}"
                if end_year:
                    kind += f" em {end_year}"
            else:
                kind = label
            tipo = f"{kind} em {course}" if course else kind

            institution, _, _ = _institution_label(
                _attr(degree, "NOME-INSTITUICAO"),
                _attr(degree, "CODIGO-INSTITUICAO"),
                info,
            )
            items.append(
                {
                    "tipo": tipo,
                    "nome_instituicao": institution,
                    "ano_inicio": _attr(degree, "ANO-DE-INICIO"),
                    "ano_conclusao": end_year,
                    "descricao": _education_description(degree),
                }
            )
    return items


def _education_description(degree: ET.Element) -> str:
    parts = []
    title = _first_attr(
        degree,
        (
            "TITULO-DA-DISSERTACAO-TESE",
            "TITULO-DO-TRABALHO-DE-CONCLUSAO-DE-CURSO",
            "TITULO-DA-MONOGRAFIA",
        ),
    )
    if title:
        year = _attr(degree, "ANO-DE-OBTENCAO-DO-TITULO")
        parts.append(
            f"Título: {title}, Ano de obtenção: {year}."
            if year
            else f"Título: {title}."
        )
    advisor = _first_attr(degree, ("NOME-COMPLETO-DO-ORIENTADOR", "NOME-DO-ORIENTADOR"))
    if advisor:
        parts.append(f"Orientador: {advisor}.")
    co_advisor = _attr(degree, "NOME-DO-CO-ORIENTADOR")
    if co_advisor:
        parts.append(f"Coorientador: {co_advisor}.")
    agency = _attr(degree, "NOME-AGENCIA")
    if _attr(degree, "FLAG-BOLSA") == "SIM" and agency:
        parts.append(f"Bolsista do(a): {agency}.")
    return " ".join(parts)


def _enum_or_other(value: str, other_text: str, labels: Dict[str, str]) -> str:
    if value in ("LIVRE", "OUTRO"):
        return other_text
    return labels.get(value) or _enum_label(value)


def _professional_activities(
    atuacoes: Optional[ET.Element], info: Dict[str, Tuple[str, str]]
) -> List[Dict[str, Any]]:
    items = []
    for activity in _iter(atuacoes, "ATUACAO-PROFISSIONAL"):
        name = _attr(activity, "NOME-INSTITUICAO")
        label, acronym, country = _institution_label(
            name, _attr(activity, "CODIGO-INSTITUICAO"), info
        )
        for bond in activity.findall("VINCULOS"):
            free_text = " ".join(_attr(bond, "OUTRO-VINCULO-INFORMADO").split())
            if free_text.casefold() in _NOT_A_BOND:
                continue
            start = _attr(bond, "ANO-INICIO")
            end = _attr(bond, "ANO-FIM") or "Atual"
            items.append(
                {
                    "instituicao": label,
                    "instituicao_nome": name or None,
                    "instituicao_sigla": acronym or None,
                    "instituicao_pais": country or None,
                    "periodo": f"{start} - {end}",
                    "ano_inicio": start or None,
                    "ano_fim": end,
                    "vinculo": _enum_or_other(
                        _attr(bond, "TIPO-DE-VINCULO"),
                        _attr(bond, "OUTRO-VINCULO-INFORMADO"),
                        _BOND_LABELS,
                    ),
                    "enquadramento": _enum_or_other(
                        _attr(bond, "ENQUADRAMENTO-FUNCIONAL"),
                        _attr(bond, "OUTRO-ENQUADRAMENTO-FUNCIONAL-INFORMADO"),
                        {},
                    ),
                    "regime": (
                        "Dedicação exclusiva"
                        if _attr(bond, "FLAG-DEDICACAO-EXCLUSIVA") == "SIM"
                        else None
                    ),
                    "cargo_funcao": None,
                    "tipo": "Atuação profissional",
                }
            )
        for dated in _dated_activities(activity):
            items.append(
                {
                    "instituicao": label,
                    "instituicao_nome": name or None,
                    "instituicao_sigla": acronym or None,
                    "instituicao_pais": country or None,
                    **dated,
                    "vinculo": None,
                    "enquadramento": None,
                    "regime": None,
                    "cargo_funcao": None,
                    "tipo": "Atuação profissional",
                }
            )
    return items


def _month_year(month: str, year: str) -> str:
    return f"{month.zfill(2)}/{year}" if month and year else year


def _dated_activities(activity: ET.Element) -> List[Dict[str, Any]]:
    """D15: one row per dated activity of an institution (teaching,
    administration, councils, research, internships...), with no bond, as
    scriptLattes exported them. Project participations are left out: they
    were never rows, and their projects are read from the same section."""
    out = []
    for group in activity:
        if not (
            group.tag.startswith("ATIVIDADES-DE-")
            or group.tag == "OUTRAS-ATIVIDADES-TECNICO-CIENTIFICA"
        ):
            continue
        for item in group:
            if item.tag == "PARTICIPACAO-EM-PROJETO":
                continue
            start_year = _attr(item, "ANO-INICIO")
            end_year = _attr(item, "ANO-FIM")
            start = _month_year(_attr(item, "MES-INICIO"), start_year)
            end = _month_year(_attr(item, "MES-FIM"), end_year) or "Atual"
            out.append(
                {
                    "periodo": f"{start} - {end}" if start else None,
                    "ano_inicio": start_year or None,
                    "ano_fim": end_year or "Atual",
                }
            )
    return out


def _projects(atuacoes: Optional[ET.Element]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {
        key: [] for key, _ in _PROJECT_NATURES.values()
    }
    seen = set()
    for project in _iter(atuacoes, "PROJETO-DE-PESQUISA"):
        nature = _attr(project, "NATUREZA")
        if nature not in _PROJECT_NATURES:
            continue  # "OUTRA": scriptLattes did not export these
        name = _attr(project, "NOME-DO-PROJETO")
        start = _attr(project, "ANO-INICIO")
        # Not SEQUENCIA-PROJETO: the portal reuses one number for different
        # projects and gives one project several numbers (spec 043 review).
        key = (" ".join(name.split()).casefold(), start)
        if key in seen:
            continue
        seen.add(key)
        list_key, type_label = _PROJECT_NATURES[nature]
        description = _attr(project, "DESCRICAO-DO-PROJETO")
        item: Dict[str, Any] = {
            "nome": name or None,
            "ano_inicio": start or None,
            "ano_conclusao": _attr(project, "ANO-FIM") or "Atual",
            "descricao": [f"Descrição: {description}"] if description else None,
            "tipo": type_label,
        }
        members = [
            {
                "nome": _attr(member, "NOME-COMPLETO"),
                "papel": (
                    "Coordenador"
                    if _attr(member, "FLAG-RESPONSAVEL") == "SIM"
                    else "Integrante"
                ),
            }
            for member in sorted(
                _iter(project, "INTEGRANTES-DO-PROJETO"),
                key=lambda m: _order(m, "ORDEM-DE-INTEGRACAO"),
            )
            if _attr(member, "NOME-COMPLETO")
        ]
        if members:
            item["integrantes"] = members
        sponsors = []
        for sponsor in _iter(project, "FINANCIADOR-DO-PROJETO"):
            sponsor_name = _attr(sponsor, "NOME-INSTITUICAO")
            if not sponsor_name:
                continue
            support = _attr(sponsor, "NATUREZA")
            sponsors.append(
                {
                    "nome": sponsor_name,
                    "tipo_apoio": _SUPPORT_LABELS.get(support) or _enum_label(support),
                }
            )
        if sponsors:
            item["financiadores"] = sponsors
        out[list_key].append(item)
    return out


# -- production --------------------------------------------------------------


def _authors(element: ET.Element) -> str:
    authors = sorted(
        element.findall("AUTORES"), key=lambda a: _order(a, "ORDEM-DE-AUTORIA")
    )
    return " ; ".join(n for n in (_attr(a, "NOME-PARA-CITACAO") for a in authors) if n)


def _pages(node: Optional[ET.Element], first: str, last: str) -> str:
    return "-".join(p for p in (_attr(node, first), _attr(node, last)) if p)


def _articles(producoes: Optional[ET.Element]) -> List[Dict[str, str]]:
    items = []
    for article in _iter(producoes, "ARTIGO-PUBLICADO"):
        basic = article.find("DADOS-BASICOS-DO-ARTIGO")
        detail = article.find("DETALHAMENTO-DO-ARTIGO")
        doi = _attr(basic, "DOI")
        items.append(
            {
                "titulo": _attr(basic, "TITULO-DO-ARTIGO"),
                "ano": _attr(basic, "ANO-DO-ARTIGO"),
                "revista": _attr(detail, "TITULO-DO-PERIODICO-OU-REVISTA"),
                "volume": _attr(detail, "VOLUME"),
                "numero": _attr(detail, "FASCICULO"),
                "paginas": _pages(detail, "PAGINA-INICIAL", "PAGINA-FINAL"),
                "issn": _attr(detail, "ISSN"),
                "doi": f"http://dx.doi.org/{doi}" if doi else "",
                "autores": _authors(article),
                "qualis": "",
            }
        )
    return items


def _conference_papers(producoes: Optional[ET.Element]) -> List[Dict[str, str]]:
    items = []
    for paper in _iter(producoes, "TRABALHO-EM-EVENTOS"):
        basic = paper.find("DADOS-BASICOS-DO-TRABALHO")
        if _attr(basic, "NATUREZA") != "COMPLETO":
            continue  # abstracts are not full papers
        detail = paper.find("DETALHAMENTO-DO-TRABALHO")
        items.append(
            {
                "titulo": _attr(basic, "TITULO-DO-TRABALHO"),
                "ano": _attr(basic, "ANO-DO-TRABALHO"),
                "evento": _attr(detail, "NOME-DO-EVENTO"),
                "cidade": _attr(detail, "CIDADE-DO-EVENTO"),
                "paginas": _pages(detail, "PAGINA-INICIAL", "PAGINA-FINAL"),
                "isbn": _attr(detail, "ISBN"),
                "autores": _authors(paper),
            }
        )
    return items


def _books(producoes: Optional[ET.Element]) -> List[Dict[str, str]]:
    items = []
    for book in _iter(producoes, "LIVRO-PUBLICADO-OU-ORGANIZADO"):
        basic = book.find("DADOS-BASICOS-DO-LIVRO")
        detail = book.find("DETALHAMENTO-DO-LIVRO")
        items.append(
            {
                "titulo": _attr(basic, "TITULO-DO-LIVRO"),
                "ano": _attr(basic, "ANO"),
                "autores": _authors(book),
                "editora": _attr(detail, "NOME-DA-EDITORA"),
                "cidade": _attr(detail, "CIDADE-DA-EDITORA"),
                "isbn": _attr(detail, "ISBN"),
                "paginas": _attr(detail, "NUMERO-DE-PAGINAS"),
            }
        )
    return items


def _chapters(producoes: Optional[ET.Element]) -> List[Dict[str, str]]:
    items = []
    for chapter in _iter(producoes, "CAPITULO-DE-LIVRO-PUBLICADO"):
        basic = chapter.find("DADOS-BASICOS-DO-CAPITULO")
        detail = chapter.find("DETALHAMENTO-DO-CAPITULO")
        items.append(
            {
                "titulo": _attr(basic, "TITULO-DO-CAPITULO-DO-LIVRO"),
                "ano": _attr(basic, "ANO"),
                "autores": _authors(chapter),
                "titulo_livro": _attr(detail, "TITULO-DO-LIVRO"),
                "editora": _attr(detail, "NOME-DA-EDITORA"),
                "cidade": _attr(detail, "CIDADE-DA-EDITORA"),
                "isbn": _attr(detail, "ISBN"),
                "paginas": _pages(detail, "PAGINA-INICIAL", "PAGINA-FINAL"),
            }
        )
    return items


def _title_and_year(basic: Optional[ET.Element]) -> Tuple[str, str]:
    """First non-English ``TITULO...`` attribute and the year of a
    ``DADOS-BASICOS-...`` element."""
    if basic is None:
        return "", ""
    title = ""
    for name in basic.attrib:
        if name.startswith("TITULO") and not name.endswith("-INGLES"):
            title = _text(basic.get(name))
            if title:
                break
    year = _attr(basic, "ANO")
    if not year:
        # ANO-DO-TRABALHO, ANO-DO-ARTIGO...; patents, trademarks and designs
        # use ANO-DESENVOLVIMENTO and cultivars ANO-SOLICITACAO.
        for prefix in ("ANO-DO-", "ANO-"):
            for name in basic.attrib:
                if name.startswith(prefix):
                    year = _text(basic.get(name))
                    if year:
                        return title, year
    return title, year


def _dated(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The database needs a year on articles and productions, and one undated
    item would roll back the whole curriculum (spec 021), so such items are
    left out (research D14)."""
    return [item for item in items if _text(item.get("ano"))]


def _deep_attr(element: ET.Element, name: str) -> str:
    for node in element.iter():
        value = _attr(node, name)
        if value:
            return value
    return ""


def _technical_base(element: ET.Element) -> Dict[str, str]:
    title, year = _title_and_year(_child(element, "DADOS-BASICOS"))
    return {"titulo": title, "ano": year, "autores": _authors(element)}


def _nature(element: ET.Element) -> str:
    return _attr(_child(element, "DADOS-BASICOS"), "NATUREZA")


def _technical_production(producoes: Optional[ET.Element]) -> Dict[str, List[Any]]:
    out: Dict[str, List[Any]] = {key: [] for key in TECHNICAL_CATEGORIES}
    for software in _iter(producoes, "SOFTWARE"):
        if software.find(".//REGISTRO-OU-PATENTE") is not None:
            continue  # registered programs go to patentes_registros
        detail = _child(software, "DETALHAMENTO")
        out["softwares_sem_patente"].append(
            {
                **_technical_base(software),
                "instituicao": _attr(detail, "INSTITUICAO-FINANCIADORA"),
                "finalidade": _attr(detail, "FINALIDADE"),
            }
        )
    for product in _iter(producoes, "PRODUTO-TECNOLOGICO"):
        detail = _child(product, "DETALHAMENTO")
        out["produtos_tecnologicos"].append(
            {
                **_technical_base(product),
                "tipo": _deep_attr(product, "TIPO-PRODUTO"),
                "finalidade": _attr(detail, "FINALIDADE"),
            }
        )
    for process in _iter(producoes, "PROCESSOS-OU-TECNICAS"):
        out["processos_tecnicas"].append(
            {**_technical_base(process), "tipo": _nature(process)}
        )
    for work in _iter(producoes, "TRABALHO-TECNICO"):
        out["trabalhos_tecnicos"].append(
            {**_technical_base(work), "tipo": _nature(work)}
        )
    for group in _iter(producoes, "DEMAIS-TIPOS-DE-PRODUCAO-TECNICA"):
        for other in group:
            if other.tag in _NOT_OTHER_TECHNICAL:
                continue
            out["outras_producoes_tecnicas"].append(
                {**_technical_base(other), "tipo": _nature(other) or other.tag}
            )
    for show in _iter(producoes, "PROGRAMA-DE-RADIO-OU-TV"):
        detail = _child(show, "DETALHAMENTO")
        out["entrevistas"].append(
            {**_technical_base(show), "veiculo": _attr(detail, "EMISSORA")}
        )
    return out


def _patents(producoes: Optional[ET.Element]) -> Dict[str, List[Any]]:
    """D12: registered programs, patents and industrial designs, which
    scriptLattes never exported."""
    out: Dict[str, List[Any]] = {key: [] for key in PATENT_CATEGORIES}

    def registration(element: ET.Element) -> Dict[str, str]:
        return {
            **_technical_base(element),
            "numero_registro": _deep_attr(element, "CODIGO-DO-REGISTRO-OU-PATENTE"),
            "instituicao": _deep_attr(element, "INSTITUICAO-DEPOSITO-REGISTRO"),
        }

    for software in _iter(producoes, "SOFTWARE"):
        if software.find(".//REGISTRO-OU-PATENTE") is not None:
            out["programas_computador"].append(registration(software))
    for patent in _iter(producoes, "PATENTE"):
        out["patentes"].append(
            {
                **registration(patent),
                "data": _deep_attr(patent, "DATA-PEDIDO-DE-DEPOSITO"),
            }
        )
    for design in _iter(producoes, "DESENHO-INDUSTRIAL"):
        out["desenhos_industriais"].append(registration(design))
    return out


# -- advisorships ------------------------------------------------------------


def _other_bucket(nature: str) -> str:
    code = _normalize_enum(nature)
    if "ESPECIALIZACAO" in code or "APERFEICOAMENTO" in code:
        return "especializacao"
    if "INICIACAO_CIENTIFICA" in code:
        return "iniciacao_cientifica"
    if code.startswith("TRABALHO_DE_CONCLUSAO_DE_CURSO") or "GRADUACAO" in code:
        return "tcc"
    return "outros"


def _truncated_institution(institution: str, agency: str) -> str:
    """B1: scriptLattes cut ``"<institution>[, <agency>]"`` at the last comma.
    Reproduced because the value is part of the advisorship identity key."""
    joined = institution + (f", {agency}" if agency else "")
    return joined.rpartition(", ")[0] if ", " in joined else joined


def _advisorships(orientacoes: Optional[ET.Element]) -> Dict[str, Dict[str, list]]:
    out: Dict[str, Dict[str, list]] = {
        "concluidas": {bucket: [] for bucket in ADVISORSHIP_BUCKETS},
        "em_andamento": {bucket: [] for bucket in ADVISORSHIP_BUCKETS},
    }
    if orientacoes is None:
        return out
    for element in orientacoes.iter():
        if element.tag in _CONCLUDED_TAGS:
            status, bucket = "concluidas", _CONCLUDED_TAGS[element.tag]
        elif element.tag in _IN_PROGRESS_TAGS:
            status, bucket = "em_andamento", _IN_PROGRESS_TAGS[element.tag]
        else:
            continue
        basic = _child(element, "DADOS-BASICOS")
        detail = _child(element, "DETALHAMENTO")
        nature = _attr(basic, "NATUREZA")
        if bucket is None:
            bucket = _other_bucket(nature)
        institution = _truncated_institution(
            _first_attr(detail, ("NOME-DA-INSTITUICAO", "NOME-INSTITUICAO")),
            _attr(detail, "NOME-DA-AGENCIA"),
        )
        year = _attr(basic, "ANO")
        item = {
            "titulo": _first_attr(basic, ("TITULO", "TITULO-DO-TRABALHO")),
            "ano_inicio": year,
            "orientando": _first_attr(
                detail, ("NOME-DO-ORIENTADO", "NOME-DO-ORIENTANDO")
            ),
            "instituicao": institution,
            "curso": _first_attr(detail, ("NOME-DO-CURSO", "NOME-CURSO")),
        }
        if status == "concluidas":
            item["ano_conclusao"] = year
            item["tipo_trabalho"] = _WORK_TYPE_CONCLUDED[bucket]
        else:
            item["tipo_trabalho"] = _WORK_TYPE_IN_PROGRESS[bucket]
            if bucket == "outros" and nature:
                # B2: the old value carried the nature in front.
                item["instituicao"] = f"{nature}. {institution}"
        out[status][bucket].append(item)
    return out


# -- other lists ---------------------------------------------------------------


def _awards(root: Optional[ET.Element]) -> List[Dict[str, str]]:
    items = []
    for award in _iter(root, "PREMIO-TITULO"):
        name = _attr(award, "NOME-DO-PREMIO-OU-TITULO")
        entity = _attr(award, "NOME-DA-ENTIDADE-PROMOTORA")
        items.append(
            {
                "descricao": f"{name}, {entity}." if entity else f"{name}.",
                "ano": _attr(award, "ANO-DA-PREMIACAO"),
            }
        )
    return items


def _languages(root: Optional[ET.Element]) -> List[Dict[str, str]]:
    return [
        {
            "nome": _attr(language, "DESCRICAO-DO-IDIOMA"),
            "compreende": _PROFICIENCY.get(
                _attr(language, "PROFICIENCIA-DE-COMPREENSAO"), ""
            ),
            "fala": _PROFICIENCY.get(_attr(language, "PROFICIENCIA-DE-FALA"), ""),
            "le": _PROFICIENCY.get(_attr(language, "PROFICIENCIA-DE-LEITURA"), ""),
            "escreve": _PROFICIENCY.get(_attr(language, "PROFICIENCIA-DE-ESCRITA"), ""),
        }
        for language in _iter(root, "IDIOMA")
    ]


def _areas(root: Optional[ET.Element]) -> List[Dict[str, str]]:
    items = []
    for area in _iter(root, "AREA-DE-ATUACAO"):
        great = _attr(area, "NOME-GRANDE-AREA-DO-CONHECIMENTO")
        items.append(
            {
                "grande_area": _GREAT_AREAS.get(great) or _enum_label(great),
                "area": _attr(area, "NOME-DA-AREA-DO-CONHECIMENTO"),
                "subarea": _attr(area, "NOME-DA-SUB-AREA-DO-CONHECIMENTO"),
                "especialidade": _attr(area, "NOME-DA-ESPECIALIDADE"),
            }
        )
    return items


def _board_bucket(tag: str, basic: Optional[ET.Element]) -> str:
    if tag.endswith("-DE-MESTRADO"):
        return "mestrado"
    if tag.endswith("-DE-DOUTORADO"):
        return "doutorado"
    if tag.endswith("-DE-GRADUACAO"):
        return "graduacao"
    if tag.endswith("-DE-EXAME-QUALIFICACAO"):
        level = _normalize_enum(f"{_attr(basic, 'NATUREZA')} {_attr(basic, 'NIVEL')}")
        if "DOUTORADO" in level:
            return "qualificacao_doutorado"
        if "MESTRADO" in level:
            return "qualificacao_mestrado"
    return "outras"


def _boards(root: Optional[ET.Element]) -> Dict[str, List[Dict[str, str]]]:
    out: Dict[str, List[Dict[str, str]]] = {bucket: [] for bucket in BANCA_BUCKETS}
    if root is None:
        return out
    for element in root.iter():
        if not element.tag.startswith("PARTICIPACAO-EM-BANCA-DE-"):
            continue
        basic = _child(element, "DADOS-BASICOS")
        detail = _child(element, "DETALHAMENTO")
        members = sorted(
            element.findall("PARTICIPANTE-BANCA"),
            key=lambda m: _order(m, "ORDEM-PARTICIPANTE"),
        )
        candidate = _attr(detail, "NOME-DO-CANDIDATO")
        out[_board_bucket(element.tag, basic)].append(
            {
                "titulo": _attr(basic, "TITULO"),
                "ano": _attr(basic, "ANO"),
                "participantes": "; ".join(
                    n
                    for n in (
                        _attr(m, "NOME-COMPLETO-DO-PARTICIPANTE-DA-BANCA")
                        for m in members
                    )
                    if n
                ),
                "nome_candidato": candidate,
                # the mestrado report reads the candidate as "aluno"
                "aluno": candidate,
            }
        )
    return out


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------


def convert_bundle(bundle: LattesBundle) -> Dict[str, Any]:
    """The scriptLattes-shaped JSON of one bundle. Raises ``ValueError`` when
    the bundle has no readable curriculum document; XML that does not parse
    raises ``xml.etree.ElementTree.ParseError``."""
    cvdoc = curriculum_document(bundle)
    if cvdoc is None:
        raise ValueError("the bundle has no curriculum document")
    sections = bundle.sections
    formacao = _root(sections.get("formacao", ""))
    atuacoes = _root(sections.get("atuacoes", ""))
    producoes = _root(sections.get("producoes", ""))
    info = _institution_info(formacao)

    projects = _projects(atuacoes)
    articles = _dated(_articles(producoes))
    papers = _dated(_conference_papers(producoes))
    books = _dated(_books(producoes))
    chapters = _dated(_chapters(producoes))
    technical = {k: _dated(v) for k, v in _technical_production(producoes).items()}
    patents = {k: _dated(v) for k, v in _patents(producoes).items()}
    advisorships = _advisorships(_root(sections.get("orientacoes", "")))
    counted = ("pos_doutorado", "doutorado", "mestrado", "iniciacao_cientifica")

    def total(status: str) -> int:
        return sum(len(advisorships[status][bucket]) for bucket in counted)

    return {
        "informacoes_pessoais": _personal_info(cvdoc, bundle.lattes_id),
        "formacao_academica": _education(formacao, info),
        "atuacao_profissional": _professional_activities(atuacoes, info),
        "projetos_pesquisa": projects["projetos_pesquisa"],
        "projetos_extensao": projects["projetos_extensao"],
        "projetos_desenvolvimento": projects["projetos_desenvolvimento"],
        "producao_bibliografica": {
            "artigos_periodicos": articles,
            "trabalhos_completos_congressos": papers,
            "livros_publicados": books,
            "capitulos_livros": chapters,
        },
        "producao_tecnica": technical,
        "patentes_registros": patents,
        "orientacoes": advisorships,
        "premios_titulos": _awards(_root(sections.get("premios-titulos", ""))),
        "idiomas": _languages(_root(sections.get("idiomas", ""))),
        "areas_de_atuacao": _areas(_root(sections.get("areas-atuacao", ""))),
        "bancas": _boards(_root(sections.get("bancas", ""))),
        "estatisticas": {
            "total_artigos_periodicos": len(articles),
            "total_livros": len(books),
            "total_capitulos": len(chapters),
            "total_trabalhos_congressos": len(papers),
            "total_projetos_pesquisa": len(projects["projetos_pesquisa"]),
            "total_projetos_extensao": len(projects["projetos_extensao"]),
            "total_projetos_desenvolvimento": len(projects["projetos_desenvolvimento"]),
            # scriptLattes counted only these four kinds (no tcc/especializacao)
            "total_orientacoes_concluidas": total("concluidas"),
            "total_orientacoes_andamento": total("em_andamento"),
        },
    }
