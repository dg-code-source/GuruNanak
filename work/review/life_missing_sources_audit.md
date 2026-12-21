# Life of Guru Nanak — Missing Sources Audit (Applied)

Applied via `work/review/decisions.jsonl` (118 verified human decisions) and reflected in
`output/vol1_enriched.jsonl`, `output/decided.jsonl`, `output/report.md`, and `site_data/`.

Scope: **Chapters 1–17 of *Life of Guru Nanak* only** (Front Matter, Introduction, and post-Life sections excluded).

## Before vs. After (`life` section, 2,167 items)

| Status | Before | After | Delta |
|---|---:|---:|---:|
| `matched_full` | 1,307 | 1,334 | +27 |
| `matched_partial` | 321 | 316 | −5 |
| `matched_duplicate` | 56 | 56 | 0 |
| `other_source` | 0 | 77 | +77 |
| `external_quote` | 0 | 12 | +12 |
| `ambiguous` | 169 | 84 | −85 |
| `not_located` | 314 | 288 | −26 |

## Summary of Applied Decisions (118 total)

- **27 verified SGGS `matched_full` additions** (verified line-by-line against `output/sggs_lines.jsonl`):
  - `ch01.0081` → `A0016-016`, `A0016-017` (Siree Raag, Ang 16)
  - `ch02.0079–0080` → `A0595-023`, `A0595-024` (Raag Sorath, Ang 595)
  - `ch02.0150` → `A1256-034` (Raag Malaar, Ang 1256)
  - `ch02.0172` → `A1257-006` (Raag Malaar, Ang 1257)
  - `ch03.0042` → `A0001-004` (Japji opening slok, Ang 1)
  - `ch03.0083–0084` → `A0141-003`, `A0141-004` (Raag Maajh Ki Vaar, Ang 141)
  - `ch05.0043` → `A1171-005` (Raag Basant, Ang 1171)
  - `ch06.0105` → `A0014-009`, `A0014-010` (Siree Raag, Ang 14)
  - `ch06.0121` → `A1254-003` (Raag Malaar, Ang 1254)
  - `ch06.0140` → `A0013-011`, `A0013-013` (Sohila Aartee, Ang 13)
  - `ch07.0049` → `A0762-033` (Raag Soohee, Ang 762)
  - `ch07.0077` → `A1110-020` (Raag Tukhaari, Ang 1110)
  - `ch08.0034–0035` → `A0017-002`, `A0016-028` (Siree Raag, Angs 16–17)
  - `ch09.0016` → `A0594-011` (Raag Vadhans, Ang 594)
  - `ch09.0028` → `A1384-032` (Salok Fareed Jee 127, Ang 1384)
  - `ch12.0013` → `A1329-006` (Raag Prabhaatee, Ang 1329)
  - `ch12.0066`, `ch12.0068` → `A1279-021`, `A1279-024` (Raag Malaar Ki Vaar, Ang 1279)
  - `ch14.0023` → `A1035-024` (Raag Maaroo Solhe, Ang 1035)
  - `ch14.0109–0110` → `A0938-021`, `A0938-022` (Siddh Gosht, Ang 938)
  - `ch16.0018`, `ch16.0020` → `A0001-001`, `A0001-004` (Mool Mantar & Japji slok, Ang 1)
  - `ch17.0041` → `A0008-033` (Japji concluding slok ref, Ang 8)
- **77 `other_source` classifications:**
  - `ch17.0043–0054` (12 items): **Bhai Gurdas Ji, *Vaaran*, Vaar 1** (incl. Pauri 27 at `0052–0053`)
  - `ch01.0103–0150` (15 items): **Janamsakhi tradition** — Persian alphabet acrostic (*Si-harfi*)
  - `ch04.0068–0095` (13 items): **Janamsakhi tradition** — Panipat Shaikh Sharaf dialogue
  - `ch10.0005–0091` (36 items): **Janamsakhi tradition** — Mian Mitha dialogue
  - `ch15.0046` (1 item): Verse attributed to **Bhagat Kabir** in Macauliffe Ch. XV Mecca account
- **12 `external_quote` classifications** (European literary/scholarly footnotes, incl. 5 false SGGS `matched_partial` matches cleared):
  - `ch06.0015`: Horace, *Ars Poetica*, ll. 304–305
  - `ch09.0155–0160`: John Milton, *Samson Agonistes* (1671), Chorus
  - `ch12.0003`, `ch12.0012`: Barthélemy d'Herbelot, *Bibliothèque orientale* (1697), art. *Khedher*
  - `ch15.0030–0032`: Pietro Metastasio, *La Betulia liberata*, Part II (Ozia's aria)
- **2 OCR artifact exclusions** (`not_located`, high confidence): `ch02.0090`, `ch06.0141`.

## Remaining Unresolved Items (`life`)

Remaining `not_located` (288) and `ambiguous` (84) items consist primarily of 150 editorial headings,
Macauliffe biographical narrative prose paragraphs, and a small number of paraphrased/variant lines
(e.g., `ch02.0129–0132`, `ch03.0099–0108`, `ch05.0151–0155`, `ch07.0125` *Jugawali* [lost], `ch13.0047–0114`).
