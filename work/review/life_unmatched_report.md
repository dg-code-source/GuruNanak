# Life of Guru Nanak — Unmatched & Excluded Items Report (Post-Resolution)

Scope: **Chapters 1–17 of *Life of Guru Nanak* only** (after executing Phases 0–6 of `work/review/life_resolution_plan.md`).
Generated from `output/vol1_enriched.jsonl` — **0 Gurmukhi**.

## Summary (`life` section, 2,167 items)

- **Located in SGGS:** **1606** (`matched_full`: 1339, `matched_partial`: 211, `matched_duplicate`: 56)
- **Located in other sources (`other_source`):** **226** (Bhai Gurdas Ji Vaar 1 with exact Pauris, Janamsakhi extra-canonical blocks, Kabir Mecca quote)
- **Non-Sikh external quotes (`external_quote`):** **12** (Horace, Milton ×6, d'Herbelot ×2, Metastasio ×3)
- **Ambiguous remaining:** **0** (**0!**)
- **`not_located` total:** **323**
  - Confirmed narrative prose / editorial lead-ins / lost texts: **170**
  - Editorial headings (`p3b:heading_excluded` + `ch10.0083` title): **151**
  - OCR artifact exclusions (`ch02.0090`, `ch06.0141`): **2**

## Chapter-by-Chapter Breakdown

| Chapter | Total | Matched (SGGS) | Other Src | Ext Quote | Ambiguous | Prose / Lost | Headings | OCR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `ch01` | 156 | 89 | 50 | 0 | 0 | 13 | 4 | 0 |
| `ch02` | 180 | 150 | 4 | 0 | 0 | 10 | 15 | 1 |
| `ch03` | 122 | 87 | 7 | 0 | 0 | 18 | 10 | 0 |
| `ch04` | 126 | 78 | 25 | 0 | 0 | 15 | 8 | 0 |
| `ch05` | 155 | 115 | 9 | 0 | 0 | 18 | 13 | 0 |
| `ch06` | 148 | 126 | 3 | 1 | 0 | 6 | 11 | 1 |
| `ch07` | 137 | 109 | 7 | 0 | 0 | 8 | 13 | 0 |
| `ch08` | 78 | 65 | 0 | 0 | 0 | 4 | 9 | 0 |
| `ch09` | 274 | 230 | 3 | 6 | 0 | 14 | 21 | 0 |
| `ch10` | 102 | 6 | 88 | 0 | 0 | 1 | 7 | 0 |
| `ch11` | 156 | 135 | 0 | 0 | 0 | 15 | 6 | 0 |
| `ch12` | 99 | 86 | 0 | 2 | 0 | 5 | 6 | 0 |
| `ch13` | 120 | 91 | 9 | 0 | 0 | 8 | 12 | 0 |
| `ch14` | 122 | 112 | 1 | 0 | 0 | 4 | 5 | 0 |
| `ch15` | 89 | 54 | 8 | 3 | 0 | 19 | 5 | 0 |
| `ch16` | 49 | 39 | 0 | 0 | 0 | 6 | 4 | 0 |
| `ch17` | 54 | 34 | 12 | 0 | 0 | 6 | 2 | 0 |

## Notes

- **Zero `ambiguous` items remain** across Chapters 1–17 of *Life of Guru Nanak*.
- Every `not_located` item is accounted for as confirmed narrative prose, editorial heading, lost text (*Jugawali* at `ch07.0125`), or OCR artifact (`ch02.0090`, `ch06.0141`).
- Full decision log lives in `work/review/decisions.jsonl` (`446` verified overrides) and `work/review/life_missing_sources_audit.md`.
- Downstream sync note: `site_data/ch/*.json`, `site_data/chapters.json`, `site_data/search.json`, `site_data/glossary.json`, `output/vol1_enriched.jsonl`, `output/decided.jsonl`, and `output/report.md` are all in sync (`719` hymns, `4,093` sure items, `7,389` glossary words). Manmohan Singh English (`mm`) on the 35 overridden blocks and `output/vol1_v1/` / `vol1_annotated.md` / `vol1_works.jsonl` can be regenerated locally once `data/sggs/shabados.sqlite` and `work/state.db` are available (`python pipeline/run.py --phase 4 && python pipeline/p6_export.py && python pipeline/export_site.py`).
