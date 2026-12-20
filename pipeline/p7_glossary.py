"""Phase 7 - Gurbani word glossary (English + Hindi) for Vol. 1 V1 edition.

Extracts every unique word token across all sure-matched SGGS lines in
vol1_v1 (using internal Gurmukhi NFC keys for exact matra/homograph fidelity
while outputting ONLY spoken Devanagari + English + Hindi — zero Gurmukhi).

Cross-references Bhai Kahn Singh Nabha's Mahan Kosh (data/other/mahan_kosh/)
plus Sant Singh Khalsa & Bhai Manmohan Singh line translations, emits batched
prompt TSVs under work/glossary/prompts/, imports curated gloss TSVs from
work/glossary/out/, applies append-only human overrides from
work/review/glossary_decisions.jsonl, and exports output/glossary.jsonl.

Task keys: p7:vocab, p7:mahan_kosh, p7:gloss, p7:verify
"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path

from common import (DATA_DIR, OUTPUT_DIR, REVIEW_DIR, SGGS_RAW_DIR, WORK_DIR,
                    atomic_write_text, count_gurmukhi, sanitize_devanagari,
                    utcnow)

PHASE_NO = 7
TASKS = ["p7:vocab", "p7:mahan_kosh", "p7:gloss", "p7:verify"]

MAHAN_KOSH_DIR = DATA_DIR / "other" / "mahan_kosh"
GLOSSARY_DIR = WORK_DIR / "glossary"
PROMPTS_DIR = GLOSSARY_DIR / "prompts"
OUT_TSV_DIR = GLOSSARY_DIR / "out"
HUMAN_GLOSSARY = REVIEW_DIR / "glossary_decisions.jsonl"
BATCH_SIZE = 300

# Punctuation/numeral-only token filter (Gurmukhi, Devanagari, ASCII)
PUNCT_NUM_CHARS = set("॥।|०१२३४५६७८९੦੧੨੩੪੫੬੭੮੯0123456789.,;:-—–()[]{}\"'`~!?")
# Non-target script ranges to strip from Mahan Kosh text (Gurmukhi, Arabic/Persian, Extended)
_STRIP_SCRIPTS_RE = re.compile(r"[\u0A00-\u0A7F\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]+")
_WHITESPACE_RE = re.compile(r"\s+")
_QUOTE_RE = re.compile(r"[\"“”][^\"“”]{1,120}[\"“”]\s*[—–-]*\s*[A-Za-z0-9.\s]*")

FIXTURE_WORDS = [
    "ਸੋਈ", "ਧਿਆਈਐ", "ਜੀਅੜੇ", "ਸਿਰਿ", "ਸਾਹਾਂ", "ਪਾਤਿਸਾਹੁ",
    "ਜੇਵਡੁ", "ਅਵਰੁ", "ਹਲਤੁ", "ਪਲਤੁ", "ਬਲਿਹਾਰੀ", "ਤਿਲ",
    "ਸੁਆਹ", "ਨਾਮੁ", "ਸਤਿ", "ਨਾਨਕ",
]


def is_num_or_punct(tok: str) -> bool:
    return not tok or all(ch in PUNCT_NUM_CHARS for ch in tok)


def register(conn: sqlite3.Connection) -> None:
    now = utcnow()
    if conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 0:
        return
    conn.executemany(
        "INSERT OR IGNORE INTO tasks(phase, unit_key, status, attempts, updated_at) "
        "VALUES(?, ?, 'pending', 0, ?)", [(PHASE_NO, k, now) for k in TASKS])
    conn.commit()


def run_unit(conn: sqlite3.Connection, unit_key: str, log) -> None:
    if unit_key == "p7:vocab":
        build_vocab(conn, log)
    elif unit_key == "p7:mahan_kosh":
        build_mahan_kosh_refs(conn, log)
    elif unit_key == "p7:gloss":
        apply_glosses(conn, log)
    elif unit_key == "p7:verify":
        verify(conn, log)
    else:
        raise ValueError(unit_key)


def _sure_line_ids(conn: sqlite3.Connection) -> list[str]:
    lids: set[str] = set()
    for (st, sj) in conn.execute(
        "SELECT status, source FROM decisions WHERE status IN ('matched_full','matched_duplicate')"
    ):
        if sj:
            for lid in json.loads(sj).get("line_ids", []):
                lids.add(lid)
    return sorted(lids)


def _raw_gurmukhi_and_roman(conn: sqlite3.Connection, lids: list[str]) -> dict[str, tuple[str, str]]:
    id_map = {r[0]: r[1] for r in conn.execute("SELECT line_id, api_line_id FROM sggs_lines")}
    wanted_api = {id_map[lid]: lid for lid in lids if lid in id_map}
    angs = sorted({int(lid[1:5]) for lid in lids})
    out: dict[str, tuple[str, str]] = {}
    for ang in angs:
        path = SGGS_RAW_DIR / f"ang_{ang:04d}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for row in data.get("page", []):
            ln = row.get("line", {})
            aid = ln.get("id")
            if aid in wanted_api:
                g = (ln.get("gurmukhi", {}) or {}).get("unicode", "") or ""
                rom = ((ln.get("transliteration", {}) or {}).get("english", {}) or {}).get("text", "") or ""
                out[wanted_api[aid]] = (g, rom)
    return out


def build_vocab(conn: sqlite3.Connection, log) -> None:
    lids = _sure_line_ids(conn)
    log.info("p7:vocab: scanning %d sure-matched SGGS lines", len(lids))
    raw_map = _raw_gurmukhi_and_roman(conn, lids)

    sggs_rows = {
        r["line_id"]: dict(r)
        for r in conn.execute(
            "SELECT line_id, transliteration_dev, transliteration_dev_spoken, translation_en "
            "FROM sggs_lines"
        )
    }
    mm_map = dict(conn.execute(
        "SELECT line_id, text FROM sggs_translations WHERE source='manmohan_en'"
    ))

    freq: Counter = Counter()
    dev_counts: dict[str, Counter] = {}
    dev_spoken_counts: dict[str, Counter] = {}
    roman_counts: dict[str, Counter] = {}
    sample_line: dict[str, str] = {}
    mismatches = 0

    for lid in lids:
        g, rom = raw_map.get(lid, ("", ""))
        sr = sggs_rows.get(lid)
        if not sr:
            continue
        dev = sr["transliteration_dev"] or ""
        dev_sp = sr["transliteration_dev_spoken"] or dev
        gt = [t for t in g.split() if not is_num_or_punct(t)]
        dt = [t for t in dev.split() if not is_num_or_punct(t)]
        dst = [t for t in dev_sp.split() if not is_num_or_punct(t)]
        rt = [t for t in rom.split() if not is_num_or_punct(t)]
        if len(gt) != len(dst):
            mismatches += 1
            continue
        # Best-effort Roman token alignment (handles ੴ -> ik oankaar)
        ri = 0
        for idx, (gw, dw, dsw) in enumerate(zip(gt, dt if len(dt) == len(gt) else dst, dst)):
            wk = unicodedata.normalize("NFC", gw.strip())
            if not wk:
                continue
            freq[wk] += 1
            dev_counts.setdefault(wk, Counter())[sanitize_devanagari(dw)] += 1
            dev_spoken_counts.setdefault(wk, Counter())[sanitize_devanagari(dsw)] += 1
            if wk not in sample_line:
                sample_line[wk] = lid
            if gw == "ੴ" and rt[ri:ri + 2] == ["ik", "oankaar"]:
                roman_counts.setdefault(wk, Counter())["ik oankaar"] += 1
                ri += 2
            elif len(rt) == len(gt):
                roman_counts.setdefault(wk, Counter())[rt[idx]] += 1
            elif ri < len(rt):
                roman_counts.setdefault(wk, Counter())[rt[ri]] += 1
                ri += 1

    ordered = [wk for wk, _ in sorted(freq.items(), key=lambda x: (-x[1], x[0]))]
    rows = []
    for pos, wk in enumerate(ordered):
        batch_no = (pos // BATCH_SIZE) + 1
        lid = sample_line[wk]
        sr = sggs_rows[lid]
        rows.append((
            wk,
            dev_counts[wk].most_common(1)[0][0],
            dev_spoken_counts[wk].most_common(1)[0][0],
            roman_counts[wk].most_common(1)[0][0] if wk in roman_counts else "",
            freq[wk],
            lid,
            sanitize_devanagari(sr["transliteration_dev_spoken"] or sr["transliteration_dev"]),
            (sr["translation_en"] or "").strip(),
            (mm_map.get(lid) or "").strip(),
            f"b{batch_no:03d}",
        ))

    with conn:
        conn.execute("DELETE FROM glossary_words")
        conn.executemany(
            "INSERT INTO glossary_words(word_key, dev, dev_spoken, roman, freq, "
            "sample_line_id, sample_ctx_dev, sample_ctx_khalsa, sample_ctx_mm, batch_id) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
    n_batches = (len(rows) + BATCH_SIZE - 1) // BATCH_SIZE if rows else 0
    log.info(
        "p7:vocab done: %d unique words (%d tokens, %d line mismatches, %d batches)",
        len(rows), sum(freq.values()), mismatches, n_batches,
    )


def _clean_mk_text(raw: str | None, max_len: int = 160) -> str:
    if not raw:
        return ""
    s = _QUOTE_RE.sub(" ", raw)
    s = _STRIP_SCRIPTS_RE.sub(" ", s)
    s = s.replace("[", "").replace("]", "")
    s = _WHITESPACE_RE.sub(" ", s).strip(" .;,-–—:/|")
    if len(s) > max_len:
        s = s[:max_len].rsplit(" ", 1)[0].rstrip(" ,;.")
    return sanitize_devanagari(s)


def _mk_candidates(w: str) -> list[str]:
    """Ordered Gurmukhi lemma candidates for Mahan Kosh lookup."""
    cands = [w]
    for s in (
        w.rstrip("ੁਿ"),
        w.rstrip("ੈ"),
        w.rstrip("ੰਂ"),
        w.rstrip("ੁਿੈੰਂ"),
        w[:-1] + "ਾ" if w.endswith("ਾਂ") else "",
        w[:-1] if len(w) > 2 and w[-1] in "ੇੀੋੌਾੈੁਿੰਂ" else "",
    ):
        if s and s not in cands:
            cands.append(s)
    return cands


def build_mahan_kosh_refs(conn: sqlite3.Connection, log) -> None:
    core_p = MAHAN_KOSH_DIR / "core.json"
    en_p = MAHAN_KOSH_DIR / "en.json"
    hi_p = MAHAN_KOSH_DIR / "hi.json"
    if not (core_p.exists() and en_p.exists() and hi_p.exists()):
        log.warning("Mahan Kosh JSON files not found in %s; skipping refs", MAHAN_KOSH_DIR)
        return

    core = json.loads(core_p.read_text(encoding="utf-8"))["entries"]
    en = json.loads(en_p.read_text(encoding="utf-8"))
    hi = json.loads(hi_p.read_text(encoding="utf-8"))

    hw_map: dict[str, list[str]] = {}
    for e in core:
        if e.get("excluded"):
            continue
        hw = unicodedata.normalize("NFC", (e.get("hw") or "").strip())
        if hw:
            hw_map.setdefault(hw, []).append(e["id"])

    words = list(conn.execute(
        "SELECT word_key, dev_spoken, roman, freq, sample_ctx_dev, sample_ctx_khalsa, "
        "sample_ctx_mm, batch_id FROM glossary_words ORDER BY freq DESC, word_key"
    ))

    refs = []
    ref_by_wk: dict[str, tuple[str, str]] = {}
    exact_hits = strip_hits = 0
    for r in words:
        wk = r["word_key"]
        hit_id = None
        hit_kind = None
        for idx, cand in enumerate(_mk_candidates(wk)):
            ids = hw_map.get(cand)
            if ids:
                hit_id = ids[0]
                hit_kind = "exact" if idx == 0 else "strip"
                break
        if not hit_id:
            continue
        if hit_kind == "exact":
            exact_hits += 1
        else:
            strip_hits += 1
        en_obj = en.get(hit_id) or {}
        hi_obj = hi.get(hit_id) or {}
        en_defs = en_obj.get("definitions") or []
        hi_defs = hi_obj.get("definitions_hi") or []
        en_clean = _clean_mk_text(en_defs[0] if en_defs else "")
        hi_clean = _clean_mk_text(hi_defs[0] if hi_defs else "")
        refs.append((wk, hit_id, hit_kind, en_clean, hi_clean))
        ref_by_wk[wk] = (en_clean, hi_clean)

    with conn:
        conn.execute("DELETE FROM glossary_mk_refs")
        conn.executemany(
            "INSERT INTO glossary_mk_refs(word_key, mk_id, mk_hw_match, mk_en_clean, mk_hi_clean) "
            "VALUES(?,?,?,?,?)",
            refs,
        )

    # Emit compact prompt TSV batches for contextual glossing
    PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
    OUT_TSV_DIR.mkdir(parents=True, exist_ok=True)
    by_batch: dict[str, list[sqlite3.Row]] = {}
    for r in words:
        by_batch.setdefault(r["batch_id"], []).append(r)

    def _cell(s: str | None) -> str:
        return (s or "").replace("\t", " ").replace("\n", " ").replace("\r", " ").strip()

    for bid, items in sorted(by_batch.items()):
        lines = ["idx\tdev_spoken\troman\tfreq\tline_dev\tkhalsa_en\tmanmohan_en\tmk_en\tmk_hi"]
        for i, r in enumerate(items, 1):
            mk_en, mk_hi = ref_by_wk.get(r["word_key"], ("", ""))
            lines.append("\t".join([
                str(i),
                _cell(r["dev_spoken"]),
                _cell(r["roman"]),
                str(r["freq"]),
                _cell(r["sample_ctx_dev"]),
                _cell(r["sample_ctx_khalsa"]),
                _cell(r["sample_ctx_mm"]),
                _cell(mk_en),
                _cell(mk_hi),
            ]))
        atomic_write_text(PROMPTS_DIR / f"{bid}.tsv", "\n".join(lines) + "\n")

    log.info(
        "p7:mahan_kosh done: %d exact + %d stripped = %d / %d refs; %d prompt batches in %s",
        exact_hits, strip_hits, len(refs), len(words), len(by_batch), PROMPTS_DIR,
    )


def _load_human_overrides(log) -> dict[str, dict]:
    out = {}
    if not HUMAN_GLOSSARY.exists():
        return out
    for n, line in enumerate(HUMAN_GLOSSARY.read_text(encoding="utf-8").splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        try:
            rec = json.loads(s)
        except json.JSONDecodeError as exc:
            log.warning("glossary_decisions.jsonl line %d ignored: %s", n, exc)
            continue
        if isinstance(rec, dict) and rec.get("word_key"):
            out[rec["word_key"]] = rec
    return out


def apply_glosses(conn: sqlite3.Connection, log) -> None:
    """Load all batch TSV outputs (by idx matching prompt batch) + MK fallback + human overrides."""
    words_by_batch: dict[str, list[sqlite3.Row]] = {}
    all_words: dict[str, sqlite3.Row] = {}
    for r in conn.execute(
        "SELECT word_key, dev_spoken, batch_id, freq FROM glossary_words "
        "ORDER BY batch_id, freq DESC, word_key"
    ):
        words_by_batch.setdefault(r["batch_id"], []).append(r)
        all_words[r["word_key"]] = r

    mk_refs = {
        r["word_key"]: dict(r)
        for r in conn.execute("SELECT word_key, mk_en_clean, mk_hi_clean FROM glossary_mk_refs")
    }

    gloss_map: dict[str, tuple[str, str, str, str, str]] = {}
    n_tsv_batches = 0
    if OUT_TSV_DIR.exists():
        for p in sorted(OUT_TSV_DIR.glob("b*.tsv")):
            bid = p.stem
            items = words_by_batch.get(bid)
            if not items:
                continue
            n_tsv_batches += 1
            for ln in p.read_text(encoding="utf-8").splitlines():
                ln = ln.strip()
                if not ln or ln.startswith("idx\t"):
                    continue
                parts = ln.split("\t")
                if len(parts) < 3:
                    continue
                try:
                    idx = int(parts[0]) - 1
                except ValueError:
                    continue
                if not (0 <= idx < len(items)):
                    continue
                s_en = sanitize_devanagari(parts[1].strip())
                s_hi = sanitize_devanagari(parts[2].strip())
                note = sanitize_devanagari(parts[3].strip()) if len(parts) >= 4 else ""
                if s_en and s_hi:
                    wk = items[idx]["word_key"]
                    gloss_map[wk] = (s_en, s_hi, "llm_contextual", "high", note)

    # Fallback: clean Mahan Kosh entry when batch TSV has not covered a word yet
    n_mk_fallback = 0
    for wk in all_words:
        if wk in gloss_map:
            continue
        mr = mk_refs.get(wk)
        if mr and mr["mk_en_clean"] and mr["mk_hi_clean"]:
            gloss_map[wk] = (
                mr["mk_en_clean"][:80],
                mr["mk_hi_clean"][:80],
                "mahan_kosh",
                "medium",
                "Mahan Kosh fallback",
            )
            n_mk_fallback += 1

    # Human overrides always win
    human = _load_human_overrides(log)
    n_human = 0
    for wk, h in human.items():
        if wk in all_words and h.get("sense_en") and h.get("sense_hi"):
            gloss_map[wk] = (
                sanitize_devanagari(h["sense_en"].strip()),
                sanitize_devanagari(h["sense_hi"].strip()),
                "human",
                "high",
                sanitize_devanagari(h.get("note", "")),
            )
            n_human += 1

    now = utcnow()
    rows = []
    for wk, r in all_words.items():
        g = gloss_map.get(wk)
        if not g:
            continue
        s_en, s_hi, src, conf, note = g
        rows.append((wk, r["dev_spoken"], s_en, s_hi, src, conf, note, now))

    with conn:
        conn.execute("DELETE FROM glossary_entries")
        conn.executemany(
            "INSERT INTO glossary_entries(word_key, dev_spoken, sense_en, sense_hi, "
            "source, confidence, notes, updated_at) VALUES(?,?,?,?,?,?,?,?)",
            rows,
        )

    # Export sanitized JSONL (NO Gurmukhi word_key in output!)
    out_lines = []
    for r in conn.execute(
        "SELECT w.dev_spoken, w.roman, w.freq, e.sense_en, e.sense_hi, e.source, "
        "e.confidence, e.notes FROM glossary_entries e "
        "JOIN glossary_words w ON w.word_key = e.word_key "
        "ORDER BY w.freq DESC, w.dev_spoken"
    ):
        rec = dict(r)
        out_lines.append(json.dumps(rec, ensure_ascii=False))
    payload = "\n".join(out_lines) + ("\n" if out_lines else "")
    if count_gurmukhi(payload):
        raise RuntimeError("Gurmukhi leaked into output/glossary.jsonl")
    atomic_write_text(OUTPUT_DIR / "glossary.jsonl", payload)

    log.info(
        "p7:gloss done: %d / %d words glossed (tsv_batches=%d, mk_fallback=%d, human=%d)",
        len(rows), len(all_words), n_tsv_batches, n_mk_fallback, n_human,
    )


def verify(conn: sqlite3.Connection, log) -> None:
    problems = []
    n_words = conn.execute("SELECT COUNT(*) FROM glossary_words").fetchone()[0]
    n_entries = conn.execute("SELECT COUNT(*) FROM glossary_entries").fetchone()[0]
    if n_words == 0:
        problems.append("no glossary_words extracted")
    if n_entries < n_words:
        problems.append(f"glossary coverage incomplete: {n_entries} / {n_words} words")

    bad_g = 0
    for r in conn.execute(
        "SELECT dev_spoken, sense_en, sense_hi, notes FROM glossary_entries"
    ):
        for col in ("dev_spoken", "sense_en", "sense_hi", "notes"):
            if count_gurmukhi(r[col]):
                bad_g += 1
    if bad_g:
        problems.append(f"{bad_g} Gurmukhi codepoints inside glossary_entries output columns")

    gp = OUTPUT_DIR / "glossary.jsonl"
    if not gp.exists() or gp.stat().st_size == 0:
        problems.append("output/glossary.jsonl missing or empty")
    elif count_gurmukhi(gp.read_text(encoding="utf-8")):
        problems.append("output/glossary.jsonl contains Gurmukhi")

    by_src = dict(conn.execute("SELECT source, COUNT(*) FROM glossary_entries GROUP BY source"))
    L = [
        "# Gate 7 - Gurbani word glossary verification",
        "",
        f"- unique words in vol1_v1: **{n_words}**",
        f"- glossed entries: **{n_entries}** ({100.0 * n_entries / max(n_words, 1):.1f}%)",
        f"- sources: `{by_src}`",
        "",
        "## Fixture words",
        "",
        "| Devanagari | English | Hindi | Source |",
        "|---|---|---|---|",
    ]
    for fw in FIXTURE_WORDS:
        r = conn.execute(
            "SELECT dev_spoken, sense_en, sense_hi, source FROM glossary_entries WHERE word_key=?",
            (fw,),
        ).fetchone()
        if r:
            L.append(f"| {r['dev_spoken']} | {r['sense_en']} | {r['sense_hi']} | {r['source']} |")
        else:
            L.append(f"| (missing) | — | — | — |")
    L += ["", "## Checks", ""]
    L += [f"- FAIL: {p}" for p in problems] or ["- PASS: all glossary checks passed"]
    atomic_write_text(REVIEW_DIR / "gate7_glossary.md", "\n".join(L) + "\n")

    if problems:
        raise RuntimeError("phase 7 verification failed: " + "; ".join(problems))
    log.info("phase 7 verify PASS; %d / %d words; report gate7_glossary.md", n_entries, n_words)
