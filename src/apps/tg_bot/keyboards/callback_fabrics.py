from aiogram.filters.callback_data import CallbackData
from features.battles.battle_unit_entity import BodyParts
from typing import Optional


class StickerSetCF(CallbackData, prefix="fab_sticker_set"):
    action: str
    id: Optional[int] = None

class JobsCF(CallbackData, prefix="fab_jobs"):
    action: str
    job_id: Optional[str] = None

class AdminSettingsCF(CallbackData, prefix="fab_admin_settings"):
    action: str
    chat_id: Optional[int] = None
    field: Optional[str] = None

class AdminRaidCF(CallbackData, prefix="fab_admin_raid"):
    action: str
    run_id: Optional[int] = None
    confirmed: bool = False

class AdminSpawnCF(CallbackData, prefix="fab_admin_spawn"):
    action: str
    user_id: Optional[int] = None
    item_id: Optional[int] = None
    quantity: int = 1
    page: int = 1

class DiceGameCF(CallbackData, prefix="fab_dice_game"):
    action: str
    user_id: Optional[int] = None

class GladiatorsCF(CallbackData, prefix="fab_gladiators"):
    action: str
    gladiator_id:Optional[int] = None
    bet:Optional[int] = None
    user_id: Optional[int] = None

class TrashLotoCF(CallbackData, prefix="fab_trash_loto"):
    action: str
    bet:int = 5
    user_id: Optional[int] = None

class GambaChoiceCF(CallbackData, prefix="fab_gamba_choice"):
    action: str
    user_id: Optional[int] = None

class InventoryCF(CallbackData, prefix="fab_inventory"):
    action: str
    quantity:int = 1
    item_id: Optional[int] = None
    instance_id: Optional[int] = None
    user_id: Optional[int] = None
    page: int = 1

class PurchasedItemCF(CallbackData, prefix="fab_purchased"):
    action: str
    item_id: Optional[int] = None
    user_id: Optional[int] = None

class PencilTimerCF(CallbackData, prefix="fab_pencil"):
    action: str
    user_id: Optional[int] = None

class BattleCF(CallbackData, prefix="fab_battle"):
    action: str
    part: Optional[int] = None
    item_index: Optional[int] = None
    user_id: Optional[int] = None

class HelpCF(CallbackData, prefix="fab_help"):
    action: str

class StoreCF(CallbackData, prefix="fab_store"):
    action: str
    quantity:int = 1
    user_id: Optional[int] = None
    id: Optional[int] = None

class NewspaperCF(CallbackData, prefix="fab_newspaper"):
    action: str
    number: int = 1

class BestiaryCF(CallbackData, prefix="fab_bestiary"):
    action: str
    kind: Optional[str] = None
    user_id: Optional[int] = None

class AchievementCF(CallbackData, prefix="fab_achievement"):
    action: str
    kind: Optional[str] = None
    user_id: Optional[int] = None

class LeaderboardCF(CallbackData, prefix="fab_leaderboard"):
    action: str
    kind: str = "length"
    period: str = "week"

class NotificationSettingsCF(CallbackData, prefix="fab_notif_settings"):
    action: str
    kind: Optional[str] = None
    user_id: Optional[int] = None
