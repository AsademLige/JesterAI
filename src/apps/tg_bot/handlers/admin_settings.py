from features.game_engine.data.repository.gino_bot_settings_repository import GinoBotSettingsRepository
from features.game_engine.data.models.bot_settings_dto import BotSettings
from features.user.data.repository.gino_user_repository import GinoUserRepository
from features.store.data.repository.gino_store_repository import GinoStoreRepository
from apps.tg_bot.keyboards.system_keyboard import SystemKeyboard, ADMIN_TOGGLE_FIELDS
from apps.tg_bot.keyboards.callback_fabrics import AdminSettingsCF, AdminRaidCF, JobsCF
from features.raid.domain.raid_manager import RaidManager
from core.services.apscheduler.scheduler_main import Scheduler
from apps.tg_bot.states.system import AdminSettings
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command, StateFilter
from apps.tg_bot.commands import Commands as cn
from core.consts.dictionary import Dictionary
from aiogram.fsm.context import FSMContext
from aiogram.enums import ParseMode
from apscheduler.job import Job
from typing import List
from html import escape
import asyncio

from aiogram import Router, F


dict = Dictionary()
system_kb = SystemKeyboard()
user_repo = GinoUserRepository()
store_repo = GinoStoreRepository()
settings_repo = GinoBotSettingsRepository()
rt = Router()

ADMIN_MENU_TEXT:str = "<blockquote>🛠 Панель управления бота</blockquote>\n"\
                      "🗑 <b>Сброс кэша</b> - очистит кэши пользователей, настроек чатов и магазина\n"\
                      "💬 <b>Настройки чатов</b> - включение/выключение событий и фич по чатам\n"\
                      "📅 <b>События</b> - список запланированных задач и их вызов\n"\
                      "<b>Рейд</b> - запуск, завершение и лечение босса"


def chat_settings_text(settings: BotSettings) -> str:
    text:str = f"<blockquote>💬 {settings.alias or 'Unnamed'}</blockquote>\n"\
               f"<code>chat_id: {settings.chat_id}</code>\n\n"
    
    for field, title in ADMIN_TOGGLE_FIELDS:
        icon:str = "✅" if getattr(settings, field) else "❌"
        text += f"{icon} {title}\n"

    return text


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
    await message.answer(ADMIN_MENU_TEXT,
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

    await callback.answer()
    if not callback_data.confirmed:
        markup = system_kb.admin_raid_confirm(action, callback_data.run_id)
        if callback.message.html_text != text or callback.message.reply_markup != markup:
            await callback.message.edit_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
        return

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


###Возврат в главное меню
async def show_main_menu(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminSettings.main)
    await callback.message.edit_text(ADMIN_MENU_TEXT,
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
