"""Phase 2 - extract items (translation blocks) from the structured stream.

An *item* is a maximal run of body lines separated by blank lines, where a
footnote/header/page-number interruption does not break the run (the
reconstructed logical stream).  Each item carries chapter/rag/attribution/
verse-label hints inherited from the nearest structural marker before it.

Task keys:
  p2:extract   rebuild items table
  p2:dedupe    detect duplicate items (story vs formal sections)
  p2:verify    fixture checks + Gate 2 report
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict

from common import (OUTPUT_DIR, REVIEW_DIR, atomic_write_json, atomic_write_text,
                    utcnow)
from p1_structure import RAG_NAMES

PHASE = 2
TASKS = ["p2:extract", "p2:dedupe", "p2:verify"]

ROMAN_LINE_RE = re.compile(r"^\s*(?:[IVXLC]{1,6}|\d{1,2})\s*\.?\s*$")
SIG_MARK_RE = re.compile(r"^\s*[A-Z]\s?\d{1,2}\s*$")  # printer signature marks B 2, O 2
FOOTNOTE_MARK_RE = re.compile(r"\s*[\^®°©]\s*")
EXT_QUOTE_RE = re.compile(
    r"\b(Vedas?|Quran|Qur'an|Puran|Puranas?|Shastars?|Bible|Upanishads?|Muhammad|"
    r"Bhai Gurdas|Janamsakhi|Sakhi|Gita|Ramayan|Mahabharat)\b", re.I)
VERSE_SIGNAL_RE = re.compile(
    r"\b(saith|O Nanak|Nanak,|thee|thou|thy|thine|hath|doth|shalt|wilt|behold|"
    r"meditat\w*|worship\w*)\b", re.I)

SECTION_SHORT = {
    "intro": "intro", "life": "life", "japji": "japji", "asa_ki_war": "asa",
    "rahiras": "rahiras", "sohila": "sohila", "hymns_by_rag": "hymns",
    "additional_sloks": "sloks",
}
FORMAL_PRECEDENCE = {
    "hymns_by_rag": 0, "additional_sloks": 1, "asa_ki_war": 2, "japji": 3,
    "rahiras": 4, "sohila": 5, "life": 6, "intro": 7,
}
COMP_WORDS = [
    ("KI WAR", "ki war"), ("ASHTAPADI", "ashtapadi"), ("ASIITAPADI", "ashtapadi"),
    ("CHHANT", "chhant"), ("ALAHANIAN", "alahanian"), ("SOLHE", "solhe"),
    ("VAAR", "vaar"),
]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _clean_text(lines) -> str:
    out = ""
    for raw in lines:
        t = FOOTNOTE_MARK_RE.sub(" ", raw).strip()
        t = re.sub(r"\s+", " ", t)
        if not t:
            continue
        if not out:
            out = t
        elif out.endswith("-") and t[:1].islower():
            out = out[:-1] + t
        else:
            out = out + " " + t
    return out.strip()


def parse_hymn_heading(text: str):
    """Return (rag_hint, composition_hint) from a rag/composition heading."""
    s = text.strip().strip(".")
    s = re.sub(r"\s+[IVX]+$", "", s).strip()
    up = s.upper()
    rag_hint, comp = None, None
    for r in RAG_NAMES:
        if up.startswith(r + " ") or up == r:
            rag_hint = r.title().replace("Ki", "ki")
            rest = s[len(r):].strip(" -")
            if rest:
                comp = rest.lower()
            break
    if rag_hint is None:
        # composition-only heading; normalise common OCR spellings
        comp = s.lower().replace("asiitapadi", "ashtapadi")
    else:
        if comp:
            for pat, canon in COMP_WORDS:
                if comp.upper().replace(" ", " ") == pat or comp.upper().startswith(pat):
                    comp = canon
                    break
    return rag_hint, comp


def _attribution(text: str):
    """Split 'Guru Arjan, Rag Gauri Purbi' -> (author, rag_hint)."""
    s = FOOTNOTE_MARK_RE.sub(" ", text).strip().strip(".")
    m = re.match(r"^(Guru\s+[A-Za-z]+(?:\s+[A-Za-z]+)?)(?:\s*,\s*Rag\s+(.+))?$", s)
    if not m:
        return s, None
    return m.group(1), (m.group(2).strip() if m.group(2) else None)


# --------------------------------------------------------------------------
# registration / dispatch
# --------------------------------------------------------------------------
def register(conn: sqlite3.Connection) -> None:
    now = utcnow()
    conn.executemany(
        "INSERT OR IGNORE INTO tasks(phase, unit_key, status, attempts, updated_at) "
        "VALUES(?, ?, 'pending', 0, ?)", [(PHASE, k, now) for k in TASKS])
    conn.commit()


def run_unit(conn: sqlite3.Connection, unit_key: str, log) -> None:
    if unit_key == "p2:extract":
        extract(conn, log)
    elif unit_key == "p2:dedupe":
        dedupe(conn, log)
    elif unit_key == "p2:verify":
        verify(conn, log)
    else:
        raise ValueError(f"unknown unit key: {unit_key}")


# --------------------------------------------------------------------------
# extraction
# --------------------------------------------------------------------------
def _classify_item(section: str, chapter: str, text: str, prev_text: str,
                   state: dict):
    """Return (type, matchable)."""
    if section == "japji":
        return "pauri", 1
    if section == "asa_ki_war":
        vl = (state.get("verse_label") or "").lower()
        return ("slok" if vl.startswith(("slok", "salok")) else "pauri"), 1
    if section in ("rahiras", "sohila", "hymns_by_rag"):
        return "hymn", 1
    if section == "additional_sloks":
        return "slok", 1
    # life / intro: narrative prose vs verse quotation
    if section == "intro":
        if EXT_QUOTE_RE.search(text) and (
                re.search(r"\b(says?|saith|written|quoted|follows?|runs?)\b", text, re.I)
                or prev_text.rstrip().endswith((":", "—", ":-"))):
            return "external_quote", 0
        return "passage", 1
    # life
    if state.get("attribution") or state.get("verse_label"):
        return "utterance", 1
    if VERSE_SIGNAL_RE.search(text):
        return "utterance", 1
    if prev_text.rstrip().endswith((":", "—", ":-")) and len(text) < 260:
        return "utterance", 1
    return "passage", 1


def extract(conn: sqlite3.Connection, log) -> None:
    rows = [dict(r) for r in conn.execute(
        "SELECT id, line_no, kind, text, page, section, chapter, unit_key "
        "FROM logical_lines ORDER BY line_no")]
    items: list[dict] = []
    state = {"attribution": None, "verse_label": None, "rag_hint": None,
             "composition_hint": None, "attribution_rag": None}
    last_key = (None, None)
    cur: dict | None = None
    seq: Counter = Counter()
    ordinal = 0

    def flush():
        nonlocal cur, ordinal
        if cur is None:
            return
        blk = cur
        cur = None
        text = _clean_text(blk["lines"])
        if not text or len(re.sub(r"[^A-Za-z]", "", text)) < 3:
            return
        section, chapter = cur_sec_ch
        prev_text = items[-1]["text_en"] if items and items[-1]["chapter"] == chapter \
            and items[-1]["section"] == section else ""
        itype, matchable = _classify_item(section, chapter, text, prev_text, blk)
        seq[(section, chapter)] += 1
        ordinal += 1
        short = SECTION_SHORT.get(section, _slug(section))
        item_id = f"V1.{short}.{_slug(chapter)}.{seq[(section, chapter)]:04d}"
        pages = [blk["rows"][0]["page"], blk["rows"][-1]["page"]]
        items.append({
            "item_id": item_id, "ordinal": ordinal, "type": itype,
            "section": section, "chapter": chapter,
            "unit_key": f"p2:{section}" + ("" if chapter == "main" else f":{chapter}"),
            "page_start": pages[0], "page_end": pages[1],
            "line_start": blk["rows"][0]["line_no"],
            "line_end": blk["rows"][-1]["line_no"],
            "rag_hint": blk["rag_hint"], "composition_hint": blk["composition_hint"],
            "attribution": blk["attribution"],
            "verse_label": blk["verse_label"],
            "text_en": text,
            "logical_ids": [r["id"] for r in blk["rows"]],
            "line_nos": [r["line_no"] for r in blk["rows"]],
            "context_before": "", "context_after": "",
            "duplicate_of": None, "matchable": matchable,
            "meta": blk["meta"],
        })

    cur_sec_ch = (None, None)
    pending_blank = False
    gap_interrupt = False

    def start_block(row):
        nonlocal cur, pending_blank, gap_interrupt
        cur = {"lines": [row["text"]], "rows": [row],
               "attribution": state["attribution"], "verse_label": state["verse_label"],
               "rag_hint": state["rag_hint"],
               "composition_hint": state["composition_hint"],
               "meta": {}}
        pending_blank = False
        gap_interrupt = False

    for r in rows:
        section, chapter = r["section"], r["chapter"]
        if section not in SECTION_SHORT:
            continue
        key = (section, chapter)
        if key != last_key:
            flush()
            last_key = key
            cur_sec_ch = key
            state = {"attribution": None, "verse_label": None, "rag_hint": None,
                     "composition_hint": None, "attribution_rag": None}
            pending_blank = False
            gap_interrupt = False
        kind = r["kind"]
        txt = r["text"] or ""
        if kind == "blank":
            if cur is not None:
                pending_blank = True
            continue
        if kind in ("footnote", "header", "page_num"):
            if cur is not None:
                gap_interrupt = True
            continue
        if kind == "heading":
            flush()
            if section == "hymns_by_rag":
                rh, ch = parse_hymn_heading(txt)
                if rh:
                    state["rag_hint"] = rh
                    state["composition_hint"] = ch
                elif ch:
                    state["composition_hint"] = ch
            state["attribution"] = None
            state["verse_label"] = None
            continue
        if kind == "attribution":
            flush()
            author, rag = _attribution(txt)
            state["attribution"] = author
            if rag:
                state["attribution_rag"] = rag
            continue
        if kind == "verse_num":
            flush()
            state["verse_label"] = re.sub(r"\s+", " ", txt).strip()
            state["attribution"] = None
            continue
        if kind != "body":
            continue
        s = txt.strip()
        if not s:
            continue
        # standalone roman/arabic numeral line = verse label in ordered sections
        if section not in ("intro", "life") and ROMAN_LINE_RE.match(s):
            if len(re.sub(r"[^0-9A-Za-z]", "", s)) <= 5:
                flush()
                state["verse_label"] = s.strip(" .")
                state["attribution"] = None
                continue
        if SIG_MARK_RE.match(s):
            continue  # printer signature mark
        if cur is None:
            start_block(r)
        elif pending_blank:
            if gap_interrupt:
                cur["lines"].append(txt)
                cur["rows"].append(r)
            else:
                flush()
                start_block(r)
        else:
            cur["lines"].append(txt)
            cur["rows"].append(r)
        pending_blank = False
        gap_interrupt = False
    flush()

    # context before/after
    for idx, it in enumerate(items):
        if idx > 0 and items[idx - 1]["chapter"] == it["chapter"]:
            it["context_before"] = items[idx - 1]["text_en"][-240:]
        if idx + 1 < len(items) and items[idx + 1]["chapter"] == it["chapter"]:
            it["context_after"] = items[idx + 1]["text_en"][:240]

    with conn:
        conn.execute("DELETE FROM items")
        conn.executemany(
            "INSERT INTO items(item_id, ordinal, type, section, chapter, unit_key, "
            "page_start, page_end, line_start, line_end, rag_hint, composition_hint, "
            "attribution, verse_label, text_en, logical_ids, line_nos, context_before, "
            "context_after, duplicate_of, matchable, meta) "
            "VALUES(:item_id,:ordinal,:type,:section,:chapter,:unit_key,:page_start,"
            ":page_end,:line_start,:line_end,:rag_hint,:composition_hint,:attribution,"
            ":verse_label,:text_en,:logical_ids,:line_nos,:context_before,"
            ":context_after,:duplicate_of,:matchable,:meta)",
            [{**it, "logical_ids": json.dumps(it["logical_ids"]),
              "line_nos": json.dumps(it["line_nos"]),
              "meta": json.dumps(it["meta"], ensure_ascii=False)} for it in items])
    write_projection(conn)
    log.info("items extracted: %d (by section: %s)", len(items),
             dict(Counter(it["section"] for it in items)))


def write_projection(conn: sqlite3.Connection) -> None:
    cols = ["item_id", "ordinal", "type", "section", "chapter", "unit_key",
            "page_start", "page_end", "line_start", "line_end", "rag_hint",
            "composition_hint", "attribution", "verse_label", "text_en",
            "logical_ids", "line_nos", "context_before", "context_after",
            "duplicate_of", "matchable", "meta"]
    out = []
    for r in conn.execute(f"SELECT {', '.join(cols)} FROM items ORDER BY ordinal"):
        d = dict(r)
        for k in ("logical_ids", "line_nos", "meta"):
            d[k] = json.loads(d[k]) if d[k] else d[k]
        out.append(json.dumps(d, ensure_ascii=False))
    atomic_write_text(OUTPUT_DIR / "items.jsonl", "\n".join(out) + "\n")


# --------------------------------------------------------------------------
# duplicate detection
# --------------------------------------------------------------------------
def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z]+", text.lower())


def dedupe(conn: sqlite3.Connection, log) -> None:
    rows = list(conn.execute(
        "SELECT item_id, ordinal, section, text_en FROM items ORDER BY ordinal"))
    toks = {}
    shingles = {}
    inv: dict[tuple, list[int]] = defaultdict(list)
    for idx, r in enumerate(rows):
        t = _tokens(r["text_en"])
        toks[idx] = t
        if len(t) < 8:
            continue
        sh = {" ".join(t[i:i + 4]) for i in range(len(t) - 3)}
        shingles[idx] = sh
        for s in sh:
            inv[s].append(idx)
    pair_overlap: Counter = Counter()
    for s, idxs in inv.items():
        if len(idxs) > 150:
            continue
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                pair_overlap[(idxs[a], idxs[b])] += 1
    parent = list(range(len(rows)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    n_pairs = 0
    for (a, b), ov in pair_overlap.items():
        if ov < 4:
            continue
        ja = ov / (len(shingles[a]) + len(shingles[b]) - ov)
        if ja >= 0.55:
            union(a, b)
            n_pairs += 1
    groups = defaultdict(list)
    for idx in range(len(rows)):
        groups[find(idx)].append(idx)

    def rank_key(idx):
        r = rows[idx]
        return (FORMAL_PRECEDENCE.get(r["section"], 9), r["ordinal"])

    dup_of: dict[str, str] = {}
    n_groups = 0
    for g in groups.values():
        if len(g) < 2:
            continue
        g_sorted = sorted(g, key=rank_key)
        canon = rows[g_sorted[0]]["item_id"]
        n_groups += 1
        for idx in g_sorted[1:]:
            dup_of[rows[idx]["item_id"]] = canon
    with conn:
        conn.execute("UPDATE items SET duplicate_of=NULL")
        conn.executemany("UPDATE items SET duplicate_of=? WHERE item_id=?",
                         [(c, i) for i, c in dup_of.items()])
    write_projection(conn)
    log.info("dedupe: %d duplicate items in %d groups (%d similar pairs)",
             len(dup_of), n_groups, n_pairs)


# --------------------------------------------------------------------------
# verification + gate report
# --------------------------------------------------------------------------
def verify(conn: sqlite3.Connection, log) -> None:
    problems = []
    n = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    if n == 0:
        raise RuntimeError("no items extracted")
    if conn.execute("SELECT COUNT(*) FROM items WHERE text_en IS NULL OR TRIM(text_en)=''"
                    ).fetchone()[0]:
        problems.append("empty item text")
    # every body logical line belongs to exactly one item
    owner = Counter()
    for r in conn.execute("SELECT item_id, logical_ids FROM items"):
        for lid in json.loads(r["logical_ids"]):
            owner[lid] += 1
    dups = [lid for lid, c in owner.items() if c > 1]
    if dups:
        problems.append(f"{len(dups)} logical lines assigned to multiple items")
    body_ids = set()
    for r in conn.execute(
            "SELECT id, line_no, text, section FROM logical_lines WHERE kind='body' "
            "AND section IN ('intro','life','japji','asa_ki_war','rahiras','sohila',"
            "'hymns_by_rag','additional_sloks')"):
        s = (r["text"] or "").strip()
        # standalone verse numerals / signature marks are structural, not item text
        if r["section"] not in ("intro", "life") and ROMAN_LINE_RE.match(s):
            continue
        if SIG_MARK_RE.match(s):
            continue
        # stray OCR noise lines (single letters, page digits, punctuation) are dropped
        if len(re.sub(r"[^A-Za-z]", "", s)) < 3:
            continue
        body_ids.add(r["id"])
    missing = body_ids - set(owner)
    if missing:
        problems.append(f"{len(missing)} body logical lines not assigned to any item")
    # ordinals monotonic
    ords = [r[0] for r in conn.execute("SELECT ordinal FROM items ORDER BY ordinal")]
    if ords != list(range(1, len(ords) + 1)):
        problems.append("item ordinals not contiguous 1..N")
    # fixtures
    fx = {}
    for label, ln, want_section in (
            ("Patti hymn resume (line 4200)", 4200, "life"),
            ("Asa ki War opening line (17230)", 17230, "asa_ki_war"),
            ("Hymns first item (Sri Rag, ~19935)", 19935, "hymns_by_rag"),
            ("Rahiras first item", 19270, "rahiras"),
            ("Additional Sloks first item", 27711, "additional_sloks"),
            ("Sohila first item", 19760, "sohila")):
        r = conn.execute(
            "SELECT item_id, section, type, text_en FROM items "
            "WHERE line_start <= ? AND line_end >= ? ORDER BY ordinal LIMIT 1",
            (ln, ln)).fetchone()
        if r is None or r["section"] != want_section:
            problems.append(f"fixture {label}: missing/wrong item {dict(r) if r else None}")
        else:
            fx[label] = dict(r)
    # Gurmukhi check
    g = conn.execute("SELECT COUNT(*) FROM items WHERE text_en GLOB '*[^ -~]*'").fetchone()[0]
    nonascii = g  # informational only (curly quotes etc. are Latin-1, not Gurmukhi)

    # report
    lines = ["# Gate 2 - items report", "",
             f"Total items: **{n}** (non-ASCII items: {nonascii})", "",
             "## Counts by section and type", "",
             "| section | type | items | matchable |", "|---|---|---|---|"]
    for r in conn.execute(
            "SELECT section, type, COUNT(*) AS n, SUM(matchable) AS m FROM items "
            "GROUP BY section, type ORDER BY section, n DESC"):
        lines.append(f"| {r['section']} | {r['type']} | {r['n']} | {r['m']} |")
    ndup = conn.execute("SELECT COUNT(*) FROM items WHERE duplicate_of IS NOT NULL").fetchone()[0]
    lines += ["", f"Duplicate items: **{ndup}**", "",
              "## Chapters", "", "| section | chapter | items | lines |", "|---|---|---|---|"]
    for r in conn.execute(
            "SELECT section, chapter, COUNT(*) AS n, MIN(line_start) AS a, MAX(line_end) AS b "
            "FROM items GROUP BY section, chapter ORDER BY MIN(ordinal)"):
        lines.append(f"| {r['section']} | {r['chapter']} | {r['n']} | {r['a']}-{r['b']} |")
    lines += ["", "## Fixture items", ""]
    for label, it in fx.items():
        lines.append(f"- **{label}** -> `{it['item_id']}` [{it['section']}/{it['type']}] "
                     f"{it['text_en'][:140]!r}")
    lines += ["", "## Sample items per section", ""]
    for sec in ("japji", "asa_ki_war", "rahiras", "sohila", "hymns_by_rag",
                "additional_sloks", "life", "intro"):
        lines.append(f"### {sec}")
        for r in conn.execute(
                "SELECT item_id, type, line_start, text_en, rag_hint, attribution, "
                "verse_label FROM items WHERE section=? ORDER BY ordinal LIMIT 4", (sec,)):
            lines.append(f"- `{r['item_id']}` L{r['line_start']} [{r['type']}] "
                         f"rag={r['rag_hint']} auth={r['attribution']} "
                         f"verse={r['verse_label']}: {r['text_en'][:150]!r}")
        lines.append("")
    lines += ["## Fixture checks", ""]
    lines += [f"- FAIL: {p}" for p in problems] or ["All fixture checks passed."]
    atomic_write_json(OUTPUT_DIR / "items_stats.json", {
        "generated_at": utcnow(), "total_items": n, "duplicates": ndup})
    atomic_write_text(REVIEW_DIR / "gate2_items.md", "\n".join(lines) + "\n")
    if problems:
        raise RuntimeError("phase 2 verification failed: " + "; ".join(problems[:10]))
    log.info("phase 2 verify PASS; %d items, %d duplicates; report at "
             "work/review/gate2_items.md", n, ndup)
