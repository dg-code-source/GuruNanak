"""Phase 1 - structure the book text.

Builds:
  book_lines     one row per physical line of the original text (raw preserved)
  logical_lines  classified stream: blank|header|page_num|heading|attribution|verse_num|footnote|body|toc
  sections       section/chapter line ranges + page ranges

Task keys:
  p1:structure   build all three tables + JSON projections under output/
  p1:verify      fixture checks + gate-1 review report
"""
from __future__ import annotations

import difflib
import json
import re
import sqlite3

from common import (ORIGINAL_TXT, OUTPUT_DIR, REVIEW_DIR, atomic_write_json,
                    atomic_write_text, utcnow)

PHASE = 1
TASKS = ["p1:structure", "p1:verify"]

# running-header canonical letter strings (punctuation/OCR noise stripped)
TITLE_CANON = {
    "THESIKHRELIGION": "THE SIKH RELIGION",
    "LIFEOFGURUNANAK": "LIFE OF GURU NANAK",
    "THEJAPJI": "THE JAPJI",
    "THERAHIRAS": "THE RAHIRAS",
    "THESOHILA": "THE SOHILA",
    "ASAKIWAR": "ASA KI WAR",
    "MAKIWAR": "ASA KI WAR",  # OCR-clipped "ASA KI WAR"
    "HYMNSOFGURUNANAK": "HYMNS OF GURU NANAK",
}

ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def roman_to_int(s: str) -> int:
    s = s.strip().upper()
    total = 0
    prev = 0
    for ch in reversed(s):
        v = ROMAN.get(ch, 0)
        if v < prev:
            total -= v
        else:
            total += v
            prev = v
    return total


def _letters(s: str) -> str:
    return re.sub(r"[^A-Za-z]", "", s).upper()


def match_running_header(line: str):
    """Return (canonical_title, page_or_None) if line looks like a running header."""
    s = line.strip()
    if not s or len(s) > 55:
        return None
    # ignore lines containing sentence punctuation or lower-case prose words
    letters = [c for c in s if c.isalpha()]
    if len(letters) < 6:
        return None
    upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
    # cheap prefilter: running headers are set in capitals (OCR may mangle a few)
    if upper_ratio < 0.5 or len(s.split()) > 7:
        return None

    def score(txt: str):
        L = _letters(txt)
        best_r, best_t = 0.0, None
        for canon_letters, canon_title in TITLE_CANON.items():
            r = difflib.SequenceMatcher(None, L, canon_letters).ratio()
            if r > best_r:
                best_r, best_t = r, canon_title
        return best_r, best_t, L

    tokens = s.split()
    page = None
    cand = None
    if re.fullmatch(r"\d{1,3}", tokens[0]):
        page = int(tokens[0])
        cand = " ".join(tokens[1:])
    elif re.fullmatch(r"\d{1,3}", tokens[-1]):
        page = int(tokens[-1])
        cand = " ".join(tokens[:-1])
    else:
        cand = s

    r, t, L = score(cand)
    if r >= 0.82 and len(L) <= len(re.sub(r"[^A-Z]", "", _letters(t))) + 5:
        if page is not None or upper_ratio >= 0.58:
            return (t, page)
    # trailing OCR gibberish page token (e.g. 'THE JAPJI jgg')
    if len(tokens) >= 2:
        cand2 = " ".join(tokens[:-1])
        r2, t2, L2 = score(cand2)
        if (r2 >= 0.86 and len(tokens[-1]) <= 4 and upper_ratio >= 0.55
                and len(L2) <= len(re.sub(r"[^A-Z]", "", _letters(t2))) + 3):
            return (t2, None)
    # plain title with no page
    r3, t3, L3 = score(s)
    if r3 >= 0.86 and upper_ratio >= 0.6 and len(L3) <= len(re.sub(r"[^A-Z]", "", _letters(t3))) + 4:
        return (t3, None)
    return None


RAG_NAMES = ["SRI RAG", "MAJH", "GAURI", "ASA", "GUJARI", "DEVGANDHARI", "BIHAGRA",
             "WADHANS", "SORATH", "DHANASARI", "JAITSARI", "TODI", "BAIRARI", "TILANG",
             "SUHI", "BILAWAL", "GAUND", "RAMKALI", "NAT", "MALIGAURA", "MARU",
             "TUKHARI", "KEDARA", "BHAIRO", "BASANT", "SARANG", "MALAR", "KANRA",
             "KALIAN", "PRABHATI", "JAIJAWANTI"]
_RAG_ALT = "|".join(sorted((re.escape(r) for r in RAG_NAMES), key=len, reverse=True))
_COMP_ALT = r"(?:KI\s+WAR|ASHTAPADI|ASIITAPADI|CHHANT|ALAHANIAN|SOLHE|VAAR)"
RAG_HEADING_RE = re.compile(
    rf"^(?:THE\s+)?(?:{_RAG_ALT})(?:\s+{_COMP_ALT})*(?:\s+[IVX]+)?\s*\.?\s*$", re.I)
COMP_HEADING_RE = re.compile(
    rf"^{_COMP_ALT}(?:\s+[IVX]+)?\s*\.?\s*$", re.I)

AUTH_RE = re.compile(
    r"^\s*[\^*'’®°]?\s*(?:Guru|GURU)\s+(Nanak|Angad|Amar\s+Das|Ram\s+Das|Arjan|"
    r"Har\s+Gobind|Har\s+Rai|Har\s+Krishan|Tegh\s+Bahadur)"
    r"(?:\s*,\s*Rag\s+[A-Za-z ]{2,32})?\.?\s*$")

VERSE_RE = re.compile(r"^\s*(?:Slok|Salok|SLOK|Pauri|PAURI)\s+[IVXLC\d]+\s*\.?\s*$", re.I)

FOOTNOTE_START_RE = re.compile(r"^\s*(?:\^+|\*+|®|°|©|'|’)\s*\S|^\s*\d{1,2}[.)]?\s+[A-Za-z(\[]")
# more OCR variants of footnote markers seen in the file
FOOTNOTE_MARKER_ONLY_RE = re.compile(r"^\s*(?:\^+|\*+|®|°|©|'|’)\s*")

HEADING_PATTERNS = [
    (re.compile(r"^\s*CONTENTS\s+O[PF]\s+VOL", re.I), "toc"),
    (re.compile(r"^\s*LIST\s+OF\s+ILLUSTRATIONS\s*$", re.I), "illustrations"),
    (re.compile(r"^\s*INTRODUCTION\s*$"), "introduction"),
    (re.compile(r"^\s*(?:CHAPTER|Chapter)\s+[IVXLC]+\s*$"), "chapter"),
    (re.compile(r"^\s*divine\s+services\s+by\s+guru\s+nanak\s*$", re.I), "services"),
    (re.compile(r"^\s*AND\s+OTHER\s+GURUS\s*$", re.I), "services"),
    (re.compile(r"^\s*Additional\s+Sloks\s*$", re.I), "heading"),
    (re.compile(r"^\s*END\s+OF\s+VOL.*$", re.I), "heading"),
]


def load_lines():
    raw = ORIGINAL_TXT.read_text(encoding="utf-8", errors="replace")
    lines = raw.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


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
    if unit_key == "p1:structure":
        build(conn, log)
    elif unit_key == "p1:verify":
        verify(conn, log)
    else:
        raise ValueError(f"unknown unit key: {unit_key}")


# --------------------------------------------------------------------------
# main build
# --------------------------------------------------------------------------
def build(conn: sqlite3.Connection, log) -> None:
    lines = load_lines()
    n = len(lines)
    if n != 27956:
        log.warning("expected 27956 lines, got %d", n)

    # ---- pass 1: headers & page numbers --------------------------------
    kinds: dict[int, str] = {}
    titles: dict[int, str] = {}
    pages: dict[int, int] = {}
    header_pages: dict[int, int | None] = {}
    for i, line in enumerate(lines, 1):
        m = match_running_header(line)
        if m:
            titles[i] = m[0]
            header_pages[i] = m[1]
            if m[1] is not None:
                pages[i] = m[1]

    # resolve header pages from adjacent standalone page numbers
    standalone_num = re.compile(r"^\s*(\d{1,3})\s*$")
    for hline in list(header_pages):
        if header_pages[hline] is not None:
            continue
        for j in range(max(1, hline - 4), min(n, hline + 4) + 1):
            if j == hline or j in header_pages:
                continue
            mm = standalone_num.match(lines[j - 1])
            if mm:
                val = int(mm.group(1))
                header_pages[hline] = val
                pages[hline] = val
                kinds[j] = "page_num"
                pages[j] = val
                break
    # mark standalone page numbers immediately adjacent to headers (even if header already has page)
    for hline in header_pages:
        for j in range(max(1, hline - 2), min(n, hline + 2) + 1):
            if j == hline or j in header_pages or kinds.get(j) == "page_num":
                continue
            mm = standalone_num.match(lines[j - 1])
            if mm:
                val = int(mm.group(1))
                if header_pages[hline] is None or abs(val - (header_pages[hline] or val)) <= 2:
                    kinds[j] = "page_num"
                    pages[j] = val

    # propagate printed page through the file
    printed_page: list[int | None] = [None] * (n + 1)
    cur_page: int | None = None
    for i in range(1, n + 1):
        if i in header_pages and header_pages[i] is not None:
            cur_page = header_pages[i]
        if kinds.get(i) == "page_num":
            cur_page = pages[i]
        printed_page[i] = cur_page

    # ---- pass 2: section boundaries -------------------------------------
    def first_line(pred, start=1, end=None):
        end = end or n
        for i in range(start, end + 1):
            if pred(lines[i - 1].strip(), i):
                return i
        return None

    toc_line = first_line(lambda s, i: re.match(r"CONTENTS\s+O[PF]\s+VOL", s, re.I) is not None
                          and i > 1000)
    intro_line = first_line(lambda s, i: s == "INTRODUCTION" and i > (toc_line or 0))
    life_line = first_line(lambda s, i: i in titles and titles[i] == "LIFE OF GURU NANAK"
                           and i > (intro_line or 0))
    japji_line = first_line(
        lambda s, i: s.lower().startswith("divine services by guru nanak")
        and i > (life_line or 0))
    asa_line = first_line(lambda s, i: i in titles and titles[i] == "ASA KI WAR"
                          and i > (japji_line or 0))
    rahiras_line = first_line(lambda s, i: i in titles and titles[i] == "THE RAHIRAS"
                              and i > (asa_line or 0))
    sohila_line = first_line(lambda s, i: i in titles and titles[i] == "THE SOHILA"
                             and i > (rahiras_line or 0))
    hymns_line = first_line(lambda s, i: i in titles and titles[i] == "HYMNS OF GURU NANAK"
                            and i > (sohila_line or 0))
    sloks_line = first_line(lambda s, i: re.match(r"Additional\s+Sloks", s, re.I) is not None
                            and i > (hymns_line or 0))
    colophon_line = first_line(lambda s, i: s.upper().startswith("END OF VOL")
                               and i > (sloks_line or 0))
    bounds = {
        "toc": toc_line, "intro": intro_line, "life": life_line, "japji": japji_line,
        "asa": asa_line, "rahiras": rahiras_line, "sohila": sohila_line,
        "hymns": hymns_line, "sloks": sloks_line, "colophon": colophon_line,
    }
    missing = [k for k, v in bounds.items() if v is None]
    if missing:
        raise RuntimeError(f"could not locate section boundary markers: {missing}; "
                           f"found={bounds}")
    log.info("section boundaries: %s", bounds)

    # ---- pass 3: chapters + rag sub-headings + line classification -------
    # chapter heading lines
    chapter_heading_re = re.compile(r"^\s*(?:CHAPTER|Chapter)\s+([IVXLC]+)\s*$")
    intro_chapters = []
    for i in range(intro_line, life_line):
        m = chapter_heading_re.match(lines[i - 1])
        if m:
            intro_chapters.append((i, f"ch{roman_to_int(m.group(1)):02d}"))
    life_chapters = []
    for i in range(life_line, japji_line):
        m = chapter_heading_re.match(lines[i - 1])
        if m:
            life_chapters.append((i, f"ch{roman_to_int(m.group(1)):02d}"))

    # rag headings inside hymns section. Only headings that name a rag start a
    # new sub-section; bare composition headings ("Ashtapadi", "Chhant", ...)
    # stay inside the current rag but are still marked as headings.
    rag_headings = []
    comp_heading_lines: set[int] = set()
    for i in range(hymns_line, sloks_line):
        s = lines[i - 1].strip()
        if not s or len(s) > 45 or i in titles:
            continue
        if RAG_HEADING_RE.match(s) or COMP_HEADING_RE.match(s):
            # skip narrative/prose exceptions
            if not s.endswith(",") and not re.search(r"[a-z]{4,}\s+[a-z]{4,}", s):
                if RAG_HEADING_RE.match(s):
                    rag_headings.append((i, s))
                else:
                    comp_heading_lines.add(i)

    def slug(s: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")

    def assign_section_chapter(i: int):
        if i < toc_line:
            return "front_matter", "front"
        if i < intro_line:
            return "front_matter", "toc"
        if i < life_line:
            sec_ch = "intro", "header"
            for start, ch in intro_chapters:
                if i >= start:
                    sec_ch = ("intro", ch)
            return sec_ch
        if i < japji_line:
            sec_ch = "life", "header"
            for start, ch in life_chapters:
                if i >= start:
                    sec_ch = ("life", ch)
            return sec_ch
        if i < asa_line:
            return "japji", "main"
        if i < rahiras_line:
            return "asa_ki_war", "main"
        if i < sohila_line:
            return "rahiras", "main"
        if i < hymns_line:
            return "sohila", "main"
        if i < sloks_line:
            cur = "preface"
            for start, name in rag_headings:
                if i >= start:
                    cur = "rag:" + slug(name)
            return "hymns_by_rag", cur
        if i < colophon_line:
            return "additional_sloks", "main"
        return "colophon", "main"

    sec_chapter = [None] * (n + 1)
    for i in range(1, n + 1):
        sec_chapter[i] = assign_section_chapter(i)

    # classification pass (only for lines not already header/page_num)
    rag_heading_lines = {start for start, _ in rag_headings} | comp_heading_lines
    for i in range(1, n + 1):
        if i in kinds:
            continue
        if i in titles:
            kinds[i] = "header"
            continue
        s = lines[i - 1]
        st = s.strip()
        section, chapter = sec_chapter[i]
        if not st:
            kinds[i] = "blank"
            continue
        if section == "front_matter" and chapter == "toc":
            kinds[i] = "toc"
            continue
        # headings
        if i in rag_heading_lines:
            kinds[i] = "heading"
            continue
        hit = None
        for rx, ht in HEADING_PATTERNS:
            if rx.match(s):
                hit = ht
                break
        if hit:
            kinds[i] = "heading"
            continue
        # attribution lines (only inside body sections)
        if section not in ("front_matter",):
            if AUTH_RE.match(s):
                kinds[i] = "attribution"
                continue
            if VERSE_RE.match(s):
                kinds[i] = "verse_num"
                continue

    # footnote / body detection
    in_footnote = False
    last_nonblank_id = None
    prev_nonblank_kind = None
    for i in range(1, n + 1):
        k = kinds.get(i)
        if k == "blank":
            in_footnote = False
            continue
        if k is not None:
            in_footnote = False
            prev_nonblank_kind = k
            continue
        s = lines[i - 1]
        if in_footnote:
            kinds[i] = "footnote"
            continue
        # potential footnote start
        prev_blank = (i == 1) or (lines[i - 2].strip() == "")
        is_fn = False
        if prev_blank and FOOTNOTE_START_RE.match(s):
            if prev_nonblank_kind in ("attribution", "verse_num"):
                is_fn = False  # hymn line with OCR quote/asterisk
            else:
                is_fn = True
        if is_fn:
            kinds[i] = "footnote"
            in_footnote = True
        else:
            kinds[i] = "body"
        prev_nonblank_kind = kinds[i]

    # force section/chapter for header/page_num lines too (already assigned)
    # ---- build logical records ------------------------------------------
    seq_by_sc: dict[tuple[str, str], int] = {}
    book_rows = []
    logical_rows = []
    last_id = None
    for i in range(1, n + 1):
        section, chapter = sec_chapter[i]
        kind = kinds[i]
        text_raw = lines[i - 1]
        text_norm = _norm(text_raw)
        unit_key = f"p1:{section}" + (f":{chapter}" if chapter not in ("main",) else "")
        book_rows.append((i, printed_page[i], section, chapter, text_raw, text_norm, unit_key))
        key = (section, chapter)
        seq_by_sc[key] = seq_by_sc.get(key, 0) + 1
        lid = f"V1.{section}.{slug(chapter)}.{seq_by_sc[key]:04d}"
        attached = last_id if kind == "footnote" else None
        logical_rows.append((lid, i, kind, text_raw, json.dumps([i]), printed_page[i],
                             attached, section, chapter, unit_key))
        if kind != "blank":
            last_id = lid

    # ---- section table ---------------------------------------------------
    sec_rows = []
    ranges = [
        ("front_matter", "front", 1, toc_line - 1),
        ("front_matter", "toc", toc_line, intro_line - 1),
    ]
    seen_ranges: dict[tuple[str, str], int] = {}

    def add_range(section, chapter, start, end):
        if start > end:
            return
        pages_in = [printed_page[x] for x in range(start, end + 1) if printed_page[x] is not None]
        row = (section, chapter, start, end,
               min(pages_in) if pages_in else None,
               max(pages_in) if pages_in else None)
        if (section, chapter) in seen_ranges:
            # same heading name seen twice: keep the earlier row, extend its end
            idx = seen_ranges[(section, chapter)]
            prev = sec_rows[idx]
            sec_rows[idx] = (prev[0], prev[1], prev[2], end,
                             min([p for p in (prev[4], row[4]) if p is not None], default=None),
                             max([p for p in (prev[5], row[5]) if p is not None], default=None))
            return
        seen_ranges[(section, chapter)] = len(sec_rows)
        sec_rows.append(row)

    add_range("front_matter", "front", 1, toc_line - 1)
    add_range("front_matter", "toc", toc_line, intro_line - 1)
    # intro chapters
    add_range("intro", "header", intro_line, (intro_chapters[0][0] - 1) if intro_chapters else life_line - 1)
    for idx, (start, ch) in enumerate(intro_chapters):
        end = (intro_chapters[idx + 1][0] - 1) if idx + 1 < len(intro_chapters) else life_line - 1
        add_range("intro", ch, start, end)
    add_range("life", "header", life_line, (life_chapters[0][0] - 1) if life_chapters else japji_line - 1)
    for idx, (start, ch) in enumerate(life_chapters):
        end = (life_chapters[idx + 1][0] - 1) if idx + 1 < len(life_chapters) else japji_line - 1
        add_range("life", ch, start, end)
    add_range("japji", "main", japji_line, asa_line - 1)
    add_range("asa_ki_war", "main", asa_line, rahiras_line - 1)
    add_range("rahiras", "main", rahiras_line, sohila_line - 1)
    add_range("sohila", "main", sohila_line, hymns_line - 1)
    # hymns sub-ranges by rag heading
    add_range("hymns_by_rag", "preface", hymns_line, (rag_headings[0][0] - 1) if rag_headings else sloks_line - 1)
    for idx, (start, name) in enumerate(rag_headings):
        end = (rag_headings[idx + 1][0] - 1) if idx + 1 < len(rag_headings) else sloks_line - 1
        add_range("hymns_by_rag", "rag:" + slug(name), start, end)
    add_range("additional_sloks", "main", sloks_line, colophon_line - 1)
    add_range("colophon", "main", colophon_line, n)

    # ---- write in one transaction ----------------------------------------
    with conn:
        conn.execute("DELETE FROM book_lines")
        conn.execute("DELETE FROM logical_lines")
        conn.execute("DELETE FROM sections")
        conn.executemany(
            "INSERT INTO book_lines(line_no, printed_page, section, chapter, text_raw, "
            "text_norm, unit_key) VALUES(?,?,?,?,?,?,?)", book_rows)
        conn.executemany(
            "INSERT INTO logical_lines(id, line_no, kind, text, ref_line_nos, page, "
            "attached_to, section, chapter, unit_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
            logical_rows)
        conn.executemany(
            "INSERT INTO sections(section, chapter, start_line, end_line, start_page, "
            "end_page) VALUES(?,?,?,?,?,?)", sec_rows)

    # ---- projections (atomic) -------------------------------------------
    out_book = OUTPUT_DIR / "book.jsonl"
    out_logical = OUTPUT_DIR / "logical.jsonl"
    out_sections = OUTPUT_DIR / "sections.json"
    book_text = "".join(json.dumps({
        "line_no": r[0], "printed_page": r[1], "section": r[2], "chapter": r[3],
        "text_raw": r[4], "text_norm": r[5], "unit_key": r[6]}, ensure_ascii=False) + "\n"
        for r in book_rows)
    logical_text = "".join(json.dumps({
        "id": r[0], "line_no": r[1], "kind": r[2], "text": r[3],
        "ref_line_nos": [r[1]], "page": r[5], "attached_to": r[6],
        "section": r[7], "chapter": r[8], "unit_key": r[9]}, ensure_ascii=False) + "\n"
        for r in logical_rows)
    atomic_write_text(out_book, book_text)
    atomic_write_text(out_logical, logical_text)
    atomic_write_json(out_sections, {
        "generated_at": utcnow(),
        "sections": [
            {"section": r[0], "chapter": r[1], "start_line": r[2], "end_line": r[3],
             "start_page": r[4], "end_page": r[5]} for r in sec_rows],
    })
    log.info("structure built: %d book lines, %d logical lines, %d section rows; "
             "rag headings=%d", len(book_rows), len(logical_rows), len(sec_rows), len(rag_headings))


# --------------------------------------------------------------------------
# verification + gate report
# --------------------------------------------------------------------------
def verify(conn: sqlite3.Connection, log) -> None:
    n_book = conn.execute("SELECT COUNT(*) FROM book_lines").fetchone()[0]
    n_log = conn.execute("SELECT COUNT(*) FROM logical_lines").fetchone()[0]
    if n_book != 27956:
        raise RuntimeError(f"book_lines count {n_book} != 27956")
    if n_log != n_book:
        raise RuntimeError(f"logical_lines count {n_log} != book_lines {n_book}")
    # kinds distribution
    kinds = dict(conn.execute(
        "SELECT kind, COUNT(*) FROM logical_lines GROUP BY kind ORDER BY COUNT(*) DESC").fetchall())
    log.info("kind counts: %s", kinds)
    # fixture checks
    fixture_expect = {
        4176: "footnote",   # Patti hymn interrupted by rag footnote
        4177: "footnote",
        4194: "page_num",
        4197: "header",
        4200: "body",       # Patti hymn resumes
        17215: "header",
        17227: "verse_num", # Slok I
        17228: "attribution",  # Guru Nanak
        17230: "body",      # "' I am a sacrifice..." hymn line NOT footnote
        17234: "attribution",  # Guru Angad
        19931: "header",    # HYMNS OF GURU NANAK heading
        19933: "heading",   # Sri Rag
        27705: "heading",   # Additional Sloks
    }
    problems = []
    for ln, exp in fixture_expect.items():
        got = conn.execute("SELECT kind, text FROM logical_lines WHERE line_no=?",
                           (ln,)).fetchone()
        if got is None or got["kind"] != exp:
            problems.append(f"line {ln}: expected {exp}, got {got['kind'] if got else None} "
                            f"({(got['text'] if got else '')[:60]!r})")
    # Every non-blank line has one of known kinds
    unknown = conn.execute(
        "SELECT COUNT(*) FROM logical_lines WHERE kind IS NULL OR kind=''").fetchone()[0]
    if unknown:
        problems.append(f"{unknown} logical lines with empty kind")
    # section boundaries sanity
    secs = {r["section"]: (r["start_line"], r["end_line"]) for r in conn.execute(
        "SELECT section, MIN(start_line) AS start_line, MAX(end_line) AS end_line "
        "FROM sections GROUP BY section")}
    log.info("sections: %s", secs)
    for needed in ("life", "japji", "asa_ki_war", "rahiras", "sohila", "hymns_by_rag",
                   "additional_sloks"):
        if needed not in secs:
            problems.append(f"missing section {needed}")

    # gate report
    lines = ["# Gate 1 — structure report", "", "## Sections", "",
             "| section | chapters | start | end |", "|---|---|---|---|"]
    for r in conn.execute("SELECT section, COUNT(*) AS n, MIN(start_line) AS s, "
                          "MAX(end_line) AS e FROM sections GROUP BY section "
                          "ORDER BY s"):
        lines.append(f"| {r['section']} | {r['n']} | {r['s']} | {r['e']} |")
    lines += ["", "## Logical kinds", "", "| kind | count |", "|---|---|"]
    for k, v in kinds.items():
        lines.append(f"| {k} | {v} |")
    lines += ["", "## Fixture checks", ""]
    lines += [f"- FAIL: {p}" for p in problems] or ["All fixture checks passed."]
    # sample: Patti lines
    lines += ["", "## Sample: Patti footnote interruption (lines 4156-4200)", ""]
    for r in conn.execute(
            "SELECT line_no, kind, text FROM logical_lines WHERE line_no BETWEEN 4170 AND 4201 "
            "ORDER BY line_no"):
        lines.append(f"- {r['line_no']} [{r['kind']}] {r['text'].rstrip()}")
    # sample: Asa ki War opening
    lines += ["", "## Sample: Asa ki War opening (lines 17215-17250)", ""]
    for r in conn.execute(
            "SELECT line_no, kind, text FROM logical_lines WHERE line_no BETWEEN 17215 AND 17250 "
            "ORDER BY line_no"):
        lines.append(f"- {r['line_no']} [{r['kind']}] {r['text'].rstrip()}")
    # sample: rag headings detected
    lines += ["", "## Rag / composition headings detected in Hymns section", ""]
    ragch = list(conn.execute(
        "SELECT chapter, start_line, end_line, start_page, end_page FROM sections "
        "WHERE section='hymns_by_rag' ORDER BY start_line"))
    for r in ragch:
        lines.append(f"- {r['chapter']}: lines {r['start_line']}–{r['end_line']} "
                     f"(pages {r['start_page']}–{r['end_page']})")
    lines += ["", "## Fixtures", ""]
    if problems:
        lines += [f"- FAIL: {p}" for p in problems]
    else:
        lines += ["All fixture checks passed."]
    atomic_write_text(REVIEW_DIR / "gate1_structure.md", "\n".join(lines) + "\n")
    if problems:
        raise RuntimeError("phase 1 verification failed: " + "; ".join(problems[:10]))
    log.info("phase 1 verify PASS; report at work/review/gate1_structure.md")
