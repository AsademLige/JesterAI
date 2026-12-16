from features.achievement.data.repository.achievement_repository import IAchievementRepository
from features.achievement.data.models.achievement_orm import AchievementORM, UserAchievementORM
from features.achievement.data.models.achievement_dto import AchievementDef
from features.battles.data.repository.gino_monsters_repository import visible_monsters
from features.battles.data.models.monster_orm import MonsterORM
from features.items.data.models.item_orm import ItemORM
from features.battles.loot_manager import DropTags
from features.bestiary.data.models.bestiary_orm import BestiaryORM
from features.bestiary.data.models.bestiary_dto import BestiaryKind
from features.battles.battle_unit_entity import MonsterTags
from core.services.data_base.db_model import db
from core.utils.app_herald import AppHerald
from cachetools import TTLCache
from sqlalchemy import and_, func, or_, select
from datetime import datetime
from typing import Dict, List
import logging


class GinoAchievementRepository(IAchievementRepository):
    _instance = None
    logger: AppHerald = AppHerald()

    # Справочник монстров и товаров меняется только вместе с контентом,
    # а процент бестиария пересчитывается на каждое закрытие охоты.
    _sizes_ttl = 3600
    _sizes_cache: TTLCache = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._sizes_cache = TTLCache(maxsize=1, ttl=GinoAchievementRepository._sizes_ttl)
        return cls._instance

    async def get_granted(self, user_id: int) -> Dict[str, datetime]:
        try:
            rows: List[UserAchievementORM] = await UserAchievementORM.query.where(
                UserAchievementORM.user_id == user_id).gino.all()
            return {row.code: row.granted_at for row in rows}
        except Exception as error:
            self.logger.send_log("achievement_repo", logging.ERROR, f"get_granted error: {error}")
            return {}

    async def count_granted(self, user_id: int) -> int:
        try:
            return int(await select([func.count()]).select_from(UserAchievementORM).where(
                UserAchievementORM.user_id == user_id).gino.scalar() or 0)
        except Exception as error:
            self.logger.send_log("achievement_repo", logging.ERROR, f"count_granted error: {error}")
            return 0

    async def grant(self, user_id: int, code: str, value: float) -> bool:
        try:
            await UserAchievementORM(user_id=user_id, code=code, value=value).create()
            return True
        except Exception as error:
            # UNIQUE(user_id, code) ловит одновременную выдачу из бота и из API.
            self.logger.send_log("achievement_repo", logging.INFO, f"grant {code} skipped: {error}")
            return False

    async def get_bestiary_counts(self, user_id: int) -> Dict[str, int]:
        try:
            rows = await select([BestiaryORM.kind, func.count().label("found")])\
                .where(BestiaryORM.user_id == user_id)\
                .group_by(BestiaryORM.kind).gino.all()
            return {kind: int(total) for kind, total in rows if kind}
        except Exception as error:
            self.logger.send_log("achievement_repo", logging.ERROR, f"bestiary counts error: {error}")
            return {}

    async def get_catalog_sizes(self) -> Dict[str, int]:
        cached = self._sizes_cache.get("sizes")
        if cached:
            return cached

        try:
            # Один общий SELECT с несколькими count() схлопнулся бы в декарто произведение
            # monsters на store_goods, поэтому разделы считаем отдельно.
            fish_tag = DropTags.fish.value
            ###Рейдовые боссы не попадают в бестиарий, поэтому и в знаменателе
            ###процента их быть не должно — иначе порог 100% недостижим
            monsters = await select([func.count(MonsterORM.id)]).select_from(MonsterORM).where(
                visible_monsters()).gino.scalar()
            fish = await select([func.count(ItemORM.id)]).select_from(ItemORM).where(
                ItemORM.tag == fish_tag).gino.scalar()
            items = await select([func.count(ItemORM.id)]).select_from(ItemORM).where(
                or_(ItemORM.tag != fish_tag, ItemORM.tag.is_(None))).gino.scalar()

            sizes = {
                BestiaryKind.monster: int(monsters or 0),
                BestiaryKind.fish: int(fish or 0),
                BestiaryKind.item: int(items or 0),
            }
            self._sizes_cache["sizes"] = sizes
            return sizes
        except Exception as error:
            self.logger.send_log("achievement_repo", logging.ERROR, f"catalog sizes error: {error}")
            return {}

    async def get_boss_kills(self, user_id: int) -> int:
        try:
            query = (
                select([func.count(func.distinct(BestiaryORM.entity_id))])
                .select_from(BestiaryORM.join(
                    MonsterORM, MonsterORM.id == BestiaryORM.entity_id))
                .where(and_(
                    BestiaryORM.user_id == user_id,
                    BestiaryORM.kind == BestiaryKind.monster,
                    MonsterORM.tag == MonsterTags.BOSS.value,
                ))
            )
            return int(await query.gino.scalar() or 0)
        except Exception as error:
            self.logger.send_log("achievement_repo", logging.ERROR, f"boss kills error: {error}")
            return 0

    async def get_fish_record_weight(self, user_id: int) -> float:
        try:
            # В бестиарии по каждому виду хранится рекорд веса, поэтому максимум по
            # строкам раздела — самая тяжёлая рыба во всех уловах, включая прошлые.
            query = (
                select([func.max(BestiaryORM.record_value)])
                .where(and_(
                    BestiaryORM.user_id == user_id,
                    BestiaryORM.kind == BestiaryKind.fish,
                ))
            )
            return float(await query.gino.scalar() or 0)
        except Exception as error:
            self.logger.send_log("achievement_repo", logging.ERROR, f"fish record error: {error}")
            return 0.0

    async def sync_catalog(self, definitions: List[AchievementDef]) -> int:
        try:
            known = await AchievementORM.query.gino.all()
            by_code = {row.code: row for row in known}
            synced = 0

            async with db.transaction():
                for index, definition in enumerate(definitions):
                    payload = {
                        "kind": definition.kind,
                        "icon": definition.icon,
                        "title": definition.title,
                        "hint": definition.hint,
                        "metric": definition.metric,
                        "op": definition.op,
                        "threshold": definition.threshold,
                        "reward": definition.reward.model_dump(),
                        "sort_order": index,
                        "is_active": True,
                    }
                    row = by_code.pop(definition.code, None)
                    if row:
                        await row.update(**payload).apply()
                    else:
                        await AchievementORM(code=definition.code, **payload).create()
                    synced += 1

                for stale in by_code.values():
                    if stale.is_active:
                        await stale.update(is_active=False).apply()

            self.logger.send_log("achievement_repo", logging.INFO,
                                 f"catalog synced: {synced} definitions")
            return synced
        except Exception as error:
            self.logger.send_log("achievement_repo", logging.ERROR, f"sync_catalog error: {error}")
            return 0
