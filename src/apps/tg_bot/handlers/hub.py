from features.game_engine.data.repository.gino_bot_settings_repository import GinoBotSettingsRepository
from features.user.data.repository.gino_user_repository import GinoUserRepository
from aiogram.types import CallbackQuery, LinkPreviewOptions, Message, FSInputFile
from features.game_engine.data.models.bot_settings_dto import BotSettings
from apps.tg_bot.handlers.gamba_house import process_gamba_house
from apps.tg_bot.handlers.interactive import build_leaderboard
from apps.tg_bot.keyboards.hub_keyboard import get_hub_keyboard
from features.user.data.dtos.user_dto import User
from aiogram.filters import Command, StateFilter
from core.consts.dictionary import Dictionary
from core.consts.consts import Consts
from core.consts.config import Prefs
from aiogram.enums import ParseMode
from aiogram import F, Bot, Router
from core.utils.utils import Utils
from ssl import SSLContext
import os

rt = Router()
dict = Dictionary()
prefs = Prefs()
bot = Bot(token=prefs.bot_token)
settings_repo = GinoBotSettingsRepository()
user_repo:GinoUserRepository = GinoUserRepository()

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
                         reply_markup = get_hub_keyboard(),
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

###Зал славы — таблицы лидеров
@rt.callback_query(StateFilter(None), F.data == "hub_hall_of_fame")
async def hall_of_fame(callback_query: CallbackQuery, state: SSLContext):
    await callback_query.message.delete()

    text, kb = await build_leaderboard("length", "week")
    await bot.send_message(callback_query.message.chat.id, text,
                           reply_markup=kb, parse_mode=ParseMode.HTML)
    await callback_query.answer()

###Выход
@rt.callback_query(StateFilter(None), F.data == "exit")
async def exit(callback_query: CallbackQuery, state: SSLContext):
    await callback_query.message.delete()
