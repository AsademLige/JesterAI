from contextlib import contextmanager
from contextvars import ContextVar
from core.consts.config import Prefs
from features.game_engine.data.models.bot_settings_dto import BotSettings
from features.game_engine.data.repository.bot_settings_repository import IBotSettingsRepository
from typing import List, Optional


class BroadcastScope():
    """Кому уходят рассылки: всем чатам сразу или одному.

    DEBUG из .env включает режим отладки — команда админ-панели доводит дело
    только в том чате, где открыта панель. Без него тестовый рейд или ручная
    зарплата улетают во все чаты. Область живёт в контексте текущей задачи
    asyncio, поэтому планировщик и API рассылки не задевает.
    """
    _chat_id:ContextVar[Optional[int]] = ContextVar("broadcast_chat_id", default=None)

    @classmethod
    @contextmanager
    def only(cls, chat_id:Optional[int]):
        """Сузить рассылку до одного чата. Без DEBUG остаётся прежний обход всех."""
        if (not Prefs().debug or not chat_id):
            yield
            return

        token = cls._chat_id.set(chat_id)
        try:
            yield
        finally:
            cls._chat_id.reset(token)

    @classmethod
    def allows(cls, chat_id:Optional[int]) -> bool:
        """Можно ли слать в этот чат под текущей областью."""
        limited = cls._chat_id.get()
        return limited is None or limited == chat_id

    @classmethod
    async def chats(cls, settings_repo:IBotSettingsRepository) -> List[BotSettings]:
        """Настройки чатов-получателей: весь список либо строка одного чата."""
        limited = cls._chat_id.get()
        if (limited is None):
            return await settings_repo.get_all()

        settings:Optional[BotSettings] = await settings_repo.get_settings_if_exists(limited)
        return [settings or await settings_repo.get_settings(limited)]