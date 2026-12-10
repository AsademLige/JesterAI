from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Tuple
from datetime import datetime


class AchievementKind():
    """Группировка для фильтра на экране достижений."""
    bestiary = "bestiary"
    fishing = "fishing"
    hunting = "hunting"
    pencil = "pencil"
    unique = "unique"

    all = (bestiary, fishing, hunting, pencil, unique)


class Op():
    GE = "ge"
    GT = "gt"

    @staticmethod
    def match(value: float, op: str, threshold: float) -> bool:
        return value > threshold if op == Op.GT else value >= threshold


class Metric():
    """Что сравниваем с порогом.

    Префиксы `stats.` и `user.` читаются прямо из DTO пользователя, поэтому
    новая ачивка по уже существующему счётчику не требует ни кода, ни запросов.
    Остальное считается репозиторием (см. AchievementManager.__computed).
    """
    FISH_COUNT = "stats.fish_caught_count"
    FISH_WEIGHT = "stats.fish_caught_weight"
    MONSTERS_KILLED = "stats.good_hunting_count"
    LOTO_SPINS = "stats.trash_loto_spins"
    LOTO_JACKPOTS = "stats.trash_loto_jackpots"
    DICE_MAJOR_WINS = "stats.dice_major_wins"
    ARENA_BETS = "stats.gladiators_bet"
    ARENA_WIN_MONEY = "stats.gladiators_bet_win"
    DUEL_WINS = "stats.duels_win_count"
    PENCIL = "user.length"
    MONEY = "user.money"

    BESTIARY_ALL_PCT = "bestiary.all.pct"
    BESTIARY_MONSTER_PCT = "bestiary.monster.pct"
    BESTIARY_FISH_PCT = "bestiary.fish.pct"
    BESTIARY_ITEM_PCT = "bestiary.item.pct"
    BOSS_KILLS = "bestiary.boss.kills"
    # Вес самой тяжёлой рыбы за всю историю: в бестиарии по каждому виду хранится рекорд.
    FISH_RECORD_WEIGHT = "bestiary.fish.max.kg"

    # Мгновенные условия: значение не копится в статистике, а приходит один раз
    # вместе с событием (см. AchievementManager.notify). Порог такой ачивки — сам факт.
    HARMFUL_ITEM_ON_TARGET = "ctx.harmful_item_on_target"
    PERFECT_HUNT = "ctx.perfect_hunt"
    MONSTER_DEATH = "ctx.monster_death"
    PENCIL_FAIL = "ctx.pencil_fail"
    NEWSPAPER_FEATURED = "ctx.newspaper_featured"
    DRAW_WIN = "ctx.draw_win"
    STICKER_RECOGNIZED = "ctx.sticker_recognized"
    PURCHASE = "ctx.purchase"
    RAID_TOP_DAMAGE = "ctx.raid_top_damage"

    @staticmethod
    def is_instant(metric: str) -> bool:
        """Ачивка «сделать один раз»: показывать прогресс в процентах в ней не от чего."""
        return metric.startswith("ctx.")


class Event():
    """Точки, из которых бот сообщает менеджменту о прогрессе."""
    HUNT_END = "hunt_end"
    RAID_END = "raid_end"
    FISH_FINISH = "fish_finish"
    LOTO_SPIN = "loto_spin"
    DICE_END = "dice_end"
    ARENA_END = "arena_end"
    PENCIL = "pencil"
    ITEM_USED = "item_used"
    NEWSPAPER = "newspaper"
    DRAW = "draw"
    STICKER = "sticker"
    PURCHASE = "purchase"


class Reward(BaseModel):
    model_config = ConfigDict(frozen=True)

    money: int = 0
    energy: int = 0
    length: int = 0


class AchievementDef(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    kind: str
    icon: str = ""
    title: str
    hint: str = ""
    metric: str
    op: str = Op.GE
    threshold: float
    on: Tuple[str, ...] = ()
    reward: Reward = Field(default_factory=Reward)


class AchievementState(BaseModel):
    """Определение плюс текущий прогресс конкретного игрока."""
    definition: AchievementDef
    value: float = 0
    granted: bool = False
    granted_at: Optional[datetime] = None

    @property
    def ratio(self) -> float:
        """Доля пройденного пути до порога, для прогресс-бара."""
        if self.granted or self.definition.threshold <= 0:
            return 1.0
        return max(0.0, min(1.0, self.value / self.definition.threshold))
