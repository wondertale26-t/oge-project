from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from hashlib import sha256
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.request import build_opener, HTTPRedirectHandler
import re,json
import pymupdf as fitz
import pdf_input

URL="https://doc.fipi.ru/o-nas/novosti/metodicheskiye-rekomendatsii-po-samostoyatelnoy-podgotovke-k-oge/matematika-oge.pdf"
SHA="e6ff4a5ad4a051f310ba872c7d73881cd01f1dffde8438a6197c01b748a01c97"
ROOT=Path(__file__).resolve().parent
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError("Источник сменил адрес.")
def c(box):return dict(page=box[0],box=box[1:])
def build(out=None):
    with build_opener(NoRedirect()).open(URL,timeout=30) as f:raw=f.read(3_000_000)
    if sha256(raw).hexdigest()!=SHA:raise ValueError("Хеш источника не совпал.")
    block="fipi-guide2020-borisovo"
    qs=[[11,35,81,567,151],[11,35,197,567,231],[11,35,302,567,337],[11,35,397,567,418],[11,35,478,567,665]]
    ss=[[11,80,157,567,190],[11,80,234,567,298],[11,80,343,567,391],[11,80,423,567,471],[11,80,671,567,760]]
    entries=[]
    with fitz.open(stream=raw,filetype="pdf") as doc:
        for i,(q,sol,expected) in enumerate(zip(qs,ss,("1243","20","20","96","63800")),1):
            p=doc[sol[0]-1]
            text=p.get_textbox(fitz.Rect(sol[1:])*p.derotation_matrix)
            found=re.findall(r"Ответ\s*:\s*([0-9][0-9 \xa0]*)",text)
            if len(found)!=1 or re.sub(r"\s","",found[0])!=expected:raise ValueError(f"Не сошёлся официальный ключ №{i}: {text}")
            entries.append(dict(qid=block+'-'+str(i),number=i,block_id=block,condition=[c(q)],zone=f"{i}.{3*(i-1)+2}",
                                answer=expected,answer_key_page=11))
    with TemporaryDirectory() as td:
        d=Path(td); p=d/"orig.pdf";m=d/"manifest.json"
        p.write_bytes(raw)
        m.write_text(json.dumps(dict(pdf_sha256=SHA,source=URL,year=2020,document="ФИПИ, рекомендации по самостоятельной подготовке к ОГЭ, 2020",
                                tasks=entries,blocks={block:[c([10,80,382,562,763])] })),encoding="utf-8")
        rows, images=pdf_input.make(SimpleNamespace(input=p,manifest=m),lambda u:u,int)
    with ZipFile(out or ROOT/"borisovo.zip","w",ZIP_DEFLATED) as z:
        z.writestr("tasks.jsonl","".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows))
        for name,value in images.items():z.writestr(name,value)

if __name__=="__main__":build()
