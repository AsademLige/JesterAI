from features.achievement.domain.achievement_manager import AchievementManager
from features.achievement.data.models.achievement_dto import Event, Metric
from features.user.data.repository.user_repository import IUserRepository
from features.items.data.models.inventory_item_dto import InventoryItem
from features.items.data.models.base_item_dto import BaseItem
from features.notifications.domain.notification_manager import NotificationManager
from features.notifications.data.models.notification_dto import NotificationKind
from features.game_engine.domain.energy_timer_sync import sync_energy_timer
from core.utils.text_processing import TextProcessing as tp
from features.battles.battle_unit_entity import BattleUnit
from features.user.data.dtos.user_dto import User
from core.consts.dictionary import Dictionary
from core.consts.consts import Consts
from datetime import datetime, timedelta
from typing import List, Optional, Tuple
from core.data.data_base import DataBase
from core.consts.config import Prefs
from core.utils.utils import Utils
from enum import Enum
import random
import json


def get_instance_sell_price(item: InventoryItem, weight_kg: Optional[float]) -> int:
    """Цена продажи одного экземпляра: четверть стоимости предмета (магазинная
    цена удвоена, продажа остаётся на уровне прежней половины),
    для взвешенных (рыба) — множитель по весу 0.5 + вес/4 (2 кг = базовая цена)."""
    base = item.price // 4
    if weight_kg:
        base = int(base * (0.5 + float(weight_kg) / 4))
    return base


def get_item_sell_price(item: InventoryItem, quantity: int = 1) -> int:
    meta = item.meta or {}
    if meta.get("instance_ids"):
        # Группа экземпляров продаётся целиком: сумма цен по весу каждого
        return sum(get_instance_sell_price(item, weight) for weight in meta.get("weights") or [])
    return get_instance_sell_price(item, meta.get("weight_kg")) * quantity


class ItemActions(Enum):
    pencil_timer_decresc = "pencil_timer_decresc"
    dice_timer_decresc = "dice_timer_decresc"
    subtract_length = "subtract_length"
    steal_money = "steal_money"
    steal_item = "steal_item"
    add_length = "add_length"
    mark_user = "mark_user"
    effects = "effects"
    energy = "energy"
    heal = "heal"
    loto = "loto"
    chest = "chest"
    shield = "shield"

class ItemsManager():
    user_repo:IUserRepository
    customer:User

    LOTO_SYMBOLS = ["🍒", "🍎", "🍆", "🍋", "🍇", "🍑"]
    CHEST_TAG_WEIGHTS = {"common": 70, "rare": 25, "epic": 5}
    CHEST_FLAVOR = ["Замок щёлкает с третьего раза...",
                    "Откидываем крышку...",
                    "Замок рассыпается после второго поворота ключа..."]
    def __init__(self, user_repo:IUserRepository):
        self.user_repo = user_repo
        self.db = DataBase()
        self.dict = Dictionary()
        self.prefs = Prefs()

    async def use_item(self, user: User, item: InventoryItem,
                       target:Optional[User] = None, quantity:int = 1,
                       chat_id: Optional[int] = None) -> Optional[str]:
        action = json.loads(item.action)
        effects = action[ItemActions.effects.name]
        user_link:str = self.dict.get_user_link(user.tg_name, user.tg_id)
        target_link:str = self.dict.get_user_link(target.tg_name, target.tg_id) if target else ""
        usage_result:str = ""
        harmful_hit:bool = False
        victim:User = target if target else user
        shield_start:int = victim.shield_charges or 0

        if (ItemActions.shield.name in effects):
            usage_result += await self.activate_shield(user, item)

        if (ItemActions.subtract_length.name in effects):
                per_unit:int = Utils.try_parse_int(effects[ItemActions.subtract_length.name])
                lucky:int = self.__roll_inverted(quantity)
                hurt:int = quantity - lucky - await self.shield_absorb(victim, quantity - lucky)
                if (hurt > 0 or lucky > 0):
                    args = {"user_link1":user_link,
                            "user_link2":target_link,
                            "item_title":f"<code>{item.title}</code>",
                            **self.dict.random_member()}
                    if (await self.length_change_effect(user, victim, item, per_unit * (hurt - lucky), hurt + lucky)):
                        if (hurt > 0):
                            harmful_hit = True
                            message = self.dict.length_decresc_target if target else self.dict.length_decresc
                            usage_result += f"{tp.text_replacement(message, {**args, 'length': self.dict.length_wrapper(per_unit * hurt)}, recursive_parse_args=True)}\n"
                        if (lucky > 0):
                            message = self.dict.length_lucky_target if target else self.dict.length_lucky
                            usage_result += f"{tp.text_replacement(message, {**args, 'length': self.dict.length_wrapper(-per_unit * lucky)}, recursive_parse_args=True)}\n"

        if (ItemActions.energy.name in effects):
            per_unit:int = Utils.try_parse_int(effects[ItemActions.energy.name])
            spoiled:int = self.__roll_spoiled(quantity) if per_unit > 0 else 0
            lucky:int = self.__roll_inverted(quantity) if per_unit < 0 else 0
            plus:int = (quantity - spoiled) if per_unit > 0 else lucky
            minus:int = spoiled if per_unit > 0 else (quantity - lucky)
            minus -= await self.shield_absorb(victim, minus)
            step:int = abs(per_unit)
            gain:int = step * plus
            loss:int = step * minus
            energy:int = gain - loss
            if (plus > 0 or minus > 0):
                base_args = {"user_link1":user_link,
                             "user_link2":target_link,
                             "item_title":f"<code>{item.title}</code>",
                             **self.dict.random_member()}
                add_line = self.dict.energy_lucky_target if target else self.dict.energy_lucky
                loss_line = self.dict.energy_hurt_target if target else self.dict.energy_hurt
                if (per_unit > 0):
                    add_line = self.dict.energy_add_target if target else self.dict.energy_add
                    loss_line = self.dict.energy_spoiled_target if target else self.dict.energy_spoiled
                if (await self.energy_change_effect(user, victim, item, energy, plus + minus)):
                    if (plus > 0):
                        usage_result += f"{tp.text_replacement(add_line, {**base_args, 'energy': gain}, recursive_parse_args=True)}\n"
                    if (minus > 0):
                        harmful_hit = harmful_hit or energy < 0
                        usage_result += f"{tp.text_replacement(loss_line, {**base_args, 'spoiled_note': self.dict.spoiled_note(minus), 'energy': -loss}, recursive_parse_args=True)}\n"
            
        if (ItemActions.add_length.name in effects):
            per_unit:int = Utils.try_parse_int(effects[ItemActions.add_length.name])
            spoiled:int = self.__roll_spoiled(quantity) if per_unit > 0 else 0
            lucky:int = self.__roll_inverted(quantity) if per_unit < 0 else 0
            plus:int = (quantity - spoiled) if per_unit > 0 else lucky
            minus:int = spoiled if per_unit > 0 else (quantity - lucky)
            minus -= await self.shield_absorb(victim, minus)
            step:int = abs(per_unit)
            gain:int = step * plus
            loss:int = step * minus
            length:int = gain - loss
            if (plus > 0 or minus > 0):
                base_args = {"user_link1":user_link,
                             "user_link2":target_link,
                             "item_title":f"<code>{item.title}</code>",
                             **self.dict.random_member()}
                add_line = self.dict.length_lucky_target if target else self.dict.length_lucky
                loss_line = self.dict.length_decresc_target if target else self.dict.length_decresc
                if (per_unit > 0):
                    add_line = self.dict.length_add_target if target else self.dict.length_add
                    loss_line = self.dict.length_spoiled_target if target else self.dict.length_spoiled
                if (await self.length_change_effect(user, victim, item, length, plus + minus)):
                    if (plus > 0):
                        usage_result += f"{tp.text_replacement(add_line, {**base_args, 'length': self.dict.length_wrapper(gain)}, recursive_parse_args=True)}\n"
                    if (minus > 0):
                        harmful_hit = harmful_hit or length < 0
                        usage_result += f"{tp.text_replacement(loss_line, {**base_args, 'spoiled_note': self.dict.spoiled_note(minus), 'length': self.dict.length_wrapper(-loss)}, recursive_parse_args=True)}\n"

        if (ItemActions.pencil_timer_decresc.name in effects and
            await self.reset_pencil_timer(user, target if target else user, item)):
            args = {"user_link1":user_link,
                        "user_link2":target_link,
                    "item_title":f"<code>{item.title}</code>",
                    **self.dict.random_member()}
            message = self.dict.pencil_timer_decresc_target if target else self.dict.pencil_timer_decresc
            usage_result += f"{tp.text_replacement(message,args, recursive_parse_args=True)}\n"

        if (ItemActions.dice_timer_decresc.name in effects and
            await self.reset_dice_game_timer(user, target if target else user, item)):
            args = {"user_link1":user_link,
                    "user_link2":target_link,
                    "item_title":f"<code>{item.title}</code>"}
            message = self.dict.dice_game_timer_decresc_target if target else self.dict.dice_game_timer_decresc
            usage_result += f"{tp.text_replacement(message,args, recursive_parse_args=True)}\n"

        if (ItemActions.steal_item.name in effects and not await self.shield_absorb(victim, 1)):
            steal_item = await self.steal_item(user, target, item)
            harmful_hit = harmful_hit or bool(steal_item)
            if (steal_item):
                args = {"user_link1":user_link,
                    "user_link2":target_link,
                    "item_title":f"<code>{item.title}</code>",
                    "steal_item_title": f"<code>{steal_item.title}</code>"}
                usage_result += f"{tp.text_replacement(self.dict.item_steal_usage, args, recursive_parse_args=True)}\n"
            else:
                usage_result += f"🐀 Попытка кражи не удалась, {target_link} оказался нищуком!\n"

        if (ItemActions.steal_money.name in effects and not await self.shield_absorb(victim, 1)):
            steal_count = Utils.try_parse_int(effects[ItemActions.steal_money.name]) * quantity
            stolen:bool = await self.steal_money(user, target, item, steal_count)
            harmful_hit = harmful_hit or stolen
            if (stolen):
                args = {"user_link1":user_link,
                    "user_link2":target_link,
                    "item_title":f"<code>{item.title}</code>",
                    "money": self.dict.money_wrapper(steal_count)}
                usage_result += f"{tp.text_replacement(self.dict.item_steal_money, args, recursive_parse_args=True)}\n"
            else:
                usage_result += f"🐀 Попытка кражи не удалась, {target_link} оказался нищуком!\n"

        if (ItemActions.loto.name in effects):
            usage_result += await self.instant_loto(user, item, quantity)

        if (ItemActions.chest.name in effects):
            usage_result += await self.open_chest(user, item, quantity)

        if (ItemActions.mark_user.name in effects and not await self.shield_absorb(victim, 1)):
            from apps.tg_bot.handlers.interactive import marked_users
            marked_users[target.tg_id if target else user.tg_id] = (datetime.now(), datetime.now())
            await self.user_repo.user_item_transaction(user, item, -1)
            harmful_hit = True
            usage_result += f"🦠 {user_link} вешает метку на {target_link if target_link else user_link}"

        if ((victim.shield_charges or 0) < shield_start):
            usage_result += f"{self.dict.shield_absorbed(victim, await self.shield_item(victim), victim.shield_charges or 0)}\n"
        
        await AchievementManager().notify(user, Event.ITEM_USED,
                                          {Metric.HARMFUL_ITEM_ON_TARGET: 1}
                                          if (harmful_hit and target and target.id != user.id) else None,
                                          chat_id=chat_id)

        return usage_result
        
    def effects_description(self, item:InventoryItem) -> str: 
        #TODO:Перенести в модель
        action = json.loads(item.action)
        effects = action[ItemActions.effects.name]
        description:str = f"<code>{item.title} - </code>"
        if (ItemActions.heal.name in effects):
            description += f"Лечение: <b>{effects[ItemActions.heal.name]}HP</b>"
        
        return description


    async def activate_shield(self, user: User, item: InventoryItem) -> str:
        """Щит берут на себя и только один за раз: при активном щите предмет остаётся в рюкзаке.
        Запас зарядов задан в action предмета (effects.shield.charges)."""
        if (not Consts.SHIELDS_ENABLED):
            return ""

        charges:int = Utils.try_parse_int((item.shield or {}).get("charges"))
        if (not charges or charges <= 0):
            return ""

        if ((user.shield_charges or 0) > 0):
            return f"{self.dict.shield_already_active(user, await self.shield_item(user))}\n"

        if (not await self.user_repo.user_item_transaction(user, item, -1)):
            return ""

        await self.user_repo.update(user, shield_item_id=item.id, shield_charges=charges)
        return f"{self.dict.shield_activated(user, item, charges)}\n"

    async def shield_absorb(self, victim: User, units:int) -> int:
        """Сколько единиц вреда гасит щит жертвы. Спасённые единицы не применяются
        и не списываются из пачки; shield_item_id остаётся и после поломки — по нему
        подписывают сообщение о последнем ударе."""
        charges:int = victim.shield_charges or 0
        if (not Consts.SHIELDS_ENABLED or units <= 0 or charges <= 0):
            return 0

        left:int = charges - min(charges, units)
        if (not await self.user_repo.update(victim, shield_charges=left)):
            return 0

        return charges - left

    async def shield_item(self, victim: User) -> Optional[BaseItem]:
        """Предмет активного щита из каталога: нужен для иконки и названия в сообщениях."""
        if (not victim.shield_item_id):
            return None
        return await self.user_repo.get_item_by_id(victim.shield_item_id)

    
    def __roll_spoiled(self, quantity:int) -> int:
        """Независимый бросок просрочки на каждую штуку пачки."""
        if Consts.ITEM_SPOILAGE_CHANCE <= 0:
            return 0
        return sum(1 for _ in range(quantity)
                   if random.random() < Consts.ITEM_SPOILAGE_CHANCE)

    def __roll_inverted(self, quantity:int) -> int:
        """Независимый бросок инверта для вредного предмета: единица даёт прибавку
        вместо потерь и не расходует щит."""
        if Consts.ITEM_INVERSION_CHANCE <= 0:
            return 0
        return sum(1 for _ in range(quantity)
                   if random.random() < Consts.ITEM_INVERSION_CHANCE)

    async def length_change_effect(self, user: User, target:User, item:InventoryItem, length_change:int, quantity:int = 1) -> bool:
        if (await self.user_repo.update(target, length=target.length + length_change) 
            and await self.user_repo.user_item_transaction(user, item, -quantity)):
            return True

    async def energy_change_effect(self, user: User, target:User, item:InventoryItem, energy:int, quantity:int = 1) -> bool:
            if (await self.user_repo.update(target, energy=target.energy + energy) 
                and await self.user_repo.user_item_transaction(user, item, -quantity)):
                await sync_energy_timer(target)
                return True
    
    def find_timer_reset_item(self, user:User, effect_name:str) -> Optional[InventoryItem]:
        """Первый предмет инвентаря (котёл), чей action содержит эффект сброса таймера."""
        for item in user.inventory or []:
            if (not item.action):
                continue
            try:
                effects = json.loads(item.action).get(ItemActions.effects.name) or {}
            except (json.JSONDecodeError, AttributeError):
                continue
            if effect_name in effects:
                return item
        return None

    async def consume_timer_reset_item(self, user:User, item:InventoryItem, effect_name:str) -> bool:
        """Списать котёл и сбросить соответствующий таймер."""
        if (effect_name == ItemActions.dice_timer_decresc.name):
            return await self.reset_dice_game_timer(user, user, item)
        if (effect_name == ItemActions.pencil_timer_decresc.name):
            return await self.reset_pencil_timer(user, user, item)
        return False

    async def reset_dice_game_timer(self, user: User, target:User, item:InventoryItem) -> bool:
        if (await self.user_repo.update(target, last_dice_play=datetime.now() - timedelta(hours=1)) 
            and await self.user_repo.user_item_transaction(user, item, -1)):
            ###Кулдаун сброшен — напоминание больше не актуально
            await NotificationManager().cancel(target.tg_id, NotificationKind.DICE_READY)
            return True
        
    async def reset_pencil_timer(self, user: User, target:User, item:InventoryItem) -> bool:
        if (await self.user_repo.update(target, last_length_check=datetime.now() - timedelta(hours=24)) 
            and await self.user_repo.user_item_transaction(user, item, -1)):
            await NotificationManager().cancel(target.tg_id, NotificationKind.PENCIL_READY)
            return True
        
    async def heal_effect(self, user: User, target:BattleUnit, item:InventoryItem, hp:int = 0) -> bool:
        if (await self.user_repo.user_item_transaction(user, item, -1)):
            target.heal(hp)
            return True

    async def steal_item(self, user: User, target:User, item:InventoryItem) -> Optional[InventoryItem]:
        if (target.inventory):
            steal_item:InventoryItem = random.choice(target.inventory)
            if (await self.user_repo.user_item_transaction(user, steal_item) and 
                await self.user_repo.user_item_transaction(target, steal_item, -1) and
                await self.user_repo.user_item_transaction(user, item, -1)):
                return steal_item
        else:
            return None
        
    async def steal_money(self, user: User, target:User, item:InventoryItem, count:int, quantity:int = 1) -> bool:
        if (target.money >= count):
            if (await self.user_repo.update(target, money=target.money - count) and
                await self.user_repo.update(user, money=user.money + count)  and 
                await self.user_repo.user_item_transaction(user, item, - quantity)):
                return True
        else:
            return False

    def __loto_win_combo(self) -> str:
        symbol = random.choice(self.LOTO_SYMBOLS)
        return f"{symbol}{symbol}{symbol}"

    def __loto_lose_combo(self) -> str:
        return "".join(random.sample(self.LOTO_SYMBOLS, 3))

    async def instant_loto(self, user: User, item: InventoryItem, quantity: int = 1) -> str:
        """Моментальный лотерейный билет: 30% пусто, 40% деньги, 30% предмет"""
        if (not await self.user_repo.user_item_transaction(user, item, -quantity)):
            return ""

        from features.battles.loot_manager import DropTags, LootManager

        user_link:str = self.dict.get_user_link(user.tg_name, user.tg_id)
        total_money:int = 0
        lines:List[str] = []

        for _ in range(quantity):
            roll = random.random()

            if (roll < 0.30):
                lines.append(f"{self.__loto_lose_combo()} — пусто! {random.choice(['Можешь туз им подтереть', 'Протер дырку, теперь неликвид', 'Это был билет из прошлогодней партии', 'Все же лохотрон...'])}")
                continue

            if (roll < 0.70):
                base = max(item.price, 5)
                money = random.randrange(base, base * 3 + 1)
                total_money += money
                lines.append(f"{self.__loto_win_combo()} — выигрыш {self.dict.money_wrapper(money)}")
                continue

            tag = random.choices([DropTags.common, DropTags.rare, DropTags.epic],
                                 weights=[70, 25, 5])[0]
            prize = await LootManager.pick_item_by_tag(tag)
            if (prize):
                await self.user_repo.user_item_transaction(user, prize, 1)
                lines.append(f"{self.__loto_win_combo()} — выпадает {prize.utf8_icon or ''} <code>{prize.title}</code>!")
            else:
                base = max(item.price, 5)
                money = random.randrange(base, base * 3 + 1)
                total_money += money
                lines.append(f"{self.__loto_win_combo()} — выигрыш {self.dict.money_wrapper(money)}")

        if (total_money > 0):
            await self.user_repo.update(user, money=user.money + total_money)

        return (f"🎟 {user_link} скребет <code>{item.title}</code>:\n" + 
                "\n".join(lines) + "\n")

    async def open_chest(self, user: User, chest: InventoryItem, quantity: int = 1) -> str:
        """Вскрытие сундука: сгорает пара «сундук + свой ключ», внутри горсть монет и лут.
        Открывает столько сундуков, сколько хватает ключей, остальные остаются в инвентаре."""
        if (not Consts.CHESTS_ENABLED):
            return ""

        config = chest.chest or {}
        key_id = Utils.try_parse_int(config.get("key_item_id"))
        if (key_id is None):
            return ""

        key:Optional[InventoryItem] = next((i for i in user.inventory or []
                                           if i.id == key_id and i.instance_id is None), None)
        opens:int = min(quantity, chest.quantity, key.quantity if key else 0)
        user_link:str = self.dict.get_user_link(user.tg_name, user.tg_id)

        if (opens <= 0):
            needed = key or await self.user_repo.get_item_by_id(key_id)
            if (not needed):
                return ""
            return self.dict.flavor_text(
                f"🔒 {user_link} подёргивает <code>{chest.title}</code>: замок не поддаётся, "
                f"нужен {needed.utf8_icon or ''} <code>{needed.title}</code>\n")

        lines:List[str] = [f"🗝 {user_link} вскрывает <code>{chest.title}</code> ({opens} шт.):"]
        total_money:int = 0

        for _ in range(opens):
            if (not await self.user_repo.user_item_transaction(user, key, -1) or
                not await self.user_repo.user_item_transaction(user, chest, -1)):
                break

            loot:List[str] = []
            for _ in range(Utils.try_parse_int(config.get("items")) or 0):
                prize = await self.__chest_loot(user, config.get("tags"))
                if (prize):
                    loot.append(prize)
            money:int = self.__chest_money(config)
            total_money += money

            found = ([self.dict.money_wrapper(money)] if money > 0 else []) + loot
            lines.append(f"{random.choice(self.CHEST_FLAVOR)}: {', '.join(found) if found else 'пусто!'}")

        if (total_money > 0):
            await self.user_repo.update(user, money=user.money + total_money)

        return self.dict.flavor_text("\n".join(lines) + "\n")

    async def __chest_loot(self, user: User, tags:Optional[List[str]]) -> Optional[str]:
        """Один предмет из пулов сундука: тег тянется по весам, предмет — случайно внутри тега."""
        from features.battles.loot_manager import DropTags, LootManager

        candidates = [(DropTags.__members__[tag], self.CHEST_TAG_WEIGHTS[tag])
                      for tag in tags or []
                      if tag in DropTags.__members__ and tag in self.CHEST_TAG_WEIGHTS]
        if (not candidates):
            return None

        tag = random.choices([c[0] for c in candidates], weights=[c[1] for c in candidates])[0]
        prize = await LootManager.pick_item_by_tag(tag)
        if (not prize or not await self.user_repo.user_item_transaction(user, prize, 1)):
            return None

        return f"{prize.utf8_icon or ''} <code>{prize.title}</code>"

    def __chest_money(self, config: dict) -> int:
        """Горсть монет по диапазону [мин, макс] из конфигурации сундука."""
        money = config.get("money")
        money = money if isinstance(money, list) else []
        low = Utils.try_parse_int(money[0]) if len(money) > 0 else None
        high = Utils.try_parse_int(money[1]) if len(money) > 1 else low

        return random.randint(low, high) if (low is not None and high is not None) else 0
            