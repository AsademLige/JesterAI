from features.raid.data.repository.raid_repository import IRaidRepository
from features.raid.data.models.raid_orm import RaidConfigORM, RaidRewardORM, RaidRunORM
from features.raid.data.models.raid_dto import (
    RaidConfig,
    RaidDamageResult,
    RaidReward,
    RaidRun,
    RaidStatus,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from core.services.data_base.db_model import db
from core.utils.app_herald import AppHerald
from sqlalchemy import and_, func, select
from typing import List, Optional
from datetime import datetime
import logging

RAID_CONFIG_ID = 1
REWARD_CONSTRAINT = "uq_raid_reward"


async def _config_row() -> Optional[RaidConfigORM]:
    """GINO 1.0 не даёт Model.query.get — единственный ряд config читаем где-запросом."""
    return await RaidConfigORM.query.where(
        RaidConfigORM.id == RAID_CONFIG_ID).gino.first()


class GinoRaidRepository(IRaidRepository):
    """Доступ к рейдам.

    Здоровье босса общее, поэтому списание урона и хил идут через SELECT ... FOR
    UPDATE внутри транзакции: без блокировки строки две параллельные попытки
    перезаписали бы current_hp и потеряли часть урона.
    """

    _instance = None
    logger: AppHerald = AppHerald()

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    async def get_config(self) -> Optional[RaidConfig]:
        try:
            row: Optional[RaidConfigORM] = await _config_row()
            if row is None:
                # Миграция вставила ряд сама; если его нет, заводим, чтобы рейд не встал.
                await RaidConfigORM.create(id=RAID_CONFIG_ID)
                row = await _config_row()
            return RaidConfig.model_validate(row) if row else None
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"get_config error: {error}")
            return None

    async def update_config(self, **values) -> Optional[RaidConfig]:
        if not values:
            return await self.get_config()
        try:
            row: Optional[RaidConfigORM] = await _config_row()
            if row is None:
                await RaidConfigORM.create(id=RAID_CONFIG_ID)
                row = await _config_row()
            await row.update(**values).apply()
            return RaidConfig.model_validate(row)
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"update_config error: {error}")
            return None

    async def get_active_run(self) -> Optional[RaidRun]:
        try:
            row: Optional[RaidRunORM] = await RaidRunORM.query.where(
                RaidRunORM.status == RaidStatus.ACTIVE).gino.first()
            return RaidRun.model_validate(row) if row else None
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"get_active_run error: {error}")
            return None

    async def get_run(self, run_id: int) -> Optional[RaidRun]:
        try:
            row: Optional[RaidRunORM] = await RaidRunORM.query.where(RaidRunORM.id == run_id).gino.first()
            return RaidRun.model_validate(row) if row else None
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"get_run error: {error}")
            return None

    async def get_unsettled_run(self) -> Optional[RaidRun]:
        try:
            # Протухший рейд наград не раздаёт, поэтому смотрим только на убитых.
            row: Optional[RaidRunORM] = await RaidRunORM.query.where(
                and_(
                    RaidRunORM.status == RaidStatus.KILLED,
                    RaidRunORM.rewarded_at.is_(None),
                )
            ).order_by(RaidRunORM.id.desc()).gino.first()
            return RaidRun.model_validate(row) if row else None
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"get_unsettled_run error: {error}")
            return None

    async def create_run(
        self, monster_id: int, max_hp: int, deadline: datetime, difficulty_multiplier: float
    ) -> Optional[RaidRun]:
        try:
            row: RaidRunORM = await RaidRunORM.create(
                monster_id=monster_id,
                difficulty_multiplier=difficulty_multiplier,
                max_hp=max_hp,
                current_hp=max_hp,
                spawned_at=datetime.now(),
                deadline=deadline,
                status=RaidStatus.ACTIVE,
            )
            return RaidRun.model_validate(row)
        except Exception as error:
            # uq_raid_runs_active: параллельный спавн из бота и планировщика не удвоит рейд.
            self.logger.send_log("raid_repo", logging.INFO, f"create_run skipped: {error}")
            return None

    async def apply_damage(self, run_id: int, damage: int) -> Optional[RaidDamageResult]:
        try:
            async with db.transaction():
                row: Optional[RaidRunORM] = await RaidRunORM.query.where(
                    RaidRunORM.id == run_id).with_for_update().gino.first()

                if row is None or row.status != RaidStatus.ACTIVE:
                    return None

                credited: int = min(max(0, damage), row.current_hp)
                remaining: int = row.current_hp - credited
                payload = {"current_hp": remaining}
                if remaining <= 0:
                    payload["status"] = RaidStatus.KILLED
                    payload["closed_at"] = datetime.now()

                await row.update(**payload).apply()
                return RaidDamageResult(credited=credited, run=RaidRun.model_validate(row))
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"apply_damage error: {error}")
            return None

    async def heal_run(self, run_id: int, amount: int) -> Optional[RaidRun]:
        try:
            async with db.transaction():
                # healed в условии запроса, а не в проверке после: иначе два
                # одновременных боя срабатывают оба и босс отхилится дважды.
                row: Optional[RaidRunORM] = await RaidRunORM.query.where(
                    and_(
                        RaidRunORM.id == run_id,
                        RaidRunORM.status == RaidStatus.ACTIVE,
                        RaidRunORM.deadline > datetime.now(),
                        RaidRunORM.healed.is_(False),
                    )
                ).with_for_update().gino.first()

                if row is None:
                    return None

                healed: int = min(amount, row.max_hp - row.current_hp)
                if healed <= 0:
                    return None

                await row.update(
                    current_hp=row.current_hp + healed,
                    healed=True,
                    heal_at=datetime.now(),
                    heal_amount=healed,
                ).apply()
                return RaidRun.model_validate(row)
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"heal_run error: {error}")
            return None

    async def close_run(self, run_id: int, status: str) -> Optional[RaidRun]:
        try:
            async with db.transaction():
                row: Optional[RaidRunORM] = await RaidRunORM.query.where(
                    and_(RaidRunORM.id == run_id, RaidRunORM.status == RaidStatus.ACTIVE)
                ).with_for_update().gino.first()
                if row is None:
                    return None
                await row.update(status=status, closed_at=datetime.now()).apply()
                return RaidRun.model_validate(row)
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"close_run error: {error}")
            return None

    async def mark_run_rewarded(self, run_id: int, at: Optional[datetime] = None) -> bool:
        try:
            row: Optional[RaidRunORM] = await RaidRunORM.query.where(RaidRunORM.id == run_id).gino.first()
            if row is None or row.rewarded_at is not None:
                return False
            await row.update(rewarded_at=at or datetime.now()).apply()
            return True
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"mark_run_rewarded error: {error}")
            return False

    async def add_participant_damage(self, run_id: int, user_tg_id: int, damage: int) -> bool:
        if damage <= 0:
            return False
        try:
            statement = pg_insert(RaidRewardORM).values(
                raid_run_id=run_id, user_tg_id=user_tg_id, damage=damage
            )
            statement = statement.on_conflict_do_update(
                constraint=REWARD_CONSTRAINT,
                set_={"damage": RaidRewardORM.damage + statement.excluded.damage},
            )
            await db.status(statement)
            return True
        except Exception as error:
            self.logger.send_log(
                "raid_repo", logging.ERROR, f"add_participant_damage error: {error}"
            )
            return False

    async def get_reward(self, run_id: int, user_tg_id: int) -> Optional[RaidReward]:
        try:
            row: Optional[RaidRewardORM] = await RaidRewardORM.query.where(
                and_(
                    RaidRewardORM.raid_run_id == run_id,
                    RaidRewardORM.user_tg_id == user_tg_id,
                )
            ).gino.first()
            return RaidReward.model_validate(row) if row else None
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"get_reward error: {error}")
            return None

    async def get_participants(self, run_id: int) -> List[RaidReward]:
        try:
            rows: List[RaidRewardORM] = await RaidRewardORM.query.where(
                RaidRewardORM.raid_run_id == run_id
            ).order_by(RaidRewardORM.first_damage_at).gino.all()
            return [RaidReward.model_validate(row) for row in rows]
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"get_participants error: {error}")
            return []

    async def count_participants(self, run_id: int) -> int:
        try:
            total = await select([func.count()]).select_from(RaidRewardORM).where(
                RaidRewardORM.raid_run_id == run_id).gino.scalar()
            return int(total or 0)
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"count_participants error: {error}")
            return 0

    async def mark_rewarded(
        self, run_id: int, user_tg_id: int, money: int, item_id: Optional[int]
    ) -> bool:
        try:
            async with db.transaction():
                row: Optional[RaidRewardORM] = await RaidRewardORM.query.where(
                    and_(
                        RaidRewardORM.raid_run_id == run_id,
                        RaidRewardORM.user_tg_id == user_tg_id,
                        RaidRewardORM.rewarded_at.is_(None),
                    )
                ).with_for_update().gino.first()

                if row is None:
                    return False

                await row.update(
                    money=money, item_id=item_id, rewarded_at=datetime.now()
                ).apply()
                return True
        except Exception as error:
            self.logger.send_log("raid_repo", logging.ERROR, f"mark_rewarded error: {error}")
            return False
