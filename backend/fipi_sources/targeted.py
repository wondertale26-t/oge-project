"""Locally extract checked tasks and figures from exact public FIPI PDFs."""
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace
from zipfile import ZipFile, ZIP_DEFLATED

import pymupdf as fitz
import pdf_input
import build_fipi_num8 as src
from build_supplement import NoRedirect
from urllib.request import build_opener

COMM = "https://doc.fipi.ru/oge/dlya-predmetnyh-komissiy-subektov-rf/2024/mr_oge_matematika_2024.pdf"
COMM_HASH = "add6c252701bc3f60af79ce6ed2f27bf6301578e5822c08ef99f13c592f80a16"
TIRE_KEYS = ("185", "5,5", "14,8", "561,2", "0,8")


def crop(page, box):
    return {"page": page, "box": box}


def apply(work, out, *, group, local=None):
    if group == "applied":
        year = 2025
        name, digest, *_ = src.EDITIONS[year]
        url = f"{src.ROOT}/{year}/{name}"
        raw = src.pdf_bytes(src.package(year, url, local), digest)
        with fitz.open(stream=raw, filetype="pdf") as doc:
            p = doc[7]
            left = fitz.Rect(25, 45, 405, 430)
            text = p.get_textbox(left * p.derotation_matrix)
            capture = "".join(fr"\s+{n}\s+([0-9]+(?:,[0-9]+)?)" for n in range(1,6))
            m = re.search("Правильный ответ"+capture+r"\s+6\b", text)
            if not m or m.groups() != TIRE_KEYS:
                raise ValueError("Ключи №1–5 ФИПИ‑2025 не совпали с проверенными.")
        shared = [crop(4, [449,177,813,521]), crop(5,[49,54,393,159])]
        block = "fipi-2025-tyres-complete"
        cuts = [[49,160,397,205], [28,232,396,276], [28,304,396,349], [28,377,396,422], [446,50,813,93]]
        tasks = [dict(qid=f"{block}-{i}", number=i, zone=f"{i}.{3*i}", block_id=block,
                      answer=TIRE_KEYS[i-1], answer_key_page=8, condition=[crop(5,box)])
                 for i,box in enumerate(cuts,1)]
        meta = dict(year=year, document="ФИПИ, демонстрационный вариант ОГЭ по математике, 2025",
                    blocks={block:shared}, tasks=tasks)
    elif group == "proofs":
        url, digest = COMM, COMM_HASH
        if local:
            raw = (local / "commission24.pdf").read_bytes()
        else:
            with build_opener(NoRedirect()).open(url, timeout=30) as response:
                raw = response.read(12_000_001)
        if len(raw)>12_000_000 or sha256(raw).hexdigest()!=digest:
            raise ValueError("Документ для предметных комиссий не совпал с проверенным PDF.")
        tasks = [
            dict(qid="fipi-commission24-circles-24", number=24,zone="24.70",
                 condition=[crop(32,[52,85,578,138]),crop(32,[398,148,540,269])],
                 solution=[crop(32,[52,147,572,414])]),
            dict(qid="fipi-commission24-bisector-24", number=24,zone="24.69",
                 condition=[crop(89,[52,430,574,469]),crop(89,[57,488,238,578])],
                 solution=[crop(32,[54,291,571,414])]),
        ]
        meta = dict(year=2024, document="ФИПИ, материалы предметных комиссий по математике, 2024",tasks=tasks)
    else:
        raise ValueError("Неизвестный пакет источника.")
    meta.update(source=url,pdf_sha256=digest)
    pdf=work/"target.pdf"
    manifest=work/"target.json"
    pdf.write_bytes(raw)
    manifest.write_text(json.dumps(meta,ensure_ascii=False),encoding="utf-8")
    rows,assets=pdf_input.make(SimpleNamespace(input=pdf,manifest=manifest),lambda u:u if u==url else None,int)
    if group=="applied":
        common=("Заводская маркировка 165/70 R13. Первое число — ширина шины, "
                "второе — высота боковины в процентах ширины, R означает радиальную шину, "
                "следующее число — диаметр диска в дюймах. 1 дюйм = 25,4 мм; "
                "диаметр колеса равен диаметру диска плюс две высоты боковины. "
                "Допустимые маркировки см. в таблице ФИПИ.")
        questions=(
            "Какая минимальная ширина шины в миллиметрах допускается для диска диаметром 15 дюймов?",
            "На сколько миллиметров радиус колеса с шиной 205/55 R14 больше радиуса колеса с шиной 165/65 R14?",
            "На сколько миллиметров увеличится диаметр колеса при замене заводской шины на 195/50 R15?",
            "Найдите диаметр заводского колеса в миллиметрах.",
            "На сколько процентов увеличится пробег за оборот при замене заводских колёс на 175/60 R14? Округлите до десятых.",
        )
        for row,q in zip(rows,questions,strict=True):
            row["text"]=common+" "+q
    if group=="proofs":
        rows[0]["text"]=("Окружности с центрами E и F пересекаются в C и D. Точки E и F "
                         "расположены по одну сторону от CD. Докажите, что CD и EF перпендикулярны.")
        rows[1]["text"]=("В параллелограмме ABCD сторона AB вдвое больше BC. Точка L — "
                         "середина AB. Докажите, что CL — биссектриса угла BCD.")
        rows[0]["explanation"]=("EC = ED и FC = FD как радиусы соответствующих окружностей. "
                                 "Поэтому обе точки E и F лежат на серединном перпендикуляре к CD. "
                                 "Следовательно, EF перпендикулярна CD.")
        lines=("Так как L — середина AB, имеем LB = AB/2 = BC. Значит, треугольник LBC "
               "равнобедренный и ∠BCL = ∠BLC. Поскольку AB ∥ CD, углы ∠BLC и ∠LCD "
               "равны как накрест лежащие. Следовательно, ∠BCL = ∠LCD, что и требовалось доказать.")
        rows[1]["explanation"]=lines+" Разбор подготовлен для платформы; ниже общие критерии ФИПИ."
        rows[1]["solution_html"]="<p>"+lines+"</p><p>Разбор подготовлен для платформы. Общие критерии ФИПИ:</p>"+rows[1]["solution_html"]
    with ZipFile(out,"x",ZIP_DEFLATED) as z:
        z.writestr("tasks.jsonl","".join(json.dumps(row,ensure_ascii=False)+"\n" for row in rows))
        for name,raw in assets.items():
            z.writestr(name,raw)
