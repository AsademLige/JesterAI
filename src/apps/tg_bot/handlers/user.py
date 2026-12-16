from features.game_engine.data.repository.gino_bot_settings_repository import GinoBotSettingsRepository
from domain.controllers.rights_controller import RightsController
from features.items.items_manager import ItemsManager, ItemActions, get_item_sell_price, get_instance_sell_price
from features.game_engine.data.repository.gino_energy_timer_repository import GinoEnergyTimerRepository
from features.user.data.repository.gino_user_repository import GinoUserRepository
from apps.tg_bot.keyboards.interactive_keyboard import InteractiveKeyboard
from features.notifications.domain.notification_manager import NotificationManager
from features.notifications.data.models.notification_dto import NotificationKind
from features.game_engine.data.models.bot_settings_dto import BotSettings
from features.items.data.models.inventory_item_dto import InventoryItem
from core.consts.dictionary import Dictionary, group_inventory_items
from apps.tg_bot.keyboards.callback_fabrics import InventoryCF, NotificationSettingsCF, PencilTimerCF
from core.utils.text_processing import TextProcessing as tp
from features.user.domain.user_manager import UserManager
from features.achievement.domain.achievement_manager import AchievementManager
from features.user.data.dtos.user_dto import User
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command, StateFilter
from apps.tg_bot.commands import Commands as cn
from aiogram.fsm.context import FSMContext
from core.data.data_base import DataBase
from core.consts.config import Prefs
from core.consts.consts import Consts
from aiogram.enums import ParseMode
from core.utils.utils import Utils
from aiogram.types import Message
from aiogram import Router, F
from typing import List
from aiogram import Bot
import asyncio

prefs = Prefs()
dict = Dictionary()
bot = Bot(token=prefs.bot_token)
interactive_kb = InteractiveKeyboard()
settings_repo = GinoBotSettingsRepository()
repository:GinoUserRepository = GinoUserRepository()
user_mr:UserManager = UserManager(repo=repository, settings_repo=settings_repo)
items_mg:ItemsManager = ItemsManager(repository)
energy_timers = GinoEnergyTimerRepository()
notif_manager = NotificationManager()
db = DataBase()
rt = Router()

member_change_reset_time:int = 24
    
###Попробовать изменить текущий member размер 
@rt.message(StateFilter(None), Command(cn.pencil))
async def pencil_change(message: Message, state: FSMContext):
    await message.delete()

    settings:BotSettings = await settings_repo.get_settings(message.chat.id)

    if (not settings.pencil_enabled):
        denied_message = await bot.send_message(message.chat.id, dict.access_denied(), parse_mode=ParseMode.HTML)
        await Utils.delete_old_message([denied_message], delay=10)
        return

    user: User = await repository.get_user(message.from_user.id)

    result = await user_mr.pencil_change(user, chat_id=message.chat.id)
    msg = result["error"] if ('error' in result) else result["msg"]

    cauldron = (items_mg.find_timer_reset_item(user, ItemActions.pencil_timer_decresc.name)
                if (result.get("timer") and Consts.TIMER_RESET_ITEMS_ENABLED) else None)
    if (cauldron):
        await bot.send_message(message.chat.id, msg,
                               reply_markup=interactive_kb.pencil_timer_reset(user),
                               parse_mode=ParseMode.HTML)
        return

    await bot.send_message(message.chat.id, msg, parse_mode=ParseMode.HTML)


###Сброс таймера /pencil котлом прямо на сообщении о кулдауне
@rt.callback_query(PencilTimerCF.filter(F.action == "reset"))
async def on_pencil_timer_reset(callback: CallbackQuery, callback_data: PencilTimerCF):
    if (callback_data.user_id != callback.from_user.id):
        return

    await callback.answer()

    user: User = await repository.get_user(callback.from_user.id)
    cauldron = items_mg.find_timer_reset_item(user, ItemActions.pencil_timer_decresc.name)
    if (not cauldron) or (not await items_mg.consume_timer_reset_item(
            user, cauldron, ItemActions.pencil_timer_decresc.name)):
        answer = await bot.send_message(callback.message.chat.id,
                                        "⏱️ Котёл не списался: попробуй применить его из инвентаря",
                                        parse_mode=ParseMode.HTML)
        await Utils.delete_old_message([answer], 10)
        return

    result = await user_mr.pencil_change(user, chat_id=callback.message.chat.id)
    msg = result["error"] if ('error' in result) else result["msg"]

    try:
        await callback.message.delete()
    except:
        pass

    answer = await bot.send_message(callback.message.chat.id, msg, parse_mode=ParseMode.HTML)
    await Utils.delete_old_message([answer], 60)
        

###Получение информации о пользователе
@rt.message(StateFilter(None), Command(cn.me))
async def user_information(message: Message, 
                           state: FSMContext):
    await message.delete()

    settings:BotSettings = await settings_repo.get_settings(message.chat.id)
    if (not settings.me_enabled):
        denied_message = await bot.send_message(message.chat.id, dict.access_denied(), parse_mode=ParseMode.HTML)
        await Utils.delete_old_message([denied_message], delay=10)
        return
    
    user: User = await repository.get_user(message.from_user.id)
    ###Восстановлением энергии занимается API, своего кэша у бота нет —
    ###значение перечитывается, иначе профиль отстаёт от мини-игр
    await repository.refresh_energy(user)
    await state.update_data(user=user)

    ###Срок восстановления энергии лежит в базе — читаем напрямую,
    ###без запроса в API через Redis
    restore_at = await energy_timers.get_restore_at(user.tg_id)

    result = await user_mr.get_menu(user, message.chat.id, restore_at,
                                    achievements=await AchievementManager().summary(user))

    answer = await bot.send_message(message.chat.id, result["msg"],
                         reply_markup=interactive_kb.user_information_buttons(user),
                         parse_mode=ParseMode.HTML)
    
    await Utils.delete_old_message([answer], 60)

###Настройки уведомлений: экран переживает /me-сообщение, поэтому отправляется
###отдельным сообщением без автоудаления — иначе кнопки исчезнут под руками
@rt.callback_query(NotificationSettingsCF.filter(F.action == "open"))
async def on_notification_settings_open(callback: CallbackQuery, callback_data: NotificationSettingsCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return

    settings = await notif_manager.get_settings(user.tg_id)

    try:
        await callback.message.delete()
    except Exception:
        pass

    await bot.send_message(callback.message.chat.id, dict.notification_settings(),
                           reply_markup=interactive_kb.notification_settings_buttons(settings, user.tg_id),
                           parse_mode=ParseMode.HTML)
    await callback.answer()

###Переключение одного уведомления
@rt.callback_query(NotificationSettingsCF.filter(F.action == "toggle"))
async def on_notification_settings_toggle(callback: CallbackQuery, callback_data: NotificationSettingsCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return

    try:
        kind = NotificationKind(callback_data.kind)
    except ValueError:
        await callback.answer()
        return

    settings = await notif_manager.get_settings(user.tg_id)
    await notif_manager.set_flag(user.tg_id, kind, not settings.enabled(kind))
    settings = await notif_manager.get_settings(user.tg_id)

    await callback.message.edit_reply_markup(
        reply_markup=interactive_kb.notification_settings_buttons(settings, user.tg_id))
    await callback.answer()

###Включить/выключить все уведомления одной кнопкой
@rt.callback_query(NotificationSettingsCF.filter(F.action == "all"))
async def on_notification_settings_all(callback: CallbackQuery, callback_data: NotificationSettingsCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return

    settings = await notif_manager.get_settings(user.tg_id)
    await notif_manager.set_all(user.tg_id, not settings.all_enabled())
    settings = await notif_manager.get_settings(user.tg_id)

    await callback.message.edit_reply_markup(
        reply_markup=interactive_kb.notification_settings_buttons(settings, user.tg_id))
    await callback.answer()

###Возврат из настроек в /me
@rt.callback_query(NotificationSettingsCF.filter(F.action == "back"))
async def on_notification_settings_back(callback: CallbackQuery, callback_data: NotificationSettingsCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return

    if (state_data["user"].tg_id != callback_data.user_id):
        return

    user: User = await repository.get_user(callback.from_user.id)
    await repository.refresh_energy(user)
    await state.update_data(user=user)

    restore_at = await energy_timers.get_restore_at(user.tg_id)
    result = await user_mr.get_menu(user, callback.message.chat.id, restore_at,
                                    achievements=await AchievementManager().summary(user))

    await callback.message.edit_text(result["msg"],
                                     reply_markup=interactive_kb.user_information_buttons(user),
                                     parse_mode=ParseMode.HTML)
    await callback.answer()

###Открытие инвентаря
@rt.callback_query(InventoryCF.filter(F.action == "inventory"))
async def on_inventory_open(callback: CallbackQuery, callback_data: InventoryCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return

    await callback.message.edit_text(dict.user_inventory(user, callback_data.page),
                                        reply_markup=interactive_kb.inventory_items(user, callback_data.page),
                                         parse_mode=ParseMode.HTML)
    
###Выбор предмета в инвентаре
@rt.callback_query(InventoryCF.filter(F.action == "inventory_choice"))
async def on_inventory_item_select(callback: CallbackQuery, callback_data: InventoryCF, state: FSMContext):
    try:
        state_data = await state.get_data()
        if (not 'user' in state_data): return
        user: User = state_data["user"]
    
        if (user.tg_id != callback_data.user_id):
            return

        await callback.answer()
        
        entries = group_inventory_items(user.inventory)
        if callback_data.instance_id is not None:
            item:InventoryItem = next((p for p in entries if p.instance_id == callback_data.instance_id), None)
        else:
            item:InventoryItem = next((p for p in entries
                                       if p.id == callback_data.item_id and p.instance_id is None), None)
    
        await state.update_data(item=item)
        await callback.message.edit_text(dict.inventory_item_info(item),
                                            reply_markup=interactive_kb.item_keyboard(user, item, callback_data.quantity),
                                            parse_mode=ParseMode.HTML)  
    except:
        pass

###Продажа предмета
@rt.callback_query(InventoryCF.filter(F.action == "sell_item"))
async def on_item_sell(callback: CallbackQuery, callback_data: InventoryCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return

    item:InventoryItem = state_data["item"]
    meta = item.meta or {}
    instance_ids = meta.get("instance_ids")

    if instance_ids:
        sell_price = 0
        sell_status = False
        for instance_id, weight in zip(instance_ids, meta.get("weights") or []):
            price = get_instance_sell_price(item, weight)
            if await repository.user_sell_item_transaction(user, item.id, price, 1, instance_id=instance_id):
                sell_price += price
                sell_status = True
    else:
        sell_price = get_item_sell_price(item, callback_data.quantity)
        sell_status = await repository.user_sell_item_transaction(user, item.id, sell_price, callback_data.quantity)

    sell_message = None
    if (sell_status):
        await callback.message.delete()
        sell_message = await bot.send_message(callback.message.chat.id, dict.inventory_sell(sell_price), parse_mode=ParseMode.HTML)
    

    await Utils.delete_old_message([callback.message, sell_message],10)
    
###Применение предмета на себя
@rt.callback_query(InventoryCF.filter(F.action == "use_myself"))
async def on_item_use_myself(callback: CallbackQuery, callback_data: InventoryCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return

    item:InventoryItem = state_data["item"]
    use_status:str = await items_mg.use_item(user, item, quantity=callback_data.quantity,
                                             chat_id=callback.message.chat.id)
    
    if (use_status):
        await callback.message.delete()
        await bot.send_message(callback.message.chat.id, use_status, parse_mode=ParseMode.HTML)

    await Utils.delete_old_message([callback.message],5)

###Выбор цели для использования предмета
@rt.callback_query(InventoryCF.filter(F.action == "select_target"))
async def on_item_target_select(callback: CallbackQuery, callback_data: InventoryCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return
    
    chat_id:int = callback.message.chat.id
    users: List[User] = await repository.get_users(chat_id)
    still_in_chat = await asyncio.gather(*[RightsController.check_is_member(chat_id, cand.tg_id) for cand in users])
    users = [cand for cand, present in zip(users, still_in_chat) if present]

    await callback.message.edit_text(dict.select_target,
                                        reply_markup=interactive_kb.select_target(users, user, quantity=callback_data.quantity),
                                        parse_mode=ParseMode.HTML)

###Цель выбрана, применяем на нее предмет
@rt.callback_query(InventoryCF.filter(F.action == "inventory_target_selected"))
async def on_item_target_selected(callback: CallbackQuery, callback_data: InventoryCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return
    
    target: User = await repository.get_user(id=callback_data.item_id)
    if (not target) or (not await RightsController.check_is_member(callback.message.chat.id, target.tg_id)):
        await callback.answer()
        denied_message = await bot.send_message(callback.message.chat.id, dict.target_left_chat, parse_mode=ParseMode.HTML)
        await Utils.delete_old_message([denied_message], 10)
        return

    item:InventoryItem = state_data["item"]
    use_status:str = await items_mg.use_item(user, item, target, quantity=callback_data.quantity,
                                             chat_id=callback.message.chat.id)

    if (use_status):
        await callback.message.delete()
        await bot.send_message(callback.message.chat.id, use_status, parse_mode=ParseMode.HTML)

    await Utils.delete_old_message([callback.message],5)

###Отмена выбора цели
@rt.callback_query(InventoryCF.filter(F.action == "target_select_cancel"))
async def on_target_select_cancel(callback: CallbackQuery, callback_data: InventoryCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return
    
    user: User = state_data["user"]
    await callback.message.edit_text(dict.user_inventory(user, callback_data.page),
                                        reply_markup=interactive_kb.inventory_items(user, callback_data.page),
                                        parse_mode=ParseMode.HTML)
    
###Закрытие /me
@rt.callback_query(InventoryCF.filter(F.action == "me_close"))
async def on_me_exit(callback: CallbackQuery, callback_data: InventoryCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'user' in state_data): return
    user: User = state_data["user"]

    if (user.tg_id != callback_data.user_id):
        return
    
    await callback.message.delete()

            