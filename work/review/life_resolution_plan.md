# Life of Guru Nanak — Structured Missing-Sources Resolution Plan (Updated)

Scope: **Chapters 1–17 of *Life of Guru Nanak* only** (`life` section, 2,167 items; Front Matter, Introduction, and post-Life sections excluded).

Baseline: commit `4cacb34` (`1,334` `matched_full`, `316` `matched_partial`, `56` `matched_duplicate`, `77` `other_source`, `12` `external_quote`, `84` `ambiguous`, `288` `not_located` [`150` `p3b:heading_excluded`, `2` OCR exclusions, `136` non-heading]).

---

## Gaps Identified During Plan Audit

1. **Disjoint bucket partition required:** Naive length/opener heuristics swallowed **32 of the 84 `ambiguous` items** (including real verses such as `ch03.0022`, `ch03.0099`, `ch03.0108`, `ch06.0115–0116`, `ch07.0004/0008`, `ch09.0019`, and `ch15.0035`). All `ambiguous` items must be adjudicated independently of `not_located` prose filtering.
2. **False SGGS matches remaining inside `matched_partial` / `matched_full` (104 items):**
   - `ch01.0103–0151` (*Persian acrostic*): **32 `matched_partial` + 2 `matched_full`** (`ch01.0138` `GAF.`, `ch01.0144` `NUN.`)
   - `ch04.0068–0095` (*Shaikh Sharaf Panipat*): **12 `matched_partial`**
   - `ch10.0005–0101` (*Mian Mitha*): **52 `matched_partial` + 6 `matched_full`** — **preserve** genuine canonical SGGS quotes (`ch10.0008–0012`, `Ang 25–26`, shabad `63C`), verify `ch10.0051`.
3. **Stale downstream projections:**
   - `site_data/search.json` still lists **`687` hymns** instead of **`714`** (27 newly added hymns are currently unsearchable on the live reader).
   - `output/vol1_v1/` (58 files), `output/vol1_v1.md`, `output/vol1_annotated.md`, `output/vol1_works.jsonl`, `work/review/review_unmatched.md`, and `work/review/review_low_confidence.md` are out of sync with `a8e9d3d`.
   - `output/report.md` retains the pre-existing Fixture Check failure (`vol1_v1 chapter files have 695 source blocks, expected 687`) and stale `## Other sources` table.
4. **Glossary & Manmohan Singh parity on newly added SGGS blocks:**
   - **24 unique unglossed Gurbani word forms** (excluding Devanagari dandas/digits `॥` / `०–९`, e.g., `हाण`, `भांडसाल`, `फिरंदै`, `हामा`, `बसोले`, `गोडहु`, `हसणा`).
   - `mm` (Manmohan Singh English) is blank on the 27 newly added blocks because `data/sggs/shabados.sqlite` is excluded from git (requires local backfill or explicit note).
5. **Misclassified `p3b:heading_excluded` items (106 of 150):** 106 items exceed 90 characters (150–1,353 chars) and are actually narrative prose or editorial lead-ins (e.g., `ch01.0076`, `ch01.0088`, `ch02.0001`, `ch03.0001`), not headings.
6. **Mixed prose + verse inside `other_source` entries:** `ch04.0095`, `ch10.0005`, and `ch17.0043–0054` merge commentary/narrative with verses and need exact Bhai Gurdas Vaar 1 Pauri numbers.
7. **OCR corruption blocking fuzzy matches:** Common OCR artifacts (`aL.oad`, `dej)art`, `ai\d`, `1hem`, `fhe`, `saitl`, `sad -He`, `seif-existent`, `schopls`) require **in-memory normalization** before re-matching (never modifying read-only `2015.45269.The-Sikh-Religion--Vol1_djvu.txt`).
8. **Reader UI visibility:** `app.js` / `export_site.py` only distinguish `t:"h"` (SGGS hymn) and `t:"p"` (plain prose), leaving `other_source` (77+) and `external_quote` (12) indistinguishable from Macauliffe prose.

---

## Disjoint Inventory (`life` section)

| Pool | Count | Notes |
|---|---:|---|
| `ambiguous` | **84** | 35 (`cov >= 0.37`) · 26 (`0.33–0.37`) · 23 (`< 0.33`) · 18 have `len > 200` |
| Non-heading, non-OCR `not_located` | **136** | 6 (`len <= 150`) · 43 (`151–400`) · 87 (`> 400`) |
| `p3b:heading_excluded` | **150** | 44 short labels/headings · **106 long (`> 90c`) prose/lead-in items** |
| Janamsakhi `matched_partial` / `matched_full` audit | **104** | `ch01`: 32 MP + 2 MF · `ch04`: 12 MP · `ch10`: 52 MP + 6 MF (*preserve `ch10.0008–0012`*) |
| OCR exclusions (already tagged) | **2** | `ch02.0090`, `ch06.0141` |

---

## 7-Phase Execution Plan

### Phase 0 — Immediate Sync & Integrity Baseline
1. Rebuild `site_data/search.json` (`687` → `714` hymns) so all newly added SGGS verses are searchable on the live site.
2. Verify all entries in `work/review/decisions.jsonl` strictly satisfy `pipeline/p4_review_enrich.py` (`load_human_decisions()`).

- **Gate 0:** `site_data/search.json` count matches `site_data/chapters.json` (`stats.hymns`).

### Phase 1 — Clean False SGGS Matches in Janamsakhi Blocks (104 items)
1. Audit every `matched_partial` and `matched_full` in:
   - `ch01.0103–0151` (32 MP + 2 MF — verify `GAF.`, `NUN.`, `SE.`, `ALIF.`)
   - `ch04.0068–0095` (12 MP — Shaikh Sharaf Panipat dialogue)
   - `ch10.0005–0101` (52 MP + 6 MF — **explicitly preserve** genuine canonical SGGS lines `ch10.0008–0012`, Ang 25–26, `63C`; verify `ch10.0051`)
2. Reclassify confirmed false SGGS hits to `other_source` (`Janamsakhi tradition (extra-canonical)`), clearing bogus `source`/`parallel` arrays and rebuilding affected `site_data/ch/*.json` blocks.

- **Gate 1:** Zero Persian-acrostic / Shaikh Sharaf / Mian Mitha false SGGS links remain; all genuine embedded canonical quotes preserved.

### Phase 2 — OCR-Normalized Pass + Disjoint Review of All 84 `ambiguous` Items
1. Process all 84 `ambiguous` items strictly separately from `not_located`.
2. Apply **in-memory** OCR normalization (`aL.oad` → `abroad`, `dej)art` → `depart`, `ai\d` → `and`, `1hem` → `them`, `saitl` → `saith`, etc.).
3. Score each item against `±5` lines of the nearest preceding/following matched shabad in `output/sggs_lines.jsonl`, plus full M1 / Farid / Kabir corpus.
4. Manually verify every candidate before promoting to `matched_full` (exact `line_ids`).
5. Tag genuine non-SGGS verses (`ch03.0099–0108`, `ch05.0151–0155`, `ch13` non-SGGS Jogi verses, `ch15` Mecca variants, `ch02.0129–0132` paraphrase) as `other_source` with specific refs; tag pure narrative (`ch01.0086`, `ch01.0092`, `ch11.0003`, `ch11.0155`, etc.) as `not_located` prose.

- **Gate 2:** Every one of the 84 `ambiguous` items explicitly adjudicated (target: `< 10` genuinely ambiguous remaining).

### Phase 3 — Audit `not_located` (136) + `p3b:heading_excluded` (150) for Hidden Verses
1. Manually inspect all **6 short `not_located` (`<= 150c`)** items (e.g., `ch13.0078`, `ch13.0100`, `ch15.0040`).
2. Scan the **130 longer `not_located`** and **106 long `heading_excluded`** items for embedded quoted verses, `"Saith Nanak"`, `"following hymn"`, or merged footnotes (e.g., `ch03.0057`, `ch05.0155`, `ch07.0125` *Jugawali* [lost text], `ch13.0026` *Pransangali*, `ch15.0033`, `ch15.0054`).
3. Mark confirmed narrative prose/lead-ins cleanly (`not_located`, `confidence: "high"`, note `"Narrative prose / editorial lead-in (not a verse)"`).

- **Gate 3:** Zero hidden canonical couplets left buried inside `not_located` or `heading_excluded`.

### Phase 4 — Tighten `other_source` Citations & Spot-Check Remaining `matched_partial`
1. Assign exact **Bhai Gurdas Ji Vaar 1 Pauri numbers** for `ch17.0043–0054` (replacing the generic `"Pauris 19–28"` range).
2. Spot-check the **remaining ~220 `matched_partial`** items outside the 3 Janamsakhi blocks (prioritizing `cov < 0.44` and `len > 200`, e.g., `ch03.0059`, `ch05.0117`, `ch13.0066`, `ch14.0014`, `ch16.0048`) to catch false positives or clear `matched_full` upgrades.
3. Annotate merged prose+verse items (`ch04.0095`, `ch10.0005`, `ch17.0043`).

- **Gate 4:** Every `other_source` entry cites a specific work + chapter/Pauri/episode.

### Phase 5 — Glossary & Translation Parity
1. Filter Devanagari dandas/digits (`\u0964–\u096f`) cleanly in `is_num_or_punct` during export/patch.
2. Map or gloss the **~24 unglossed Gurbani word forms** across the 27 newly added SGGS blocks via `work/review/glossary_decisions.jsonl` (ASCII-escaped per `AGENTS.md`).
3. Track `mm` (Manmohan Singh English) backfill for the local run once `data/sggs/shabados.sqlite` is available.

- **Gate 5:** Zero genuine unglossed content words left on upgraded SGGS hymn blocks.

### Phase 6 — Full Projection Sync, Optional Reader Badges & Verification
1. Sync all downstream projections consistently:
   - `output/decided.jsonl`, `output/vol1_enriched.jsonl`, `output/report.md` (including `## Other sources`, `external_quote`, and fixture check status)
   - `site_data/ch/*.json`, `site_data/chapters.json`, `site_data/search.json`
   - `work/review/life_unmatched_report.md`, `work/review/life_missing_sources_audit.md`
   - Flag or regenerate `output/vol1_v1/`, `output/vol1_v1.md`, `output/vol1_annotated.md`, `output/vol1_works.jsonl` (locally via `pipeline/p6_export.py` if `work/state.db` is required).
2. *(Optional)* Add subtle reader pill badges in `app.js` / `styles.css` for `other_source` (`Bhai Gurdas Ji`, `Janamsakhi`, `Kabir`) and `external_quote` (`Milton`, `Horace`, `d'Herbelot`, `Metastasio`).
3. Run hard verification:
   - **0 Gurmukhi codepoints** (`U+0A00–U+0A7F`) across `output/`, `work/review/`, `site_data/`, `index.html`, `app.js`, `styles.css`
   - Valid JSON/JSONL across all outputs; all `line_ids` exist in `output/sggs_lines.jsonl`; `parallel` array lengths equal
   - Push to `dg-code-source/GuruNanak` (`main`), confirm GitHub Pages `built`, and verify live `chapters.json` and `search.json` counts match identically.
