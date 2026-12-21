# Life of Guru Nanak — Missing Sources Audit (Complete M1-Focused Pass)

Scope: **Chapters 1–17 of *Life of Guru Nanak* only** (`life` section, 2,167 items).
Total verified human decisions recorded in `work/review/decisions.jsonl`: **608**.

## Progression (`life` section)

| Status | Initial | Pass 1 (`a8e9d3d`) | Phases 0–6 (`fddb36f`) | M1 (`0fc8445`) | M5 Cleanup (`92e146d`) | Bottom/Gap Pass | Total Delta |
|---|---:|---:|---:|---:|---:|---:|---:|
| `matched_full` | 1,307 | 1,334 | 1,339 | 1,355 | 1,350 | **1362** | **+55** |
| `matched_partial` | 321 | 316 | 211 | 57 | 57 | **54** | **-267** |
| `matched_duplicate` | 56 | 56 | 56 | 56 | 56 | **56** | 0 |
| `other_source` | 0 | 77 | 226 | 356 | 361 | **353** | **+353** |
| `external_quote` | 0 | 12 | 12 | 12 | 12 | **12** | **+12** |
| `ambiguous` | 169 | 84 | 0 | 0 | 0 | **0** | **−169 (100% resolved)** |
| `not_located` | 314 | 288 | 323 | 331 | 331 | **330** | **+16** |

## Later-Guru & Bhagat Verification

- **`matched_full` non-M1:** **0 later Sikh Gurus [M2/M3/M4/M5/M9]**; only verified Bhagat citations remain (`Sheikh Farid Ji`: 15, `Bhagat Kabir Ji`: 10).
- **`matched_partial` non-M1:** **54** total (`50` Guru Nanak M1 + **0 later Sikh Gurus [M2/M3/M4/M5/M9]** + `4` Bhagat parallels: {'Sheikh Farid Ji': 2, 'Bhagat Ravidas Ji': 1, 'Bhagat Kabir Ji': 1}).
- Bottom-collection cross-check + sandwiched-gap pass recovered **12 canonical Guru Nanak (M1) items** (`ch02.0081`, `ch02.0125`, `ch02.0126`, `ch03.0085`, `ch04.0114`, `ch04.0116`, `ch05.0155`, `ch07.0027`, `ch11.0089`, `ch12.0098`, `ch13.0011`, `ch16.0048`) — 8 from `other_source`, 3 from `matched_partial`, 1 from `not_located` — with 2 merged trailing prose/footnote blocks split cleanly in `site_data` and 8 new glossary words added (`7,406` total).
- Display/OCR rule list: `work/review/ocr_fixes_life.json` (**322** rules total, incl. `ch02.0081` `chou`→`thou` and `ch11.0089` leading `. * `).

## `other_source` Breakdown (Manuscript Lineages)

| Source / Manuscript Lineage | Items |
|---|---:|
| Janamsakhi (Puratan / B40) | 110 |
| Janamsakhi (Puratan / Mani Singh) | 83 |
| Janamsakhi (Mani Singh / Bala) | 56 |
| Janamsakhi (B40 / Mani Singh) | 44 |
| Janamsakhi (Puratan / Bala) | 23 |
| Janamsakhi (Makkay di Gosht) | 18 |
| Vaaran Bhai Gurdas Ji | 12 |
| Janamsakhi / Pransangali tradition | 7 |

See `work/review/janamsakhi_character_sources.md` for character-level citations across *Puratan*, *B40*, *Mani Singh*, *Bala*, *Miharban*, *Makkay di Gosht*, Bhai Gurdas Ji, McLeod, Harbans Singh, J.S. Grewal, Kirpal Singh, Gopal Singh, and `dg-code-source/mystic-poetry`.
