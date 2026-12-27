import sqlite3
from demo_state import DB as DB_PATH, require_start

require_start()

# Утверждённый каталог причин ошибок (id, текст, тип)
ERROR_CAUSES = [
    (1, "Невнимательно прочитал условие (пропустил «НЕ», единицы, не тот вопрос)", "внимание"),
    (2, "Забыл или не знал формулу / правило", "знания"),
    (3, "Вычислительная ошибка (ход решения верный)", "внимание"),
    (4, "Выбрал неверный способ решения / перепутал с похожим типом", "умение"),
    (5, "Не понял условие (не смог перевести текст в математику)", "знания"),
    (6, "Ошибка в записи ответа (формат, округление, единицы)", "внимание"),
    (7, "Не хватило времени / торопился", "организация"),
    (8, "Отвечал наугад, не решал", "организация"),
    (9, "Техническая ошибка (не та кнопка, опечатка при вводе)", "организация"),
    (10, "Другая причина (описать своими словами)", "другое"),
]

LAT2CYR = {"A": "А", "B": "В", "C": "С", "D": "Д", "E": "Е", "K": "К",
           "M": "М", "O": "О", "P": "Р", "T": "Т", "X": "Х", "Y": "У", "H": "Н"}

def normalize_class(raw: str) -> str:
    """9 а / 9а / 9 A / 9a -> 9А"""
    s = "".join(raw.split()).upper()
    return "".join(LAT2CYR.get(ch, ch) for ch in s)

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cls TEXT NOT NULL,
    last_name TEXT NOT NULL,
    first_name TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(cls, last_name, first_name)
);

CREATE TABLE IF NOT EXISTS error_causes (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    type TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    qid TEXT NOT NULL,
    kes_code TEXT,
    user_answer TEXT,
    correct_answer TEXT,
    is_correct INTEGER NOT NULL DEFAULT 0,
    is_guessed INTEGER NOT NULL DEFAULT 0,
    used_hint INTEGER NOT NULL DEFAULT 0,
    attempt_no INTEGER NOT NULL DEFAULT 1,
    time_spent_sec INTEGER,
    error_cause_id INTEGER REFERENCES error_causes(id),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS error_free_texts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id INTEGER REFERENCES attempts(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',          -- new / assigned / new_category
    suggested_cause_id INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS task_answers (
    qid TEXT PRIMARY KEY,
    source TEXT NOT NULL,                        -- ai / teacher
    status TEXT NOT NULL DEFAULT 'draft',        -- draft / verified / rejected
    solution TEXT,
    hint TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    verified_by TEXT,
    verified_at TEXT
);

CREATE TABLE IF NOT EXISTS update_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT,
    finished_at TEXT,
    status TEXT,                                 -- running / paused / stopped / done / error
    tasks_added INTEGER DEFAULT 0,
    images_added INTEGER DEFAULT 0,
    note TEXT
);

CREATE INDEX IF NOT EXISTS idx_att_student ON attempts(student_id);
CREATE INDEX IF NOT EXISTS idx_att_kes ON attempts(kes_code);
CREATE INDEX IF NOT EXISTS idx_att_cause ON attempts(error_cause_id);
"""

def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db() -> None:
    conn = get_db()
    conn.executescript(SCHEMA)
    # Засеиваем каталог причин, если пуст
    if conn.execute("SELECT COUNT(*) c FROM error_causes").fetchone()["c"] == 0:
        conn.executemany(
            "INSERT INTO error_causes (id, text, type) VALUES (?, ?, ?)",
            ERROR_CAUSES,
        )
    conn.commit()
    conn.close()

init_db()