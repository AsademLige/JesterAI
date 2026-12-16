from apps.tg_bot.keyboards.interactive_keyboard import InteractiveKeyboard
from apps.tg_bot.keyboards.callback_fabrics import LeaderboardCF
from domain.controllers.rights_controller import RightsController
from features.battles.data.repository.gino_battle_repository import GinoBattleRepository
from features.user.data.repository.gino_user_repository import GinoUserRepository
from features.user.data.dtos.user_dto import User
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from apps.tg_bot.commands import Commands as cn
from features.gamba_house.data.repository.gino_winners_log_repository import GinoWinnersLogRepository
from core.consts.dictionary import Dictionary
from aiogram.fsm.context import FSMContext
from typing import Any, Dict, List, Tuple
from core.consts.config import Prefs
from aiogram.enums import ParseMode
from core.utils.utils import Utils
from aiogram.types import Message
from datetime import datetime
from aiogram import Router, F
from aiogram import Bot
import asyncio
import random


prefs = Prefs()
dict = Dictionary()
bot = Bot(token=prefs.bot_token)
interactive_kb = InteractiveKeyboard()
marked_users:Dict[int, Tuple[datetime, datetime]] = {}
user_repo:GinoUserRepository = GinoUserRepository()
winners_log_repo:GinoWinnersLogRepository = GinoWinnersLogRepository()
battle_repo:GinoBattleRepository = GinoBattleRepository()
rt = Router()

###Команда отображения таблицы лидеров
LEADERBOARD_KINDS = ("length", "monsters", "fish")
LEADERBOARD_PERIODS = ("week", "all")
LEADERBOARD_TOP_LIMIT = 10


def _leaderboard_period_label(period:str) -> str:
    return "за неделю" if period == "week" else "за всё время"


async def _filter_chat_top(pairs:List[Tuple[User, Any]], chat_id:int) -> List[Tuple[User, Any]]:
    """Строк в таблице не больше LEADERBOARD_TOP_LIMIT, поэтому кандидатов проверяем
    волнами по столько же: ушедшие освобождают место следующим по рейтингу."""
    top:List[Tuple[User, Any]] = []
    for start in range(0, len(pairs), LEADERBOARD_TOP_LIMIT):
        wave = pairs[start:start + LEADERBOARD_TOP_LIMIT]
        present = await asyncio.gather(*[RightsController.check_is_member(chat_id, user.tg_id) for user, _ in wave])
        top += [pair for pair, in_chat in zip(wave, present) if in_chat]
        if len(top) >= LEADERBOARD_TOP_LIMIT:
            return top[:LEADERBOARD_TOP_LIMIT]
    return top


async def _monsters_top(users:List[User], period:str, chat_id:int) -> List[Tuple[User, int]]:
    if period == "all":
        pairs = [(u, u.good_hunting_count) for u in users if u.good_hunting_count > 0]
    else:
        kills = await battle_repo.get_monster_kills_by_user(Utils.current_week_start_ts())
        pairs = [(u, kills[u.tg_id]) for u in users if kills.get(u.tg_id, 0) > 0]
    pairs.sort(key=lambda p: p[1], reverse=True)
    return await _filter_chat_top(pairs, chat_id)


async def _fish_top(users:List[User], period:str, chat_id:int) -> List[Tuple[User, float]]:
    if period == "all":
        pairs = [(u, u.fish_caught_weight) for u in users if u.fish_caught_weight > 0]
    else:
        weights = await battle_repo.get_fishing_weight_by_user(Utils.current_week_start_ts())
        pairs = [(u, weights[u.tg_id]) for u in users if weights.get(u.tg_id, 0) > 0]
    pairs.sort(key=lambda p: p[1], reverse=True)
    return await _filter_chat_top(pairs, chat_id)


async def build_leaderboard(kind:str, period:str, chat_id:int) -> Tuple[str, InlineKeyboardMarkup]:
    """Рейтинг считается по игрокам чата, в котором вызвана команда, и показывает
    только тех, кто до сих пор в нём состоит."""
    users:List[User] = await user_repo.get_users(chat_id)

    if kind == "monsters":
        text = dict.leaderboard_monsters(await _monsters_top(users, period, chat_id),
                                         _leaderboard_period_label(period))
    elif kind == "fish":
        text = dict.leaderboard_fish(await _fish_top(users, period, chat_id),
                                     _leaderboard_period_label(period))
    else:
        kind = "length"
        sorted_pairs = sorted([(u, u.length) for u in users], key=lambda p: p[1],
                              reverse=True)
        text = dict.leaderboard([u for u, _ in await _filter_chat_top(sorted_pairs, chat_id)])

    return text, interactive_kb.leaderboard_keyboard(kind, period)


@rt.message(StateFilter(None), Command(cn.leaderboard))
async def leaderboard(message: Message, state: FSMContext):
    await message.delete()
    text, kb = await build_leaderboard("length", "week", message.chat.id)
    await bot.send_message(message.chat.id, text, reply_markup=kb, parse_mode=ParseMode.HTML)


@rt.callback_query(LeaderboardCF.filter(F.action == "top"))
async def leaderboard_top_switch(callback: CallbackQuery, callback_data: LeaderboardCF):
    kind = callback_data.kind if callback_data.kind in LEADERBOARD_KINDS else "length"
    period = callback_data.period if callback_data.period in LEADERBOARD_PERIODS else "week"

    text, kb = await build_leaderboard(kind, period, callback.message.chat.id)
    try:
        await callback.message.edit_caption(caption=text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except TelegramBadRequest:
        pass
    await callback.answer()


@rt.callback_query(LeaderboardCF.filter(F.action == "close"))
async def leaderboard_close(callback: CallbackQuery):
    await callback.message.delete()
    await callback.answer()

###Команда отображения списка выигрышей
# @rt.message(StateFilter(None), Command(cn.winners_log))
# async def winners_log(message: Message, state: FSMContext):
#     logs, total_pages, users = await db.get_winners_logs_page(message.chat.id, 1)
#     chat_id:int = message.chat.id
#     await message.delete()

#     if not logs:
#         await bot.send_message(chat_id, "📭 Записей пока нет")
#         return
    
#     await bot.send_message(chat_id, dict.winners_logs(logs, users), 
#                          reply_markup=interactive_kb.get_pagination_keyboard(1, total_pages), 
#                          parse_mode=ParseMode.HTML)
    
# Обработчик нажатий на кнопки пагинации
@rt.callback_query(lambda c: c.data.startswith('page_'))
async def process_pagination(callback: CallbackQuery):
    page = int(callback.data.split('_')[1])

    logs, total_pages, users = await winners_log_repo.get_winners_logs_page(callback.message.chat.id, page)

    await callback.message.edit_text(dict.winners_logs(logs, users), 
                         reply_markup=interactive_kb.get_pagination_keyboard(page, total_pages), 
                         parse_mode=ParseMode.HTML)
    await callback.answer()

@rt.callback_query(lambda c: c.data.startswith('close_pagination'))
async def delete_winners_log_table(callback: CallbackQuery):
    await callback.message.delete()

@rt.message(~F.text.contains("/"))
async def mark_user(message: Message):
    if (message.from_user.id in marked_users):
        if ((datetime.now() - marked_users[message.from_user.id][0]).total_seconds() > 600):
            del marked_users[message.from_user.id]
        else:
            if ((datetime.now() - marked_users[message.from_user.id][1]).total_seconds() > 30):
                marked_users[message.from_user.id] = (marked_users[message.from_user.id][0], datetime.now())
                await message.answer(random.choice(["👆Этот в харче👆", "👆Этот натурал👆", 
                                                    "👆Этот натурал👆", "👆Этот из IBS👆", 
                                                    "👆Этот техник стажер👆", "👆Этого Снежа поцелует👆",
                                                    "👆Этому под хвост накончают👆",
                                                    "👆Этот микрочлен👆"]))


