# Plan (v3): Linking Macauliffe's *The Sikh Religion*, Vol. 1 to SGGS sources

## Goal
Turn the OCR text `2015.45269.The-Sikh-Religion--Vol1_djvu.txt` (never modified) into a
structured, resumable dataset where every hymn / quotation / utterance in all of Vol. 1 is
linked to its original source with: **SGGS Ang + Rag + Mahalla/author + Shabad ID +
parallel phonetic Devanagari and English text — NO Gurmukhi**. Unmatched / non-SGGS items
are searched in other sources. Matching is exhaustive best-effort with explicit status and
confidence.

**Design requirement: pausable at any arbitrary moment and resumable** without losing or
duplicating work, and without depending on the session/agent that ran before.

## Verified facts the plan is built on
- Vol. 1 sections (contents at line 1449): Introduction; Life of Guru Nanak (Ch. I–XVII,
  pp. 1–137); Twelve Months (138); Japji (195); Asa ki War (218); Rahiras (250);
  Sohila (258); Hymns of Guru Nanak by Rag (261–379); Additional Sloks (379).
- **Most of the volume is ordered composition**: Japji, Asa ki War, Rahiras, Sohila,
  Twelve Months, Hymns-by-Rag and Additional Sloks follow SGGS order and carry
  structural markers (rag headings, `Slok I`, `Pauri n`, author lines like
  `Guru Angad`, `Guru Arjan, Rag Gauri Purbi`). These can be aligned by order, not fuzzy text.
- **Story hymns duplicate the formal sections** (e.g. Patti, Babar bani). Match formal
  sections first, then reuse those mappings as a translation memory for story quotes.
- **Footnotes and running headers split hymns mid-verse** (seen at lines 4156–4200: the
  Patti hymn is interrupted by a long rag footnote, `THE SIKH RELIGION` header and page
  number `4`). A "logical text stream" reconstruction pass is mandatory.
- **GurbaniNow API** works, 1430 Angs, per line: `ang, lineno, shabadid, raag, writer,
  translation.english.default` (Sant Singh Khalsa), `transliteration.devanagari.text` and
  `.english.text`. Only ONE English translation.
- **Gurmukhi leak trap**: `transliteration.devanagari.text` still contains `ੴ` (U+0A74)
  at line 1 etc. Must be sanitized and asserted against in every output.
- **Shabad OS `database.sqlite`** (158 MB, release 4.8.7) is downloadable. Its README
  lists multiple translations including Manmohan Singh (English), plus other texts:
  Bhai Gurdas Vaaran (Jodh Singh, text + transliteration + English), Dasam Granth
  (Jaggi), Kabit Bhai Gurdas, etc. Single offline artifact; primary source for
  Phase 5 and a second English translation for matching.
- Local: Python 3.14, Node 24, git. No sqlite3 CLI, but Python `sqlite3` module exists.
- Windows/PowerShell host; prefer `curl.exe` or Python `urllib`; no assumptions about bash.

## Directory layout
```
C:\my-code\sikh\
  PLAN.md                                        this file
  AGENTS.md                                      agent/session handoff + operating rules
  2015.45269.The-Sikh-Religion--Vol1_djvu.txt   original, untouched
  pipeline\
    common.py                                    paths, atomic write, sqlite helpers, logging, locks
    run.py                                       single entry point: task runner + resume logic
    status.py                                    progress/state report (+ integrity checks)
    p0_fetch_data.py
    p1_structure.py
    p2_extract_items.py
    p3a_align_ordered.py
    p3b_match_story.py
    p4_review_enrich.py
    p5_other_sources.py
    p6_export.py
  data\
    sggs\raw\ang_0001.json ... ang_1430.json     cached API responses (atomic writes)
    sggs\shabados.sqlite                         offline DB (cross-check, other texts)
    other\...                                    other-source extracts
  work\
    state.db                                     DURABLE STATE — single source of truth
    manifest.json                                derived summary (schema ver, phase status, counts)
    logs\run-*.log
    .lock                                        single-writer lock
    review\decisions.jsonl                       human review decisions (append-only)
    review\*.md                                  review queues generated from state
  output\                                        projections regenerated from state.db
    sggs_lines.jsonl, sggs_shabads.jsonl
    book.jsonl, logical.jsonl, sections.json
    items.jsonl
    candidates.jsonl, decided.jsonl
    vol1_enriched.jsonl, vol1_works.jsonl, vol1_annotated.md, report.md
  tests\fixtures\...                             known-fixture checks
```

## Pause / resume model (works at ANY moment)
1. **SQLite is the state of truth** (`work/state.db`, WAL, `synchronous=FULL`). JSONL/MD
   files under `output/` and `work/review/` are **projections**: regenerate at will,
   never hand-edited, always written atomically (`tmp` + `os.replace`).
2. **Unit of work = one row-level task** in `tasks(phase, unit_key, status, attempts,
   error, updated_at)`:
   - `p0`: one per data source chunk (e.g. `p0:ang:0001`, `p0:shabados`)
   - `p1`: one per page/line block or chapter (`p1:frontmatter`, `p1:life:ch01`, …)
   - `p2`: one per chapter/section extraction (`p2:life:ch04`, `p2:hymns:rag:sri`)
   - `p3a`: one per ordered section/subsection (`p3a:japji`, `p3a:asa_ki_war:pauri:07`, …)
   - `p3b`: one per item (batched, e.g. 20 items per commit)
   - `p4/p5/p6`: one per item / source / export target
3. **Commit per unit**: each unit's results are written in **one SQLite transaction**
   together with `status='done'`. A kill/Ctrl-C at any instant loses at most the
   in-flight unit; schema stays consistent (WAL rollback). Derived rows keyed by unit are
   replaced (`DELETE … WHERE unit_key=?` then INSERT) so re-running a unit is idempotent.
4. **Interrupted units**: on startup any `status='in_progress'` task is reset to
   `pending` (single-writer lock guarantees no live owner). `attempts` increments;
   `--reset-failed` clears `failed`.
5. **Raw fetch cache**: each Ang JSON is written to `*.tmp` then renamed; a corrupt or
   partial raw file is detected (JSON parse) and re-fetched.
6. **Deterministic IDs** from source positions (no random/timestamp IDs), deterministic
   ordering (sorted keys, stable tie-breaking), so re-runs reproduce identical rows.
7. **Resume command**: `python pipeline/run.py` (all remaining work) or
   `--phase 3b`, `--stop-after N` units, `--only-unit KEY`, `--until-gate 3` (stop at
   review gate). Ctrl-C is a normal pause. Nothing depends on chat/session memory.
8. **Single-writer lock** `work/.lock` (stale-PID aware) prevents two runners corrupting state.
9. **Human review decisions** live in `work/review/decisions.jsonl` (append-only, keyed by
   `item_id` + candidate); re-running matching preserves decisions; override wins over score.
10. **`--verify` / `status.py`** checks: Gurmukhi codepoint scan on every projection,
    schema + parallel-array lengths, orphan tasks, count reconciliation, manifest freshness.
11. **Optional but recommended: git repo** — commit at each gate/phase so any output can
    be rolled back. (`git init` in Phase 0; `work/state.db` and `raw/` can be ignored or
    committed as preferred; note in `.gitignore`.)

## Data model (stable IDs; state tables → JSONL projections)
- `tasks`: `phase, unit_key, status(pending|in_progress|done|failed|skipped), attempts, error, updated_at`
- `raw_angs`: `ang, status, payload_json, fetched_at`
- `sggs_lines`: `line_id, ang, lineno, shabad_id, raag, writer, writer_id, translation_en, transliteration_dev, line_type`
  (NO Gurmukhi columns; `transliteration_dev` sanitized)
- `sggs_shabads`: `shabad_id, ang_start, ang_end, raag, writer, line_ids`
- `book_lines`: `line_no (file line), printed_page, section, chapter, text_raw, text_norm, unit_key`
- `logical_lines`: `id (V1.<section>.<chapter>.<seq>), kind (body|footnote|header|page_num|attribution|verse_num|heading), text, ref_line_nos[], page, attached_to, unit_key`
- `items`: `item_id, type (hymn|slok|pauri|shabad|utterance|external_quote), section, chapter, page_range, rag_hint, composition_hint, attribution, verse_numbers[], text_en, logical_ids[], context_before/after, duplicate_of, unit_key`
- `candidates`: `item_id, rank, span{ang_start,ang_end,line_ids}, shabad_id, raag, writer, signals{}, score, confidence`
- `decisions`: `item_id, status (matched_full|matched_partial|matched_duplicate|other_source|not_located|ambiguous), confidence (high|medium|low), source{...}, parallel{devanagari[], english[]}, coverage, notes, decided_by (auto|human)`
- `other_sources`: `item_id, source, ref, text, confidence`

## Implementation status (2026-12-20)
All phases 0–7 are implemented and complete (130 tasks done; `status.py --verify` PASS).
- Phase 0: `pipeline/p0_fetch_data.py` — 1,430 Angs, 60,555 lines, 5,549 shabads,
  60,555 Manmohan Singh rows (0 mismatches), 568 `ੴ` sanitized. Each line also stores
  `transliteration_dev_spoken`: phonetic Devanagari with word-final short vowels
  elided where the GurbaniNow Roman transliteration drops them (पुरखु→पुरख,
  नामु→नाम, सति→सत, मूरति→मूरत).
- Phase 1: `pipeline/p1_structure.py` — 27,956 book lines structured into logical lines,
  sections and chapters.
- Phase 2: `pipeline/p2_extract_items.py` — 5,789 items (5,783 matchable + 6 external
  quotes), 113 duplicates in 98 groups.
- Phase 3a: `pipeline/p3a_align_ordered.py` — monotonic DP alignment of 33 ordered streams
  (2,685 items aligned); Gate 3a report `work/review/gate3a_alignment.md`.
- Phase 3b: `pipeline/p3b_match_story.py` + `pipeline/shabad_coherence.py` — duplicate
  propagation (59 active) + TF-IDF anchored fuzzy search over all 60,555 SGGS lines
  (14,442 candidates) + shabad-coherence local DP pass (`p3b:coherence`: 1,234 items
  across 128 coherent shabad blocks in `life`/`intro`) + ordered-section sandwiched
  gap alignment (`p3b:order_gap`: 124 items); Gate 3b report `work/review/gate3b_fuzzy.md`.
- Phase 4: `pipeline/p4_review_enrich.py` — decisions for 5,789 items (excl. 313
  `p3b:heading_excluded` + 54 `p4:excluded_noise` pure headings/labels/OCR noise, plus
  strict `p3b:fuzzy` `matched_full` precision gate: 241 → 13 high-precision hits),
  review queues + Gate 4 report `work/review/gate4_enriched.md`.
- Phase 5: `pipeline/p5_other_sources.py` — other-source search (43,410 English lines
  from Shabad OS DB non-SGGS sources); strict token-overlap filtering leaves 3 weak
  leads (`output/other_sources.jsonl`); Gate 5 report `work/review/gate5_other_sources.md`.
- Phase 6: `pipeline/p6_export.py` — `vol1_enriched.jsonl` (5,789 records),
  `vol1_works.jsonl` (4,707 SGGS works + occurrences), `vol1_annotated.md`,
  `vol1_v1.md` (V1 reading edition: 4,061 sure items — 4,002 matched_full +
  59 matched_duplicate — grouped into **687 unified same-shabad hymn blocks**
  with cleaned body OCR/Markdown, English hymn, phonetic Devanagari, separate
  `*Word meanings:*` English + Hindi glossary line, and merged Khalsa + Manmohan
  Singh translations; no `Source:` metadata lines; silent elsewhere), `vol1_v1/`
  (same edition split into 57 chapter files + `index.md`), `report.md`; Gate 6
  report `work/review/gate6_export.md`. `p6:verify` checks `vol1_v1` grouped block
  count dynamically against `decisions`.
- Phase 7: `pipeline/p7_glossary.py` — Bhai Kahn Singh Nabha's *Mahan Kosh*
  (`data/other/mahan_kosh/{core,en,hi}.json`, CC BY 4.0) fetched as secondary
  reference (5,019/7,360 matched) + contextual English & Hindi glosses across all
  **7,360 unique Gurbani words** (28,169 tokens, 0 line mismatches, 25 batches) +
  24 curated overrides in `work/review/glossary_decisions.jsonl` (ASCII `\uXXXX`
  escaped keys); outputs `output/glossary.jsonl` and `work/review/gate7_glossary.md`.
- Final status: 4,836 SGGS-linked items (4,002 matched_full, 775 matched_partial,
  59 duplicate-inherited), 660 not_located, 287 ambiguous, 6 external_quote. No
  high/medium other-source matches were found; all outputs pass the no-Gurmukhi scan.

## Phases (each emits a projection report + manifest update; stop for review at gates)

### Phase 0 — Acquire source data
1. Download Shabad OS `database.sqlite` (158 MB, atomic write, one unit); inspect schema;
   extract per-line `ang, lineno, shabad, raag, writer, translation_en` (Manmohan Singh),
   Hindi/Devanagari transliteration if present; other-source tables (Bhai Gurdas Vaaran,
   Dasam Granth, Kabit).
2. Fetch all 1430 Angs from GurbaniNow (one task per Ang; cached, resumable, retry/backoff,
   ~2–4 concurrent). Normalize: `transliteration_dev` from `transliteration.devanagari.text`,
   `translation_en` = Khalsa.
3. **Sanitize Devanagari**: `ੴ` (U+0A74) → `ॐ`/`ओंकार`; strip zero-width chars; flag any
   U+0A00–U+0A7F.
4. Validate: 1430 Angs, expected shabad/line counts, no Gurmukhi in any derived file.
- **Gate 0**: counts + Ang 1 / 462 / 1410 samples.

### Phase 1 — Structure the book text
Two-layer model:
1. **OCR normalization** (raw preserved in `text_raw`): quotes/dashes, common OCR fixes,
   flag low-confidence tokens.
2. **Logical stream**: classify each physical line as `body`, `footnote` (`^ * '` or
   digit+text after a hymn span), `header` (`THE SIKH RELIGION`, repeated `ASA KI WAR
   [page]`), `page_num`, `heading`, `attribution` (`Guru Nanak`, `Guru Angad`,
   `Guru Arjan, Rag Gauri Purbi`), `verse_num`/`Slok`/`Pauri` markers; reattach footnotes
   to reference page; recover interrupted hymns.
3. **Page map**: printed page numbers from running heads/footers (roman front matter).
4. **Sections** from contents + headings: Introduction, Life Ch. I–XVII, Twelve Months,
   Japji, Asa ki War, Rahiras, Sohila, Hymns by Rag (rag sub-sections), Additional Sloks.
- **Gate 1**: section line ranges + Patti footnote-reconstruction check.

### Phase 2 — Extract items
1. From `logical_lines` build `items`:
   - Ordered sections: split by `Slok`/`Pauri`/rag headings/attribution lines/verse numbers;
     keep composition + rag + verse numbers.
   - Life stories: detect translation blocks between narrative; attach stated author/rag
     (footnote rag hints like `^ Sri Rag.` inherited by preceding item).
2. Classify `external_quote` (Vedas/Quran etc. in Introduction); excluded from SGGS matching.
3. **Duplicate detection**: shingle Macauliffe English across items → `duplicate_of`
   (story vs formal section).
- **Gate 2**: counts by section/type + reviewable item listing.

### Phase 3a — Deterministic alignment of ordered sections
Align whole section streams to SGGS by order (monotonic DP / sequence alignment):
- Japji → Ang 1–8; Twelve Months → verify rag (Tukhari); Rahiras, Sohila → their Angs;
  Asa ki War → Ang 462–475 (author markers must agree with SGGS `writer`: M1..M5 etc. and
  slok/pauri numbering); Additional Sloks → Salok Vaaran Te Vadhik (Ang 1410–1426);
  Hymns by Rag → per rag, Mahalla 1 lines in SGGS order.
- Signals: order + rag + writer + verse/stanza count + token similarity.
- Mark spans; gaps stay for Phase 3b.
- **Gate 3a**: coverage % per ordered section + sample alignments.

### Phase 3b — Fuzzy matching for story quotations
1. Cross-reference via duplicate map against already-aligned items (same/near-same
   Macauliffe translation → same SGGS span) = high confidence.
2. Search across SGGS English lines (Khalsa + Manmohan Singh): anchor on rare tokens;
   candidate spans; score token-overlap/TF-IDF, difflib ratio, rag hint, writer/attribution
   agreement, verse numbering, partial-coverage. Vocabulary normalisation for Macauliffe
   English (thee/thou/hath/saith/ye, mammon↔Maya, God/Lord, …) refined iteratively.
3. Outcome per item: matched_full / matched_partial / ambiguous / no-candidate.
- **Gate 3**: confidence distribution + low-confidence/unmatched review.

### Phase 4 — Enrich + iterate
- Attach aligned SGGS spans with parallel `transliteration_dev` + `translation_en`
  (line-aligned; partial spans supported).
- Review lists generated; refinement passes (synonyms, thresholds, neighbour-line checks);
  human decisions from `review/decisions.jsonl` applied last.
- Assertions: no Gurmukhi codepoints, every source has Ang + Rag + Writer + Shabad ID,
  parallel arrays equal length.

### Phase 5 — Other sources for non-SGGS items
Priority: Bhai Gurdas Vaaran (Shabad OS DB) → Janamsakhis (Puratan / Bhai Bala / Meharban
English sources online, best-effort) → Dasam Granth / Kabit (Shabad OS DB) → other
Bhakti-saint corpora (Kabir Bijak, Namdev abhangs, etc.). Record source, ref, confidence;
else `not_located`.

### Phase 6 — Export
Regenerate atomic projections: `output/vol1_enriched.jsonl` (per occurrence),
`vol1_works.jsonl` (deduplicated spans + occurrences), `vol1_annotated.md` (Macauliffe
English inline + source block: Ang/Rag/Mahalla/Shabad ID + Devanagari phonetic + English),
`report.md`.

## Tests / QA gates
- Fixtures: Patti (line 4156), Asa ki War opening (17215), Hymns of Guru Nanak start
  (19931), Sohila `Guru Arjan, Rag Gauri Purbi` (19886), Additional Sloks.
- Each run/verify: Gurmukhi codepoint scan on projections, schema validation, orphan
  footnote check, duplicate-map consistency, parallel-text length check, task table sanity.
- `report.md` metrics: items by section/type, matched %, confidence mix, coverage.

## Defaults / assumptions (flag if you want different)
1. English: Khalsa (primary) + Manmohan Singh (matching signal; can also be included in output).
2. "Devanagari phonetic Hindi" = transliteration of the Gurbani line in Devanagari script
   (phonetic), sanitised of Gurmukhi glyphs (`ੴ` → `ॐ`/`ओंकार`); not a Hindi translation.
3. Annotated edition: keep Macauliffe's English inline, append source block under each item.
4. Introduction quotations from non-Sikh scriptures tagged `external_quote`, not matched.
5. Python stdlib only where practical (sqlite3, difflib, re, unicodedata); optional faster
   fuzzy lib if already installed.
