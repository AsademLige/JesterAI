from features.game_engine.data.models.energy_timer_orm import EnergyTimerORM
from sqlalchemy.dialects.postgresql import insert as pg_insert
from core.services.data_base.db_model import db
from core.utils.app_herald import AppHerald
from typing import List, Optional
from datetime import datetime, timedelta
import logging


class GinoEnergyTimerRepository:
    """Таймеры восстановления энергии живут в базе, поэтому их видят оба
    процесса, а рестарт API не теряет накопленный прогресс."""

    _instance = None
    logger: AppHerald = AppHerald()

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    async def get_due(self, now: datetime) -> List[EnergyTimerORM]:
        try:
            return await EnergyTimerORM.query.where(
                EnergyTimerORM.restore_at <= now).gino.all()
        except Exception as error:
            self.logger.send_log("energy_timers", logging.ERROR, f"get due error: {error}")
            return []

    async def get_restore_at(self, user_tg_id: int) -> Optional[datetime]:
        try:
            row: Optional[EnergyTimerORM] = await EnergyTimerORM.query.where(
                EnergyTimerORM.user_tg_id == user_tg_id).gino.first()
            return row.restore_at if row else None
        except Exception as error:
            self.logger.send_log("energy_timers", logging.ERROR, f"get restore_at error: {error}")
            return None

    async def ensure(self, user_tg_id: int, restore_seconds: int) -> bool:
        """Ставит таймер, только если его ещё нет: текущий прогресс не сбрасывается."""
        try:
            statement = pg_insert(EnergyTimerORM).values(
                user_tg_id=user_tg_id,
                restore_at=datetime.now() + timedelta(seconds=restore_seconds),
            )
            await db.status(statement.on_conflict_do_nothing(
                index_elements=[EnergyTimerORM.user_tg_id]))
            return True
        except Exception as error:
            self.logger.send_log("energy_timers", logging.ERROR, f"ensure error: {error}")
            return False

    async def push(self, user_tg_id: int, restore_at: datetime) -> bool:
        try:
            await EnergyTimerORM.update.where(
                EnergyTimerORM.user_tg_id == user_tg_id
            ).values(restore_at=restore_at).gino.status()
            return True
        except Exception as error:
            self.logger.send_log("energy_timers", logging.ERROR, f"push error: {error}")
            return False

    async def delete(self, user_tg_id: int) -> bool:
        try:
            await EnergyTimerORM.delete.where(
                EnergyTimerORM.user_tg_id == user_tg_id).gino.status()
            return True
        except Exception as error:
            self.logger.send_log("energy_timers", logging.ERROR, f"delete error: {error}")
            return False
