# Handoff: non-names still stored as people (proposed spec 042)

Written 2026-11-26. It continues an investigation done in another checkout. The
code and data checked are identical to this repo at `2e4d162` (the weekly run of
2026-11-23):
- `src/core/logic/person_name_rules.py` is byte-identical.
- `data/exports/exports_canonical.zip` is byte-identical.

## Problem

Texts that are not names are saved as persons. In the 2026-11-23 zip they appear
in these files:
- `researchers_canonical.json`
- `null_researchers_canonical.json` or `outside_ifes_canonical.json`
- the people graphs
- as `advisor_name` or `co_advisor_name` in other people's `academic_education`

They have two entry points.

### A. The advisor of a degree in `formacao_academica`

`src/flows/lattes/projects.py:686` and `:696` call
`advisor_name(description[, co=True])`. They pass the result to
`resolve_or_create_researcher`, which creates a researcher when no existing one
matches.

Spec 041 replaced the old regex `Orientador:\s*([^.;)]+)`, which stored "Prof"
and "Dr" as people. The rule below still lets these through:

| Person id (11-23 zip) | Stored name | Raw text in the CV | Gap |
|---|---|---|---|
| 11941 | `ª Andréa Pontes Viana` | `Coorientador: Dr.ª Andréa Pontes Viana.` | G1 |
| 8710 | `Não aplica` | `Orientador: Não aplica.` | G2 |
| 9815 | `não consta` | `Título: não houve. Orientador: não consta.` | G2 |
| 10613 | `Não exigido` | `Título: Não exigida. Orientador: Não exigido.` | G2 |
| 11480 | `NÃO EXISTE` | `Título: NÃO TEVE.. Orientador: NÃO EXISTE..` | G2 |
| 11504 | `Não se aplica` | `Orientador: Não se aplica..` | G2 |
| 10991 | `Não se Aplicou` | `Título: Não se Aplicou. Orientador: Não se Aplicou.` | G2 |
| 11744 | `Não Houve Orientador` | `Orientador: Não Houve Orientador.` | G2 |
| 11746 | `Nao houve necessidade de monografia` | `Orientador: Nao houve necessidade de monografia.` | G2 |
| 8932 | `A importância do RH nas organizações` | `Título: José Carlos Gomes Ferreira. Orientador: A importância do RH nas organizações.` | G4 |

Raw sources (in `data/lattes_json`):
- `433_Zamith-França-Neto_*`: Não Houve Orientador, Nao houve necessidade…
- `139_Felipe-Fardin-Grillo_*` and `409_Vanessa-Gomes-Ferreira-dos-Santos_*`: Não se aplica
- `353_Rodrigo-Martins-Pereira_*`: Não se Aplicou
- `206_José-Claudio-Valbuza_*`: the RH title
- `64_Carlos-Antonio-Beserra-da-Silva-Júnior_*`: Andréa

A clean `Andréa Pontes Viana` (id 11924) also exists, so 11941 is a duplicate of
a real person.

### B. Project team members in Lattes projects

`src/core/logic/strategies/lattes_projects.py:59` skips a member when
`is_name_fragment(m_name)` is true. The crawler gives members such as
`{"nome": "- Integrante", "papel": "Integrante"}` and
`{"nome": "- Coordenador", "papel": "Integrante"}`. An example is
`data/lattes_json/412_Victor-Hugo-da-Silva-Valério_*.json`.

These were stored as persons 11529 (`- Coordenador`) and 11531 (`- Integrante`),
both in `outside_ifes_canonical.json`. This is gap G3.

The strings `coordenador`, `integrante`, `nao aplica` and so on also appear in
`horizon_ids_canonical.json`. There they are only the `natural_key` of these same
persons, not separate records.

## Gaps in `src/core/logic/person_name_rules.py`

Each of these was confirmed by running the current functions on the raw texts
above.

- **G1** (`_ADVISOR_TITLE`, line 31): `dr[aª]?` expects `Drª` or `Dra`. In
  `Dr.ª` the ordinal comes after the full stop. The rule removes only `Dr.`, so
  `ª Andréa Pontes Viana` is left. `Prof.ª` and `Dr.a` have the same problem.
- **G2** (`_NOT_DEFINED`, line 45): the set holds only `nao definido`,
  `nao definida`, `nao ha` and `nenhum`, matched exactly.
- **G3** (`_FRAGMENT_WORDS`, line 48, and `is_name_fragment`, line 76): the
  function strips the leading `-`. The role words `coordenador`, `integrante` and
  similar are not in the set, so the result is False.
- **G4**: nothing detects that the CV owner swapped the title and advisor fields.

## Proposed fix

1. **G1**: allow an optional `ª`, `a` or `º` after the title's full stop, for
   example `dr(?:\.?[aª])?\.?`. Make the same change for `prof`. Do it in
   `_ADVISOR_TITLE`, and check whether `START_TITLE`, which the student rule
   also uses, needs it.
2. **G2**: treat a field as no advisor when its accent-free, lower-case form:
   - starts with `nao ` (não se aplica, não houve…, não consta, não existe,
     não exigido, não teve…), or
   - is `sem orientador`, `nenhum`, `inexistente`, `n/a` or `-`.

   No real person's name starts with "Não".
3. **G3**: add `coordenador`, `coordenadora`, `integrante`, `bolsista`,
   `estudante`, `colaborador` and `pesquisador` to `_FRAGMENT_WORDS`. Consider
   whether `advisor_name` should reject them too.
4. **G4**: guessing is risky. Options:
   - leave it out of scope and log it in the backlog, or
   - reject an advisor text that equals or repeats the `Título:` value, or that
     has more than about 6 words with lower-case connectors.

   Decide in the spec's clarify step.
5. **Existing rows**: the rule change only affects new ingests. Unchanged CVs
   are skipped (spec 021), so the persons above stay in the database. The spec
   needs one of:
   - a cleanup step: unlink `academic_educations.advisor_id`/`co_advisor_id`
     and team members, then delete orphan persons;
   - a rebuild;
   - a version bump in the skip check.

   Follow how specs 036 and 041 handled their cleanups.

## Tests

- Add cases to `tests/test_person_name_rules.py`, built from the raw texts in
  the tables above:
  - each G2 text gives `None`
  - `Dr.ª Andréa Pontes Viana` with `co=True` gives `Andréa Pontes Viana`
  - `- Coordenador` and `- Integrante` are fragments
- Keep the current passing cases, so that real surnames are never cut.

## Related

- `docs/backlog.md:647` TD-048, which spec 041 partly addressed.
- `specs/036-small-fixes-batch/research.md` R4.
- `specs/041-dashboard-visible-fixes/contracts/dashboard-fixes.md`, sections 1–2.
