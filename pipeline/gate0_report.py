"""Write Gate 0 review report + phase-0 JSONL projections."""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402
from common import OUTPUT_DIR, REVIEW_DIR, atomic_write_text, count_gurmukhi  # noqa: E402


def main() -> int:
    conn = common.get_db()
    common.init_db(conn)

    # projections
    lines_text = []
    for r in conn.execute(
            "SELECT line_id, ang, lineno, shabad_id, raag, writer, translation_en, "
            "transliteration_dev, transliteration_dev_spoken "
            "FROM sggs_lines ORDER BY ang, line_id"):
        lines_text.append(json.dumps({
            "line_id": r["line_id"], "ang": r["ang"], "lineno": r["lineno"],
            "shabad_id": r["shabad_id"], "raag": r["raag"], "writer": r["writer"],
            "transliteration_dev": r["transliteration_dev"],
            "transliteration_dev_spoken": r["transliteration_dev_spoken"],
            "translation_en": r["translation_en"]}, ensure_ascii=False))
    atomic_write_text(OUTPUT_DIR / "sggs_lines.jsonl", "\n".join(lines_text) + "\n")

    shabads_text = []
    for r in conn.execute("SELECT * FROM sggs_shabads ORDER BY ang_start, shabad_id"):
        shabads_text.append(json.dumps(dict(r), ensure_ascii=False))
    atomic_write_text(OUTPUT_DIR / "sggs_shabads.jsonl", "\n".join(shabads_text) + "\n")

    meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta")}
    out = ["# Gate 0 — SGGS data acquisition report", ""]
    for k in ("sggs_lines_count", "sggs_shabads_count", "sggs_translations_count",
              "manmohan_align_mismatches", "gurmukhi_sanitized_count",
              "gurmukhi_sanitized_chars", "shabados_size", "shabados_tables"):
        out.append(f"- {k}: {meta.get(k)}")
    out.append("")
    for ang in (1, 462, 1410):
        out.append(f"## Ang {ang} (sample)")
        q = (
            "SELECT l.line_id, l.lineno, l.raag, l.writer, "
            "COALESCE(l.transliteration_dev_spoken, l.transliteration_dev) AS dev, "
            "l.translation_en, t.text AS manmohan "
            "FROM sggs_lines l LEFT JOIN sggs_translations t "
            "ON t.line_id = l.line_id AND t.source = 'manmohan_en' "
            "WHERE l.ang = ? ORDER BY l.line_id LIMIT 6")
        for r in conn.execute(q, (ang,)):
            out.append(f"- [{r['line_id']}] L{r['lineno']} | {r['raag']} | {r['writer']}")
            out.append(f"  - dev: {(r['dev'] or '')[:170]}")
            out.append(f"  - en (Khalsa): {(r['translation_en'] or '')[:150]}")
            out.append(f"  - en (Manmohan): {(r['manmohan'] or '')[:150]}")
        out.append("")
    atomic_write_text(REVIEW_DIR / "gate0_data.md", "\n".join(out) + "\n")

    for p in (OUTPUT_DIR / "sggs_lines.jsonl", OUTPUT_DIR / "sggs_shabads.jsonl"):
        t = p.read_text(encoding="utf-8")
        print(p.name, "bytes", len(t.encode("utf-8")), "gurmukhi", count_gurmukhi(t))
    print("\n".join(out[:30]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
