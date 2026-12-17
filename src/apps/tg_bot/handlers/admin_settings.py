from features.game_engine.data.repository.gino_bot_settings_repository import GinoBotSettingsRepository
from features.game_engine.data.models.bot_settings_dto import BotSettings
from features.user.data.repository.gino_user_repository import GinoUserRepository
from features.store.data.repository.gino_store_repository import GinoStoreRepository
from apps.tg_bot.keyboards.system_keyboard import SystemKeyboard, ADMIN_TOGGLE_FIELDS
from apps.tg_bot.keyboards.callback_fabrics import AdminSettingsCF, AdminRaidCF, AdminSpawnCF, JobsCF
from features.raid.domain.raid_manager import RaidManager
from domain.controllers.rights_controller import RightsController
from features.user.data.dtos.user_dto import User
from features.items.data.models.base_item_dto import BaseItem
from core.services.apscheduler.scheduler_main import Scheduler
from apps.tg_bot.states.system import AdminSettings
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command, StateFilter
from apps.tg_bot.commands import Commands as cn
from core.consts.dictionary import Dictionary
from core.consts.consts import Consts
from core.consts.config import Prefs
from core.utils.broadcast_scope import BroadcastScope
from aiogram.fsm.context import FSMContext
from aiogram.enums import ParseMode
from apscheduler.job import Job
from typing import List, Optional
from html import escape
import asyncio

from aiogram import Router, F


dict = Dictionary()
system_kb = SystemKeyboard()
user_repo = GinoUserRepository()
store_repo = GinoStoreRepository()
settings_repo = GinoBotSettingsRepository()
prefs = Prefs()
rt = Router()

ADMIN_MENU_TEXT:str = "<blockquote>🛠 Панель управления бота</blockquote>\n"\
                      "🗑 <b>Сброс кэша</b> - очистит кэши пользователей, настроек чатов и магазина\n"\
                      "💬 <b>Настройки чатов</b> - включение/выключение событий и фич по чатам\n"\
                      "📅 <b>События</b> - список запланированных задач и их вызов\n"\
                      "<b>Рейд</b> - запуск, завершение и лечение босса\n"\
                      "🎁 <b>Спавнер предметов</b> - выдать игроку этого чата любой предмет каталога"


def admin_menu_text() -> str:
    """Главное меню с состоянием DEBUG из .env: включённый режим ограничивает
    команды панели текущим чатом, поэтому переключатель виден прямо здесь."""
    icon:str = "✅" if prefs.debug else "❌"
    return f"{ADMIN_MENU_TEXT}\n🐞 <b>DEBUG</b> {icon}"


def chat_settings_text(settings: BotSettings) -> str:
    text:str = f"<blockquote>💬 {settings.alias or 'Unnamed'}</blockquote>\n"\
               f"<code>chat_id: {settings.chat_id}</code>\n\n"
    
    for field, title in ADMIN_TOGGLE_FIELDS:
        icon:str = "✅" if getattr(settings, field) else "❌"
        text += f"{icon} {title}\n"

    return text


def spawn_user_name(user: User) -> str:
    return escape(user.tg_name or str(user.tg_id), quote=False)


def spawn_items_text(target: User) -> str:
    return ("<blockquote>🎁 Спавнер предметов</blockquote>\n"\
            f"Игрок: <b>{spawn_user_name(target)}</b>\n\n"\
            "<b>Какой предмет выдать?</b>")


def spawn_quantity_text(target: User, item: BaseItem) -> str:
    label:str = f"{item.utf8_icon or ''} {item.title or item.id}".strip()
    title:str = escape(label, quote=False)

    return ("<blockquote>🎁 Спавнер предметов</blockquote>\n"\
            f"Игрок: <b>{spawn_user_name(target)}</b>\n"\
            f"Предмет: <b>{title}</b>\n\n"\
            "<b>Сколько штук выдать?</b>")


async def is_authorized(callback: CallbackQuery) -> bool:
    if (await user_repo.is_admin(callback.from_user.id)): return True
    await callback.answer("⛔️ Не по масти тебе такие кнопки жать...", show_alert=True)
    return False

###Главное меню настроек
@rt.message(StateFilter(None), Command(cn.admin))
async def open_admin_panel(message: Message, state: FSMContext):
    if (not await user_repo.is_admin(message.from_user.id)):
        await message.answer("Не по масти тебе такие команды мне давать... ")
        return

    await state.set_state(AdminSettings.main)
    await message.answer(admin_menu_text(),
                         reply_markup=system_kb.admin_main_menu(),
                         parse_mode=ParseMode.HTML)

###Сброс кэша пользователей, настроек и магазина
@rt.callback_query(AdminSettingsCF.filter(F.action == "cache_reset"))
async def reset_cache(callback: CallbackQuery):
    if (not await is_authorized(callback)): return

    user_repo.clear_cache()
    store_repo.clear_cache()
    settings_repo.clear_cache()

    await callback.answer("🟢 Кэш очищен!", show_alert=True)

###Состояние DEBUG из .env: переключается только файлом, панель его показывает
@rt.callback_query(AdminSettingsCF.filter(F.action == "debug"))
async def show_debug_state(callback: CallbackQuery):
    if (not await is_authorized(callback)): return

    mode = "включён: команды панели работают только в этом чате" if prefs.debug \
        else "выключен: рассылки уходят во все чаты"
    await callback.answer(f"🐞 DEBUG — {mode}.\nЗначение берётся из .env дев-стенда.",
                          show_alert=True)

###Список чатов с настройками
@rt.callback_query(AdminSettingsCF.filter(F.action == "chat_list"))
async def show_chat_list(callback: CallbackQuery, state: FSMContext):
    if (not await is_authorized(callback)): return

    settings:List[BotSettings] = await settings_repo.get_all()
    if (not settings):
        await callback.answer("❌ Чаты с настройками не найдены", show_alert=True)
        return

    await state.set_state(AdminSettings.chat_list)
    await callback.message.edit_text("<blockquote>💬 Выбери чат для настройки</blockquote>",
                                     reply_markup=system_kb.admin_chat_list(settings),
                                     parse_mode=ParseMode.HTML)

###Меню вкл/выкл фич конкретного чата
@rt.callback_query(AdminSettingsCF.filter(F.action == "chat_choice"))
async def show_chat_toggles(callback: CallbackQuery, callback_data: AdminSettingsCF, state: FSMContext):
    if (not await is_authorized(callback)): return

    settings:BotSettings = await settings_repo.get_settings(callback_data.chat_id)
    if (not settings):
        await callback.answer(dict.error, show_alert=True)
        return

    await state.set_state(AdminSettings.chat_edit)
    await callback.message.edit_text(chat_settings_text(settings),
                                     reply_markup=system_kb.admin_chat_toggles(settings),
                                     parse_mode=ParseMode.HTML)

###Переключение настройки чата
@rt.callback_query(AdminSettingsCF.filter(F.action == "toggle"))
async def toggle_chat_setting(callback: CallbackQuery, callback_data: AdminSettingsCF):
    if (not await is_authorized(callback)): return

    toggle_fields:List[str] = [field for field, _ in ADMIN_TOGGLE_FIELDS]
    if (callback_data.field not in toggle_fields):
        await callback.answer("❌ Неизвестная настройка", show_alert=True)
        return

    settings:BotSettings = await settings_repo.get_settings(callback_data.chat_id)
    if (not settings):
        await callback.answer(dict.error, show_alert=True)
        return

    new_value:bool = not getattr(settings, callback_data.field)
    if (not await settings_repo.update_settings_by_chat_id(callback_data.chat_id,
                                                           {callback_data.field: new_value})):
        await callback.answer(dict.error, show_alert=True)
        return

    settings = await settings_repo.get_settings(callback_data.chat_id)
    await callback.message.edit_text(chat_settings_text(settings),
                                     reply_markup=system_kb.admin_chat_toggles(settings),
                                     parse_mode=ParseMode.HTML)

###Список запланированных задач (событий)
@rt.callback_query(AdminSettingsCF.filter(F.action == "jobs"))
async def show_jobs(callback: CallbackQuery, state: FSMContext):
    if (not await is_authorized(callback)): return

    jobs: List[Job] = Scheduler.get_current_instance().core.get_jobs()
    jobs_text:str = "<blockquote>📅 Запланированные задачи</blockquote>\n"

    for job in jobs:
        jobs_text += f"<blockquote>📅 Задача - {job.id};</blockquote>\n"\
        f"<b>Триггер:</b> <code>{job.trigger}</code>;\n"\
        f"<b>Следующий запуск:</b> <code>{job.next_run_time}</code>\n\n"

    await state.set_state(AdminSettings.jobs)
    await callback.message.edit_text(jobs_text,
                                     reply_markup=system_kb.jobs_list_button(jobs),
                                     parse_mode=ParseMode.HTML)

###Управление задачей (выбор / вызов / назад)
@rt.callback_query(AdminSettings.jobs, JobsCF.filter())
async def evaluate_job(callback: CallbackQuery, callback_data: JobsCF, state: FSMContext):
    if (not await is_authorized(callback)): return

    if (callback_data.action == "choice"):
        await state.update_data(job_id=callback_data.job_id)
        await callback.message.edit_text(f"📅 <b>Задача</b> - <code>{callback_data.job_id}</code>",
                                         reply_markup=system_kb.job_edit_button_list(),
                                         parse_mode=ParseMode.HTML)
    elif (callback_data.action == "trigger"):
        state_data = await state.get_data()

        scheduler = Scheduler.get_current_instance()
        job: Job = scheduler.core.get_job(state_data["job_id"])

        if job:
            ###В DEBUG-режиме задача рассылает только в чат с панелью
            with BroadcastScope.only(callback.message.chat.id):
                # Проверяем, является ли функция асинхронной
                if asyncio.iscoroutinefunction(job.func):
                    # Запускаем асинхронную функцию с её оригинальными аргументами
                    await job.func(*job.args, **job.kwargs)
                else:
                    # Запускаем обычную синхронную функцию
                    job.func(*job.args, **job.kwargs)

            await callback.answer("🟢 Задача успешно выполнена напрямую!", show_alert=True)
        else:
            await callback.answer("❌ Задача не найдена", show_alert=True)

        await show_main_menu(callback, state)
    elif (callback_data.action == "back"):
        await show_main_menu(callback, state)

async def render_raid_menu(callback: CallbackQuery, state: FSMContext, notice: str = ""):
    manager = RaidManager()
    run = await manager.raids.get_active_run()
    text = "<blockquote><b>Управление рейдом</b></blockquote>\n"
    if notice:
        text += f"{escape(notice, quote=False)}\n\n"
    if run is None:
        text += "Активного рейда нет."
    else:
        monsters = await manager.monsters.get_monsters_by_ids([run.monster_id])
        name = monsters[0].name if monsters else f"Монстр #{run.monster_id}"
        healing = "использовано" if run.healed else "ещё не использовано"
        status = "идёт" if run.is_open else "время вышло, ожидает завершения"
        text += (
            f"<b>{escape(name, quote=False)}</b>\n"
            f"Рейд #{run.id}: {status}\n"
            f"Здоровье: <b>{run.current_hp:,} / {run.max_hp:,}</b>\n"
            f"Участников: {await manager.raids.count_participants(run.id)}\n"
            f"Окончание: <code>{run.deadline:%d.%m.%Y %H:%M}</code>\n"
            f"Одноразовое лечение: {healing}."
        )
    markup = system_kb.admin_raid_menu(run)
    await state.set_state(AdminSettings.main)
    if callback.message.html_text != text or callback.message.reply_markup != markup:
        await callback.message.edit_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)


@rt.callback_query(AdminSettingsCF.filter(F.action == "raid"))
async def show_raid(callback: CallbackQuery, state: FSMContext):
    if not await is_authorized(callback):
        return
    await callback.answer()
    await render_raid_menu(callback, state)


@rt.callback_query(AdminRaidCF.filter())
async def manage_raid(callback: CallbackQuery, callback_data: AdminRaidCF, state: FSMContext):
    if not await is_authorized(callback):
        return
    action = callback_data.action
    if action not in ("spawn", "victory", "finish", "heal"):
        await callback.answer("Неизвестное действие", show_alert=True)
        return

    manager = RaidManager()
    run = await manager.raids.get_active_run()
    if callback_data.run_id != (run.id if run else None):
        await callback.answer("Рейд уже изменился. Панель обновлена.", show_alert=True)
        await render_raid_menu(callback, state)
        return

    if action == "spawn" and run is not None and run.is_open:
        await callback.answer("Сначала завершите текущий рейд.", show_alert=True)
        return
    if action in ("victory", "finish", "heal") and run is None:
        await callback.answer("Активного рейда нет.", show_alert=True)
        return

    if action == "spawn":
        text = "Запустить новый рейд по текущим настройкам? Объявление уйдёт в чаты."
    elif action == "victory":
        text = (
            f"Завершить рейд #{run.id} победой?\n\n"
            "Босс будет повержен, участники получат обычные награды. "
            "Сложность следующего рейда пересчитается по правилу победы. "
            "Итоги с уроном участников уйдут в чаты."
        )
    elif action == "finish":
        text = (
            f"Завершить рейд #{run.id} поражением?\n\n"
            "Наград и штрафа не будет. Сложность следующего рейда пересчитается "
            "по правилу неудачного рейда. Объявление уйдёт в чаты."
        )
    else:
        if not run.is_open or run.healed or run.current_hp >= run.max_hp:
            await callback.answer("Лечение недоступно: рейд закрыт, босс здоров или уже лечился.", show_alert=True)
            await render_raid_menu(callback, state)
            return
        config = await manager.raids.get_config()
        if config is None:
            await callback.answer("Настройки рейда недоступны.", show_alert=True)
            return
        amount = min(config.heal_amount(run.max_hp), run.max_hp - run.current_hp)
        text = (
            f"Полечить босса рейда #{run.id} на {amount:,} здоровья?\n\n"
            "Это использует единственное лечение за рейд, включая автоматическое. "
            "Порог урона и времени не проверяется. Объявление уйдёт в чаты."
        )

    if prefs.debug:
        text += "\n\n🐞 Режим отладки: объявление уйдёт только в этот чат."

    await callback.answer()
    if not callback_data.confirmed:
        markup = system_kb.admin_raid_confirm(action, callback_data.run_id)
        if callback.message.html_text != text or callback.message.reply_markup != markup:
            await callback.message.edit_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
        return

    ###В DEBUG-режиме объявление рейда уходит только в чат с панелью
    with BroadcastScope.only(callback.message.chat.id):
        if action == "spawn":
            result = await manager.spawn()
            notice = f"Рейд #{result.id} запущен." if result else "Не удалось запустить рейд. Проверьте настройки и наличие босса."
        elif action == "victory":
            result = await manager.kill(run.id)
            notice = f"Рейд #{result.id} завершён победой." if result else "Рейд уже закрыт или завершение не удалось."
        elif action == "finish":
            result = await manager.expire(run, force=True)
            notice = f"Рейд #{result.id} завершён без наград." if result else "Рейд уже закрыт или завершение не удалось."
        else:
            result = await manager.heal(run.id)
            notice = f"Босс восстановил {result.heal_amount:,} здоровья." if result else "Лечение не выполнено: состояние рейда изменилось или произошла ошибка."
    await render_raid_menu(callback, state, notice)


###Спавнер предметов: список игроков текущего чата
@rt.callback_query(AdminSettingsCF.filter(F.action == "spawn"))
async def show_spawn_users(callback: CallbackQuery, state: FSMContext):
    if (not await is_authorized(callback)): return

    chat_id:int = callback.message.chat.id
    users:List[User] = await user_repo.get_users(chat_id)
    still_in_chat = await asyncio.gather(*[RightsController.check_is_member(chat_id, cand.tg_id) for cand in users])
    users = [cand for cand, present in zip(users, still_in_chat) if present]

    if (not users):
        await callback.answer("❌ В этом чате нет игроков", show_alert=True)
        return

    await state.set_state(AdminSettings.spawn_users)
    await callback.message.edit_text("<blockquote>🎁 Спавнер предметов</blockquote>\n"\
                                     "<b>Кому выдать предмет?</b>",
                                     reply_markup=system_kb.admin_spawn_user_list(users),
                                     parse_mode=ParseMode.HTML)

###Спавнер: игрок выбран, открываем каталог предметов
@rt.callback_query(AdminSpawnCF.filter(F.action == "user"))
async def choose_spawn_user(callback: CallbackQuery, callback_data: AdminSpawnCF, state: FSMContext):
    if (not await is_authorized(callback)): return

    target:Optional[User] = await user_repo.get_user(id=callback_data.user_id)
    if (not target):
        await callback.answer("❌ Игрок не найден", show_alert=True)
        return

    await answer_spawn(callback, await render_spawn_items(callback, state, target))

async def render_spawn_items(callback: CallbackQuery, state: FSMContext,
                             target: User, page:int = 1) -> bool:
    items:List[BaseItem] = await user_repo.get_all_items()
    if (not items):
        return False

    await state.set_state(AdminSettings.spawn_items)
    await callback.message.edit_text(spawn_items_text(target),
                                     reply_markup=system_kb.admin_spawn_item_list(target, items, page),
                                     parse_mode=ParseMode.HTML)
    return True

###Каталог пуст: вместо обновления сообщения показываем алерт
async def answer_spawn(callback: CallbackQuery, rendered:bool):
    if (rendered):
        await callback.answer()
    else:
        await callback.answer("❌ Каталог предметов пуст", show_alert=True)

###Спавнер: листаем каталог, выбираем предмет и выдаём
@rt.callback_query(AdminSpawnCF.filter())
async def manage_spawn(callback: CallbackQuery, callback_data: AdminSpawnCF, state: FSMContext):
    if (not await is_authorized(callback)): return

    target:Optional[User] = await user_repo.get_user(id=callback_data.user_id)
    if (not target):
        await callback.answer("❌ Игрок не найден, выбери заново", show_alert=True)
        return

    if (callback_data.action == "items"):
        await answer_spawn(callback, await render_spawn_items(callback, state, target, callback_data.page))
        return

    if (callback_data.action not in ("item", "give")):
        await callback.answer("❌ Неизвестное действие", show_alert=True)
        return

    item:Optional[BaseItem] = await user_repo.get_item_by_id(callback_data.item_id)
    if (not item):
        await callback.answer("❌ Предмет не найден", show_alert=True)
        await render_spawn_items(callback, state, target, callback_data.page)
        return

    if (callback_data.action == "item"):
        await callback.answer()
        await callback.message.edit_text(spawn_quantity_text(target, item),
                                         reply_markup=system_kb.admin_spawn_quantity(target, item, callback_data.page),
                                         parse_mode=ParseMode.HTML)
    elif (callback_data.action == "give"):
        if (callback_data.quantity not in Consts.ADMIN_SPAWN_QUANTITIES):
            await callback.answer("❌ Неожиданное количество", show_alert=True)
            return

        if (not await user_repo.user_item_transaction(target, item, callback_data.quantity)):
            await callback.answer("❌ Не удалось выдать предмет", show_alert=True)
            return

        await callback.answer(f"🟢 {target.tg_name or target.tg_id} получает "
                              f"{callback_data.quantity} × {item.title}", show_alert=True)
        await render_spawn_items(callback, state, target, callback_data.page)


###Возврат в главное меню
async def show_main_menu(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminSettings.main)
    await callback.message.edit_text(admin_menu_text(),
                                     reply_markup=system_kb.admin_main_menu(),
                                     parse_mode=ParseMode.HTML)

###Возврат в главное меню
@rt.callback_query(AdminSettingsCF.filter(F.action == "back"))
async def admin_back(callback: CallbackQuery, state: FSMContext):
    if (not await is_authorized(callback)): return

    await show_main_menu(callback, state)

###Выход и очистка состояния
@rt.callback_query(AdminSettingsCF.filter(F.action == "exit"))
async def admin_exit(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.delete()
