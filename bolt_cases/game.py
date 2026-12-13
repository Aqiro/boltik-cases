"""Логика без интерфейса: покупка и открытие кейса, продажа предметов, пополнение.
Каждая функция выполняется целиком без await, поэтому двойной клик не может списать или выдать лишнее."""
from bolt_economy import ledger
from bolt_economy import storage as eco

from . import storage
from .catalog import ITEM_VALUES, Case, Prize


def balance(user_id: int) -> int:
    return int(eco.get_user(user_id)["coins"])


def open_case(user_id: int, case: Case):
    """Списывает цену, разыгрывает приз и выдаёт его. None, если не хватает денег."""
    u = eco.get_user(user_id)
    if u["coins"] < case.price:
        return None
    prize = case.roll()

    u["coins"] -= case.price
    ledger.log(user_id, -case.price, f"Кейс «{case.name}»", u["coins"], flush=False)
    if prize.kind == "cash":
        u["coins"] += prize.value
        ledger.log(user_id, prize.value, f"Выигрыш, кейс «{case.name}»", u["coins"], flush=False)
    else:
        storage.inv_add(user_id, prize.name)
    storage.record_open(user_id, case.key, case.price, prize.title, prize.value)

    eco.save()
    storage.save()
    ledger.save()
    return prize


def sell_item(user_id: int, name: str, count: int = 1) -> int:
    """Продаёт предметы из инвентаря. Возвращает сумму (0, если предмета нет)."""
    count = min(count, storage.inv_count(user_id, name))
    value = ITEM_VALUES.get(name, 0)
    if count <= 0 or value <= 0:
        return 0
    storage.inv_remove(user_id, name, count)
    total = value * count
    u = eco.get_user(user_id)
    u["coins"] += total
    ledger.log(user_id, total, f"Продажа: {name}" + (f" x{count}" if count > 1 else ""), u["coins"], flush=False)
    eco.save()
    storage.save()
    ledger.save()
    return total


def sell_all(user_id: int) -> int:
    total = 0
    for name, n in list(storage.inventory(user_id).items()):
        value = ITEM_VALUES.get(name, 0)
        if value <= 0:
            continue
        storage.inv_remove(user_id, name, n)
        total += value * n
    if total:
        u = eco.get_user(user_id)
        u["coins"] += total
        ledger.log(user_id, total, "Продажа всего инвентаря", u["coins"], flush=False)
        eco.save()
        storage.save()
        ledger.save()
    return total


def deposit(user_id: int, amount: int, note: str) -> bool:
    """Пополнение (amount > 0) или списание (amount < 0). False, если уйдёт в минус."""
    u = eco.get_user(user_id)
    if u["coins"] + amount < 0:
        return False
    u["coins"] += amount
    eco.save()
    ledger.log(user_id, amount, note, u["coins"])
    return True


def rank_by_balance(user_id: int) -> tuple:
    """(место, всего) среди тех, у кого есть деньги."""
    users = eco._data["users"]
    ranked = sorted(((int(k), v.get("coins", 0)) for k, v in users.items() if v.get("coins", 0) > 0),
                    key=lambda x: x[1], reverse=True)
    ids = [k for k, _ in ranked]
    if user_id in ids:
        return ids.index(user_id) + 1, len(ranked)
    return len(ranked) + 1, max(len(ranked), 1)
