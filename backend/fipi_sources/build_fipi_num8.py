"""Generate four official FIPI No.8 cards on the user's own machine. No third-party data."""
import argparse
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from urllib.request import build_opener, HTTPRedirectHandler
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = "https://doc.fipi.ru/oge/demoversii-specifikacii-kodifikatory"
# Verified from distinct original PDFs. The 2021–24 sample is repeated; use only 2024.
EDITIONS = {
    2020: ("ma_oge_2020.zip","e848c36fc00d6a6bab95fdccf0dd35d2d839036d61b5f772ac0bd82cfcb1dbe7",
           4,(442,484,814,522),7,"165",r"\sqrt{45}\cdot\sqrt{605}"),
    2024: ("ma_9_2024.zip","a2f117e017e91252011f9ec3e26cdeb9f0d542240129ddf911db56f7f9c41c8b",
           6,(27,53,408,91),8,"125",r"a^{-7}\cdot(a^5)^2\quad\text{при }a=5"),
    2025: ("ma_9_2025.zip","bb05d12e961b906bbb365d2cbe8ba8bf48d5015818bc935472b4babce592b1ea",
           5,(449,334,820,379),8,"9",r"\frac{a^{14}\cdot(b^4)^3}{(a\cdot b)^{12}}\quad\text{при }a=3,\ b=\sqrt{3}"),
    2026: ("ma_9_2026.zip","25ef7b3b449f742f63a0b0478c46a6dbfcf9861c8824c7d3e988a05b06e1cda9",
           5,(446,350,820,397),8,"4",r"\frac{1}{2+\sqrt3}+\frac{1}{2-\sqrt3}"),
}
MAX_ARCHIVE = 16_000_000

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError("ФИПИ сменил URL архива; остановка без скачивания по новому адресу.")

def package(year, url, local):
    files=(local / f"{year}.zip",local / EDITIONS[year][0]) if local else ()
    if local:
        found=next((x for x in files if x.is_file()),None)
        if found is None:
            raise ValueError(f"{year}: не найден локальный архив {files[-1].name}")
        with found.open("rb") as f: raw=f.read(MAX_ARCHIVE+1)
    else:
        with build_opener(NoRedirect()).open(url,timeout=35) as f:
            raw=f.read(MAX_ARCHIVE+1)
    if not raw or len(raw)>MAX_ARCHIVE:
        raise ValueError(f"{year}: неожиданный размер исходного ZIP")
    return raw

def pdf_bytes(zbytes,expected):
    with ZipFile(BytesIO(zbytes)) as z:
        candidates=[m for m in z.infolist() if m.filename.lower().endswith(".pdf") and 0<m.file_size<=16_000_000 and not m.flag_bits&1]
        if not 1<=len(candidates)<=10:
            raise ValueError("не найден допустимый PDF в архиве")
        for item in candidates:
            data=z.read(item)
            if sha256(data).hexdigest()==expected:
                return data
    raise ValueError("официальная демоверсия не совпала с проверенным PDF")

def key(page):
    candidates=[]
    for table in page.find_tables().tables:
        rows=table.extract()
        if rows and rows[0]==["Номер задания","Правильный ответ"]:
            candidates.extend((r[1] or "").strip() for r in rows[1:] if len(r)==2 and r[0]=="8")
    if len(candidates)!=1 or not re.fullmatch(r"[0-9]+",candidates[0]):
        raise ValueError("В таблице ФИПИ не удалось однозначно прочитать короткий ответ №8")
    return candidates[0]

def extract(year, local):
    import pymupdf as fitz
    file, expected, page, box, key_page, expected_answer, formula=EDITIONS[year]
    source=f"{ROOT}/{year}/{file}"
    data=pdf_bytes(package(year,source,local),expected)
    with fitz.open(stream=data,filetype="pdf") as doc:
        if key(doc[key_page-1])!=expected_answer:
            raise ValueError(f"{year}: ключ ФИПИ изменился")
        src=doc[page-1]
        rect=fitz.Rect(box)
        if not src.rect.contains(rect):
            raise ValueError(f"{year}: диапазон задачи вне страницы")
        text=src.get_textbox(rect*src.derotation_matrix)
        if "Найдите значение выражения" not in text or not re.search(r"(?m)^\s*8\s*$",text):
            raise ValueError(f"{year}: выбран неверный фрагмент задания №8")
        png=src.get_pixmap(matrix=fitz.Matrix(1.7,1.7),clip=rect,alpha=False).tobytes("png")
    name="figures/"+sha256(png).hexdigest()+".png"
    verified_text="Найдите значение выражения "+r"\("+formula+r"\)"+"."
    row=dict(qid=f"fipi-demo-{year}-08",number=8,official_position=8,zone="8.22",zones=["8.22"],
             source_id=f"demo-{year}-08",url=source+f"#page={page}&position=8",
             source_provenance={
                 "document":f"ОГЭ {year}, математика, официальная демоверсия",
                 "year":year,"sha256":expected,"classification":"Официальный №8; локальная подтема 8.22",
                 "format":"Оригинальный фрагмент PDF; формула из него проверена отдельно",
                 "condition_pages":[page],"answer_key_page":key_page},
             source_category="Степени и корни",text=verified_text,
             html="<p><img src=\"official-pdf\" alt=\""+escape(verified_text,quote=True)+"\"></p>",
             answer=expected_answer,answer_only=True,image_refs=["official-pdf"],local_images=[name],
             options=[],explanation="",solution_html="",max_points=1)
    return row,name,png

def build(output, local=None):
    if output.exists():
        raise FileExistsError("Выходной ZIP уже существует: "+str(output))
    rows, figures = [],{}
    for year in EDITIONS:
        row,name,png=extract(year,local)
        rows.append(row);figures[name]=png
        print(f"Проверен ФИПИ {year}, задание №8.",flush=True)
    if len(figures)!=len(rows):
        raise ValueError("Обнаружен неожиданный дубль изображения.")
    try:
        with ZipFile(output,"x",ZIP_DEFLATED) as z:
            z.writestr("tasks.jsonl","".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows))
            for name,png in figures.items(): z.writestr(name,png)
    except FileExistsError:
        raise
    except Exception:
        output.unlink(missing_ok=True)
        raise
    with ZipFile(output) as z:
        if z.testzip() is not None:
            output.unlink()
            raise ValueError("Выходной архив не прошёл CRC.")
    return len(rows)

def main():
    parser=argparse.ArgumentParser(description="Собрать четыре уникальные официальные задачи №8 ФИПИ")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--local",type=Path,help="Необязательно: папка с исходными ZIP по годам, без скачивания")
    a=parser.parse_args()
    try:
        n=build(a.out,a.local)
        print(f"Готово: {n} задания; {a.out}",flush=True)
    except (ValueError,ImportError,OSError) as exc:
        print(f"Загрузка или проверка не завершена: {exc}",file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
