# Life of Guru Nanak — Missing Sources Audit (Complete M1-Focused Pass)

Scope: **Chapters 1–17 of *Life of Guru Nanak* only** (`life` section, 2,167 items).
Total verified human decisions recorded in `work/review/decisions.jsonl`: **632**.

## Progression (`life` section)

| Status | Initial | Phases 0–6 (`fddb36f`) | M1 (`0fc8445`) | M5 (`92e146d`) | Bottom/Gap (`e2a6ac3`) | Partial Audit | Total Delta |
|---|---:|---:|---:|---:|---:|---:|---:|
| `matched_full` | 1,307 | 1,339 | 1,355 | 1,350 | 1,362 | **1375** | **+68** |
| `matched_partial` | 321 | 211 | 57 | 57 | 54 | **30** | **-291** |
| `matched_duplicate` | 56 | 56 | 56 | 56 | 56 | **56** | 0 |
| `other_source` | 0 | 226 | 356 | 361 | 353 | **361** | **+361** |
| `external_quote` | 0 | 12 | 12 | 12 | 12 | **12** | **+12** |
| `ambiguous` | 169 | 0 | 0 | 0 | 0 | **0** | **−169 (100% resolved)** |
| `not_located` | 314 | 323 | 331 | 331 | 330 | **333** | **+19** |

## Final Verification

- **`matched_full` non-M1:** **0 later Sikh Gurus [M2/M3/M4/M5/M9]**; only verified Bhagat citations (`Sheikh Farid Ji`: 18, `Bhagat Kabir Ji`: 10).
- **`matched_partial` non-M1:** **30** total (`28` Guru Nanak M1 + **0 later Sikh Gurus [M2/M3/M4/M5/M9]** + `2` Bhagat parallels: {'Bhagat Ravidas Ji': 1, 'Bhagat Kabir Ji': 1}).
- Reader UI now renders subtle badges for `other_source`, `external_quote`, and split footnote blocks (`ch06.0140`, `ch07.0077`, `ch11.0149`).
- Glossary: **7419** words (`+13` this pass). **Note:** Converting the 65 `dev_spoken` entries in `work/review/glossary_decisions.jsonl` to Gurmukhi `word_key`s requires gitignored `data/sggs/raw/ang_*.json` (not present in this clone).
- Manmohan Singh English (`mm`): backfilled **+2** exact single-line blocks from repo data; remaining empty `mm` fields require local gitignored `data/sggs/shabados.sqlite`.
- Display/OCR rules: `work/review/ocr_fixes_life.json` (**441** rules total).

## `other_source` Breakdown (Manuscript Lineages)

| Source / Manuscript Lineage | Items |
|---|---:|
| Janamsakhi (Puratan / B40) | 111 |
| Janamsakhi (Puratan / Mani Singh) | 88 |
| Janamsakhi (Mani Singh / Bala) | 56 |
| Janamsakhi (B40 / Mani Singh) | 44 |
| Janamsakhi (Puratan / Bala) | 25 |
| Janamsakhi (Makkay di Gosht) | 18 |
| Vaaran Bhai Gurdas Ji | 12 |
| Janamsakhi / Pransangali tradition | 7 |
