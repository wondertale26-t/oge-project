"""Entrypoint used by start.bat. No network binds except the local loopback."""
import argparse
import json
import re
import os
import secrets
import socket
import sys
import threading
import webbrowser
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
for path in (BACKEND.parent, BACKEND):
    sys.path.insert(0, str(path))

import demo_state as state


def start_accounts(tasks, reset):
    from study_v6 import seed_demo_students
    import platform_v2 as v2

    seed_demo_students({t["qid"]: t for t in tasks}, v2.db, target=10)
    from school import histories
    histories(v2.db,tasks)
    messages = []
    preset = state.ROOT / "data/presentation_accounts.json"
    hashes = json.loads(preset.read_text(encoding="utf-8")) if preset.is_file() and not reset else {}
    if hashes and (set(hashes)!={"admin","student"} or
                   any(not isinstance(x,str) or not re.fullmatch(r"[a-f0-9]{32}:[a-f0-9]{128}",x) for x in hashes.values())):
        raise ValueError("Повреждены стартовые данные учётных записей.")
    def credential(login, label):
        if login in hashes:
            return hashes[login]
        pw = secrets.token_urlsafe(12)
        messages.append(f"{label}: {login} / {pw}")
        return v2.password_hash(pw)
    if not state.TEACHER.exists() or reset:
        state.write_teacher({"login": "admin", "hash":credential("admin","Учитель")})
    with v2.db() as c:
        sid = c.execute("SELECT MIN(student_id) FROM demo_students").fetchone()[0]
        record = c.execute("SELECT login FROM credentials WHERE student_id=?", (sid,)).fetchone()
        if not record or reset:
            c.execute("INSERT INTO credentials VALUES(?,?,?) ON CONFLICT(student_id) DO UPDATE SET login=excluded.login,password_hash=excluded.password_hash",
                      (sid, "student", credential("student","Ученик")))
        if reset:
            c.execute("DELETE FROM sessions WHERE role='teacher' OR student_id=?", (sid,))
    if messages:
        print("Сохраните эти пароли локально. Они показываются только при создании/сбросе.", flush=True)
        for msg in messages:
            print(msg, flush=True)
    else:
        print("Постоянные учётные записи: admin и student. Пароли существующих профилей не изменены.", flush=True)


def main(argv=None):
    cli = argparse.ArgumentParser(description="OGE FIPI")
    cli.add_argument("--reset-logins", action="store_true", help="сменить оба пароля, не удаляя статистику")
    cli.add_argument("--skip-official", action="store_true", help="запуск сайта без загрузки недостающих материалов ФИПИ")
    args = cli.parse_args(argv)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((state.HOST, state.PORT))
        except OSError:
            raise RuntimeError("Порт 8000 занят. Остановите прежний сервер (Ctrl+C), затем снова запустите start.bat.") from None
        listener.listen()
        state.prepare()
        if not args.skip_official:
            try:
                from prepare_official import prepare
                prepare()
            except Exception as exc:
                print(f"Материалы ФИПИ не обновлены: {exc}. Сайт запускается с имеющимся банком.",flush=True)
        from backend.main import app, TASKS
        import uvicorn
        start_accounts(TASKS, args.reset_logins)
        url = f"http://{state.HOST}:{state.PORT}"
        print(f"\nЛокальный режим. Не публикуйте базу и не вводите реальные данные.\n"
              f"Кабинет ученика: {url}/\nКабинет учителя: {url}/teacher.html\nОстановить: Ctrl+C", flush=True)
        server = uvicorn.Server(uvicorn.Config(app, host=state.HOST, port=state.PORT,
                                               access_log=False, proxy_headers=False, server_header=False))
        if os.getenv("OGE_NO_BROWSER") != "1":
            def open_browser():
                import time
                for _ in range(150):
                    if server.started:
                        webbrowser.open(url + "/")
                        return
                    if server.should_exit:
                        return
                    time.sleep(.1)
            threading.Thread(target=open_browser, daemon=True).start()
        server.run(sockets=[listener])


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Не удалось запустить OGE FIPI: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None
