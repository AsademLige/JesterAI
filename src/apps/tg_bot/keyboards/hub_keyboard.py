from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from features.user.data.dtos.user_dto import User
from core.consts.config import Prefs
from typing import Optional

prefs = Prefs()

def get_hub_keyboard(raid_text:Optional[str] = None) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    builder.add(InlineKeyboardButton(text="🎰 Gamba House", 
                                             callback_data="gamba_house"))
    
    builder.add(InlineKeyboardButton(text="🛒 Торгомат DICKSI", 
                                     callback_data="hub_store"))

    builder.add(InlineKeyboardButton(text="⚔️ Охота", 
                                 callback_data="hub_hunt"))
    
    builder.add(InlineKeyboardButton(text="🎣 Рыбалка", 
                                     callback_data="hub_fishing"))

    ###Рейда нет — нет и кнопки: в мини-апп без живого босса идти не с чем
    if raid_text:
        builder.add(InlineKeyboardButton(text=raid_text, 
                                         callback_data="hub_raid"))

    builder.add(InlineKeyboardButton(text="🏆 Зал славы", 
                                     callback_data="hub_hall_of_fame"))

    builder.add(InlineKeyboardButton(text="❌ Выход", 
                                         callback_data="exit"))
    
    builder.adjust(2, 2, 2, 1) 
    return builder.as_markup()

def fishing_button(params: str = "") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    url = "https://t.me/KristAIBot/fishing"
    if params:
        url += f"?startapp={params}"

    builder.row(
        InlineKeyboardButton(
            text="Рыбачить",
            url=url
        )
    )

    return builder.as_markup()

def hunt_button(params: str = "") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    url = "https://t.me/KristAIBot/hunt"
    if params:
        url += f"?startapp={params}"

    builder.row(
        InlineKeyboardButton(
            text="На охоту",
            url=url
        )
    )

    return builder.as_markup()