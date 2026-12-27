"""Paths of this standalone build. Packaged bank and local demo state never mix."""
from pathlib import Path
import json
import os
import re
import sqlite3
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / ".oge-demo"
DB = HOME / "demo.sqlite3"
TEACHER = HOME / "teacher.json"
ROWS = HOME / "imported.jsonl"
ASSETS = HOME / "assets"
CACHE = HOME / "svg-png"
HOST, PORT = "127.0.0.1", 8000
BUILTIN = (ROOT / "data/tasks.jsonl", ROOT / "data/informatics.jsonl", ROOT / "data/source_tasks_v4.jsonl",
           ROOT / "data/defense_extra.jsonl", ROOT / "data/official_defense.jsonl")
APP_ID = 0x4F474544  # OGED
_started = False


def _direct(path):
    if path.resolve() != path or path.is_symlink():
        raise RuntimeError(f"Хранилище OGE FIPI не должно содержать ссылок: {path.name}")
    return path


def prepare():
    global _started, ROWS
    import bank_layers
    ROWS = bank_layers.rows_path(HOME, bank_layers.selection(HOME)["active"])
    old = (ROOT / "backend/students.db", ROOT / "backend/admin_secret.json", ROOT / "backend/.env")
    if any(p.exists() or p.is_symlink() for p in old):
        raise RuntimeError("Эта папка содержит рабочие данные. Распакуйте OGE FIPI в новую папку.")
    _direct(HOME).mkdir(mode=0o700, exist_ok=True)
    for p in (DB, TEACHER, ROWS, ASSETS, CACHE, *(Path(str(DB) + s) for s in ("-wal", "-shm", "-journal"))):
        _direct(p)
    if DB.exists():
        from contextlib import closing
        with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as c:
            if c.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
                raise RuntimeError("База не принадлежит этой сборке. Запустите в новой папке; исходная база не изменена.")
    else:
        with sqlite3.connect(DB) as c:
            c.execute(f"PRAGMA application_id = {APP_ID}")
    for path in (ASSETS, CACHE):
        path.mkdir(mode=0o700, exist_ok=True)
    _started = True


def require_start():
    if not _started:
        raise RuntimeError("Используйте start.bat. Сервер OGE FIPI работает только локально.")


def asset_path(rel):
    rel = str(rel).replace("\\", "/")
    if rel.startswith("demo-imports/"):
        name = rel.removeprefix("demo-imports/")
        if not re.fullmatch(r"[a-f0-9]{64}\.(?:svg|png|jpg|jpeg|webp|gif)", name):
            raise ValueError("Недопустимый путь к рисунку демоверсии")
        return _direct(ASSETS / name)
    p = (ROOT / rel).resolve()
    if ROOT not in p.parents:
        raise ValueError("Недопустимый путь к рисунку")
    return p


def write_teacher(record):
    path = None
    try:
        with tempfile.NamedTemporaryFile(dir=HOME, encoding="utf-8", mode="w", delete=False) as f:
            path = Path(f.name)
            json.dump(record, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        path.replace(_direct(TEACHER))
    finally:
        if path is not None:
            path.unlink(missing_ok=True)
