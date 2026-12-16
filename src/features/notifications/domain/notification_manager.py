from features.notifications.data.repository.gino_notification_repository import (
    GinoNotificationRepository,
    MAX_ATTEMPTS,
)
from features.notifications.data.models.notification_dto import (
    NotificationKind,
    NotificationSettings,
)
from features.notifications.data.models.notification_orm import QueuedNotificationORM
from features.raid.domain.raid_manager import RaidManager
from features.user.data.repository.gino_user_repository import GinoUserRepository
from features.user.data.dtos.user_dto import User
from core.providers.notification_provider import INotificationProvider
from core.utils.app_herald import AppHerald
from core.consts.dictionary import Dictionary
from typing import Optional
from datetime import datetime, timedelta
import asyncio
import logging

###Сроки кулдаунов обязаны совпадать с проверками в Utils.get_time_delta:
COOLDOWN_DELTA = {
    NotificationKind.ARENA_READY: timedelta(hours=1),
    NotificationKind.DICE_READY: timedelta(hours=1),
    NotificationKind.PENCIL_READY: timedelta(hours=24),
}
###RAID_READY здесь отсутствует намеренно: его срок живёт в raid_config.cooldown_hours
###и настраивается в базе, поэтому он приходит явным аргументом из места старта кулдауна

DISPATCH_INTERVAL_SECONDS = 10
ENERGY_FULL_DELETE_DELAY = 60


class NotificationManager:
    """Очередь отложенных уведомлений, общая для бота и API.

    Оба процесса пишут сроки в базу в момент старта кулдауна; разбирает очередь
    только бот (у него живой Telegram-провайдер). Кулдаун-строка одна на вид
    (UNIQUE user+kind): повторная игра перезаписывает срок upsert-ом, сброс
    предметом удаляет её через cancel — к моменту отправки она уже согласована,
    отдельно сверять source_ts незачем. Энергию же между постановкой и отправкой
    мог потратить процесс API, поэтому ENERGY_FULL перепроверяется свежим срезом
    из базы в обход кэша.
    """

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance.repo = GinoNotificationRepository()
            cls._instance.users = GinoUserRepository()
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
                                source_ts: datetime,
                                cooldown: Optional[timedelta] = None) -> bool:
        """Ставится в момент записи кулдаун-поля тем же значением source_ts.

        cooldown переопределяет статичный срок для игр, где кулдаун настраивается
        в базе (рейда); без него берётся COOLDOWN_DELTA.
        """
        return await self.repo.schedule(
            user_tg_id, kind,
            scheduled_at=source_ts + (cooldown or COOLDOWN_DELTA[kind]),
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

        ###Имя нужно для ссылки в каждом виде, поэтому читается один раз до веток;
        ###кэш к моменту отправки согласован с базой upsert-ом кулдауна
        user = await self.users.get_user(tg_id=row.user_tg_id)
        if user is None or user.is_bot:
            await self.repo.delete(row.id)
            return

        if kind == NotificationKind.ENERGY_FULL:
            ###Энергию мог потратить процесс API, пока уведомление лежало в очереди,
            ###а source_ts у этого вида нет — свежесть бака проверяется срезом из БД
            snapshot = await self.repo.get_energy_snapshot(row.user_tg_id)
            if snapshot is None or snapshot.is_bot or snapshot.energy < snapshot.max_energy:
                await self.repo.delete(row.id)
                return
            text = self.dict.energy_full_notification(user.tg_name or "", row.user_tg_id)
            delete_delay = ENERGY_FULL_DELETE_DELAY
        else:
            ###Срок уже отфильтрован get_due, а повторная игра перезаписывает строку
            ###тем же upsert — кулдауну остаётся только подставить имя в ссылку
            if kind == NotificationKind.RAID_READY and not await RaidManager().is_open():
                ###Рейд общий: босса могли добить или окно вышло, пока кулдаун остывал,
                ###и напоминание об атаке на ушедшего босса игроку не нужно
                await self.repo.delete(row.id)
                return
            text = self.__cooldown_text(kind, user)
            delete_delay = 0

        if not self.notifier:
            self.logger.send_log("notifications", logging.WARNING,
                                 f"no notifier bound, dropping {row.id}")
            await self.repo.delete(row.id)
            return

        await self.notifier.notifivcate(row.user_tg_id, text, delete_delay)
        await self.repo.delete(row.id)

    def __cooldown_text(self, kind: NotificationKind, user: User) -> str:
        name = user.tg_name or ""
        if kind == NotificationKind.DICE_READY:
            return self.dict.dice_ready_notification(name, user.tg_id)
        if kind == NotificationKind.ARENA_READY:
            return self.dict.arena_ready_notification(name, user.tg_id)
        if kind == NotificationKind.RAID_READY:
            return self.dict.raid_ready_notification(name, user.tg_id)
        return self.dict.pencil_ready_notification(name, user.tg_id)
