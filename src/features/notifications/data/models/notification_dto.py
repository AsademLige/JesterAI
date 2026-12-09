from pydantic import BaseModel, ConfigDict
from datetime import datetime
from typing import Optional
from enum import Enum


class NotificationKind(str, Enum):
    ENERGY_FULL = "energy_full"
    ARENA_READY = "arena_ready"
    DICE_READY = "dice_ready"
    PENCIL_READY = "pencil_ready"


class NotificationSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_tg_id: int
    energy_full: bool = True
    arena_ready: bool = True
    dice_ready: bool = True
    pencil_ready: bool = True

    def enabled(self, kind: NotificationKind) -> bool:
        return bool(getattr(self, kind.value, True))

    def all_enabled(self) -> bool:
        return all(self.enabled(kind) for kind in NotificationKind)


class UserNotificationSnapshot(BaseModel):
    """Свежий срез пользователя из базы в обход кэша репозитория:
    уведомление разбирает процесс бота, а кулдаун мог быть записан из API."""
    model_config = ConfigDict(from_attributes=True)

    tg_id: int
    tg_name: Optional[str] = ""
    is_bot: bool = False
    energy: int = 0
    max_energy: int = 0
    last_length_check: Optional[datetime] = None
    last_dice_play: Optional[datetime] = None
    last_gladiators_bet: Optional[datetime] = None
