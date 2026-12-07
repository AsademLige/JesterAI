from features.battles.data.repository.monsters_repository import IMonstersRepository
from features.battles.data.models.monster_stats_orm import MonsterStatsORM
from features.user.data.repository.user_repository import IUserRepository
from features.battles.battle_manager import BattleManager, BattlePhases
from features.achievement.domain.achievement_manager import AchievementManager
from features.battles.battle_unit_entity import BattleUnit
from features.achievement.data.models.achievement_dto import Event, Metric
from features.user.data.dtos.user_dto import User
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from core.utils.enums import BattleMode
from core.consts.config import Prefs
from aiogram.types import Message
from cachetools import TTLCache
from aiogram import Bot
import asyncio
import random

CACHE_TTL = 600
CACHE_MAXSIZE = 100
###План боя живёт дольше самого боя: бой удаляется в момент генерации плана,
###а клиенту ещё нужно показать раунды и вернуться к ним после перезагрузки
PLAN_TTL = 3600

class GameController:
    _instance = None

    def __new__(cls, user_repo: IUserRepository, monster_repo: IMonstersRepository):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, user_repo: IUserRepository, monster_repo: IMonstersRepository):
        if not hasattr(self, 'initialized'):
            self.initialized = True

            self.user_repo = user_repo
            self.monster_repo = monster_repo

            prefs = Prefs()
            self.bot = Bot(token=prefs.bot_token)
            self.battle_timer = timedelta(seconds=60)
            self.add_time_per_turn = timedelta(seconds=15)

            self.started_battles: TTLCache[int, BattleManager] = TTLCache(
                maxsize=CACHE_MAXSIZE, ttl=CACHE_TTL
            )
            self.battles_history: TTLCache[int, List[Message]] = TTLCache(
                maxsize=CACHE_MAXSIZE, ttl=CACHE_TTL
            )
            self.battles_tasks: TTLCache[int, List[asyncio.Task]] = TTLCache(
                maxsize=CACHE_MAXSIZE, ttl=CACHE_TTL
            )
            self.planned_battles: TTLCache[int, dict] = TTLCache(
                maxsize=CACHE_MAXSIZE, ttl=PLAN_TTL
            )

    async def prepare_hunt(self, hunter: User) -> Tuple[str, BattleManager]:
        get_boss: bool = random.random() < 0.1

        self.started_battles[hunter.tg_id] = await BattleManager.hunt(
            hunter, self.monster_repo, boss=get_boss
        )
        return (
            self.started_battles[hunter.tg_id].prepare_battle(),
            self.started_battles[hunter.tg_id],
        )
    
    async def prepare_fishing(self, hunter: User) -> Tuple[str, BattleManager]:
        get_boss: bool = False

        self.started_battles[hunter.tg_id] = await BattleManager.fishing(
            hunter, self.monster_repo, boss=get_boss
        )
        
        return (self.started_battles[hunter.tg_id].prepare_battle(), self.started_battles[hunter.tg_id])

    async def prepare_gladiators(self, started_by: User, monster_ids: Optional[List[int]] = None,
                                 bet_index: Optional[int] = None, bet_amount: Optional[int] = None):
        battle: BattleManager = await BattleManager.gladiators(
            self.monster_repo, monster_ids=monster_ids
        )

        if len(battle.members) < 2:
            battle = await BattleManager.gladiators(self.monster_repo)
            bet_index = None

        if bet_index is not None and bet_amount and 0 <= bet_index < len(battle.members):
            battle.members[bet_index].bet(bet_amount)

        self.started_battles[started_by.tg_id] = battle
        return battle.prepare_battle()

    def start_battle(self, started_by: User, init_message: Message):
        if started_by.tg_id in self.started_battles:
            # ИСПРАВЛЕНИЕ 2: self.__battle_timer -> self.battle_timer
            self.__create_battle_timer(started_by.tg_id, self.battle_timer)
            
            # ИСПРАВЛЕНИЕ 1: Сохраняем сообщение в историю, а не затираем сам BattleManager
            self.add_to_history(started_by, init_message)
            
            battle: BattleManager = self.started_battles[started_by.tg_id].start_battle(
                self.battle_timer, self.add_time_per_turn
            )
            return battle

    def add_to_history(self, started_by: User, message: Message):
        if started_by.tg_id not in self.battles_history:
            self.battles_history[started_by.tg_id] = []

        self.battles_history[started_by.tg_id].append(message)

    def get_history(self, started_by: User) -> List[Message]:
        if started_by.tg_id in self.battles_history:
            return self.battles_history[started_by.tg_id]
        else:
            return []

    def clear_history(self, started_by: User):
        if started_by.tg_id in self.battles_history:
            del self.battles_history[started_by.tg_id]

    def get_battle(self, started_by: User) -> Optional[BattleManager]:
        if started_by.tg_id in self.started_battles:
            return self.started_battles[started_by.tg_id]
        else:
            return None

    async def get_battle_status(
        self, started_by: User
    ) -> Optional[Tuple[str, BattlePhases, Optional[BattleUnit]]]:
        """str: текстовое описание текущего статуса боя
        BattlePhases: статус боя (для кнопок)
        BattleMember: активный в данный момент боец
        """
        if started_by.tg_id in self.started_battles:
            battle = self.started_battles[started_by.tg_id]
            status: Optional[Tuple[str, BattlePhases, Optional[BattleUnit]]] = (
                battle.get_status()
            )
            battle_log: str = ""
            if status:
                if status[1] == BattlePhases.BATTLE_END:
                    ###В режиме гладиаторов лог нужен и при ничьей —
                    ###он ставит кулдаун и обновляет статистику арены
                    if battle.mode == BattleMode.GLADIATORS:
                        battle_log = await self.__gladiators_log(
                            started_by, battle, status
                        )

                    if battle.mode == BattleMode.HUNT and status[2]:
                        battle_log = await self.__hunt_end_log(
                            started_by, battle, status
                        )
                    elif battle.mode == BattleMode.HUNT:
                        ###Бой закончился без победителя — значит охотник лёг в лесу
                        hunter: Optional[BattleUnit] = next(
                            (unit for unit in battle.members if unit.is_player), None)
                        if hunter and hunter.is_dead:
                            await AchievementManager().notify(
                                started_by, Event.HUNT_END, {Metric.MONSTER_DEATH: 1},
                                chat_id=self.__battle_chat(battle))

                    await self.delete_battle(started_by.tg_id, False)
                return (status[0] + battle_log, status[1], status[2])

            return None

    @staticmethod
    def __battle_chat(battle: BattleManager) -> Optional[int]:
        """Чат боя приходит с действием из мини-приложения; там же его и сохраняет API."""
        chat_id = getattr(battle, "chat_id", None)
        if chat_id:
            return chat_id

        data = getattr(battle, "data", None)
        return data.get("chat_id") if isinstance(data, dict) else None

    async def __gladiators_log(
        self,
        started_by: User,
        battle: BattleManager,
        status: Optional[Tuple[str, BattlePhases, BattleUnit]],
    ) -> str:
        if not battle.mode == BattleMode.GLADIATORS:
            return ""

        winner: Optional[BattleUnit] = status[2]

        for gladiator in battle.members:
            await self.monster_repo.update_monster_status(
                gladiator.entity.id,
                {
                    MonsterStatsORM.arena_fights.name: MonsterStatsORM.arena_fights + 1,
                    MonsterStatsORM.arena_wins.name: MonsterStatsORM.arena_wins
                    + (1 if (winner == gladiator) else 0),
                },
            )

        ###TODO:Можно объединить в один метод update_user
        await self.user_repo.update(started_by, last_gladiators_bet=datetime.now())

        if winner and winner.bet_money > 0:
            ###Выплата без текста — mini app показывает награду отдельной
            ###строкой [НАГРАДА], а сообщение в чат формирует API
            await self.user_repo.update(
                started_by,
                money=started_by.money + winner.bet_money,
                gladiators_bet_win=started_by.gladiators_bet_win + winner.bet_money,
            )

        await AchievementManager().notify(started_by, Event.ARENA_END,
                                          chat_id=self.__battle_chat(battle))
        return ""

    async def __hunt_end_log(
        self,
        started_by: User,
        battle: BattleManager,
        status: Optional[Tuple[str, BattlePhases, BattleUnit]],
    ) -> str:
        if status[2].is_player:
            monster: BattleUnit = battle.get_opponent()

            if (
                await self.user_repo.user_item_transaction(
                    started_by, status[2].inventory[0][0]
                )
                if (status[2].inventory[0])
                else True
            ) and await self.user_repo.update(
                started_by,
                money=started_by.money + status[2].inventory[1],
                good_hunting_count=started_by.good_hunting_count + 1,
                last_hunt=datetime.now(),
                last_boss_hunt=(
                    datetime.now() + timedelta(hours=12)
                    if monster.is_boss
                    else started_by.last_boss_hunt
                ),
            ):
                from core.consts.dictionary import Dictionary

                log: str = (
                    f"\n\n📦 {Dictionary().hunt_loot(status[2].inventory)}\n"
                    if (status[2].inventory)
                    else ""
                )

                await AchievementManager().notify(started_by, Event.HUNT_END,
                                                  {Metric.PERFECT_HUNT: 1}
                                                  if status[2].hp >= status[2].max_hp else None,
                                                  chat_id=self.__battle_chat(battle))

                return log + (
                    "\n<i>Вы победили бедствие, и оно отступило на время...</i>"
                    if monster.is_boss
                    else ""
                )
            else:
                return f"Ой, ошибочка вышла..."
        elif status[2].is_mob or status[2].is_boss:
            await self.user_repo.update(started_by, last_hunt=datetime.now())
        return ""

    async def escape_battle(self, member: User) -> Optional[str]:
        if member.tg_id in self.started_battles:
            status: str = self.started_battles[member.tg_id].escape()
            monster: BattleUnit = self.started_battles[member.tg_id].get_opponent()
            await self.user_repo.update(member, last_hunt=datetime.now())
            await self.delete_battle(member.tg_id, False)
            return status
        else:
            return None

    def __create_battle_timer(self, battle_key, delay: timedelta):
        """Создает таймер на удаление битвы"""
        if battle_key in self.battles_tasks:
            old_tasks = self.battles_tasks[battle_key]
            for old_task in old_tasks:
                if not old_task.done():
                    old_task.cancel()

        new_task = asyncio.create_task(
            self.__create_task_delete_battle(battle_key, delay)
        )

        self.battles_tasks[battle_key] = [new_task]

    async def __create_task_delete_battle(
        self, battle_key, delay: timedelta, additional: timedelta = None
    ):
        """Управляет состоянием задачи на удаление битвы, продлевая таймер при необходимости"""
        await asyncio.sleep(
            additional.total_seconds() if (additional) else delay.total_seconds()
        )

        if battle_key not in self.started_battles:
            return

        if battle_key in self.started_battles:
            if self.started_battles[battle_key].battle_timer > delay:
                await self.__create_task_delete_battle(
                    battle_key,
                    self.started_battles[battle_key].battle_timer,
                    self.started_battles[battle_key].battle_timer - delay,
                )
                return

        await self.delete_battle(battle_key)

    async def delete_battle(self, battle_key: int, clear_history: bool = True):
        """Удаляет экземпляр битвы через указанный интервал"""
        if battle_key in self.started_battles:
            if battle_key in self.battles_tasks:
                for task in self.battles_tasks[battle_key]:
                    task.cancel()
                    try:
                        await task
                    except Exception:
                        pass

            if clear_history and battle_key in self.battles_history:
                for message in self.battles_history[battle_key]:
                    try:
                        await message.delete()
                    except Exception as e:
                        print(f"delete message error: {e}")

            del self.started_battles[battle_key]