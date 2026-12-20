"""Export static GitHub Pages data for the GuruNanak Vol. 1 HTML reader.

Writes (atomically, ZERO Gurmukhi):
  .nojekyll
  site_data/chapters.json    ordered chapter metadata + section stats
  site_data/ch/<slug>.json   per-chapter blocks (prose + grouped sure hymns)
  site_data/glossary.json    full 7,360-word English + Hindi glossary array
  site_data/search.json      lightweight cross-chapter search index

Each sure-match hymn block carries per-word token tuples [display_text, gid]
where `gid` indexes into `site_data/glossary.json` (preserving exact Gurmukhi
word_key distinctions like ਇਕ "one" vs ਇਕਿ "some" without emitting ANY Gurmukhi).
"""
from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from common import (OUTPUT_DIR, ROOT, SGGS_RAW_DIR, atomic_write_text,
                    count_gurmukhi, get_db, init_db, sanitize_devanagari, utcnow)
import p6_export as p6
import p7_glossary as p7

SITE_DATA_DIR = ROOT / "site_data"
SITE_CH_DIR = SITE_DATA_DIR / "ch"


def _build_glossary_table(conn):
    """Return (gid_by_word_key, glossary_rows_for_json)."""
    gid_by_wk: dict[str, int] = {}
    rows: list[list] = []
    for gid, r in enumerate(conn.execute(
        "SELECT w.word_key, w.dev_spoken, w.roman, w.freq, e.sense_en, e.sense_hi "
        "FROM glossary_words w JOIN glossary_entries e ON e.word_key = w.word_key "
        "ORDER BY w.freq DESC, w.word_key"
    )):
        gid_by_wk[r["word_key"]] = gid
        rows.append([
            p6._clean(r["dev_spoken"]),
            (r["roman"] or "").strip(),
            int(r["freq"]),
            p6._clean(r["sense_en"]),
            p6._clean(r["sense_hi"]),
        ])
    return gid_by_wk, rows


def _line_tokens_by_api(line_api: dict[str, str], lids: list[str], ang_cache: dict[int, dict[str, list[str]]]):
    out: dict[str, list[str]] = {}
    for lid in lids:
        ang = int(lid[1:5])
        if ang not in ang_cache:
            amap: dict[str, list[str]] = {}
            p = SGGS_RAW_DIR / f"ang_{ang:04d}.json"
            if p.exists():
                data = json.loads(p.read_text(encoding="utf-8"))
                for row in data.get("page", []):
                    ln = row.get("line", {})
                    aid = ln.get("id")
                    if not aid:
                        continue
                    g = (ln.get("gurmukhi", {}) or {}).get("unicode", "") or ""
                    amap[aid] = [
                        unicodedata.normalize("NFC", t.strip())
                        for t in g.split()
                        if not p7.is_num_or_punct(t)
                    ]
            ang_cache[ang] = amap
        aid = line_api.get(lid)
        if aid and aid in ang_cache[ang]:
            out[lid] = ang_cache[ang][aid]
    return out


def _align_dev_tokens(dev_text: str, wks: list[str], gid_by_wk: dict[str, int]) -> list[list]:
    """Return list of [display_token, gid_or_-1] preserving punctuation/numbers."""
    raw_toks = dev_text.split()
    word_positions = [i for i, t in enumerate(raw_toks) if not p7.is_num_or_punct(t)]
    out: list[list] = [[t, -1] for t in raw_toks]
    if len(word_positions) == len(wks):
        for pos, wk in zip(word_positions, wks):
            gid = gid_by_wk.get(wk, -1)
            out[pos] = [raw_toks[pos], gid]
    return out


def _hymn_block_obj(group: list[dict], sggs: p6.SggsText, gid_by_wk: dict[str, int],
                    line_api: dict[str, str], ang_cache: dict[int, dict[str, list[str]]],
                    glossary_rows: list[list]) -> dict:
    seen: set[str] = set()
    lids: list[str] = []
    angs: list[int] = []
    for it in group:
        src = it["source"]
        if src.get("ang_start") is not None:
            angs.append(int(src["ang_start"]))
        if src.get("ang_end") is not None:
            angs.append(int(src["ang_end"]))
        for lid in src["line_ids"]:
            if lid not in seen:
                seen.add(lid)
                lids.append(lid)

    eng_lines: list[str] = []
    for it in group:
        for para in p6._clean(it["text_en"] or "").strip().split("\n"):
            cp = p6._clean_v1_body(para)
            if cp:
                eng_lines.append(cp)

    par = sggs.parallel(lids)
    wk_by_lid = _line_tokens_by_api(line_api, lids, ang_cache)

    tokens: list[list] = []
    dev_parts: list[str] = []
    seen_gloss_pair: set[tuple[str, str]] = set()
    gloss_ids: list[int] = []
    for lid, d_raw in zip(lids, par["devanagari"]):
        d_clean = p6._clean(d_raw)
        if not d_clean:
            continue
        dev_parts.append(d_clean)
        wks = wk_by_lid.get(lid, [])
        aligned = _align_dev_tokens(d_clean, wks, gid_by_wk)
        tokens.extend(aligned)
        for _, gid in aligned:
            if gid >= 0:
                grow = glossary_rows[gid]
                key = (grow[0], grow[3].strip().lower())
                if key not in seen_gloss_pair:
                    seen_gloss_pair.add(key)
                    gloss_ids.append(gid)

    en = " ".join(p6._clean(x) for x in par["english"] if x)
    mm = " ".join(p6._clean(x) for x in par["english_manmohan"] if x)
    src0 = group[0]["source"]
    writer = src0.get("writer") or ""
    mah = p6.MAHALLA.get(writer, "")
    ang_lo, ang_hi = (min(angs), max(angs)) if angs else (None, None)

    return {
        "t": "h",
        "eng": eng_lines,
        "dev": " ".join(dev_parts),
        "tok": tokens,
        "g": gloss_ids,
        "kh": en,
        "mm": mm if mm and mm != en else "",
        "meta": {
            "ang": f"{ang_lo}" if ang_lo == ang_hi else f"{ang_lo}–{ang_hi}",
            "rag": src0.get("rag") or "",
            "writer": f"{mah} ({writer})" if mah else writer,
            "shabad": src0.get("shabad_id") or "",
            "lines": f"{lids[0]}" if len(lids) == 1 else f"{lids[0]}–{lids[-1]} ({len(lids)})",
            "status": "matched_duplicate" if all(it["status"] == "matched_duplicate" for it in group) else "matched_full",
        },
    }


def _prose_blocks_from_lines(lines: list[str]) -> list[dict]:
    blocks: list[dict] = []
    para: list[str] = []

    def flush():
        if para:
            txt = " ".join(p.strip() for p in para if p.strip())
            if txt:
                blocks.append({"t": "p", "x": p6._clean_v1_body(txt)})
            para.clear()

    for ln in lines:
        s = ln.strip()
        if not s:
            flush()
        else:
            para.append(s)
    flush()
    return blocks


def main() -> int:
    conn = get_db()
    init_db(conn)
    sggs = p6.SggsText(conn)
    gid_by_wk, glossary_rows = _build_glossary_table(conn)
    line_api = {
        r[0]: r[1]
        for r in conn.execute("SELECT line_id, api_line_id FROM sggs_lines")
    }
    ang_cache: dict[int, dict[str, list[str]]] = {}

    items = p6._item_rows(conn)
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
    fm = p6._v1_front_matter_content(conn)
    if fm:
        parts.append({
            "slug": "front_matter",
            "section": "front_matter",
            "section_title": "Front Matter",
            "title": "Front Matter",
            "blocks": _prose_blocks_from_lines(fm),
            "items": 0,
            "sure": 0,
            "hymns": 0,
        })

    for sec, ch, its in groups:
        blocks: list[dict] = []
        n_sure = 0
        n_hymns = 0
        cur_rag = cur_comp = None
        seg: list[dict] = []

        def flush_seg():
            nonlocal n_sure, n_hymns
            if not seg:
                return
            for is_sure, grp in p6._v1_group_runs(seg):
                if is_sure:
                    blocks.append(_hymn_block_obj(grp, sggs, gid_by_wk, line_api, ang_cache, glossary_rows))
                    n_sure += len(grp)
                    n_hymns += 1
                else:
                    for para in p6._clean(grp[0]["text_en"] or "").strip().split("\n"):
                        cp = p6._clean_v1_body(para)
                        if cp:
                            blocks.append({"t": "p", "x": cp})
            seg.clear()

        for it in its:
            if (sec == "hymns_by_rag" and it["rag_hint"]
                    and (it["rag_hint"] != cur_rag or it["composition_hint"] != cur_comp)):
                flush_seg()
                cur_rag, cur_comp = it["rag_hint"], it["composition_hint"]
                heading = f"Rag: {cur_rag}" + (f" ({cur_comp})" if cur_comp else "")
                blocks.append({"t": "s", "x": heading})
            seg.append(it)
        flush_seg()

        parts.append({
            "slug": p6._v1_slug(sec, ch),
            "section": sec,
            "section_title": p6.SECTION_TITLES.get(sec, sec),
            "title": p6._v1_part_title(sec, ch, its),
            "blocks": blocks,
            "items": len(its),
            "sure": n_sure,
            "hymns": n_hymns,
        })

    col = p6._v1_colophon_content(conn)
    if col:
        parts.append({
            "slug": "colophon",
            "section": "colophon",
            "section_title": "Colophon",
            "title": "Colophon",
            "blocks": _prose_blocks_from_lines(col),
            "items": 0,
            "sure": 0,
            "hymns": 0,
        })

    SITE_CH_DIR.mkdir(parents=True, exist_ok=True)
    for old in SITE_CH_DIR.glob("*.json"):
        old.unlink()

    width = max(2, len(str(len(parts))))
    ch_index: list[dict] = []
    search_entries: list[dict] = []
    total_bytes = 0
    for n, part in enumerate(parts, 1):
        fid = f"{n:0{width}d}_{part['slug']}"
        ch_payload = {
            "id": fid,
            "n": n,
            "section": part["section"],
            "section_title": part["section_title"],
            "title": part["title"],
            "items": part["items"],
            "sure": part["sure"],
            "hymns": part["hymns"],
            "blocks": part["blocks"],
        }
        raw = json.dumps(ch_payload, ensure_ascii=False, separators=(",", ":"))
        if count_gurmukhi(raw):
            raise RuntimeError(f"Gurmukhi leaked into site_data/ch/{fid}.json")
        atomic_write_text(SITE_CH_DIR / f"{fid}.json", raw)
        total_bytes += len(raw.encode("utf-8"))
        ch_index.append({
            "id": fid,
            "n": n,
            "section": part["section"],
            "section_title": part["section_title"],
            "title": part["title"],
            "items": part["items"],
            "sure": part["sure"],
            "hymns": part["hymns"],
        })
        # Compact search snippets (first 160 chars of each hymn's English + Devanagari)
        for bi, b in enumerate(part["blocks"]):
            if b["t"] == "h":
                search_entries.append({
                    "c": fid,
                    "b": bi,
                    "e": " ".join(b["eng"])[:160],
                    "d": b["dev"][:120],
                    "k": b["kh"][:160],
                    "r": b["meta"]["rag"],
                    "a": b["meta"]["ang"],
                })

    meta_payload = {
        "generated_at": utcnow(),
        "title": "The Sikh Religion, Vol. 1 — Guru Nanak",
        "author": "Max Arthur Macauliffe (1909)",
        "stats": {
            "chapters": len(ch_index),
            "hymns": sum(p["hymns"] for p in parts),
            "sure_items": sum(p["sure"] for p in parts),
            "total_items": sum(p["items"] for p in parts),
            "glossary_words": len(glossary_rows),
        },
        "chapters": ch_index,
    }
    meta_raw = json.dumps(meta_payload, ensure_ascii=False, separators=(",", ":"))
    gl_raw = json.dumps(glossary_rows, ensure_ascii=False, separators=(",", ":"))
    sr_raw = json.dumps(search_entries, ensure_ascii=False, separators=(",", ":"))

    for label, txt in (("chapters.json", meta_raw), ("glossary.json", gl_raw), ("search.json", sr_raw)):
        if count_gurmukhi(txt):
            raise RuntimeError(f"Gurmukhi leaked into site_data/{label}")
    atomic_write_text(SITE_DATA_DIR / "chapters.json", meta_raw)
    atomic_write_text(SITE_DATA_DIR / "glossary.json", gl_raw)
    atomic_write_text(SITE_DATA_DIR / "search.json", sr_raw)
    atomic_write_text(ROOT / ".nojekyll", "")

    print(
        f"export_site done: {len(ch_index)} chapters, {meta_payload['stats']['hymns']} hymns, "
        f"{len(glossary_rows)} glossary words, {len(search_entries)} search entries; "
        f"ch={total_bytes/1024:.0f} KB, glossary={len(gl_raw.encode())/1024:.0f} KB, "
        f"search={len(sr_raw.encode())/1024:.0f} KB"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
