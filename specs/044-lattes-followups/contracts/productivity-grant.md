# Contract: productivity grant text (spec 044, spec 043 D17)

`_productivity_grant(cvdoc: dict) -> str` in
`src/core/logic/lattes_api_converter.py`, pure. `_personal_info` writes its
result to `informacoes_pessoais.bolsa_produtividade`.

## Input

`cvdoc.get("BOLSA")`: a dict `{codModalidade, dscModalidade, codCategoria}`
(the only form in the API), a list of such dicts (defensive), or absent.

## Rules

1. `code = _text(codModalidade).upper()`, `desc = _text(dscModalidade)`,
   `cat = _text(codCategoria)` (`_text`: unescape, collapse whitespace, trim).
2. Qualifies when `code in {"PQ", "DT"}` or
   `normalize_text(desc).startswith("produtividade")`.
3. `desc = desc or _STANDARD_GRANTS.get(code, "")`, with
   `PQ` → `Produtividade em Pesquisa`,
   `DT` → `Produtividade Desen. Tec. e Extensão Inovadora`.
4. Result `f"Bolsista de {desc} do CNPq"`, plus `f" - Nível {cat}"` when
   `cat`.
5. Otherwise `""`. A list: the first qualifying dict entry; non-dicts skipped.

## Cases (synthetic values)

| `codModalidade` | `dscModalidade` | `codCategoria` | Result |
|---|---|---|---|
| `PQ` | `Produtividade em Pesquisa` | `C` | `Bolsista de Produtividade em Pesquisa do CNPq - Nível C` |
| `DT` | `Produtividade Desen. Tec. e Extensão Inovadora` | `2` | `Bolsista de Produtividade Desen. Tec. e Extensão Inovadora do CNPq - Nível 2` |
| `PQ` | `` | `` | `Bolsista de Produtividade em Pesquisa do CNPq` |
| `DT` | ` Produtividade Desen. Tec. e Extensão Inovadora ` | `1D` | `Bolsista de Produtividade Desen. Tec. e Extensão Inovadora do CNPq - Nível 1D` |
| `XX` | `Produtividade Exemplo` | `` | `Bolsista de Produtividade Exemplo do CNPq` |
| `ATP` | `Apoio Técnico em Extensão no País ` | `` | `` |
| `` | `` | `` | `` |
| block missing, `None`, a string | | | `` |
| list `[ATP…, PQ…/C]` | | | `Bolsista de Produtividade em Pesquisa do CNPq - Nível C` |

## Guarantees

- Deterministic; no clock; no download.
- No database rebuild or horizon id change is needed for this part
  (FR-004); the field reaches no entity.
- Grants of other agencies (FAPES, FUNDECT) are not in `BOLSA` and stay
  missing (known limitation, spec 043 D17, backlog TD-064).
