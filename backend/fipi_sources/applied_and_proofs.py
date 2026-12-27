"""Checked source slices of the 2024–25 FIPI demos, with original images and keys."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
from types import SimpleNamespace
import re, json, sys
import pymupdf as fitz
import pdf_input
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"num8-official"))
import build_fipi_num8 as src

KEY_REGEX = re.compile(r"Правильный ответ\s+1\s+(\d+)\s+2\s+(\d+)\s+3\s+(\d+)\s+4\s+(\d+)\s+5\s+(\d+)\s+6\b")

def c(p,box):return {"page":p,"box":box}

def build(out, local):
    all_rows=[]; all_images={}
    with TemporaryDirectory() as d:
        d=Path(d)
        for year in (2024,2025):
            name,checksum,*_=src.EDITIONS[year]
            url=f"https://doc.fipi.ru/oge/demoversii-specifikacii-kodifikatory/{year}/{name}"
            raw=src.pdf_bytes(src.package(year,url,local),checksum)
            tasks=[];blocks={}
            if year==2024:
                block="fipi-demo-2024-applied"
                blocks[block]=[c(4,[446,167,820,531])]
                with fitz.open(stream=raw,filetype="pdf") as doc:
                    match=KEY_REGEX.search(doc[7].get_text())
                    if not match or match.groups()!=('3461','23','68','10','500'):
                        raise ValueError("Не совпала таблица ключей №1–5.")
                boxes=[[27,54,402,143],[27,162,402,231],[27,255,402,314],[27,332,402,392],[446,50,820,286]]
                for n,(box,key) in enumerate(zip(boxes,match.groups()),1):
                    tasks.append(dict(qid=f"fipi-demo-2024-applied-{n}",number=n,condition=[c(5,box)],
                        answer=key,zone=f"{n}.{(n-1)*3+2}",answer_key_page=8,block_id=block))
                parts=(c(7,[448,348,820,375]),c(10,[25,332,403,489]))
                proof="Треугольники BEC и AED равны по трём сторонам: BE = EA, BC = AD, EC = ED. Значит ∠CBE = ∠DAE. Эти углы односторонние при параллельных BC и AD, поэтому их сумма 180°. Каждый равен 90°, следовательно параллелограмм — прямоугольник."
            else:
                parts=(c(7,[448,347,820,385]),c(9,[445,305,820,534]))
                proof="Пусть H — высота трапеции. Точка E лежит на средней линии, поэтому расстояние от E до каждого основания равно H/2. Сумма площадей двух треугольников равна (BC + AD)H/4, тогда как площадь трапеции равна (BC + AD)H/2."
            tasks.append(dict(qid=f"fipi-demo-{year}-24",number=24,zone="24.69",condition=[parts[0]],solution=[parts[1]]))
            (d/"source.pdf").write_bytes(raw)
            (d/"manifest.json").write_text(json.dumps(dict(pdf_sha256=checksum,source=url,year=year,
                   document=f"ФИПИ, официальная демоверсия ОГЭ по математике, {year}",tasks=tasks,blocks=blocks),ensure_ascii=False),encoding="utf-8")
            rows,images=pdf_input.make(SimpleNamespace(input=d/"source.pdf",manifest=d/"manifest.json"),lambda u:u,int)
            rows[-1]["explanation"]=proof
            all_rows.extend(rows);all_images.update(images)
    with ZipFile(out,"w",ZIP_DEFLATED) as z:
        z.writestr("tasks.jsonl","".join(json.dumps(r,ensure_ascii=False)+"\n" for r in all_rows))
        for p,image in all_images.items():z.writestr(p,image)
    print(f"{len(all_rows)} карточек, {len(all_images)} оригинальных фрагментов PDF.")
if __name__=="__main__":
    build(ROOT/"official_2024_2025.zip",ROOT/"num8-official")
