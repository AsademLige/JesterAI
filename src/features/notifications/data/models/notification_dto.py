from pydantic import BaseModel, ConfigDict
from enum import Enum


class NotificationKind(str, Enum):
    ENERGY_FULL = "energy_full"
    ARENA_READY = "arena_ready"
    DICE_READY = "dice_ready"
    PENCIL_READY = "pencil_ready"
    RAID_READY = "raid_ready"


class NotificationSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_tg_id: int
    energy_full: bool = True
    arena_ready: bool = True
    dice_ready: bool = True
    pencil_ready: bool = True
    raid_ready: bool = True

    def enabled(self, kind: NotificationKind) -> bool:
        return bool(getattr(self, kind.value, True))

    def all_enabled(self) -> bool:
        return all(self.enabled(kind) for kind in NotificationKind)


class EnergySnapshot(BaseModel):
    """Свежий срез энергии из базы в обход кэша: уведомление разбирает процесс
    бота, а энергию между постановкой и отправкой мог потратить процесс API.
    Нужен только для ENERGY_FULL — у кулдаунов срок уже отфильтрован get_due."""
    model_config = ConfigDict(from_attributes=True)

    tg_id: int
    is_bot: bool = False
    energy: int = 0
    max_energy: int = 0
