# AGENTS.md — Sikh Religion Vol. 1 → SGGS linking pipeline

Operating rules and handoff notes for any agent/session working in `C:\my-code\sikh`.
**Read `PLAN.md` first.** If anything here conflicts with the user's latest instruction,
the user wins.

## What this project is
We are converting the OCR plain text of Macauliffe's *The Sikh Religion*, Vol. 1
(`2015.45269.The-Sikh-Religion--Vol1_djvu.txt`, downloaded already; **never modify it**)
into a structured dataset linking every hymn/quotation/utterance to the Guru Granth Sahib
original with:
- SGGS **Ang + Rag + Mahalla/author + Shabad ID**
- parallel text: **phonetic Devanagari transliteration + English translation**
- **NO Gurmukhi** anywhere in outputs (hard requirement)
- non-SGGS items searched in other sources; exhaustive best-effort matching with
  status + confidence

## Hard rules
1. **Never modify** `2015.45269.The-Sikh-Religion--Vol1_djvu.txt` or any file under `data\sggs\raw\`.
2. **No Gurmukhi in outputs**: no codepoints U+0A00–U+0A7F (and no U+0A66–U+0A6F digits)
   in `output\*` or review projections. In particular GurbaniNow's
   `transliteration.devanagari.text` contains `ੴ` (U+0A74) — sanitize (`ੴ` → `ॐ`/`ओंकार`).
   Run the scan in `status.py --verify` before declaring anything done.
3. **Source of truth = `work\state.db`** (SQLite, WAL). JSONL/JSON/MD files under `output\`
   and `work\review\` are **projections** regenerated from state — never hand-edit them,
   edit state/pipeline and regenerate. Human review goes through `work\review\decisions.jsonl`.
4. **Atomic writes only**: files via `tmp` + `os.replace`; DB via SQLite transactions.
   One unit of work = one transaction that also marks its task `done`.
5. **Do not delete `work\state.db`, `work\tasks`, or raw caches** to "start over".
   Use `--reset-failed`, `--reset-unit KEY`, or `--reset-phase N` (explicitly, only when asked).
6. **Pause/resume safe**: `python pipeline\run.py` continues remaining work. Ctrl-C is a
   normal pause. Never leave work only in chat memory — if it matters, it goes in the state DB.
7. Shell is **Windows PowerShell** (`curl.exe`, not `curl`; quote paths with spaces). Python
   is `python` (3.14). No `sqlite3` CLI — use Python's `sqlite3` module.
8. Keep `PLAN.md` in sync if design changes; record open decisions there.

## Layout
```
PLAN.md                      full plan, data model, phases, gates, defaults
AGENTS.md                    this file
2015.45269..._djvu.txt       original OCR text (read-only)
pipeline\common.py           paths, atomic write, sqlite helpers, lock, logging
pipeline\run.py              task runner: resume, --phase, --stop-after, --only-unit, --until-gate, --verify
pipeline\status.py           progress summary + integrity checks
pipeline\p0..p6_*.py         phase handlers (register tasks; run units)
data\sggs\raw\ang_NNNN.json  cached GurbaniNow API responses (atomic)
data\sggs\shabados.sqlite    offline Shabad OS DB (158 MB)
work\state.db                durable state (tasks + all tables)
work\manifest.json           derived summary: schema_version, phase status, counts
work\logs\                    run logs
work\review\decisions.jsonl  human decisions (append-only)
output\                       projections: sggs_lines.jsonl, sggs_shabads.jsonl, book.jsonl,
                              logical.jsonl, items.jsonl, candidates.jsonl, decided.jsonl,
                              vol1_enriched.jsonl, vol1_works.jsonl, vol1_annotated.md, report.md
tests\fixtures\               known-fixture checks
```

## Session start / resume checklist
1. `Get-ChildItem` + read `PLAN.md` (and skim this file's Gotchas).
2. `python pipeline\status.py` — see per-phase task counts (`pending/in_progress/done/failed`),
   gate status, integrity warnings. (If `state.db` doesn't exist yet, Phase 0 hasn't started.)
3. Continue with `python pipeline\run.py --phase N` (or no args for all remaining work).
   Add `--stop-after 20` for short runs; `--until-gate N` to stop at a review gate.
4. Review gate projections under `work\review\*.md`; write decisions to
   `work\review\decisions.jsonl` (one JSON object per line: `item_id`, chosen candidate/span,
   decision, note); re-run `python pipeline\run.py --phase N` to apply.
5. On finish: run `python pipeline\status.py --verify`, regenerate projections, update
   `PLAN.md` status/decisions if needed, report to user.

## Task/unit key conventions (actual, implemented)
- Phase 0: `p0:shabados`, `p0:angs:0001-0020` … `p0:angs:1421-1430` (72 batches), `p0:normalize` (74 tasks)
- Phase 1: `p1:structure`, `p1:verify` (2 tasks)
- Phase 2: `p2:extract`, `p2:dedupe`, `p2:verify` (3 tasks)
- Phase 3a (`p3a_align_ordered.py`): `p3a:japji`, `p3a:asa_ki_war`, `p3a:rahiras`,
  `p3a:sohila`, `p3a:additional_sloks`, `p3a:twelve_months`, `p3a:hymns:<chapter>` (26
  detected rag chapters), `p3a:verify` (33 tasks)
- Phase 3b (`p3b_match_story.py` + `shabad_coherence.py`): `p3b:match`, `p3b:coherence`, `p3b:verify` (3 tasks)
- Phase 4 (`p4_review_enrich.py`): `p4:decide`, `p4:verify` (2 tasks)
- Phase 5 (`p5_other_sources.py`): `p5:match`, `p5:verify` (2 tasks)
- Phase 6 (`p6_export.py`): `p6:export:enriched`, `p6:export:works`,
  `p6:export:annotated`, `p6:export:report`, `p6:export:v1`, `p6:export:v1chapters`,
  `p6:verify` (7 tasks)
- Phase 7 (`p7_glossary.py`): `p7:vocab`, `p7:mahan_kosh`, `p7:gloss`, `p7:verify` (4 tasks)
Tasks are created idempotently (`INSERT OR IGNORE`); statuses `pending | in_progress |
done | failed | skipped`. On startup `in_progress` → `pending` (single-writer lock).
Runner executes tasks `ORDER BY phase, rowid`; module dispatch is by unit-key prefix
(`p3a`, `p3b`, `p4`, `p5`, `p6`, `p7`).

## Current pipeline status (as of 2026-12-20)
**All phases 0–7 complete; 130 tasks done; `status.py --verify` PASS.**
Outputs in `output/`: `sggs_lines.jsonl`, `sggs_shabads.jsonl`, `book.jsonl`,
`logical.jsonl`, `sections.json`, `items.jsonl`, `items_stats.json`,
`alignments.jsonl`, `candidates.jsonl`, `other_sources.jsonl`, `decided.jsonl`,
`glossary.jsonl` (7,360 Gurbani words: spoken Devanagari + English + Hindi),
`vol1_enriched.jsonl`, `vol1_works.jsonl`, `vol1_annotated.md`, `vol1_v1.md`,
`vol1_v1/` (57 chapter files + `index.md`), `report.md`. `vol1_v1.md` and
`vol1_v1/` are the V1 reading editions (single-file and chapter-by-chapter):
only `matched_full` and `matched_duplicate` items (4,061) get a full source
block; all other items are silent (Macauliffe text only, no item headings).
Consecutive sure-matched lines from the same shabad are grouped into **687
unified hymn blocks** (all Macauliffe English lines together, followed by merged
phonetic Devanagari, a separate `*Word meanings:*` English + Hindi glossary line
deduplicated by `(dev_spoken, sense_en)` so homographs aren't dropped, Khalsa
translation, and Manmohan Singh translation — no `Source:` metadata lines;
full citations stay in `vol1_annotated.md` and JSONL).
Gate reports in `work/review/`: gate0..gate7 + `review_low_confidence.md`,
`review_unmatched.md`, `review_queue.jsonl`, `decisions.jsonl` (absent/no human
overrides), and `glossary_decisions.jsonl` (24 curated overrides; `word_key`
stored as ASCII `\uXXXX` escapes so `work/review/` keeps zero raw Gurmukhi).
Result: 5,789 items (5,783 matchable + 6 external quotes); 4,836 SGGS-linked
(4,002 full, 775 partial, 59 duplicate-inherited), 660 not_located (incl. 313
`p3b:heading_excluded` + 54 `p4:excluded_noise` pure headings/labels/OCR noise),
287 ambiguous.
Phase 3b includes `p3b:coherence` (`pipeline/shabad_coherence.py`):
- **Narrative shabad coherence (`p3b:coherence`)**: clusters candidate shabads across
  `life` and `intro`, runs Smith-Waterman monotonic DP with full-vocabulary IDF cosine
  (no 2,500-line posting cap), supports 1-to-2 line spans, fills exact sandwiched
  gaps (and bounded exact head/tail lines when `n_lex >= 3`), and resolves overlaps
  greedily (1,234 items across 128 blocks: 124 in `life`, 4 in `intro`; `n_lex==3`
  requires `mean_sim >= 0.38` and `>= 2` distinct item texts).
- **Ordered-section sandwiched gaps (`p3b:order_gap`)**: aligns non-heading gap items
  bounded by `p3a:order_dp` anchors strictly within their local stream slice (124 items).
- **Precision guards (Phase 4)**: excludes pure Macauliffe `: —` headings, rag labels,
  and OCR noise (`p3b:heading_excluded` / `p4:excluded_noise`); gates standalone
  `p3b:fuzzy` promotions to `matched_full` on substantive term overlap, score/margin,
  expected writer, and ordered Ang/raag bounds (reducing `p3b:fuzzy` `matched_full`
  from 241 noisy hits to 13 high-precision hits; downgraded items stay `matched_partial`
  in `vol1_annotated.md` and JSONL).
Phase 5 other-source candidates are deliberately strict (token-overlap + coverage);
no high/medium other-source upgrades were found, so `other_sources.jsonl` holds only
3 weak leads.
Phase 7 (`pipeline/p7_glossary.py`) adds a complete **English + Hindi Gurbani word
glossary** over all **7,360 unique word forms** (28,169 tokens, 0 line mismatches)
in the 4,119 sure-matched SGGS lines of `vol1_v1`. Uses Bhai Kahn Singh Nabha's
*Mahan Kosh* (`data/other/mahan_kosh/{core,en,hi}.json`, CC BY 4.0) as secondary
lookup reference (5,019/7,360 refs) plus contextual glossing across 25 batches
(`work/glossary/prompts/` → `work/glossary/out/`). Internal keys use NFC Gurmukhi
for exact *matra* fidelity; all output tables, `output/glossary.jsonl`, and V1
`*Word meanings:*` lines contain **zero Gurmukhi**. Human overrides go in
`work/review/glossary_decisions.jsonl` (`word_key`, `sense_en`, `sense_hi`, `note`).
Re-run with human decisions in `work/review/decisions.jsonl` then:
`python pipeline\run.py --phase 4 --reset-unit p4:decide --reset-unit p4:verify` and
`python pipeline\run.py --phase 6 --reset-phase 6`.
Re-run glossary after editing `work/glossary/out/*.tsv` or `glossary_decisions.jsonl`:
`python pipeline\run.py --phase 7 --reset-unit p7:gloss --reset-unit p7:verify` and
`python pipeline\run.py --phase 6 --reset-unit p6:export:v1 --reset-unit p6:export:v1chapters --reset-unit p6:verify`.

## Verified gotchas (from inspecting the actual files)
- The user's original `/stream/` URL returns an **HTML viewer page**, not text. The raw text
  came from `https://archive.org/download/in.ernet.dli.2015.45269/2015.45269.The-Sikh-Religion--Vol1_djvu.txt`
  and is the file in this folder (814,649 bytes, 18,092 lines, plain text).
- Book contents at **line 1449**. Sections: Introduction; Life of Guru Nanak Ch. I–XVII
  (starts line 4039 `Chapter I`, runs to ~15609); Japji (heading lines 15613–15617
  `divine services by guru nanak / AND OTHER GURUS / THE JAPJP`); Asa ki War (17215);
  Rahiras (19262 `THE RAHIRAS`); Sohila (19747 `THE SOHILA`); Hymns of Guru Nanak
  (starts **line 19931** `HYMNS OF GURU NANAK`, first rag `Sri Rag` 19933);
  Additional Sloks (line **27705**; note running header wrongly still reads
  `HYMNS OF GURU NANAK 381` on those pages); `END OF VOL` line 27941; printer colophon
  27948–27952.
- **"Twelve Months" (Barah Maha) is NOT a separate post-Life section**: it is quoted in
  extenso inside the Life narrative at pp.138–143, starting line ~12275
  (`It was here the Guru composed his poem on the Twelve Months...`) through ~12656+.
  TOC entry "Twelve Months 138" points there. Treat as an item/group inside Life.
  Phase 3a aligns it via `p3a:twelve_months` (items in `life/ch11`, lines 12279–12700,
  stream = Raag Tukhaari M1 lines; 87/90 aligned).
- **Phase 3a order DP uses a tiny code for traceback moves**: 0=skip item, 1=skip line,
  2+=match span of length code-1. It also has `attach_gaps()` which re-attaches gap items
  to the best local span (allows multiple short paragraphs to share one SGGS line, e.g.
  Chhant compositions). `align()` returns `(spans, S_score_matrix)`.
- **P3a rag streams**: hymns `ki war` chapters use all five Guru writers; other chapters
  use `writer='Guru Nanak Dev Ji'` only. Consecutive chapters of the same rag continue
  the stream cursor after the last line aligned by the previous chapter.
- **Phase 4 decisions**: `matched_partial` >= 0.42, `matched_full` >= 0.55 with 0.06
  margin, `ambiguous` >= 0.30, otherwise `not_located` (source=None for not_located; the
  candidate is still kept in `candidates`). Human overrides from
  `work/review/decisions.jsonl` win over auto decisions.
- **Phase 5 other sources**: uses Shabad OS DB English translations of all sources
  except SGGS (43,410 lines; Rehitname and Uggardanti have no English and are skipped).
  Searches only Life/Introduction items that are unaligned and have best candidate
  score < 0.42. Strict token-overlap filters (`shared >= 3`, IDF token coverage >= 0.45,
  cosine >= 0.40) mean only 3 weak leads pass; `other_sources` schema has a `signals`
  JSON column (added via auto-migration in `common.init_db`). Phase 4 only upgrades
  not_located/ambiguous items whose top other-source candidate is `high` or `medium`.
- Running headers carry section name + page number in various forms: `190 THE SIKH
  RELIGION`, `LIFE OF GURU NANAK 183`, `THE JAPJI 207`, `THE RAHIRAS`, `THE SOHILA`,
  `HYMNS OF GURU NANAK 263`, `ASA KI WAR 247`, OCR-corrupt `MA KI WAR`, `LII^E^OF GURU
  NAN AK 145`; sometimes page number is on its own line above/below the header
  (e.g. 15674 `196` then 15677 `THE SIKH RELIGION`).
- File has **27,956 LF lines, no CR/FF**. Python: split on `'\n'` (NOT `splitlines()`,
  which also splits on exotic breaks and shifts line numbers). File line numbers match
  the `read`/`grep` tools.
- **Footnotes/headers interrupt hymns mid-verse** (lines 4156–4200 Patti case: footnote
  `^ Sri Rag.` / rag list, header `THE SIKH RELIGION`, page `4`). Need logical-stream
  reconstruction, not blind line grouping.
- **Attribution lines inside compositions**: Asa ki War (starts 17215) interleaves
  `Guru Nanak`, `Guru Angad`, `Guru Har Gobind`, `Slok I`, `Pauri n`; Sohila has
  `Guru Arjan, Rag Gauri Purbi` (19886). Treat as metadata, cross-check with SGGS `writer`.
- Rag footnote markers look like `^ Sri Rag.` / `* Suhi.` / `^ Asa.` (many).
- GurbaniNow `transliteration.devanagari.text` includes Gurmukhi `ੴ`; sanitize.
- **Phonetic (spoken) Devanagari**: GurbaniNow's Devanagari transliteration keeps written
  Gurbani word endings (पुरखु, नामु, सति, मूरति), while its Roman transliteration gives the
  spoken form (purakh, naam, sat, moorat). `common.spoken_devanagari()` aligns the two token
  streams (handling `ੴ` = "ik oankaar") and drops word-final `ु`/`ि` when the Roman form
  drops them. Stored in `sggs_lines.transliteration_dev_spoken` by `p0:normalize`; original
  `transliteration_dev` is retained. All exports use the spoken form.
- GurbaniNow English = Sant Singh Khalsa (`translation.english.default`). Shabad OS DB adds
  Manmohan Singh English + Bhai Gurdas Vaaran, Dasam Granth, Kabit for Phase 5.
- Shabad OS DB download: GitHub release `4.8.7` →
  `https://github.com/shabados/database/releases/download/4.8.7/database.sqlite` (158 MB).
- Python 3.14, Node 24, git 2.53. `sqlite3` CLI absent.

## Open defaults (from PLAN.md; confirm if user objects)
1. English: Khalsa primary + Manmohan Singh as matching signal.
2. Devanagari = phonetic transliteration of Gurbani line (sanitized), not Hindi translation.
3. Annotated edition: Macauliffe English inline + source block under each item.
4. Intro quotes from non-Sikh scriptures = `external_quote`, excluded from SGGS matching.
5. Optional: `git init` + commit at gates (ask user or do in Phase 0 if they agree).
