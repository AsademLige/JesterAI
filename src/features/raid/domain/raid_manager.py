from features.raid.data.repository.gino_raid_repository import GinoRaidRepository
from features.raid.data.models.raid_dto import (
    RaidAttempt,
    RaidConfig,
    RaidPayout,
    RaidReward,
    RaidRun,
    RaidStatus,
    RaidView,
)
from features.battles.data.repository.gino_monsters_repository import GinoMonstersRepository
from features.achievement.domain.achievement_manager import AchievementManager
from features.achievement.data.models.achievement_dto import Event, Metric
from features.user.data.repository.gino_user_repository import GinoUserRepository
from features.items.data.models.base_item_dto import BaseItem
from features.battles.data.models.monster_dto import Monster
from features.battles.battle_unit_entity import MonsterTags
from features.battles.loot_manager import DropTags
from features.user.data.dtos.user_dto import User
from core.providers.notification_provider import INotificationProvider
from core.consts.dictionary import Dictionary
from core.utils.app_herald import AppHerald
from typing import Awaitable, Callable, Dict, List, Optional
from datetime import datetime, timedelta
import logging
import random

###Тег рейдового босса один на весь код: по нему же бестиарий отсекает боссов
RAID_TAG = MonsterTags.RAID.value
REWARD_ITEM_TAG = DropTags.common

###Расписание рейдов: пн, ср и пт в 14:00. Значения общие для cron-джобы
###планировщика и для подсказки «следующий рейд через …» — иначе текст
###разойдётся с реальным спавном
RAID_SPAWN_WEEKDAYS = (0, 2, 4)
RAID_SPAWN_HOUR = 14
RAID_SPAWN_CRON_DAYS = ",".join(str(day) for day in RAID_SPAWN_WEEKDAYS)


def next_spawn_at(now: Optional[datetime] = None) -> datetime:
    """Ближайший слот рейда строго после `now`."""
    reference = now or datetime.now()
    slot = reference.replace(hour=RAID_SPAWN_HOUR, minute=0, second=0, microsecond=0)
    while slot.weekday() not in RAID_SPAWN_WEEKDAYS or slot <= reference:
        slot += timedelta(days=1)
    return slot

###Рассылка по чатам: бот отправляет сообщения сам, API публикует событие в Redis,
###а текст по шаблону словаря собирает уже бот
RaidBroadcaster = Callable[[str, Dict], Awaitable[None]]


class RaidManager:
    """Единая точка входа рейдов: вызывается и из бота, и из API.

    Общий босс живёт в базе, а не в памяти процесса, поэтому два процесса видят
    одно и то же здоровье и могут списывать урон одновременно.
    """

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance.raids = GinoRaidRepository()
            cls._instance.monsters = GinoMonstersRepository()
            cls._instance.users = GinoUserRepository()
            cls._instance.dict = Dictionary()
            cls._instance.logger = AppHerald()
            cls._instance.broadcaster: Optional[RaidBroadcaster] = None
            cls._instance.notifier: Optional[INotificationProvider] = None
        return cls._instance

    def __init__(self):
        if not hasattr(self, "initialized"):
            self.initialized = True

    def bind_broadcaster(self, broadcaster: Optional[RaidBroadcaster]) -> None:
        self.broadcaster = broadcaster

    def bind_notifier(self, notifier: Optional[INotificationProvider]) -> None:
        """Бот передаёт TelegramNotificationProvider, API — RedisNotificationProvider."""
        self.notifier = notifier

    async def get_view(self, user: User) -> RaidView:
        """Что показывает мини-апп: общий босс и положение игрока в нём."""
        config = await self.raids.get_config()
        run = await self.raids.get_active_run()
        view = RaidView(cooldown_seconds=int(self.cooldown_left(user, config).total_seconds()))

        if run is None:
            return view

        view.run = run
        view.participants = await self.raids.count_participants(run.id)
        own = await self.raids.get_reward(run.id, user.tg_id)
        view.own_damage = own.damage if own else 0

        monster = await self.__monster(run.monster_id)
        if monster:
            view.monster_id = monster.id
            view.monster_name = monster.name
            view.monster_desc = self.dict.flavor_text(monster.description)
            view.utf8_icon = monster.utf8_icon or ""
        return view

    async def get_config(self) -> Optional[RaidConfig]:
        """Конфиг рейда для тех, кому нужен не только вид игрока (срок напоминания)."""
        return await self.raids.get_config()

    def cooldown_left(self, user: User, config: Optional[RaidConfig]) -> timedelta:
        """Сколько ещё ждать до следующей атаки. Энергия здесь не тратится."""
        if config is None or user.last_raid_attack is None:
            return timedelta()
        left = user.last_raid_attack + config.cooldown - datetime.now()
        return left if left > timedelta() else timedelta()

    def next_raid_in(self) -> timedelta:
        """Когда ждать следующего босса — для хаба, пока активного рейда нет."""
        return next_spawn_at() - datetime.now()

    async def is_open(self) -> bool:
        """Жив ли сейчас общий босс: кулдаун игрока может остыть уже после того,
        как рейд убили или как вышло его окно."""
        run = await self.raids.get_active_run()
        return run is not None and run.is_open

    async def spawn(self) -> Optional[RaidRun]:
        """Завести рейд. Планировщик зовёт в пн/ср/пт в 14:00."""
        config = await self.raids.get_config()
        if config is None:
            self.logger.send_log("raid", logging.ERROR, "spawn skipped: raid_config is missing")
            return None

        ###Процесс мог умереть посреди раздачи наград прошлого рейда
        await self.settle_pending()

        active = await self.raids.get_active_run()
        if active:
            if active.is_open:
                self.logger.send_log(
                    "raid", logging.INFO, f"spawn skipped: run {active.id} is still active"
                )
                return None
            ###Дедлайн прошёл, а задача-экспайр не отработала — закрываем сами,
            ###иначе новый рейд не появится никогда
            await self.expire(active)
            config = await self.raids.get_config()
            if config is None:
                return None

        bosses = await self.monsters.get_random_monsters_by_tag(1, RAID_TAG)
        if not bosses:
            self.logger.send_log("raid", logging.ERROR, f"spawn skipped: no monster tagged {RAID_TAG}")
            return None

        boss: Monster = bosses[0]
        max_hp = config.hp_for(config.difficulty_multiplier)
        run = await self.raids.create_run(
            boss.id, max_hp, datetime.now() + config.duration, config.difficulty_multiplier
        )
        if run is None:
            return None

        self.logger.send_log(
            "raid", logging.INFO,
            f"run {run.id} spawned: {boss.name}, {max_hp} hp, x{run.difficulty_multiplier}",
        )
        await self.__broadcast("raid_spawn", {
            "run_id": run.id,
            "monster_name": boss.name,
            "monster_desc": boss.description,
            "utf8_icon": boss.utf8_icon or "",
            "max_hp": max_hp,
            "hours": config.duration_hours,
            "cooldown_hours": config.cooldown_hours,
        })
        return run

    async def expire(self, run: Optional[RaidRun] = None, *, force: bool = False) -> Optional[RaidRun]:
        """Закрыть рейд, который не убили за отведённое окно, и облегчить следующий."""
        target = run or await self.raids.get_active_run()
        ###Задача стоит ежедневно, поэтому без проверки дедлайна она закрыла бы
        ###и свежий рейд, заспавненный пять минут назад
        if target is None or target.status != RaidStatus.ACTIVE or (target.is_open and not force):
            return None

        closed = await self.raids.close_run(target.id, RaidStatus.EXPIRED)
        if closed is None:
            return None

        config = await self.raids.get_config()
        if config:
            await self.raids.update_config(difficulty_multiplier=config.next_multiplier(False))

        monster = await self.__monster(closed.monster_id)
        await self.__broadcast("raid_expire", {
            "run_id": closed.id,
            "monster_name": monster.name if monster else "",
            "utf8_icon": (monster.utf8_icon or "") if monster else "",
            "max_hp": closed.max_hp,
            "total_damage": closed.dealt_damage,
            "participants": await self.raids.count_participants(closed.id),
        })
        self.logger.send_log(
            "raid", logging.INFO,
            f"run {closed.id} expired at {closed.dealt_damage}/{closed.max_hp} hp",
        )
        return closed

    async def kill(self, run_id: int) -> Optional[RaidRun]:
        closed = await self.raids.close_run(run_id, RaidStatus.KILLED)
        if closed is None:
            return None
        config = await self.raids.get_config()
        await self.__on_kill(closed, config)
        return closed

    async def heal(self, run_id: int) -> Optional[RaidRun]:
        run = await self.raids.get_run(run_id)
        config = await self.raids.get_config()
        if run is None or not run.is_open or config is None:
            return None
        return await self.__on_heal(run, config)

    async def report_damage(self, user: User, damage: int,
                            run_id: Optional[int] = None) -> RaidAttempt:
        """Зачесть урон попытки в общее здоровье босса.

        run_id — рейд, против которого игрок начинал: босса могли добить другие,
        и тогда урон честно не засчитывается, а экран показывает закрытый рейд.
        """
        run = await self.raids.get_run(run_id) if run_id else await self.raids.get_active_run()
        config = await self.raids.get_config()

        if run is None or not run.is_open:
            ###Босса добили другие или окно вышло: урон не зачтён, но остаток
            ###здоровья показываем честный, а не ноль
            return RaidAttempt(
                closed=True,
                remaining_hp=run.current_hp if run else 0,
                max_hp=run.max_hp if run else 0,
                killed=run.is_killed if run else False,
            )

        result = await self.raids.apply_damage(run.id, damage, user.tg_id)
        if result is None:
            return RaidAttempt(
                closed=True, remaining_hp=run.current_hp, max_hp=run.max_hp,
                killed=run.is_killed,
            )

        attempt = RaidAttempt(
            credited=result.credited,
            overkill=max(0, damage - result.credited),
            remaining_hp=result.run.current_hp,
            max_hp=result.run.max_hp,
            killed=result.killed,
        )

        own = await self.raids.get_reward(run.id, user.tg_id)
        attempt.own_damage = own.damage if own else 0
        attempt.participants = await self.raids.count_participants(run.id)
        attempt.seconds_left = 0 if result.killed else result.run.seconds_left

        if result.killed:
            attempt.payout = await self.__on_kill(result.run, config, user.tg_id)
        elif config and result.run.heal_needed(config):
            healed = await self.__on_heal(result.run, config)
            if healed:
                attempt.healed = healed.heal_amount or 0
                attempt.remaining_hp = healed.current_hp

        return attempt

    async def settle_pending(self) -> int:
        """Дораздать награды рейда, который закрыли, но не выплатили."""
        run = await self.raids.get_unsettled_run()
        if run is None:
            return 0
        paid = await self.__settle(run, None)
        self.logger.send_log(
            "raid", logging.INFO, f"settled pending run {run.id}: {len(paid)} rewards"
        )
        return len(paid)

    async def __on_kill(self, run: RaidRun, config: Optional[RaidConfig],
                        user_tg_id: Optional[int] = None) -> Optional[RaidPayout]:
        payouts = await self.__settle(run, config)
        participants = await self.raids.get_participants(run.id)
        leaderboard = []
        for participant in sorted(participants, key=lambda entry: -entry.damage):
            user = await self.users.get_user(tg_id=participant.user_tg_id)
            leaderboard.append({
                "user_tg_id": participant.user_tg_id,
                "user_name": user.tg_name if user and user.tg_name else f"Игрок {participant.user_tg_id}",
                "damage": participant.damage,
            })

        ###Следующий рейд становится сложнее на шаг из конфига
        if config:
            await self.raids.update_config(difficulty_multiplier=config.next_multiplier(True))

        monster = await self.__monster(run.monster_id)
        await self.__broadcast("raid_kill", {
            "run_id": run.id,
            "monster_name": monster.name if monster else "",
            "utf8_icon": (monster.utf8_icon or "") if monster else "",
            "max_hp": run.max_hp,
            "participants": len(leaderboard),
            "leaderboard": leaderboard,
            "money_min": config.reward_money_min if config else 0,
            "money_max": config.reward_money_max if config else 0,
        })
        self.logger.send_log(
            "raid", logging.INFO, f"run {run.id} killed, {len(payouts)} rewards paid"
        )
        return payouts.get(user_tg_id)

    async def __on_heal(self, run: RaidRun, config: RaidConfig) -> Optional[RaidRun]:
        """Единственный за рейд хил на случай всплеска урона."""
        healed = await self.raids.heal_run(run.id, config.heal_amount(run.max_hp))
        if healed is None:
            return None

        monster = await self.__monster(healed.monster_id)
        await self.__broadcast("raid_heal", {
            "run_id": healed.id,
            "monster_name": monster.name if monster else "",
            "utf8_icon": (monster.utf8_icon or "") if monster else "",
            "healed": healed.heal_amount or 0,
            "current_hp": healed.current_hp,
            "max_hp": healed.max_hp,
            "seconds_left": healed.seconds_left,
        })
        self.logger.send_log(
            "raid", logging.INFO, f"run {healed.id} healed for {healed.heal_amount}"
        )
        return healed

    async def __settle(self, run: RaidRun,
                       config: Optional[RaidConfig]) -> Dict[int, RaidPayout]:
        """Заплатить всем, кто нанёс урон. Повторный вызов безопасен."""
        if config is None:
            config = await self.raids.get_config()

        participants: List[RaidReward] = await self.raids.get_participants(run.id)
        paid: Dict[int, RaidPayout] = {}
        for participant in participants:
            payout = await self.__pay(run.id, participant, config)
            if payout:
                paid[participant.user_tg_id] = payout

        await self.__crown_leader(participants)
        await self.raids.mark_run_rewarded(run.id)
        return paid

    async def __crown_leader(self, participants: List[RaidReward]) -> None:
        """Ачивка «Рейд лидер» — одному, кто внёс больше всех урона за весь рейд.

        Список отсортирован по первому удару, поэтому при равном уроне лидером
        становится тот, кто раньше начал долбить: итог один на любом повторе
        выплаты, и игроки не спорят, кому достался венок.
        """
        best: Optional[RaidReward] = None
        for participant in participants:
            if participant.damage > 0 and (best is None or participant.damage > best.damage):
                best = participant
        if best is None:
            return

        leader = await self.users.get_user(tg_id=best.user_tg_id)
        if leader is None:
            return
        await AchievementManager().notify(leader, Event.RAID_END, {Metric.RAID_TOP_DAMAGE: 1})

    async def __pay(self, run_id: int, participant: RaidReward,
                    config: Optional[RaidConfig]) -> Optional[RaidPayout]:
        if participant.is_paid or config is None:
            return None

        money = random.randint(config.reward_money_min, config.reward_money_max)
        item: Optional[BaseItem] = await self.users.get_random_item_by_tag(REWARD_ITEM_TAG)

        ###Строка награды занимается до выдачи, а не после: иначе два одновременных
        ###закрытия рейда заплатят одному игроку дважды
        if not await self.raids.mark_rewarded(
            run_id, participant.user_tg_id, money, item.id if item else None
        ):
            return None

        user = await self.users.get_user(tg_id=participant.user_tg_id)
        if user is None:
            self.logger.send_log(
                "raid", logging.WARNING,
                f"run {run_id}: reward skipped, user {participant.user_tg_id} not found",
            )
            return None

        if item:
            await self.users.user_item_transaction(user, item)
        await self.users.update(user, money=user.money + money)

        payout = RaidPayout(
            money=money,
            item_id=item.id if item else None,
            item_title=item.title if item else "",
            item_icon=(item.utf8_icon or "") if item else "",
        )
        await self.__notify_reward(user, payout)
        return payout

    async def __notify_reward(self, user: User, payout: RaidPayout) -> None:
        if not self.notifier:
            return
        try:
            await self.notifier.notifivcate(
                user.tg_id, self.dict.raid_reward(user, payout),
                chat_id=user.chat_id or user.tg_id,
            )
        except Exception as error:
            self.logger.send_log("raid", logging.ERROR, f"reward notify error: {error}")

    async def __monster(self, monster_id: int) -> Optional[Monster]:
        found = await self.monsters.get_monsters_by_ids([monster_id])
        return found[0] if found else None

    async def __broadcast(self, event: str, data: Dict) -> None:
        if not self.broadcaster:
            return
        try:
            await self.broadcaster(event, data)
        except Exception as error:
            self.logger.send_log("raid", logging.ERROR, f"broadcast {event} error: {error}")
