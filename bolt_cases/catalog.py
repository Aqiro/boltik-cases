"""Каталог кейсов. Всё виртуально: призы-предметы живут в инвентаре и продаются за доллары.

Шанс приза = вес приза / сумма весов кейса. Возврат (RTP) = сумма(шанс * стоимость) / цена кейса.
Так считают реальные казино: чем дороже приз, тем реже он выпадает, и в среднем игрок получает
чуть меньше, чем отдал (здесь 93-95%). Хочешь поменять шансы, меняй веса в списках ниже."""
import random
from dataclasses import dataclass

_rng = random.SystemRandom()


@dataclass(frozen=True)
class Prize:
    name: str     # «Деньги» для наличных, иначе название предмета
    value: int    # стоимость в долларах
    weight: int   # вес (чем больше, тем чаще)
    kind: str     # "cash" или "item"

    @property
    def title(self) -> str:
        return money(self.value) if self.kind == "cash" else self.name


@dataclass(frozen=True)
class Case:
    key: str
    name: str
    price: int
    prizes: tuple

    @property
    def total_weight(self) -> int:
        return sum(p.weight for p in self.prizes)

    def chance(self, prize: Prize) -> float:
        return prize.weight / self.total_weight * 100

    @property
    def rtp(self) -> float:
        return sum(p.value * p.weight for p in self.prizes) / self.total_weight / self.price * 100

    @property
    def top(self) -> Prize:
        return max(self.prizes, key=lambda p: p.value)

    def roll(self) -> Prize:
        return _rng.choices(self.prizes, weights=[p.weight for p in self.prizes], k=1)[0]


def money(n: int) -> str:
    sign = "-" if n < 0 else ""
    return f"{sign}${abs(int(n)):,}".replace(",", " ")


def _cash(value, weight):
    return Prize("Деньги", value, weight, "cash")


def _item(name, value, weight):
    return Prize(name, value, weight, "item")


# Веса одинаковые у всех кейсов: 24, 16, 18, 14, 12, 6, 3, 1 (из 94)
CASES = (
    Case("start", "Стартовый", 10, (
        _cash(2, 24), _item("Nitro Basic, 1 мес", 3, 16), _item("TG Premium, 1 мес", 5, 18),
        _cash(10, 14), _cash(15, 12), _item("TG Stars, 1000", 20, 6),
        _item("TG Premium, 12 мес", 50, 3), _item("Nitro, 12 мес", 100, 1),
    )),
    Case("silver", "Серебряный", 50, (
        _item("Nitro, 1 мес", 10, 24), _item("TG Premium, 3 мес", 14, 16), _cash(25, 18),
        _cash(50, 14), _cash(75, 12), _item("TG Stars, 5000", 100, 6),
        _cash(250, 3), _cash(500, 1),
    )),
    Case("gold", "Золотой", 250, (
        _item("TG Premium, 12 мес", 50, 24), _item("Nitro, 12 мес", 100, 16), _cash(125, 18),
        _cash(250, 14), _cash(375, 12), _cash(500, 6),
        _cash(1250, 3), _cash(2500, 1),
    )),
    Case("prime", "Платиновый", 1000, (
        _cash(200, 24), _cash(300, 16), _cash(500, 18),
        _cash(1000, 14), _cash(1500, 12), _cash(2000, 6),
        _cash(5000, 3), _cash(10000, 1),
    )),
)

BY_KEY = {c.key: c for c in CASES}
ITEM_VALUES = {p.name: p.value for c in CASES for p in c.prizes if p.kind == "item"}
