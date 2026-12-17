from features.items.data.models.base_item_dto import BaseItem
from features.battles.data.models.monster_dto import Monster
from core.utils.app_herald import AppHerald
from core.consts.consts import Consts
from core.utils.utils import Utils
from typing import Dict, List, Optional, Tuple
from enum import Enum
import logging
import random
import json


class DropTags(Enum):
    tags = "tags"
    common = "common"
    rare = "rare"
    epic = "epic"
    thief = "thief"
    none = "none"
    fish = "fish"

FISH_CHEST_CHANCE = 0.05
HUNTING_KEY_CHANCE = {"common": 0.05, "rare": 0.05, "epic": 0.05}

class LootManager():
    
    @staticmethod
    async def generate_drop(monster:Monster) -> Tuple[List[BaseItem], int]:
        logger:AppHerald = AppHerald()

        drop_items:List[BaseItem] = []
        rules = json.loads(monster.drop_rules)

        total_weight:int = 0

        for tag in rules[DropTags.tags.name]:
            total_weight += rules[DropTags.tags.name][tag]

        roll = random.uniform(0, total_weight)

        logger.send_log("battle", logging.INFO, 
                        f"total_weight {total_weight} : roll {roll}")

        current:int = 0
        for tag in rules[DropTags.tags.name]:
            current += rules[DropTags.tags.name][tag]
            if roll <= current:
                if (not DropTags[tag.lower()] == DropTags.none):
                    item:Optional[BaseItem] = await LootManager.__roll_item(DropTags[tag.lower()])
                    logger.send_log("battle", logging.INFO, 
                                    f"drop: {tag} {rules[DropTags.tags.name][tag.lower()]}: {item.title if item else 'пусто'}")
                    if (item): drop_items.append(item)
                break

        money_drop = 0
        if (monster.tag == "mob"):
            money_drop = random.randint(5, 15)
        elif (monster.tag == "boss"):
            money_drop = random.randint(15, 30)

        return (drop_items, money_drop)

    @staticmethod
    async def generate_fish() -> Tuple[List[BaseItem], int]:
        """Улов: рыба, но с шансом FISH_CHEST_CHANCE на крючок зацепляется сундук."""
        logger:AppHerald = AppHerald()

        items:List[BaseItem] = await LootManager.__catalog()
        chests, _ = LootManager.__special_items(items)

        if (chests and Consts.CHESTS_ENABLED and random.random() < FISH_CHEST_CHANCE):
            catch:Optional[BaseItem] = LootManager.__pick_chest(chests)
            logger.send_log("battle", logging.INFO, 
                            f"drop: chest: {catch.title if catch else 'пусто'}")
            return ([catch], 0)

        catch = LootManager.__pick_item(items, DropTags.fish, {})
        logger.send_log("battle", logging.INFO, 
                        f"drop: {DropTags.fish}: {catch.title if catch else 'пусто'}")

        return ([catch], 0)

    @staticmethod
    async def __roll_item(tag:DropTags) -> Optional[BaseItem]:
        """Предмет с охоты: обычный из пула тега, но с шансом HUNTING_KEY_CHANCE
        вместо него выпадает ключ той же редкости."""
        items:List[BaseItem] = await LootManager.__catalog()
        _, keys = LootManager.__special_items(items)

        chance:float = HUNTING_KEY_CHANCE.get(tag.name, 0)
        if (chance > 0 and Consts.CHESTS_ENABLED and random.random() < chance):
            key:Optional[BaseItem] = next((item for item in keys.values()
                                           if item.tag and tag.name in item.tag.lower()), None)
            if (key):
                return key

        return LootManager.__pick_item(items, tag, keys)

    @staticmethod
    async def pick_item_by_tag(tag:DropTags) -> Optional[BaseItem]:
        """Обычный предмет тега без сундуков и ключей. Ключи лежат в пулах редкости,
        поэтому без этого фильтра редкий лут сундука выпадал бы ключом вместо предмета:
        в пуле epic оставался бы всего один предмет и ключ."""
        items:List[BaseItem] = await LootManager.__catalog()
        _, keys = LootManager.__special_items(items)

        return LootManager.__pick_item(items, tag, keys)

    @staticmethod
    async def __catalog() -> List[BaseItem]:
        """Весь каталог одним чтением: сундуки и ключи ищутся по признаку в action,
        поэтому новый предмет подхватывается без правок кода."""
        from features.user.data.repository.gino_user_repository import GinoUserRepository
        return await GinoUserRepository().get_all_items()

    @staticmethod
    def __special_items(items:List[BaseItem]) -> Tuple[List[BaseItem], Dict[int, BaseItem]]:
        """Сундуки — предметы с effects.chest; ключи — те, на которые сундук
        ссылается своим key_item_id."""
        chests:List[BaseItem] = [item for item in items if item.chest]
        key_ids:set = {Utils.try_parse_int((item.chest or {}).get("key_item_id")) for item in chests}
        keys:Dict[int, BaseItem] = {item.id: item for item in items if item.id in key_ids}

        return (chests, keys)

    @staticmethod
    def __pick_item(items:List[BaseItem], tag:DropTags, excluded:Dict[int, BaseItem]) -> Optional[BaseItem]:
        """Равномерный выбор предмета тега — тот же, что и в базе, но без сундуков
        и ключей: их частоту задают пороги выше."""
        pool:List[BaseItem] = [item for item in items
                               if item.tag and tag.name in item.tag.lower()
                               and not item.chest and item.id not in excluded]

        return random.choice(pool) if pool else None

    @staticmethod
    def __pick_chest(chests:List[BaseItem]) -> Optional[BaseItem]:
        """Сундук выбирается обратно цены: деревянный вытащить чаще, золотой реже."""
        return random.choices(chests, weights=[1 / max(item.price, 1) for item in chests])[0]