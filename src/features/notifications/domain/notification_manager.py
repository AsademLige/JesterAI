from features.notifications.data.repository.gino_notification_repository import (
    GinoNotificationRepository,
    MAX_ATTEMPTS,
)
from features.notifications.data.models.notification_dto import (
    NotificationKind,
    NotificationSettings,
    UserNotificationSnapshot,
)
from features.notifications.data.models.notification_orm import QueuedNotificationORM
from core.providers.notification_provider import INotificationProvider
from core.utils.app_herald import AppHerald
from core.consts.dictionary import Dictionary
from typing import Optional
from datetime import datetime, timedelta
import asyncio
import logging

###Сроки кулдаунов обязаны совпадать с проверками в Utils.get_time_delta:
###/pencil — 24 часа, кубики и арена — по часу
COOLDOWN_DELTA = {
    NotificationKind.ARENA_READY: timedelta(hours=1),
    NotificationKind.DICE_READY: timedelta(hours=1),
    NotificationKind.PENCIL_READY: timedelta(hours=24),
}

###Поле пользователя, по которому уведомление сверяет свежесть:
###если игрок сыграл снова, source_ts не совпадёт и строка будет выброшена
SOURCE_FIELD = {
    NotificationKind.ARENA_READY: "last_gladiators_bet",
    NotificationKind.DICE_READY: "last_dice_play",
    NotificationKind.PENCIL_READY: "last_length_check",
}

DISPATCH_INTERVAL_SECONDS = 10
ENERGY_FULL_DELETE_DELAY = 60


class NotificationManager:
    """Очередь отложенных уведомлений, общая для бота и API.

    Оба процесса пишут сроки в базу в момент старта кулдауна; разбирает очередь
    только бот (у него живой Telegram-провайдер). Перед отправкой уведомление
    перепроверяется по свежему срезу из базы, поэтому сброшенный предметом
    кулдаун или потраченная энергия не порождают ложных сообщений.
    """

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance.repo = GinoNotificationRepository()
            cls._instance.dict = Dictionary()
            cls._instance.logger = AppHerald()
            cls._instance.notifier: Optional[INotificationProvider] = None
        return cls._instance

    def __init__(self):
        if not hasattr(self, "initialized"):
            self.initialized = True

    def bind_notifier(self, notifier: Optional[INotificationProvider]) -> None:
        """Бот передаёт TelegramNotificationProvider; API очередь только пополняет."""
        self.notifier = notifier

    ###-------------------------
    ### Постановка и отмена
    ###-------------------------

    async def schedule_cooldown(self, user_tg_id: int, kind: NotificationKind,
                                source_ts: datetime) -> bool:
        """Ставится в момент записи кулдаун-поля тем же значением source_ts."""
        return await self.repo.schedule(
            user_tg_id, kind,
            scheduled_at=source_ts + COOLDOWN_DELTA[kind],
            source_ts=source_ts,
        )

    async def schedule_energy_full(self, user_tg_id: int) -> bool:
        return await self.repo.schedule(user_tg_id, NotificationKind.ENERGY_FULL,
                                        scheduled_at=datetime.now())

    async def cancel(self, user_tg_id: int, kind: NotificationKind) -> bool:
        return await self.repo.cancel(user_tg_id, kind)

    ###-------------------------
    ### Настройки
    ###-------------------------

    async def get_settings(self, user_tg_id: int) -> NotificationSettings:
        return await self.repo.get_settings(user_tg_id)

    async def set_flag(self, user_tg_id: int, kind: NotificationKind, enabled: bool) -> bool:
        return await self.repo.set_flag(user_tg_id, kind, enabled)

    async def set_all(self, user_tg_id: int, enabled: bool) -> bool:
        return await self.repo.set_all(user_tg_id, enabled)

    ###-------------------------
    ### Разбор очереди (процесс бота)
    ###-------------------------

    async def dispatch_loop(self) -> None:
        while True:
            try:
                await self.dispatch_once()
            except asyncio.CancelledError:
                raise
            except Exception as error:
                self.logger.send_log("notifications", logging.ERROR,
                                     f"dispatch loop error: {error}")
            await asyncio.sleep(DISPATCH_INTERVAL_SECONDS)

    async def dispatch_once(self) -> None:
        for row in await self.repo.get_due(datetime.now()):
            try:
                await self.__process(row)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                self.logger.send_log("notifications", logging.ERROR,
                                     f"dispatch error for {row.user_tg_id}/{row.kind}: {error}")
                if row.attempts + 1 >= MAX_ATTEMPTS:
                    await self.repo.delete(row.id)
                else:
                    await self.repo.bump_attempts(row.id)

    async def __process(self, row: QueuedNotificationORM) -> None:
        try:
            kind = NotificationKind(row.kind)
        except ValueError:
            await self.repo.delete(row.id)
            return

        settings = await self.repo.get_settings(row.user_tg_id)
        if not settings.enabled(kind):
            await self.repo.delete(row.id)
            return

        snapshot = await self.repo.get_user_snapshot(row.user_tg_id)
        if snapshot is None or snapshot.is_bot:
            await self.repo.delete(row.id)
            return

        if kind == NotificationKind.ENERGY_FULL:
            ###Энергию могли потратить, пока уведомление лежало в очереди
            if snapshot.energy < snapshot.max_energy:
                await self.repo.delete(row.id)
                return
            text = self.dict.energy_full_notification()
            delete_delay = ENERGY_FULL_DELETE_DELAY
        else:
            source: Optional[datetime] = getattr(snapshot, SOURCE_FIELD[kind], None)
            if source is None or row.source_ts is None or source != row.source_ts:
                ###Игрок сыграл снова или кулдаун сбросили предметом — строка устарела
                await self.repo.delete(row.id)
                return

            due_at = source + COOLDOWN_DELTA[kind]
            if datetime.now() < due_at:
                ###Кулдаун сдвинулся вперёд — подождём новый срок
                await self.repo.reschedule(row.id, due_at)
                return

            text = self.__cooldown_text(kind, snapshot)
            delete_delay = 0

        if not self.notifier:
            self.logger.send_log("notifications", logging.WARNING,
                                 f"no notifier bound, dropping {row.id}")
            await self.repo.delete(row.id)
            return

        await self.notifier.notifivcate(row.user_tg_id, text, delete_delay)
        await self.repo.delete(row.id)

    def __cooldown_text(self, kind: NotificationKind, snapshot: UserNotificationSnapshot) -> str:
        if kind == NotificationKind.DICE_READY:
            return self.dict.dice_ready_notification(snapshot.tg_name, snapshot.tg_id)
        if kind == NotificationKind.ARENA_READY:
            return self.dict.arena_ready_notification(snapshot.tg_name, snapshot.tg_id)
        return self.dict.pencil_ready_notification(snapshot.tg_name, snapshot.tg_id)
