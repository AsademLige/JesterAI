from apps.tg_bot.keyboards.callback_fabrics import HelpCF, JobsCF, AdminSettingsCF, AdminRaidCF, AdminSpawnCF
from features.items.data.models.base_item_dto import BaseItem
from features.user.data.dtos.user_dto import User
from features.raid.data.models.raid_dto import RaidRun
from features.game_engine.data.models.bot_settings_dto import BotSettings
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import InlineKeyboardMarkup
from core.consts.consts import Consts
from core.consts.dictionary import HELP_SECTIONS, Dictionary, inventory_page_bounds
from core.consts.config import Prefs
from apscheduler.job import Job
from typing import List, Optional

prefs = Prefs()
dict = Dictionary()

###Сколько символов названия предмета помещается в кнопке спавнера
SPAWN_ITEM_TITLE_LENGTH = 24

###Поля BotSettings, доступные для вкл/выкл в админ-панели
ADMIN_TOGGLE_FIELDS:List[tuple] = [
    ("maintenance_enabled", "🚧 Техработы"),
    ("events_enabled", "📅 События"),
    ("me_enabled", "ℹ️ /me"),
    ("hub_enabled", "🪧 /hub"),
    ("pencil_enabled", "🍆 /pencil"),
    ("gamba_house_enabled", "🎰 /gamba_house"),
]

class SystemKeyboard():
    def __init__(self):
        pass

    def help_btns(self) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()

        for action, title, _ in HELP_SECTIONS:
            builder.button(text=title,
                callback_data=HelpCF(action=action))

        builder.button(text=dict.exit,
            callback_data=HelpCF(action="exit"))

        builder.adjust(2)

        return builder.as_markup()
    
    def help_section_btns(self) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()

        builder.button(text=dict.back,
            callback_data=HelpCF(action="menu"))

        builder.button(text=dict.exit,
            callback_data=HelpCF(action="exit"))

        builder.adjust(2)

        return builder.as_markup()

    def jobs_list_button(self, jobs: List[Job]) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()

        for job in jobs:
            builder.button(text=job.id,
                callback_data=JobsCF(action="choice", job_id=job.id))
            
        builder.button(text=dict.back,
            callback_data=JobsCF(action="back"))
        
        builder.adjust(2)
        
        return builder.as_markup()
    
    def job_edit_button_list(self) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()

        builder.button(text=dict.trigger,
            callback_data=JobsCF(action="trigger"))

        builder.button(text=dict.back,
            callback_data=JobsCF(action="back"))
        
        builder.adjust(2)
        
        return builder.as_markup()
    
    def admin_main_menu(self) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()

        builder.button(text="🗑 Сброс кэша",
            callback_data=AdminSettingsCF(action="cache_reset"))

        builder.button(text="💬 Настройки чатов",
            callback_data=AdminSettingsCF(action="chat_list"))

        builder.button(text="📅 События",
            callback_data=AdminSettingsCF(action="jobs"))

        builder.button(text="Рейд",
            callback_data=AdminSettingsCF(action="raid"))

        builder.button(text="🎁 Спавнер предметов",
            callback_data=AdminSettingsCF(action="spawn"))

        builder.button(text=f"🐞 DEBUG: {'✅' if prefs.debug else '❌'}",
            callback_data=AdminSettingsCF(action="debug"))

        builder.button(text=dict.exit,
            callback_data=AdminSettingsCF(action="exit"))
        
        builder.adjust(1)
        
        return builder.as_markup()

    def admin_raid_menu(self, run: Optional[RaidRun]) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()
        if run is None or not run.is_open:
            builder.button(text="Запустить новый рейд",
                callback_data=AdminRaidCF(action="spawn", run_id=run.id if run else None))
        if run is not None:
            builder.button(text="Завершить победой",
                callback_data=AdminRaidCF(action="victory", run_id=run.id))
            builder.button(text="Завершить поражением",
                callback_data=AdminRaidCF(action="finish", run_id=run.id))
            if run.is_open and not run.healed and run.current_hp < run.max_hp:
                builder.button(text="Полечить босса",
                    callback_data=AdminRaidCF(action="heal", run_id=run.id))
        builder.button(text="Обновить", callback_data=AdminSettingsCF(action="raid"))
        builder.button(text=dict.back, callback_data=AdminSettingsCF(action="back"))
        builder.adjust(1)
        return builder.as_markup()

    def admin_raid_confirm(self, action: str, run_id: Optional[int]) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()
        builder.button(text="Подтвердить",
            callback_data=AdminRaidCF(action=action, run_id=run_id, confirmed=True))
        builder.button(text="Отмена", callback_data=AdminSettingsCF(action="raid"))
        builder.adjust(2)
        return builder.as_markup()
    
    def admin_chat_list(self, settings: List[BotSettings]) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()

        for chat_settings in settings:
            builder.button(text=f"{chat_settings.alias or 'Unnamed'} ({chat_settings.chat_id})",
                callback_data=AdminSettingsCF(action="chat_choice", chat_id=chat_settings.chat_id))
            
        builder.button(text=dict.back,
            callback_data=AdminSettingsCF(action="back"))
        
        builder.adjust(1)
        
        return builder.as_markup()
    
    def admin_chat_toggles(self, settings: BotSettings) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()

        for field, title in ADMIN_TOGGLE_FIELDS:
            icon:str = "✅" if getattr(settings, field) else "❌"
            builder.button(text=f"{icon} {title}",
                callback_data=AdminSettingsCF(action="toggle",
                                              chat_id=settings.chat_id,
                                              field=field))
            
        builder.button(text="💬 Список чатов",
            callback_data=AdminSettingsCF(action="chat_list"))

        builder.button(text=dict.exit,
            callback_data=AdminSettingsCF(action="exit"))
        
        builder.adjust(1)
        
        return builder.as_markup()

    def __spawn_item_label(self, index:int, item:BaseItem) -> str:
        title:str = item.title or f"#{item.id}"
        if (len(title) > SPAWN_ITEM_TITLE_LENGTH):
            title = f"{title[:SPAWN_ITEM_TITLE_LENGTH - 1]}…"

        return " ".join([part for part in [str(index), item.utf8_icon or "", title] if part])

    def admin_spawn_user_list(self, users: List[User]) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()

        for index, user in enumerate(users, start=1):
            builder.button(text=f"{index} {user.tg_name or user.tg_id} · {user.length}см",
                callback_data=AdminSpawnCF(action="user", user_id=user.id))

        builder.button(text=dict.back,
            callback_data=AdminSettingsCF(action="back"))

        builder.button(text=dict.exit,
            callback_data=AdminSettingsCF(action="exit"))

        builder.adjust(1)

        return builder.as_markup()

    def admin_spawn_item_list(self, user: User, items: List[BaseItem],
                              page:int = 1) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()
        entries = list(enumerate(items, start=1))
        pages = inventory_page_bounds(len(entries))
        total_pages = len(pages)
        page = max(1, min(page, total_pages))
        start, count = pages[page - 1]
        page_entries = entries[start:start + count]

        for index, item in page_entries:
            builder.button(text=self.__spawn_item_label(index, item),
                callback_data=AdminSpawnCF(action="item", user_id=user.id,
                                           item_id=item.id, page=page))

        sizes:List[int] = [1] * len(page_entries)

        if total_pages > 1:
            builder.button(text="◀️",
                callback_data=AdminSpawnCF(action="items", user_id=user.id, page=max(1, page - 1)))
            builder.button(text=f"{page}/{total_pages}",
                callback_data=AdminSpawnCF(action="items", user_id=user.id, page=page))
            builder.button(text="▶️",
                callback_data=AdminSpawnCF(action="items", user_id=user.id, page=min(total_pages, page + 1)))
            sizes.append(3)

        builder.button(text="👤 Сменить игрока",
            callback_data=AdminSettingsCF(action="spawn"))

        builder.button(text=dict.back,
            callback_data=AdminSettingsCF(action="back"))

        builder.button(text=dict.exit,
            callback_data=AdminSettingsCF(action="exit"))

        sizes.extend([1, 1, 1])
        builder.adjust(*sizes)

        return builder.as_markup()

    def admin_spawn_quantity(self, user: User, item: BaseItem,
                             page:int = 1) -> InlineKeyboardMarkup:
        builder = InlineKeyboardBuilder()

        for quantity in Consts.ADMIN_SPAWN_QUANTITIES:
            builder.button(text=f"×{quantity}",
                callback_data=AdminSpawnCF(action="give", user_id=user.id,
                                           item_id=item.id, quantity=quantity, page=page))

        builder.button(text="🎒 К списку предметов",
            callback_data=AdminSpawnCF(action="items", user_id=user.id, page=page))

        builder.button(text=dict.exit,
            callback_data=AdminSettingsCF(action="exit"))

        builder.adjust(4, 4, 1, 1)

        return builder.as_markup()