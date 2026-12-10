from features.achievement.data.models.achievement_dto import AchievementDef
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Dict, List


class IAchievementRepository(ABC):
    @abstractmethod
    async def get_granted(self, user_id: int) -> Dict[str, datetime]:
        """Полученные достижения игрока: code -> дата выдачи."""
        pass

    @abstractmethod
    async def count_granted(self, user_id: int) -> int:
        """Сколько достижений открыто — для строчки в /me без чтения метрик."""
        pass

    @abstractmethod
    async def grant(self, user_id: int, code: str, value: float) -> bool:
        """Зафиксировать выдачу. False, если запись уже была (гонка бота и API)."""
        pass

    @abstractmethod
    async def get_bestiary_counts(self, user_id: int) -> Dict[str, int]:
        """Сколько записей бестиария открыто по каждому разделу."""
        pass

    @abstractmethod
    async def get_catalog_sizes(self) -> Dict[str, int]:
        """Размеры справочника по разделам; величина общая, допускается кэш."""
        pass

    @abstractmethod
    async def get_boss_kills(self, user_id: int) -> int:
        """Сколько разных боссов занесено в бестиарий игрока."""
        pass

    @abstractmethod
    async def get_fish_record_weight(self, user_id: int) -> float:
        """Вес самой тяжёлой рыбы игрока в килограммах, 0 если рыба не ловилась."""
        pass

    @abstractmethod
    async def sync_catalog(self, definitions: List[AchievementDef]) -> int:
        """Обновить зеркало каталога, ушедшие позиции пометить неактивными."""
        pass
