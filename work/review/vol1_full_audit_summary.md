# The Sikh Religion, Vol. 1 — Full Volume Audit Summary

Updated: 2026-12-21T18:37:07Z · Total items: **5789** · Decisions logged in `work/review/decisions.jsonl`: **833**.

## Volume-wide Status (Zero Ambiguous!)

| Section | Items | `matched_full` | `matched_partial` | `matched_duplicate` | `other_source` | `external_quote` | `ambiguous` | `not_located` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `intro` | 272 | 34 | 0 | 0 | 4 | 31 | **0** | 203 |
| `life` | 2167 | 1375 | 30 | 56 | 361 | 12 | **0** | 333 |
| `japji` | 409 | 400 | 0 | 1 | 2 | 0 | **0** | 6 |
| `asa_ki_war` | 505 | 494 | 1 | 0 | 0 | 0 | **0** | 10 |
| `rahiras` | 126 | 120 | 1 | 1 | 0 | 0 | **0** | 4 |
| `sohila` | 42 | 42 | 0 | 0 | 0 | 0 | **0** | 0 |
| `hymns_by_rag` | 2201 | 1612 | 377 | 1 | 0 | 0 | **0** | 211 |
| `additional_sloks` | 67 | 54 | 0 | 0 | 0 | 0 | **0** | 13 |
| **TOTAL** | **5789** | **4131** | **409** | **59** | **367** | **43** | **0** | **780** |

## Key Highlights
- **Zero `ambiguous` items** across all 57 chapters (`intro`, `life`, `japji`, `asa_ki_war`, `rahiras`, `sohila`, `hymns_by_rag`, `additional_sloks`).
- **`intro`:** Separated classical, Biblical, and English literary quotes (Aeschylus, Virgil, Jeremiah, St. Paul, Spinoza, Metastasio, Cowley, Pope, Coleridge, Tennyson, Wordsworth, Milton) into `external_quote` with reader UI badges; restored the garbled Greek Aeschylus quote from Wikisource.
- **`japji`:** Upgraded all 32 rhymed/prose Pauri 3/5/17/19/21/27/36/37 lines to exact M1 SGGS `line_id`s; attributed `japji.main.0071–0072` to *Dasam Granth — Chandi di Var, Pauri 1*.
- **`asa_ki_war`, `rahiras`, `sohila`, `additional_sloks`:** Fixed remaining gaps (`asa 0154/0155/0182/0276/0374`, `rahiras 0065`, `sohila 0042`, `sloks 0032/0051/0064`), cleared `asa 0124` footnote, cleaned OCR headers (`S0DAR2`, `so PURlfKH 1`).
- **`hymns_by_rag`:** Upgraded 11 exact M1 lines (across Siree Raag, Gauree, Aasaa, Vadhans, Dhanaasree, Bilaaval, Saarang, Prabhaatee), moved 8 strong M1 parallels to `matched_partial`, cleared 9 headings/footnotes and 42 unaligned items from `ambiguous` to `not_located`.
- **OCR & Glossary:** `work/review/ocr_fixes_life.json` (441 rules) + `work/review/ocr_fixes_vol1_other.json` (122 rules). Glossary total: **7,442** words.
- **Zero Gurmukhi** verified across `output/`, `work/review/`, `site_data/`, `index.html`, `styles.css`, `app.js`.
