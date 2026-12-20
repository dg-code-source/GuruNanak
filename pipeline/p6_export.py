"""Phase 6 - export projections: enriched JSONL, works, annotated edition, report.

Outputs (all atomically written, NO Gurmukhi):
  output/vol1_enriched.jsonl    one record per item occurrence
  output/vol1_works.jsonl       deduplicated SGGS / other-source works + occurrences
  output/vol1_annotated.md      reading edition: Macauliffe inline + source block
  output/vol1_v1.md             V1 edition: source blocks only for sure matches
  output/vol1_v1/               V1 edition split into chapter files + index.md
  output/report.md              dataset metrics + fixture checks

Task keys: p6:export:enriched, p6:export:works, p6:export:annotated,
           p6:export:report, p6:export:v1, p6:export:v1chapters, p6:verify
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter

from common import (OUTPUT_DIR, REVIEW_DIR, SGGS_RAW_DIR, atomic_write_text,
                    count_gurmukhi, sanitize_devanagari, utcnow)
import p4_review_enrich as p4
import p5_other_sources as p5
import p7_glossary as p7

PHASE_NO = 6
TASKS = ["p6:export:enriched", "p6:export:works", "p6:export:annotated",
         "p6:export:report", "p6:export:v1", "p6:export:v1chapters", "p6:verify"]
SURE_STATUSES = ("matched_full", "matched_duplicate")

MAHALLA = {
    "Guru Nanak Dev Ji": "Mahalla 1",
    "Guru Angad Dev Ji": "Mahalla 2",
    "Guru Amardas Ji": "Mahalla 3",
    "Guru Ramdas Ji": "Mahalla 4",
    "Guru Arjan Dev Ji": "Mahalla 5",
    "Guru Tegh Bahadur Ji": "Mahalla 9",
}

SECTION_TITLES = {
    "front_matter": "Front Matter",
    "intro": "Introduction",
    "life": "Life of Guru Nanak",
    "japji": "Japji",
    "asa_ki_war": "Asa ki War",
    "rahiras": "Rahiras",
    "sohila": "Sohila",
    "hymns_by_rag": "Hymns of Guru Nanak (by Rag)",
    "additional_sloks": "Additional Sloks",
    "colophon": "Colophon",
}

MATCHED = ("matched_full", "matched_partial", "matched_duplicate")


def register(conn: sqlite3.Connection) -> None:
    now = utcnow()
    if conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 0:
        return
    conn.executemany(
        "INSERT OR IGNORE INTO tasks(phase, unit_key, status, attempts, updated_at) "
        "VALUES(?, ?, 'pending', 0, ?)", [(PHASE_NO, k, now) for k in TASKS])
    conn.commit()


def run_unit(conn: sqlite3.Connection, unit_key: str, log) -> None:
    if unit_key == "p6:export:enriched":
        export_enriched(conn, log)
    elif unit_key == "p6:export:works":
        export_works(conn, log)
    elif unit_key == "p6:export:annotated":
        export_annotated(conn, log)
    elif unit_key == "p6:export:report":
        export_report(conn, log)
    elif unit_key == "p6:export:v1":
        export_v1(conn, log)
    elif unit_key == "p6:export:v1chapters":
        export_v1_chapters(conn, log)
    elif unit_key == "p6:verify":
        verify(conn, log)
    else:
        raise ValueError(unit_key)


# --------------------------------------------------------------------------
# data helpers
# --------------------------------------------------------------------------
class SggsText:
    """In-memory loader for SGGS parallel text."""

    def __init__(self, conn: sqlite3.Connection):
        self.kh: dict[str, tuple[str, str]] = {}
        for r in conn.execute(
                "SELECT line_id, COALESCE(transliteration_dev_spoken, "
                "transliteration_dev) AS dev, translation_en FROM sggs_lines"):
            self.kh[r["line_id"]] = (r["dev"] or "", r["translation_en"] or "")
        self.mm: dict[str, str] = {}
        for r in conn.execute(
                "SELECT line_id, text FROM sggs_translations WHERE source='manmohan_en'"):
            self.mm[r["line_id"]] = r["text"] or ""

    def parallel(self, line_ids: list[str]) -> dict:
        return {
            "line_ids": list(line_ids),
            "devanagari": [self.kh.get(x, ("", ""))[0] for x in line_ids],
            "english": [self.kh.get(x, ("", ""))[1] for x in line_ids],
            "english_manmohan": [self.mm.get(x, "") for x in line_ids],
        }


def _item_rows(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for r in conn.execute(
            "SELECT i.*, d.status, d.confidence, d.method, d.source, d.coverage, "
            "d.notes, d.decided_by, d.decided_at FROM items i "
            "JOIN decisions d ON d.item_id=i.item_id ORDER BY i.ordinal"):
        d = dict(r)
        d["source"] = json.loads(d["source"]) if d["source"] else None
        d["logical_ids"] = json.loads(d["logical_ids"]) if d["logical_ids"] else []
        d["line_nos"] = json.loads(d["line_nos"]) if d["line_nos"] else []
        out.append(d)
    return out


def _other_by_item(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in conn.execute("SELECT * FROM other_sources ORDER BY item_id, rank"):
        out.setdefault(r["item_id"], []).append(dict(r))
    return out


def _clean(text) -> str:
    if not text:
        return ""
    if count_gurmukhi(text):
        return sanitize_devanagari(text)
    return text


# --------------------------------------------------------------------------
# exports
# --------------------------------------------------------------------------
def export_enriched(conn: sqlite3.Connection, log) -> None:
    sggs = SggsText(conn)
    other = _other_by_item(conn)
    n = 0
    with open(OUTPUT_DIR / "vol1_enriched.jsonl.tmp", "w", encoding="utf-8", newline="\n") as fh:
        for it in _item_rows(conn):
            src = it["source"]
            rec = {
                "item_id": it["item_id"],
                "ordinal": it["ordinal"],
                "type": it["type"],
                "section": it["section"],
                "chapter": it["chapter"],
                "page_start": it["page_start"],
                "page_end": it["page_end"],
                "line_start": it["line_start"],
                "line_end": it["line_end"],
                "rag_hint": it["rag_hint"],
                "composition_hint": it["composition_hint"],
                "attribution": it["attribution"],
                "verse_label": it["verse_label"],
                "duplicate_of": it["duplicate_of"],
                "text_en": _clean(it["text_en"]),
                "status": it["status"],
                "confidence": it["confidence"],
                "method": it["method"],
                "coverage": it["coverage"],
                "decided_by": it["decided_by"],
                "notes": it["notes"],
                "source": None,
                "parallel": None,
                "other_sources": [],
            }
            if src and src.get("line_ids"):
                lids = src["line_ids"]
                rec["source"] = {
                    "ang_start": src.get("ang_start"),
                    "ang_end": src.get("ang_end"),
                    "rag": src.get("rag"),
                    "writer": src.get("writer"),
                    "mahalla": MAHALLA.get(src.get("writer") or "", ""),
                    "shabad_id": src.get("shabad_id"),
                    "shabad_ids": src.get("shabad_ids", [src.get("shabad_id")]),
                    "line_ids": lids,
                    "score": src.get("score"),
                }
                rec["parallel"] = sggs.parallel(lids)
            elif src and src.get("other_source"):
                rec["other_sources"] = [src["other_source"]]
            for ob in other.get(it["item_id"], []):
                rec["other_sources"].append({
                    "rank": ob["rank"], "source": ob["source"], "ref": ob["ref"],
                    "text": _clean(ob["text"]), "score": ob["score"],
                    "confidence": ob["confidence"], "method": ob["method"],
                    "signals": json.loads(ob["signals"]) if ob.get("signals") else None,
                })
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n += 1
    (OUTPUT_DIR / "vol1_enriched.jsonl.tmp").replace(OUTPUT_DIR / "vol1_enriched.jsonl")
    log.info("vol1_enriched.jsonl: %d records", n)


def export_works(conn: sqlite3.Connection, log) -> None:
    sggs = SggsText(conn)
    other = _other_by_item(conn)
    works: dict[str, dict] = {}
    for it in _item_rows(conn):
        src = it["source"]
        occ = {
            "item_id": it["item_id"], "section": it["section"],
            "chapter": it["chapter"], "type": it["type"],
            "line_start": it["line_start"], "line_end": it["line_end"],
            "status": it["status"], "confidence": it["confidence"],
            "score": it["coverage"], "text_en": _clean(it["text_en"]),
        }
        if src and src.get("line_ids"):
            lids = src["line_ids"]
            wid = f"SGGS:{lids[0]}:{lids[-1]}"
            w = works.get(wid)
            if w is None:
                w = {
                    "work_id": wid, "kind": "sggs",
                    "ang_start": src.get("ang_start"), "ang_end": src.get("ang_end"),
                    "rag": src.get("rag"), "writer": src.get("writer"),
                    "mahalla": MAHALLA.get(src.get("writer") or "", ""),
                    "shabad_id": src.get("shabad_id"),
                    "shabad_ids": src.get("shabad_ids", [src.get("shabad_id")]),
                    "line_ids": lids,
                    "parallel": sggs.parallel(lids),
                    "occurrences": [],
                }
                works[wid] = w
            w["occurrences"].append(occ)
        ob = other.get(it["item_id"], [])
        if ob and it["status"] == "other_source":
            top = ob[0]
            wid = f"OTHER:{top['source']}:{top['ref']}"
            w = works.get(wid)
            if w is None:
                w = {
                    "work_id": wid, "kind": "other_source",
                    "source": top["source"], "ref": top["ref"],
                    "text": _clean(top["text"]), "parallel": None,
                    "occurrences": [],
                }
                works[wid] = w
            w["occurrences"].append(occ)

    rows = sorted(works.values(),
                  key=lambda w: (0 if w["kind"] == "sggs" else 1,
                                 w.get("ang_start") or 0,
                                 w.get("line_ids") or [], w["work_id"]))
    for n, w in enumerate(rows, 1):
        w["work_no"] = n
        w["occurrence_count"] = len(w["occurrences"])
    with open(OUTPUT_DIR / "vol1_works.jsonl.tmp", "w", encoding="utf-8", newline="\n") as fh:
        for w in rows:
            fh.write(json.dumps(w, ensure_ascii=False) + "\n")
    (OUTPUT_DIR / "vol1_works.jsonl.tmp").replace(OUTPUT_DIR / "vol1_works.jsonl")
    log.info("vol1_works.jsonl: %d works (%d sggs, %d other)", len(rows),
             sum(1 for w in rows if w["kind"] == "sggs"),
             sum(1 for w in rows if w["kind"] == "other_source"))


def _source_block(it: dict, sggs: SggsText, other_list: list[dict]) -> list[str]:
    L = []
    src = it["source"]
    status = it["status"]
    if src and src.get("line_ids"):
        lids = src["line_ids"]
        par = sggs.parallel(lids)
        mah = MAHALLA.get(src.get("writer") or "", "")
        who = src.get("writer") or ""
        if mah:
            who = f"{mah} ({who})"
        ang = (f"Ang {src['ang_start']}" if src.get("ang_start") == src.get("ang_end")
               else f"Ang {src['ang_start']}–{src['ang_end']}")
        L.append(f"**Source:** {ang} · {src.get('rag')} · {who} · "
                 f"Shabad `{src.get('shabad_id')}` · "
                 f"lines {', '.join(lids)} · _{status}/{it['confidence']} "
                 f"(score {it['coverage']})_")
        L.append("")
        if len(lids) > 1:
            # consecutive Gurbani lines belonging to one matched passage: merge
            # the phonetic Devanagari (and the translations) into one sentence
            dev = " ".join(_clean(x) for x in par["devanagari"] if x)
            en = " ".join(_clean(x) for x in par["english"] if x)
            mm = " ".join(_clean(x) for x in par["english_manmohan"] if x)
            L.append(f"- **{dev}**")
            L.append(f"  - {en}")
            if mm and mm != en:
                L.append(f"  - _{mm}_ (Manmohan Singh)")
        else:
            for lid, dev, en, mm in zip(lids, par["devanagari"], par["english"],
                                        par["english_manmohan"]):
                L.append(f"- `{lid}` **{dev}**")
                L.append(f"  - {en}")
                if mm and mm != en:
                    L.append(f"  - _{mm}_ (Manmohan Singh)")
        if it.get("notes"):
            L.append(f"- _{it['notes']}_")
    elif status == "other_source" and src and src.get("other_source"):
        os_ = src["other_source"]
        L.append(f"**Other source:** {os_.get('source')} · {os_.get('ref')} · "
                 f"_{status}/{it['confidence']}_")
        L.append("")
        L.append(f"- {_clean(os_.get('text') or '')}")
    elif status == "external_quote":
        L.append("**Source:** external quotation (non-Sikh scripture, Introduction); "
                 "excluded from SGGS matching.")
    else:
        L.append(f"**Source:** _{status}/{it['confidence']} — not located in SGGS or "
                 f"other indexed sources._")
    return L


def export_annotated(conn: sqlite3.Connection, log) -> None:
    sggs = SggsText(conn)
    other = _other_by_item(conn)
    L = ["# The Sikh Religion, Volume 1 — annotated edition",
         "",
         "Macauliffe's English text inline; under each item a source block with "
         "SGGS Ang / Rag / Mahalla / Shabad ID, phonetic Devanagari transliteration "
         "and English translation (Sant Singh Khalsa; Manmohan Singh in italics).",
         ""]
    cur_sec = cur_ch = None
    cur_rag = None
    for it in _item_rows(conn):
        if it["section"] != cur_sec or it["chapter"] != cur_ch:
            cur_sec, cur_ch = it["section"], it["chapter"]
            cur_rag = None
            title = SECTION_TITLES.get(cur_sec, cur_sec)
            L.append("")
            L.append(f"## {title} — {cur_ch}")
            L.append("")
        if it["section"] == "hymns_by_rag" and it["rag_hint"] and it["rag_hint"] != cur_rag:
            cur_rag = it["rag_hint"]
            L.append("")
            L.append(f"### Rag: {cur_rag}"
                     + (f" ({it['composition_hint']})" if it["composition_hint"] else ""))
            L.append("")
        L.append(f"#### {it['item_id']} (L{it['line_start']}–{it['line_end']}, "
                 f"{it['type']})")
        L.append("")
        txt = _clean(it["text_en"] or "").strip()
        for para in txt.split("\n"):
            L.append(para)
        L.append("")
        block = _source_block(it, sggs, other.get(it["item_id"], []))
        L.extend("> " + b if b else ">" for b in block)
        L.append("")
    out = "\n".join(L) + "\n"
    if count_gurmukhi(out):
        raise RuntimeError("Gurmukhi leaked into annotated edition")
    atomic_write_text(OUTPUT_DIR / "vol1_annotated.md", out)
    log.info("vol1_annotated.md: %d chars", len(out))


def _v1_source_block(it: dict, sggs: SggsText) -> list[str]:
    """Full source block for surely-matched items (matched_full / duplicate)."""
    src = it["source"]
    lids = src["line_ids"]
    par = sggs.parallel(lids)
    writer = src.get("writer") or ""
    mah = MAHALLA.get(writer, "")
    who = f"{mah} ({writer})" if mah else writer
    ang = (f"Ang {src['ang_start']}" if src.get("ang_start") == src.get("ang_end")
           else f"Ang {src['ang_start']}–{src['ang_end']}")
    tag = it["status"]
    L = [f"**Source:** {ang} · {src.get('rag')} · {who} · Shabad `{src.get('shabad_id')}`"
         f" · lines {', '.join(lids)} · *{tag}, score {it['coverage']}*", ""]
    if len(lids) > 1:
        # merge consecutive lines of one matched passage into one sentence
        dev = " ".join(_clean(x) for x in par["devanagari"] if x)
        en = " ".join(_clean(x) for x in par["english"] if x)
        mm = " ".join(_clean(x) for x in par["english_manmohan"] if x)
        L.append(f"- **{dev}**")
        L.append(f"  - {en}")
        if mm and mm != en:
            L.append(f"  - *{mm}* (Manmohan Singh)")
    else:
        for lid, dev, en, mm in zip(lids, par["devanagari"], par["english"],
                                    par["english_manmohan"]):
            L.append(f"- `{lid}` **{_clean(dev)}**")
            L.append(f"  - {_clean(en)}")
            if mm and mm != en:
                L.append(f"  - *{_clean(mm)}* (Manmohan Singh)")
    return L


V1_HEADER = "The Sikh Religion, Volume 1 (V1 — sure matches annotated)"
V1_DIR = OUTPUT_DIR / "vol1_v1"


def _collapse_v1(lines: list[str]) -> str:
    compact: list[str] = []
    prev_blank = False
    for ln in lines:
        if ln == "":
            if prev_blank:
                continue
            prev_blank = True
        else:
            prev_blank = False
        compact.append(ln)
    return "\n".join(compact).strip("\n") + "\n"


def _v1_front_matter_content(conn: sqlite3.Connection) -> list[str]:
    fm = list(conn.execute(
        "SELECT kind, text FROM logical_lines WHERE section='front_matter' "
        "ORDER BY line_no"))
    L: list[str] = []
    para: list[str] = []

    def flush_para():
        if para:
            L.append(" ".join(para))
            L.append("")
            para.clear()

    for r in fm:
        if r["kind"] == "blank":
            flush_para()
            continue
        if r["kind"] in ("header", "page_num", "footnote"):
            continue
        txt = _clean((r["text"] or "").strip())
        if not txt:
            continue
        if r["kind"] == "toc":
            flush_para()
            L.append(txt)
            L.append("")
        else:
            para.append(txt)
    flush_para()
    return L


def _v1_colophon_content(conn: sqlite3.Connection) -> list[str]:
    col = list(conn.execute(
        "SELECT kind, text FROM logical_lines WHERE section='colophon' ORDER BY line_no"))
    L: list[str] = []
    for r in col:
        txt = _clean((r["text"] or "").strip())
        if txt:
            L.append(txt)
            L.append("")
    return L


def _is_v1_sure(it: dict) -> bool:
    return bool(
        it["status"] in SURE_STATUSES
        and it["source"]
        and it["source"].get("line_ids")
    )


def _v1_group_key(it: dict) -> tuple:
    src = it["source"]
    is_hymns = it["section"] == "hymns_by_rag"
    return (
        it["section"],
        it["chapter"],
        it.get("rag_hint") if is_hymns else None,
        it.get("composition_hint") if is_hymns else None,
        src.get("shabad_id"),
    )


def _v1_group_runs(items: list[dict]) -> list[tuple[bool, list[dict]]]:
    """Group consecutive sure-matched items belonging to the same shabad."""
    runs: list[tuple[bool, list[dict]]] = []
    buf: list[dict] = []
    buf_key = None

    def flush():
        if buf:
            runs.append((True, list(buf)))
            buf.clear()

    for it in items:
        if _is_v1_sure(it):
            key = _v1_group_key(it)
            if buf and key == buf_key:
                buf.append(it)
            else:
                flush()
                buf.append(it)
                buf_key = key
        else:
            flush()
            buf_key = None
            runs.append((False, [it]))
    flush()
    return runs


def _v1_line_span_label(lids: list[str]) -> str:
    if len(lids) == 1:
        return f"line {lids[0]}"
    if len(lids) == 2:
        return f"lines {lids[0]}, {lids[1]}"
    return f"lines {lids[0]}–{lids[-1]} ({len(lids)} lines)"


_V1_LEAD_GT_RE = re.compile(r"^>\s*")
_V1_LEAD_COMMA_RE = re.compile(r"^(?:,\s*)+")
_V1_ZERO_VOC_RE = re.compile(
    r"\b0 (?=(?:God|Lord|Nanak|Guru|Shaikh|Pandit|Babar|father|brother|mother|"
    r"friend|mind|soul|king|brother|brethren|man|mortal|bride|saint)\b)"
)


def _clean_v1_body(text: str) -> str:
    """Light OCR/Markdown hygiene for V1 reading-edition body lines only."""
    s = _clean(text or "").strip()
    if not s:
        return ""
    s = _V1_LEAD_GT_RE.sub("", s)
    s = _V1_LEAD_COMMA_RE.sub("", s)
    s = _V1_ZERO_VOC_RE.sub("O ", s)
    if s.count("**") % 2 != 0:
        s = s.replace("**", "")
    return s.strip()


class GlossaryLookup:
    """In-memory lookup of per-hymn word meanings (NO Gurmukhi emitted)."""

    def __init__(self, conn: sqlite3.Connection):
        self.entries: dict[str, tuple[str, str, str]] = {}
        try:
            for r in conn.execute(
                "SELECT word_key, dev_spoken, sense_en, sense_hi FROM glossary_entries"
            ):
                self.entries[r["word_key"]] = (
                    r["dev_spoken"], r["sense_en"], r["sense_hi"]
                )
        except sqlite3.OperationalError:
            return
        self.line_api: dict[str, str] = {}
        self.raw_tokens: dict[str, list[str]] = {}
        if self.entries:
            self.line_api = {
                r[0]: r[1]
                for r in conn.execute("SELECT line_id, api_line_id FROM sggs_lines")
            }
            self._loaded_angs: set[int] = set()

    def _ensure_ang(self, ang: int) -> None:
        if ang in self._loaded_angs:
            return
        self._loaded_angs.add(ang)
        p = SGGS_RAW_DIR / f"ang_{ang:04d}.json"
        if not p.exists():
            return
        data = json.loads(p.read_text(encoding="utf-8"))
        import unicodedata
        for row in data.get("page", []):
            ln = row.get("line", {})
            aid = ln.get("id")
            if not aid:
                continue
            g = (ln.get("gurmukhi", {}) or {}).get("unicode", "") or ""
            toks = [
                unicodedata.normalize("NFC", t.strip())
                for t in g.split()
                if not p7.is_num_or_punct(t)
            ]
            self.raw_tokens[aid] = toks

    def format_for_lines(self, lids: list[str]) -> str:
        if not self.entries:
            return ""
        seen_pair: set[tuple[str, str]] = set()
        pairs: list[str] = []
        for lid in lids:
            ang = int(lid[1:5])
            self._ensure_ang(ang)
            aid = self.line_api.get(lid)
            if not aid:
                continue
            for wk in self.raw_tokens.get(aid, []):
                hit = self.entries.get(wk)
                if not hit:
                    continue
                dev_sp, s_en, s_hi = hit
                key = (dev_sp, s_en.strip().lower())
                if key in seen_pair:
                    continue
                seen_pair.add(key)
                pairs.append(f"**{_clean(dev_sp)}** {_clean(s_en)} ({_clean(s_hi)})")
        if not pairs:
            return ""
        return "*Word meanings:* " + " · ".join(pairs)


def _v1_group_source_block(
    group: list[dict], sggs: SggsText, glossary: GlossaryLookup | None = None
) -> list[str]:
    """One unified source block for a consecutive same-shabad run of sure matches."""
    seen: set[str] = set()
    lids: list[str] = []
    for it in group:
        src = it["source"]
        for lid in src["line_ids"]:
            if lid not in seen:
                seen.add(lid)
                lids.append(lid)

    par = sggs.parallel(lids)
    L: list[str] = []
    if len(lids) > 1:
        dev = " ".join(_clean(x) for x in par["devanagari"] if x)
        en = " ".join(_clean(x) for x in par["english"] if x)
        mm = " ".join(_clean(x) for x in par["english_manmohan"] if x)
    else:
        dev = _clean(par["devanagari"][0])
        en = _clean(par["english"][0])
        mm = _clean(par["english_manmohan"][0])
    L.append(f"**{dev}**")
    gloss_line = glossary.format_for_lines(lids) if glossary else ""
    if gloss_line:
        L.append("")
        L.append(gloss_line)
    L.append("")
    L.append(en)
    if mm and mm != en:
        L.append("")
        L.append(f"*{mm}* (Manmohan Singh)")
    return L


def _v1_run_lines(
    is_sure: bool,
    group: list[dict],
    sggs: SggsText,
    glossary: GlossaryLookup | None = None,
) -> tuple[list[str], int, int]:
    """Render either a silent item or a grouped sure-match hymn block.

    Returns (markdown_lines, n_annotated_items, n_source_blocks).
    """
    L: list[str] = []
    if not is_sure:
        txt = _clean(group[0]["text_en"] or "").strip()
        for para in txt.split("\n"):
            cp = _clean_v1_body(para)
            if cp:
                L.append(cp)
        L.append("")
        return L, 0, 0

    # Keep all Macauliffe English lines of the hymn together
    eng_lines: list[str] = []
    for it in group:
        txt = _clean(it["text_en"] or "").strip()
        for para in txt.split("\n"):
            cp = _clean_v1_body(para)
            if cp:
                eng_lines.append(cp)
    if len(eng_lines) == 1:
        L.append(eng_lines[0])
    else:
        for idx, line in enumerate(eng_lines):
            L.append(line + ("  " if idx + 1 < len(eng_lines) else ""))
    L.append("")

    block = _v1_group_source_block(group, sggs, glossary)
    L.extend("> " + b if b else ">" for b in block)
    L.append("")
    return L, len(group), 1


def export_v1(conn: sqlite3.Connection, log) -> None:
    """V1 reading edition (single file): Macauliffe text, grouped hymn blocks where sure."""
    sggs = SggsText(conn)
    glossary = GlossaryLookup(conn)
    items = _item_rows(conn)
    L = [f"# {V1_HEADER}", "",
         "Macauliffe's English text with unified parallel blocks (phonetic Devanagari, "
         "word-by-word English + Hindi glossary, and modern English translations) inserted "
         "after each surely matched hymn or passage (matched_full or matched_duplicate). "
         "Consecutive lines from the same shabad are grouped together with no source-metadata "
         "lines. For full citations (Ang, Rag, Mahalla, Shabad ID, line IDs, scores), see "
         "`vol1_annotated.md` or `vol1_enriched.jsonl`. All other passages are left exactly "
         "as in the book.", ""]

    fm = _v1_front_matter_content(conn)
    if fm:
        L += ["", "## Front Matter", ""] + fm

    # Partition by section/chapter/rag heading so headings never break a group
    cur_sec = cur_ch = None
    cur_rag = None
    cur_comp = None
    n_annotated = 0
    n_blocks = 0
    seg: list[dict] = []

    def flush_seg():
        nonlocal n_annotated, n_blocks
        if not seg:
            return
        for is_sure, grp in _v1_group_runs(seg):
            lines, ann, blk = _v1_run_lines(is_sure, grp, sggs, glossary)
            L.extend(lines)
            n_annotated += ann
            n_blocks += blk
        seg.clear()

    for it in items:
        if it["section"] != cur_sec or it["chapter"] != cur_ch:
            flush_seg()
            cur_sec, cur_ch = it["section"], it["chapter"]
            cur_rag = cur_comp = None
            title = SECTION_TITLES.get(cur_sec, cur_sec)
            L += ["", f"## {title} — {cur_ch}", ""]
        if (it["section"] == "hymns_by_rag" and it["rag_hint"]
                and (it["rag_hint"] != cur_rag or it["composition_hint"] != cur_comp)):
            flush_seg()
            cur_rag, cur_comp = it["rag_hint"], it["composition_hint"]
            L += ["", f"### Rag: {cur_rag}"
                  + (f" ({cur_comp})" if cur_comp else ""), ""]
        seg.append(it)
    flush_seg()

    col = _v1_colophon_content(conn)
    if col:
        L += ["", "## Colophon", ""] + col

    out = _collapse_v1(L)
    if count_gurmukhi(out):
        raise RuntimeError("Gurmukhi leaked into V1 edition")
    atomic_write_text(OUTPUT_DIR / "vol1_v1.md", out)
    log.info("vol1_v1.md: %d annotated items in %d grouped blocks (%s), %d chars",
             n_annotated, n_blocks, "/".join(SURE_STATUSES), len(out))


def _v1_slug(section: str, chapter: str | None) -> str:
    if chapter is None:
        return section
    if chapter == "main":
        slug = section
    elif section == "hymns_by_rag":
        slug = "hymns_" + (chapter.split(":", 1)[1] if chapter.startswith("rag:")
                           else chapter)
    else:
        slug = f"{section}_{chapter}"
    return "".join(c if (c.isalnum() or c == "_") else "_" for c in slug)


def _v1_part_title(section: str, chapter: str, its: list[dict]) -> str:
    base = SECTION_TITLES.get(section, section)
    if section in ("intro", "life") and chapter.startswith("ch"):
        return f"{base} — Chapter {int(chapter[2:])}"
    if section == "hymns_by_rag":
        first = its[0]
        rag = first.get("rag_hint") or chapter
        comp = first.get("composition_hint")
        return f"{base} — {rag}" + (f" ({comp})" if comp else "")
    return base


def export_v1_chapters(conn: sqlite3.Connection, log) -> None:
    """Write the V1 reading edition as one Markdown file per chapter + index.md."""
    sggs = SggsText(conn)
    glossary = GlossaryLookup(conn)
    items = _item_rows(conn)

    # group items into book-order chapters
    groups: list[tuple[str, str, list[dict]]] = []
    by_key: dict[tuple[str, str], list[dict]] = {}
    order: list[tuple[str, str]] = []
    for it in items:
        key = (it["section"], it["chapter"])
        if key not in by_key:
            by_key[key] = []
            order.append(key)
        by_key[key].append(it)
    for key in order:
        groups.append((key[0], key[1], by_key[key]))

    parts: list[dict] = []
    fm = _v1_front_matter_content(conn)
    if fm:
        parts.append({"slug": "front_matter", "title": "Front Matter",
                      "content": fm, "items": 0, "annotated": 0, "blocks": 0})
    for sec, ch, its in groups:
        content: list[str] = []
        n_ann = 0
        n_blk = 0
        cur_rag = cur_comp = None
        seg: list[dict] = []

        def flush_ch_seg():
            nonlocal n_ann, n_blk
            if not seg:
                return
            for is_sure, grp in _v1_group_runs(seg):
                lines, ann, blk = _v1_run_lines(is_sure, grp, sggs, glossary)
                content.extend(lines)
                n_ann += ann
                n_blk += blk
            seg.clear()

        for it in its:
            if (sec == "hymns_by_rag" and it["rag_hint"]
                    and (it["rag_hint"] != cur_rag or it["composition_hint"] != cur_comp)):
                flush_ch_seg()
                cur_rag, cur_comp = it["rag_hint"], it["composition_hint"]
                content += ["## Rag: " + cur_rag
                            + (f" ({cur_comp})" if cur_comp else ""), ""]
            seg.append(it)
        flush_ch_seg()
        parts.append({"slug": _v1_slug(sec, ch), "title": _v1_part_title(sec, ch, its),
                      "content": content, "items": len(its),
                      "annotated": n_ann, "blocks": n_blk})
    col = _v1_colophon_content(conn)
    if col:
        parts.append({"slug": "colophon", "title": "Colophon",
                      "content": col, "items": 0, "annotated": 0, "blocks": 0})

    V1_DIR.mkdir(parents=True, exist_ok=True)
    for old in V1_DIR.glob("*.md"):
        old.unlink()
    width = max(2, len(str(len(parts))))
    total_ann = 0
    total_blk = 0
    for n, part in enumerate(parts, 1):
        part["filename"] = f"{n:0{width}d}_{part['slug']}.md"
        total_ann += part["annotated"]
        total_blk += part["blocks"]
    # navigation + write files
    for n, part in enumerate(parts):
        nav = ["[Index](index.md)"]
        if n > 0:
            prev = parts[n - 1]
            nav.append(f"[Prev: {prev['title']}]({prev['filename']})")
        if n + 1 < len(parts):
            nxt = parts[n + 1]
            nav.append(f"[Next: {nxt['title']}]({nxt['filename']})")
        L = [f"# {part['title']}", "", " · ".join(nav), ""]
        L += part["content"]
        out = _collapse_v1(L)
        if count_gurmukhi(out):
            raise RuntimeError(f"Gurmukhi leaked into {part['filename']}")
        atomic_write_text(V1_DIR / part["filename"], out)

    # index
    L = [f"# {V1_HEADER} — chapter index", "",
         "Macauliffe's English text, split chapter by chapter. Consecutive surely-matched "
         "lines from the same shabad are grouped into one hymn block with the English text, "
         "phonetic Devanagari, and modern English translations together (no source-metadata "
         "lines). Full citations live in `../vol1_annotated.md` and `../vol1_enriched.jsonl`. "
         "All other passages are left silent.", "",
         f"Single-file edition: [`../vol1_v1.md`](../vol1_v1.md)", "",
         "| # | Chapter | Items | Sure items | Hymn blocks |", "|---|---|---|---|---|"]
    for part in parts:
        L.append(f"| [{part['filename']}]({part['filename']}) | {part['title']} | "
                 f"{part['items'] or '–'} | {part['annotated'] or '–'} | "
                 f"{part['blocks'] or '–'} |")
    L += ["", f"**Totals:** {sum(p['items'] for p in parts)} items, "
          f"{total_ann} sure items grouped into {total_blk} hymn blocks."]
    out = _collapse_v1(L)
    if count_gurmukhi(out):
        raise RuntimeError("Gurmukhi leaked into vol1_v1/index.md")
    atomic_write_text(V1_DIR / "index.md", out)
    log.info("vol1_v1/: %d chapter files + index.md; %d annotated items in %d blocks",
             len(parts), total_ann, total_blk)


def export_report(conn: sqlite3.Connection, log) -> None:
    items = _item_rows(conn)
    n = len(items)
    by_status = Counter(it["status"] for it in items)
    by_conf = Counter(it["confidence"] for it in items)
    matchable = sum(1 for it in items if it["matchable"])
    located = sum(by_status[s] for s in MATCHED) + by_status["other_source"]
    sggs_located = sum(by_status[s] for s in MATCHED)

    L = ["# The Sikh Religion, Vol. 1 — SGGS linking report", "",
         f"Generated: {utcnow()}", "",
         "## Headline", "",
         f"- items extracted: **{n}** (matchable: {matchable})",
         f"- items linked to SGGS: **{sggs_located}** "
         f"({100.0 * sggs_located / max(matchable, 1):.1f}% of matchable)",
         f"- items linked to other sources: **{by_status['other_source']}**",
         f"- located overall: **{located}** "
         f"({100.0 * located / max(matchable, 1):.1f}% of matchable)",
         f"- external quotes (excluded): **{by_status['external_quote']}**",
         f"- unresolved (not_located + ambiguous): "
         f"**{by_status['not_located'] + by_status['ambiguous']}**", "",
         "## Status distribution", "", "| status | items | % |", "|---|---|---|"]
    for s, c in by_status.most_common():
        L.append(f"| {s} | {c} | {100.0 * c / n:.1f}% |")
    L += ["", "## Confidence distribution", "", "| confidence | items |", "|---|---|"]
    for s, c in by_conf.most_common():
        L.append(f"| {s} | {c} |")

    L += ["", "## By section", "",
          "| section | items | matched_full | matched_partial | matched_duplicate | "
          "other_source | ambiguous | not_located | external_quote |",
          "|---|---|---|---|---|---|---|---|---|"]
    secs = {}
    for it in items:
        secs.setdefault(it["section"], Counter())[it["status"]] += 1
    for sec in sorted(secs, key=lambda s: min(it["ordinal"] for it in items
                                              if it["section"] == s)):
        c = secs[sec]
        L.append(f"| {sec} | {sum(c.values())} | {c['matched_full']} | "
                 f"{c['matched_partial']} | {c['matched_duplicate']} | "
                 f"{c['other_source']} | {c['ambiguous']} | {c['not_located']} | "
                 f"{c['external_quote']} |")

    # writer / rag coverage
    L += ["", "## Top SGGS writers linked", "", "| writer | items |", "|---|---|"]
    wc = Counter(it["source"].get("writer") for it in items
                 if it["source"] and it["source"].get("writer"))
    for w, c in wc.most_common(15):
        L.append(f"| {w} ({(MAHALLA.get(w) or 'Bhagat/Bhatt')}) | {c} |")
    L += ["", "## Top SGGS rags linked", "", "| rag | items |", "|---|---|"]
    rc = Counter(it["source"].get("rag") for it in items
                 if it["source"] and it["source"].get("rag"))
    for r, c in rc.most_common(40):
        L.append(f"| {r} | {c} |")

    L += ["", "## Other sources", ""]
    os_rows = list(conn.execute(
        "SELECT source, COUNT(DISTINCT item_id) AS items FROM other_sources "
        "GROUP BY source ORDER BY items DESC"))
    if os_rows:
        L += ["| source | candidate items |", "|---|---|"]
        for r in os_rows:
            L.append(f"| {r['source']} | {r['items']} |")
    else:
        L.append("(no other-source candidates)")

    L += ["", "## Method mix", "", "| method | items |", "|---|---|"]
    for m, c in Counter(it["method"] for it in items).most_common():
        L.append(f"| {m} | {c} |")

    # fixtures
    fx = fixture_checks(conn)
    L += ["", "## Fixture checks", ""]
    L += [f"- PASS: {k}" for k in fx["passed"]]
    L += [f"- FAIL: {k}: {v}" for k, v in fx["failed"].items()]
    atomic_write_text(OUTPUT_DIR / "report.md", "\n".join(L) + "\n")
    log.info("report.md written")


def fixture_checks(conn: sqlite3.Connection) -> dict:
    passed, failed = [], {}
    valid = {r[0] for r in conn.execute("SELECT line_id FROM sggs_lines")}

    def check(name, cond, detail=""):
        if cond:
            passed.append(name)
        else:
            failed[name] = detail

    # 1. mool mantra item links to Ang 1 line 1
    r = conn.execute(
        "SELECT d.status, d.source FROM decisions d JOIN items i ON i.item_id=d.item_id "
        "WHERE i.section='japji' ORDER BY i.ordinal LIMIT 1").fetchone()
    src = json.loads(r["source"]) if r and r["source"] else {}
    check("Japji opening (mool mantra) -> Ang 1 / A0001-001",
          bool(src) and "A0001-001" in src.get("line_ids", []) and src.get("ang_start") == 1,
          str(src)[:200])
    # 2. Asa ki War opening item
    r = conn.execute(
        "SELECT d.source FROM decisions d JOIN items i ON i.item_id=d.item_id "
        "WHERE i.section='asa_ki_war' AND i.line_start<=17230 AND i.line_end>=17230").fetchone()
    src = json.loads(r["source"]) if r and r["source"] else {}
    check("Asa ki War L17230 -> Ang 462-475",
          bool(src) and 462 <= (src.get("ang_start") or 0) <= 475, str(src)[:200])
    # 3. Sohila Guru Arjan item
    r = conn.execute(
        "SELECT d.source FROM decisions d JOIN items i ON i.item_id=d.item_id "
        "WHERE i.section='sohila' AND i.attribution LIKE '%Arjan%' "
        "ORDER BY i.ordinal LIMIT 1").fetchone()
    src = json.loads(r["source"]) if r and r["source"] else {}
    check("Sohila Guru Arjan -> writer Guru Arjan Dev Ji",
          bool(src) and "Arjan" in (src.get("writer") or ""), str(src)[:200])
    # 4. Patti item in Life ch01 exists and is located
    r = conn.execute(
        "SELECT d.status, d.source FROM decisions d JOIN items i ON i.item_id=d.item_id "
        "WHERE i.item_id='V1.life.ch01.0014'").fetchone()
    src = json.loads(r["source"]) if r and r["source"] else {}
    check("Patti fixture V1.life.ch01.0014 located",
          bool(r) and r["status"] in MATCHED and bool(src.get("ang_start")),
          str(dict(r) if r else None)[:200])
    # 5. Additional Sloks first verse located in Salok Vaaran Thay Vadheek
    r = conn.execute(
        "SELECT d.status, d.source FROM decisions d JOIN items i ON i.item_id=d.item_id "
        "WHERE i.section='additional_sloks' AND d.status IN "
        "('matched_full','matched_partial','matched_duplicate') ORDER BY i.ordinal LIMIT 1"
    ).fetchone()
    src = json.loads(r["source"]) if r and r["source"] else {}
    check("Additional Sloks first located verse in Ang 1410-1424 Salok Vaaran Thay Vadheek",
          bool(r) and r["status"] in MATCHED and bool(src.get("line_ids"))
          and 1410 <= (src.get("ang_start") or 0) <= 1424,
          str(dict(r) if r else None)[:200])
    # 6. every matched source has valid line ids + ang/rag/writer/shabad
    bad = 0
    for (st, sj) in conn.execute("SELECT status, source FROM decisions"):
        if st in MATCHED:
            s = json.loads(sj) if sj else {}
            if not (s.get("line_ids") and s.get("ang_start") is not None
                    and s.get("ang_end") is not None and s.get("rag")
                    and s.get("writer") and s.get("shabad_id")):
                bad += 1
            elif any(x not in valid for x in s["line_ids"]):
                bad += 1
    check("all matched decisions carry Ang/Rag/Writer/Shabad/valid line ids", bad == 0,
          f"{bad} bad")
    # 7. parallel arrays equal length
    sggs = SggsText(conn)
    badp = 0
    for (sj,) in conn.execute(
            "SELECT source FROM decisions WHERE status IN ('matched_full',"
            "'matched_partial','matched_duplicate')"):
        s = json.loads(sj)
        p = sggs.parallel(s["line_ids"])
        if len({len(p["devanagari"]), len(p["english"]),
                len(p["english_manmohan"])}) != 1:
            badp += 1
    check("parallel arrays (Devanagari/English/Manmohan) equal length", badp == 0,
          f"{badp} bad")
    # 8. edition-level checks against macauliffe fixture line numbers
    r = conn.execute("SELECT line_start FROM items WHERE item_id='V1.life.ch01.0014'").fetchone()
    check("item line numbers preserve original file positions",
          bool(r) and 4150 <= r["line_start"] <= 4210, str(dict(r) if r else None))
    # 9. no Gurmukhi in exported outputs
    badg = []
    for name in ("vol1_enriched.jsonl", "vol1_works.jsonl", "vol1_annotated.md",
                 "vol1_v1.md", "report.md"):
        p = OUTPUT_DIR / name
        if not p.exists():
            badg.append(f"{name} missing")
        elif count_gurmukhi(p.read_text(encoding="utf-8", errors="replace")):
            badg.append(f"{name} contains Gurmukhi")
    if not (V1_DIR / "index.md").exists():
        badg.append("vol1_v1/index.md missing")
    else:
        for p in sorted(V1_DIR.glob("*.md")):
            if count_gurmukhi(p.read_text(encoding="utf-8", errors="replace")):
                badg.append(f"vol1_v1/{p.name} contains Gurmukhi")
        def _count_blockquotes(text: str) -> int:
            cnt = 0
            in_q = False
            for ln in text.splitlines():
                is_q = ln.startswith(">")
                if is_q and not in_q and ln.startswith("> **"):
                    cnt += 1
                in_q = is_q
            return cnt

        n_blocks = sum(
            _count_blockquotes(p.read_text(encoding="utf-8"))
            for p in V1_DIR.glob("*.md"))
        expected_blocks = 0
        items_all = _item_rows(conn)
        cur_k = None
        seg_v: list[dict] = []

        def _flush_v():
            nonlocal expected_blocks
            for is_sure, _ in _v1_group_runs(seg_v):
                if is_sure:
                    expected_blocks += 1
            seg_v.clear()

        for it in items_all:
            k = (
                it["section"],
                it["chapter"],
                it.get("rag_hint") if it["section"] == "hymns_by_rag" else None,
                it.get("composition_hint") if it["section"] == "hymns_by_rag" else None,
            )
            if k != cur_k:
                _flush_v()
                cur_k = k
            seg_v.append(it)
        _flush_v()
        if n_blocks != expected_blocks:
            badg.append(
                f"vol1_v1 chapter files have {n_blocks} source blocks, "
                f"expected {expected_blocks}")
    check("exports exist and contain no Gurmukhi", not badg, "; ".join(badg))
    return {"passed": passed, "failed": failed}


def verify(conn: sqlite3.Connection, log) -> None:
    problems = []
    n_items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    for name in ("vol1_enriched.jsonl", "vol1_works.jsonl", "vol1_annotated.md",
                 "vol1_v1.md", "report.md"):
        p = OUTPUT_DIR / name
        if not p.exists() or p.stat().st_size == 0:
            problems.append(f"{name} missing or empty")
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        n = count_gurmukhi(txt)
        if n:
            problems.append(f"{name} contains {n} Gurmukhi codepoints")
    idx = V1_DIR / "index.md"
    if not idx.exists() or idx.stat().st_size == 0:
        problems.append("vol1_v1/index.md missing or empty")
    else:
        for p in sorted(V1_DIR.glob("*.md")):
            n = count_gurmukhi(p.read_text(encoding="utf-8", errors="replace"))
            if n:
                problems.append(f"vol1_v1/{p.name} contains {n} Gurmukhi codepoints")
    fx = fixture_checks(conn)
    for k, v in fx["failed"].items():
        problems.append(f"fixture {k}: {v}")
    # enriched record count / JSON validity
    p = OUTPUT_DIR / "vol1_enriched.jsonl"
    if p.exists():
        cnt = 0
        estatus = Counter()
        with open(p, "r", encoding="utf-8") as fh:
            for line in fh:
                rec = json.loads(line)
                cnt += 1
                estatus[rec["status"]] += 1
                if rec["parallel"]:
                    par = rec["parallel"]
                    if len({len(par["devanagari"]), len(par["english"]),
                            len(par["english_manmohan"])}) != 1:
                        problems.append(f"{rec['item_id']} parallel mismatch")
        if cnt != n_items:
            problems.append(f"enriched records {cnt} != items {n_items}")
        log.info("enriched statuses: %s", dict(estatus))
    L = ["# Gate 6 - export verification", "",
         f"- items: {n_items}",
         f"- passed fixtures: {len(fx['passed'])}",
         f"- failed fixtures: {len(fx['failed'])}", "",
         "## Fixtures", ""]
    L += [f"- PASS: {k}" for k in fx["passed"]]
    L += [f"- FAIL: {k} ({v})" for k, v in fx["failed"].items()]
    atomic_write_text(REVIEW_DIR / "gate6_export.md", "\n".join(L) + "\n")
    if problems:
        raise RuntimeError("phase 6 verification failed: " + "; ".join(problems[:10]))
    log.info("phase 6 verify PASS; report gate6_export.md")
