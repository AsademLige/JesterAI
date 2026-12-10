from features.game_engine.data.repository.gino_bot_settings_repository import GinoBotSettingsRepository
from features.game_engine.data.models.bot_settings_dto import BotSettings
from features.user.data.repository.gino_user_repository import GinoUserRepository
from typing import Any, Callable, Dict, Awaitable, Optional
from aiogram.types import CallbackQuery, TelegramObject
from core.consts.dictionary import Dictionary
from core.consts.config import Prefs
from aiogram import BaseMiddleware
from aiogram.types import Message

prefs = Prefs()

###Явный ввод игрока: слэш команда. Обычный текст под этот критерий не попадает
COMMAND_PREFIX:str = "/"

class MaintenanceMiddleware(BaseMiddleware):
    """Режим техработ по чату (bot_settings.maintenance_enabled).

    Ответ получает только явная команда или нажатие кнопки: обычный текст
    проглатывается молча, иначе бот отвечал бы на каждое сообщение в чате —
    в том числе там, где он просто слушает (например, регистрация).
    Владелец из super_users проходит насквозь, иначе режим было бы нечем выключить.
    """
    settings_repo:GinoBotSettingsRepository = GinoBotSettingsRepository()
    user_repo:GinoUserRepository = GinoUserRepository()
    dict:Dictionary = Dictionary()

    async def __call__(
            self,
            handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
            event: TelegramObject,
            data: Dict[str, Any]
    ) -> Any:
        chat_id:Optional[int] = self.get_chat_id(event)
        if (chat_id is None):
            return await handler(event, data)

        settings:Optional[BotSettings] = await self.settings_repo.get_settings_if_exists(chat_id)
        if (not settings or not settings.maintenance_enabled):
            return await handler(event, data)

        tg_id:int = event.from_user.id if event.from_user else None
        if (tg_id is not None and (f'{tg_id}' in prefs.super_users or await self.user_repo.is_admin(tg_id))):
            return await handler(event, data)

        if (isinstance(event, CallbackQuery)):
            await event.answer(self.dict.tech_works, show_alert=True)
            return

        if (isinstance(event, Message) and event.text and event.text.startswith(COMMAND_PREFIX)):
            await event.answer(self.dict.tech_works)

    @staticmethod
    def get_chat_id(event: TelegramObject) -> Optional[int]:
        if (getattr(event, "chat", None)):
            return event.chat.id
        ###У колбэка чат может быть только в родительском сообщении
        message:Optional[Message] = getattr(event, "message", None)
        return message.chat.id if (message and message.chat) else None
