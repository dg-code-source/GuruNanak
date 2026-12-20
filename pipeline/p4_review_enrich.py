"""Phase 4 - enrich decisions, apply human review, emit review queues.

Reads alignments (3a/3b/duplicate) + candidates (3b) + human decisions file
(work/review/decisions.jsonl, append-only) and writes one `decisions` row per
item.  Parallel text (Devanagari phonetic + English Khalsa + English Manmohan)
is attached at projection/export time from the SGGS tables.

Task keys: p4:decide, p4:verify
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter

from common import (OUTPUT_DIR, REVIEW_DIR, atomic_write_text, utcnow)
import p3a_align_ordered as p3a
import p3b_match_story as p3b
import shabad_coherence as coh

PHASE_NO = 4
TASKS = ["p4:decide", "p4:verify"]
HUMAN_DECISIONS = REVIEW_DIR / "decisions.jsonl"

STATUSES = {"matched_full", "matched_partial", "matched_duplicate", "other_source",
            "ambiguous", "not_located", "external_quote"}

# Noise / label / footnote guards (never real standalone Gurbani verses)
_RAG_LABEL_RE = re.compile(
    r"^(?:rag|raag)\s+[a-z ]+$|^lunar days$|^\\?\s*the heart\.?$|^[ivxl1]+$",
    re.IGNORECASE,
)
_PURE_LEADIN_START_RE = re.compile(
    r"^(?:the following|guru nanak composed|on the same occasion|on being |"
    r"on hearing |when guru |a (?:man|pandit|yogi|jogi|musalman|brahman)|"
    r"in reply|some virtues|caste is vain|caste becomes|god as the |"
    r"good men,|man’s continual|the advantages of|the composition of|"
    r"without a religious|a prayer to|an inculcation of|the guru’s reflections|"
    r"god is pleased|they who utter|man ought to|the guru depreciates|"
    r"the omnipresence of|the mind is impure|god cannot be|the dangers of)",
    re.IGNORECASE,
)
_FOOTNOTE_START_RE = re.compile(r"^that is,\s", re.IGNORECASE)
_GENERIC_TERMS = frozenset({
    "one", "two", "three", "four", "five", "all", "none", "other", "another",
    "both", "world", "lord", "god", "name", "true", "truth", "without", "next",
    "why", "who", "what", "when", "where", "born", "die", "way", "ways", "man",
    "men", "guru", "nanak", "day", "night", "life", "mind", "heart", "soul",
    "ever", "never", "say", "said", "make", "made", "know", "known", "give",
    "given", "take", "come", "go", "live", "still", "like", "even", "also",
    "great", "good", "evil", "bad", "sin", "many", "much", "such", "own",
})
_ORDERED_ANG_BOUNDS = {
    "japji": (1, 8),
    "rahiras": (8, 12),
    "sohila": (12, 13),
    "asa_ki_war": (462, 475),
    "additional_sloks": (1410, 1426),
}
_FIVE_GURUS = frozenset({
    "Guru Nanak Dev Ji", "Guru Angad Dev Ji", "Guru Amardas Ji",
    "Guru Ramdas Ji", "Guru Arjan Dev Ji",
})


def _is_pure_heading_aligned(text: str | None) -> bool:
    t = (text or "").strip()
    if not coh.is_heading(t):
        return False
    if len(t) <= 130:
        return True
    if _PURE_LEADIN_START_RE.search(t):
        return True
    return False


def _is_noise_item(text: str | None, method: str) -> bool:
    t = (text or "").strip()
    if not t:
        return True
    if _RAG_LABEL_RE.match(t):
        return True
    if _FOOTNOTE_START_RE.match(t):
        return True
    if len(re.findall(r"[A-Za-z]", t)) < 8 and method not in ("p3a:order_dp", "p3b:order_gap"):
        return True
    if t.lower() in ("slok", "pauri", "s0dar2") and method == "p3b:fuzzy":
        return True
    if t.lower() == "s0dar2":
        return True
    return False


def _is_sure_fuzzy(it: dict, top: dict, second: float | None) -> tuple[bool, str]:
    """Strict gate before promoting a standalone p3b:fuzzy match to matched_full."""
    sig = json.loads(top["signals"]) if top["signals"] else {}
    terms = sig.get("shared_terms") or []
    substantive = [t for t in terms if t not in _GENERIC_TERMS]
    sc = float(top["score"])
    margin = (sc - float(second)) if second is not None else 1.0
    t = (it["text_en"] or "").strip()
    sec = it["section"]
    writer = top.get("writer") or ""
    ang = top.get("ang_start")

    if len(t) < 20 or _FOOTNOTE_START_RE.match(t) or coh.is_narrative_prose(t):
        return False, "short/footnote/prose fuzzy item"
    if len(terms) < 3 or len(substantive) < 2:
        return False, f"insufficient lexical overlap ({len(terms)} terms, {len(substantive)} substantive)"

    if sec in _ORDERED_ANG_BOUNDS:
        lo, hi = _ORDERED_ANG_BOUNDS[sec]
        if ang is None or not (lo <= ang <= hi):
            return False, f"outside {sec} Ang window ({lo}-{hi})"
        allowed = _FIVE_GURUS if sec in ("asa_ki_war", "rahiras", "sohila") else {"Guru Nanak Dev Ji"}
        if writer not in allowed:
            return False, f"unexpected writer {writer} for {sec}"
        if sc < 0.65 or margin < 0.08:
            return False, f"below ordered fuzzy gate (score={sc:.4f}, margin={margin:.4f})"
        return True, "ok"

    if sec == "hymns_by_rag":
        expected_raag = p3a.RAG_MAP.get((it["rag_hint"] or "").upper())
        comp = (it["composition_hint"] or "").lower()
        allowed = _FIVE_GURUS if comp in ("ki war", "vaar") else {"Guru Nanak Dev Ji"}
        if writer not in allowed:
            return False, f"unexpected writer {writer} for {sec}"
        if expected_raag and top.get("raag") != expected_raag:
            return False, f"wrong raag {top.get('raag')} (expected {expected_raag})"
        if sc < 0.65 or margin < 0.08:
            return False, f"below hymns fuzzy gate (score={sc:.4f}, margin={margin:.4f})"
        return True, "ok"

    # Narrative sections (life / intro): standalone fuzzy match outside coherence
    if writer == "Guru Nanak Dev Ji":
        if sc >= 0.63 and margin >= 0.06:
            return True, "ok"
        return False, f"below narrative M1 fuzzy gate (score={sc:.4f}, margin={margin:.4f})"
    # Non-M1 quotes (e.g. Sheikh Farid, Kabir) require stronger evidence
    if len(terms) >= 3 and len(substantive) >= 3 and sc >= 0.63 and margin >= 0.08:
        if writer in ("Sheikh Farid Ji", "Bhagat Kabir Ji", "Bhagat Namdev Ji", "Bhagat Ravidas Ji"):
            return True, "ok"
    if len(terms) >= 4 and len(substantive) >= 3 and sc >= 0.75 and margin >= 0.08:
        return True, "ok"
    return False, f"cross-writer narrative fuzzy ({writer}, score={sc:.4f}, terms={len(terms)})"


def register(conn: sqlite3.Connection) -> None:
    now = utcnow()
    if conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0:
        return
    conn.executemany(
        "INSERT OR IGNORE INTO tasks(phase, unit_key, status, attempts, updated_at) "
        "VALUES(?, ?, 'pending', 0, ?)", [(PHASE_NO, k, now) for k in TASKS])
    conn.commit()


def run_unit(conn: sqlite3.Connection, unit_key: str, log) -> None:
    if unit_key == "p4:decide":
        decide(conn, log)
    elif unit_key == "p4:verify":
        verify(conn, log)
    else:
        raise ValueError(unit_key)


def parallel_for(conn, line_ids: list[str]) -> dict:
    """Parallel text arrays for SGGS line ids (order preserved)."""
    if not line_ids:
        return {"devanagari": [], "english": [], "english_manmohan": []}
    ph = ",".join("?" * len(line_ids))
    k_row = conn.execute(
        f"SELECT line_id, transliteration_dev, translation_en FROM sggs_lines "
        f"WHERE line_id IN ({ph})", line_ids).fetchall()
    kh = {r["line_id"]: (r["transliteration_dev"] or "", r["translation_en"] or "")
          for r in k_row}
    mm = {r["line_id"]: (r["text"] or "") for r in conn.execute(
        f"SELECT line_id, text FROM sggs_translations WHERE source='manmohan_en' "
        f"AND line_id IN ({ph})", line_ids)}
    return {
        "devanagari": [kh.get(lid, ("", ""))[0] for lid in line_ids],
        "english": [kh.get(lid, ("", ""))[1] for lid in line_ids],
        "english_manmohan": [mm.get(lid, "") for lid in line_ids],
    }


def load_human_decisions(log) -> dict[str, dict]:
    out = {}
    if not HUMAN_DECISIONS.exists():
        return out
    for n, line in enumerate(HUMAN_DECISIONS.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as exc:
            log.warning("decisions.jsonl line %d ignored: %s", n, exc)
            continue
        if isinstance(rec, dict) and rec.get("item_id"):
            out[rec["item_id"]] = rec
    return out


def _source_from_line_ids(conn, line_ids: list[str], method: str, score=None,
                          shabad_ids=None) -> dict:
    rows = conn.execute(
        "SELECT line_id, ang, shabad_id, raag, writer FROM sggs_lines WHERE line_id IN (%s)"
        % ",".join("?" * len(line_ids)), line_ids).fetchall()
    by = {r["line_id"]: r for r in rows}
    seg = [by[x] for x in line_ids if x in by]
    if not seg:
        return {}
    angs = [x["ang"] for x in seg]
    return {
        "ang_start": min(angs), "ang_end": max(angs),
        "rag": seg[0]["raag"], "writer": seg[0]["writer"],
        "shabad_id": seg[0]["shabad_id"],
        "shabad_ids": shabad_ids or sorted({x["shabad_id"] for x in seg}),
        "line_ids": line_ids, "method": method, "score": score,
    }


def decide(conn: sqlite3.Connection, log) -> None:
    human = load_human_decisions(log)
    align = {r["item_id"]: dict(r) for r in conn.execute("SELECT * FROM alignments")}
    cands: dict[str, list[dict]] = {}
    for r in conn.execute("SELECT * FROM candidates ORDER BY item_id, rank"):
        cands.setdefault(r["item_id"], []).append(dict(r))
    other_best: dict[str, dict] = {}
    for r in conn.execute("SELECT * FROM other_sources ORDER BY item_id, rank"):
        other_best.setdefault(r["item_id"], dict(r))

    rows = []
    now = utcnow()
    n_human = 0
    for it in conn.execute("SELECT * FROM items ORDER BY ordinal"):
        item_id = it["item_id"]
        decision = None
        if it["matchable"] == 0 or it["type"] == "external_quote":
            decision = {
                "status": "external_quote", "confidence": "high", "method": "p2:excluded",
                "source": None, "coverage": None,
                "notes": "Non-Sikh scripture quotation in the Introduction; excluded from SGGS matching.",
                "decided_by": "auto"}
        elif item_id in align:
            a = align[item_id]
            if _is_pure_heading_aligned(it["text_en"]) or _is_noise_item(it["text_en"], a["method"]):
                decision = {
                    "status": "not_located", "confidence": "high",
                    "method": "p4:excluded_noise", "source": None, "coverage": None,
                    "notes": "Editorial heading, rag label, OCR artifact, or footnote; excluded from verse matches.",
                    "decided_by": "auto"}
            else:
                lids = json.loads(a["line_ids"])
                sig = json.loads(a["signals"]) if a["signals"] else {}
                if a["method"] == "p3b:duplicate":
                    status, conf = "matched_duplicate", "high"
                    notes = f"Duplicate of {sig.get('duplicate_of')} (inherited alignment)."
                elif a["method"] == "p3b:coherence":
                    status = "matched_full"
                    fill = sig.get("fill", "lexical")
                    if fill == "lexical" and (a["score"] or 0) >= 0.35:
                        conf = "high"
                    elif fill in ("lexical", "sandwiched"):
                        conf = "medium"
                    else:
                        conf = "medium"
                    notes = (f"Shabad-coherence block {sig.get('block_id')} "
                             f"({fill}, {sig.get('block_lex')}/{sig.get('block_size')} lexical, "
                             f"block mean {sig.get('block_mean')}).")
                elif a["method"] == "p3b:order_gap":
                    status = "matched_full"
                    fill = sig.get("fill", "lexical")
                    conf = "high" if fill == "lexical" and (a["score"] or 0) >= 0.35 else "medium"
                    notes = (f"Ordered-section gap aligned between {sig.get('anchor_left')} "
                             f"and {sig.get('anchor_right')} ({fill}).")
                else:
                    status = "matched_full"
                    conf = "high" if a["score"] >= 0.30 else ("medium" if a["score"] >= 0.15 else "low")
                    notes = "Order alignment to ordered SGGS stream (monotonic DP)."
                src = {"ang_start": a["ang_start"], "ang_end": a["ang_end"], "rag": a["raag"],
                       "writer": a["writer"], "shabad_id": a["shabad_id"],
                       "shabad_ids": sig.get("shabad_ids", [a["shabad_id"]]),
                       "line_ids": lids, "method": a["method"], "score": a["score"]}
                decision = {"status": status, "confidence": conf, "method": a["method"],
                            "source": src, "coverage": a["score"], "notes": notes,
                            "decided_by": "auto"}
        else:
            if coh.is_heading(it["text_en"]) or _is_noise_item(it["text_en"], "p3b:fuzzy"):
                decision = {
                    "status": "not_located", "confidence": "high",
                    "method": "p3b:heading_excluded", "source": None,
                    "coverage": None,
                    "notes": "Macauliffe editorial heading, rag label, OCR artifact, or footnote; not a Gurbani verse.",
                    "decided_by": "auto"}
            else:
                cl = cands.get(item_id, [])
                if cl:
                    top = cl[0]
                    second = cl[1]["score"] if len(cl) > 1 else None
                    status, conf = p3b.classify(top["score"], second)
                    gate_note = ""
                    if status == "matched_full":
                        ok_sure, reason = _is_sure_fuzzy(it, top, second)
                        if not ok_sure:
                            status, conf = "matched_partial", "medium"
                            gate_note = f" Downgraded from matched_full: {reason}."
                    if status == "not_located":
                        decision = {
                            "status": status, "confidence": conf, "method": "p3b:fuzzy",
                            "source": None, "coverage": top["score"],
                            "notes": f"Best candidate below threshold (score {top['score']}, "
                                     f"runner-up {second}); top candidate kept in "
                                     f"candidates.jsonl only.",
                            "decided_by": "auto"}
                    else:
                        src = {"ang_start": top["ang_start"], "ang_end": top["ang_end"],
                               "rag": top["raag"], "writer": top["writer"],
                               "shabad_id": top["shabad_id"],
                               "shabad_ids": json.loads(top["signals"]).get(
                                   "shabad_ids", [top["shabad_id"]]),
                               "line_ids": json.loads(top["line_ids"]),
                               "method": "p3b:fuzzy", "score": top["score"]}
                        decision = {"status": status, "confidence": conf,
                                    "method": "p3b:fuzzy", "source": src,
                                    "coverage": top["score"],
                                    "notes": f"Fuzzy match top score {top['score']} "
                                             f"(runner-up {second}).{gate_note}",
                                    "decided_by": "auto"}
                else:
                    decision = {"status": "not_located", "confidence": "low",
                                "method": "unmatched", "source": None, "coverage": None,
                                "notes": "No SGGS candidate above threshold.",
                                "decided_by": "auto"}
                # phase 5 other-source match can upgrade a weak SGGS decision
                # (p5 only marks high/medium candidates that pass token-overlap checks)
                ob = other_best.get(item_id)
                if ob and ob["confidence"] in ("high", "medium") and decision["status"] in (
                        "not_located", "ambiguous"):
                    prev = decision
                    decision = {
                        "status": "other_source",
                        "confidence": ob["confidence"],
                        "method": "p5:other_source",
                        "source": {"other_source": {"source": ob["source"], "ref": ob["ref"],
                                                    "text": ob["text"], "score": ob["score"]}},
                        "coverage": ob["score"],
                        "notes": f"Matched in {ob['source']} ({ob['ref']}); "
                                 f"superseded auto status {prev['status']}.",
                        "decided_by": "auto"}

        if item_id in human:
            h = human[item_id]
            n_human += 1
            sup = decision
            status = h.get("decision") or h.get("status") or decision["status"]
            conf = h.get("confidence") or "high"
            src = h.get("source")
            method = "human"
            if src is None:
                if h.get("other_source"):
                    src = {"other_source": h["other_source"]}
                elif h.get("line_ids"):
                    lids = list(h["line_ids"])
                    if isinstance(lids, str):
                        lids = [x for x in lids.replace(",", " ").split() if x]
                    src = _source_from_line_ids(conn, lids, "human",
                                                shabad_ids=h.get("shabad_ids"))
                    if h.get("ang_start") and src:
                        src["ang_start"] = h["ang_start"]
                    if h.get("shabad_id") and src:
                        src["shabad_id"] = h["shabad_id"]
                elif h.get("source"):
                    src = h["source"]
                else:
                    src = decision["source"]
            coverage = h.get("coverage", decision["coverage"])
            rows.append((item_id, status, conf, method, json.dumps(src) if src else None,
                         coverage, h.get("note") or h.get("notes") or decision["notes"],
                         "human", now, json.dumps(sup)))
            continue
        rows.append((item_id, decision["status"], decision["confidence"],
                     decision["method"], json.dumps(decision["source"]) if decision["source"] else None,
                     decision["coverage"], decision["notes"], decision["decided_by"], now, None))

    with conn:
        conn.execute("DELETE FROM decisions")
        conn.executemany(
            "INSERT INTO decisions(item_id, status, confidence, method, source, coverage, "
            "notes, decided_by, decided_at, superseded) VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    dist = Counter(r[1] for r in rows)
    log.info("decisions written: %d items, human overrides=%d; status=%s",
             len(rows), n_human, dict(dist))
    write_projections(conn)


def write_projections(conn) -> None:
    out = []
    for r in conn.execute(
            "SELECT i.item_id, i.ordinal, i.type, i.section, i.chapter, i.line_start, "
            "i.line_end, i.page_start, i.page_end, i.rag_hint, i.attribution, "
            "i.verse_label, i.duplicate_of, i.text_en, d.status, d.confidence, d.method, "
            "d.source, d.coverage, d.notes, d.decided_by FROM items i "
            "JOIN decisions d ON d.item_id=i.item_id ORDER BY i.ordinal"):
        d = dict(r)
        d["source"] = json.loads(d["source"]) if d["source"] else None
        out.append(json.dumps(d, ensure_ascii=False))
    atomic_write_text(OUTPUT_DIR / "decided.jsonl", "\n".join(out) + "\n")


def verify(conn: sqlite3.Connection, log) -> None:
    problems = []
    n_items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    n_dec = conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
    if n_items != n_dec:
        problems.append(f"decisions {n_dec} != items {n_items}")
    valid_ids = {r[0] for r in conn.execute("SELECT line_id FROM sggs_lines")}
    for r in conn.execute("SELECT item_id, status, confidence, source FROM decisions"):
        if r["status"] not in STATUSES:
            problems.append(f"{r['item_id']}: bad status {r['status']}")
            continue
        src = json.loads(r["source"]) if r["source"] else None
        if r["status"] in ("matched_full", "matched_partial", "matched_duplicate"):
            if not src or not src.get("line_ids"):
                problems.append(f"{r['item_id']}: {r['status']} without line_ids")
                continue
            for lid in src["line_ids"]:
                if lid not in valid_ids:
                    problems.append(f"{r['item_id']}: invalid line id {lid}")
            if not src.get("rag") or not src.get("writer") or not src.get("shabad_id"):
                problems.append(f"{r['item_id']}: source missing rag/writer/shabad_id")
            if src.get("ang_start") is None or src.get("ang_end") is None:
                problems.append(f"{r['item_id']}: source missing ang")
        elif r["status"] == "other_source":
            if not src or not src.get("other_source"):
                problems.append(f"{r['item_id']}: other_source without source info")

    # parallel-array consistency for a sample of all matched decisions (full check)
    mism = 0
    for r in conn.execute(
            "SELECT source FROM decisions WHERE status IN "
            "('matched_full','matched_partial','matched_duplicate')"):
        src = json.loads(r["source"])
        par = parallel_for(conn, src["line_ids"])
        lens = {len(par["devanagari"]), len(par["english"]), len(par["english_manmohan"])}
        if lens != {len(src["line_ids"])}:
            mism += 1
    if mism:
        problems.append(f"{mism} decisions with mismatched parallel arrays")

    dist = Counter((r[0], r[1]) for r in conn.execute(
        "SELECT status, confidence FROM decisions"))
    by_status = Counter(r[0] for r in conn.execute("SELECT status FROM decisions"))
    by_section = list(conn.execute(
        "SELECT i.section, d.status, COUNT(*) AS n FROM items i JOIN decisions d "
        "ON d.item_id=i.item_id GROUP BY i.section, d.status ORDER BY i.section, n DESC"))

    L = ["# Gate 4 - enriched decisions report", "",
         f"Items: {n_items} | decisions: {n_dec} | human overrides: "
         f"{conn.execute('SELECT COUNT(*) FROM decisions WHERE decided_by=\"human\"').fetchone()[0]}",
         "", "## Status distribution", "", "| status | items |", "|---|---|"]
    for k, v in by_status.most_common():
        L.append(f"| {k} | {v} |")
    L += ["", "## By section", "", "| section | status | items |", "|---|---|---|"]
    for r in by_section:
        L.append(f"| {r['section']} | {r['status']} | {r['n']} |")
    # review queues
    low = []
    for r in conn.execute(
            "SELECT i.item_id, i.section, i.chapter, i.type, i.line_start, i.text_en, "
            "d.status, d.confidence, d.coverage, d.notes FROM items i JOIN decisions d "
            "ON d.item_id=i.item_id WHERE d.status NOT IN "
            "('matched_full','matched_duplicate','external_quote') OR d.confidence='low' "
            "ORDER BY i.ordinal"):
        low.append(r)
    unmatched = [r for r in low if r["status"] in ("not_located", "ambiguous")]
    L += ["", "## Samples (matched decisions)", ""]
    for sec in ("japji", "asa_ki_war", "rahiras", "sohila", "hymns_by_rag",
                "additional_sloks", "life", "intro"):
        for r in conn.execute(
                "SELECT i.item_id, i.text_en, d.status, d.confidence, d.source FROM items i "
                "JOIN decisions d ON d.item_id=i.item_id WHERE i.section=? AND d.status IN "
                "('matched_full','matched_partial','matched_duplicate','other_source') "
                "ORDER BY i.ordinal LIMIT 2", (sec,)):
            src = json.loads(r["source"])
            par = parallel_for(conn, src["line_ids"])
            L.append(f"### {r['item_id']} [{r['status']}/{r['confidence']}] "
                     f"Ang {src['ang_start']}-{src['ang_end']} | {src['rag']} | "
                     f"{src['writer']} | shabad {src['shabad_id']}")
            L.append(f"- Macauliffe: {r['text_en'][:180]}")
            L.append(f"- Devanagari: {' '.join(par['devanagari'])[:200]}")
            L.append(f"- English (Khalsa): {' '.join(par['english'])[:200]}")
            L.append(f"- English (Manmohan): {' '.join(par['english_manmohan'])[:200]}")
            L.append("")
    L += ["## Fixture checks", ""]
    L += [f"- FAIL: {p}" for p in problems[:20]] or ["All fixture checks passed."]
    atomic_write_text(REVIEW_DIR / "gate4_enriched.md", "\n".join(L) + "\n")

    # review queues for humans
    q = ["# Review queue: low-confidence / ambiguous / unmatched", "",
         f"{len(low)} items need attention (ambiguous, partial, unmatched or low-confidence).",
         f"Full detail: `output/decided.jsonl`. Working queue: `work/review/review_queue.jsonl`.", ""]
    for r in low[:400]:
        q.append(f"- `{r['item_id']}` [{r['status']}/{r['confidence']}] L{r['line_start']} "
                 f"({r['section']}/{r['chapter']}/{r['type']}): {r['text_en'][:160]!r}")
    if len(low) > 400:
        q.append(f"\n... ({len(low) - 400} more; see review_queue.jsonl)")
    atomic_write_text(REVIEW_DIR / "review_low_confidence.md", "\n".join(q) + "\n")

    u = ["# Unmatched / ambiguous items (not located in SGGS)", "",
         f"{len(unmatched)} items.", ""]
    for r in unmatched[:400]:
        u.append(f"- `{r['item_id']}` [{r['status']}] L{r['line_start']} "
                 f"({r['section']}/{r['chapter']}/{r['type']}): {r['text_en'][:170]!r}")
    if len(unmatched) > 400:
        u.append(f"\n... ({len(unmatched) - 400} more; see review_queue.jsonl)")
    atomic_write_text(REVIEW_DIR / "review_unmatched.md", "\n".join(u) + "\n")

    # machine-readable working queue for human decisions
    qj = []
    for r in low:
        qj.append(json.dumps({
            "item_id": r["item_id"], "section": r["section"], "chapter": r["chapter"],
            "type": r["type"], "line_start": r["line_start"], "text_en": r["text_en"],
            "auto_status": r["status"], "auto_confidence": r["confidence"],
            "auto_score": r["coverage"], "notes": r["notes"]}, ensure_ascii=False))
    atomic_write_text(REVIEW_DIR / "review_queue.jsonl", "\n".join(qj) + "\n")

    if problems:
        raise RuntimeError("phase 4 verification failed: " + "; ".join(problems[:10]))
    log.info("phase 4 verify PASS; statuses=%s; report gate4_enriched.md",
             dict(by_status))
