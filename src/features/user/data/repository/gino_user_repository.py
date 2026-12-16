
from features.bestiary.data.repository.gino_bestiary_repository import GinoBestiaryRepository
from features.game_engine.data.repository.gino_bot_settings_repository import GinoBotSettingsRepository
from features.notifications.data.repository.gino_notification_repository import DEFAULT_MAX_ENERGY
from features.user.data.models.user_inventory_link_orm import UserInventoryLinkORM
from features.user.data.repository.user_repository import IUserRepository
from features.user.data.models.user_stats_orm import UserStatsORM
from features.user.data.dtos.user_dto import InventoryItem, User
from features.items.data.models.base_item_dto import BaseItem
from features.user.data.models.user_model_orm import UserORM
from features.user.data.models.role_orm import UserRoleORM
from features.items.data.models.item_orm import ItemORM
from features.battles.loot_manager import DropTags
from core.services.data_base.db_model import db
from core.utils.app_herald import AppHerald
from core.data.data_base import DataBase
from typing import Any, List, Optional
from core.consts.config import Prefs
from core.consts.consts import Consts
from sqlalchemy import func, select
from cachetools import TTLCache
from sqlalchemy import and_
import logging


class GinoUserRepository(IUserRepository):
    _instance = None
    db = DataBase()
    prefs = Prefs()
    bestiary_repo = GinoBestiaryRepository()
    _cache:TTLCache
    _tg_id_map:TTLCache
    
    logger:AppHerald = AppHerald()

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._cache = TTLCache(maxsize=100, ttl=86400)
            cls._instance._tg_id_map = TTLCache(maxsize=100, ttl=86400)
        return cls._instance

    def __init__(self):
        if not hasattr(self, 'initialized'):
            self.initialized = True

    def _add_to_cache(self, user: User) -> None:
        """метод заполнения кэш-карт User"""
        if not Consts.REPOSITORY_CACHE_ENABLED:
            return

        self._cache[user.id] = user
        self._tg_id_map[user.tg_id] = user.id

        self.logger.send_log("user_repo", logging.INFO, f"cache update id_{user.id}:tg_id_{user.tg_id}")

    def _get_cache_user(self, tg_id: Optional[int] = None, 
                       id: Optional[int] = None) -> Optional[User]:
        if id is not None and id in self._cache:
            return self._cache[id]

        if tg_id is not None:
            user_id = self._tg_id_map.get(tg_id)
            if user_id is not None and user_id in self._cache:
                return self._cache[user_id]
            
        return None
    
    def clear_cache(self):
        self._cache.clear()
        self._tg_id_map.clear()
        self.logger.send_log("user_repo", logging.INFO, "user cache cleared")

    def clear_user_cache(self, user:User):
        self._cache.pop(user.id, None)
        self._tg_id_map.pop(user.tg_id, None)

    async def get_user(self, tg_id: Optional[int] = None, 
                       id: Optional[int] = None,
                       last_daily_draw_winner: Optional[bool] = None) -> Optional[User]:
        
        if (not tg_id and not id): return None
        
        cache_user = self._get_cache_user(tg_id=tg_id, id=id)
        if cache_user:
            return cache_user

        try:
            query = (
                select([UserORM, UserStatsORM])
                .select_from(UserORM.outerjoin(UserStatsORM))
            )

            if tg_id is not None:
                query = query.where(UserORM.tg_id == tg_id)

            if id is not None:
                query = query.where(UserORM.id == id)

            if last_daily_draw_winner is not None:
                query = query.where(UserORM.last_daily_draw_winner == last_daily_draw_winner)            
            
            row = await query.gino.load((UserORM, UserStatsORM)).first()
            if not row:
                return None

            db_user: UserORM
            db_stats: Optional[UserStatsORM]
            (db_user, db_stats) = row

            user_dto = User.model_validate(db_user)

            if db_stats:
                user_dto.trash_loto_money_wins = db_stats.trash_loto_money_wins
                user_dto.trash_loto_length_wins = db_stats.trash_loto_length_wins
                user_dto.trash_loto_jackpots = db_stats.trash_loto_jackpots
                user_dto.trash_loto_spins = db_stats.trash_loto_spins

                user_dto.dice_games = db_stats.dice_games
                user_dto.dice_minor_wins = db_stats.dice_minor_wins
                user_dto.dice_major_wins = db_stats.dice_major_wins

                user_dto.gladiators_bet = db_stats.gladiators_bet
                user_dto.gladiators_bet_win = db_stats.gladiators_bet_win

                user_dto.duels_count = db_stats.duels_count
                user_dto.duels_win_count = db_stats.duels_win_count
                user_dto.good_hunting_count = db_stats.good_hunting_count
                user_dto.fish_caught_count = db_stats.fish_caught_count
                user_dto.fish_caught_weight = db_stats.fish_caught_weight

            await self.load_user_inventory(user_dto)

            self._add_to_cache(user_dto)

            return user_dto
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"get user  error: {error}")
            return None
        
    async def get_users(self, chat_id: Optional[int] = None,
                        last_daily_draw_winner: Optional[bool] = None) -> List[User]: 
        
        try:
            query = select([UserORM.id, UserORM.tg_id]).select_from(UserORM)
        
            if chat_id is not None:
                query = query.where(UserORM.chat_id == chat_id)
                
            if last_daily_draw_winner is not None:
                query = query.where(UserORM.last_daily_draw_winner == last_daily_draw_winner)
                
            rows = await query.gino.all()
            if not rows:
                return []

            result: List[User] = []
            ids_to_fetch_from_db: List[int] = []

            for row in rows:
                user_id = row[0]
                tg_id = row[1]

                cache_user = self._get_cache_user(tg_id=tg_id, id=user_id)
                
                if cache_user:
                    result.append(cache_user)
                else:
                    ids_to_fetch_from_db.append(user_id)

            if ids_to_fetch_from_db:
                db_query = (
                    select([UserORM, UserStatsORM])
                    .select_from(UserORM.outerjoin(UserStatsORM))
                    .where(UserORM.id.in_(ids_to_fetch_from_db))
                )
                db_rows = await db_query.gino.load((UserORM, UserStatsORM)).all()
                
                for db_row in db_rows:
                    db_user: UserORM
                    db_stats: UserStatsORM
                    db_user, db_stats = db_row
                    
                    user_dto = User.model_validate(db_user)
                    if db_stats:
                        user_dto.trash_loto_money_wins = db_stats.trash_loto_money_wins
                        user_dto.trash_loto_length_wins = db_stats.trash_loto_length_wins
                        user_dto.trash_loto_jackpots = db_stats.trash_loto_jackpots
                        user_dto.trash_loto_spins = db_stats.trash_loto_spins

                        user_dto.dice_games = db_stats.dice_games
                        user_dto.dice_minor_wins = db_stats.dice_minor_wins
                        user_dto.dice_major_wins = db_stats.dice_major_wins

                        user_dto.gladiators_bet = db_stats.gladiators_bet
                        user_dto.gladiators_bet_win = db_stats.gladiators_bet_win

                        user_dto.duels_count = db_stats.duels_count
                        user_dto.duels_win_count = db_stats.duels_win_count
                        user_dto.good_hunting_count = db_stats.good_hunting_count
                        user_dto.fish_caught_count = db_stats.fish_caught_count
                        user_dto.fish_caught_weight = db_stats.fish_caught_weight

                    await self.load_user_inventory(user_dto)
                    
                    self._add_to_cache(user_dto)
                    result.append(user_dto)

            return result
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"get users  error: {error}")
            return []
        
    async def __starting_energy(self, chat_id: int) -> int:
        """Стартовая энергия = потолок чата из bot_settings: иначе новичок приходит
        с дефолтом колонки users.energy, а не с полным баком"""
        settings = await GinoBotSettingsRepository().get_settings_if_exists(chat_id)
        return settings.max_users_energy if settings is not None else DEFAULT_MAX_ENERGY

    async def add(self, tg_id: int, tg_name: str, length: int, custom_title: str, chat_id:int):
        try:
            user = UserORM(tg_id = tg_id, 
                                tg_name = tg_name, 
                                length = length, 
                                role_id = await self.get_role_id_by_name("member"),
                                custom_title = custom_title, 
                                chat_id = chat_id,
                                energy = await self.__starting_energy(chat_id))
            await user.create()

            stats = UserStatsORM(
                user_id=user.id,
                trash_loto_money_wins=0,
                trash_loto_length_wins=0,
                trash_loto_jackpots=0,
                trash_loto_spins=0,
                dice_minor_wins=0,
                dice_major_wins=0,
                dice_games=0,
                gladiators_bet=0,
                gladiators_bet_win=0,
                good_hunting_count=0,
                fish_caught_count=0,
                fish_caught_weight=0,
                duels_win_count=0,
                duels_count=0,
            )
            await stats.create()

            return True
        except Exception as error: 
            self.logger.send_log("user_repo", logging.ERROR, f"user create error: {error}")
            return False
        
    
    async def update(self, user: User, **kwargs: Any) -> bool:
        if not kwargs:
            return True
        
        user_args = {}
        stats_args = {}
        
        for key, value in kwargs.items():
            if key in UserStatsORM.__table__.c:
                stats_args[key] = value
            elif key in UserORM.__table__.c:
                user_args[key] = value

        try:
            async with db.transaction():
                if user_args:
                        await UserORM.update.values(**user_args).where(UserORM.id == user.id).gino.status()
                        
                if stats_args:
                    await UserStatsORM.update.values(**stats_args).where(UserStatsORM.user_id == user.id).gino.status()
                
            cached_user = self._cache.get(user.id)
            
            index_needs_update = False
            
            for key, value in kwargs.items():
                if cached_user and hasattr(cached_user, key):
                    setattr(cached_user, key, value)
                if hasattr(user, key):
                    setattr(user, key, value)
                    
                if key == "tg_id":
                    index_needs_update = True


            if not cached_user:
                self._add_to_cache(user)
            elif index_needs_update:
                self._add_to_cache(cached_user)

            return True
            
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"Update user error: {error}")
            return False
    
    async def user_item_transaction(self, user:User, item:BaseItem, quantity:int = 1) -> bool:
        try:
            if (quantity < 0):
                return await self.__consume_user_items(user, item, -quantity)

            existed_item: UserInventoryLinkORM = await UserInventoryLinkORM.\
                query.where(and_(UserInventoryLinkORM.product_id == item.id,
                                 UserInventoryLinkORM.user_id == user.id,
                                 UserInventoryLinkORM.meta.is_(None))).gino.first()

            new_quantity = quantity if not existed_item else (existed_item.quantity or 0) + quantity
            if (existed_item):
                await UserInventoryLinkORM.update.where(UserInventoryLinkORM.id == existed_item.id).\
                    values(quantity=new_quantity).gino.status()
            else:
                new_item = UserInventoryLinkORM(
                    user_id = user.id,
                    product_id = item.id,
                    quantity = new_quantity
                )
                await new_item.create()

            await self.bestiary_repo.register_item(user, item)
            await self.__sync_cached_item(user, item)

            return True
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"item transaction error: {error}")
            return False

    async def __consume_user_items(self, user:User, item:BaseItem, need:int) -> bool:
        """Списание выбранного предмета: конкретной строки-экземпляра либо стопок.
        Ранее UPDATE шёл по product_id и перезаписывал все строки предмета одним числом."""
        meta = getattr(item, "meta", None) or {}
        instance_id = getattr(item, "instance_id", None)

        filters = [UserInventoryLinkORM.product_id == item.id,
                   UserInventoryLinkORM.user_id == user.id]
        if (meta.get("instance_ids")):
            filters.append(UserInventoryLinkORM.id.in_(meta["instance_ids"]))
        elif (instance_id is not None):
            filters.append(UserInventoryLinkORM.id == instance_id)
        else:
            filters.append(UserInventoryLinkORM.meta.is_(None))

        rows = await UserInventoryLinkORM.query.where(and_(*filters)).\
            order_by(UserInventoryLinkORM.id).gino.all()

        if (sum(row.quantity or 0 for row in rows) < need):
            self.logger.send_log("user_repo", logging.WARNING,
                                 f"item {item.id} consume {need}, user {user.id} has less")
            return False

        left = need
        for row in rows:
            if (left <= 0 or not row.quantity or row.quantity <= 0):
                continue
            take = min(row.quantity, left)
            left -= take
            rest = row.quantity - take
            if (rest > 0):
                await UserInventoryLinkORM.update.where(UserInventoryLinkORM.id == row.id).\
                    values(quantity=rest).gino.status()
            else:
                await UserInventoryLinkORM.delete.where(UserInventoryLinkORM.id == row.id).gino.status()

        await self.__sync_cached_item(user, item)

        return True

    async def __sync_cached_item(self, user:User, item:BaseItem) -> None:
        """Кэш-карта инвентаря пересобирается по строкам базы: стопка и каждый экземпляр
        отдельно, иначе после списания в /me висят несуществующие предметы."""
        rows = await UserInventoryLinkORM.query.where(and_(UserInventoryLinkORM.product_id == item.id,
                                                           UserInventoryLinkORM.user_id == user.id)).gino.all()
        rows = [row for row in rows if (row.quantity or 0) > 0]
        stacked = sum(row.quantity for row in rows if not row.meta)
        instances = {row.id: row.quantity for row in rows if row.meta}

        for cached in [i for i in user.inventory if i.id == item.id]:
            new_quantity = stacked if cached.instance_id is None else instances.pop(cached.instance_id, 0)
            if (new_quantity <= 0):
                user.inventory.remove(cached)
            else:
                cached.quantity = new_quantity

        if (stacked > 0 and not any(i.id == item.id and i.instance_id is None for i in user.inventory)):
            new_dto = InventoryItem(
                id=item.id,
                user_id=user.id,
                quantity=stacked,
                price=item.price,
                title=item.title,
                tag=item.tag,
                description=item.description,
                action=item.action,
                utf8_icon=item.utf8_icon
            )
            user.inventory.append(new_dto)

    async def add_item_instance(self, user: User, item: BaseItem, meta: Optional[dict] = None) -> Optional[int]:
        try:
            link = UserInventoryLinkORM(
                user_id=user.id,
                product_id=item.id,
                quantity=1,
                meta=meta
            )
            await link.create()

            weight = (meta or {}).get("weight_kg")
            record_value = float(weight) if isinstance(weight, (int, float)) else None
            await self.bestiary_repo.register_item(user, item, record_value)

            user.inventory.append(InventoryItem(
                id=item.id,
                user_id=user.id,
                quantity=1,
                instance_id=link.id,
                meta=meta,
                price=item.price,
                title=item.title,
                tag=item.tag,
                description=item.description,
                action=item.action,
                utf8_icon=item.utf8_icon
            ))

            return link.id
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"add item instance error: {error}")
            return None

    async def user_sell_item_transaction(self, user: User, item_id: int, refund_price: int, quantity: int = 1,
                                         instance_id: Optional[int] = None) -> bool:
        if quantity <= 0:
            return False

        try:
            if instance_id is not None:
                existed_item: UserInventoryLinkORM = await UserInventoryLinkORM.\
                    query.where(and_(UserInventoryLinkORM.id == instance_id,
                                     UserInventoryLinkORM.user_id == user.id)).gino.first()

                if not existed_item or existed_item.quantity < quantity:
                    return False

                new_quantity = existed_item.quantity - quantity

                if new_quantity > 0:
                    await UserInventoryLinkORM.update.where(
                        UserInventoryLinkORM.id == instance_id
                    ).values(quantity=new_quantity).gino.status()
                else:
                    await UserInventoryLinkORM.delete.where(
                        UserInventoryLinkORM.id == instance_id
                    ).gino.status()

                inventory_item = next((i for i in user.inventory if i.instance_id == instance_id), None)
                if inventory_item:
                    if new_quantity > 0:
                        inventory_item.quantity = new_quantity
                    else:
                        user.inventory.remove(inventory_item)
            else:
                existed_item: UserInventoryLinkORM = await UserInventoryLinkORM.\
                    query.where(and_(UserInventoryLinkORM.product_id == item_id,
                                     UserInventoryLinkORM.user_id == user.id,
                                     UserInventoryLinkORM.meta.is_(None))).gino.first()

                if not existed_item or existed_item.quantity < quantity:
                    return False

                new_quantity = existed_item.quantity - quantity

                if new_quantity > 0:
                    await UserInventoryLinkORM.update.where(
                        UserInventoryLinkORM.id == existed_item.id
                    ).values(quantity=new_quantity).gino.status()
                else:
                    await UserInventoryLinkORM.delete.where(
                        UserInventoryLinkORM.id == existed_item.id
                    ).gino.status()

                inventory_item = next((i for i in user.inventory
                                       if i.id == item_id and i.instance_id is None), None)
                if inventory_item:
                    if new_quantity > 0:
                        inventory_item.quantity = new_quantity
                    else:
                        user.inventory.remove(inventory_item)

            new_money = await self.add_money(user, refund_price)
            if new_money is None:
                self.logger.send_log("user_repo", logging.ERROR,
                                     f"item sell payout failed, instance may be lost: user {user.id} sum {refund_price}")
                return False

            return True
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"item sell transaction error: {error}")
            return False
        
    async def increment_energy(self, user: User, amount: int, cap: int) -> Optional[int]:
        """Атомарный прирост энергии с потолком: не перезаписывает параллельные
        списывания и не поднимает энергию выше cap. Возвращает новое значение,
        либо None если энергия уже на потолке. Ошибки базы пробрасывает наружу:
        для движка восстановления None и сбой — разные ситуации (сбой нельзя
        принимать за «уже полно», иначе таймер будет потерян)."""
        try:
            stmt = UserORM.update.where(
                and_(UserORM.id == user.id, UserORM.energy < cap)
            ).values(
                energy=func.least(UserORM.energy + amount, cap)
            ).returning(UserORM.energy)

            new_energy = await db.scalar(stmt)
            if new_energy is None:
                return None

            self.__sync_cached_energy(user, new_energy)
            return new_energy
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"increment energy error: {error}")
            raise

    async def decrement_energy(self, user: User, amount: int = 1) -> Optional[int]:
        """Атомарное списывание энергии: гонка двух процессов не уведёт энергию
        в минус и не спишет её дважды с устаревшего значения кэша."""
        try:
            stmt = UserORM.update.where(
                and_(UserORM.id == user.id, UserORM.energy >= amount)
            ).values(
                energy=UserORM.energy - amount
            ).returning(UserORM.energy)

            new_energy = await db.scalar(stmt)
            if new_energy is None:
                return None

            self.__sync_cached_energy(user, new_energy)
            return new_energy
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"decrement energy error: {error}")
            return None

    def __sync_cached_energy(self, user: User, new_energy: int) -> None:
        user.energy = new_energy
        cached_user = self._cache.get(user.id)
        if cached_user:
            cached_user.energy = new_energy

    async def refresh_energy(self, user: User) -> int:
        """Энергию меняют оба процесса: бот выдаёт её предметами и лото, API
        списывает и восстанавливает, а кэш у каждого свой и живёт сутки.
        Перед показом и перед решением о списании значение перечитывается из базы,
        иначе /me и мини-игры показывают разный бак."""
        try:
            row = await select([UserORM.energy]).where(UserORM.id == user.id).gino.first()
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"refresh energy error: {error}")
            return user.energy

        if row is None:
            return user.energy

        self.__sync_cached_energy(user, row[0] if row[0] is not None else 0)
        return user.energy

    async def add_money(self, user: User, amount: int) -> Optional[int]:
        """Атомарное начисление денег: продажи идут и из бота, и из мини-игр,
        а кэш каждого процесса свой — запись с устаревшего значения затёрла бы
        чужую выплату. Возвращает новый баланс."""
        try:
            stmt = UserORM.update.where(
                UserORM.id == user.id
            ).values(
                money=UserORM.money + amount
            ).returning(UserORM.money)

            new_money = await db.scalar(stmt)
            if new_money is None:
                return None

            self.__sync_cached_money(user, new_money)
            return new_money
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"add money error: {error}")
            return None

    def __sync_cached_money(self, user: User, new_money: int) -> None:
        user.money = new_money
        cached_user = self._cache.get(user.id)
        if cached_user:
            cached_user.money = new_money

    async def update_users_money_by_chat(self, chat_id: int, money:int) -> bool:
        try:
            await UserORM.update.where(UserORM.chat_id == chat_id).values(
                money=UserORM.money + money).gino.status()
            
            self.clear_cache()

            return True
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"update user error: {error}")
            return False
    
    async def load_user_inventory(self, user:User) -> None:
        try:
            query = (
                select([UserInventoryLinkORM, ItemORM])
                .select_from(ItemORM.join(UserInventoryLinkORM))
                .where(
                    and_(
                        UserInventoryLinkORM.user_id == user.id,
                        UserInventoryLinkORM.quantity > 0
                    )
                )
            )

            rows = await query.gino.load((UserInventoryLinkORM, ItemORM)).all()

            for row in rows:
                db_item: ItemORM
                db_user_inventory_link: UserInventoryLinkORM

                db_user_inventory_link, db_item = row

                inventory_item_dto = InventoryItem.from_orm(user.id, db_item, db_user_inventory_link) 

                if db_item:
                    inventory_item_dto.price = db_item.price
                    inventory_item_dto.title = db_item.title
                    inventory_item_dto.tag = db_item.tag
                    inventory_item_dto.description = db_item.description
                    inventory_item_dto.action = db_item.action
                    inventory_item_dto.utf8_icon = db_item.utf8_icon

                user.inventory.append(inventory_item_dto)
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"get user inventory error: {error}")
            return None
        
    async def get_user_heal_items(self, user:User) -> List[InventoryItem]:
        try:
            query = (
                select([UserInventoryLinkORM, ItemORM])
                .select_from(ItemORM.join(UserInventoryLinkORM))
                .where(
                    and_(
                        ItemORM.action.ilike(f"%heal%"), 
                        UserInventoryLinkORM.user_id == user.id,
                        UserInventoryLinkORM.quantity > 0
                    )
                )
            )

            rows = await query.gino.load((UserInventoryLinkORM, ItemORM)).all()
            items:List[InventoryItem] = []

            for row in rows:
                db_item: ItemORM
                db_user_inventory_link: UserInventoryLinkORM

                db_user_inventory_link, db_item = row

                inventory_item_dto = InventoryItem.from_orm(user.id, db_item, db_user_inventory_link) 

                if db_item:
                    inventory_item_dto.price = db_item.price
                    inventory_item_dto.title = db_item.title
                    inventory_item_dto.tag = db_item.tag
                    inventory_item_dto.description = db_item.description
                    inventory_item_dto.action = db_item.action
                    inventory_item_dto.utf8_icon = db_item.utf8_icon

                items.append(inventory_item_dto)

            return items
        except Exception as error:
            print(f"get user heal items error: {error}")
            return []
        
    async def get_item_by_id(self, item_id:int) -> Optional[BaseItem]:
        try:
            item_db = await ItemORM.query.where(ItemORM.id == item_id).gino.first()
            return BaseItem.model_validate(item_db)
        except Exception as error:
            print(f"add to inventory error: {error}")
            return None
        
    async def get_all_items(self) -> List[BaseItem]:
        try:
            items_db = await ItemORM.query.order_by(ItemORM.id).gino.all()
            return [BaseItem.model_validate(item_db) for item_db in items_db]
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"get all items error: {error}")
            return []

    async def get_random_item_by_tag(self, tag:DropTags) -> Optional[BaseItem]:
        try:
            item_db = await ItemORM.query.order_by(func.random()).\
                    where(ItemORM.tag.ilike(f"%{tag.name}%")).gino.first()
            
            return BaseItem.model_validate(item_db)
        except Exception as error:
            print(f"get item by tag error: {error}")
            return None
        
    async def get_place_in_top_by_member(self, tg_id:int) -> int:
        subquery = (
            select([
                UserORM.tg_id,
                func.row_number().over(order_by=UserORM.length.desc()).label("rank")
            ])
            .alias("top_list")
        )
        
        main_query = select([subquery.c.rank]).where(subquery.c.tg_id == tg_id)
        result = await main_query.gino.scalar()
        
        return result if result is not None else -1
    
    async def is_admin(self, tg_id: int) -> bool: 
        try:
            super_users : List = self.prefs.super_users
            user:User = await self.get_user(tg_id)
            return (user is not None and user.role_id == 1) or f'{tg_id}' in super_users
        except Exception as error:
            self.logger.send_log("user_repo", logging.ERROR, f"check role error: {error}")
            return False
        
    async def get_role_id_by_name(self, name: str) -> int:
        try:
            role = await UserRoleORM.query.where(UserRoleORM.name == name).gino.first()
            return role.id
        except:
            return None
    
    async def change_reputation(self, source_id: str, target_id: str, delta: int) -> None:
        """Изменить репутацию (например, уменьшить при пакости)"""
        return