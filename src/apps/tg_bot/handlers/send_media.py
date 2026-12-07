from features.user.data.repository.gino_user_repository import GinoUserRepository
from features.achievement.domain.achievement_manager import AchievementManager
from features.achievement.data.models.achievement_dto import Event, Metric
from domain.controllers.rights_controller import RightsController
from core.data.models.custom_sticker_model import CustomSticker
from core.utils.media import get_media_by_custom_sticker
from core.data.models.sticker_set_model import StickerSet
from apps.tg_bot.commands import Commands as cn
from aiogram.filters import Command, StateFilter
from core.data.data_base import DataBase
from aiogram.types import Message, InputFile
from core.consts.dictionary import Dictionary
from aiogram.fsm.context import FSMContext
from core.utils.utils import Utils
from aiogram.enums import ParseMode
from typing import Optional, List
from core.consts.config import Prefs
from aiogram import Router, F
from aiogram import Bot



prefs = Prefs()
dict = Dictionary()
bot = Bot(token=prefs.bot_token)
user_repo = GinoUserRepository()
db = DataBase()
rt = Router()

###Отправляем ссылку на набор стикеров
@rt.message(StateFilter(None), Command(cn.sticker_pack))
async def get_sticker_pack(message: Message, state: FSMContext):
    from_chat_id: int = message.chat.id
    await message.delete()
    sets:List[StickerSet] = await db.get_all_sticker_sets()
    if sets:
        answer = await bot.send_message(from_chat_id, dict.get_sticker_set_link(sets[0].short_name))
    else:
        answer = await bot.send_message(from_chat_id, "Ничего нет...")
    await Utils.delete_old_message([answer], 15)

@rt.message(F.sticker)
async def get_media_by_sticker(message: Message):
    if (not await RightsController.check_is_admin(message.chat.id)):
        await message.answer("У меня прав меньше чем у посудомойки, дайте админку!")
        return

    if (not await RightsController.check_delete_messages_rights(message.chat.id)):
        await message.answer("Я не могу удалять сообщения, дайте прав!")
        return

    if (message.sticker is None):
        return
    custom_sticker : Optional[CustomSticker] = await db.\
        get_custom_sticker_by_id(message.sticker.file_unique_id)
    
    if (custom_sticker is None): return None
    
    user = await user_repo.get_user(message.from_user.id)
    
    try:
        await message.delete()
    except Exception as e:
        print(f"delete message error: {e}", flush=True)

    loading_message = await bot.send_message(message.chat.id, "Ждем, пока телега распердится...")
    
    media : Optional[InputFile] = get_media_by_custom_sticker(custom_sticker)

    if (media is None):
        print(f"error media none", flush=True)
        return None
    
    await bot.send_video(message.chat.id, media,
                         caption=f"Отправил: {dict.user_wrapper(user)}" if (user) else "",
                         parse_mode=ParseMode.HTML)

    await AchievementManager().notify(user, Event.STICKER, {Metric.STICKER_RECOGNIZED: 1},
                                      chat_id=message.chat.id)

    await loading_message.delete()
        