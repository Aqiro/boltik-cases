"""Инвентарь и статистика кейсов в bolt_cases/data.json (создаётся сам).
Баланс не здесь: он лежит в bolt_economy/data.json, как и раньше."""
import json
import os
import tempfile

from .catalog import ITEM_VALUES

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")

# inv: {id: {название предмета: сколько}}
# stats: {id: {"opened", "spent", "won", "best": [название, стоимость], "by_case": {ключ: сколько}}}
_data = {"inv": {}, "stats": {}}


def load():
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            loaded = json.load(f)
        _data["inv"] = {str(k): v for k, v in loaded.get("inv", {}).items()}
        _data["stats"] = {str(k): v for k, v in loaded.get("stats", {}).items()}
    except FileNotFoundError:
        return
    except Exception as e:
        print("Не удалось прочитать bolt_cases/data.json:", e)


def save():
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(DATA_FILE), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(_data, f, ensure_ascii=False)
        os.replace(tmp, DATA_FILE)
    except Exception as e:
        print("Не удалось сохранить bolt_cases/data.json:", e)


# ---------- Инвентарь ----------
def inventory(user_id: int) -> dict:
    return {k: v for k, v in _data["inv"].get(str(user_id), {}).items() if v > 0}


def inv_count(user_id: int, name: str) -> int:
    return _data["inv"].get(str(user_id), {}).get(name, 0)


def inv_add(user_id: int, name: str, n: int = 1):
    inv = _data["inv"].setdefault(str(user_id), {})
    inv[name] = inv.get(name, 0) + n


def inv_remove(user_id: int, name: str, n: int = 1) -> bool:
    inv = _data["inv"].setdefault(str(user_id), {})
    if inv.get(name, 0) < n:
        return False
    inv[name] -= n
    if inv[name] <= 0:
        del inv[name]
    return True


def inv_value(user_id: int) -> int:
    return sum(ITEM_VALUES.get(k, 0) * v for k, v in inventory(user_id).items())


# ---------- Статистика ----------
def stats(user_id: int) -> dict:
    s = _data["stats"].setdefault(str(user_id), {})
    s.setdefault("opened", 0)
    s.setdefault("spent", 0)
    s.setdefault("won", 0)
    s.setdefault("best", None)
    s.setdefault("by_case", {})
    return s


def record_open(user_id: int, case_key: str, price: int, prize_title: str, prize_value: int):
    s = stats(user_id)
    s["opened"] += 1
    s["spent"] += price
    s["won"] += prize_value
    s["by_case"][case_key] = s["by_case"].get(case_key, 0) + 1
    if s["best"] is None or prize_value > s["best"][1]:
        s["best"] = [prize_title, prize_value]


load()
