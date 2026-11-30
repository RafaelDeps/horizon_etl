# Feature Specification: Lattes follow-ups (productivity grant and repeated productions)

**Feature Branch**: `044-lattes-followups`

**Created**: 2026-11-30

**Status**: Draft

**Input**: User description: "Handoff docs/handoff-044-lattes-followups.md: fill the productivity grant again from the new Lattes portal data, and stop storing one research production several times."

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
- A grant with no category: the text omits the level rather than showing a placeholder.
- Same title and year but different type, or same title and type but different year: not merged.
- Titles that normalize to empty (blank or only punctuation): never merged.
- The CNPq grant block may not list non-CNPq grants (for example a state-agency joint grant) that the old portal showed. [NEEDS CLARIFICATION: must grants from the state agency (FAPES) appear in the report, and if the CNPq grant block lacks them, is it acceptable that they stay missing?]
- Export fixtures and tests must contain only synthetic data.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST fill the personal-information productivity grant text from the grant block of the CV when the modality is a productivity grant (research, technological development and extension, or any modality description starting with "Produtividade").
- **FR-002**: The grant text MUST follow the form "Bolsista de {modality description} do CNPq - Nível {category}" [NEEDS CLARIFICATION: keep exactly this legacy text form, or drop the "do CNPq" suffix to allow other agencies later?].
- **FR-003**: The grant text MUST be empty for non-productivity grants and for CVs with an empty or missing grant block.
- **FR-004**: The grant change MUST need no new download and no database rebuild.
- **FR-005**: Productions MUST be treated as the same when the normalized title, the year and the type are equal, using the same normalization used for articles.
- **FR-006**: When productions match, the system MUST keep a single production (the lowest id) and link every author to it.
- **FR-007**: Productions with a blank or empty-after-normalization title MUST never match.
- **FR-008**: Productions differing in year or type MUST remain separate.
- **FR-009**: The identity used to assign horizon ids for research productions MUST agree with FR-005, so merged copies cannot keep distinct ids.
- **FR-010**: The rule version MUST be raised from 9 to 10 so the next weekly run rebuilds the database once and old ids become aliases of the surviving ids.
- **FR-011**: Specification 043 decisions about the grant field MUST be updated or superseded to record the new behavior.
- **FR-012**: Tests MUST cover grant conversion (research, development, other modality, none), ingestion merge cases, and the rule-version guard, using only synthetic fixtures.
- **FR-013**: Repeated productions by the same author with slightly different titles MUST be merged only when they match under FR-005; looser matching is out of scope. [NEEDS CLARIFICATION: should the same-author near-duplicates that differ beyond case and punctuation also be merged?]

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

- The old report count (6 grant holders in June) is not promised; some grants may have ended or may not be in the CNPq grant block.
- The grant field is read only by the executive docentes report; no export, mart or graph depends on it.
- Only the canonical production and authorship exports and horizon id assignment read the production tables; no graph, mart or report is affected.
- Articles already merge by normalized title and year and are unchanged.
- The weekly run publishes the exports; generated archives are not committed.
