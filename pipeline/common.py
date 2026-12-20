"""Shared helpers for the Sikh Religion Vol. 1 -> SGGS linking pipeline.

Durable state lives in work/state.db (SQLite). All file writes are atomic.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORIGINAL_TXT = ROOT / "2015.45269.The-Sikh-Religion--Vol1_djvu.txt"
DATA_DIR = ROOT / "data"
SGGS_DIR = DATA_DIR / "sggs"
SGGS_RAW_DIR = SGGS_DIR / "raw"
SHABADOS_DB = SGGS_DIR / "shabados.sqlite"
WORK_DIR = ROOT / "work"
DB_PATH = WORK_DIR / "state.db"
LOGS_DIR = WORK_DIR / "logs"
REVIEW_DIR = WORK_DIR / "review"
MANIFEST_PATH = WORK_DIR / "manifest.json"
LOCK_PATH = WORK_DIR / ".lock"
OUTPUT_DIR = ROOT / "output"
TESTS_DIR = ROOT / "tests"
FIXTURES_DIR = TESTS_DIR / "fixtures"

SCHEMA_VERSION = 1
GURBANI_NOW_ANG_URL = "https://api.gurbaninow.com/v2/ang/{ang}"
SHABADOS_URL = "https://github.com/shabados/database/releases/download/4.8.7/database.sqlite"
SHABADOS_MIN_BYTES = 100 * 1024 * 1024

GURMUKHI_BLOCK = range(0x0A00, 0x0A80)
# Gurmukhi glyphs that legitimately occur inside GurbaniNow's "devanagari"
# transliteration and must be converted rather than dropped.
DEVA_REPLACEMENTS = {
    "\u0a74": "\u0950",  # ੴ (ik oankar) -> ॐ
}
ZERO_WIDTH = {"\u200b", "\u200c", "\u200d", "\ufeff", "\u00ad"}


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_dirs() -> None:
    for d in (DATA_DIR, SGGS_DIR, SGGS_RAW_DIR, WORK_DIR, LOGS_DIR, REVIEW_DIR,
              OUTPUT_DIR, TESTS_DIR, FIXTURES_DIR):
        d.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------
# atomic file helpers
# --------------------------------------------------------------------------
def atomic_write_bytes(path: Path, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    atomic_write_bytes(path, text.encode(encoding))


def atomic_write_json(path: Path, obj) -> None:
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=2))


# --------------------------------------------------------------------------
# text sanitisation (NO Gurmukhi in outputs)
# --------------------------------------------------------------------------
def sanitize_devanagari(text: str | None) -> str:
    """Return Devanagari transliteration with Gurmukhi glyphs removed/mapped."""
    if not text:
        return ""
    out = []
    for ch in text:
        if ch in ZERO_WIDTH:
            continue
        if ch in DEVA_REPLACEMENTS:
            out.append(DEVA_REPLACEMENTS[ch])
            continue
        if ord(ch) in GURMUKHI_BLOCK:
            continue
        out.append(ch)
    return "".join(out)


def count_gurmukhi(text: str | None) -> int:
    if not text:
        return 0
    return sum(1 for ch in text if ord(ch) in GURMUKHI_BLOCK)


_PUNCT_ONLY = frozenset("॥|।")


def _word_tokens(text: str) -> list[str]:
    return [t for t in text.split() if not all(ch in _PUNCT_ONLY for ch in t)]


def spoken_devanagari(dev: str | None, roman: str | None) -> str:
    """Devanagari transliteration with word-final short vowels elided as spoken.

    GurbaniNow's Devanagari transliteration maps the written Gurmukhi endings
    (final aunkar/ sihari: पुरखु, नामु, सति, मूरति) literally, while its Roman
    transliteration gives the spoken form (purakh, naam, sat, moorat).  Align
    the two token streams and drop a word-final 'ु' (unless Roman ends in 'u')
    or 'ि' (unless Roman ends in 'i').  Falls back to the input if the streams
    cannot be aligned.
    """
    if not dev:
        return ""
    if not roman:
        return dev
    dt = dev.split()
    word_idx = [i for i, t in enumerate(dt)
                if not all(ch in _PUNCT_ONLY for ch in t)]
    rt = _word_tokens(roman)
    out = list(dt)
    a = b = 0
    ok = True
    while a < len(word_idx):
        tok = dt[word_idx[a]]
        if tok in ("ੴ", "ॐ") and rt[b:b + 2] == ["ik", "oankaar"]:
            a += 1
            b += 2
            continue
        if b >= len(rt):
            ok = False
            break
        r = rt[b]
        if tok.endswith("ु") and not r.endswith("u"):
            out[word_idx[a]] = tok[:-1]
        elif tok.endswith("ि") and not r.endswith("i"):
            out[word_idx[a]] = tok[:-1]
        a += 1
        b += 1
    if not ok or b != len(rt):
        return dev
    return " ".join(out)


def gurmukhi_samples(text: str | None) -> list[str]:
    if not text:
        return []
    seen = []
    for ch in text:
        if ord(ch) in GURMUKHI_BLOCK and ch not in seen:
            seen.append(ch)
    return seen


# --------------------------------------------------------------------------
# database
# --------------------------------------------------------------------------
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
    phase INTEGER NOT NULL,
    unit_key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    updated_at TEXT,
    PRIMARY KEY (phase, unit_key)
);
CREATE TABLE IF NOT EXISTS raw_angs (
    ang INTEGER PRIMARY KEY,
    path TEXT NOT NULL,
    line_count INTEGER,
    fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS sggs_lines (
    line_id TEXT PRIMARY KEY,
    api_line_id TEXT,
    ang INTEGER NOT NULL,
    lineno INTEGER NOT NULL,
    shabad_id TEXT,
    raag TEXT,
    raag_id INTEGER,
    writer TEXT,
    writer_id INTEGER,
    translation_en TEXT,
    transliteration_dev TEXT,
    transliteration_dev_spoken TEXT,
    line_type INTEGER
);
CREATE INDEX IF NOT EXISTS idx_sggs_lines_ang ON sggs_lines(ang, lineno);
CREATE INDEX IF NOT EXISTS idx_sggs_lines_shabad ON sggs_lines(shabad_id);
CREATE TABLE IF NOT EXISTS sggs_translations (
    line_id TEXT NOT NULL,
    source TEXT NOT NULL,
    text TEXT,
    PRIMARY KEY (line_id, source)
);
CREATE TABLE IF NOT EXISTS sggs_shabads (
    shabad_id TEXT PRIMARY KEY,
    ang_start INTEGER,
    ang_end INTEGER,
    raag TEXT,
    writer TEXT,
    first_line_id TEXT,
    line_count INTEGER
);
CREATE TABLE IF NOT EXISTS book_lines (
    line_no INTEGER PRIMARY KEY,
    printed_page INTEGER,
    section TEXT,
    chapter TEXT,
    text_raw TEXT,
    text_norm TEXT,
    unit_key TEXT
);
CREATE TABLE IF NOT EXISTS logical_lines (
    id TEXT PRIMARY KEY,
    line_no INTEGER NOT NULL,
    kind TEXT NOT NULL,
    text TEXT,
    ref_line_nos TEXT,
    page INTEGER,
    attached_to TEXT,
    section TEXT,
    chapter TEXT,
    unit_key TEXT
);
CREATE INDEX IF NOT EXISTS idx_logical_line_no ON logical_lines(line_no);
CREATE INDEX IF NOT EXISTS idx_logical_section ON logical_lines(section, chapter, line_no);
CREATE TABLE IF NOT EXISTS sections (
    section TEXT NOT NULL,
    chapter TEXT NOT NULL,
    start_line INTEGER,
    end_line INTEGER,
    start_page INTEGER,
    end_page INTEGER,
    PRIMARY KEY (section, chapter)
);
CREATE TABLE IF NOT EXISTS items (
    item_id TEXT PRIMARY KEY,
    ordinal INTEGER NOT NULL,
    type TEXT NOT NULL,
    section TEXT NOT NULL,
    chapter TEXT,
    unit_key TEXT,
    page_start INTEGER,
    page_end INTEGER,
    line_start INTEGER,
    line_end INTEGER,
    rag_hint TEXT,
    composition_hint TEXT,
    attribution TEXT,
    verse_label TEXT,
    text_en TEXT,
    logical_ids TEXT,
    line_nos TEXT,
    context_before TEXT,
    context_after TEXT,
    duplicate_of TEXT,
    matchable INTEGER NOT NULL DEFAULT 1,
    meta TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_section ON items(section, chapter, ordinal);
CREATE TABLE IF NOT EXISTS candidates (
    item_id TEXT NOT NULL,
    rank INTEGER NOT NULL,
    ang_start INTEGER,
    ang_end INTEGER,
    line_ids TEXT,
    shabad_id TEXT,
    raag TEXT,
    writer TEXT,
    signals TEXT,
    score REAL,
    confidence TEXT,
    method TEXT,
    PRIMARY KEY (item_id, rank)
);
CREATE TABLE IF NOT EXISTS alignments (
    item_id TEXT PRIMARY KEY,
    line_ids TEXT,
    ang_start INTEGER,
    ang_end INTEGER,
    shabad_id TEXT,
    raag TEXT,
    writer TEXT,
    method TEXT,
    score REAL,
    signals TEXT
);
CREATE TABLE IF NOT EXISTS decisions (
    item_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    confidence TEXT,
    method TEXT,
    source TEXT,
    coverage REAL,
    notes TEXT,
    decided_by TEXT,
    decided_at TEXT,
    superseded TEXT
);
CREATE TABLE IF NOT EXISTS other_sources (
    item_id TEXT NOT NULL,
    rank INTEGER NOT NULL,
    source TEXT,
    ref TEXT,
    text TEXT,
    score REAL,
    confidence TEXT,
    method TEXT,
    signals TEXT,
    PRIMARY KEY (item_id, rank)
);
CREATE TABLE IF NOT EXISTS glossary_words (
    word_key TEXT PRIMARY KEY,
    dev TEXT,
    dev_spoken TEXT NOT NULL,
    roman TEXT,
    freq INTEGER NOT NULL DEFAULT 0,
    sample_line_id TEXT,
    sample_ctx_dev TEXT,
    sample_ctx_khalsa TEXT,
    sample_ctx_mm TEXT,
    batch_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_glossary_words_batch ON glossary_words(batch_id);
CREATE TABLE IF NOT EXISTS glossary_mk_refs (
    word_key TEXT PRIMARY KEY,
    mk_id TEXT,
    mk_hw_match TEXT,
    mk_en_clean TEXT,
    mk_hi_clean TEXT
);
CREATE TABLE IF NOT EXISTS glossary_entries (
    word_key TEXT PRIMARY KEY,
    dev_spoken TEXT NOT NULL,
    sense_en TEXT NOT NULL,
    sense_hi TEXT NOT NULL,
    source TEXT NOT NULL,
    confidence TEXT,
    notes TEXT,
    updated_at TEXT
);
"""

# Additive migrations for databases created by earlier schema versions.
_MIGRATIONS = [
    ("other_sources", "signals", "TEXT"),
    ("sggs_lines", "transliteration_dev_spoken", "TEXT"),
]


def get_db() -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    for table, column, decl in _MIGRATIONS:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version', ?)",
                 (str(SCHEMA_VERSION),))
    conn.commit()


def meta_get(conn: sqlite3.Connection, key: str, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def meta_set(conn: sqlite3.Connection, key: str, value) -> None:
    conn.execute("INSERT INTO meta(key, value) VALUES(?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, str(value)))
    conn.commit()


# --------------------------------------------------------------------------
# tasks
# --------------------------------------------------------------------------
def add_tasks(conn: sqlite3.Connection, phase: int, unit_keys) -> None:
    now = utcnow()
    conn.executemany(
        "INSERT OR IGNORE INTO tasks(phase, unit_key, status, attempts, updated_at) "
        "VALUES(?, ?, 'pending', 0, ?)",
        [(phase, k, now) for k in unit_keys])
    conn.commit()


def task_counts(conn: sqlite3.Connection) -> dict:
    out: dict = {}
    for row in conn.execute(
            "SELECT phase, status, COUNT(*) AS n FROM tasks GROUP BY phase, status "
            "ORDER BY phase, status"):
        out.setdefault(row["phase"], {})[row["status"]] = row["n"]
    return out


# --------------------------------------------------------------------------
# single-writer lock
# --------------------------------------------------------------------------
def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def acquire_lock() -> None:
    ensure_dirs()
    if LOCK_PATH.exists():
        try:
            info = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
            owner = int(info.get("pid", 0))
        except Exception:
            owner = 0
        if owner and owner != os.getpid() and pid_alive(owner):
            raise RuntimeError(
                f"Another pipeline process is running (pid {owner}). "
                f"If that is wrong, delete {LOCK_PATH}")
        LOCK_PATH.unlink(missing_ok=True)
    atomic_write_json(LOCK_PATH, {"pid": os.getpid(), "started_at": utcnow()})


def release_lock() -> None:
    try:
        if LOCK_PATH.exists():
            info = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
            if int(info.get("pid", 0)) == os.getpid():
                LOCK_PATH.unlink(missing_ok=True)
    except Exception:
        pass


# --------------------------------------------------------------------------
# logging
# --------------------------------------------------------------------------
def setup_logging(name: str = "pipeline") -> logging.Logger:
    ensure_dirs()
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        fh = logging.FileHandler(LOGS_DIR / f"run-{stamp}.log", encoding="utf-8")
        fh.setFormatter(fmt)
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        logger.addHandler(fh)
        logger.addHandler(sh)
    return logger
