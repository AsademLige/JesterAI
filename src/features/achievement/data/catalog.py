from features.achievement.data.models.achievement_dto import (AchievementDef, AchievementKind, Event, Metric, Op,
                                                              Reward)
from typing import Dict, List, Tuple


# Порядок списка = порядок вывода на экране и в зеркальной таблице.
# Награда пишется прямо в определении: тиры больше нигде не участвуют.

REWARD_SMALL = Reward(money=10)
REWARD_MEDIUM = Reward(money=25)
REWARD_LARGE = Reward(money=50)
REWARD_HUGE = Reward(money=100)

# Вес одной рыбы в килограммах, нужный для «Здоровенного ЯЗЯ».
FISH_RECORD_WEIGHT_KG = 10

PENCIL_STEP = 100
PENCIL_MAX = 1000
PENCIL_REWARD = Reward(money=100)
PENCIL_TITLES: Tuple[Tuple[str, str], ...] = (
    ("📏", "Ростишку пил?"),
    ("⚰️", "Груз 200"),
    ("🚜", "В трактористы ты не годен!"),
    ("🍆", "Весомый довод"),
    ("🍖", "Краковская Особая"),
    ("🔥", "666"),
    ("🦍", "Almost real NIGGA"),
    ("🫛", "Нефритовый стержень"),
    ("🏗️", "Arasaka tower"),
    ("👑", "Дед Максим"),
)

# Рост не только от /pencil, поэтому его пороги проверяются на любом событии,
# способном изменить длину.
LENGTH_EVENTS = (Event.PENCIL, Event.LOTO_SPIN, Event.HUNT_END, Event.FISH_FINISH, Event.ITEM_USED)

PENCIL_LADDER = tuple(
    AchievementDef(code=f"pencil_{threshold}", kind=AchievementKind.pencil,
                   icon=icon, title=title,
                   hint=f"",
                   metric=Metric.PENCIL, threshold=threshold, on=LENGTH_EVENTS,
                   reward=PENCIL_REWARD)
    for (icon, title), threshold in zip(PENCIL_TITLES, range(PENCIL_STEP, PENCIL_MAX + 1, PENCIL_STEP))
)

UNLOCK_MESSAGE_TTL = 600

# Номер события в winners_log, см. перечень в core/data/models/winners_log_model.py.
WINNERS_LOG_EVENT = 10

# Пороги долей бестиария считаются от всего справочника (монстры + рыба + предметы).
BESTIARY_EVENTS = (Event.HUNT_END, Event.FISH_FINISH)

ACHIEVEMENTS: List[AchievementDef] = [
    AchievementDef(code="bestiary_25", kind=AchievementKind.bestiary,
                   icon="📖", title="Начинающий коллекционер",
                   hint="",
                   metric=Metric.BESTIARY_ALL_PCT, threshold=25, on=BESTIARY_EVENTS,
                   reward=REWARD_SMALL),
    AchievementDef(code="bestiary_50", kind=AchievementKind.bestiary,
                   icon="🗂️", title="Увлечённый собиратель",
                   hint="",
                   metric=Metric.BESTIARY_ALL_PCT, threshold=50, on=BESTIARY_EVENTS,
                   reward=REWARD_MEDIUM),
    AchievementDef(code="bestiary_75", kind=AchievementKind.bestiary,
                   icon="🔍", title="Знаток тварей",
                   hint="",
                   metric=Metric.BESTIARY_ALL_PCT, threshold=75, on=BESTIARY_EVENTS,
                   reward=REWARD_LARGE),
    AchievementDef(code="bestiary_100", kind=AchievementKind.bestiary,
                   icon="👑", title="Хранитель бестиария",
                   hint="",
                   metric=Metric.BESTIARY_ALL_PCT, threshold=100, on=BESTIARY_EVENTS,
                   reward=REWARD_HUGE),

    AchievementDef(code="fish_1", kind=AchievementKind.fishing,
                   icon="🎣", title="Удочка разложена",
                   hint="",
                   metric=Metric.FISH_COUNT, threshold=1, on=(Event.FISH_FINISH,),
                   reward=REWARD_SMALL),
    AchievementDef(code="fish_25", kind=AchievementKind.fishing,
                   icon="🐟", title="Рыбак",
                   hint="",
                   metric=Metric.FISH_COUNT, threshold=25, on=(Event.FISH_FINISH,),
                   reward=REWARD_MEDIUM),
    AchievementDef(code="fish_100", kind=AchievementKind.fishing,
                   icon="🪝", title="Мастер удочки",
                   hint="",
                   metric=Metric.FISH_COUNT, threshold=100, on=(Event.FISH_FINISH,),
                   reward=REWARD_LARGE),
    AchievementDef(code="fish_500", kind=AchievementKind.fishing,
                   icon="🐋", title="Легенда пруда",
                   hint="",
                   metric=Metric.FISH_COUNT, threshold=500, on=(Event.FISH_FINISH,),
                   reward=REWARD_HUGE),

    AchievementDef(code="fish_weight_10", kind=AchievementKind.fishing,
                   icon="🍲", title="С уловом",
                   hint="",
                   metric=Metric.FISH_WEIGHT, threshold=10, on=(Event.FISH_FINISH,),
                   reward=REWARD_SMALL),
    AchievementDef(code="fish_weight_100", kind=AchievementKind.fishing,
                   icon="⚖️", title="Береговой кормилец",
                   hint="",
                   metric=Metric.FISH_WEIGHT, threshold=100, on=(Event.FISH_FINISH,),
                   reward=REWARD_MEDIUM),
    AchievementDef(code="fish_weight_500", kind=AchievementKind.fishing,
                   icon="🕸️", title="Сетевой магнат",
                   hint="",
                   metric=Metric.FISH_WEIGHT, threshold=500, on=(Event.FISH_FINISH,),
                   reward=REWARD_LARGE),
    AchievementDef(code="fish_weight_2000", kind=AchievementKind.fishing,
                   icon="🌊", title="Владыка глубин",
                   hint="",
                   metric=Metric.FISH_WEIGHT, threshold=2000, on=(Event.FISH_FINISH,),
                   reward=REWARD_HUGE),

    AchievementDef(code="fish_record_10", kind=AchievementKind.fishing,
                   icon="🐡", title="Здоровенный ЯЗЬ",
                   hint="???",
                   metric=Metric.FISH_RECORD_WEIGHT, op=Op.GT, threshold=FISH_RECORD_WEIGHT_KG,
                   on=(Event.FISH_FINISH,),
                   reward=REWARD_MEDIUM),

    AchievementDef(code="hunt_1", kind=AchievementKind.hunting,
                   icon="🩸", title="Наточил я свой топор...",
                   hint="",
                   metric=Metric.MONSTERS_KILLED, threshold=1, on=(Event.HUNT_END,),
                   reward=REWARD_SMALL),
    AchievementDef(code="hunt_25", kind=AchievementKind.hunting,
                   icon="🏹", title="Охотник",
                   hint="",
                   metric=Metric.MONSTERS_KILLED, threshold=25, on=(Event.HUNT_END,),
                   reward=REWARD_MEDIUM),
    AchievementDef(code="hunt_100", kind=AchievementKind.hunting,
                   icon="🐾", title="Следопыт",
                   hint="",
                   metric=Metric.MONSTERS_KILLED, threshold=100, on=(Event.HUNT_END,),
                   reward=REWARD_LARGE),
    AchievementDef(code="hunt_500", kind=AchievementKind.hunting,
                   icon="🌲", title="Гроза леса",
                   hint="",
                   metric=Metric.MONSTERS_KILLED, threshold=500, on=(Event.HUNT_END,),
                   reward=REWARD_HUGE),

    AchievementDef(code="hunt_perfect", kind=AchievementKind.hunting,
                   icon="🛡️", title="Ни царапины",
                   hint="Убить чудовище и остаться с полным здоровьем",
                   metric=Metric.PERFECT_HUNT, threshold=1, on=(Event.HUNT_END,),
                   reward=REWARD_MEDIUM),

    AchievementDef(code="first_death", kind=AchievementKind.hunting,
                   icon="💀", title="Первый раз всегда больно",
                   hint="Погибнуть от чудовища на охоте",
                   metric=Metric.MONSTER_DEATH, threshold=1, on=(Event.HUNT_END,),
                   reward=REWARD_SMALL),

    *PENCIL_LADDER,
    AchievementDef(code="pencil_fail", kind=AchievementKind.unique,
                   icon="🩺", title="Врачебная ошибка",
                   hint="???",
                   metric=Metric.PENCIL_FAIL, threshold=1, on=(Event.PENCIL,),
                   reward=REWARD_SMALL),

    AchievementDef(code="jackpot_first", kind=AchievementKind.unique,
                   icon="💎", title="Ограбление казино",
                   hint="",
                   metric=Metric.LOTO_JACKPOTS, threshold=1, on=(Event.LOTO_SPIN,),
                   reward=REWARD_MEDIUM),
                   
    AchievementDef(code="dice_seven", kind=AchievementKind.unique,
                   icon="🎲", title="Кубезумие",
                   hint="???",
                   metric=Metric.DICE_MAJOR_WINS, threshold=1, on=(Event.DICE_END,),
                   reward=REWARD_MEDIUM),

    AchievementDef(code="boss_first", kind=AchievementKind.unique,
                   icon="👹", title="Ты мне не начальник",
                   hint="???",
                   metric=Metric.BOSS_KILLS, threshold=1, on=(Event.HUNT_END,),
                   reward=REWARD_MEDIUM),

    AchievementDef(code="raid_leader", kind=AchievementKind.unique,
                   icon="🥇", title="Рейд лидер",
                   hint="???",
                   metric=Metric.RAID_TOP_DAMAGE, threshold=1, on=(Event.RAID_END,),
                   reward=REWARD_LARGE),

    AchievementDef(code="villain_first", kind=AchievementKind.unique,
                   icon="🗡️", title="Как достать соседа",
                   hint="???",
                   metric=Metric.HARMFUL_ITEM_ON_TARGET, threshold=1, on=(Event.ITEM_USED,),
                   reward=REWARD_MEDIUM),

    AchievementDef(code="newspaper_first", kind=AchievementKind.unique,
                   icon="📰", title="МАМА Я В ТЕЛЕВИЗОРЕ",
                   hint="???",
                   metric=Metric.NEWSPAPER_FEATURED, threshold=1, on=(Event.NEWSPAPER,),
                   reward=REWARD_LARGE),

    AchievementDef(code="draw_first", kind=AchievementKind.unique,
                   icon="🍀", title="Подлиза Госпожи Удачи",
                   hint="???",
                   metric=Metric.DRAW_WIN, threshold=1, on=(Event.DRAW,),
                   reward=REWARD_MEDIUM),

    AchievementDef(code="sticker_first", kind=AchievementKind.unique,
                   icon="🎬", title="С этого все начиналось...",
                   hint="???",
                   metric=Metric.STICKER_RECOGNIZED, threshold=1, on=(Event.STICKER,),
                   reward=REWARD_SMALL),

    AchievementDef(code="purchase_first", kind=AchievementKind.unique,
                   icon="🛒", title="Пакетик брать будете?",
                   hint="???",
                   metric=Metric.PURCHASE, threshold=1, on=(Event.PURCHASE,),
                   reward=REWARD_SMALL),
]

BY_CODE: Dict[str, AchievementDef] = {a.code: a for a in ACHIEVEMENTS}

BY_EVENT: Dict[str, List[AchievementDef]] = {}
for _achievement in ACHIEVEMENTS:
    for _event in _achievement.on:
        BY_EVENT.setdefault(_event, []).append(_achievement)
