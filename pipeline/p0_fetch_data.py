"""Phase 0 - acquire SGGS source data.

Tasks:
  p0:shabados            download Shabad OS database.sqlite (offline backup / extra sources)
  p0:angs:0001-0020 ...  fetch GurbaniNow ang JSON files (cached, atomic)
  p0:normalize           build sggs_lines + sggs_shabads from raw cache (Gurmukhi stripped)
"""
from __future__ import annotations

import json
import sqlite3
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from common import (GURBANI_NOW_ANG_URL, SGGS_RAW_DIR, SHABADOS_DB, SHABADOS_MIN_BYTES,
                    SHABADOS_URL, atomic_write_bytes, atomic_write_json,
                    count_gurmukhi, meta_set, sanitize_devanagari,
                    spoken_devanagari, utcnow)

PHASE = 0
TOTAL_ANGS = 1430
ANGS_PER_BATCH = 20
HTTP_TIMEOUT = 40
MAX_RETRIES = 4
WORKERS = 8
USER_AGENT = "sikh-vol1-linking-pipeline/1.0 (personal research; contact: local)"


def batch_keys() -> list[str]:
    keys = []
    start = 1
    while start <= TOTAL_ANGS:
        end = min(start + ANGS_PER_BATCH - 1, TOTAL_ANGS)
        keys.append(f"p0:angs:{start:04d}-{end:04d}")
        start = end + 1
    return keys


def register(conn: sqlite3.Connection) -> None:
    keys = ["p0:shabados", *batch_keys(), "p0:normalize"]
    now = utcnow()
    conn.executemany(
        "INSERT OR IGNORE INTO tasks(phase, unit_key, status, attempts, updated_at) "
        "VALUES(?, ?, 'pending', 0, ?)",
        [(PHASE, k, now) for k in keys])
    conn.commit()


# --------------------------------------------------------------------------
# unit handlers
# --------------------------------------------------------------------------
def run_unit(conn: sqlite3.Connection, unit_key: str, log) -> None:
    if unit_key == "p0:shabados":
        _run_shabados(conn, log)
    elif unit_key.startswith("p0:angs:"):
        _run_angs_batch(conn, unit_key, log)
    elif unit_key == "p0:normalize":
        _run_normalize(conn, log)
    else:
        raise ValueError(f"unknown unit key: {unit_key}")


def _http_get(url: str, timeout: int = HTTP_TIMEOUT) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _with_retries(fn, log, label: str):
    delay = 2.0
    last = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last = exc
            log.warning("%s attempt %d/%d failed: %s", label, attempt, MAX_RETRIES, exc)
            if attempt < MAX_RETRIES:
                import time
                time.sleep(delay)
                delay *= 2
    raise last


def _run_shabados(conn: sqlite3.Connection, log) -> None:
    if SHABADOS_DB.exists() and SHABADOS_DB.stat().st_size >= SHABADOS_MIN_BYTES:
        log.info("shabados: already present (%d bytes), skipping download",
                 SHABADOS_DB.stat().st_size)
    else:
        log.info("shabados: downloading %s", SHABADOS_URL)
        tmp = SHABADOS_DB.with_name(SHABADOS_DB.name + ".tmp")
        req = urllib.request.Request(SHABADOS_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as fh:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                fh.write(chunk)
            fh.flush()
        size = tmp.stat().st_size
        if size < SHABADOS_MIN_BYTES:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"shabados download too small: {size} bytes")
        tmp.replace(SHABADOS_DB)
        log.info("shabados: downloaded %d bytes", size)
    # validate it is a sqlite db and record table names
    test = sqlite3.connect(f"file:{SHABADOS_DB}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in test.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    finally:
        test.close()
    meta_set(conn, "shabados_size", SHABADOS_DB.stat().st_size)
    meta_set(conn, "shabados_tables", json.dumps(tables))
    log.info("shabados: tables = %s", ", ".join(tables))


def _raw_path(ang: int):
    return SGGS_RAW_DIR / f"ang_{ang:04d}.json"


def _valid_raw(ang: int) -> bool:
    p = _raw_path(ang)
    if not p.exists():
        return False
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return int(data.get("pageno", -1)) == ang and isinstance(data.get("page"), list)
    except Exception:
        return False


def _fetch_ang(ang: int, log) -> int:
    if _valid_raw(ang):
        return ang
    url = GURBANI_NOW_ANG_URL.format(ang=ang)
    payload = _with_retries(lambda: _http_get(url), log, f"ang {ang}")
    data = json.loads(payload.decode("utf-8"))
    if int(data.get("pageno", -1)) != ang:
        raise RuntimeError(f"ang {ang}: unexpected pageno {data.get('pageno')}")
    if not isinstance(data.get("page"), list) or not data["page"]:
        raise RuntimeError(f"ang {ang}: empty page")
    tmp = _raw_path(ang).with_name(_raw_path(ang).name + ".tmp")
    atomic_write_bytes(tmp, payload)
    tmp.replace(_raw_path(ang))
    return ang


def _run_angs_batch(conn: sqlite3.Connection, unit_key: str, log) -> None:
    rng = unit_key.split(":")[-1]
    start_s, end_s = rng.split("-")
    start, end = int(start_s), int(end_s)
    angs = list(range(start, end + 1))
    failures = []
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futs = {pool.submit(_fetch_ang, a, log): a for a in angs}
        for fut in as_completed(futs):
            ang = futs[fut]
            try:
                fut.result()
            except Exception as exc:  # noqa: BLE001
                failures.append((ang, str(exc)))
    # record whatever succeeded
    now = utcnow()
    rows = []
    for ang in angs:
        if _valid_raw(ang):
            data = json.loads(_raw_path(ang).read_text(encoding="utf-8"))
            rows.append((ang, str(_raw_path(ang)), len(data.get("page", [])), now))
    conn.executemany(
        "INSERT INTO raw_angs(ang, path, line_count, fetched_at) VALUES(?,?,?,?) "
        "ON CONFLICT(ang) DO UPDATE SET path=excluded.path, "
        "line_count=excluded.line_count, fetched_at=excluded.fetched_at", rows)
    conn.commit()
    if failures:
        raise RuntimeError(f"{len(failures)} ang(s) failed in {unit_key}: "
                           + ", ".join(f"{a}: {e}" for a, e in failures[:5]))
    log.info("%s: %d angs ok (%d raw files)", unit_key, len(angs), len(rows))


def _load_manmohan_translations(line_rows):
    """Map Shabad OS Bhai Manmohan Singh English translations onto our line_ids.

    Both datasets have the same 60,555 SGGS lines in the same (ang, lineno) order,
    so we align by (ang, lineno) and ordinal within the group.
    """
    from collections import defaultdict
    if not SHABADOS_DB.exists():
        raise RuntimeError("shabados.sqlite missing; run p0:shabados first")
    conn = sqlite3.connect(f"file:{SHABADOS_DB}?mode=ro", uri=True)
    try:
        rows = list(conn.execute(
            "SELECT l.source_page, l.source_line, t.translation "
            "FROM lines l JOIN shabads s ON s.id=l.shabad_id AND s.source_id=1 "
            "LEFT JOIN translations t ON t.line_id=l.id AND t.translation_source_id=2 "
            "ORDER BY l.source_page, l.order_id, l.id"))
    finally:
        conn.close()
    so_map = defaultdict(list)
    for ang, lineno, txt in rows:
        so_map[(int(ang), int(lineno))].append(txt or "")
    our_map = defaultdict(list)
    for row in line_rows:
        our_map[(row[2], row[3])].append(row[0])
    trans_rows = []
    mismatches = 0
    for key, ids in our_map.items():
        texts = so_map.get(key, [])
        if len(texts) != len(ids):
            mismatches += 1
            continue
        for lid, txt in zip(ids, texts):
            trans_rows.append((lid, "manmohan_en", txt or ""))
    return trans_rows, mismatches


def _text_of(obj) -> str:
    """Extract text from dict/str values."""
    if obj is None:
        return ""
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        for k in ("default", "text", "unicode", "english", "akhar"):
            if k in obj:
                return _text_of(obj[k])
        return ""
    return str(obj)


def _run_normalize(conn: sqlite3.Connection, log) -> None:
    missing = [a for a in range(1, TOTAL_ANGS + 1) if not _valid_raw(a)]
    if missing:
        raise RuntimeError(f"cannot normalize: {len(missing)} raw angs missing "
                           f"(first: {missing[:10]})")
    line_rows = []
    gurmukhi_dropped = 0
    gurmukhi_chars = set()
    shabad_map: dict[str, dict] = {}
    seen_line_ids = set()
    for ang in range(1, TOTAL_ANGS + 1):
        data = json.loads(_raw_path(ang).read_text(encoding="utf-8"))
        for idx, entry in enumerate(data.get("page", []), 1):
            ln = entry.get("line", entry)
            api_id = ln.get("id")
            lineno = int(ln.get("lineno", 0))
            # GurbaniNow emits several entries sharing a lineno (e.g. split lines),
            # so the stable id is ang + position within the ang page.
            line_id = f"A{ang:04d}-{idx:03d}"
            if line_id in seen_line_ids:
                raise RuntimeError(f"duplicate line id {line_id}")
            seen_line_ids.add(line_id)

            tr = ln.get("translation") or {}
            en = _text_of((tr.get("english") or {}).get("default")
                          if isinstance(tr.get("english"), dict) else tr.get("english"))

            tl = ln.get("transliteration") or {}
            dv_raw = _text_of((tl.get("devanagari") or {}).get("text")
                              if isinstance(tl.get("devanagari"), dict)
                              else tl.get("devanagari"))
            g = count_gurmukhi(dv_raw)
            if g:
                gurmukhi_dropped += g
                for ch in dv_raw:
                    if ord(ch) in range(0x0A00, 0x0A80):
                        gurmukhi_chars.add(ch)
            dv = sanitize_devanagari(dv_raw)
            roman = _text_of((tl.get("english") or {}).get("text")
                             if isinstance(tl.get("english"), dict)
                             else tl.get("english"))
            dv_spoken = spoken_devanagari(dv, roman)

            raag = ln.get("raag") or {}
            writer = ln.get("writer") or {}
            shabad_id = str(ln.get("shabadid") or "")
            shabad_id = shabad_id or f"ANG{ang:04d}-{idx:03d}"
            row = (line_id, str(api_id or ""), ang, lineno, shabad_id,
                   str(raag.get("english") or ""), raag.get("id"),
                   str(writer.get("english") or ""), writer.get("id"),
                   en, dv, dv_spoken, ln.get("type"))
            line_rows.append(row)

            info = shabad_map.get(shabad_id)
            if info is None:
                shabad_map[shabad_id] = {
                    "shabad_id": shabad_id, "ang_start": ang, "ang_end": ang,
                    "raag": row[5], "writer": row[7], "first_line_id": line_id,
                    "line_count": 1}
            else:
                info["ang_start"] = min(info["ang_start"], ang)
                info["ang_end"] = max(info["ang_end"], ang)
                info["line_count"] += 1

    # align Shabad OS Manmohan Singh English translations by (ang, lineno, ordinal)
    trans_rows, trans_mismatch = _load_manmohan_translations(line_rows)

    with conn:
        conn.execute("DELETE FROM sggs_lines")
        conn.execute("DELETE FROM sggs_shabads")
        conn.execute("DELETE FROM sggs_translations")
        conn.executemany(
            "INSERT INTO sggs_lines(line_id, api_line_id, ang, lineno, shabad_id, raag, "
            "raag_id, writer, writer_id, translation_en, transliteration_dev, "
            "transliteration_dev_spoken, line_type) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", line_rows)
        conn.executemany(
            "INSERT INTO sggs_shabads(shabad_id, ang_start, ang_end, raag, writer, "
            "first_line_id, line_count) VALUES(:shabad_id,:ang_start,:ang_end,:raag,"
            ":writer,:first_line_id,:line_count)", list(shabad_map.values()))
        conn.executemany(
            "INSERT INTO sggs_translations(line_id, source, text) VALUES(?,?,?)",
            trans_rows)
    meta_set(conn, "sggs_lines_count", len(line_rows))
    meta_set(conn, "sggs_shabads_count", len(shabad_map))
    meta_set(conn, "sggs_translations_count", len(trans_rows))
    meta_set(conn, "manmohan_align_mismatches", trans_mismatch)
    meta_set(conn, "gurmukhi_sanitized_count", gurmukhi_dropped)
    meta_set(conn, "gurmukhi_sanitized_chars",
             json.dumps([f"U+{ord(c):04X}" for c in sorted(gurmukhi_chars)]))
    meta_set(conn, "angs_normalized", TOTAL_ANGS)
    log.info("normalize: %d lines, %d shabads, %d Manmohan EN rows (mismatches=%d); "
             "sanitized %d Gurmukhi glyphs %s",
             len(line_rows), len(shabad_map), len(trans_rows), trans_mismatch,
             gurmukhi_dropped, sorted(f"U+{ord(c):04X}" for c in gurmukhi_chars))
    # sanity: no Gurmukhi left in sggs_lines; spoken form present for every line
    bad = sum(1 for row in line_rows if count_gurmukhi(row[10])
              or count_gurmukhi(row[11]))
    if bad:
        raise RuntimeError(f"Gurmukhi still present in {bad} sggs_lines rows")
    missing_spoken = sum(1 for row in line_rows if not row[11])
    if missing_spoken:
        raise RuntimeError(f"{missing_spoken} sggs_lines rows have no spoken transliteration")
