"""Task runner for the pipeline.

Usage examples:
  python pipeline/run.py                      # run all remaining work
  python pipeline/run.py --phase 0            # only phase 0
  python pipeline/run.py --stop-after 5       # pause after 5 units
  python pipeline/run.py --only-unit p0:normalize
  python pipeline/run.py --until-gate 0       # stop at review gate 0
  python pipeline/run.py --reset-failed
  python pipeline/run.py --reset-unit p0:angs:0001-0020
  python pipeline/run.py --reset-phase 0
"""
from __future__ import annotations

import argparse
import importlib
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402
from common import (DB_PATH, acquire_lock, add_tasks, get_db, init_db,  # noqa: E402
                    release_lock, setup_logging, task_counts, utcnow)
import status as status_mod  # noqa: E402

MAX_PHASE = 7


def phase_module_names(phase: int) -> list[str]:
    """All modules for a phase (e.g. p3a_align_ordered, p3b_match_story)."""
    return [p.stem for p in sorted(HERE.glob(f"p{phase}*.py"))]


def phase_module_name(phase: int) -> str | None:
    names = phase_module_names(phase)
    return names[0] if names else None


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Sikh Vol.1 -> SGGS linking pipeline runner")
    p.add_argument("--phase", type=int, action="append", default=None,
                   help="restrict to phase N (repeatable). Default: all available phases")
    p.add_argument("--stop-after", type=int, default=None,
                   help="pause after processing N units")
    p.add_argument("--only-unit", default=None, help="run only this exact unit_key")
    p.add_argument("--until-gate", type=int, default=None,
                   help="run phases <= N only, then stop at the review gate")
    p.add_argument("--fail-fast", action="store_true",
                   help="stop at first failed unit instead of continuing")
    p.add_argument("--reset-failed", action="store_true",
                   help="set failed tasks back to pending")
    p.add_argument("--reset-unit", action="append", default=[],
                   help="reset one unit_key back to pending (repeatable)")
    p.add_argument("--reset-phase", type=int, action="append", default=[],
                   help="reset all tasks of phase N back to pending (repeatable)")
    p.add_argument("--verify", action="store_true", help="run integrity checks and exit")
    return p.parse_args(argv)


def next_pending(conn, phases, only_unit=None):
    q_phases = ",".join("?" for _ in phases)
    sql = (f"SELECT phase, unit_key FROM tasks WHERE status='pending' "
           f"AND phase IN ({q_phases})")
    params = list(phases)
    if only_unit:
        sql += " AND unit_key=?"
        params.append(only_unit)
    sql += " ORDER BY phase, rowid LIMIT 1"
    return conn.execute(sql, params).fetchone()


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        acquire_lock()
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    try:
        conn = get_db()
        init_db(conn)
        log = setup_logging("run")

        # Any interrupted unit is simply re-queued (single-writer lock guarantees no owner).
        cur = conn.execute(
            "UPDATE tasks SET status='pending', updated_at=? WHERE status='in_progress'",
            (utcnow(),))
        if cur.rowcount:
            log.info("re-queued %d interrupted unit(s)", cur.rowcount)
        conn.commit()

        # resets
        if args.reset_failed:
            n = conn.execute("UPDATE tasks SET status='pending', error=NULL, updated_at=? "
                             "WHERE status='failed'", (utcnow(),)).rowcount
            conn.commit()
            log.info("reset %d failed task(s) to pending", n)
        for key in args.reset_unit:
            n = conn.execute("UPDATE tasks SET status='pending', error=NULL, updated_at=? "
                             "WHERE unit_key=?", (utcnow(), key)).rowcount
            conn.commit()
            log.info("reset unit %s (%d task row)", key, n)
        for ph in args.reset_phase:
            n = conn.execute("UPDATE tasks SET status='pending', error=NULL, updated_at=? "
                             "WHERE phase=?", (utcnow(), ph)).rowcount
            conn.commit()
            log.info("reset phase %d (%d task(s))", ph, n)

        # decide phases to register/run
        if args.phase:
            phases = sorted(set(args.phase))
        else:
            phases = [ph for ph in range(0, MAX_PHASE + 1)
                      if phase_module_name(ph) is not None]
        if args.until_gate is not None:
            phases = [ph for ph in phases if ph <= args.until_gate]

        modules = {}  # unit-key prefix -> module (e.g. "p3a", "p3b")
        for ph in phases:
            names = phase_module_names(ph)
            if not names:
                log.error("no module found for phase %d", ph)
                return 2
            for name in names:
                mod = importlib.import_module(name)
                prefix = name.split("_", 1)[0]
                modules[prefix] = mod
                mod.register(conn)
        if not phases:
            log.info("nothing to run (no phase modules registered)")
            status_mod.write_manifest(conn)
            return 0

        log.info("runner start: phases=%s only_unit=%s stop_after=%s",
                 phases, args.only_unit, args.stop_after)
        processed = 0
        failed = 0
        interrupted = False
        while True:
            if args.stop_after is not None and processed >= args.stop_after:
                log.info("stop-after reached (%d units processed)", processed)
                break
            row = next_pending(conn, phases, args.only_unit)
            if row is None:
                log.info("no pending tasks left for phases %s", phases)
                break
            ph, key = row["phase"], row["unit_key"]
            mod = modules.get(key.split(":", 1)[0])
            if mod is None:
                log.error("no module loaded for task %s", key)
                conn.execute("UPDATE tasks SET status='failed', error=?, updated_at=? "
                             "WHERE phase=? AND unit_key=?",
                             ("no module for prefix", utcnow(), ph, key))
                conn.commit()
                failed += 1
                processed += 1
                continue
            conn.execute(
                "UPDATE tasks SET status='in_progress', attempts=attempts+1, "
                "updated_at=? WHERE phase=? AND unit_key=?", (utcnow(), ph, key))
            conn.commit()
            try:
                mod.run_unit(conn, key, log)
            except KeyboardInterrupt:
                conn.rollback()
                conn.execute("UPDATE tasks SET status='pending', updated_at=? "
                             "WHERE phase=? AND unit_key=?", (utcnow(), ph, key))
                conn.commit()
                log.warning("interrupted while running %s; re-queued for resume", key)
                interrupted = True
                break
            except Exception as exc:  # noqa: BLE001
                conn.rollback()
                err = f"{type(exc).__name__}: {exc}"
                conn.execute("UPDATE tasks SET status='failed', error=?, updated_at=? "
                             "WHERE phase=? AND unit_key=?", (err, utcnow(), ph, key))
                conn.commit()
                log.error("unit %s FAILED: %s", key, err)
                log.debug("%s", traceback.format_exc())
                failed += 1
                processed += 1
                if args.fail_fast:
                    break
                continue
            else:
                conn.execute("UPDATE tasks SET status='done', error=NULL, updated_at=? "
                             "WHERE phase=? AND unit_key=?", (utcnow(), ph, key))
                conn.commit()
                processed += 1
                log.info("done %s (%d processed)", key, processed)

        status_mod.write_manifest(conn)
        counts = task_counts(conn)
        log.info("runner stop: processed=%d failed=%d counts=%s", processed, failed, counts)
        if args.verify:
            ok = status_mod.run_verify(conn, log)
            return 0 if ok else 1
        return 130 if interrupted else (0 if failed == 0 else 1)
    finally:
        release_lock()


if __name__ == "__main__":
    sys.exit(main())
