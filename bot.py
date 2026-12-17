from features.game_engine.data.repository.gino_bot_settings_repository import GinoBotSettingsRepository
from features.battles.data.repository.gino_monsters_repository import GinoMonstersRepository
from features.store.data.repository.gino_store_repository import GinoStoreRepository
from apps.tg_bot.middlewares.registration_middleware import RegistrationMiddleware
from core.services.api_to_bot_notifier.api_to_bot_notifier import ApiToBotNotifier
from features.user.data.repository.gino_user_repository import GinoUserRepository
from apps.tg_bot.providers.scheduler_provider import SchedulerTelegramProvider
from apps.tg_bot.providers.notification_provider import TelegramNotificationProvider
from apps.tg_bot.middlewares.captcha_middleware import CaptchaMiddleware
from apps.tg_bot.middlewares.maintenance_middleware import MaintenanceMiddleware
import apps.tg_bot.handlers.create_sticker_set as create_sticker_set
import apps.tg_bot.handlers.edit_sticker_set as edit_sticker_set
from core.services.apscheduler.scheduler_main import Scheduler
from core.services.data_base.db_model import on_startup
from features.achievement.domain.achievement_manager import AchievementManager
from features.notifications.domain.notification_manager import NotificationManager
from features.raid.domain.raid_manager import RaidManager
import apps.tg_bot.handlers.interactive as interactive
import apps.tg_bot.handlers.bestiary as bestiary
import apps.tg_bot.handlers.achievements as achievements
import apps.tg_bot.handlers.newspaper as newspaper
import apps.tg_bot.handlers.gamba_house as gamba_house
import apps.tg_bot.handlers.send_media as send_media
from core.consts.dictionary import Dictionary
import apps.tg_bot.handlers.captcha as captcha
import apps.tg_bot.handlers.admin_settings as admin_settings
import apps.tg_bot.handlers.store as store
import apps.tg_bot.handlers.start as start
from apps.tg_bot.commands import Commands
import apps.tg_bot.handlers.hunt as hunt
import apps.tg_bot.handlers.user as user
from apps.tg_bot.handlers import hub
from core.consts.config import Prefs
from core.utils.broadcast_scope import BroadcastScope
from aiogram import Bot, Dispatcher
from typing import Dict
import logging
import asyncio

###PYTHONPATH=src python3 bot.py - start bot
###Ctrl+c - stop bot

prefs = Prefs()
dp = None
logging.basicConfig(level=logging.INFO)
bot = Bot(token=prefs.bot_token)
dict = Dictionary()
event_handler = SchedulerTelegramProvider(bot)
monster_repository = GinoMonstersRepository()
user_repository = GinoUserRepository()
store_repository = GinoStoreRepository()
settings_repository = GinoBotSettingsRepository()
api_to_bot_notifier = ApiToBotNotifier()

async def raid_broadcast(event:str, data:Dict):
    """Рейдовые события уходят во все чаты: босс один на всех,
    поэтому адресата в payload нет. Используется и планировщиком (спавн/истечение),
    и API (лечение/убийство приходят через Redis). Команда из /admin под DEBUG
    сужает список до своего чата — см. BroadcastScope."""
    for settings in await BroadcastScope.chats(settings_repository):
        if (not settings or not settings.events_enabled): continue
        await event_handler.handle_event(settings.chat_id, event, data)

async def main():
    dp = Dispatcher()

    dp.include_routers(create_sticker_set.rt,
                      edit_sticker_set.rt,
                      send_media.rt,
                      interactive.rt,
                      bestiary.rt,
                      achievements.rt,
                      newspaper.rt,
                      gamba_house.rt,
                      captcha.rt,
                      admin_settings.rt,
                      store.rt,
                      hunt.rt,
                      user.rt,
                      hub.rt,
                      ### /hunt имеет свой /start с параметрами, 
                      ### поэтому находиться выше
                      start.rt, 
                      )
    dp.message.outer_middleware(MaintenanceMiddleware())
    dp.callback_query.outer_middleware(MaintenanceMiddleware())
    dp.message.outer_middleware(RegistrationMiddleware())
    dp.message.outer_middleware(CaptchaMiddleware())
    await on_startup(dp)
    AchievementManager().bind_notifier(TelegramNotificationProvider(bot))
    await AchievementManager().sync_catalog()
    RaidManager().bind_notifier(TelegramNotificationProvider(bot))
    RaidManager().bind_broadcaster(raid_broadcast)
    ###Очередь уведомлений кулдаунов пополняют оба процесса, а рассылает только бот
    NotificationManager().bind_notifier(TelegramNotificationProvider(bot))
    asyncio.create_task(NotificationManager().dispatch_loop())
    api_to_bot_notifier.bind_broadcaster(raid_broadcast)
    dp['api_to_bot_notifier'] = api_to_bot_notifier
    await dict.init()
    api_to_bot_notifier.spawn_redis_listener()
    await Scheduler.sql_alchemy(event_handler.handle_event,
                             user_repo=user_repository,
                             store_repo=store_repository,
                             settings_repo=settings_repository)
    await Commands.setup_bot_commands()
    bot_info = await bot.get_me()
    dp['bot_name'] = bot_info.username
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())