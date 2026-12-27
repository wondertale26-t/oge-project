"""Gemini REST adapter for authenticated local demonstration sessions. Server configuration only."""
from __future__ import annotations

import asyncio
from pathlib import Path
import os, ssl
_config=Path(__file__).resolve().parents[1]/"private"/"gemini.key"
DEFAULT_GEMINI_KEY=os.getenv("DEFAULT_GEMINI_KEY") or (_config.read_text(encoding="utf-8-sig").strip() if _config.is_file() else "")
_DEFAULT=None
_local=set()
def configure():
    global _DEFAULT
    if DEFAULT_GEMINI_KEY and os.getenv('OGE_LOCAL_ONLY')!='1':
        _DEFAULT=Connection(DEFAULT_GEMINI_KEY,'gemini-flash-lite-latest',('gemini-flash-lite-latest','gemini-flash-latest','gemini-2.5-flash'),float('inf'),True)
import json
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import RLock

import httpx

API = "https://generativelanguage.googleapis.com/v1beta"
# Provider secrets live only in this process and are bound to an authenticated session.
session = ContextVar("gemini_demo_session", default="")
_lock = RLock()
_lifetime = 8 * 3600


@dataclass(frozen=True)
class Connection:
    key: str = field(repr=False)
    model: str
    models: tuple[str, ...]
    expires: float
    automatic: bool


_connections: dict[str, Connection] = {}


class ProviderError(RuntimeError):
    def __init__(self, message, models=(), status=503):
        self.models = list(models)
        self.status = status
        super().__init__(message)


def _get():
    if not session.get():
        return None
    with _lock:
        now = time.monotonic()
        for token in tuple(_connections):
            if _connections[token].expires <= now:
                _connections.pop(token)
        return _connections.get(session.get(),None if session.get() in _local else _DEFAULT)


_pending: dict[str, object] = {}


def clear_for(sid):
    with _lock:
        _pending.pop(sid, None)
        _connections.pop(sid, None)
        _local.discard(sid)


def clear():
    clear_for(session.get())


def _expire(sid, when):
    with _lock:
        conn = _connections.get(sid)
        if conn and conn.expires == when:
            _connections.pop(sid, None)


def use_local():
    clear()
    with _lock:_local.add(session.get())

def ready():
    return _get() is not None


def info():
    conn = _get()
    return dict(provider="Gemini", available=bool(conn),
                model=conn.model if conn else "", models=list(conn.models) if conn else [],
                automatic=bool(conn and conn.automatic))


def client(timeout):
    # Windows system roots, plus the bundled CA set on offline school PCs.
    import certifi
    ctx=ssl.create_default_context()
    ctx.load_verify_locations(certifi.where())
    return httpx.AsyncClient(timeout=timeout,verify=ctx,proxy=os.getenv("HTTPS_PROXY") or None,trust_env=False,follow_redirects=False)

configure()


def check_http(r, stage='запрос', model=''):
    if r.status_code == 200: return
    hints={400:'Неверный запрос или ключ',401:'Проверьте API-ключ',403:'Нет доступа к API, проекту или региону',404:'Ресурс или модель недоступны',429:'Исчерпана квота Gemini',500:'Ошибка сервера Gemini',502:'Ошибка сервера Gemini',503:'Gemini временно недоступна'}
    # Never echo provider messages verbatim: they may contain credentials or project data.
    suffix=''
    try:
        err=r.json().get('error',{})
        status=err.get('status','')
        if isinstance(status,str) and re.fullmatch(r'[A-Z_]{1,60}',status):suffix=' · '+status
        reasons=[d.get('reason') for d in err.get('details',[]) if isinstance(d,dict)]
        for reason in reasons:
            if reason in ('API_KEY_INVALID','API_KEY_SERVICE_BLOCKED','ACCESS_TOKEN_TYPE_UNSUPPORTED','API_KEY_EXPIRED','SERVICE_DISABLED'):
                suffix+=' · '+reason;break
    except (ValueError,TypeError,AttributeError,httpx.ResponseNotRead):pass
    label=f' ({model.removeprefix("models/")})' if model else ''
    raise ProviderError(f'Gemini HTTP {r.status_code} · {stage}{label}: '+hints.get(r.status_code,'Ошибка провайдера')+suffix,status=r.status_code)

# Prefer supported, text/multimodal models, not audio/image-output/Live specialists.
PREFERRED=('gemini-3.5-flash-lite','gemini-3.8-flash','gemini-3.6-flash','gemini-4-neon','gemini-4-hydrogen','gemini-3.1-flash-lite')
def suitable(m):
    name=m.get('name','')
    return (isinstance(name,str) and re.fullmatch(r'models/gemini-[\w.-]+',name)
            and 'generateContent' in m.get('supportedGenerationMethods',[])
            and not any(x in name.lower() for x in ('image','audio','live','tts','embedding','robotics','computer-use','deep-research','experimental','vision-only')))

def rank(name):
    short=name.removeprefix('models/')
    if short in PREFERRED:return (0,PREFERRED.index(short),short)
    old=short.startswith(('gemini-1.','gemini-2.'))
    preview=any(x in short for x in ('preview','exp','latest'))
    return (3 if old else 2 if preview else 1,0 if 'flash' in short else 1,short)

async def list_models(c,key):
    names=set();token=None;seen=set()
    for _ in range(10):
        params={'pageSize':100}
        if token:params['pageToken']=token
        r=await c.get(API+'/models',headers={'x-goog-api-key':key},params=params)
        check_http(r,'получение списка моделей')
        obj=r.json()
        names.update(m['name'] for m in obj.get('models',[]) if isinstance(m,dict) and suitable(m))
        token=obj.get('nextPageToken')
        if not token or token in seen:break
        seen.add(token)
    return sorted(names,key=rank)


def _ok(response):
    check_http(response,'запрос к модели')


def _headers(key):
    return {"x-goog-api-key": key}


async def models_for(c,key):
    return tuple(name.removeprefix('models/') for name in await list_models(c,key))


def payload(prompt, images=None, history=None, system="", json_mode=False):
    contents = []
    for msg in (history or [])[-8:]:
        text = str(msg.get("content", "")).strip()[:3000]
        if text:
            contents.append({"role": "model" if msg.get("role") == "assistant" else "user",
                             "parts": [{"text": text}]})
    parts, index, cursor = [], 0, 0
    images = images or []
    for marker in re.finditer(r"\[Изображение (\d{1,2})\]", prompt):
        if index >= len(images) or int(marker[1]) != index + 1:
            continue
        if prompt[cursor:marker.end()].strip():
            parts.append({"text": prompt[cursor:marker.end()]})
        parts.append({"inlineData": {"mimeType": "image/png", "data": images[index]}})
        cursor, index = marker.end(), index + 1
    if prompt[cursor:].strip():
        parts.append({"text": prompt[cursor:]})
    for image in images[index:]:
        parts.append({"inlineData": {"mimeType": "image/png", "data": image}})
    contents.append({"role": "user", "parts": parts})
    config = {"maxOutputTokens": 2048}
    if json_mode:
        config["responseMimeType"] = "application/json"
    return {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
            "generationConfig": config}


def _text(data):
    if data.get("error"):
        raise ProviderError("Ошибка ответа Gemini. Попробуйте позже.")
    candidates = data.get("candidates") or [{}]
    candidate = candidates[0]
    if data.get("promptFeedback", {}).get("blockReason") or candidate.get("finishReason") in {
            "SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"}:
        raise ProviderError("Gemini отклонил запрос. Задайте вопрос о математике или подготовке к ОГЭ.")
    return "".join(part.get("text", "") for part in candidate.get("content", {}).get("parts", [])
                   if not part.get("thought"))


async def choose(model):
    conn=_get()
    if conn is None:
        raise ProviderError('Вставьте ключ Gemini.')
    if model and model not in conn.models:
        raise ProviderError('Выберите модель из списка.',conn.models,400)
    # The key remains server-side and never travels back to the page.
    return await connect(conn.key,model)


async def connect(key, model=""):
    if not session.get():
        raise ProviderError("Откройте локальную тестовую копию и войдите в аккаунт.", status=403)
    key, model = key.strip(), model.strip().removeprefix("models/")
    if not key or len(key) > 1024 or not key.isascii() or not key.isprintable() or " " in key:
        raise ProviderError("Вставьте ключ Gemini без пробелов.", status=400)
    sid, operation = session.get(), object()
    with _lock:
        _pending[sid] = operation
    try:
        async with client(25) as c:
            names = await models_for(c, key)
            if not names:
                raise ProviderError("Для ключа не найдено доступной текстовой модели Gemini.", status=400)
            if model and model not in names:
                raise ProviderError("Выберите доступную модель из списка.", names, 400)
            # One small generation avoids a misleading 'connected' for unusable keys.
            test = {"contents": [{"parts": [{"text": "Вычисли 1+1. Только число."}]}]}
            for name in ((model,) if model else names[:5]):
                resp = await c.post(f"{API}/models/{name}:generateContent", headers=_headers(key), json=test)
                if resp.status_code == 404 and not model:
                    continue
                _ok(resp)
                if _text(resp.json()).strip():
                    with _lock:
                        if _pending.get(sid) is not operation:
                            raise ProviderError("Подключение было отменено.", status=400)
                        expires = time.monotonic() + _lifetime
                        _connections[sid] = Connection(key, name, names, expires, not model)
                    asyncio.get_running_loop().call_later(_lifetime, _expire, sid, expires)
                    return info()
            raise ProviderError("Нет ответа от доступных моделей. Выберите модель и повторите.", names)
    except ProviderError as exc:
        if not exc.models and exc.status in {400,403,404,429}:
            exc.models = list(locals().get("names", ()))
        raise
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise ProviderError("Нет связи с Gemini или получен неверный ответ. Проверьте интернет, DNS и доступ к API.") from None
    finally:
        with _lock:
            if _pending.get(sid) is operation:
                _pending.pop(sid, None)


async def _run(body, streaming):
    conn = _get()
    if conn is None:
        raise ProviderError("Подключите ключ через статус ИИ.")
    names = [conn.model]
    if conn.automatic:
        names += [name for name in conn.models if name != conn.model][:4]
    try:
        async with client(120) as c:
            for name in names:
                emitted = False
                url = f"{API}/models/{name}:"
                if streaming:
                    async with c.stream("POST", url + "streamGenerateContent?alt=sse",
                                        headers=_headers(conn.key), json=body) as response:
                        if response.status_code == 404 and conn.automatic:
                            continue
                        _ok(response)
                        async for line in response.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if not data or data == "[DONE]":
                                continue
                            chunk = _text(json.loads(data))
                            if chunk:
                                emitted = True
                                yield chunk
                else:
                    response = await c.post(url + "generateContent", headers=_headers(conn.key), json=body)
                    if response.status_code == 404 and conn.automatic:
                        continue
                    _ok(response)
                    text = _text(response.json()).strip()
                    if text:
                        emitted = True
                        yield text
                if emitted:
                    if name != conn.model:
                        with _lock:
                            if _get() is conn:
                                _connections[session.get()] = Connection(conn.key, name, conn.models, conn.expires, True)
                    return
            raise ProviderError("Нет ответа от модели. Проверьте выбор модели через статус ИИ.")
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise ProviderError("Поток Gemini прерван или ответ некорректен. Попробуйте снова.") from None


async def chat(prompt, images=None, history=None, system="", json_mode=False):
    return "".join([x async for x in _run(payload(prompt, images, history, system, json_mode), False)])


async def stream(prompt, images=None, history=None, system=""):
    async for text in _run(payload(prompt, images, history, system), True):
        yield text
