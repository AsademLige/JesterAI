from datetime import timedelta
import math

from features.battles.data.repository.gino_monsters_repository import GinoMonstersRepository
from features.battles.game_controller import GameController
from features.game_engine.data.repository.gino_bot_settings_repository import GinoBotSettingsRepository
from apps.tg_bot.keyboards.callback_fabrics import DiceGameCF, GambaChoiceCF, GladiatorsCF, TrashLotoCF
from features.user.data.repository.gino_user_repository import GinoUserRepository
from features.gamba_house.domain.trash_loto_manager import TrashLotoManager
from features.items.items_manager import ItemsManager, ItemActions
from core.utils.text_processing import TextProcessing as tp
from apps.tg_bot.keyboards.gamba_house_keyboard import GambaHouseKeyboard
from features.game_engine.data.models.bot_settings_dto import BotSettings
from apps.tg_bot.providers.random_provider import TelegramRandomProvider
from features.gamba_house.domain.dice_manager import DiceGameManager
from domain.controllers.rights_controller import RightsController
from apps.tg_bot.keyboards.battle_keyboard import BattleKeyboard
from aiogram.types import FSInputFile, LinkPreviewOptions, Message, CallbackQuery
from features.battles.battle_manager import BattleManager
from features.user.data.dtos.user_dto import User
from aiogram.filters import Command, StateFilter
from apps.tg_bot.commands import Commands as cn
from core.consts.dictionary import Dictionary
from aiogram.fsm.context import FSMContext
from core.utils.enums import BattleMode, BattlePhases
from core.consts.consts import Consts
from core.consts.config import Prefs
from aiogram.enums import ParseMode
from core.utils.utils import Utils
from redis.asyncio import Redis
from aiogram.types import Message
from aiogram import Router, F
from typing import List, Optional
from aiogram import Bot
import asyncio
import json
import os

prefs = Prefs()
dict = Dictionary()
bot = Bot(token=prefs.bot_token)
gamba_house_kb = GambaHouseKeyboard()
combat_kb = BattleKeyboard()
rt = Router()
rp = TelegramRandomProvider(bot)
settings_repo = GinoBotSettingsRepository()
user_repo:GinoUserRepository = GinoUserRepository()

dice_manager = DiceGameManager(dict)
trash_loto_manager = TrashLotoManager(dict)
items_mg:ItemsManager = ItemsManager(user_repo)

game_controller = GameController(user_repo, GinoMonstersRepository())

GLADIATORS_PENDING_KEY = "gladiators:pending:{}"
GLADIATORS_PENDING_TTL = 3600

_redis_client: Optional[Redis] = None

def get_redis_client() -> Redis:
    """Ленивая инициализация Redis клиента"""
    global _redis_client
    if _redis_client is None:
        _redis_client = Redis(host='redis-broker', port=6379, decode_responses=True)
    return _redis_client

###Открываем меню гамбы
@rt.message(StateFilter(None), Command(cn.gamba_house))
async def gamba_house(message: Message, state: FSMContext):
    await message.delete()
    
    settings:BotSettings = await settings_repo.get_settings(message.chat.id)
    if (not settings.gamba_house_enabled):
        denied_message = await bot.send_message(message.chat.id, dict.access_denied(), parse_mode=ParseMode.HTML)
        await Utils.delete_old_message([denied_message], delay=10)
        return
    
    await process_gamba_house(message.from_user.id, message, state)

async def process_gamba_house(user_tg_id: int, message: Message, state: FSMContext):
    user:User = await user_repo.get_user(user_tg_id)
        
    await state.update_data(user=user)
    answer:Message

    total:int = 0

    users: List[User] = await user_repo.get_users()

    for chat_user in users:
        total += chat_user.trash_loto_spins * 5 - chat_user.trash_loto_money_wins
        total += chat_user.gladiators_bet - chat_user.gladiators_bet_win

    photo = FSInputFile(os.path.join(Consts.IMAGES_DIR, f"gamba_house.webp"))

    dice_delta:Optional[timedelta] = await dice_manager.check_cool_down(user)
    dice_cooldown:Optional[str] = Utils.timedelta_to_hhmm(dice_delta) if dice_delta else None
    dice_reset_available:bool = (bool(dice_cooldown) and Consts.TIMER_RESET_ITEMS_ENABLED and
        items_mg.find_timer_reset_item(user, ItemActions.dice_timer_decresc.name) is not None)

    arena_cooldown:Optional[str] = None
    if (user.last_gladiators_bet):
        arena_delta:timedelta = Utils.get_time_delta(user.last_gladiators_bet, 1)
        if (math.floor(arena_delta.total_seconds() / 3600) < 0):
            arena_cooldown = Utils.timedelta_to_hhmm(arena_delta)

    answer = await bot.send_photo(message.chat.id, photo, caption=dict.gamba_house_description(total, user),
                                    reply_markup=gamba_house_kb.gamba_choice(user, dice_cooldown, arena_cooldown,
                                                                            dice_reset_available),
                                    parse_mode=ParseMode.HTML)
    
    await Utils.delete_old_message([answer], 15)


@rt.callback_query(GambaChoiceCF.filter(F.action == "exit"))
async def gamba_house_exit(callback: CallbackQuery, callback_data: DiceGameCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return
    try:
        await callback.message.delete()
    except:
        return

###Дайсы крутятся, монетки мутятся
@rt.callback_query(DiceGameCF.filter(F.action == "dice_game"))
async def dice_game(callback: CallbackQuery, callback_data: DiceGameCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return
    
    delta = await dice_manager.check_cool_down(user)
    reset_note:str = ""
    if delta:
        cauldron = (items_mg.find_timer_reset_item(user, ItemActions.dice_timer_decresc.name)
                    if Consts.TIMER_RESET_ITEMS_ENABLED else None)
        if (not cauldron) or (not await items_mg.consume_timer_reset_item(
                user, cauldron, ItemActions.dice_timer_decresc.name)):
            answer = await bot.send_message(callback.message.chat.id, dict.timer_message(user, Utils.timedelta_to_hhmm(delta)),
                                            parse_mode=ParseMode.HTML)
            return await Utils.delete_old_message([answer], 10)
        reset_note = tp.text_replacement(dict.dice_timer_reset_by_item, {
            "user_link": dict.get_user_link(user.tg_name, user.tg_id),
            "item_title": f"<code>{cauldron.title}</code>",
            **dict.random_member()}, recursive_parse_args=True) + "\n"

    photo = FSInputFile(os.path.join(Consts.IMAGES_DIR, f"dices.webp"))
    await bot.send_photo(callback.message.chat.id, photo,
                     caption=reset_note + dict.dice_game_start + "\n" + dict.dice_game_rules,
                     reply_markup = gamba_house_kb.dice_choice(user),
                     parse_mode=ParseMode.HTML)
    await callback.message.delete()
    await state.update_data(user = user)

DICE_BETS:List[str] = ["smaller", "equal", "bigger"]

@rt.callback_query(DiceGameCF.filter(F.action.in_(DICE_BETS)))
async def dice_game_start(callback: CallbackQuery, callback_data: DiceGameCF, state: FSMContext):
    await callback.answer()

    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user:User = state_data["user"]

    if (callback_data.user_id and user.tg_id != callback_data.user_id):
        return

    await callback.message.delete()

    result = await dice_manager.play(user, callback.message.chat.id, callback_data.action, rp)

    msg = await bot.send_message(callback.message.chat.id, result["msg"], parse_mode=ParseMode.HTML)    
    messages_to_delete = result["roll_result"] + [msg]
    await Utils.delete_old_message(messages_to_delete, 10)

@rt.callback_query(DiceGameCF.filter(F.action.in_(["exit", "rules"])))
async def dice_game_exit(callback: CallbackQuery, callback_data: DiceGameCF):
    await callback.answer()

    if (callback_data.user_id != callback.from_user.id):
        return

    try:
        await callback.message.delete()
    except:
        pass

###Меню треш лото
@rt.callback_query(TrashLotoCF.filter(F.action == "trash_loto_menu"))
async def trash_loto_menu(callback: CallbackQuery, callback_data: DiceGameCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return
    
    photo = FSInputFile(os.path.join(Consts.IMAGES_DIR, f"trash_loto.webp"))
    await bot.send_photo(callback.message.chat.id, photo, caption=dict.trash_loto_game_start(user),
                         reply_markup = gamba_house_kb.trash_loto_menu(user),
                         parse_mode=ParseMode.HTML)
    await callback.message.delete()

###Бесполезная трата денег
@rt.callback_query(TrashLotoCF.filter(F.action == "trash_loto"))
async def trash_loto(callback: CallbackQuery, callback_data: TrashLotoCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user:User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return

    have_delete_rights = (await RightsController.check_is_admin(callback.message.chat.id) and
        await RightsController.check_delete_messages_rights(callback.message.chat.id))
    await callback.message.delete()
    
    loto_cost:int = callback_data.bet

    if (user.money < loto_cost):
        answer = await bot.send_message(callback.message.chat.id, dict.not_enough_money(user),
                            parse_mode=ParseMode.HTML)
        await Utils.delete_old_message([callback.message, answer])
        return
    
    result = await trash_loto_manager.play(user, callback.message.chat.id, loto_cost, rp)
    
    await asyncio.sleep(3) 

    if (result["error"]):
        msg = await bot.send_message(callback.message.chat.id, dict.trash_loto_error, 
                                        parse_mode=ParseMode.HTML)
    else:
        msg = await bot.send_message(callback.message.chat.id, result["slot_result_msg"] + f"\n<code>Кошель: {dict.money_wrapper(user.money, False)}</code>",
                                        reply_markup=gamba_house_kb.trash_loto_again(user, loto_cost),
                                        parse_mode=ParseMode.HTML)
    
    if (have_delete_rights):
        await Utils.delete_old_message([result["slot_msg"], msg], 15)
        
###Гладиаторы!
@rt.callback_query(GladiatorsCF.filter(F.action == "gladiators"))
async def gladiators(callback: CallbackQuery, callback_data: GladiatorsCF, 
                     state: FSMContext, bot_name:str):
    
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return

    user_repo.clear_user_cache(user)
    user = await user_repo.get_user(tg_id=user.tg_id) or user
    await state.update_data(user=user)

    if (user.last_gladiators_bet):
        delta:timedelta = Utils.get_time_delta(user.last_gladiators_bet, 1)
        if (math.floor(delta.total_seconds() / 3600) < 0):
            answer = await bot.send_message(callback.message.chat.id, 
                                            dict.timer_message(user, Utils.timedelta_to_hhmm(delta)), 
                                 parse_mode=ParseMode.HTML)
            await Utils.delete_old_message([answer], 10)
            return

    message = callback.message

    battle:Optional[BattleManager] = game_controller.get_battle(user)
    pending = await get_redis_client().get(GLADIATORS_PENDING_KEY.format(user.tg_id))

    if (pending or (battle and battle.mode == BattleMode.GLADIATORS 
                    and battle.get_bet_gladiator())):
        try:
            await message.delete()
        except:
            pass
        link_message = await send_gladiators_link(message.chat.id, bot_name)
        await Utils.delete_old_message([link_message], 30)
        return

    if (battle and battle.mode == BattleMode.GLADIATORS and battle.phase == BattlePhases.PREPARE):
        intro:str = battle.prepare_battle()
    else:
        intro = await game_controller.prepare_gladiators(user)
        battle = game_controller.get_battle(user)

    try:
        await message.delete()
    except:
        pass

    await bot.send_message(message.chat.id, intro,
                           reply_markup=combat_kb.battle_keyboard(user, battle),
                           parse_mode=ParseMode.HTML)

async def send_gladiators_link(chat_id: int, bot_name: str) -> Message:
    return await bot.send_message(chat_id,
            f"⚔️ <a href='https://t.me/{bot_name}/gladiators?startapp={chat_id}'>Отскребайте с песка прошлых бойцов!</a>",
            link_preview_options=LinkPreviewOptions(
                is_disabled=False,
                prefer_large_media=True,
            ),
            parse_mode=ParseMode.HTML)

###Ставка на гладиатора
@rt.callback_query(GladiatorsCF.filter(F.action == "bet"))
async def gladiators_bet(callback: CallbackQuery, callback_data: GladiatorsCF, 
                         state: FSMContext, bot_name:str):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id or not callback_data.bet):
        return

    battle:Optional[BattleManager] = game_controller.get_battle(user)
    if (not battle or not battle.mode == BattleMode.GLADIATORS 
        or not battle.phase == BattlePhases.PREPARE):
        return

    gladiator_id = callback_data.gladiator_id
    if (type(gladiator_id) is not int or not (0 <= gladiator_id < len(battle.members))):
        return

    if (battle.get_bet_gladiator()):
        return

    user_repo.clear_user_cache(user)
    user = await user_repo.get_user(tg_id=user.tg_id) or user
    await state.update_data(user=user)

    if (user.money < callback_data.bet):
        await callback.message.delete()
        answer = await bot.send_message(callback.message.chat.id, dict.not_enough_money(user),
                            parse_mode=ParseMode.HTML)
        await Utils.delete_old_message([answer], 10)
        return
    
    if (not await user_repo.update(user, money=user.money - callback_data.bet, 
                                   gladiators_bet=user.gladiators_bet + callback_data.bet)):
    
        await bot.send_message(callback.message.chat.id, dict.trash_loto_error, parse_mode=ParseMode.HTML)
        return
    
    battle.members[gladiator_id].bet(callback_data.bet)

    pending = {
        "monster_ids": [m.entity.id for m in battle.members],
        "bet_index": gladiator_id,
        "bet_amount": callback_data.bet,
        "chat_id": callback.message.chat.id,
    }
    await get_redis_client().set(GLADIATORS_PENDING_KEY.format(user.tg_id),
                                 json.dumps(pending), ex=GLADIATORS_PENDING_TTL)

    link = f"https://t.me/{bot_name}/gladiators?startapp={callback.message.chat.id}"
    gladiator = battle.members[gladiator_id]

    try:
        await callback.message.edit_text(
            callback.message.html_text + \
                f"\n\n🎯 Ставка {callback_data.bet}💰 на {gladiator.utf8_icon} " + \
                f"<code>{gladiator.entity.name}</code> принята!" + \
                f"\n⚔️ <a href='{link}'>Теперь на арену!</a>",
            link_preview_options=LinkPreviewOptions(
                is_disabled=False,
                url=link,
                prefer_large_media=True,
            ),
            parse_mode=ParseMode.HTML)

        await Utils.delete_old_message([callback.message], 20)
    except:
        pass