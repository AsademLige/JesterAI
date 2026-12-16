from features.game_engine.data.repository.gino_energy_timer_repository import GinoEnergyTimerRepository
from features.game_engine.data.repository.bot_settings_repository import IBotSettingsRepository
from features.notifications.domain.notification_manager import NotificationManager
from features.game_engine.data.models.bot_settings_dto import BotSettings
from features.user.data.repository.user_repository import IUserRepository
from features.user.data.dtos.user_dto import User
from datetime import datetime, timedelta
from core.consts.config import Prefs
from typing import List, Optional
import asyncio
import logging

POLL_INTERVAL_SECONDS = 5
DEFAULT_ENERGY_RESTORE_SECONDS = 1800
SEED_INTERVAL_SECONDS = 300


class GameEngine:
    """Восстановление энергии.

    Сроки хранятся в energy_timers (PostgreSQL), поэтому рестарт процесса не
    теряет прогресс, а пропущенные интервалы восстанавливаются пачкой (catch-up).
    Сам инкремент атомарен и ограничен максимумом чата — энергия не может
    переполниться и не перезаписывает параллельные списывания.
    """

    def __init__(self, settings_repo: IBotSettingsRepository,
                 user_repo: IUserRepository):
        self.prefs = Prefs()
        self.settings_repo = settings_repo
        self.logger = logging.getLogger("game_engine")
        self.user_repo = user_repo
        self.timers = GinoEnergyTimerRepository()
        self._is_running = False

    async def start(self):
        self._is_running = True

        if (self.prefs.debug == "1"): return
        await self.__seed_timers()
        asyncio.create_task(self._main_loop())

    async def stop(self):
        self._is_running = False

    async def __seed_timers(self):
        """Доставляет таймеры только тем, у кого их ещё нет: существующие сроки
        пережили рестарт в базе и сбрасывать их нельзя."""
        users: List[User] = await self.user_repo.get_users()
        for user in users:
            try:
                settings: Optional[BotSettings] = await self.settings_repo.get_settings(user.chat_id)
                energy = await self.user_repo.refresh_energy(user)
                if settings and energy < settings.max_users_energy:
                    await self.timers.ensure(user.tg_id, self.__restore_seconds(settings))
            except Exception as error:
                self.logger.warning(f"seed timer failed for {user.tg_id}: {error}")

    async def _main_loop(self):
        last_seed = datetime.now()
        while self._is_running:
            try:
                await self._update_energy()
                if SEED_INTERVAL_SECONDS > 0 and \
                        (datetime.now() - last_seed).total_seconds() >= SEED_INTERVAL_SECONDS:
                    last_seed = datetime.now()
                    await self.__seed_timers()
            except Exception as error:
                ###Сбой одного тика не должен убивать восстановление навсегда
                self.logger.error(f"energy loop error: {error}", exc_info=True)
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    async def _update_energy(self):
        """Логика проверки и восстановления энергии"""
        now = datetime.now()
        for timer in await self.timers.get_due(now):
            try:
                await self.__restore_one(timer, now)
            except Exception as error:
                ###Ошибка по одному пользователю не отменяет восстановление остальных;
                ###строка таймера остаётся в базе и будет обработана следующим тиком
                self.logger.error(f"restore failed for {timer.user_tg_id}: {error}", exc_info=True)

    async def __restore_one(self, timer, now: datetime):
        user: Optional[User] = await self.user_repo.get_user(tg_id=timer.user_tg_id)
        if user is None:
            await self.timers.delete(timer.user_tg_id)
            return

        settings: Optional[BotSettings] = await self.settings_repo.get_settings(user.chat_id)
        if settings is None:
            return

        restore_seconds = self.__restore_seconds(settings)

        ###Catch-up: за один тик возвращаем все интервалы, накопленные с restore_at
        ###(простой процесса или спящий контейнер не должны терять восстановления)
        intervals = int((now - timer.restore_at).total_seconds() // restore_seconds) + 1
        intervals = max(1, intervals)

        new_energy = await self.user_repo.increment_energy(user, intervals, settings.max_users_energy)
        if new_energy is None:
            ###Энергия уже на максимуме (предметы, достижения) — таймер больше не нужен
            await self.timers.delete(timer.user_tg_id)
            return

        if new_energy >= settings.max_users_energy:
            await self.timers.delete(timer.user_tg_id)
            await NotificationManager().schedule_energy_full(user.tg_id)
            self.logger.debug(f"_update_energy full: {user.tg_id}:{user.tg_name}")
        else:
            next_at = timer.restore_at + timedelta(seconds=restore_seconds * intervals)
            if next_at <= now:
                next_at = now + timedelta(seconds=restore_seconds)
            await self.timers.push(timer.user_tg_id, next_at)
            self.logger.debug(f"_update_energy new timer: {user.tg_id}:{user.tg_name} {new_energy}")

    @staticmethod
    def __restore_seconds(settings: BotSettings) -> int:
        return settings.energy_restore_time or DEFAULT_ENERGY_RESTORE_SECONDS

    async def create_energy_restore_timer(self, user: User):
        """Таймер ставится только если энергии не хватает и строки ещё нет."""
        settings: Optional[BotSettings] = await self.settings_repo.get_settings(user.chat_id)
        if settings is None:
            return
        if user.energy >= settings.max_users_energy:
            return
        await self.timers.ensure(user.tg_id, self.__restore_seconds(settings))
