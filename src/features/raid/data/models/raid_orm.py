from core.services.data_base.db_model import BaseModel
from datetime import datetime
import sqlalchemy as sa


class RaidConfigORM(BaseModel):
    """Параметры баланса одним рядом: сложность и награды крутятся без релиза."""

    __tablename__ = "raid_config"
    # CHECK (id = 1) в миграции не даёт завести второй набор параметров.
    id = sa.Column(sa.Integer, primary_key=True, default=1)
    base_hp = sa.Column(sa.Integer, server_default="25000")
    min_hp = sa.Column(sa.Integer, server_default="5000")
    max_hp = sa.Column(sa.Integer, server_default="62500")

    difficulty_multiplier = sa.Column(sa.Numeric(6, 3), server_default="1.000")
    kill_step = sa.Column(sa.Numeric(6, 3), server_default="1.100")
    fail_step = sa.Column(sa.Numeric(6, 3), server_default="0.900")
    adaptive_enabled = sa.Column(sa.Boolean, server_default="true")

    heal_enabled = sa.Column(sa.Boolean, server_default="true")
    heal_ratio = sa.Column(sa.Numeric(5, 2), server_default="1.80")
    heal_step = sa.Column(sa.Numeric(5, 2), server_default="0.15")
    heal_min_elapsed = sa.Column(sa.Numeric(4, 2), server_default="0.10")

    duration_hours = sa.Column(sa.Integer, server_default="24")
    cooldown_hours = sa.Column(sa.Integer, server_default="1")
    # Горшок рейда: randint(min, max) монет умножается на число участников и
    # делится по местам и вкладу, а не выдаётся каждому поровну.
    reward_money_min = sa.Column(sa.Integer, server_default="30")
    reward_money_max = sa.Column(sa.Integer, server_default="50")
    # Сундуки за 1-2-3 места: id из store_goods, NULL — место без сундука.
    reward_chest_1 = sa.Column(sa.Integer)
    reward_chest_2 = sa.Column(sa.Integer)
    reward_chest_3 = sa.Column(sa.Integer)
    updated_at = sa.Column(
        sa.DateTime(), server_default=sa.func.now(), onupdate=datetime.now
    )


class RaidRunORM(BaseModel):
    """Один рейд: общее здоровье, окно жизни и исход."""

    __tablename__ = "raid_runs"
    id = sa.Column(sa.Integer, primary_key=True)
    monster_id = sa.Column(sa.Integer, sa.ForeignKey("monsters.id"))
    difficulty_multiplier = sa.Column(sa.Numeric(6, 3), server_default="1.000")
    max_hp = sa.Column(sa.Integer)
    current_hp = sa.Column(sa.Integer)
    spawned_at = sa.Column(sa.DateTime(), server_default=sa.func.now())
    deadline = sa.Column(sa.DateTime())
    closed_at = sa.Column(sa.DateTime())
    # active | killed | expired — см. RaidStatus
    status = sa.Column(sa.Text, server_default="active")
    healed = sa.Column(sa.Boolean, server_default="false")
    heal_at = sa.Column(sa.DateTime())
    heal_amount = sa.Column(sa.Integer)
    rewarded_at = sa.Column(sa.DateTime())
    updated_at = sa.Column(
        sa.DateTime(), server_default=sa.func.now(), onupdate=datetime.now
    )


class RaidRewardORM(BaseModel):
    """Реестр участников и их выплат.

    Строка появляется на первом зачтённом уроне, поэтому список участников не
    приходится собирать обходом таблицы battles. rewarded_at IS NULL означает
    «награда ещё не выдана» — повторное закрытие рейда не раздаст монеты дважды.
    """

    __tablename__ = "raid_rewards"
    id = sa.Column(sa.Integer, primary_key=True)
    raid_run_id = sa.Column(sa.Integer, sa.ForeignKey("raid_runs.id"))
    # В battles.user_id лежит tg_id, а не users.id, поэтому участники ключуются
    # так же — иначе их пришлось бы сопоставлять при каждой выборке.
    user_tg_id = sa.Column(sa.BigInteger)
    damage = sa.Column(sa.Integer, server_default="0")
    money = sa.Column(sa.Integer, server_default="0")
    item_id = sa.Column(sa.Integer)
    first_damage_at = sa.Column(sa.DateTime(), server_default=sa.func.now())
    rewarded_at = sa.Column(sa.DateTime())
