from features.game_engine.data.repository.gino_energy_timer_repository import GinoEnergyTimerRepository
from features.game_engine.data.repository.gino_bot_settings_repository import GinoBotSettingsRepository
from features.game_engine.data.models.bot_settings_dto import BotSettings
from features.user.data.dtos.user_dto import User
from typing import Optional


async def sync_energy_timer(user: User, new_energy: Optional[int] = None) -> None:
    """Приводит таймер восстановления в соответствие с новым уровнем энергии.

    Вызывается везде, где энергия меняется вне движка восстановления: предметы,
    награды за достижения, лото. Энергия ниже максимума — таймер должен существовать
    (ensure не сбрасывает текущий прогресс), на максимуме — таймер не нужен.
    """
    energy = user.energy if new_energy is None else new_energy
    settings: Optional[BotSettings] = await GinoBotSettingsRepository().get_settings_if_exists(user.chat_id)
    timers = GinoEnergyTimerRepository()

    if settings is None:
        return

    if energy < settings.max_users_energy:
        await timers.ensure(user.tg_id, settings.energy_restore_time)
    else:
        await timers.delete(user.tg_id)
