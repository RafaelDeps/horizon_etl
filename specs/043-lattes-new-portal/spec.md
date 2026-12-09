# Feature Specification: Lattes downloads after the CNPq portal change

**Feature Branch**: `043-lattes-new-portal`

**Created**: 2026-11-26

**Status**: Draft

**Input**: User description: "Every Lattes CV download fails since the CNPq portal moved to a new site. Restore Lattes data collection using the new public data source, keep the data shape downstream flows read, and make a total failure impossible to miss. See docs/handoff-043-lattes-new-portal.md."

## Clarifications

### Session 2026-11-26

- Q: How loud must the signal be when every Lattes download in a run fails (FR-008)? → A: The `lattes_download` phase exits non-zero when at least one download was attempted and none succeeded. It stays a non-critical phase (spec 024), so later phases run on stored copies and the weekly exit code does not change. The phase then shows as failed in the Telegram summary (✗ line plus the spec 024 portal stop line with the failed/not-tried counts) and in the spec 040 Slack notice ("passou com avisos", with "Fases com falha: lattes_download").
- Q: How is the one-time content signature change handled (FR-007)? → A: Bump `HORIZON_RULE_VERSION` to the next unused number when the branch merges: 9 if branch 042 (which sets 8) merges first, as expected. If 043 merges first, it takes 8 and 042 is rebased to 9. Add a comment line "(branch 043)" next to the earlier ones. The bump makes `_reset_if_rule_version_changed` rebuild the database once. Changed content hashes alone are not relied on.
- Q: Keep the scriptLattes page-scraping downloader as a fallback, or drop it (FR-011)? → A: Drop it. The new API downloader replaces the scriptLattes download path, with no fallback. Other scriptLattes uses (parsers, generators, docentes reports) are kept or removed only after planning checks them, and the `requirements.txt`/`pyproject.toml` pin is removed only when nothing imports it any more.
- Q: Must the converted output be field-for-field equal to today's scriptLattes JSON? → A: Only for the fields downstream reads. Every key and value that the projects, advisorships, education, production and personal-information readers use must be equal. Keys that no flow reads may be left out. Every intentional difference is listed in the plan's research notes.
- Q: How are the unknown API rate limits handled? → A: Use the existing conservative settings (3 workers, 2 attempts, 30 s retry sleep, early stop after 5 failures in a row). Request only the sections downstream needs, not all ~15 endpoints. Treat HTTP 429, 5xx and timeouts as a failed attempt, waiting the `Retry-After` time when the server sends one. Before the first full run, measure the call count and timing on a small sample (≤10 CVs).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Lattes CVs are collected again (Priority: P1)

The weekly run downloads the Lattes CV of every tracked researcher (about 435) and produces the same structured CV data that downstream flows (projects, advisorships, education) already consume. Today every download fails and the Lattes data stops updating.

**Why this priority**: Without it no Lattes data is refreshed; the whole Lattes pipeline is dead.

**Independent Test**: Run the Lattes download phase against recorded portal responses for a sample of CVs and confirm each produces a stored CV file that the downstream flows read without changes.

**Acceptance Scenarios**:

1. **Given** a researcher with a 16-digit Lattes id, **When** the download phase runs, **Then** the CV is fetched by that id alone and stored in the existing cache with all sections downstream flows need.
2. **Given** a stored CV from the old format and one from the new source for the same researcher, **When** compared field by field, **Then** every field used downstream (education, advisor, projects, advisorships, production) is present with equivalent values.
3. **Given** an advisor field containing a non-name value such as "Não se aplica", **When** the CV is converted, **Then** the existing person-name rules from spec 042 still reject it.

---

### User Story 2 - A total failure is loud (Priority: P1)

When every Lattes download fails, the weekly run must not look green. Operators are told clearly that Lattes data is stale.

**Why this priority**: The current failure went unnoticed because the run exits successfully and falls back to stored copies silently.

**Independent Test**: Simulate all downloads failing and verify the run reports the failure through the agreed signal.

**Acceptance Scenarios**:

1. **Given** every Lattes download fails in a run, **When** the phase ends, **Then** the `lattes_download` phase exits non-zero and logs the count of failed and not-tried CVs. The phase is non-critical, so the run goes on with stored copies, and the weekly is reported as "passou com avisos" in Slack (spec 040) and with a ✗ `lattes_download` line in Telegram.
3. **Given** no download was needed (every CV was reused from the cache), **When** the phase ends, **Then** no total-failure signal is raised.
2. **Given** only some downloads fail, **When** the phase ends, **Then** existing per-CV fallback to stored copies applies and no total-failure signal is raised.

---

### User Story 3 - Existing download safeguards keep working (Priority: P2)

Cache reuse, file rotation, early stop after repeated failures, retry, and access-check (captcha) page detection keep working with the new source, so the run stays polite to the portal and resilient.

**Why this priority**: These protect the portal relationship and run time (specs 021, 023, 024, 025), but are secondary to getting data flowing.

**Independent Test**: Replay recorded responses for success, access-check page, repeated failure, and rate-limit cases and verify each safeguard triggers as before.

**Acceptance Scenarios**:

1. **Given** the portal returns an access-check page or an error instead of CV data, **When** a download is attempted, **Then** it counts as a failed download and retry/early-stop rules apply.
2. **Given** five consecutive failures, **When** the limit is hit, **Then** remaining downloads stop early as today.
3. **Given** a CV already downloaded and unchanged, **When** the run repeats, **Then** it is reused instead of reprocessed.

---

### User Story 4 - One-time reprocessing after the format change (Priority: P3)

Because the source format changes, every CV's content signature changes. The system must handle this transition deliberately rather than by accident.

**Why this priority**: Affects run time once, not correctness.

**Independent Test**: Run twice after the change; the second run skips unchanged documents.

**Acceptance Scenarios**:

1. **Given** data built from the old format, **When** the first run with the new source completes, **Then** the database has been rebuilt once, because `HORIZON_RULE_VERSION` was bumped to the next unused number (9 after branch 042's 8), and every Lattes document was reprocessed.
2. **Given** that first run finished, **When** the next run happens with no CV changes, **Then** unchanged documents are skipped.

---

### Edge Cases

- The portal throttles or blocks requests under the load of ~435 CVs with many calls each. Behavior under load is unknown. HTTP 429, 5xx and timeouts count as failed attempts (waiting the `Retry-After` time when sent) and fall back to the early-stop and retry rules. Sample calls on 2026-11-26 returned no rate-limit headers.
- Some sections of a CV return empty or "not found" (for example the public summaries section); this must not fail the whole CV.
- A CV partially downloads (some sections succeed, others fail): it must not be stored as complete.
- The new portal page title differs from the old one; the access-check detection must recognize both the real CV page and the access-check page correctly.
- The portal moves or changes again: the failure must surface loudly (User Story 2) instead of silently.
- A CV with no CV content (private or removed) is reported as a failed download, not as empty data.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST download each CV using only the 16-digit Lattes id from the portal's new public data source, without scraping pages or needing the retired 10-character id.
- **FR-002**: System MUST convert the downloaded data into the same stored CV structure that the projects, advisorship and education flows read today, with no change needed in those flows. Equality is required only for the keys and values those readers use. Keys that no flow reads may be left out.
- **FR-003**: System MUST verify the conversion against an existing old-format CV and against previously exported raw payloads, field by field, for every field used downstream. Every intentional difference MUST be listed in the plan's research notes.
- **FR-004**: System MUST keep the existing cache, file rotation, early stop, retry and access-check behavior (specs 021, 023, 024, 025) where still applicable.
- **FR-005**: System MUST detect the access-check page and error responses of the new portal and treat them as failed downloads; the old title-based check MUST be replaced by one valid for the new portal.
- **FR-006**: System MUST apply the spec 042 person-name rules to advisor names taken from the new data.
- **FR-007**: System MUST bump `HORIZON_RULE_VERSION` to the next unused number when the branch merges (9 if branch 042 merges first, as expected). The bump triggers the one-time database rebuild, as in specs 036, 041 and 042 (see User Story 4).
- **FR-008**: The `lattes_download` phase MUST exit non-zero when at least one CV download was attempted and none succeeded. The phase MUST stay non-critical, so the weekly exit code does not change but the phase is reported as failed in Telegram and in the spec 040 Slack notice (see User Story 2).
- **FR-012**: The downloader MUST request only the API sections the converter needs. It MUST treat HTTP 429, 5xx and timeouts as a failed attempt under the existing retry and early-stop settings, and MUST wait the `Retry-After` time when one is sent.
- **FR-009**: System MUST NOT store a CV that was only partially downloaded as if it were complete.
- **FR-010**: Automated tests for conversion and download MUST run without network access, using recorded sample responses with no real personal data.
- **FR-011**: System MUST drop the scriptLattes page-scraping download path, with no fallback, since that path no longer works. Other scriptLattes imports are reviewed during planning. The dependency pin is removed only when nothing imports scriptLattes any more.

### Key Entities

- **Lattes CV**: The structured record of a researcher's curriculum, identified by a 16-digit Lattes id, composed of sections (education, activities, advisorships, bancas, production, etc.).
- **Download outcome**: Per-CV result (new, refreshed, reused, failed, stopped) aggregated per run and used for the total-failure signal.
- **Recorded sample**: A de-identified captured set of source responses used as test fixture.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: At least 95% of tracked researchers with a public CV have a fresh CV stored after a full weekly run.
- **SC-002**: For the verification sample, 100% of the fields used downstream match the old-format values (allowing only documented, intentional differences).
- **SC-003**: When every download fails, the same run's Slack notice says "passou com avisos" and lists `lattes_download` among the failed phases, and the Telegram summary marks it ✗. The run never shows a plain "passou".
- **SC-004**: The full unit test suite for this area passes with network access disabled.
- **SC-005**: After the one-time transition, a repeat run with no CV changes reprocesses 0 unchanged documents.
- **SC-006**: A full Lattes download phase completes within the run-time budget of the current weekly run (no more than 1.5x the pre-outage duration).

## Assumptions

- The new public data source stays available without login or captcha for plain requests, as observed on one CV; rate limits are unknown and must be measured on a small sample (≤10 CVs) during planning.
- Checked 2026-11-26 with single GETs: `.../cv/<id16>/estrutura` returns JSON whose `cvdoc` lists the CV's sections (`SECOES`) and its `DATA-ATUALIZACAO`, and `secao.xml?secao=atuacoes` returns standard Lattes XML with the projects (`ATIVIDADES-DE-PARTICIPACAO-EM-PROJETO` / `PROJETO-DE-PESQUISA`). Neither response carried rate-limit headers.
- The 16-digit Lattes ids already stored remain the identity key.
- Downstream flows and export formats stay unchanged.
- Local export archives modified by the failed run are out of scope and not committed.
- Depends on specs 021, 023, 024, 025 and 042.
