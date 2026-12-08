from features.raid.data.models.raid_dto import (
    RaidConfig,
    RaidDamageResult,
    RaidReward,
    RaidRun,
)
from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional


class IRaidRepository(ABC):
    @abstractmethod
    async def get_config(self) -> Optional[RaidConfig]:
        """Параметры баланса. None, если миграция не применена."""
        pass

    @abstractmethod
    async def update_config(self, **values) -> Optional[RaidConfig]:
        """Записать новые параметры (например, множитель сложности между рейдами)."""
        pass

    @abstractmethod
    async def get_active_run(self) -> Optional[RaidRun]:
        """Рейд со статусом active. Дедлайн не фильтруется — живость смотрят через is_open."""
        pass

    @abstractmethod
    async def get_run(self, run_id: int) -> Optional[RaidRun]:
        pass

    @abstractmethod
    async def get_unsettled_run(self) -> Optional[RaidRun]:
        """Убитый рейд с невыплаченными наградами: процесс мог умереть посреди раздачи."""
        pass

    @abstractmethod
    async def create_run(
        self, monster_id: int, max_hp: int, deadline: datetime, difficulty_multiplier: float
    ) -> Optional[RaidRun]:
        """Завести рейд. None, если активный уже есть (частичный уникальный индекс)."""
        pass

    @abstractmethod
    async def apply_damage(self, run_id: int, damage: int) -> Optional[RaidDamageResult]:
        """Атомарно списать урон. None, если рейд уже закрыт."""
        pass

    @abstractmethod
    async def heal_run(self, run_id: int, amount: int) -> Optional[RaidRun]:
        """Одноразовый хил активного рейда. None, если уже хилили или хилить нечего."""
        pass

    @abstractmethod
    async def close_run(self, run_id: int, status: str) -> Optional[RaidRun]:
        """Атомарно закрыть активный рейд. None, если он уже закрыт."""
        pass

    @abstractmethod
    async def mark_run_rewarded(self, run_id: int, at: Optional[datetime] = None) -> bool:
        """Отметить, что выплаты по рейду завершены."""
        pass

    @abstractmethod
    async def add_participant_damage(self, run_id: int, user_tg_id: int, damage: int) -> bool:
        """Учесть урон игрока: строка создаётся на первом зачтённом уроне, дальше копится."""
        pass

    @abstractmethod
    async def get_reward(self, run_id: int, user_tg_id: int) -> Optional[RaidReward]:
        pass

    @abstractmethod
    async def get_participants(self, run_id: int) -> List[RaidReward]:
        """Все участники рейда с накопленным уроном, в порядке первого удара."""
        pass

    @abstractmethod
    async def count_participants(self, run_id: int) -> int:
        pass

    @abstractmethod
    async def mark_rewarded(
        self, run_id: int, user_tg_id: int, money: int, item_id: Optional[int]
    ) -> bool:
        """Записать выплату. False, если награда уже была выдана — защита от двойной раздачи."""
        pass
