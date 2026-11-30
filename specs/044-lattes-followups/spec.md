# Feature Specification: Lattes follow-ups (productivity grant and repeated productions)

**Feature Branch**: `044-lattes-followups`

**Created**: 2026-11-30

**Status**: Draft

**Input**: User description: "Handoff docs/handoff-044-lattes-followups.md: fill the productivity grant again from the new Lattes portal data, and stop storing one research production several times."

## Clarifications

### Session 2026-11-30

- Q: Must grants from the state agency (FAPES) appear in the report, and if the CNPq grant block lacks them, is it acceptable that they stay missing? → A: Acceptable; they stay missing and the gap is documented. In the 435 cached bundles of 2026-11-30, `estrutura.cvdoc.BOLSA` is present in 13 CVs only (keys `codModalidade`, `dscModalidade`, `codCategoria`; never a list), and none of its values names FAPES, FUNDECT or any other agency. The only other mention of FAPES near "produtividade" is free text in the professional-activities section of 1 CV, outside the roster. No structured source exists, so free text is not parsed.
- Q: Keep the legacy grant text form "Bolsista de {modality description} do CNPq - Nível {category}", or drop "do CNPq"? → A: Keep the legacy form exactly, with the modality description trimmed. Three of the six grants in the committed June report (`data/exports/formandos/docentes_executivo.html`) are byte-for-byte this form, and `generate_docentes_executive.py` prints the value verbatim, so matching it keeps the report consistent. The BOLSA block is a CNPq block, so "do CNPq" is accurate.
- Q: How is a grant with code `PQ` or `DT` but an empty modality description handled (2 cached CVs have `PQ` with empty description and empty category)? → A: It is a productivity grant; the description falls back to the standard one for the code ("Produtividade em Pesquisa" for `PQ`, "Produtividade Desen. Tec. e Extensão Inovadora" for `DT`), and the level is omitted because the category is empty, giving "Bolsista de Produtividade em Pesquisa do CNPq".
- Q: Should the same-author near-duplicates that differ beyond case and punctuation also be merged? → A: No. Only `normalize_text` title (accents, case and punctuation removed, spaces collapsed) + year + type, as `_find_article` does for articles; no fuzzy, prefix or containment matching. Research productions carry no DOI, so the article DOI rule has no counterpart. Remaining near-duplicates stay as separate rows.
- Q: Does the horizon id natural key for research productions already normalize titles, and how do the rule-version bump and aliasing apply? → A: Yes. `research_production_decision` builds `production:h:{hash12(title, year, type_name)}` and the natural key with `normalize_text` on each part, so it already agrees with FR-005 and needs no change. Today the copies share one hash and are told apart only by collision suffixes (`~xxxxxx`); after the merge the survivor takes the unsuffixed id. `HORIZON_RULE_VERSION` goes from 9 to 10 because ingestion changes which rows exist; the next weekly run resets the database once, and the reconciliation maps every old suffixed id (survivor's and losers') to the surviving id through the shared natural key, recording them as aliases.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Productivity grants show again in the docentes report (Priority: P1)

A research manager runs the executive docentes report and expects the box "Bolsistas de produtividade" to list the docentes who hold a CNPq productivity grant (research or technological development and innovative extension), with the grant level. Since the move to the new Lattes portal the field is always empty, so the box says "Nenhum bolsista de produtividade identificado".

**Why this priority**: It is a visible regression in a report, and the data is already downloaded, so the fix is cheap and risk-free.

**Independent Test**: Convert a synthetic CV bundle with a productivity grant and check that the personal-information grant text is filled; regenerate the report from it and check the docente appears in the box.

**Acceptance Scenarios**:

1. **Given** a CV whose grant block is a productivity-in-research grant with a category, **When** it is converted, **Then** the grant text reads "Bolsista de {modality description} do CNPq - Nível {category}".
2. **Given** a CV whose grant block is a technological development and extension productivity grant, **When** it is converted, **Then** the same text form is produced.
3. **Given** a CV whose grant block is another kind of grant (for example technical support in extension) or is empty or missing, **When** it is converted, **Then** the grant text is empty.
4. **Given** the report is regenerated after the next weekly run, **When** docentes hold a productivity grant, **Then** they are listed in the box.

---

### User Story 2 - One research production stored once (Priority: P1)

A data consumer reads the canonical research-productions export. Co-authors type the same technical production (patent, software, technical work, interview and so on) with different capitals or punctuation, so today each CV creates its own row and the export hides that they are co-authors. After the change, productions with the same normalized title, year and type are one production, linked to every author.

**Why this priority**: The duplicates grew from 12 to 52 groups after spec 043 added patents and software; it distorts counts and authorship.

**Independent Test**: Ingest two synthetic CVs listing the same production with different capitals and punctuation; check one production with two authors.

**Acceptance Scenarios**:

1. **Given** two CVs list a production whose titles differ only in capitals or punctuation, with the same year and type, **When** both are ingested, **Then** one production exists, linked to both authors.
2. **Given** the same title in different years or different types, **When** ingested, **Then** they stay separate productions.
3. **Given** a production with a blank title, **When** ingested, **Then** it never matches another production.
4. **Given** one author lists the same item twice with slightly different titles, **When** ingested, **Then** it is one production for that author.
5. **Given** duplicates were already stored by earlier runs, **When** the next weekly run executes, **Then** the database is rebuilt once, duplicates collapse, and old horizon ids remain resolvable as aliases of the surviving id.

---

### User Story 3 - Stable identifiers for merged productions (Priority: P2)

A maintainer relies on horizon ids to follow productions across runs. The identity of a production must use the same matching rule as ingestion, so two copies can never keep two ids, and the rebuild happens exactly once.

**Why this priority**: Without it the merge could silently leave duplicate ids or rebuild every week.

**Independent Test**: Check that a database stamped with the previous rule version is reset and one stamped with the new version is not.

**Acceptance Scenarios**:

1. **Given** a database at the previous rule version, **When** the run starts, **Then** it is reset once.
2. **Given** a database at the new rule version, **When** the run starts, **Then** it is kept.
3. **Given** two titles equal after normalization with same year and type, **When** ids are assigned, **Then** they receive the same horizon id.

### Edge Cases

- A CV with several grants: only a productivity grant fills the text; which one is used when several qualify is the first listed.
- A grant with no category: the text omits the level rather than showing a placeholder ("Bolsista de {modality description} do CNPq").
- A `PQ` or `DT` grant with an empty modality description: the standard description for the code is used ("Produtividade em Pesquisa", "Produtividade Desen. Tec. e Extensão Inovadora").
- A modality description with surrounding spaces (the cached `ATP` description ends with a space): it is trimmed before use.
- Same title and year but different type, or same title and type but different year: not merged.
- Titles that normalize to empty (blank or only punctuation): never merged.
- The CNPq grant block does not list non-CNPq grants that the old portal showed (for example "Produtividade em Pesquisa FAPES/CNPq" or "Desenvolvimento Tecnológico Industrial FUNDECT/CNPq"). These stay missing: no fetched structured section holds them, and free text is not parsed. The gap is a documented known limitation of the report.
- Export fixtures and tests must contain only synthetic data.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST fill the personal-information productivity grant text from the grant block of the CV when the modality is a productivity grant (research, technological development and extension, or any modality description starting with "Produtividade").
- **FR-002**: The grant text MUST follow exactly the legacy form "Bolsista de {modality description} do CNPq - Nível {category}", with the description trimmed; when the category is empty the " - Nível {category}" part is omitted; when the description is empty the standard description for the code (`PQ`, `DT`) is used.
- **FR-003**: The grant text MUST be empty for non-productivity grants and for CVs with an empty or missing grant block.
- **FR-004**: The grant change MUST need no new download and no database rebuild.
- **FR-005**: Productions MUST be treated as the same when the normalized title, the year and the type are equal, using the same normalization used for articles.
- **FR-006**: When productions match, the system MUST keep a single production (the lowest id) and link every author to it.
- **FR-007**: Productions with a blank or empty-after-normalization title MUST never match.
- **FR-008**: Productions differing in year or type MUST remain separate.
- **FR-009**: The identity used to assign horizon ids for research productions MUST agree with FR-005, so merged copies cannot keep distinct ids.
- **FR-010**: The rule version MUST be raised from 9 to 10 so the next weekly run rebuilds the database once and old ids become aliases of the surviving ids. The research-production identity (`hash12` and natural key over `normalize_text` of title, year and type name) already satisfies FR-009 and is not changed; the old collision-suffixed ids of merged copies resolve to the survivor through the shared natural key.
- **FR-011**: Specification 043 decisions about the grant field MUST be updated or superseded to record the new behavior.
- **FR-012**: Tests MUST cover grant conversion (research, development, other modality, none), ingestion merge cases, and the rule-version guard, using only synthetic fixtures.
- **FR-013**: Repeated productions by the same author with slightly different titles MUST be merged only when they match under FR-005; fuzzy, prefix or containment matching is out of scope, and near-duplicates that differ beyond accents, case, punctuation and spacing stay separate.
- **FR-014**: The missing non-CNPq grants (FAPES and other state agencies) MUST be recorded as a known report limitation in the spec 043 decision update (FR-011); no free-text section is parsed for grants.

### Key Entities

- **Productivity grant text**: personal-information field of a researcher, built from modality, description and category; empty when no productivity grant.
- **Research production**: a technical or other production with title, year and type; identified by normalized title, year and type.
- **Production author link**: relation between a production and each IFES author.
- **Horizon id and alias**: stable identifier of a production; old ids stay resolvable as aliases after the rebuild.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: After the next weekly run, the docentes report lists every docente with a productivity grant present in the downloaded CV data (at least 1 of the current roster), instead of reporting none.
- **SC-002**: In the canonical research-productions export, the number of groups of productions sharing normalized title, year and type drops from 52 to 0.
- **SC-003**: For productions listed by several IFES authors, the authorship export shows all those authors under one production.
- **SC-004**: Every previously issued horizon id of a merged production still resolves to the surviving production.
- **SC-005**: The database rebuild happens once, and the following run does not rebuild.

## Assumptions

- The old report count (6 grant holders in June) is not promised; some grants may have ended or may not be in the CNPq grant block. In the 2026-11-30 cache, 13 of 435 CVs carry a grant block, 10 of them a productivity grant (5 `DT`, 5 `PQ`); 68 of the 93 roster docentes are cached and 1 of them has a productivity grant.
- The grant field is read only by the executive docentes report; no export, mart or graph depends on it.
- Only the canonical production and authorship exports and horizon id assignment read the production tables; no graph, mart or report is affected.
- Articles already merge by normalized title and year and are unchanged.
- The weekly run publishes the exports; generated archives are not committed.
