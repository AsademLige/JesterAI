import os

from aiogram.types import FSInputFile

from apps.tg_bot.keyboards.newspaper_keyboard import NewspaperKeyboard
from core.consts.consts import Consts
from core.consts.dictionary import Dictionary
from core.utils.app_herald import AppHerald
from aiogram.enums import ParseMode
from aiogram import Bot
import logging

###TODO: Не хватает абстракции для класса
class SchedulerTelegramProvider:
    def __init__(self, bot: Bot):
        self.bot = bot
        self.dict = Dictionary()
        self.logger = AppHerald()
        self.newspaper_kb = NewspaperKeyboard()

    async def handle_event(self, chat_id: int, event_type: str, data: dict):
        """
        Единая точка входа для всех уведомлений из SchedulerJobs.
        Она распределяет, какой шаблон словаря вызвать.
        """
        try:
            if event_type == "weekly_winners":
                text = self.dict.weekly_winners(data["sorted_users"], data["rewards"])
                await self.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)

            elif event_type == "day_salary":
                text = self.dict.day_salary(data["money"])
                await self.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)

            elif event_type == "tech_work_compensation":
                text = self.dict.tech_work_compensation(data["money"])
                await self.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)

            elif event_type == "day_draw":
                text = self.dict.draw(data["winner"], data["length_change"])
                await self.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)
                
            elif event_type == "warehouse_update":
                text = self.dict.warehouse_update(data["discounts"], data["out_of_stock"])
                await self.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)

            elif event_type == "newspaper":
                photo = FSInputFile(os.path.join(Consts.IMAGES_DIR, f"newspaper.webp"))
                number = int(data.get("number", 1))
                markup = self.newspaper_kb.issue_navigation(number, has_prev=number > 1, has_next=False)
                await self.bot.send_photo(chat_id, photo=photo, caption=data["text"],
                                          reply_markup=markup, parse_mode=ParseMode.HTML)

            elif event_type == "raid_spawn":
                text = self.dict.raid_spawn(data["monster_name"], data["monster_desc"], data["utf8_icon"],
                                            data["max_hp"], data["hours"], data["cooldown_hours"])
                await self.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)

            elif event_type == "raid_heal":
                text = self.dict.raid_heal(data["monster_name"], data["utf8_icon"], data["healed"],
                                           data["current_hp"], data["max_hp"], data["seconds_left"])
                await self.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)

            elif event_type == "raid_kill":
                messages = self.dict.raid_kill(data["monster_name"], data["utf8_icon"], data["participants"],
                                               data["money_min"], data["money_max"], data["leaderboard"])
                for text in messages:
                    await self.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)

            elif event_type == "raid_expire":
                text = self.dict.raid_expire(data["monster_name"], data["utf8_icon"], data["total_damage"],
                                             data["max_hp"], data["participants"])
                await self.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)

        except Exception as e:
            self.logger.send_log("telegram_scheduler", logging.ERROR, f"Failed to send {event_type}: {e}")