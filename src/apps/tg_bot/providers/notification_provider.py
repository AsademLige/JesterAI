
from core.providers.notification_provider import INotificationProvider
from core.utils.app_herald import AppHerald
from aiogram.enums import ParseMode
from typing import Optional
from aiogram import Bot
import logging

from core.utils.utils import Utils

class TelegramNotificationProvider(INotificationProvider):
    def __init__(self, bot: Bot):
        self.logger = AppHerald()
        self.bot = bot

    async def notifivcate(self, receiver_id: int, message:str, delete_delay:int = -1,
                          chat_id: Optional[int] = None) -> bool:
        target:int = chat_id if chat_id else receiver_id
        try:
            notify = await self.bot.send_message(target, message, parse_mode=ParseMode.HTML)
            if (delete_delay > 0):
                ###Сон внутри delete_old_message блокировал вызывающий хендлер на весь срок
                ###удаления — результат действия приходил позже своей ачивки
                Utils.spawn(Utils.delete_old_message([notify], delete_delay))
        except Exception as e:
            self.logger.send_log("telegram_scheduler", logging.ERROR, f"Failed to send message to {target}: {e}")