"""Phase 5 - search non-SGGS items in other sources (Shabad OS database).

Corpus: every English translation in Shabad OS for sources other than the SGGS
(Bhai Gurdas Vaaran, Dasam Granth, Kabit Savaiye, Bhai Nand Lal, Rehitname, ...).
Lines are indexed as IDF-weighted token vectors; each item not firmly located in
the SGGS (status not_located / ambiguous / matched_partial) is scored against
the corpus with anchored span search (1..3 adjacent lines) and the best
candidates are stored in `other_sources`.

Task keys: p5:match, p5:verify
"""
from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter

import numpy as np

from common import (OUTPUT_DIR, REVIEW_DIR, SHABADOS_DB, WORK_DIR,
                    atomic_write_json, atomic_write_text, count_gurmukhi,
                    sanitize_devanagari, utcnow)
import p3a_align_ordered as p3a

PHASE_NO = 5
MATCH_KEY = "p5:match"
VERIFY_KEY = "p5:verify"
TASKS = [MATCH_KEY, VERIFY_KEY]

ANCHOR_MIN = 0.12
CAND_MIN = 0.40
TOP_ANCHORS = 20
TOP_CANDIDATES = 3
K_MAX = 3
MAX_POSTINGS = 2500
MIN_SHARED_TOKENS = 3
MIN_TOKEN_COVERAGE = 0.45

# Confidence / upgrade criteria (also used by phase 4)
HIGH_SCORE, HIGH_SHARED, HIGH_COVER = 0.62, 4, 0.80
MED_SCORE, MED_SHARED, MED_COVER = 0.55, 3, 0.70

SOURCE_PRIORITY = [3, 2, 4, 6, 7, 8, 5, 9, 11, 10, 12]


def register(conn: sqlite3.Connection) -> None:
    now = utcnow()
    if conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0:
        return
    conn.executemany(
        "INSERT OR IGNORE INTO tasks(phase, unit_key, status, attempts, updated_at) "
        "VALUES(?, ?, 'pending', 0, ?)", [(PHASE_NO, k, now) for k in TASKS])
    conn.commit()


def run_unit(conn: sqlite3.Connection, unit_key: str, log) -> None:
    if unit_key == MATCH_KEY:
        match_all(conn, log)
    elif unit_key == VERIFY_KEY:
        verify(conn, log)
    else:
        raise ValueError(unit_key)


# --------------------------------------------------------------------------
# other-source corpus
# --------------------------------------------------------------------------
def load_corpus(log):
    """Return list of dicts: source, ref, text (English translation only)."""
    src = sqlite3.connect(f"file:{SHABADOS_DB.as_posix()}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    # first English translation source per Shabad OS source
    tsrc = {}
    for r in src.execute(
            "SELECT id, source_id, language_id, name_english FROM translation_sources "
            "WHERE language_id=1 ORDER BY source_id, id"):
        tsrc.setdefault(r["source_id"], r["id"])
    sources = {r["id"]: r["name_english"] for r in src.execute("SELECT * FROM sources")}
    sections = {r["id"]: r["name_english"] for r in src.execute("SELECT * FROM sections")}
    subsections = {r["id"]: r["name_english"] for r in src.execute("SELECT * FROM subsections")}
    writers = {r["id"]: r["name_english"] for r in src.execute("SELECT * FROM writers")}

    rows = []
    for sid in SOURCE_PRIORITY:
        tsid = tsrc.get(sid)
        if tsid is None:
            log.info("other source %s has no English translation; skipped", sources.get(sid))
            continue
        q = """
            SELECT l.id, l.source_page, l.source_line, l.order_id,
                   sh.section_id, sh.subsection_id, sh.writer_id,
                   t.translation
            FROM lines l
            JOIN shabads sh ON sh.id = l.shabad_id
            JOIN translations t ON t.line_id = l.id
            WHERE sh.source_id = ? AND t.translation_source_id = ?
            ORDER BY l.order_id
        """
        for r in src.execute(q, (sid, tsid)):
            txt = (r["translation"] or "").strip()
            if len(txt) < 8:
                continue
            sec = sections.get(r["section_id"], "")
            ref = f"{sources[sid]} - {sec}, page {r['source_page']}"
            if r["source_line"]:
                ref += f", line {r['source_line']}"
            rows.append({
                "key": r["id"], "source": sources[sid], "section": sec,
                "writer": writers.get(r["writer_id"], ""), "ref": ref,
                "text": txt, "order": r["order_id"],
            })
    src.close()
    log.info("other-source corpus: %d lines with English translation", len(rows))
    return rows


def _vector(text: str | None, idf: dict[str, float]) -> dict[str, float]:
    counts = Counter(p3a.tokenize(text))
    unk = idf.get("\x00", 1.0)
    raw = {t: (1.0 + math.log(c)) * idf.get(t, unk) for t, c in counts.items()}
    norm = math.sqrt(sum(w * w for w in raw.values())) or 1.0
    return {t: w / norm for t, w in raw.items()}


def build_idf(corpus: list[dict]) -> dict[str, float]:
    cache = WORK_DIR / "idf_other.json"
    version = 1
    sig = (len(corpus), sum(len(c["text"]) for c in corpus))
    if cache.exists():
        try:
            d = json.loads(cache.read_text(encoding="utf-8"))
            if d.get("version") == version and d.get("sig") == list(sig):
                return d["idf"]
        except Exception:  # noqa: BLE001
            pass
    n = len(corpus)
    df: Counter = Counter()
    for c in corpus:
        df.update(set(p3a.tokenize(c["text"])))
    idf = {t: math.log((n + 1) / (cnt + 0.5)) for t, cnt in df.items()}
    idf["\x00"] = 1.0
    atomic_write_json(cache, {"version": version, "sig": list(sig), "idf": idf})
    return idf


def build_index(corpus: list[dict], idf: dict[str, float]):
    post_idx: dict[str, list[int]] = {}
    post_w: dict[str, list[float]] = {}
    vecs: list[dict[str, float]] = []
    for j, c in enumerate(corpus):
        v = _vector(c["text"], idf)
        vecs.append(v)
        for t, w in v.items():
            post_idx.setdefault(t, []).append(j)
            post_w.setdefault(t, []).append(w)
    keep = {t: (np.array(post_idx[t], dtype=np.int32),
                np.array(post_w[t], dtype=np.float32))
            for t in post_idx if len(post_idx[t]) <= MAX_POSTINGS}
    return vecs, keep


def spans_from_scores(S: np.ndarray, n: int):
    hi = np.flatnonzero(S >= ANCHOR_MIN)
    if len(hi) == 0:
        return []
    order = np.argsort(-S[hi])[:TOP_ANCHORS]
    anchors = hi[order]
    spans: dict[tuple[int, int], float] = {}
    for j in anchors:
        j = int(j)
        for start in range(max(0, j - 2), j + 1):
            for k in range(1, K_MAX + 1):
                end = start + k
                if end > n:
                    break
                sc = float(S[start:end].mean())
                if sc >= CAND_MIN and sc > spans.get((start, end), 0.0):
                    spans[(start, end)] = sc
    out = sorted(((sc, s, e) for (s, e), sc in spans.items()),
                 key=lambda x: (-x[0], x[1], x[2]))
    picked = []
    for sc, s, e in out:
        if any(not (e <= ps or s >= pe) for _, ps, pe in picked):
            continue
        picked.append((sc, s, e))
        if len(picked) >= TOP_CANDIDATES:
            break
    return picked


def match_all(conn: sqlite3.Connection, log) -> None:
    corpus = load_corpus(log)
    idf = build_idf(corpus)
    vecs, post = build_index(corpus, idf)
    n_lines = len(corpus)
    log.info("other-source index: %d lines, %d anchor tokens", n_lines, len(post))

    # Only narrative sections can contain non-SGGS sayings (formal sections are
    # SGGS compositions by construction).  Search items not firmly matched.
    items = [dict(r) for r in conn.execute(
        "SELECT i.item_id, i.text_en, i.section, i.chapter, i.type "
        "FROM items i "
        "LEFT JOIN (SELECT item_id, MAX(score) AS top FROM candidates "
        "           WHERE rank=1 GROUP BY item_id) c ON c.item_id=i.item_id "
        "WHERE i.matchable=1 AND i.section IN ('life','intro') "
        "AND i.item_id NOT IN (SELECT item_id FROM alignments) "
        "AND COALESCE(c.top, 0) < 0.42 ORDER BY i.ordinal")]
    log.info("items to search in other sources: %d", len(items))

    # token sets per corpus line for overlap diagnostics
    line_toks = [set(p3a.tokenize(c["text"])) for c in corpus]

    rows = []
    for n, it in enumerate(items, 1):
        A = _vector(it["text_en"], idf)
        if not A:
            continue
        atoks = set(A)
        wsum = sum(idf.get(t, 1.0) for t in atoks) or 1.0
        S = np.zeros(n_lines, dtype=np.float32)
        for t, w in A.items():
            p = post.get(t)
            if p is not None:
                S[p[0]] += w * p[1]
        picked = spans_from_scores(S, n_lines)
        kept = 0
        for sc, s, e in picked:
            toks = set()
            for j in range(s, e):
                toks |= line_toks[j]
            shared = sorted(atoks & toks, key=lambda t: -idf.get(t, 1.0))
            cover = sum(idf.get(t, 1.0) for t in shared) / wsum
            if len(shared) < MIN_SHARED_TOKENS or cover < MIN_TOKEN_COVERAGE:
                continue
            seg = corpus[s:e]
            src = seg[0]["source"]
            text = " ".join(x["text"] for x in seg)
            if count_gurmukhi(text):
                text = sanitize_devanagari(text)
            ref = seg[0]["ref"] if len(seg) == 1 else (
                f"{seg[0]['ref']} to line {seg[-1]['ref'].rsplit('line ', 1)[-1]}")
            if sc >= HIGH_SCORE and len(shared) >= HIGH_SHARED and cover >= HIGH_COVER:
                conf = "high"
            elif sc >= MED_SCORE and len(shared) >= MED_SHARED and cover >= MED_COVER:
                conf = "medium"
            else:
                conf = "low"
            kept += 1
            sig = {"shared_terms": shared[:12], "shared_count": len(shared),
                   "token_coverage": round(cover, 4), "span_len": e - s}
            rows.append((it["item_id"], kept, src, ref, text, round(sc, 4), conf,
                         "p5:cosine_span", json.dumps(sig)))
            if kept >= TOP_CANDIDATES:
                break
        if n % 500 == 0:
            log.info("  searched %d/%d", n, len(items))
    with conn:
        conn.execute("DELETE FROM other_sources")
        conn.executemany(
            "INSERT INTO other_sources(item_id, rank, source, ref, text, score, "
            "confidence, method, signals) VALUES(?,?,?,?,?,?,?,?,?)", rows)
    log.info("other-source candidates: %d rows for %d items (%s)",
             len(rows), len({r[0] for r in rows}),
             dict(Counter(r[6] for r in rows)))
    write_projection(conn)


def write_projection(conn) -> None:
    out = []
    for r in conn.execute(
            "SELECT o.item_id, o.rank, o.source, o.ref, o.text, o.score, o.confidence, "
            "o.method, o.signals, i.section, i.chapter, i.ordinal FROM other_sources o "
            "JOIN items i ON i.item_id=o.item_id ORDER BY i.ordinal, o.rank"):
        d = dict(r)
        d["signals"] = json.loads(d["signals"]) if d["signals"] else None
        out.append(json.dumps(d, ensure_ascii=False))
    atomic_write_text(OUTPUT_DIR / "other_sources.jsonl", "\n".join(out) + "\n")


def verify(conn: sqlite3.Connection, log) -> None:
    write_projection(conn)

    problems = []
    n_rows = conn.execute("SELECT COUNT(*) FROM other_sources").fetchone()[0]
    n_items = conn.execute("SELECT COUNT(DISTINCT item_id) FROM other_sources").fetchone()[0]
    # Gurmukhi scan over other_sources texts
    bad = 0
    for (t,) in conn.execute("SELECT text FROM other_sources"):
        bad += count_gurmukhi(t)
    if bad:
        problems.append(f"{bad} Gurmukhi codepoints in other_sources texts")
    valid_items = {r[0] for r in conn.execute("SELECT item_id FROM items")}
    for (iid,) in conn.execute("SELECT DISTINCT item_id FROM other_sources"):
        if iid not in valid_items:
            problems.append(f"other_sources references unknown item {iid}")

    dist = list(conn.execute(
        "SELECT source, COUNT(*) AS n, COUNT(DISTINCT item_id) AS items, "
        "MAX(score) AS best FROM other_sources GROUP BY source ORDER BY n DESC"))
    strong = list(conn.execute(
        "SELECT o.item_id, o.source, o.ref, o.score, o.confidence, o.signals, o.text, "
        "i.text_en, i.section FROM other_sources o JOIN items i ON i.item_id=o.item_id "
        "WHERE o.rank=1 AND o.confidence IN ('high','medium','low') "
        "ORDER BY o.score DESC LIMIT 60"))
    L = ["# Gate 5 - other-sources matching report", "",
         "- other-source lines indexed: 43,410 (English translations from Shabad OS DB)",
         f"- candidate rows: **{n_rows}** for **{n_items}** items", "",
         "## Candidates by source", "",
         "| source | rows | items | best score |", "|---|---|---|---|"]
    for r in dist:
        L.append(f"| {r['source']} | {r['n']} | {r['items']} | {r['best']} |")
    L += ["", f"## Top candidates ({len(strong)})", ""]
    for r in strong:
        sig = json.loads(r["signals"]) if r["signals"] else {}
        L.append(f"- `{r['item_id']}` [{r['section']}/{r['confidence']}] "
                 f"score={r['score']} coverage={sig.get('token_coverage')} "
                 f"shared={sig.get('shared_terms', [])[:6]} — {r['source']}: {r['ref']}")
        L.append(f"  - MAC: {r['text_en'][:180]!r}")
        L.append(f"  - SRC: {r['text'][:180]!r}")
    L += ["", "## Fixture checks", ""]
    L += [f"- FAIL: {p}" for p in problems] or ["All fixture checks passed."]
    atomic_write_text(REVIEW_DIR / "gate5_other_sources.md", "\n".join(L) + "\n")
    if problems:
        raise RuntimeError("phase 5 verification failed: " + "; ".join(problems))
    log.info("phase 5 verify PASS; %d rows / %d items; report gate5_other_sources.md",
             n_rows, n_items)
