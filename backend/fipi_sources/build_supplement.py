"""Generate checked official FIPI source cards locally, with no text/asset redistribution."""
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import re
import sys
import tempfile
from urllib.request import build_opener, HTTPRedirectHandler
from zipfile import ZipFile, ZIP_DEFLATED

import pdf_input

NAV = "https://doc.fipi.ru/navigator-podgotovki/navigator-oge/MR_matematika_oge_2026.pdf"
COM = "https://doc.fipi.ru/oge/dlya-predmetnyh-komissiy-subektov-rf/2026/mr_oge_matematika_2026.pdf"
EXPECTED = {NAV: "e58cce0fa700f46c28b07c0d4ea4b65943eeb821b9c91428db2928016467c489",
            COM: "ca9ea2f5514132eec96a6daae3e8cede7dd369735ce695a1045f67d6ab8bb746"}
NAMES = {NAV:"Навигатор ФИПИ по математике, ОГЭ 2026",
         COM:"Рекомендации ФИПИ предметным комиссиям по математике, ОГЭ 2026"}
LIMIT = 28_000_000

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("ФИПИ сменил адрес файла; загрузка остановлена.")

def get(url, path):
    with build_opener(NoRedirect()).open(url, timeout=35) as r:
        raw = r.read(LIMIT+1)
    if len(raw)>LIMIT or hashlib.sha256(raw).hexdigest()!=EXPECTED[url]:
        raise ValueError("Источник не совпадает с проверенным PDF: "+url)
    path.write_bytes(raw)

def crop(page, top, bottom, *, left=81, right=556):
    return {"page":page,"box":[left,top,right,bottom]}

def navi_zone(n, flat):
    return f"{n}.{(n-1)*3 + (2 if flat else 3)}"

def nav_meta():
    regions = [
        ("tyres", crop(12,104,448), [(12,470,641.7,642,698),(13,64,94.5,95,269),
           (13,289,304.5,304.6,410),(13,430,459,459.1,548),(13,582,624.8,625,731)]),
        ("stoves", crop(14,78,291), [(14,310,394,402,445),(14,462,479,482,542),
           (14,560,591,594,665),(14,679,709,712,757),(15,77,348,351,616)]),
        ("flat", crop(16,91,498), [(16,521,606,612,655),(16,672,702,706,763),
           (17,77,95,98,141),(17,160,191,195,265),(17,282,481,485,542)])
    ]
    blocks, tasks = {}, []
    for name, shared, areas in regions:
        block = "fipi-nav26-"+name
        blocks[block] = [shared]
        for n,(page,a,b,c,d) in enumerate(areas,1):
            tasks.append(dict(qid=f"{block}-{n}", number=n, block_id=block,
                              zone=navi_zone(n, name=="flat"),
                              condition=[crop(page,a,b)], solution=[crop(page,c,d)],
                              answer_key_page=page))
    return dict(blocks=blocks,tasks=tasks)

def com_meta():
    return dict(tasks=[
        dict(qid="fipi-commission26-24-1",number=24,zone="24.69",
             condition=[crop(78,83,140,left=54,right=570)],
             solution=[crop(78,151,480,left=54,right=571)]),
        dict(qid="fipi-commission26-24-2",number=24,zone="24.69",
             condition=[crop(79,52,93,left=54,right=570)],
             solution=[crop(79,102,317,left=58,right=565)]),
    ])

def run(out):
    try:
        import pymupdf as fitz
    except ImportError as e:
        raise ValueError("Нужен PyMuPDF 2.2 из предыдущего парсера.") from e
    if out.exists():
        raise FileExistsError(out)
    with tempfile.TemporaryDirectory() as work:
        work=Path(work)
        staged=[]
        for i,(url,meta) in enumerate(((NAV,nav_meta()),(COM,com_meta()))):
            pdf,manifest=work/f"{i}.pdf",work/f"{i}.json"
            print("Получаю:",url,flush=True)
            get(url,pdf)
            if url==NAV:
                with fitz.open(pdf) as doc:
                    for t in meta["tasks"]:
                        assert t["number"] in range(1,6)
                        sol=t["solution"][0]
                        page=doc[sol["page"]-1]
                        text=page.get_textbox(fitz.Rect(sol["box"]))
                        found=re.findall(r"(?m)Ответ\s*:\s*([0-9][0-9 \u00a0]*(?:,[0-9]+)?)\s*\.",text)
                        if len(found)!=1:
                            raise ValueError(f'{t["qid"]}: не выделен один ключ.')
                        t["answer"]=re.sub(r"\s","",found[0])
            meta.update(pdf_sha256=EXPECTED[url], year=2026, document=NAMES[url], source=url)
            manifest.write_text(json.dumps(meta,ensure_ascii=False),encoding="utf-8")
            rows,images=pdf_input.make(SimpleNamespace(input=pdf,manifest=manifest), lambda u: u if u==url else None, int)
            for row in rows:
                if row["number"]<=5:
                    if re.search(r"Комментарий\.|Ответ:",row["text"]):
                        raise ValueError("Ключ попал в условие.")
                else:
                    # Model receives handwritten source image plus separately vetted plain proof.
                    if row["qid"].endswith("-1"):
                        row["explanation"]=("В параллелограмме BO = OD. Углы OBK и ODM равны как накрест "
                                            "лежащие при BC ∥ AD, а BOK и DOM вертикальные. "
                                            "По стороне и двум прилежащим углам треугольники BOK и DOM равны; BK = DM.")
                    else:
                        row["explanation"]=("Из BM — биссектрисы угла B и AD ∥ BC получаем ∠ABM = ∠BMA, "
                                            "следовательно AB = AM. Аналогично из CM — биссектрисы угла C "
                                            "получаем ∠DCM = ∠CMD, поэтому CD = DM. В параллелограмме AB = CD, "
                                            "значит AM = DM, и M — середина AD.")
            staged.append((rows,images))
        if sum(len(r) for r,_ in staged)!=17:
            raise ValueError("Не все проверенные карточки сформированы.")
        touched=False
        try:
            with ZipFile(out,"x",compression=ZIP_DEFLATED) as z:
                touched=True
                z.writestr("tasks.jsonl","".join(json.dumps(t,ensure_ascii=False)+"\n" for rows,_ in staged for t in rows))
                names=set()
                for _,assets in staged:
                    for path,raw in assets.items():
                        if path not in names:
                            names.add(path)
                            z.writestr(path,raw)
            with ZipFile(out) as z:
                if z.testzip() is not None:raise ValueError("Контроль CRC не пройден.")
        except BaseException:
            if touched:out.unlink(missing_ok=True)
            raise
    print("Готово: 17 карточек из материалов ФИПИ, включая 3 полных блока №1–5.",flush=True)

if __name__=="__main__":
    try:
        run(Path(sys.argv[1]) if len(sys.argv)>1 else Path("fipi_supplement_2026.zip"))
    except (ValueError,OSError) as exc:
        sys.exit(f"Ошибка: {exc}")
