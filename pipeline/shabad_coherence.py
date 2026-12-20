"""Shabad-coherence and ordered-gap alignment for Phase 3b.

Two principled passes that fix the independent single-line matching weakness:

1. ``align_ordered_gaps`` (method ``p3b:order_gap``):
   For ordered sections (Japji, Asa ki War, Rahiras, Sohila, Hymns by Rag,
   Additional Sloks), any non-heading gap item sandwiched between two
   ``p3a:order_dp`` anchors is aligned strictly inside the SGGS stream slice
   between those anchors (monotonic DP, full-vocabulary cosine with no
   posting-list cap, plus exact 1-to-1 gap fills).

2. ``align_narrative_coherence`` (method ``p3b:coherence``):
   For narrative sections (Life, Introduction), clusters candidate shabads
   that appear in top-5 global fuzzy candidates within a local window (never
   crossing narrative prose, editorial ``: —`` lead-ins, or ``p3a:order_dp``
   items). Runs a Smith-Waterman-style monotonic DP against each candidate
   shabad using full-vocabulary IDF cosine (Khalsa + Manmohan Singh, NO
   2500-line posting cap), supports 1-to-1 and 1-to-2 line spans, fills
   exact sandwiched gaps (and exact bounded head/tail verse lines), gates
   blocks strictly, and resolves overlaps greedily by block evidence.

Idempotent: only replaces ``method IN ('p3b:coherence', 'p3b:order_gap')`` rows
in ``alignments``; never touches ``p3a:order_dp`` or ``p3b:duplicate``.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict

import numpy as np

import p3a_align_ordered as p3a

# Editorial headings / lead-ins written by Macauliffe, not Gurbani verses
HEADING_RE = re.compile(r":\s*[—–-]+\s*['\"’”)]*\s*$")

# Narrative past-tense Janamsakhi cues (combined with length threshold)
PROSE_RE = re.compile(
    r"\b("
    r"proceeded|travelled|traveled|arrived at|visited|replied|ordered the|"
    r"composed the|addressed to|asked him|went to|returned to|stayed at|"
    r"took his|began to utter|made many|on the same occasion|thereupon|"
    r"when guru nanak|further walked|cured of his|fell at the guru|"
    r"head quarters|government official|in the amritsar|they used to"
    r")\b",
    re.IGNORECASE,
)

# Section -> p3a stream unit_key mapping (ordered sections)
ORDERED_SECTION_KEY = {
    "japji": "p3a:japji",
    "asa_ki_war": "p3a:asa_ki_war",
    "rahiras": "p3a:rahiras",
    "sohila": "p3a:sohila",
    "additional_sloks": "p3a:additional_sloks",
}

# Parameters for narrative shabad coherence
MAX_SEED_GAP = 8
MIN_CAND_SEED_SCORE = 0.22
MATCH_COST = 0.14
TWO_LINE_PENALTY = 0.03
SKIP_ITEM_PEN = 0.02
SKIP_LINE_PEN = 0.015
LEX_KEEP_MIN = 0.23
FILL_MAX_GAP = 4
HEAD_TAIL_MAX = 4
MAX_VERSE_CHARS = 210
MAX_ORDERED_GAP_LINES = 45
MIN_ORDER_GAP_SIM = 0.19


def is_heading(text: str | None) -> bool:
    if not text:
        return False
    return bool(HEADING_RE.search(text.strip()))


def is_narrative_prose(text: str | None) -> bool:
    if not text:
        return False
    s = text.strip()
    if len(s) > 350:
        return True
    if len(s) >= 130 and len(PROSE_RE.findall(s)) >= 1:
        return True
    if len(s) >= 220 and ("the guru " in s.lower() or "mardana" in s.lower()):
        return True
    return False


def is_barrier(text: str | None, matchable: int = 1) -> bool:
    if not matchable:
        return True
    return is_heading(text) or is_narrative_prose(text)


def is_fillable_verse(text: str | None) -> bool:
    """Strict check before filling an interior/head/tail line without high lex score."""
    if not text:
        return False
    s = text.strip()
    if not s or len(s) > MAX_VERSE_CHARS:
        return False
    if is_heading(s) or is_narrative_prose(s):
        return False
    return True


def _dot(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(w * b.get(t, 0.0) for t, w in a.items())


def _shared_terms(a: dict[str, float], b: dict[str, float]) -> list[str]:
    return [t for t in a if t in b]


def _load_mm_map(conn: sqlite3.Connection) -> dict[str, str]:
    return dict(conn.execute(
        "SELECT line_id, text FROM sggs_translations WHERE source='manmohan_en'"))


def _local_sw_align(
    M1: np.ndarray,
    M2: np.ndarray | None,
    match_cost: float = MATCH_COST,
    skip_item_pen: float = SKIP_ITEM_PEN,
    skip_line_pen: float = SKIP_LINE_PEN,
    two_line_pen: float = TWO_LINE_PENALTY,
) -> list[tuple[int, int, int, float]]:
    """Smith-Waterman monotonic alignment of items[0..n-1] to lines[0..m-1].

    Returns ordered list of (item_idx, line_start, line_end_excl, sim).
    """
    n, m = M1.shape
    if n == 0 or m == 0:
        return []
    dp = np.zeros((n + 1, m + 1), dtype=np.float64)
    bt = np.zeros((n + 1, m + 1), dtype=np.int8)  # 0=stop, 1=skip_i, 2=skip_j, 3=m1, 4=m2

    best_score = 0.0
    best_pos = (0, 0)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            sc = 0.0
            op = 0
            v = dp[i - 1, j] - skip_item_pen
            if v > sc:
                sc, op = v, 1
            v = dp[i, j - 1] - skip_line_pen
            if v > sc:
                sc, op = v, 2
            v = dp[i - 1, j - 1] + (float(M1[i - 1, j - 1]) - match_cost)
            if v > sc:
                sc, op = v, 3
            if M2 is not None and j >= 2:
                v = dp[i - 1, j - 2] + (float(M2[i - 1, j - 2]) - match_cost - two_line_pen)
                if v > sc:
                    sc, op = v, 4
            dp[i, j] = sc
            bt[i, j] = op
            if sc > best_score:
                best_score = sc
                best_pos = (i, j)

    pairs: list[tuple[int, int, int, float]] = []
    i, j = best_pos
    while i > 0 and j > 0:
        op = int(bt[i, j])
        if op == 0:
            break
        if op == 1:
            i -= 1
        elif op == 2:
            j -= 1
        elif op == 3:
            pairs.append((i - 1, j - 1, j, float(M1[i - 1, j - 1])))
            i -= 1
            j -= 1
        elif op == 4:
            pairs.append((i - 1, j - 2, j, float(M2[i - 1, j - 2])))
            i -= 1
            j -= 2
    pairs.reverse()
    return pairs


def _global_mono_align(
    M1: np.ndarray,
    M2: np.ndarray | None,
    match_cost: float = 0.06,
    skip_item_pen: float = 0.005,
    skip_line_pen: float = 0.005,
    two_line_pen: float = 0.025,
) -> list[tuple[int, int, int, float]]:
    """Global monotonic alignment for a bounded ordered-section gap."""
    n, m = M1.shape
    if n == 0 or m == 0:
        return []
    NEG = -1e9
    dp = np.full((n + 1, m + 1), NEG, dtype=np.float64)
    bt = np.zeros((n + 1, m + 1), dtype=np.int8)  # 1=skip_i, 2=skip_j, 3=m1, 4=m2
    dp[0, 0] = 0.0
    for i in range(1, n + 1):
        dp[i, 0] = dp[i - 1, 0] - skip_item_pen
        bt[i, 0] = 1
    for j in range(1, m + 1):
        dp[0, j] = dp[0, j - 1] - skip_line_pen
        bt[0, j] = 2

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            sc = dp[i - 1, j] - skip_item_pen
            op = 1
            v = dp[i, j - 1] - skip_line_pen
            if v > sc:
                sc, op = v, 2
            v = dp[i - 1, j - 1] + (float(M1[i - 1, j - 1]) - match_cost)
            if v > sc:
                sc, op = v, 3
            if M2 is not None and j >= 2:
                v = dp[i - 1, j - 2] + (float(M2[i - 1, j - 2]) - match_cost - two_line_pen)
                if v > sc:
                    sc, op = v, 4
            dp[i, j] = sc
            bt[i, j] = op

    pairs: list[tuple[int, int, int, float]] = []
    i, j = n, m
    while i > 0 or j > 0:
        op = int(bt[i, j])
        if op == 1:
            i -= 1
        elif op == 2:
            j -= 1
        elif op == 3:
            pairs.append((i - 1, j - 1, j, float(M1[i - 1, j - 1])))
            i -= 1
            j -= 1
        elif op == 4:
            pairs.append((i - 1, j - 2, j, float(M2[i - 1, j - 2])))
            i -= 1
            j -= 2
        else:
            break
    pairs.reverse()
    return pairs


def _build_line_vecs(
    lines: list[dict], mm: dict[str, str], idf: dict[str, float]
) -> tuple[list[dict[str, float]], list[dict[str, float]]]:
    v1 = []
    texts = []
    for ln in lines:
        t = (ln["translation_en"] or "") + " " + (mm.get(ln["line_id"]) or "")
        texts.append(t)
        v1.append(p3a.vector(t, idf))
    v2 = [p3a.vector(texts[j] + " " + texts[j + 1], idf) for j in range(len(lines) - 1)]
    return v1, v2


def _build_sim_matrices(
    item_vecs: list[dict[str, float]],
    v1: list[dict[str, float]],
    v2: list[dict[str, float]],
) -> tuple[np.ndarray, np.ndarray | None]:
    n, m = len(item_vecs), len(v1)
    M1 = np.zeros((n, m), dtype=np.float32)
    for i, iv in enumerate(item_vecs):
        if not iv:
            continue
        for j, lv in enumerate(v1):
            if lv:
                M1[i, j] = _dot(iv, lv)
    M2 = None
    if m >= 2:
        M2 = np.zeros((n, m - 1), dtype=np.float32)
        for i, iv in enumerate(item_vecs):
            if not iv:
                continue
            for j, lv in enumerate(v2):
                if lv:
                    M2[i, j] = _dot(iv, lv)
    return M1, M2


# --------------------------------------------------------------------------
# Stage 1: ordered-section sandwiched gap alignment
# --------------------------------------------------------------------------
def align_ordered_gaps(
    conn: sqlite3.Connection, idf: dict[str, float], mm: dict[str, str], log
) -> list[tuple]:
    rows_out: list[tuple] = []
    line_type_map = dict(conn.execute("SELECT line_id, line_type FROM sggs_lines"))
    p3a_align = {
        r["item_id"]: dict(r)
        for r in conn.execute(
            "SELECT item_id, line_ids, ang_start, ang_end, shabad_id, raag, writer "
            "FROM alignments WHERE method='p3a:order_dp'"
        )
    }

    unit_specs: list[tuple[str, str, str | None]] = []
    for sec, key in ORDERED_SECTION_KEY.items():
        unit_specs.append((sec, key, None))
    for ch in p3a.hymn_chapters(conn):
        unit_specs.append(("hymns_by_rag", f"p3a:hymns:{ch}", ch))

    stats: Counter = Counter()
    for sec, unit_key, chapter in unit_specs:
        if chapter is None:
            items = [dict(r) for r in conn.execute(
                "SELECT item_id, ordinal, text_en, matchable FROM items "
                "WHERE section=? ORDER BY ordinal", (sec,))]
        else:
            items = [dict(r) for r in conn.execute(
                "SELECT item_id, ordinal, text_en, matchable FROM items "
                "WHERE section=? AND chapter=? ORDER BY ordinal", (sec, chapter))]
        if not items:
            continue
        stream = p3a.stream_for(conn, unit_key, chapter)
        pos_by_lid = {ln["line_id"]: idx for idx, ln in enumerate(stream)}
        n_items = len(items)

        # Find contiguous runs of non-p3a items bounded on both sides by p3a anchors
        i = 0
        while i < n_items:
            if items[i]["item_id"] in p3a_align:
                i += 1
                continue
            j = i
            while j < n_items and items[j]["item_id"] not in p3a_align:
                j += 1
            left_idx = i - 1
            right_idx = j
            if left_idx >= 0 and right_idx < n_items:
                L = p3a_align[items[left_idx]["item_id"]]
                R = p3a_align[items[right_idx]["item_id"]]
                l_lids = json.loads(L["line_ids"])
                r_lids = json.loads(R["line_ids"])
                pL = pos_by_lid.get(l_lids[-1])
                pR = pos_by_lid.get(r_lids[0])
                if pL is not None and pR is not None and pR > pL + 1:
                    gap_lines = stream[pL + 1 : pR]
                    # Filter to matchable non-heading, non-prose items
                    cand_items = [
                        it for it in items[i:j]
                        if it["matchable"] == 1 and not is_barrier(it["text_en"], it["matchable"])
                    ]
                    if cand_items and len(gap_lines) <= MAX_ORDERED_GAP_LINES:
                        # Skip structural headers (line_type=2) when item is a real verse line
                        if len(cand_items) == 1 and len(gap_lines) == 1:
                            item_txt = (cand_items[0]["text_en"] or "").strip()
                            ln0 = gap_lines[0]
                            if line_type_map.get(ln0["line_id"]) == 2 and len(item_txt) > 30:
                                i = j
                                continue
                        elif all(len((it["text_en"] or "").strip()) > 30 for it in cand_items):
                            non_hdr = [
                                ln for ln in gap_lines
                                if line_type_map.get(ln["line_id"]) != 2
                            ]
                            if non_hdr:
                                gap_lines = non_hdr
                        # Single item & single line exact gap
                        item_vecs = [p3a.vector(it["text_en"], idf) for it in cand_items]
                        v1, v2 = _build_line_vecs(gap_lines, mm, idf)
                        M1, M2 = _build_sim_matrices(item_vecs, v1, v2)

                        picked: dict[int, tuple[int, int, float, str]] = {}
                        if len(cand_items) == 1 and len(gap_lines) == 1:
                            sim = float(M1[0, 0])
                            if is_fillable_verse(cand_items[0]["text_en"]):
                                picked[0] = (0, 1, sim, "lexical" if sim >= MIN_ORDER_GAP_SIM else "exact_gap")
                        else:
                            pairs = _global_mono_align(M1, M2)
                            kept = []
                            for ii, ls, le, sim in pairs:
                                if sim >= MIN_ORDER_GAP_SIM:
                                    picked[ii] = (ls, le, sim, "lexical")
                                    kept.append((ii, ls, le, sim))
                            # Exact 1-to-1 sandwiched interior fills within the gap
                            # Including bounded head (from pL+1) and tail (up to pR)
                            anchors = [(-1, -1, 0, 1.0)] + kept + [(len(cand_items), len(gap_lines), len(gap_lines) + 1, 1.0)]
                            for (a_i, _, a_le, _), (b_i, b_ls, _, _) in zip(anchors, anchors[1:]):
                                di = b_i - a_i - 1
                                dj = b_ls - a_le
                                if 1 <= di <= FILL_MAX_GAP and di == dj:
                                    ok = True
                                    for k in range(di):
                                        if not is_fillable_verse(cand_items[a_i + 1 + k]["text_en"]):
                                            ok = False
                                            break
                                    if ok:
                                        for k in range(di):
                                            ii = a_i + 1 + k
                                            lj = a_le + k
                                            if ii not in picked:
                                                picked[ii] = (lj, lj + 1, float(M1[ii, lj]), "exact_gap")

                        for ii, (ls, le, sim, fill) in sorted(picked.items()):
                            it = cand_items[ii]
                            seg = gap_lines[ls:le]
                            lids = [ln["line_id"] for ln in seg]
                            sig = {
                                "unit": "p3b:order_gap",
                                "fill": fill,
                                "stream_unit": unit_key,
                                "anchor_left": items[left_idx]["item_id"],
                                "anchor_right": items[right_idx]["item_id"],
                                "shabad_ids": sorted({ln["shabad_id"] for ln in seg}),
                                "raw_score": round(sim, 4),
                            }
                            rows_out.append((
                                it["item_id"],
                                json.dumps(lids),
                                min(ln["ang"] for ln in seg),
                                max(ln["ang"] for ln in seg),
                                seg[0]["shabad_id"],
                                seg[0]["raag"],
                                seg[0]["writer"],
                                "p3b:order_gap",
                                round(sim, 4),
                                json.dumps(sig),
                            ))
                            stats[(sec, fill)] += 1
            i = j

    log.info("ordered gaps aligned: %d items (%s)", len(rows_out), dict(stats))
    return rows_out


# --------------------------------------------------------------------------
# Stage 2: narrative-section shabad coherence (life & intro)
# --------------------------------------------------------------------------
def _cluster_positions(
    pts: list[tuple[int, float]], barrier_flags: list[bool]
) -> list[list[tuple[int, float]]]:
    """Split sorted (item_idx, score) hits into contiguous clusters without crossing barriers."""
    if not pts:
        return []
    pts = sorted(pts, key=lambda x: x[0])
    clusters: list[list[tuple[int, float]]] = [[pts[0]]]
    for idx, sc in pts[1:]:
        prev_idx = clusters[-1][-1][0]
        if idx - prev_idx > MAX_SEED_GAP or any(barrier_flags[k] for k in range(prev_idx + 1, idx)):
            clusters.append([(idx, sc)])
        else:
            clusters[-1].append((idx, sc))
    return clusters


def align_narrative_coherence(
    conn: sqlite3.Connection, idf: dict[str, float], mm: dict[str, str], log
) -> list[tuple]:
    # Preload fixed alignments (p3a:order_dp and p3b:duplicate)
    fixed_align = {
        r["item_id"]: dict(r)
        for r in conn.execute(
            "SELECT item_id, method, shabad_id, line_ids FROM alignments "
            "WHERE method IN ('p3a:order_dp', 'p3b:duplicate')"
        )
    }
    # Preload top-5 candidates per item
    cands_by_item: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for r in conn.execute("SELECT item_id, shabad_id, score FROM candidates ORDER BY item_id, rank"):
        if r["shabad_id"] and r["score"] >= MIN_CAND_SEED_SCORE:
            cands_by_item[r["item_id"]].append((r["shabad_id"], float(r["score"])))

    # Cache shabad lines (excluding line_type == 2 headers)
    shabad_cache: dict[str, tuple[list[dict], list[dict[str, float]], list[dict[str, float]]]] = {}

    def get_shabad(sid: str):
        hit = shabad_cache.get(sid)
        if hit is not None:
            return hit
        raw = [
            dict(r)
            for r in conn.execute(
                "SELECT line_id, ang, lineno, shabad_id, raag, writer, line_type, translation_en "
                "FROM sggs_lines WHERE shabad_id=? ORDER BY ang, lineno",
                (sid,),
            )
        ]
        # Skip structural headers (line_type=2) and short invocation lines (type=1, <=35 chars)
        filtered = [
            ln for ln in raw
            if ln["line_type"] != 2
            and not (ln["line_type"] == 1 and len((ln["translation_en"] or "")) <= 80)
        ]
        if not filtered:
            filtered = raw
        v1, v2 = _build_line_vecs(filtered, mm, idf)
        shabad_cache[sid] = (filtered, v1, v2)
        return shabad_cache[sid]

    chapters = [
        (r["section"], r["chapter"])
        for r in conn.execute(
            "SELECT section, chapter FROM items WHERE section IN ('life', 'intro') "
            "GROUP BY section, chapter ORDER BY MIN(ordinal)"
        )
    ]

    all_accepted_rows: list[tuple] = []
    block_counter = 0
    stats: Counter = Counter()

    for sec, ch in chapters:
        items = [
            dict(r)
            for r in conn.execute(
                "SELECT item_id, ordinal, text_en, matchable FROM items "
                "WHERE section=? AND chapter=? ORDER BY ordinal",
                (sec, ch),
            )
        ]
        if not items:
            continue
        n_items = len(items)
        is_p3a = [
            items[i]["item_id"] in fixed_align and fixed_align[items[i]["item_id"]]["method"] == "p3a:order_dp"
            for i in range(n_items)
        ]
        is_dup = [
            items[i]["item_id"] in fixed_align and fixed_align[items[i]["item_id"]]["method"] == "p3b:duplicate"
            for i in range(n_items)
        ]
        barrier_flags = [
            is_p3a[i] or is_barrier(items[i]["text_en"], items[i]["matchable"])
            for i in range(n_items)
        ]
        item_vecs = [
            {} if barrier_flags[i] else p3a.vector(items[i]["text_en"], idf)
            for i in range(n_items)
        ]

        # Collect seed positions per shabad from fuzzy candidates + duplicate alignments
        shabad_seeds: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for i in range(n_items):
            if barrier_flags[i]:
                continue
            iid = items[i]["item_id"]
            if is_dup[i]:
                shabad_seeds[fixed_align[iid]["shabad_id"]].append((i, 0.90))
                continue
            seen_sid = set()
            for sid, sc in cands_by_item.get(iid, []):
                if sid not in seen_sid:
                    seen_sid.add(sid)
                    shabad_seeds[sid].append((i, sc))

        candidate_blocks: list[dict] = []
        for sid, pts in shabad_seeds.items():
            # Deduplicate by item index keeping max score
            best_by_idx: dict[int, float] = {}
            for idx, sc in pts:
                if sc > best_by_idx.get(idx, -1.0):
                    best_by_idx[idx] = sc
            uniq_pts = sorted(best_by_idx.items())
            for cluster in _cluster_positions(uniq_pts, barrier_flags):
                if len(cluster) < 2:
                    continue
                shab_lines, v1, v2 = get_shabad(sid)
                if not shab_lines:
                    continue
                c_lo = cluster[0][0]
                c_hi = cluster[-1][0]
                # Expand window up to len(shab_lines) items each way, stopping at barriers
                pad = min(max(len(shab_lines), 8), 40)
                w_lo = c_lo
                while w_lo > 0 and (c_lo - w_lo) < pad and not barrier_flags[w_lo - 1]:
                    w_lo -= 1
                w_hi = c_hi
                while w_hi + 1 < n_items and (w_hi - c_hi) < pad and not barrier_flags[w_hi + 1]:
                    w_hi += 1

                win_indices = list(range(w_lo, w_hi + 1))
                # Exclude duplicate items from replacement later, but include their vectors for DP
                win_vecs = [item_vecs[k] for k in win_indices]
                M1, M2 = _build_sim_matrices(win_vecs, v1, v2)
                pairs = _local_sw_align(M1, M2)
                if not pairs:
                    continue

                # Trim weak outer ends so block starts/ends on genuine lexical anchors
                kept = [(ii, ls, le, sim) for ii, ls, le, sim in pairs if sim >= LEX_KEEP_MIN]
                if len(kept) < 2:
                    continue

                # Check block quality BEFORE filling
                sims = [sim for _, _, _, sim in kept]
                n_lex = len(kept)
                n_strong = sum(1 for s in sims if s >= 0.40)
                mean_sim = sum(sims) / n_lex
                sum_sim = sum(sims)
                distinct_terms: set[str] = set()
                for ii, ls, le, _ in kept:
                    iv = win_vecs[ii]
                    for j in range(ls, le):
                        distinct_terms.update(_shared_terms(iv, v1[j]))

                distinct_item_texts = {
                    (items[win_indices[ii]]["text_en"] or "").strip().lower()
                    for ii, _, _, _ in kept
                }
                ok_quality = (
                    (n_lex == 2 and min(sims) >= 0.35 and mean_sim >= 0.50
                     and len(distinct_terms) >= 4)
                    or (n_lex == 3 and mean_sim >= 0.38 and sum_sim >= 1.14
                        and len(distinct_item_texts) >= 2)
                    or (n_lex >= 4 and sum_sim >= 1.15)
                )
                if not ok_quality:
                    continue
                if len(distinct_terms) < 3 and sum_sim < 1.25:
                    continue

                # Build assignments map over global item indices
                assigned: dict[int, tuple[int, int, float, str]] = {}
                for ii, ls, le, sim in kept:
                    assigned[win_indices[ii]] = (ls, le, sim, "lexical")

                # Only fill uncorroborated gap/head/tail lines when n_lex >= 3
                if n_lex >= 3:
                    # Interior sandwiched 1-to-1 gap fills
                    for (a_ii, _, a_le, _), (b_ii, b_ls, _, _) in zip(kept, kept[1:]):
                        a_g = win_indices[a_ii]
                        b_g = win_indices[b_ii]
                        di = b_g - a_g - 1
                        dj = b_ls - a_le
                        if 1 <= di <= FILL_MAX_GAP and di == dj:
                            if all(
                                not barrier_flags[a_g + 1 + k]
                                and is_fillable_verse(items[a_g + 1 + k]["text_en"])
                                for k in range(di)
                            ):
                                for k in range(di):
                                    g_idx = a_g + 1 + k
                                    lj = a_le + k
                                    if g_idx not in assigned:
                                        sim = float(_dot(item_vecs[g_idx], v1[lj]))
                                        assigned[g_idx] = (lj, lj + 1, sim, "sandwiched")

                    # Conservative exact head fill (only when bounded immediately by a barrier)
                    first_g = win_indices[kept[0][0]]
                    first_ls = kept[0][1]
                    if 1 <= first_ls <= HEAD_TAIL_MAX and first_g - first_ls == w_lo:
                        if w_lo == 0 or barrier_flags[w_lo - 1]:
                            if all(is_fillable_verse(items[w_lo + k]["text_en"]) for k in range(first_ls)):
                                for k in range(first_ls):
                                    g_idx = w_lo + k
                                    if g_idx not in assigned:
                                        sim = float(_dot(item_vecs[g_idx], v1[k]))
                                        assigned[g_idx] = (k, k + 1, sim, "head_exact")

                    # Conservative exact tail fill (only when bounded immediately by a barrier)
                    last_g = win_indices[kept[-1][0]]
                    last_le = kept[-1][2]
                    rem_lines = len(shab_lines) - last_le
                    if 1 <= rem_lines <= HEAD_TAIL_MAX and last_g + rem_lines == w_hi:
                        if w_hi + 1 == n_items or barrier_flags[w_hi + 1]:
                            if all(
                                is_fillable_verse(items[last_g + 1 + k]["text_en"])
                                for k in range(rem_lines)
                            ):
                                for k in range(rem_lines):
                                    g_idx = last_g + 1 + k
                                    lj = last_le + k
                                    if g_idx not in assigned:
                                        sim = float(_dot(item_vecs[g_idx], v1[lj]))
                                        assigned[g_idx] = (lj, lj + 1, sim, "tail_exact")

                # Skip duplicate items from being overwritten (they remain p3b:duplicate)
                writable = {g: val for g, val in assigned.items() if not is_dup[g] and not is_p3a[g]}
                if not writable:
                    continue

                block_score = sum(max(0.0, s - 0.10) for s in sims) + 0.04 * (len(assigned) - n_lex)
                candidate_blocks.append({
                    "sid": sid,
                    "shab_lines": shab_lines,
                    "assigned": writable,
                    "all_span": (min(assigned), max(assigned)),
                    "n_lex": n_lex,
                    "mean_sim": mean_sim,
                    "sum_sim": sum_sim,
                    "block_score": block_score,
                    "ang_start": shab_lines[0]["ang"],
                })

        # Greedy non-overlapping selection by block_score descending
        candidate_blocks.sort(
            key=lambda b: (-b["block_score"], -b["n_lex"], b["ang_start"], b["sid"])
        )
        claimed: set[int] = set()
        for blk in candidate_blocks:
            g_indices = set(blk["assigned"].keys())
            if g_indices & claimed:
                continue
            claimed.update(g_indices)
            block_counter += 1
            bid = f"{sec}.{ch}.{blk['sid']}.{block_counter:04d}"
            shab_lines = blk["shab_lines"]
            for g_idx, (ls, le, sim, fill) in sorted(blk["assigned"].items()):
                it = items[g_idx]
                seg = shab_lines[ls:le]
                lids = [ln["line_id"] for ln in seg]
                sig = {
                    "unit": "p3b:coherence",
                    "fill": fill,
                    "block_id": bid,
                    "block_size": len(blk["assigned"]),
                    "block_lex": blk["n_lex"],
                    "block_mean": round(blk["mean_sim"], 4),
                    "shabad_ids": sorted({ln["shabad_id"] for ln in seg}),
                    "raw_score": round(sim, 4),
                }
                all_accepted_rows.append((
                    it["item_id"],
                    json.dumps(lids),
                    min(ln["ang"] for ln in seg),
                    max(ln["ang"] for ln in seg),
                    seg[0]["shabad_id"],
                    seg[0]["raag"],
                    seg[0]["writer"],
                    "p3b:coherence",
                    round(sim, 4),
                    json.dumps(sig),
                ))
                stats[(sec, fill)] += 1
            stats[(sec, "blocks")] += 1

    log.info(
        "narrative coherence done: %d items across %d blocks (%s)",
        len(all_accepted_rows),
        block_counter,
        dict(stats),
    )
    return all_accepted_rows


def run_coherence(conn: sqlite3.Connection, log) -> None:
    idf = p3a.load_idf(conn, log)
    mm = _load_mm_map(conn)
    log.info("coherence pass: loaded %d Manmohan translations", len(mm))
    order_rows = align_ordered_gaps(conn, idf, mm, log)
    coh_rows = align_narrative_coherence(conn, idf, mm, log)

    # Guard against any accidental overlap (narrative never touches ordered sections)
    seen = set()
    rows = []
    for r in order_rows + coh_rows:
        if r[0] in seen:
            continue
        seen.add(r[0])
        rows.append(r)

    with conn:
        conn.execute(
            "DELETE FROM alignments WHERE method IN ('p3b:coherence', 'p3b:order_gap')"
        )
        conn.executemany(
            "INSERT OR REPLACE INTO alignments(item_id, line_ids, ang_start, ang_end, "
            "shabad_id, raag, writer, method, score, signals) VALUES(?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
    log.info(
        "alignments updated: +%d p3b:order_gap, +%d p3b:coherence",
        len(order_rows),
        len(coh_rows),
    )
