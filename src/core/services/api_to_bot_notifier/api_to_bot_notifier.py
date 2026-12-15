from features.battles.data.repository.gino_battle_repository import GinoBattleRepository
from features.user.data.repository.gino_user_repository import GinoUserRepository
from features.user.data.dtos.user_dto import User
from aiogram.exceptions import TelegramBadRequest
from core.consts.config import Prefs
from aiogram.enums import ParseMode
from redis.asyncio import Redis
from typing import Optional
from aiogram import Bot
import asyncio
import logging
import json

logger = logging.getLogger(__name__)

NOTIFICATIONS_CHANNEL = "bot_notifications"
LISTENER_POLL_TIMEOUT = 1.0
LISTENER_RECONNECT_DELAY = 2.0
LISTENER_CLOSE_TIMEOUT = 5.0

class ApiToBotNotifier:
    _instance = None
    _initialized = False

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not self._initialized:
            self.prefs = Prefs()
            self.bot = Bot(token=self.prefs.bot_token)
            self.battle_repo = GinoBattleRepository()
            self.user_repo = GinoUserRepository()
            self.pending_messages = {}
            self._pending_requests = {}
            self.broadcaster = None
            self._listener_task = None
            # Формат: { user_tg_id: {"message_id": int, "chat_id": int} }
            self.pending_messages = {}
            self._initialized = True

    def bind_broadcaster(self, broadcaster) -> None:
        """Рассыльщик по чатам для событий, у которых нет конкретного получателя."""
        self.broadcaster = broadcaster

    async def redis_listener(self):
        """Внешний контур: соединение с Redis рвётся, а подписка на события — нет.
        Выход из метода равен тишине в каналах, поэтому крутимся вечно и переподключаемся."""
        while True:
            try:
                await self._listen_notifications()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error(f"Redis listener crashed: {e}. Re-subscribing in {LISTENER_RECONNECT_DELAY}s", exc_info=True)
            await asyncio.sleep(LISTENER_RECONNECT_DELAY)

    def spawn_redis_listener(self):
        """Запуск слушателя фоновой задачей, которую перезапускают и её держат сильной ссылкой,
        иначе asyncio собирает её в мусор до завершения."""
        task = asyncio.create_task(self.redis_listener())
        task.add_done_callback(self._on_listener_done)
        self._listener_task = task
        return task

    def _on_listener_done(self, task: asyncio.Task) -> None:
        if task.cancelled():
            logger.warning("Redis listener task cancelled")
            return
        exc = task.exception()
        logger.error(f"Redis listener task died: {exc}. Restarting it", exc_info=exc)
        self.spawn_redis_listener()

    async def _listen_notifications(self):
        redis_client = Redis(host='redis-broker', port=6379, decode_responses=True)
        pubsub = redis_client.pubsub()

        try:
            await pubsub.subscribe(NOTIFICATIONS_CHANNEL)
            logger.info(f"Redis listener started, subscribed to '{NOTIFICATIONS_CHANNEL}'")

            while True:
                try:
                    message = await pubsub.get_message(
                        ignore_subscribe_messages=True, timeout=LISTENER_POLL_TIMEOUT)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    raise RuntimeError(f"Subscription to '{NOTIFICATIONS_CHANNEL}' lost") from e

                if message is None:
                    continue

                try:
                    await self._process_message(message)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.error(f"Error processing message: {e}", exc_info=True)
        finally:
            await self._close_quietly(pubsub)
            await self._close_quietly(redis_client)
            logger.info("Redis listener stopped")

    @staticmethod
    async def _close_quietly(closer):
        """Закрытие не должно утаскивать за собой переподключение:
        именно непроглоченный RuntimeError в finally убивал слушателя навсегда."""
        aclose = getattr(closer, "aclose", None)
        close = aclose if aclose is not None else getattr(closer, "close", None)
        if close is None:
            return
        try:
            await asyncio.wait_for(close(), timeout=LISTENER_CLOSE_TIMEOUT)
        except Exception as e:
            logger.warning(f"Error while closing redis resource: {e}")

    async def _process_message(self, message: dict):
        raw_data = message["data"]
        try:
            log_data = json.loads(raw_data)
        except json.JSONDecodeError as e:
            logger.error(f"JSON parse error: {e}, raw data: {raw_data}")
            return

        request_id = log_data.get("request_id")
        if request_id and request_id in self._pending_requests:
            future = self._pending_requests.pop(request_id)
            if not future.done():
                future.set_result(log_data)
            return
        
        action = log_data.get("action")

        ###Рейдовые события адресованы всем чатам сразу и не имеют user_tg_id,
        ###поэтому разбираются до проверки получателя ниже
        if action == "raid_broadcast":
            await self._handle_raid_broadcast(log_data)
            return

        user_tg_id = log_data.get("user_tg_id")
        
        if not user_tg_id:
            logger.warning(f"No user_tg_id in message: {log_data}")
            return
        
        user = await self.user_repo.get_user(tg_id=user_tg_id)
        if not user:
            logger.warning(f"User {user_tg_id} not found in DB")
            return
        
        if action == "battle_start":
            await self._handle_battle_start(user)
        elif action == "battle_restart":    
            await self._handle_battle_restart_message(user)
        elif action == "battle_end_message":
            await self._handle_battle_end_message(user, log_data)
        elif action == "notification":
            await self._handle_notification(user, log_data)
        else:
            logger.warning(f"Unknown action: {action}")

    async def _handle_raid_broadcast(self, log_data: dict):
        """Событие рейда из API: текст по шаблону словаря собирает провайдер бота."""
        if not self.broadcaster:
            logger.warning(f"raid_broadcast without broadcaster: {log_data}")
            return
        await self.broadcaster(log_data.get("event", ""), log_data.get("data") or {})

    async def _handle_battle_start(self, user: User):
        """Удаляем отслеживаемое сообщение при старте боя"""
        try:
            self.user_repo.clear_user_cache(user)
            tracked = self.pending_messages.pop(user.tg_id, None)
            
            if tracked:
                try:
                    await self.bot.delete_message(
                        chat_id=tracked["chat_id"], 
                        message_id=tracked["message_id"]
                    )
                    logger.info(f"Deleted pending message for user {user.tg_id}")
                except Exception as e:
                    logger.warning(f"Could not delete tracked message for {user.tg_id}: {e}")
            else:
                logger.info(f"Battle start: no pending message to delete for user {user.tg_id}")
                
        except Exception as e:
            logger.error(f"Error in battle_start handler: {e}", exc_info=True)

    async def _handle_battle_restart_message(self, user: User):
        """Просто отправляет готовое сообщение, сформированное в API"""
        self.user_repo.clear_user_cache(user)

    async def _handle_battle_end_message(self, user: User, log_data: dict):
        """Просто отправляет готовое сообщение, сформированное в API"""
        text = log_data.get("text", "Бой завершен!")
        self.user_repo.clear_user_cache(user)
        await self._send_message(user, text, delete_after=30, chat_id=log_data.get("chat_id"))

    async def _handle_notification(self, user: User, log_data: dict):
        if (log_data.get("text")):
            await self._send_message(user, log_data["text"], delete_after=log_data["delete_delay"],
                                     chat_id=log_data.get("chat_id"))

    async def _send_message(self, user: User, text: str, delete_after: Optional[int] = None, chat_id: Optional[int] = None):
        try:
            target = chat_id if chat_id else user.tg_id
            message = await self.bot.send_message(
                target,
                text,
                parse_mode=ParseMode.HTML
            )
            
            if delete_after and delete_after > 0:
                asyncio.create_task(self._delete_message_delayed(message, delete_after))
                
        except TelegramBadRequest as e:
            logger.warning(f"Telegram bad request for user {user.tg_id}: {e}")
        except Exception as e:
            logger.error(f"Error sending message to user {user.tg_id}: {e}", exc_info=True)

    async def _delete_message_delayed(self, message, delay: int):
        try:
            await asyncio.sleep(delay)
            await message.delete()
        except Exception as e:
            logger.debug(f"Could not delete message: {e}")