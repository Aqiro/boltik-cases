"""Интерфейс на Components V2: меню кейсов и профиль /infouser. Без смайликов, всё на кнопках."""
import asyncio
import random
import time

import discord
from discord import ui

from bolt_economy import config as eco_config
from bolt_economy import ledger
from bolt_economy import storage as eco
from bolt_economy.actions import ACTIONS
from bolt_economy.cards import container
from bolt_voice import storage as vstore

from . import config, game, storage
from .catalog import CASES, ITEM_VALUES, Case, Prize, money

ACCENT = 0x5865F2
GRAY, GREEN, BLUE, PURPLE, GOLD = 0x95A5A6, 0x2ECC71, 0x3498DB, 0x9B59B6, 0xF1C40F

SECONDARY = discord.ButtonStyle.secondary
PRIMARY = discord.ButtonStyle.primary
SUCCESS = discord.ButtonStyle.success


# ---------- Общее ----------
class Menu(ui.LayoutView):
    """Карточка, кнопки которой нажимает только тот, кто открыл меню."""

    def __init__(self, owner_id: int, *blocks, color=None):
        super().__init__(timeout=config.MENU_TIMEOUT)
        self.owner_id = owner_id
        self.add_item(container(*blocks, color=color))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Это меню открыл другой участник. Вызови команду сам.", ephemeral=True)
        return False


def button(label: str, callback, style=SECONDARY, disabled: bool = False) -> ui.Button:
    b = ui.Button(label=label, style=style, disabled=disabled)
    b.callback = callback
    return b


def signed(n: int) -> str:
    return f"+{money(n)}" if n > 0 else money(n)


def dur(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return "меньше минуты"
    h, m = divmod(seconds // 60, 60)
    return f"{h} ч {m:02d} мин" if h else f"{m} мин"


def esc(text: str) -> str:
    return discord.utils.escape_markdown(str(text))


def prize_color(prize: Prize, case: Case) -> int:
    ratio = prize.value / case.price
    if ratio < 1:
        return GRAY
    if ratio < 2:
        return GREEN
    if ratio < 5:
        return BLUE
    if ratio < 10:
        return PURPLE
    return GOLD


# ---------- /case: список ----------
def home_view(user) -> Menu:
    bal = game.balance(user.id)
    blocks = ["## Кейсы", f"-# Баланс: {money(bal)}", None]
    for case in CASES:
        async def pick(interaction: discord.Interaction, case=case):
            await interaction.response.edit_message(view=detail_view(interaction.user, case))

        blocks.append(ui.Section(
            f"**{case.name}**  ·  {money(case.price)}\n"
            f"-# Возврат {case.rtp:.1f}%  ·  максимум {case.top.title}",
            accessory=button("Выбрать", pick),
        ))
    blocks += [None, "-# Призы-предметы виртуальные: их можно продать за доллары. Баланс пополняет владелец."]
    if config.SITE_URL:
        blocks.append(ui.ActionRow(ui.Button(label="Открыть на сайте", url=config.SITE_URL)))
    return Menu(user.id, *blocks, color=ACCENT)


# ---------- /case: страница кейса ----------
def detail_view(user, case: Case) -> Menu:
    bal = game.balance(user.id)
    rows = [f"{'Приз':<20}{'Цена':>9}{'Шанс':>9}"]
    for p in sorted(case.prizes, key=lambda p: p.value):
        rows.append(f"{p.name:<20}{money(p.value):>9}{case.chance(p):>8.2f}%")
    table = "```\n" + "\n".join(rows) + "\n```"

    async def go_open(interaction: discord.Interaction):
        await play(interaction, case)

    async def go_back(interaction: discord.Interaction):
        await interaction.response.edit_message(view=home_view(interaction.user))

    return Menu(
        user.id,
        f"## {case.name}",
        f"-# Цена {money(case.price)}  ·  возврат {case.rtp:.1f}%  ·  шансы суммарно 100%",
        None,
        table,
        f"Баланс: **{money(bal)}**",
        None,
        ui.ActionRow(
            button(f"Открыть за {money(case.price)}", go_open, SUCCESS, disabled=bal < case.price),
            button("Назад", go_back),
        ),
        color=ACCENT,
    )


# ---------- /case: открытие ----------
def rolling_view(user, case: Case) -> Menu:
    pool = [p.title for p in case.prizes]
    strip = "   /   ".join(random.choice(pool) for _ in range(3))
    return Menu(user.id, "## Открываем кейс", f"-# {case.name}", None, f"`{strip}`", color=ACCENT)


async def play(interaction: discord.Interaction, case: Case):
    prize = game.open_case(interaction.user.id, case)
    if prize is None:
        await interaction.response.send_message(
            f"Не хватает денег: нужно {money(case.price)}, на балансе {money(game.balance(interaction.user.id))}.",
            ephemeral=True,
        )
        return
    # Приз уже выдан. Дальше только показ, поэтому сбой анимации ничего не ломает.
    try:
        await interaction.response.edit_message(view=rolling_view(interaction.user, case))
        await asyncio.sleep(config.OPEN_FRAME_SEC)
        await interaction.edit_original_response(view=rolling_view(interaction.user, case))
        await asyncio.sleep(config.OPEN_FRAME_SEC)
        await interaction.edit_original_response(view=result_view(interaction.user, case, prize))
    except discord.HTTPException as e:
        print("bolt_cases: не удалось показать результат:", e)


def result_view(user, case: Case, prize: Prize, sold: int = 0) -> Menu:
    bal = game.balance(user.id)
    net = prize.value - case.price
    where = "Деньги зачислены на баланс" if prize.kind == "cash" else "Предмет добавлен в инвентарь"
    if sold:
        where = f"Продано за {money(sold)}"

    async def again(interaction: discord.Interaction):
        await play(interaction, case)

    async def sell(interaction: discord.Interaction):
        total = game.sell_item(interaction.user.id, prize.name, 1)
        if not total:
            await interaction.response.send_message("Этого предмета уже нет в инвентаре.", ephemeral=True)
            return
        await interaction.response.edit_message(view=result_view(interaction.user, case, prize, sold=total))

    async def back(interaction: discord.Interaction):
        await interaction.response.edit_message(view=home_view(interaction.user))

    buttons = [button(f"Ещё раз за {money(case.price)}", again, SUCCESS, disabled=bal < case.price)]
    if prize.kind == "item" and not sold:
        buttons.append(button(f"Продать за {money(prize.value)}", sell, PRIMARY))
    buttons.append(button("К кейсам", back))

    return Menu(
        user.id,
        f"## {prize.title}",
        f"-# Кейс «{case.name}»  ·  {where}",
        None,
        f"Стоимость приза: **{money(prize.value)}**\n"
        f"Шанс выпадения: **{case.chance(prize):.2f}%**\n"
        f"Итог кейса: **{signed(net)}**",
        f"-# Баланс: {money(bal)}",
        None,
        ui.ActionRow(*buttons),
        color=prize_color(prize, case),
    )


# ---------- /infouser ----------
TABS = (("overview", "Обзор"), ("money", "Деньги"), ("tx", "Транзакции"), ("voice", "Голос"), ("inv", "Инвентарь"))


def info_view(viewer, target, tab: str = "overview", page: int = 0) -> Menu:
    head = ui.Section(
        f"## {esc(target.display_name)}",
        f"-# Профиль  ·  ID {target.id}",
        accessory=ui.Thumbnail(target.display_avatar.url),
    )
    body, extra = _TAB_BUILDERS[tab](viewer, target, page)

    tabs = []
    for key, label in TABS:
        async def switch(interaction: discord.Interaction, key=key):
            await interaction.response.edit_message(view=info_view(viewer, target, key))
        tabs.append(button(label, switch, PRIMARY if key == tab else SECONDARY))

    blocks = [head, None, *body, None]
    if extra is not None:
        blocks.append(extra)
    blocks.append(ui.ActionRow(*tabs))
    return Menu(viewer.id, *blocks, color=ACCENT)


def _overview(viewer, target, page):
    uid = target.id
    data = eco.get_user(uid)
    bal = int(data["coins"])
    rank, ranked = game.rank_by_balance(uid)
    st = storage.stats(uid)
    net = st["won"] - st["spent"]

    secs = vstore.totals().get(str(uid), 0.0)
    vranked = sorted((v for v in vstore.totals().values() if v >= 1), reverse=True)
    vrank = vranked.index(secs) + 1 if secs >= 1 and secs in vranked else len(vranked) + 1

    social = []
    for key, action in ACTIONS.items():
        social.append(f"{action['stat']}: {data['given'].get(key, 0)} / {data['received'].get(key, 0)}")

    dates = f"Аккаунт создан: {discord.utils.format_dt(target.created_at, 'D')}"
    if isinstance(target, discord.Member) and target.joined_at:
        dates += f"\nНа сервере с: {discord.utils.format_dt(target.joined_at, 'D')}"

    body = [
        f"**Баланс**  {money(bal)}\n-# Место {rank} из {ranked}",
        f"**Инвентарь**  {money(storage.inv_value(uid))}\n-# Предметов: {sum(storage.inventory(uid).values())}",
        f"**Голос**  {dur(secs)}\n-# Место {vrank} из {max(len(vranked), 1)}",
        f"**Кейсы**  открыто {st['opened']}\n-# Итог: {signed(net)}",
        None,
        "**Социальное**\n-# сделал(а) / получил(а)\n" + "\n".join(social),
        None,
        dates,
    ]
    return body, None


def _money(viewer, target, page):
    uid = target.id
    data = eco.get_user(uid)
    bal = int(data["coins"])
    held = int(data.get("held", 0))
    income, expense = ledger.totals(uid)
    st = storage.stats(uid)

    text = f"### {money(bal)}\n-# Текущий баланс"
    if held:
        text += f"\n-# Заморожено в играх: {money(held)}"

    by_case = "\n".join(
        f"{c.name}: {st['by_case'].get(c.key, 0)}" for c in CASES
    )
    best = f"{st['best'][0]} ({money(st['best'][1])})" if st["best"] else "нет"
    ready = data.get("last_work", 0) + eco_config.WORK_COOLDOWN_SEC
    work = "доступна сейчас" if time.time() >= ready else f"снова <t:{int(ready)}:R>"

    body = [
        text,
        None,
        f"**Движение денег**\nДоходы: {money(income)}\nРасходы: {money(expense)}\n-# Считается с момента запуска журнала",
        None,
        f"**Кейсы**\nОткрыто: {st['opened']}\nПотрачено: {money(st['spent'])}\n"
        f"Получено призами: {money(st['won'])}\nИтог: {signed(st['won'] - st['spent'])}\nЛучший приз: {best}",
        f"**По кейсам**\n{by_case}",
        None,
        f"Команда /work: {work}",
    ]
    return body, None


def _tx(viewer, target, page):
    rows = ledger.get(target.id)
    per = config.TX_PER_PAGE
    pages = max(1, -(-len(rows) // per))
    page = max(0, min(page, pages - 1))

    if not rows:
        body = ["**Транзакции**", "Операций пока нет. Журнал ведётся с момента обновления бота."]
    else:
        lines = []
        for ts, amount, note, after in rows[page * per:(page + 1) * per]:
            tail = f"  ·  баланс {money(after)}" if after is not None else ""
            lines.append(f"**{signed(amount)}**  {esc(note)}\n-# <t:{int(ts)}:R>{tail}")
        body = [f"**Транзакции**\n-# Страница {page + 1} из {pages}  ·  записей: {len(rows)}", "\n\n".join(lines)]

    async def go(interaction: discord.Interaction, p: int):
        await interaction.response.edit_message(view=info_view(viewer, target, "tx", p))

    async def prev(interaction: discord.Interaction):
        await go(interaction, page - 1)

    async def nxt(interaction: discord.Interaction):
        await go(interaction, page + 1)

    nav = ui.ActionRow(
        button("Назад", prev, disabled=page <= 0),
        button(f"{page + 1} / {pages}", prev, disabled=True),
        button("Вперёд", nxt, disabled=page >= pages - 1),
    )
    return body, nav


def _voice(viewer, target, page):
    uid = target.id
    totals = vstore.totals()
    secs = totals.get(str(uid), 0.0)
    ranked = sorted((v for v in totals.values() if v >= 1), reverse=True)
    rank = ranked.index(secs) + 1 if secs >= 1 and secs in ranked else len(ranked) + 1
    log = vstore.get_log(uid)
    now = time.time()

    if secs < 1 and not log:
        return ["**Голос**", "Пока не сидел(а) в голосовых каналах."], None

    lens = [((leave or now) - join) for join, leave, *_ in log]
    body = [f"**Голос**  {dur(secs)}\n-# Место {rank} из {max(len(ranked), 1)}"]
    if log and log[-1][1] is None:
        body.append(f"Сейчас в канале: **{esc(log[-1][3])}**")
    if lens:
        body.append(
            f"Заходов в журнале: {len(lens)}\nСредний заход: {dur(sum(lens) / len(lens))}\n"
            f"Самый долгий: {dur(max(lens))}"
        )
        recent = []
        for join, leave, _cid, name in list(reversed(log))[:5]:
            recent.append(f"{esc(name)}  ·  {dur((leave or now) - join)}\n-# <t:{int(join)}:R>")
        body += [None, "**Последние заходы**", "\n".join(recent)]
    return body, None


def _inv(viewer, target, page):
    uid = target.id
    inv = storage.inventory(uid)
    if not inv:
        return ["**Инвентарь**", "Пусто. Предметы выпадают из кейсов: /case"], None

    items = sorted(inv.items(), key=lambda kv: ITEM_VALUES.get(kv[0], 0), reverse=True)
    lines = [f"**{esc(name)}**  x{n}  ·  {money(ITEM_VALUES.get(name, 0) * n)}" for name, n in items]
    total = storage.inv_value(uid)
    body = [f"**Инвентарь**\n-# Общая стоимость: {money(total)}", "\n".join(lines)]

    extra = None
    if viewer.id == uid:
        async def sell_all(interaction: discord.Interaction):
            got = game.sell_all(interaction.user.id)
            if not got:
                await interaction.response.send_message("Продавать нечего.", ephemeral=True)
                return
            await interaction.response.edit_message(view=info_view(viewer, target, "inv"))

        extra = ui.ActionRow(button(f"Продать всё за {money(total)}", sell_all, SUCCESS))
    return body, extra


_TAB_BUILDERS = {"overview": _overview, "money": _money, "tx": _tx, "voice": _voice, "inv": _inv}
