# Feature Specification: Person Name Rules (non-names stored as people)

**Feature Branch**: `042-person-name-rules`

**Created**: 2026-11-26

**Status**: Draft

**Input**: User description: "person-name-rules: see docs/handoff-042-person-names.md"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Honorific fragments never become part of an advisor name (Priority: P1)

When a CV lists an advisor or co-advisor with a feminine/ordinal honorific written as "Dr.ª", "Prof.ª" or "Dr.a", the stored name must be the clean person name, so the advisor resolves to the existing real person instead of creating a duplicate with a stray "ª" prefix.

**Why this priority**: Produces duplicates of real people (person 11941 "ª Andréa Pontes Viana" duplicates 11924 "Andréa Pontes Viana") and pollutes graphs and reports.

**Independent Test**: Feed the raw advisor texts below to the advisor-name rule and check the result.

**Acceptance Scenarios**:

1. **Given** the co-advisor text `Coorientador: Dr.ª Andréa Pontes Viana.`, **When** the co-advisor name is extracted, **Then** the result is `Andréa Pontes Viana`.
2. **Given** the same text, **When** the result is matched against people, **Then** it matches the existing clean `Andréa Pontes Viana` and no new person is created.
3. **Given** an advisor text with `Prof.ª` or `Dr.a` before a name, **When** extracted, **Then** the honorific is removed completely (no leftover `ª` or `a`).
4. **Given** advisor texts with `Dr.`, `Drª`, `Dra`, `Prof.` (already handled), **When** extracted, **Then** results are unchanged.

---

### User Story 2 - "No advisor" statements are not stored as people (Priority: P1)

When the advisor field says there is no advisor, no person is created and the degree simply has no advisor.

**Why this priority**: Nine known junk persons were created this way; it is the largest gap.

**Independent Test**: Each raw text below yields "no advisor".

**Acceptance Scenarios**:

1. **Given** `Orientador: Não aplica.`, **Then** no advisor (person 8710 case).
2. **Given** `Título: não houve. Orientador: não consta.`, **Then** no advisor (9815).
3. **Given** `Título: Não exigida. Orientador: Não exigido.`, **Then** no advisor (10613).
4. **Given** `Título: NÃO TEVE.. Orientador: NÃO EXISTE..`, **Then** no advisor (11480).
5. **Given** `Orientador: Não se aplica..`, **Then** no advisor (11504).
6. **Given** `Título: Não se Aplicou. Orientador: Não se Aplicou.`, **Then** no advisor (10991).
7. **Given** `Orientador: Não Houve Orientador.`, **Then** no advisor (11744).
8. **Given** `Orientador: Nao houve necessidade de monografia.`, **Then** no advisor (11746).
9. **Given** an advisor value that, ignoring case and accents, starts with "nao ", or is `sem orientador`, `nenhum`, `inexistente`, `n/a` or `-`, **Then** no advisor.
10. **Given** a real advisor such as `Orientador: Naomi Souza` or any surname/first name beginning with letters "Nao" but not the word "Não", **Then** the name is kept.

---

### User Story 3 - Role labels from project teams are not people (Priority: P2)

Lattes project member entries whose name is only a role label (e.g. `- Coordenador`, `- Integrante`) are skipped, not stored as researchers.

**Why this priority**: Two known junk persons (11529 `- Coordenador`, 11531 `- Integrante`) in the outside-institution group.

**Independent Test**: Member entries from the CV of researcher 412 (Victor Hugo da Silva Valério).

**Acceptance Scenarios**:

1. **Given** a member `{"nome": "- Integrante", "papel": "Integrante"}`, **Then** it is skipped.
2. **Given** a member `{"nome": "- Coordenador", "papel": "Integrante"}`, **Then** it is skipped.
3. **Given** member names consisting only of `coordenador`, `coordenadora`, `integrante`, `bolsista`, `estudante`, `colaborador` or `pesquisador` (with or without a leading dash, any case/accents), **Then** each is skipped.
4. **Given** a role label appearing as an advisor value, **Then** it is also treated as no advisor.
5. **Given** a real member whose name merely contains such a word as a surname or part of a longer name, **Then** the member is kept.

---

### User Story 4 - Existing junk persons are cleaned up (Priority: P2)

Persons already created from the cases above (and any equivalent ones) are removed from the data, since unchanged CVs are skipped on re-ingest and the rule change alone would never reach them.

**Why this priority**: Without it the defects stay visible in exports and graphs.

**Independent Test**: After cleanup, none of persons 11941, 8710, 9815, 10613, 11480, 11504, 10991, 11744, 11746, 11529, 11531 (and 8932, see below) remain; links from degrees and teams are removed; real persons (e.g. 11924) are untouched.

**Acceptance Scenarios**:

1. **Given** junk persons referenced as advisor/co-advisor or team member, **When** cleanup runs, **Then** the references are removed and the orphaned persons deleted.
2. **Given** a duplicate such as 11941, **When** cleanup runs, **Then** [NEEDS CLARIFICATION: cleanup strategy - (A) one-off cleanup step unlinking references and deleting orphans, as in specs 036/041; (B) full rebuild; (C) version bump so skip-check re-ingests affected CVs?] the data ends up clean.
3. **Given** the cleanup is run twice, **Then** the second run changes nothing.

---

### User Story 5 - Swapped title/advisor fields (Priority: P3)

Some CV owners swapped the title and advisor fields (person 8932: `Título: José Carlos Gomes Ferreira. Orientador: A importância do RH nas organizações.`), producing a thesis title stored as a person.

**Why this priority**: Rare (one known case), and detection by guessing risks rejecting real names.

**Acceptance Scenarios**:

1. **Given** the text above, **When** extracted, **Then** [NEEDS CLARIFICATION: G4 - out of scope and logged in the backlog, or detect (advisor equals/repeats the Título value, or is long, around 6+ words, with lower-case connectors) and reject?]
2. **Given** any option chosen, **Then** real names with lower-case connectors (e.g. "Maria da Silva e Souza") are never rejected.

### Edge Cases

- Real surnames must never be cut: names with "da", "de", "dos", "Filho", "Júnior", "Neto", surnames starting with "Dr"/"Prof"-like letters (e.g. "Drumond", "Profeta", "Draghi") stay intact.
- Honorific followed directly by the name without space or with extra punctuation.
- Text with trailing dots/double dots (`NÃO EXISTE..`).
- "Não" with and without accent, mixed case and upper case.
- Honorific for the student rule (shared title pattern) must not regress.
- Role word appearing only as the `natural_key` of junk persons in the identity index: removed together with those persons.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST remove honorifics `Dr`, `Dra`, `Drª`, `Dr.ª`, `Dr.a`, `Dr.º`, `Prof`, `Prof.ª`, `Prof.a` (any case, with or without full stop) from advisor and co-advisor text so no ordinal fragment remains.
- **FR-002**: The system MUST treat an advisor/co-advisor value as "no advisor" when, ignoring case and accents, it starts with the word "nao", or equals `sem orientador`, `nenhum`, `inexistente`, `n/a` or `-` (existing values `nao definido/a`, `nao ha`, `nenhum` stay covered).
- **FR-003**: The system MUST NOT create a person or link for any "no advisor" value; the degree is stored without advisor.
- **FR-004**: The system MUST skip project team members whose name is only a role label (`coordenador`, `coordenadora`, `integrante`, `bolsista`, `estudante`, `colaborador`, `pesquisador`), with or without leading dash.
- **FR-005**: The system MUST also reject these role labels as advisor values.
- **FR-006**: The system MUST NOT cut or reject real surnames or names; all currently passing name cases remain passing.
- **FR-007**: The system MUST remove existing junk persons and their references per the cleanup strategy, leaving real persons (e.g. 11924) untouched. [NEEDS CLARIFICATION: see Story 4 cleanup strategy]
- **FR-008**: The system MUST handle swapped title/advisor fields per the decision on G4. [NEEDS CLARIFICATION: see Story 5]
- **FR-009**: Automated tests MUST cover every raw text in Stories 1-3, including `co=True` for the honorific case and both role fragments.
- **FR-010**: The cleanup MUST be repeatable without side effects.

### Key Entities

- **Person/Researcher**: a stored individual; junk ones are those whose name is not a name.
- **Academic education (degree)**: holds optional advisor and co-advisor links to persons.
- **Project team member**: a member entry of a Lattes project, linked to a person.
- **Identity index entry**: a natural key per person; follows the person.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Zero persons in the next export have a name starting with an ordinal fragment, a "não..." statement, or a bare role label (from 12 known cases to 0).
- **SC-002**: 100% of the listed raw texts (Stories 1-3) yield the expected outcome in automated checks.
- **SC-003**: 0 regressions in existing name-rule checks; no real person name is altered or dropped in a before/after comparison of researchers.
- **SC-004**: The duplicate of Andréa Pontes Viana no longer appears as a separate person.

## Assumptions

- Scope is the advisor rule and the project-member filter; student-name rule only changes if it shares the honorific pattern and must not regress.
- No real person's name starts with the word "Não".
- Data and code state equals commit 2e4d162 (weekly run 2026-11-23).
- Cleanup follows the precedent of specs 036 and 041 unless clarified otherwise.
- Related: backlog TD-048; specs 036 (R4) and 041 (contracts sections 1-2).
