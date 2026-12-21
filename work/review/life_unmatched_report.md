# Life of Guru Nanak — Unmatched & Excluded Items Report (Post-Resolution)

Scope: **Chapters 1–17 of *Life of Guru Nanak* only** (after Phases 0–6, M1/Janamsakhi pass, OCR cleanup, M5 cleanup, and bottom-collection/gap recovery pass).
Generated from `output/vol1_enriched.jsonl` — **0 Gurmukhi**.

## Summary (`life` section, 2,167 items)

- **Located in SGGS:** **1472** (`matched_full`: 1362, `matched_partial`: 54, `matched_duplicate`: 56)
- **Located in other sources (`other_source`):** **353** (Janamsakhi manuscript lineages & Vaaran Bhai Gurdas Ji)
- **Non-Sikh external quotes (`external_quote`):** **12** (Horace, Milton x6, d'Herbelot x2, Metastasio x3)
- **Ambiguous remaining:** **0** (**0!**)
- **Later Sikh Guru (M2/M3/M4/M5/M9) false links remaining:** **0 `matched_full`, 0 `matched_partial`**
- **`not_located` total:** **330**
  - Confirmed narrative prose / editorial lead-ins / lost texts: **177**
  - Editorial headings (`p3b:heading_excluded` + `ch10.0083` title): **151**
  - OCR artifact exclusions (`ch02.0090` printer garbage verified no missing verse via Wikisource; `ch06.0141` split *papiha* footnote cleaned to `"plaintive strains are"`): **2**

## Chapter-by-Chapter Breakdown

| Chapter | Total | Matched (SGGS) | Other Src | Ext Quote | Ambiguous | Prose / Lost | Headings | OCR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `ch01` | 156 | 84 | 55 | 0 | 0 | 13 | 4 | 0 |
| `ch02` | 180 | 145 | 9 | 0 | 0 | 10 | 15 | 1 |
| `ch03` | 122 | 77 | 16 | 0 | 0 | 19 | 10 | 0 |
| `ch04` | 126 | 69 | 34 | 0 | 0 | 15 | 8 | 0 |
| `ch05` | 155 | 111 | 13 | 0 | 0 | 18 | 13 | 0 |
| `ch06` | 148 | 121 | 8 | 1 | 0 | 6 | 11 | 1 |
| `ch07` | 137 | 101 | 15 | 0 | 0 | 8 | 13 | 0 |
| `ch08` | 78 | 61 | 3 | 0 | 0 | 5 | 9 | 0 |
| `ch09` | 274 | 204 | 29 | 6 | 0 | 14 | 21 | 0 |
| `ch10` | 102 | 6 | 88 | 0 | 0 | 1 | 7 | 0 |
| `ch11` | 156 | 134 | 0 | 0 | 0 | 16 | 6 | 0 |
| `ch12` | 99 | 85 | 0 | 2 | 0 | 6 | 6 | 0 |
| `ch13` | 120 | 48 | 51 | 0 | 0 | 9 | 12 | 0 |
| `ch14` | 122 | 110 | 1 | 0 | 0 | 6 | 5 | 0 |
| `ch15` | 89 | 44 | 18 | 3 | 0 | 19 | 5 | 0 |
| `ch16` | 49 | 38 | 1 | 0 | 0 | 6 | 4 | 0 |
| `ch17` | 54 | 34 | 12 | 0 | 0 | 6 | 2 | 0 |

## Notes

- **Zero `ambiguous` items** and **zero later-Guru (M2/M3/M4/M5/M9) SGGS matches** remain across Chapters 1–17 of *Life of Guru Nanak*.
- Every `not_located` item is accounted for as confirmed narrative prose, editorial heading, lost text (*Jugawali* at `ch07.0125`), or OCR artifact (`ch02.0090`, `ch06.0141`).
- Full decision log lives in `work/review/decisions.jsonl` (`608` verified overrides) and `work/review/life_missing_sources_audit.md`.
- Downstream sync note: `site_data/ch/*.json`, `site_data/chapters.json`, `site_data/search.json`, `site_data/glossary.json`, `output/vol1_enriched.jsonl`, `output/decided.jsonl`, and `output/report.md` are all in sync (`743` hymns, `4,116` sure items, `7,406` glossary words). Manmohan Singh English (`mm`) on overridden SGGS blocks (where not copied from bottom collections) and `output/vol1_v1/` / `vol1_annotated.md` / `vol1_works.jsonl` require local gitignored `data/sggs/shabados.sqlite` and `work/state.db` (`python pipeline/run.py --phase 4 && python pipeline/p6_export.py && python pipeline/export_site.py`).
