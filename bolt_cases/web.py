"""Сайт с кейсами: бот сам раздаёт страницу и API на порту из переменной PORT.
Вход через Discord (implicit grant, секреты не нужны): сайт присылает токен пользователя,
бот спрашивает у Discord, чей он, и дальше работает с тем же балансом и инвентарём, что и /case.
Все операции выполняются в одном процессе без await между проверкой и списанием, поэтому
сайт и Discord-команды не могут разойтись в учёте."""
import json
import os
import time

import discord
from aiohttp import ClientSession, ClientTimeout, web

from . import config, game, storage
from .catalog import BY_KEY, CASES, ITEM_VALUES

SITE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
FILES = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}

_bot: discord.Client | None = None
_runner = None
_sessions: dict = {}      # токен -> (id, имя, аватар, до какого времени доверяем)
_last_open: dict = {}     # id -> время последнего открытия (защита от спама)


def _err(status: int, message: str):
    return web.json_response({"error": message}, status=status)


async def _auth(request: web.Request):
    """Возвращает (id, имя, аватар). Бросает ответ 401, если токен не подошёл."""
    header = request.headers.get("Authorization", "")
    token = header[7:].strip() if header.startswith("Bearer ") else ""
    if not token:
        raise web.HTTPUnauthorized(text=json.dumps({"error": "Нужен вход через Discord"}), content_type="application/json")
    now = time.time()
    hit = _sessions.get(token)
    if hit and hit[3] > now:
        return hit[:3]
    try:
        async with ClientSession(timeout=ClientTimeout(total=10)) as s:
            async with s.get("https://discord.com/api/v10/users/@me",
                             headers={"Authorization": f"Bearer {token}"}) as r:
                if r.status != 200:
                    raise web.HTTPUnauthorized(text=json.dumps({"error": "Сессия устарела, войди заново"}),
                                               content_type="application/json")
                data = await r.json()
    except web.HTTPUnauthorized:
        raise
    except Exception as e:
        print("bolt_cases web: ошибка проверки токена:", e)
        raise web.HTTPServiceUnavailable(text=json.dumps({"error": "Discord не отвечает, попробуй позже"}),
                                         content_type="application/json")
    uid = int(data["id"])
    name = data.get("global_name") or data.get("username") or str(uid)
    if data.get("avatar"):
        avatar = f"https://cdn.discordapp.com/avatars/{uid}/{data['avatar']}.png?size=128"
    else:
        avatar = f"https://cdn.discordapp.com/embed/avatars/{(uid >> 22) % 6}.png"
    for t in [t for t, v in _sessions.items() if v[3] <= now]:   # чистим просроченные
        del _sessions[t]
    _sessions[token] = (uid, name, avatar, now + 300)
    return uid, name, avatar


def _prize_json(p) -> dict:
    return {"name": p.name, "title": p.title, "value": p.value, "kind": p.kind}


def _inventory_json(uid: int) -> list:
    inv = storage.inventory(uid)
    items = [{"name": k, "count": v, "value": ITEM_VALUES.get(k, 0)} for k, v in inv.items()]
    return sorted(items, key=lambda i: i["value"], reverse=True)


def _me_json(uid: int, name: str, avatar: str) -> dict:
    st = storage.stats(uid)
    return {
        "id": str(uid), "name": name, "avatar": avatar,
        "balance": game.balance(uid),
        "inventory": _inventory_json(uid),
        "inv_value": storage.inv_value(uid),
        "stats": {"opened": st["opened"], "spent": st["spent"], "won": st["won"]},
    }


# ---------- Обработчики ----------
async def h_config(request: web.Request):
    cases = []
    for c in CASES:
        cases.append({
            "key": c.key, "name": c.name, "price": c.price, "rtp": round(c.rtp, 1),
            "prizes": [dict(_prize_json(p), chance=round(c.chance(p), 3))
                       for p in sorted(c.prizes, key=lambda p: p.value)],
        })
    return web.json_response({
        "client_id": str(_bot.application_id) if _bot and _bot.application_id else "",
        "cases": cases,
    })


async def h_me(request: web.Request):
    uid, name, avatar = await _auth(request)
    return web.json_response(_me_json(uid, name, avatar))


async def h_open(request: web.Request):
    uid, name, avatar = await _auth(request)
    try:
        body = await request.json()
    except Exception:
        return _err(400, "Некорректный запрос")
    case = BY_KEY.get(str(body.get("case", "")))
    if case is None:
        return _err(404, "Такого кейса нет")
    now = time.time()
    if now - _last_open.get(uid, 0) < config.WEB_OPEN_COOLDOWN:
        return _err(429, "Слишком быстро")
    prize = game.open_case(uid, case)
    if prize is None:
        return _err(400, "Не хватает денег")
    _last_open[uid] = now
    return web.json_response({
        "prize": _prize_json(prize),
        "chance": round(case.chance(prize), 3),
        "me": _me_json(uid, name, avatar),
    })


async def h_sell(request: web.Request):
    uid, name, avatar = await _auth(request)
    try:
        body = await request.json()
    except Exception:
        return _err(400, "Некорректный запрос")
    item = str(body.get("name", ""))
    count = 10 ** 6 if body.get("all") else 1
    total = game.sell_item(uid, item, count)
    if not total:
        return _err(400, "Этого предмета нет в инвентаре")
    return web.json_response({"sold": total, "me": _me_json(uid, name, avatar)})


async def h_sell_all(request: web.Request):
    uid, name, avatar = await _auth(request)
    total = game.sell_all(uid)
    if not total:
        return _err(400, "Продавать нечего")
    return web.json_response({"sold": total, "me": _me_json(uid, name, avatar)})


def _static(filename: str):
    async def handler(request: web.Request):
        path = os.path.join(SITE_DIR, filename)
        ext = os.path.splitext(filename)[1]
        try:
            with open(path, "rb") as f:
                data = f.read()
        except FileNotFoundError:
            return web.Response(status=404, text="Not found")
        return web.Response(body=data, content_type=TYPES[ext], charset="utf-8",
                            headers={"Cache-Control": "no-cache"})
    return handler


# ---------- Запуск ----------
async def start(bot: discord.Client):
    """Вызывается один раз из on_ready в bot.py."""
    global _bot, _runner
    if _runner is not None:
        return
    _bot = bot
    port = int(os.environ.get("PORT") or os.environ.get("SERVER_PORT") or 0)
    if not port:
        print("bolt_cases web: переменная PORT не задана, сайт не запущен (назначь публичный порт в Startup)")
        return
    app = web.Application()
    for route, filename in FILES.items():
        app.router.add_get(route, _static(filename))
    app.router.add_get("/api/config", h_config)
    app.router.add_get("/api/me", h_me)
    app.router.add_post("/api/open", h_open)
    app.router.add_post("/api/sell", h_sell)
    app.router.add_post("/api/sell_all", h_sell_all)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    _runner = runner
    print(f"bolt_cases web: сайт запущен на порту {port}")
