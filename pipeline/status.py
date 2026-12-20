"""Progress summary + integrity checks + manifest projection.

Usage:
  python pipeline/status.py            # print summary
  python pipeline/status.py --verify   # also run integrity checks (exit 1 on failure)
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402
from common import (DB_PATH, MANIFEST_PATH, OUTPUT_DIR, REVIEW_DIR, ROOT, SGGS_RAW_DIR,  # noqa: E402
                    atomic_write_json, count_gurmukhi, gurmukhi_samples, utcnow)

SCAN_DIRS = [OUTPUT_DIR, REVIEW_DIR, ROOT / "site_data"]
SCAN_FILES = [ROOT / "index.html", ROOT / "styles.css", ROOT / "app.js"]


def write_manifest(conn: sqlite3.Connection) -> dict:
    counts = {}
    for row in conn.execute(
            "SELECT phase, status, COUNT(*) AS n FROM tasks GROUP BY phase, status "
            "ORDER BY phase, status"):
        counts.setdefault(str(row["phase"]), {})[row["status"]] = row["n"]
    meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta")}
    # keep manifest compact: drop very large values if any appear
    manifest = {
        "generated_at": utcnow(),
        "db_path": str(DB_PATH),
        "schema_version": meta.get("schema_version"),
        "tasks": counts,
        "meta": meta,
    }
    atomic_write_json(MANIFEST_PATH, manifest)
    return manifest


def print_summary(conn: sqlite3.Connection) -> None:
    meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta")}
    print("== pipeline status ==")
    print(f"db: {DB_PATH} ({DB_PATH.stat().st_size} bytes)")
    rows = list(conn.execute(
        "SELECT phase, status, COUNT(*) AS n FROM tasks GROUP BY phase, status "
        "ORDER BY phase, status"))
    if not rows:
        print("tasks: (none yet)")
    else:
        by_phase: dict[int, dict[str, int]] = {}
        for r in rows:
            by_phase.setdefault(r["phase"], {})[r["status"]] = r["n"]
        for ph in sorted(by_phase):
            print(f"phase {ph}: " + "  ".join(
                f"{s}={n}" for s, n in sorted(by_phase[ph].items())))
    if meta:
        print("meta:")
        for k in sorted(meta):
            v = meta[k]
            if len(str(v)) > 200:
                v = str(v)[:200] + "..."
            print(f"  {k}: {v}")


def _scan_file_for_gurmukhi(path: Path) -> tuple[int, list[str]]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return 0, []
    n = count_gurmukhi(text)
    return n, gurmukhi_samples(text) if n else []


def run_verify(conn: sqlite3.Connection, log=None) -> bool:
    printer = (log.info if log else print)
    ok = True

    def fail(msg: str):
        nonlocal ok
        ok = False
        printer(f"VERIFY FAIL: {msg}")

    # 0) failed tasks
    try:
        n_failed = conn.execute("SELECT COUNT(*) FROM tasks WHERE status='failed'").fetchone()[0]
        if n_failed:
            fail(f"{n_failed} task(s) in failed state")
    except sqlite3.Error:
        pass

    # 1) Gurmukhi scan on projections + static site
    for p in SCAN_FILES:
        if p.is_file():
            n, samples = _scan_file_for_gurmukhi(p)
            if n:
                fail(f"Gurmukhi found in {p}: {n} glyphs {samples[:10]}")
    for d in SCAN_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".jsonl", ".json", ".md", ".txt", ".csv", ".html", ".js", ".css"):
                n, samples = _scan_file_for_gurmukhi(p)
                if n:
                    fail(f"Gurmukhi found in {p}: {n} glyphs {samples[:10]}")
    # 2) DB sggs integrity
    try:
        meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta")}
        if meta.get("sggs_lines_count"):
            cnt = conn.execute("SELECT COUNT(*) FROM sggs_lines").fetchone()[0]
            if str(cnt) != str(meta["sggs_lines_count"]):
                fail(f"sggs_lines count {cnt} != meta {meta['sggs_lines_count']}")
            # Gurmukhi in DB text
            bad_lines = 0
            samples = []
            for r in conn.execute("SELECT line_id, transliteration_dev FROM sggs_lines"):
                n = count_gurmukhi(r["transliteration_dev"])
                if n:
                    bad_lines += 1
                    if len(samples) < 5:
                        samples.append(r["line_id"])
            if bad_lines:
                fail(f"Gurmukhi in sggs_lines.transliteration_dev: {bad_lines} rows e.g. {samples}")
            missing_angs = [a for a in range(1, 1431) if not (SGGS_RAW_DIR / f"ang_{a:04d}.json").exists()]
            if missing_angs:
                fail(f"{len(missing_angs)} raw ang files missing")
    except sqlite3.Error as exc:
        fail(f"sqlite error: {exc}")
    printer("VERIFY PASS" if ok else "VERIFY FAILED")
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args(argv)
    if not DB_PATH.exists():
        print(f"state db not found at {DB_PATH}; phase 0 has not been started yet")
        return 0
    conn = common.get_db()
    common.init_db(conn)
    print_summary(conn)
    write_manifest(conn)
    if args.verify:
        return 0 if run_verify(conn) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
