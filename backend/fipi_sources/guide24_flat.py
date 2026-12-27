"""Extract the distinct one-room flat block locally from the verified FIPI 2024 guide."""
import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.request import build_opener,HTTPRedirectHandler
from zipfile import ZipFile,ZIP_DEFLATED

SOURCE="https://doc.fipi.ru/navigator-podgotovki/navigator-oge/MR_matematika_oge_2024.pdf"
SHA="e0a258c40cedefd7081067180a1b180b68e8d1711a21353e4a90a8b05463bdf4"
BLOCK="fipi-guide24-flat-05"
KEYS=("2543","27","13,5","2,5","700")
COMMON=(10,[78,145,563,477])
QUESTIONS=((10,[34,480,564,557]),(10,[34,606,563,635]),(10,[35,703,563,717]),
           (11,[36,96,563,125.5]),(11,[37,165,563,303.5]))
KEY_AREAS=((10,[78,565,563,596]),(10,[78,635,563,692]),(11,[78,55,563,86]),
           (11,[78,125,563,154]),(11,[78,303,563,360]))
SOLUTIONS=(
    "По описанию и плану комната — 2, прихожая — 5, кухня — 4, кладовая — 3. Ответ 2543.",
    "На плане пол санузла занимает 40 клеток. На каждую клетку 50×50 см нужны четыре плитки 25×25 см. Получаем 160 плиток. 26 упаковок содержат 156 плиток, поэтому требуется 27.",
    "Кухня занимает 54 клетки. Площадь клетки 0,5×0,5=0,25 м², поэтому площадь кухни 54×0,25=13,5 м².",
    "На рисунке кладовая имеет стороны 4 и 3 клетки, то есть 2 и 1,5 м. По теореме Пифагора её диагональ √(2²+1,5²)=2,5 м.",
    "Тариф «700»: 600+2×(750−700)=700 руб. В тарифе «1000» весь трафик входит в абонентскую плату 820 руб. Меньший платёж 700 руб.",
)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError("ФИПИ сменил адрес PDF; загрузка остановлена.")

def get(local):
    if local is not None:
        with local.open("rb") as f:raw=f.read(12_000_001)
    else:
        with build_opener(NoRedirect()).open(SOURCE,timeout=30) as f:raw=f.read(12_000_001)
    if len(raw)>12_000_000 or sha256(raw).hexdigest()!=SHA:
        raise ValueError("Исходный PDF не совпал с проверенным ФИПИ‑2024.")
    return raw

def crop(item):
    return {"page":item[0],"box":item[1]}

def build(out, local=None):
    import pymupdf as fitz
    import pdf_input
    raw=get(local)
    with fitz.open(stream=raw,filetype="pdf") as doc:
        for i,((page,box),expected) in enumerate(zip(KEY_AREAS,KEYS,strict=True),1):
            p=doc[page-1]
            text=p.get_textbox(fitz.Rect(box)*p.derotation_matrix)
            found=re.findall(r"Ответ\s*:\s*([0-9][0-9 ]*(?:,[0-9]+)?)\s*\.",text)
            if len(found)!=1 or found[0].strip()!=expected:
                raise ValueError(f"ФИПИ‑2024: не подтверждён ключ №{i}: {text}")
    with TemporaryDirectory() as td:
        folder=Path(td);p=folder/"guide.pdf";manifest=folder/"manifest.json"
        p.write_bytes(raw)
        tasks=[dict(qid=f"{BLOCK}-{i}",number=i,block_id=BLOCK,condition=[crop(q)],zone=f"{i}.{3*i-1}",
             answer=key,answer_key_page=key_area[0]) for i,(q,key,key_area) in enumerate(zip(QUESTIONS,KEYS,KEY_AREAS,strict=True),1)]
        manifest.write_text(json.dumps(dict(pdf_sha256=SHA,source=SOURCE,year=2024,
             document="ФИПИ. Рекомендации по самостоятельной подготовке к ОГЭ по математике, 2024. Однокомнатная квартира",
             tasks=tasks,blocks={BLOCK:[crop(COMMON)]}),ensure_ascii=False),encoding="utf-8")
        rows,images=pdf_input.make(SimpleNamespace(input=p,manifest=manifest),lambda u:u if u==SOURCE else None,int)
        for row,solution in zip(rows,SOLUTIONS,strict=True):
            if re.search(r"Комментарий\.|Ответ:",row["text"]):
                raise ValueError("В условие попала подсказка/ответ.")
            row.update(explanation=solution,solution_html=f"<p>{escape(solution)}</p>",answer_only=False)
    with ZipFile(out,"x",ZIP_DEFLATED) as z:
        z.writestr("tasks.jsonl","".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows))
        for name,raw in images.items(): z.writestr(name,raw)
    return len(rows)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--local",type=Path)
    args=p.parse_args()
    build(args.out,args.local)
