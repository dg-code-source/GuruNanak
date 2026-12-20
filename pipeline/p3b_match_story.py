"""Phase 3b - fuzzy matching of remaining (story/unaligned) items to SGGS.

1. Duplicate propagation: items flagged duplicate_of a canonical item that has
   a Phase-3a alignment inherit that alignment (method p3b:duplicate).
2. Anchored fuzzy search for every remaining matchable item against ALL 60,555
   SGGS lines: token inverted index produces per-line cosine scores, top anchor
   lines seed candidate spans of 1..3 adjacent lines, spans are ranked by mean
   cosine.  Top 5 candidates per item go to `candidates`.

Task keys: p3b:match, p3b:coherence, p3b:verify
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter

import numpy as np

from common import (OUTPUT_DIR, REVIEW_DIR, atomic_write_text, utcnow)
import p3a_align_ordered as p3a
import shabad_coherence as coh

PHASE_NO = 3
MATCH_KEY = "p3b:match"
COHERENCE_KEY = "p3b:coherence"
VERIFY_KEY = "p3b:verify"
TASKS = [MATCH_KEY, COHERENCE_KEY, VERIFY_KEY]

ANCHOR_MIN = 0.10
CAND_MIN = 0.18
TOP_ANCHORS = 20
TOP_CANDIDATES = 5
K_MAX = 3

# decision thresholds (shared with phase 4)
T_FULL = 0.55
T_PARTIAL = 0.42
T_AMBIG = 0.30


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
    elif unit_key == COHERENCE_KEY:
        coh.run_coherence(conn, log)
    elif unit_key == VERIFY_KEY:
        verify(conn, log)
    else:
        raise ValueError(unit_key)


# --------------------------------------------------------------------------
def propagate_duplicates(conn, log) -> int:
    """Give duplicate items the alignment of their canonical item."""
    aligned = {r["item_id"]: dict(r) for r in conn.execute(
        "SELECT item_id, line_ids, ang_start, ang_end, shabad_id, raag, writer, score, "
        "signals FROM alignments")}
    dup_map = dict(conn.execute(
        "SELECT item_id, duplicate_of FROM items WHERE duplicate_of IS NOT NULL"))
    todo = {i: c for i, c in dup_map.items() if i not in aligned}

    def root(x):
        seen = set()
        while x in dup_map and x not in seen and dup_map[x] in aligned:
            seen.add(x)
            x = dup_map[x]
        return x

    rows = []
    for item_id in todo:
        r = root(item_id)
        if r not in aligned:
            continue
        a = aligned[r]
        sig = json.loads(a["signals"]) if a["signals"] else {}
        sig = {**sig, "duplicate_of": r, "unit": "p3b:duplicate",
               "original_method": a.get("method") or "p3a:order_dp"}
        rows.append((item_id, a["line_ids"], a["ang_start"], a["ang_end"],
                     a["shabad_id"], a["raag"], a["writer"], "p3b:duplicate",
                     a["score"], json.dumps(sig)))
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO alignments(item_id, line_ids, ang_start, ang_end, "
            "shabad_id, raag, writer, method, score, signals) VALUES(?,?,?,?,?,?,?,?,?,?)",
            rows)
    log.info("duplicates propagated: %d items inherited canonical alignments", len(rows))
    return len(rows)


def build_index(conn, idf):
    lines = [dict(r) for r in conn.execute(
        "SELECT line_id, ang, lineno, shabad_id, raag, writer, translation_en "
        "FROM sggs_lines ORDER BY ang, line_id")]
    mm = dict(conn.execute(
        "SELECT line_id, text FROM sggs_translations WHERE source='manmohan_en'"))
    post_idx: dict[str, list[int]] = {}
    post_w: dict[str, list[float]] = {}
    for j, ln in enumerate(lines):
        txt = (ln["translation_en"] or "") + " " + (mm.get(ln["line_id"]) or "")
        v = p3a.vector(txt, idf)
        for t, w in v.items():
            post_idx.setdefault(t, []).append(j)
            post_w.setdefault(t, []).append(w)
    keep = {t: (np.array(post_idx[t], dtype=np.int32),
                np.array(post_w[t], dtype=np.float32))
            for t in post_idx if len(post_idx[t]) <= 2500}
    return lines, keep


def score_item(A: dict[str, float], post: dict, n_lines: int):
    S = np.zeros(n_lines, dtype=np.float32)
    for t, w in A.items():
        p = post.get(t)
        if p is not None:
            S[p[0]] += w * p[1]
    return S


def spans_from_scores(S: np.ndarray, n_lines: int) -> list[tuple[float, int, int]]:
    if not S.any():
        return []
    hi = np.flatnonzero(S >= ANCHOR_MIN)
    if len(hi) == 0:
        return []
    order = np.argsort(-S[hi])[:TOP_ANCHORS]
    anchors = hi[order]
    spans: dict[tuple[int, int], float] = {}
    for j in anchors:
        for start in range(max(0, int(j) - 2), int(j) + 1):
            for k in range(1, K_MAX + 1):
                end = start + k
                if end > n_lines:
                    break
                sc = float(S[start:end].mean())
                if sc >= CAND_MIN:
                    if sc > spans.get((start, end), 0.0):
                        spans[(start, end)] = sc
    out = [(sc, s, e) for (s, e), sc in spans.items()]
    out.sort(key=lambda x: (-x[0], x[1], x[2]))
    # drop heavily overlapping lower-ranked candidates
    picked: list[tuple[float, int, int]] = []
    for sc, s, e in out:
        if any(not (e <= ps or s >= pe) for _, ps, pe in picked):
            continue
        picked.append((sc, s, e))
        if len(picked) >= TOP_CANDIDATES:
            break
    return picked


def match_all(conn: sqlite3.Connection, log) -> None:
    idf = p3a.load_idf(conn, log)
    n_dup = propagate_duplicates(conn, log)
    aligned = {r[0] for r in conn.execute("SELECT item_id FROM alignments")}
    items = [dict(r) for r in conn.execute(
        "SELECT item_id, text_en, section, chapter, type, matchable FROM items "
        "WHERE matchable=1 ORDER BY ordinal")]
    todo = [it for it in items if it["item_id"] not in aligned]
    log.info("fuzzy matching: %d unaligned matchable items (of %d)", len(todo), len(items))
    lines, post = build_index(conn, idf)
    n_lines = len(lines)
    log.info("index built: %d lines, %d anchor tokens", n_lines, len(post))

    cand_rows = []
    for n, it in enumerate(todo, 1):
        A = p3a.vector(it["text_en"], idf)
        if not A:
            continue
        S = score_item(A, post, n_lines)
        picked = spans_from_scores(S, n_lines)
        for rank, (sc, s, e) in enumerate(picked, 1):
            seg = lines[s:e]
            lids = [ln["line_id"] for ln in seg]
            shared = sorted(
                [t for t in A if any(t in p3a.vector(
                    (ln["translation_en"] or ""), idf) for ln in seg)],
                key=lambda t: -A[t])[:10]
            sig = {"k": e - s, "stream_pos": [s, e], "shared_terms": shared,
                   "shabad_ids": sorted({ln["shabad_id"] for ln in seg})}
            cand_rows.append((
                it["item_id"], rank, min(x["ang"] for x in seg),
                max(x["ang"] for x in seg), json.dumps(lids), seg[0]["shabad_id"],
                seg[0]["raag"], seg[0]["writer"], json.dumps(sig), round(sc, 4),
                confidence_for(sc), "p3b:fuzzy"))
        if n % 500 == 0:
            log.info("  matched %d/%d", n, len(todo))
    with conn:
        conn.execute("DELETE FROM candidates")
        conn.executemany(
            "INSERT INTO candidates(item_id, rank, ang_start, ang_end, line_ids, "
            "shabad_id, raag, writer, signals, score, confidence, method) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", cand_rows)
    write_projection(conn)
    log.info("fuzzy matching done: %d candidates for %d items", len(cand_rows),
             len({r[0] for r in cand_rows}))


def confidence_for(score: float) -> str:
    if score >= T_FULL:
        return "high"
    if score >= T_PARTIAL:
        return "medium"
    if score >= T_AMBIG:
        return "low"
    return "very_low"


def classify(score, second) -> tuple[str, str]:
    """(status, confidence) for the top candidate of an item."""
    if score >= T_FULL and (second is None or score - second >= 0.06):
        return "matched_full", "high"
    if score >= T_PARTIAL:
        return "matched_partial", "medium"
    if score >= T_AMBIG:
        return "ambiguous", "low"
    return "not_located", "low"


def write_projection(conn) -> None:
    out = []
    for r in conn.execute(
            "SELECT c.item_id, c.rank, c.ang_start, c.ang_end, c.line_ids, c.shabad_id, "
            "c.raag, c.writer, c.signals, c.score, c.confidence, c.method, "
            "i.section, i.chapter, i.ordinal FROM candidates c JOIN items i "
            "ON i.item_id=c.item_id ORDER BY i.ordinal, c.rank"):
        d = dict(r)
        d["line_ids"] = json.loads(d["line_ids"])
        d["signals"] = json.loads(d["signals"]) if d["signals"] else None
        out.append(json.dumps(d, ensure_ascii=False))
    atomic_write_text(OUTPUT_DIR / "candidates.jsonl", "\n".join(out) + "\n")


def verify(conn: sqlite3.Connection, log) -> None:
    problems = []
    n_align = conn.execute("SELECT COUNT(*) FROM alignments").fetchone()[0]
    n_dup = conn.execute("SELECT COUNT(*) FROM alignments WHERE method='p3b:duplicate'"
                         ).fetchone()[0]
    n_coh = conn.execute("SELECT COUNT(*) FROM alignments WHERE method='p3b:coherence'"
                         ).fetchone()[0]
    n_gap = conn.execute("SELECT COUNT(*) FROM alignments WHERE method='p3b:order_gap'"
                         ).fetchone()[0]
    n_cand = conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0]
    if n_cand == 0:
        problems.append("no candidates produced")
    # every candidate line id valid
    valid = {r[0] for r in conn.execute("SELECT line_id FROM sggs_lines")}
    bad = 0
    for (lj,) in conn.execute("SELECT line_ids FROM candidates"):
        bad += sum(1 for x in json.loads(lj) if x not in valid)
    if bad:
        problems.append(f"{bad} invalid candidate line ids")
    # decide preliminary status for all matchable unaligned items
    aligned = {r[0] for r in conn.execute("SELECT item_id FROM alignments")}
    best = {}
    for r in conn.execute("SELECT item_id, rank, score FROM candidates ORDER BY item_id, rank"):
        best.setdefault(r["item_id"], []).append(r["score"])
    total_matchable = conn.execute(
        "SELECT COUNT(*) FROM items WHERE matchable=1").fetchone()[0]
    dist: Counter = Counter()
    for r in conn.execute("SELECT item_id FROM items WHERE matchable=1"):
        iid = r[0]
        if iid in aligned:
            dist["aligned_order/duplicate"] += 1
            continue
        sc = best.get(iid)
        if not sc:
            dist["not_located (no candidate)"] += 1
            continue
        status, _ = classify(sc[0], sc[1] if len(sc) > 1 else None)
        dist[status] += 1

    L = ["# Gate 3 - story / fuzzy matching report", "",
         f"- aligned items total: **{n_align}** (duplicate-propagated: {n_dup}, "
         f"shabad-coherence: {n_coh}, ordered-gap: {n_gap})",
         f"- fuzzy candidates: **{n_cand}**",
         f"- matchable items: **{total_matchable}**", "",
         "## Outcome distribution (matchable items)", "",
         "| outcome | items |", "|---|---|"]
    for k, v in dist.most_common():
        L.append(f"| {k} | {v} |")
    L += ["", "## Top-scoring fuzzy matches (sample)", ""]
    for r in conn.execute(
            "SELECT c.item_id, c.score, c.ang_start, c.ang_end, c.raag, c.writer, "
            "c.shabad_id, c.line_ids, c.signals, i.text_en FROM candidates c "
            "JOIN items i ON i.item_id=c.item_id WHERE c.rank=1 AND c.score>=? "
            "ORDER BY c.score DESC LIMIT 15", (T_FULL,)):
        L.append(f"- `{r['item_id']}` score={r['score']} Ang {r['ang_start']}-"
                 f"{r['ang_end']} {r['raag']} / {r['writer']} / {r['shabad_id']} "
                 f"{json.loads(r['line_ids'])} terms={json.loads(r['signals'])['shared_terms'][:5]}")
        L.append(f"  - MAC: {r['text_en'][:140]!r}")
        first = json.loads(r["line_ids"])[0]
        tr = conn.execute("SELECT translation_en FROM sggs_lines WHERE line_id=?",
                          (first,)).fetchone()
        L.append(f"  - SGGS: {(tr[0] or '')[:140]!r}")
    L += ["", "## Fixture checks", ""]
    L += [f"- FAIL: {p}" for p in problems] or ["All fixture checks passed."]
    atomic_write_text(REVIEW_DIR / "gate3b_fuzzy.md", "\n".join(L) + "\n")
    if problems:
        raise RuntimeError("phase 3b verification failed: " + "; ".join(problems))
    log.info("phase 3b verify PASS; %d aligned, %d candidates; report gate3b_fuzzy.md",
             n_align, n_cand)
