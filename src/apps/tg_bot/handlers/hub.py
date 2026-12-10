from features.game_engine.data.repository.gino_bot_settings_repository import GinoBotSettingsRepository
from features.user.data.repository.gino_user_repository import GinoUserRepository
from aiogram.types import CallbackQuery, LinkPreviewOptions, Message, FSInputFile
from features.game_engine.data.models.bot_settings_dto import BotSettings
from apps.tg_bot.handlers.gamba_house import process_gamba_house
from apps.tg_bot.handlers.interactive import build_leaderboard
from apps.tg_bot.keyboards.hub_keyboard import get_hub_keyboard
from features.user.data.dtos.user_dto import User
from features.raid.domain.raid_manager import RaidManager
from features.raid.data.models.raid_dto import RaidView
from aiogram.filters import Command, StateFilter
from core.consts.dictionary import Dictionary
from core.consts.consts import Consts
from core.consts.config import Prefs
from aiogram.enums import ParseMode
from aiogram import F, Bot, Router
from core.utils.utils import Utils
from typing import Optional
from ssl import SSLContext
import os

rt = Router()
dict = Dictionary()
prefs = Prefs()
bot = Bot(token=prefs.bot_token)
settings_repo = GinoBotSettingsRepository()
user_repo:GinoUserRepository = GinoUserRepository()

###Рейд открывает ту же миниигру охоты, поэтому режим передаётся префиксом
###стартового параметра: мини-апп разбирает его и ходит в /raid вместо /battle
RAID_START_PREFIX = "raid_"
###Иконка на случай босса без своей эмодзи: кнопка не должна терять вид
RAID_BUTTON_ICON = "👹"


async def raid_button_text(user_tg_id:int) -> Optional[str]:
    """Подпись кнопки «Рейд»: иконка живого босса и таймер кулдауна, как у кубиков.

    Пустой ответ — рейда нет, и кнопки в хабе не будет: в мини-апп идти не с чем.
    """
    user:Optional[User] = await user_repo.get_user(tg_id=user_tg_id)
    if user is None:
        return None

    view:RaidView = await RaidManager().get_view(user)
    if view.run is None or not view.run.is_open:
        return None

    timer:str = f" ({dict.hhmm(view.cooldown_seconds)})" if view.cooldown_seconds else ""
    return f"{view.utf8_icon or RAID_BUTTON_ICON} Рейд{timer}"

@rt.message(StateFilter(None), Command("hub"))
async def show_hub(message: Message, state: SSLContext):
    await message.delete()
    
    settings:BotSettings = await settings_repo.get_settings(message.chat.id)
    if (not settings.hub_enabled):
        denied_message = await bot.send_message(message.chat.id, dict.access_denied(), parse_mode=ParseMode.HTML)
        await Utils.delete_old_message([denied_message], delay=10)
        return
    
    photo = FSInputFile(os.path.join(Consts.IMAGES_DIR, f"hub.webp"))

    message = await bot.send_photo(message.chat.id, photo, caption="<blockquote>🌳 На перепутье я стою, болт задумчиво чешу...</blockquote>",  
                         reply_markup = get_hub_keyboard(await raid_button_text(message.from_user.id)),
                                      parse_mode=ParseMode.HTML)

    await Utils.delete_old_message([message], 30)

@rt.callback_query(StateFilter(None), F.data == "gamba_house")
async def gamba_house_callback(callback: CallbackQuery, state: SSLContext):
    await process_gamba_house(user_tg_id=callback.from_user.id, message=callback.message, state=state)
    await callback.answer()

###Отправиться на Рыбалку
@rt.callback_query(StateFilter(None), F.data == "hub_fishing")
async def fishing_init(callback_query: CallbackQuery, state: SSLContext, bot_name:str):
    message = callback_query.message
    await message.delete()

    link_message = await bot.send_message(callback_query.message.chat.id,
            f"🎣 <a href='https://t.me/{bot_name}/fishing?startapp={message.chat.id}'>Расчехляй свое удилище!</a>",
            link_preview_options=LinkPreviewOptions(
                is_disabled=False,
                prefer_large_media=True,
            ),
            parse_mode=ParseMode.HTML)

    await Utils.delete_old_message([link_message], 10)

###Отправиться в рейд
@rt.callback_query(StateFilter(None), F.data == "hub_raid")
async def raid_init(callback_query: CallbackQuery, state: SSLContext, bot_name:str):
    user:Optional[User] = await user_repo.get_user(tg_id=callback_query.from_user.id)
    manager = RaidManager()
    view = await manager.get_view(user) if user else None

    ###Тост вместо открытия мини-аппа: заходить туда ради «рейда нет» бессмысленно,
    ###поэтому говорим, когда босс вернётся
    if (view is None) or (view.run is None) or (not view.run.is_open):
        await callback_query.answer(
            dict.raid_inactive(int(manager.next_raid_in().total_seconds())), show_alert=True)
        return

    if view.cooldown_seconds > 0:
        await callback_query.answer(dict.raid_cooldown(view.cooldown_seconds), show_alert=True)
        return

    message = callback_query.message
    await message.delete()

    link_message = await bot.send_message(message.chat.id,
            f"{view.utf8_icon or RAID_BUTTON_ICON} <a href='https://t.me/{bot_name}/raid?startapp={RAID_START_PREFIX}{message.chat.id}'>"
            f"{view.monster_name}</a>",
            link_preview_options=LinkPreviewOptions(
                is_disabled=False,
                prefer_large_media=True,
            ),
            parse_mode=ParseMode.HTML)

    await callback_query.answer()
    Utils.spawn(Utils.delete_old_message([link_message], 10))

###Зал славы — таблицы лидеров
@rt.callback_query(StateFilter(None), F.data == "hub_hall_of_fame")
async def hall_of_fame(callback_query: CallbackQuery, state: SSLContext):
    await callback_query.message.delete()

    text, kb = await build_leaderboard("length", "week")

    photo = FSInputFile(os.path.join(Consts.IMAGES_DIR, f"hall-of-fame.webp"))
    
    await bot.send_photo(callback_query.message.chat.id, photo, caption=text,
                           reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback_query.answer()

###Выход
@rt.callback_query(StateFilter(None), F.data == "exit")
async def exit(callback_query: CallbackQuery, state: SSLContext):
    await callback_query.message.delete()
