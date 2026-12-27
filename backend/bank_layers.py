"""Local catalogue revisions: history and current exercises have different lifetimes.

The original import file and every revision keep their own teacher annotations.
A small, atomically replaced pointer chooses the active file. Retired cards stay
addressable for existing attempts, exams, file references and saved variants.
"""
from pathlib import Path
import json
import re
import tempfile
import os

DEFAULT = "original"
KEY = re.compile(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{12}")


def direct(path):
    if path.is_symlink() or path.resolve() != path:
        raise ValueError(f"Недопустимый путь к каталогу: {path.name}.")
    return path


def rows_path(home, key):
    direct(home)
    if key == DEFAULT:
        return direct(home / 'imported.jsonl')
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise ValueError("Неизвестный идентификатор каталога.")
    return direct(direct(home / 'bank-editions') / (key + '.jsonl'))


def pointer(home):
    return direct(direct(home) / 'bank-selection.json')


def selection(home):
    path = pointer(home)
    if not path.exists():
        return dict(version=1, active=DEFAULT, previous=[], editions={DEFAULT: True})
    if not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError("Неверный файл выбора каталога.")
    obj = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(obj, dict) or obj.get("version") != 1
            or not isinstance(obj.get("editions"), dict)
            or obj["editions"].get(DEFAULT) is not True
            or not isinstance(obj.get("previous"), list)
            or obj.get("active") not in obj["editions"]
            or any(k not in obj["editions"] for k in obj["previous"])):
        raise ValueError("Повреждён список каталогов. Восстановите папку .oge-demo из копии.")
    for key, builtin in obj["editions"].items():
        path = rows_path(home, key)
        if type(builtin) is not bool or (key != DEFAULT and not path.is_file()):
            raise ValueError(f"Нет сохранённого каталога: {key}.")
    return obj


def read_rows(home, key):
    path = rows_path(home,key)
    if key == DEFAULT and not path.exists():
        return []
    with path.open(encoding="utf-8-sig") as src:
        result = [json.loads(line) for line in src if line.strip()]
    if (key != DEFAULT and not result) or any(not isinstance(t,dict) or not t.get("qid") for t in result):
        raise ValueError("Неверные строки каталога: "+key)
    return result


def inactive(home, config, live_ids):
    """Inactive QIDs are never selected in place of active ones."""
    consumed = set(live_ids)
    for key in reversed(config["editions"]):
        if key == config["active"]:
            continue
        for row in read_rows(home, key):
            qid = str(row["qid"])
            if qid in consumed:
                continue
            consumed.add(qid)
            yield row


def all_records(home, builtin):
    config = selection(home)
    keep_original = config["editions"][config["active"]]
    consumed = set()
    for path in builtin:
        with path.open(encoding="utf-8-sig") as src:
            for line in src:
                if not line.strip():
                    continue
                row = json.loads(line)
                consumed.add(str(row["qid"]))
                if not keep_original:
                    row["_retired_bank"] = True
                yield row
    for row in read_rows(home, config["active"]):
        if str(row["qid"]) in consumed:
            raise ValueError("Повтор ID в рабочем каталоге: "+str(row["qid"]))
        consumed.add(str(row["qid"]))
        yield row
    for row in inactive(home, config, consumed):
        row["_retired_bank"] = True
        yield row


def publish(home, config):
    """No mutation of existing banks. One replace is the only commit point."""
    path = pointer(home)
    data = json.dumps(config,ensure_ascii=False,indent=2).encode("utf-8")
    if len(data) > 2_000_000:
        raise ValueError("Переполнен журнал переключений.")
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=home,delete=False) as f:
            temp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
