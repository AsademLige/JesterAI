from features.achievement.data.repository.gino_achievement_repository import GinoAchievementRepository
from features.achievement.data.models.achievement_dto import AchievementDef, AchievementState, Metric, Op
from features.gamba_house.data.repository.gino_winners_log_repository import GinoWinnersLogRepository
from features.user.data.repository.gino_user_repository import GinoUserRepository
from features.achievement.data.catalog import (ACHIEVEMENTS, BY_EVENT, UNLOCK_MESSAGE_TTL,
                                               WINNERS_LOG_EVENT)
from features.bestiary.data.models.bestiary_dto import BestiaryKind
from features.game_engine.domain.energy_timer_sync import sync_energy_timer
from features.user.data.dtos.user_dto import User
from core.providers.notification_provider import INotificationProvider
from core.consts.dictionary import Dictionary
from core.consts.consts import Consts
from core.utils.app_herald import AppHerald
from typing import Dict, List, Optional, Set, Tuple
import logging


class AchievementManager():
    """Единая точка входа достижений: вызывается и из бота, и из API, ничего не знает о процессе.

    Состояние живёт в базе, поэтому два процесса работают с одним списком;
    доставка текста отличается только провайдером, который процесс регистрирует сам.
    """
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance.achievements = GinoAchievementRepository()
            cls._instance.users = GinoUserRepository()
            cls._instance.wins = GinoWinnersLogRepository()
            cls._instance.dict = Dictionary()
            cls._instance.logger = AppHerald()
            cls._instance.notifier: Optional[INotificationProvider] = None
        return cls._instance

    def __init__(self):
        if not hasattr(self, 'initialized'):
            self.initialized = True

    def bind_notifier(self, notifier: Optional[INotificationProvider]) -> None:
        """Бот передаёт TelegramNotificationProvider, API — RedisNotificationProvider."""
        self.notifier = notifier

    async def sync_catalog(self) -> int:
        if not Consts.ACHIEVEMENTS_ENABLED:
            return 0
        return await self.achievements.sync_catalog(ACHIEVEMENTS)

    async def notify(self, user: Optional[User], event: str,
                     ctx: Optional[Dict[str, float]] = None,
                     chat_id: Optional[int] = None) -> List[AchievementDef]:
        """Сообщить менеджменту об игровом событии. Никогда не бросает наружу.

        ctx — значения мгновенных условий (`ctx.*`): то, что не копится в статистике,
        а существует только в момент события — убийство без урона, врачебная ошибка.
        chat_id — чат, где событие произошло: достижение празднуют именно в нём.
        """
        if not (Consts.ACHIEVEMENTS_ENABLED and user):
            return []
        try:
            unlocked = await self.__unlock(user, event, ctx)
            if unlocked:
                await self.__announce(user, unlocked, chat_id)
            return unlocked
        except Exception as error:
            self.logger.send_log("achievements", logging.ERROR, f"notify({event}) error: {error}")
            return []

    async def states(self, user: User) -> List[AchievementState]:
        """Весь каталог с текущим прогрессом игрока — для экрана и API."""
        try:
            granted = await self.achievements.get_granted(user.id)
            values = await self.__values(user, {a.metric for a in ACHIEVEMENTS})
            return [AchievementState(definition=a, value=values.get(a.metric, 0),
                                     granted=a.code in granted,
                                     granted_at=granted.get(a.code)) for a in ACHIEVEMENTS]
        except Exception as error:
            self.logger.send_log("achievements", logging.ERROR, f"states error: {error}")
            return []

    async def summary(self, user: User) -> Tuple[int, int]:
        try:
            return (await self.achievements.count_granted(user.id), len(ACHIEVEMENTS))
        except Exception as error:
            self.logger.send_log("achievements", logging.ERROR, f"summary error: {error}")
            return (0, len(ACHIEVEMENTS))

    async def __unlock(self, user: User, event: str,
                       ctx: Optional[Dict[str, float]] = None) -> List[AchievementDef]:
        watching = BY_EVENT.get(event) or []
        if not watching:
            return []

        granted = await self.achievements.get_granted(user.id)
        pending = [a for a in watching if a.code not in granted]
        if not pending:
            return []

        values = await self.__values(user, {a.metric for a in pending}, ctx)
        unlocked: List[AchievementDef] = []

        for definition in pending:
            value = values.get(definition.metric, 0)
            if not Op.match(value, definition.op, definition.threshold):
                continue
            # Уникальный индекс (user_id, code) решает гонку бота и API: награду получит один вызов.
            if not await self.achievements.grant(user.id, definition.code, value):
                continue
            await self.__award(user, definition)
            unlocked.append(definition)
            self.logger.send_log("achievements", logging.INFO,
                                 f"user {user.tg_id} unlocked {definition.code} at {value}")

        return unlocked

    async def __award(self, user: User, definition: AchievementDef) -> None:
        reward = definition.reward
        if not (reward.money or reward.energy or reward.length):
            return

        changes: Dict[str, int] = {}
        if reward.money:
            changes["money"] = user.money + reward.money
        if reward.energy:
            changes["energy"] = user.energy + reward.energy
        if reward.length:
            changes["length"] = user.length + reward.length

        await self.users.update(user, **changes)
        ###Энергия могла уйти ниже/выше максимума — таймер восстановления
        ###приводится в соответствие с новым уровнем
        if "energy" in changes:
            await sync_energy_timer(user)
        await self.wins.add_win_log(user.id,
                                    event_type=WINNERS_LOG_EVENT,
                                    money=reward.money, length=reward.length, energy=reward.energy)

    async def __announce(self, user: User, unlocked: List[AchievementDef],
                        chat_id: Optional[int] = None) -> None:
        if not self.notifier:
            return
        # Празднуем там, где добыли: чат события, а если он неизвестен — чат игрока,
        # и только в крайнем случае личка (игрок мог зарегистрироваться в личке).
        await self.notifier.notifivcate(user.tg_id, self.dict.achievements_unlocked(user, unlocked),
                                        delete_delay=UNLOCK_MESSAGE_TTL,
                                        chat_id=chat_id or user.chat_id or user.tg_id)

    async def __values(self, user: User, metrics: Set[str],
                       ctx: Optional[Dict[str, float]] = None) -> Dict[str, float]:
        out: Dict[str, float] = {}
        computed: Set[str] = set()

        for metric in metrics:
            # Счётчики уже лежат в DTO, и update() обновляет кэшированную копию —
            # проверка после инкремента не стоит ни одного запроса.
            if metric.startswith("stats.") or metric.startswith("user."):
                out[metric] = float(getattr(user, metric.split(".", 1)[1], 0) or 0)
            elif metric.startswith("ctx."):
                out[metric] = float((ctx or {}).get(metric, 0))
            else:
                computed.add(metric)

        if computed:
            out.update(await self.__computed(user.id, computed))
        return out

    async def __computed(self, user_id: int, metrics: Set[str]) -> Dict[str, float]:
        out: Dict[str, float] = {}
        by_kind = {
            Metric.BESTIARY_MONSTER_PCT: BestiaryKind.monster,
            Metric.BESTIARY_FISH_PCT: BestiaryKind.fish,
            Metric.BESTIARY_ITEM_PCT: BestiaryKind.item,
        }

        if (metrics & set(by_kind)) or Metric.BESTIARY_ALL_PCT in metrics:
            found = await self.achievements.get_bestiary_counts(user_id)
            sizes = await self.achievements.get_catalog_sizes()
            for metric, kind in by_kind.items():
                if metric in metrics:
                    out[metric] = self.__percent(found.get(kind, 0), sizes.get(kind, 0))
            if Metric.BESTIARY_ALL_PCT in metrics:
                out[Metric.BESTIARY_ALL_PCT] = self.__percent(sum(found.values()), sum(sizes.values()))

        if Metric.BOSS_KILLS in metrics:
            out[Metric.BOSS_KILLS] = float(await self.achievements.get_boss_kills(user_id))
        if Metric.FISH_RECORD_WEIGHT in metrics:
            out[Metric.FISH_RECORD_WEIGHT] = await self.achievements.get_fish_record_weight(user_id)
        return out

    @staticmethod
    def __percent(found: int, total: int) -> float:
        if total <= 0:
            return 0
        # Запись бестиария переживает удалённый предмет, поэтому без клампа
        # стопроцентный порог можно перешагнуть досрочно.
        return min(100.0, found / total * 100)
