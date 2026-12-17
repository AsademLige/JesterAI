from pydantic import BaseModel, ConfigDict, computed_field
from typing import Optional
from datetime import datetime, timedelta


class RaidStatus:
    """Исход рейда. Активный ровно один — это гарантирует частичный уникальный индекс."""

    ACTIVE = "active"
    KILLED = "killed"
    EXPIRED = "expired"


class RaidConfig(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = 1
    base_hp: int = 25000
    min_hp: int = 5000
    max_hp: int = 62500

    difficulty_multiplier: float = 1.0
    kill_step: float = 1.1
    fail_step: float = 0.9
    adaptive_enabled: bool = True

    heal_enabled: bool = True
    heal_ratio: float = 1.8
    heal_step: float = 0.15
    heal_min_elapsed: float = 0.10

    duration_hours: int = 24
    cooldown_hours: int = 1
    # Монет в горшке с каждого участника: итоговый горшок = randint(min, max) × участники.
    reward_money_min: int = 30
    reward_money_max: int = 50
    # Сундуки за 1-2-3 места (id store_goods); ключ к сундуку берётся из его action.
    reward_chest_1: Optional[int] = None
    reward_chest_2: Optional[int] = None
    reward_chest_3: Optional[int] = None

    def next_multiplier(self, killed: bool) -> float:
        """Множитель следующего рейда: убили — сложнее, не убили — легче."""
        if not self.adaptive_enabled:
            return self.difficulty_multiplier
        step = self.kill_step if killed else self.fail_step
        return round(self.difficulty_multiplier * step, 3)

    def hp_for(self, multiplier: float) -> int:
        """Здоровье рейда. Множитель упирается в min/max, иначе ±10% уедут в бесконечность."""
        return int(max(self.min_hp, min(self.max_hp, round(self.base_hp * multiplier))))

    def heal_amount(self, max_hp: int) -> int:
        return int(max_hp * self.heal_step)

    @property
    def cooldown(self) -> timedelta:
        return timedelta(hours=self.cooldown_hours)

    @property
    def duration(self) -> timedelta:
        return timedelta(hours=self.duration_hours)


class RaidRun(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    monster_id: int
    difficulty_multiplier: float = 1.0
    max_hp: int
    current_hp: int
    spawned_at: datetime
    deadline: datetime
    closed_at: Optional[datetime] = None
    status: str = RaidStatus.ACTIVE
    healed: bool = False
    heal_at: Optional[datetime] = None
    heal_amount: Optional[int] = None
    rewarded_at: Optional[datetime] = None

    @computed_field
    @property
    def dealt_damage(self) -> int:
        """Сколько рейда уже снесли все игроки вместе."""
        return max(0, self.max_hp - self.current_hp)

    @computed_field
    @property
    def is_killed(self) -> bool:
        return self.status == RaidStatus.KILLED

    @computed_field
    @property
    def is_open(self) -> bool:
        """Рейд жив: задача-экспайр могла ещё не отработать, поэтому сверяем и дедлайн."""
        return self.status == RaidStatus.ACTIVE and datetime.now() < self.deadline

    @computed_field
    @property
    def seconds_left(self) -> int:
        return max(0, int((self.deadline - datetime.now()).total_seconds()))

    @property
    def elapsed_fraction(self) -> float:
        """Доля прошедшего окна жизни — основа планового профиля урона."""
        total = (self.deadline - self.spawned_at).total_seconds()
        if total <= 0:
            return 1.0
        passed = (datetime.now() - self.spawned_at).total_seconds()
        return max(0.0, min(1.0, passed / total))

    def heal_needed(self, config: RaidConfig) -> bool:
        """Единственный за рейд хил на случай всплеска.

        План — линейный профиль: к доле elapsed окна должно уйти elapsed здоровья.
        Хил срабатывает, когда фактический урон обгоняет план в heal_ratio раз
        и прошло не меньше heal_min_elapsed, чтобы не карать быстрый старт.
        """
        if not config.heal_enabled or self.healed or self.status != RaidStatus.ACTIVE:
            return False
        elapsed = self.elapsed_fraction
        if elapsed < config.heal_min_elapsed:
            return False
        expected = self.max_hp * elapsed
        return self.dealt_damage > expected * config.heal_ratio


class RaidDamageResult(BaseModel):
    """Итог списания урона: зачтено меньше нанесённого, если босс уже почти мёртв."""

    credited: int
    run: RaidRun

    @property
    def killed(self) -> bool:
        return self.run.is_killed


class RaidReward(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    raid_run_id: int
    user_tg_id: int
    damage: int = 0
    money: int = 0
    item_id: Optional[int] = None
    first_damage_at: datetime
    rewarded_at: Optional[datetime] = None

    @property
    def is_paid(self) -> bool:
        return self.rewarded_at is not None


class RaidPayout(BaseModel):
    """Что конкретно получил игрок за убитый рейд."""

    money: int = 0
    item_id: Optional[int] = None
    item_title: str = ""
    item_icon: str = ""


class RaidAttempt(BaseModel):
    """Итог одной попытки — основа уникального финального экрана рейда.

    Победа и поражение здесь ни при чём: игрок всегда уходит с информацией о том,
    сколько здоровья осталось у общего босса и какой у него личный вклад.
    """

    credited: int = 0
    overkill: int = 0
    remaining_hp: int = 0
    max_hp: int = 0
    own_damage: int = 0
    participants: int = 0
    seconds_left: int = 0
    # Рейд закрылся до конца попытки (босса добили другие или вышло время) —
    # урон не зачтён, но показывать игроку всё равно нужно честный остаток.
    closed: bool = False
    killed: bool = False
    healed: int = 0
    ###Проверка логов не прошла: урон не зачтён, но состояние босса показываем честное
    rejected: bool = False
    payout: Optional[RaidPayout] = None

    @classmethod
    def from_view(cls, view: "RaidView", rejected: bool = False) -> "RaidAttempt":
        run = view.run
        return cls(
            rejected=rejected,
            remaining_hp=run.current_hp if run else 0,
            max_hp=run.max_hp if run else 0,
            killed=run.is_killed if run else False,
            seconds_left=run.seconds_left if run else 0,
            own_damage=view.own_damage,
            participants=view.participants,
        )


class RaidView(BaseModel):
    """Снимок рейда для клиента: общий босс и положение игрока в нём."""

    run: Optional[RaidRun] = None
    monster_id: Optional[int] = None
    monster_name: str = ""
    monster_desc: str = ""
    utf8_icon: str = ""
    participants: int = 0
    cooldown_seconds: int = 0
    own_damage: int = 0
