"""Phase 3a - deterministic order alignment of ordered sections to SGGS.

Each ordered stream (Japji, Asa ki War, Rahiras, Sohila, Additional Sloks,
Twelve Months, and each Hymns-by-Rag chapter) is aligned to its SGGS candidate
line stream with a monotonic dynamic program.  An item may align to a contiguous
span of 1..K SGGS lines; items and lines may be skipped (narrative prose, lines
Macauliffe did not translate, OCR noise).

Scoring: IDF-weighted token cosine between the Macauliffe block and the SGGS
line, using BOTH Sant Singh Khalsa and Bhai Manmohan Singh English translations
(concatenated per line).  Order is enforced by the DP itself.

Task keys:
  p3a:japji, p3a:asa_ki_war, p3a:rahiras, p3a:sohila, p3a:additional_sloks,
  p3a:twelve_months, p3a:hymns:<chapter>, p3a:verify
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter

import numpy as np

from common import (OUTPUT_DIR, REVIEW_DIR, WORK_DIR, atomic_write_json,
                    atomic_write_text, utcnow)

PHASE_NO = 3
TASKS_FIXED = ["p3a:japji", "p3a:asa_ki_war", "p3a:rahiras", "p3a:sohila",
               "p3a:additional_sloks", "p3a:twelve_months"]
VERIFY_KEY = "p3a:verify"

K_MAX = 3
MIN_SPAN_SCORE = 0.09
MATCH_COST = 0.025
GAP_PEN = 0.004

STOPWORDS = set("""
a an the and or but if of to in on at by for with from as is are was were be been
being am do does did done have has had having i me my mine we us our ours you your
yours he him his she her hers it its they them their theirs this that these those
there here then than so such not no nor too very can will shall should would could
may might must about into over after before upon also even only ever never all any
some more most other own same o oh s t d ll m re ve
""".split())

VARIANTS = {
    "thee": "you", "thou": "you", "thy": "you", "thine": "you", "ye": "you",
    "your": "you", "yours": "you", "yourself": "you",
    "hath": "have", "hast": "have", "saith": "say", "sayeth": "say",
    "says": "say", "doth": "do", "doeth": "do", "art": "are", "unto": "to",
    "mammon": "maya", "shalt": "will", "wilt": "will", "0": "o",
    "devil": "evil", "trinity": "three", "creator": "create", "created": "create",
    "creation": "create", "creates": "create", "making": "make", "maker": "make",
    "meditation": "meditate", "meditating": "meditate", "meditateth": "meditate",
    "meditates": "meditate", "meditated": "meditate", "meditatest": "meditate",
    "worshipping": "worship", "worshipper": "worship", "worshippeth": "worship",
    "praising": "praise", "praises": "praise", "praised": "praise",
    "singing": "sing", "sings": "sing", "singeth": "sing", "sang": "sing",
    "repeating": "repeat", "repeateth": "repeat", "repeats": "repeat",
    "remembering": "remember", "remembereth": "remember", "remembers": "remember",
    "obtaining": "obtain", "obtaineth": "obtain", "obtains": "obtain",
    "knowing": "know", "knoweth": "know", "knows": "know", "known": "know",
    "giving": "give", "giveth": "give", "giver": "give", "gives": "give",
    "dwelling": "dwell", "dwelleth": "dwell", "dwells": "dwell",
    "suffering": "suffer", "suffereth": "suffer", "suffers": "suffer",
    "serving": "serve", "serveth": "serve", "servant": "serve", "servants": "serve",
    "souls": "soul", "worlds": "world", "hearts": "heart", "minds": "mind",
    "lives": "life", "days": "day", "nights": "night", "gods": "god",
    "lords": "lord", "gurus": "guru", "saints": "saint", "sages": "sage",
    "sins": "sin", "sinners": "sin", "blessed": "bless", "blessing": "bless",
    "blessings": "bless", "blesseth": "bless", "liberated": "liberate",
    "liberation": "liberate", "emancipated": "emancipate", "emancipation": "emancipate",
    "absorbed": "absorb", "absorption": "absorb", "destroyed": "destroy",
    "destroyer": "destroy", "destruction": "destroy", "obtained": "obtain",
    "attained": "attain", "attaineth": "attain", "attachments": "attachment",
    "attached": "attach", "desires": "desire", "desireth": "desire",
    "falsehood": "false", "falsely": "false", "truthful": "true", "truth": "true",
    "truly": "true", "wicked": "wickedness", "sufferings": "suffering",
    "countless": "countless", "numerous": "many", "various": "many",
    "wondrous": "wonder", "wonderful": "wonder", "infinite": "endless",
    "limitless": "endless", "boundless": "endless", "fearless": "fearless",
    "fear": "fear", "fears": "fear", "name": "name", "names": "name",
    "naam": "name", "shabad": "word", "bani": "word", "hymns": "hymn",
    "hymn": "hymn", "kirtan": "praise", "sangat": "congregation",
    "gurmukh": "gurmukh", "manmukh": "manmukh", "guru": "guru", "satguru": "guru",
}

TOKEN_RE = re.compile(r"[a-z]+")
_SUFFIXES = ("ing", "eth", "est", "ed", "ly")


def _stem(w: str) -> str:
    if len(w) <= 3:
        return w
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("es") and (w.endswith(("ses", "xes", "zes", "ches", "shes"))):
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    for suf in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    return w


def tokenize(text: str | None) -> list[str]:
    if not text:
        return []
    out = []
    for w in TOKEN_RE.findall(text.lower()):
        if w in STOPWORDS:
            continue
        w = VARIANTS.get(w, w)
        w = _stem(w)
        if len(w) < 2 or w in STOPWORDS:
            continue
        out.append(w)
    return out


_IDF_CACHE: dict | None = None


def load_idf(conn: sqlite3.Connection, log) -> dict[str, float]:
    global _IDF_CACHE
    if _IDF_CACHE is not None:
        return _IDF_CACHE
    n = conn.execute("SELECT COUNT(*) FROM sggs_lines").fetchone()[0]
    path = WORK_DIR / "idf.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("n") == n and data.get("version") == 3:
                _IDF_CACHE = data["idf"]
                return _IDF_CACHE
        except Exception:  # noqa: BLE001
            pass
    df: Counter = Counter()
    for (txt,) in conn.execute("SELECT translation_en FROM sggs_lines"):
        df.update(set(tokenize(txt)))
    for (txt,) in conn.execute(
            "SELECT text FROM sggs_translations WHERE source='manmohan_en'"):
        df.update(set(tokenize(txt)))
    idf = {t: math.log((n + 1) / (c + 0.5)) for t, c in df.items()}
    idf["\x00"] = 1.0
    atomic_write_json(path, {"n": n, "version": 3, "idf": idf})
    log.info("idf built: %d terms", len(idf))
    _IDF_CACHE = idf
    return idf


_VEC_CACHE: dict[str, dict[str, float]] = {}


def vector(text: str | None, idf: dict[str, float]) -> dict[str, float]:
    key = text or ""
    hit = _VEC_CACHE.get(key)
    if hit is not None:
        return hit
    counts = Counter(tokenize(key))
    unk = idf.get("\x00", 1.0)
    raw = {t: (1.0 + math.log(c)) * idf.get(t, unk) for t, c in counts.items()}
    norm = math.sqrt(sum(w * w for w in raw.values())) or 1.0
    v = {t: w / norm for t, w in raw.items()}
    if len(_VEC_CACHE) < 80000:
        _VEC_CACHE[key] = v
    return v


# --------------------------------------------------------------------------
# SGGS raag mapping + streams
# --------------------------------------------------------------------------
RAG_MAP = {
    "SRI RAG": "Siree Raag", "MAJH": "Raag Maajh", "GAURI": "Raag Gauree",
    "ASA": "Raag Aasaa", "GUJARI": "Raag Gujri", "DEVGANDHARI": "Raag Dayv Gandhaaree",
    "BIHAGRA": "Raag Bihaagraa", "WADHANS": "Raag Vadhans", "SORATH": "Raag Sorath",
    "DHANASARI": "Raag Dhanaasree", "JAITSARI": "Raag Jaithsree", "TODI": "Raag Todee",
    "BAIRARI": "Raag Bairaaree", "TILANG": "Raag Tilang", "SUHI": "Raag Soohee",
    "BILAWAL": "Raag Bilaaval", "GAUND": "Raag Gond", "RAMKALI": "Raag Raamkalee",
    "NAT": "Raag Nat Naaraayan", "MALIGAURA": "Raag Maalee Gauraa",
    "MARU": "Raag Maaroo", "TUKHARI": "Raag Tukhaari", "KEDARA": "Raag Kaydaaraa",
    "BHAIRO": "Raag Bhairao", "BASANT": "Raag Basant", "SARANG": "Raag Saarang",
    "MALAR": "Raag Malaar", "KANRA": "Raag Kaanraa", "KALIAN": "Raag Kalyaan",
    "PRABHATI": "Raag Prabhaatee", "JAIJAWANTI": "Raag Jaijaavantee",
}
M1 = "Guru Nanak Dev Ji"


def _lines(conn, sql, params=()):
    return [dict(r) for r in conn.execute(
        "SELECT line_id, ang, lineno, shabad_id, raag, writer, translation_en "
        "FROM sggs_lines " + sql, params)]


def stream_for(conn, key: str, chapter: str | None = None):
    if key == "p3a:japji":
        return _lines(conn, "WHERE raag='Jap' ORDER BY ang, line_id")
    if key == "p3a:asa_ki_war":
        return _lines(conn, "WHERE ang BETWEEN 462 AND 475 ORDER BY ang, line_id")
    if key == "p3a:rahiras":
        return _lines(conn, "WHERE raag IN ('So Dar','So Purakh') ORDER BY ang, line_id")
    if key == "p3a:sohila":
        return _lines(conn, "WHERE raag='Sohila' ORDER BY ang, line_id")
    if key == "p3a:additional_sloks":
        return _lines(conn, "WHERE raag='Salok Vaaran Thay Vadheek' ORDER BY ang, line_id")
    if key == "p3a:twelve_months":
        return _lines(conn, "WHERE raag='Raag Tukhaari' AND writer=? ORDER BY ang, line_id",
                      (M1,))
    if key.startswith("p3a:hymns:"):
        ch = key[len("p3a:hymns:"):]
        row = conn.execute(
            "SELECT rag_hint, composition_hint FROM items WHERE section='hymns_by_rag' "
            "AND chapter=? ORDER BY ordinal LIMIT 1", (ch,)).fetchone()
        if row is None:
            raise RuntimeError(f"unknown hymns chapter {ch}")
        rag = RAG_MAP.get((row["rag_hint"] or "").upper())
        if not rag:
            raise RuntimeError(f"no SGGS raag mapping for {ch} ({row['rag_hint']})")
        if (row["composition_hint"] or "").lower() in ("ki war", "vaar"):
            return _lines(conn, "WHERE raag=? AND writer IN (?,?,?,?,?) ORDER BY ang, line_id",
                          (rag, M1, "Guru Angad Dev Ji", "Guru Amardas Ji",
                           "Guru Ramdas Ji", "Guru Arjan Dev Ji"))
        return _lines(conn, "WHERE raag=? AND writer=? ORDER BY ang, line_id", (rag, M1))
    raise KeyError(key)


def items_for(conn, key: str):
    if key.startswith("p3a:hymns:"):
        ch = key[len("p3a:hymns:"):]
        rows = conn.execute(
            "SELECT item_id, text_en, duplicate_of, line_start, line_end FROM items "
            "WHERE section='hymns_by_rag' AND chapter=? ORDER BY ordinal", (ch,)).fetchall()
    elif key == "p3a:twelve_months":
        rows = conn.execute(
            "SELECT item_id, text_en, duplicate_of, line_start, line_end FROM items "
            "WHERE section='life' AND chapter='ch11' AND line_start BETWEEN 12279 AND 12700 "
            "ORDER BY ordinal").fetchall()
    else:
        section = {"p3a:japji": "japji", "p3a:asa_ki_war": "asa_ki_war",
                   "p3a:rahiras": "rahiras", "p3a:sohila": "sohila",
                   "p3a:additional_sloks": "additional_sloks"}[key]
        rows = conn.execute(
            "SELECT item_id, text_en, duplicate_of, line_start, line_end FROM items "
            "WHERE section=? ORDER BY ordinal", (section,)).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------
# registration / dispatch
# --------------------------------------------------------------------------
def hymn_chapters(conn) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT chapter FROM items WHERE section='hymns_by_rag' "
        "GROUP BY chapter ORDER BY MIN(ordinal)")]


def all_keys(conn) -> list[str]:
    keys = list(TASKS_FIXED)
    keys += [f"p3a:hymns:{ch}" for ch in hymn_chapters(conn)]
    keys.append(VERIFY_KEY)
    return keys


def register(conn: sqlite3.Connection) -> None:
    now = utcnow()
    # only register after phase 2 items exist
    if conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0:
        return
    conn.executemany(
        "INSERT OR IGNORE INTO tasks(phase, unit_key, status, attempts, updated_at) "
        "VALUES(?, ?, 'pending', 0, ?)", [(PHASE_NO, k, now) for k in all_keys(conn)])
    conn.commit()


def run_unit(conn: sqlite3.Connection, unit_key: str, log) -> None:
    if unit_key == VERIFY_KEY:
        verify(conn, log)
    else:
        run_stream(conn, unit_key, log)


# --------------------------------------------------------------------------
# DP alignment
# --------------------------------------------------------------------------
def align(items: list[dict], stream: list[dict], idf: dict[str, float],
          log=None) -> dict[int, tuple[int, int, float]]:
    """Return {item_index: (start_idx, end_idx_exclusive, score)}."""
    n, m = len(items), len(stream)
    if n == 0 or m == 0:
        return {}
    # stream postings per token
    post_idx: dict[str, list[int]] = {}
    post_w: dict[str, list[float]] = {}
    for j, line in enumerate(stream):
        txt = (line.get("translation_en") or "")
        if line.get("_mm"):
            txt = txt + " " + line["_mm"]
        v = vector(txt, idf)
        for t, w in v.items():
            post_idx.setdefault(t, []).append(j)
            post_w.setdefault(t, []).append(w)
    post = {t: (np.array(post_idx[t], dtype=np.int32),
                np.array(post_w[t], dtype=np.float32)) for t in post_idx}

    S = np.zeros((n, m), dtype=np.float32)
    for i, it in enumerate(items):
        v = vector(it["text_en"], idf)
        for t, w in v.items():
            p = post.get(t)
            if p is not None:
                S[i, p[0]] += w * p[1]
    # cumulative sums for mean-over-span scores
    cs = np.zeros((n, m + 1), dtype=np.float32)
    np.cumsum(S, axis=1, out=cs[:, 1:])

    neg = -1e9
    dp = np.zeros((n + 1, m + 1), dtype=np.float64)
    dp[0, 1:] = -GAP_PEN * np.arange(1, m + 1)
    bp = np.zeros((n + 1, m + 1), dtype=np.uint8)

    for i in range(1, n + 1):
        row_cs = cs[i - 1]
        # base[j] = best transition into (i, j) other than skipping line j
        base = dp[i - 1].copy()           # skip item (bp=0)
        base_type = np.zeros(m + 1, dtype=np.uint8)
        for k in range(1, K_MAX + 1):
            if k > m:
                break
            span = (row_cs[k:] - row_cs[:-k]) / k
            valid = span >= MIN_SPAN_SCORE
            cand = np.where(valid, dp[i - 1, : m + 1 - k] + span - MATCH_COST, neg)
            pos = np.arange(k, m + 1)
            better = cand > base[k:]
            if better.any():
                upd = pos[better]
                base[upd] = cand[better]
                base_type[upd] = k + 1  # codes: 0=skip item, 1=skip line, 2..=span length k+1
        # running max with gap penalty for skipping stream lines
        out = np.empty(m + 1, dtype=np.float64)
        out_type = np.empty(m + 1, dtype=np.uint8)
        b0 = base[0]
        out[0] = b0
        out_type[0] = base_type[0]
        left = b0
        for j in range(1, m + 1):
            cand = left - GAP_PEN
            bj = base[j]
            if cand > bj:
                out[j] = cand
                out_type[j] = 1
                left = cand
            else:
                out[j] = bj
                out_type[j] = base_type[j]
                left = bj
        dp[i] = out
        bp[i] = out_type

    # traceback
    spans = {}
    i, j = n, m
    while i > 0 and j > 0:
        b = int(bp[i, j])
        if b == 0:
            i -= 1
        elif b == 1:
            j -= 1
        else:
            k = b - 1
            start, end = j - k, j
            score = float((cs[i - 1][end] - cs[i - 1][start]) / k)
            spans[i - 1] = (start, end, score)
            i -= 1
            j -= k
    return spans, S


def attach_gaps(n: int, m: int, S: np.ndarray, spans: dict,
                min_score: float = MIN_SPAN_SCORE) -> dict:
    """Attach unaligned items to the best local span between their neighbours.

    Some compositions (e.g. Chhant) translate one SGGS line as several short
    paragraphs; the strict monotonic DP cannot map 2+ items onto one line, so
    these gap items are attached allowing overlap with neighbouring spans.
    """
    aligned = sorted(spans)
    extra = {}
    for i in range(n):
        if i in spans:
            continue
        prevs = [a for a in aligned if a < i]
        nexts = [a for a in aligned if a > i]
        lo = spans[prevs[-1]][1] - 1 if prevs else 0
        hi = spans[nexts[0]][0] + 1 if nexts else m
        lo = max(0, lo)
        hi = min(m, hi)
        best = None
        for s in range(lo, hi):
            for k in range(1, K_MAX + 1):
                e = s + k
                if e > hi:
                    break
                sc = float(S[i, s:e].mean())
                if sc >= min_score and (best is None or sc > best[2]):
                    best = (s, e, sc)
        if best is not None:
            extra[i] = best
    out = dict(spans)
    out.update(extra)
    return out


def _manmohan_map(conn, line_ids):
    out = {}
    q = "SELECT line_id, text FROM sggs_translations WHERE source='manmohan_en' AND line_id IN (%s)" % (
        ",".join("?" * len(line_ids)))
    for lid, txt in conn.execute(q, line_ids):
        out[lid] = txt or ""
    return out


def _write_alignments(conn, items, stream, spans, method, unit_key):
    rows = []
    for i, (start, end, score) in spans.items():
        it = items[i]
        seg = stream[start:end]
        lids = [s["line_id"] for s in seg]
        angs = [s["ang"] for s in seg]
        shabads = []
        for s in seg:
            if s["shabad_id"] not in shabads:
                shabads.append(s["shabad_id"])
        signals = {"k": end - start, "span_score": round(score, 4),
                   "shabad_ids": shabads, "stream_pos": [start, end],
                   "unit": unit_key}
        rows.append((it["item_id"], json.dumps(lids), min(angs), max(angs),
                     seg[0]["shabad_id"], seg[0]["raag"], seg[0]["writer"],
                     method, round(score, 4), json.dumps(signals)))
    with conn:
        ids = [it["item_id"] for it in items]
        conn.executemany("DELETE FROM alignments WHERE item_id=?", [(x,) for x in ids])
        conn.executemany(
            "INSERT INTO alignments(item_id, line_ids, ang_start, ang_end, shabad_id, "
            "raag, writer, method, score, signals) VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    return rows


def run_stream(conn: sqlite3.Connection, key: str, log) -> None:
    idf = load_idf(conn, log)
    items = items_for(conn, key)
    stream = stream_for(conn, key)
    offset = 0
    if key.startswith("p3a:hymns:"):
        # continue after the last line aligned by an earlier chapter of the same rag
        ch = key[len("p3a:hymns:"):]
        rag_row = conn.execute(
            "SELECT rag_hint FROM items WHERE section='hymns_by_rag' AND chapter=? "
            "ORDER BY ordinal LIMIT 1", (ch,)).fetchone()
        same_rag_chapters = [r[0] for r in conn.execute(
            "SELECT chapter FROM items WHERE section='hymns_by_rag' "
            "AND rag_hint=? GROUP BY chapter ORDER BY MIN(ordinal)", (rag_row["rag_hint"],))]
        pos = {s["line_id"]: j for j, s in enumerate(stream)}
        prior = same_rag_chapters[: same_rag_chapters.index(ch)]
        max_pos = -1
        for pch in prior:
            for (lids,) in conn.execute(
                    "SELECT a.line_ids FROM alignments a JOIN items it ON it.item_id=a.item_id "
                    "WHERE it.section='hymns_by_rag' AND it.chapter=?", (pch,)):
                for lid in json.loads(lids):
                    j = pos.get(lid)
                    if j is not None and j > max_pos:
                        max_pos = j
        offset = max_pos + 1
    sub = stream[offset:]
    # attach Manmohan English to stream rows for richer matching
    mm = _manmohan_map(conn, [s["line_id"] for s in sub])
    for s in sub:
        s["_mm"] = mm.get(s["line_id"], "")
    # alignable items only (skip external quotes)
    spans_local, S = align(items, sub, idf, log)
    before = len(spans_local)
    spans_local = attach_gaps(len(items), len(sub), S, spans_local)
    n_gap = len(spans_local) - before
    spans = {}
    for i, (a, b, sc) in spans_local.items():
        spans[i] = (a + offset, b + offset, sc)
    rows = _write_alignments(conn, items, stream, spans, "p3a:order_dp", key)
    log.info("%s: %d/%d items aligned (%d gap-attached; %d stream lines, offset=%d) -> "
             "%d SGGS lines", key, len(rows), len(items), n_gap, len(stream), offset,
             len({l for r in rows for l in json.loads(r[1])}))


# --------------------------------------------------------------------------
# projections + verification
# --------------------------------------------------------------------------
def write_projection(conn) -> None:
    out = []
    for r in conn.execute(
            "SELECT a.item_id, a.line_ids, a.ang_start, a.ang_end, a.shabad_id, a.raag, "
            "a.writer, a.method, a.score, a.signals, i.section, i.chapter, i.ordinal "
            "FROM alignments a JOIN items i ON i.item_id=a.item_id ORDER BY i.ordinal"):
        d = dict(r)
        d["line_ids"] = json.loads(d["line_ids"])
        d["signals"] = json.loads(d["signals"]) if d["signals"] else None
        out.append(json.dumps(d, ensure_ascii=False))
    atomic_write_text(OUTPUT_DIR / "alignments.jsonl", "\n".join(out) + "\n")


def verify(conn: sqlite3.Connection, log) -> None:
    problems = []
    n = conn.execute("SELECT COUNT(*) FROM alignments").fetchone()[0]
    if n == 0:
        raise RuntimeError("no alignments")
    # every aligned item exists; line_ids valid
    valid_ids = {r[0] for r in conn.execute("SELECT line_id FROM sggs_lines")}
    bad = 0
    for r in conn.execute("SELECT line_ids FROM alignments"):
        for lid in json.loads(r[0]):
            if lid not in valid_ids:
                bad += 1
    if bad:
        problems.append(f"{bad} invalid SGGS line ids in alignments")
    # fixtures (structural): mool mantra
    fx = conn.execute(
        "SELECT a.line_ids, a.ang_start FROM alignments a JOIN items i ON i.item_id=a.item_id "
        "WHERE i.section='japji' ORDER BY i.ordinal LIMIT 1").fetchone()
    if not fx or "A0001-001" not in json.loads(fx["line_ids"]):
        problems.append(f"Japji item 1 did not align to A0001-001: {dict(fx) if fx else None}")
    # Asa ki War opening item line 17230
    fx2 = conn.execute(
        "SELECT a.ang_start, a.ang_end, a.raag, a.writer FROM alignments a "
        "JOIN items i ON i.item_id=a.item_id WHERE i.section='asa_ki_war' "
        "AND i.line_start<=17230 AND i.line_end>=17230").fetchone()
    if not fx2 or not (462 <= fx2["ang_start"] <= 475):
        problems.append(f"Asa ki War line 17230 not aligned into Ang 462-475: "
                        f"{dict(fx2) if fx2 else None}")

    # report
    L = ["# Gate 3a - ordered alignment report", "",
         f"Aligned items: **{n}**", "",
         "## Coverage by stream", "",
         "| stream | items | aligned | % | SGGS lines used |", "|---|---|---|---|---|"]
    rows = list(conn.execute(
        "SELECT i.section, i.chapter, COUNT(*) AS total, "
        "SUM(CASE WHEN a.item_id IS NOT NULL THEN 1 ELSE 0 END) AS aligned "
        "FROM items i LEFT JOIN alignments a ON a.item_id=i.item_id "
        "WHERE i.section IN ('japji','asa_ki_war','rahiras','sohila','hymns_by_rag',"
        "'additional_sloks') OR (i.section='life' AND i.chapter='ch11' "
        "AND i.line_start BETWEEN 12279 AND 12700) "
        "GROUP BY i.section, i.chapter ORDER BY MIN(i.ordinal)"))
    for r in rows:
        lids = set()
        for (lj,) in conn.execute(
                "SELECT a.line_ids FROM alignments a JOIN items i ON i.item_id=a.item_id "
                "WHERE i.section=? AND i.chapter=?", (r["section"], r["chapter"])):
            lids.update(json.loads(lj))
        pct = 100.0 * (r["aligned"] or 0) / r["total"]
        L.append(f"| {r['section']}:{r['chapter']} | {r['total']} | {r['aligned']} | "
                 f"{pct:.1f}% | {len(lids)} |")
    L += ["", "## Samples", ""]
    for sec, chap in (("japji", "main"), ("asa_ki_war", "main"), ("sohila", "main"),
                      ("rahiras", "main"), ("additional_sloks", "main"),
                      ("life", "ch11")):
        L.append(f"### {sec}:{chap}")
        for r in conn.execute(
                "SELECT a.item_id, a.ang_start, a.ang_end, a.raag, a.writer, a.shabad_id, "
                "a.score, a.line_ids, i.text_en FROM alignments a JOIN items i "
                "ON i.item_id=a.item_id WHERE i.section=? AND i.chapter=? "
                "ORDER BY i.ordinal LIMIT 6", (sec, chap)):
            L.append(f"- `{r['item_id']}` -> Ang {r['ang_start']}-{r['ang_end']} "
                     f"{r['raag']} / {r['writer']} / shabad {r['shabad_id']} "
                     f"score={r['score']} lines={json.loads(r['line_ids'])}")
            L.append(f"  - MAC: {r['text_en'][:150]!r}")
            first = json.loads(r["line_ids"])[0]
            tr = conn.execute("SELECT translation_en FROM sggs_lines WHERE line_id=?",
                              (first,)).fetchone()
            L.append(f"  - SGGS: {(tr['translation_en'] or '')[:150]!r}")
        L.append("")
    L += ["## Fixture checks", ""]
    L += [f"- FAIL: {p}" for p in problems] or ["All fixture checks passed."]
    atomic_write_text(REVIEW_DIR / "gate3a_alignment.md", "\n".join(L) + "\n")
    write_projection(conn)
    if problems:
        raise RuntimeError("phase 3a verification failed: " + "; ".join(problems))
    log.info("phase 3a verify PASS; %d aligned items; report gate3a_alignment.md", n)
