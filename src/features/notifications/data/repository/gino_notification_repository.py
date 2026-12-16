from features.notifications.data.models.notification_dto import (
    NotificationKind,
    NotificationSettings,
    EnergySnapshot,
)
from features.notifications.data.models.notification_orm import (
    QueuedNotificationORM,
    UserNotificationSettingsORM,
)
from features.game_engine.data.models.bot_settings_orm import BotSettingsORM
from features.user.data.models.user_model_orm import UserORM
from sqlalchemy.dialects.postgresql import insert as pg_insert
from core.services.data_base.db_model import db
from core.utils.app_herald import AppHerald
from typing import List, Optional
from datetime import datetime, timedelta
from sqlalchemy import select
import logging

QUEUE_CONSTRAINT = "uq_queued_notification"
###Если в чате почему-то нет строки настроек — берём игровой максимум по умолчанию
DEFAULT_MAX_ENERGY = 10
MAX_ATTEMPTS = 3
RETRY_DELAY = timedelta(seconds=60)


class GinoNotificationRepository:
    _instance = None
    logger: AppHerald = AppHerald()

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    ###-------------------------
    ### Очередь уведомлений
    ###-------------------------

    async def schedule(self, user_tg_id: int, kind: NotificationKind,
                       scheduled_at: datetime, source_ts: Optional[datetime] = None) -> bool:
        """Повторная игра перезаписывает срок того же вида уведомления."""
        try:
            statement = pg_insert(QueuedNotificationORM).values(
                user_tg_id=user_tg_id,
                kind=kind.value,
                scheduled_at=scheduled_at,
                source_ts=source_ts,
            )
            statement = statement.on_conflict_do_update(
                constraint=QUEUE_CONSTRAINT,
                set_={"scheduled_at": statement.excluded.scheduled_at,
                      "source_ts": statement.excluded.source_ts,
                      "attempts": 0},
            )
            await db.status(statement)
            return True
        except Exception as error:
            self.logger.send_log("notifications", logging.ERROR, f"schedule error: {error}")
            return False

    async def cancel(self, user_tg_id: int, kind: NotificationKind) -> bool:
        try:
            await QueuedNotificationORM.delete.where(
                QueuedNotificationORM.user_tg_id == user_tg_id,
                QueuedNotificationORM.kind == kind.value,
            ).gino.status()
            return True
        except Exception as error:
            self.logger.send_log("notifications", logging.ERROR, f"cancel error: {error}")
            return False

    async def get_due(self, now: datetime, limit: int = 50) -> List[QueuedNotificationORM]:
        try:
            return await QueuedNotificationORM.query.where(
                QueuedNotificationORM.scheduled_at <= now
            ).order_by(QueuedNotificationORM.scheduled_at).limit(limit).gino.all()
        except Exception as error:
            self.logger.send_log("notifications", logging.ERROR, f"get due error: {error}")
            return []

    async def bump_attempts(self, notification_id: int) -> None:
        """Откладывает повторную отправку; исчерпав попытки, строку убирают."""
        try:
            await QueuedNotificationORM.update.where(
                QueuedNotificationORM.id == notification_id
            ).values(attempts=QueuedNotificationORM.attempts + 1,
                     scheduled_at=datetime.now() + RETRY_DELAY).gino.status()
        except Exception as error:
            self.logger.send_log("notifications", logging.ERROR, f"bump attempts error: {error}")

    async def delete(self, notification_id: int) -> bool:
        try:
            await QueuedNotificationORM.delete.where(
                QueuedNotificationORM.id == notification_id).gino.status()
            return True
        except Exception as error:
            self.logger.send_log("notifications", logging.ERROR, f"delete error: {error}")
            return False

    ###-------------------------
    ### Настройки пользователя
    ###-------------------------

    async def get_settings(self, user_tg_id: int) -> NotificationSettings:
        try:
            row: Optional[UserNotificationSettingsORM] = await UserNotificationSettingsORM.query.where(
                UserNotificationSettingsORM.user_tg_id == user_tg_id).gino.first()
            if row is None:
                return NotificationSettings(user_tg_id=user_tg_id)
            return NotificationSettings.model_validate(row)
        except Exception as error:
            self.logger.send_log("notifications", logging.ERROR, f"get settings error: {error}")
            return NotificationSettings(user_tg_id=user_tg_id)

    async def set_flag(self, user_tg_id: int, kind: NotificationKind, enabled: bool) -> bool:
        return await self.__upsert_settings(user_tg_id, {kind.value: enabled})

    async def set_all(self, user_tg_id: int, enabled: bool) -> bool:
        return await self.__upsert_settings(user_tg_id, {kind.value: enabled
                                                         for kind in NotificationKind})

    async def __upsert_settings(self, user_tg_id: int, values: dict) -> bool:
        try:
            statement = pg_insert(UserNotificationSettingsORM).values(
                user_tg_id=user_tg_id, **values)
            statement = statement.on_conflict_do_update(
                index_elements=[UserNotificationSettingsORM.user_tg_id],
                set_=values,
            )
            await db.status(statement)
            return True
        except Exception as error:
            self.logger.send_log("notifications", logging.ERROR, f"upsert settings error: {error}")
            return False

    ###-------------------------
    ### Срез энергии для проверки перед отправкой
    ###-------------------------

    async def get_energy_snapshot(self, user_tg_id: int) -> Optional[EnergySnapshot]:
        """Читает энергию и максимум чата напрямую из базы в обход кэша: кэш
        живёт сутки, а энергию между постановкой и отправкой мог потратить API."""
        try:
            query = (
                select([
                    UserORM.tg_id,
                    UserORM.is_bot,
                    UserORM.energy,
                    BotSettingsORM.max_users_energy,
                ])
                .select_from(UserORM.outerjoin(
                    BotSettingsORM, BotSettingsORM.chat_id == UserORM.chat_id))
                .where(UserORM.tg_id == user_tg_id)
            )
            row = await query.gino.first()
            if row is None:
                return None

            return EnergySnapshot(
                tg_id=row.tg_id,
                is_bot=bool(row.is_bot),
                energy=row.energy or 0,
                max_energy=row.max_users_energy if row.max_users_energy is not None else DEFAULT_MAX_ENERGY,
            )
        except Exception as error:
            self.logger.send_log("notifications", logging.ERROR, f"get energy snapshot error: {error}")
            return None
