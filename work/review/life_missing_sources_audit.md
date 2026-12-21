# Life of Guru Nanak — Missing Sources Audit (Complete M1-Focused Pass)

Scope: **Chapters 1–17 of *Life of Guru Nanak* only** (`life` section, 2,167 items).
Total verified human decisions recorded in `work/review/decisions.jsonl`: **605**.

## Progression (`life` section)

| Status | Initial | Pass 1 (`a8e9d3d`) | Phases 0–6 (`fddb36f`) | M1 + Janamsakhi (`0fc8445`) | M5 Cleanup | Total Delta |
|---|---:|---:|---:|---:|---:|---:|
| `matched_full` | 1,307 | 1,334 | 1,339 | 1,355 | **1350** | **+43** |
| `matched_partial` | 321 | 316 | 211 | 57 | **57** | **-264** |
| `matched_duplicate` | 56 | 56 | 56 | 56 | **56** | 0 |
| `other_source` | 0 | 77 | 226 | 356 | **361** | **+361** |
| `external_quote` | 0 | 12 | 12 | 12 | **12** | **+12** |
| `ambiguous` | 169 | 84 | 0 | 0 | **0** | **−169 (100% resolved)** |
| `not_located` | 314 | 288 | 323 | 331 | **331** | **+17** |

## Later-Guru & Bhagat Verification

- **`matched_full` non-M1:** **0 later Sikh Gurus [M2/M3/M4/M5/M9]**; only verified Bhagat citations remain (`Sheikh Farid Ji`: 15, `Bhagat Kabir Ji`: 10).
  - Reclassified the final 5 false `p3b:coherence` M5 matches in `ch09` (`0161`, `0163`, `0169` Ang 410 `WJM`; `0271`, `0272` Ang 44 `KEC`) to `Janamsakhi (Puratan / Mani Singh)` and stripped the merged `"Milton, Samson Agonistes."` footnote prefix from `ch09.0161`.
- **`matched_partial` non-M1:** **57** total (`53` Guru Nanak M1 + **0 later Sikh Gurus [M2/M3/M4/M5/M9]** + `4` Bhagat parallels: {'Sheikh Farid Ji': 2, 'Bhagat Ravidas Ji': 1, 'Bhagat Kabir Ji': 1}).
- Minor Farid OCR fixes recorded in `work/review/ocr_fixes_life.json` (`ch07.0018`, `ch09.0013`, `ch09.0026`, plus `ch09.0161` footnote prefix; 320 rules total).

## `other_source` Breakdown (Manuscript Lineages)

| Source / Manuscript Lineage | Items |
|---|---:|
| Janamsakhi (Puratan / B40) | 111 |
| Janamsakhi (Puratan / Mani Singh) | 86 |
| Janamsakhi (Mani Singh / Bala) | 56 |
| Janamsakhi (B40 / Mani Singh) | 44 |
| Janamsakhi (Puratan / Bala) | 26 |
| Janamsakhi (Makkay di Gosht) | 18 |
| Vaaran Bhai Gurdas Ji | 12 |
| Janamsakhi / Pransangali tradition | 8 |

See `work/review/janamsakhi_character_sources.md` for character-level citations across *Puratan*, *B40*, *Mani Singh*, *Bala*, *Miharban*, *Makkay di Gosht*, Bhai Gurdas Ji, McLeod, Harbans Singh, J.S. Grewal, Kirpal Singh, Gopal Singh, and `dg-code-source/mystic-poetry`.
