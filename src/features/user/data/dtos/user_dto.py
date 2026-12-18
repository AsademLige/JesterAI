from features.items.data.models.inventory_item_dto import InventoryItem
from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Any, List, Optional
from datetime import datetime

class User(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tg_id: int
    length: int
    is_bot: bool
    tg_name: Optional[str] = None
    utf8_icon: Optional[str] = None
    custom_title: Optional[str] = None
    chat_id: Optional[int] = None
    money: int
    energy: int
    role_id: Optional[int] = None
    behavior: Optional[str] = None
    
    last_daily_draw_winner: Optional[bool] = None
    last_gladiators_bet: Optional[datetime] = None
    last_raid_attack: Optional[datetime] = None
    last_length_check: Optional[datetime] = None
    last_dice_play: Optional[datetime] = None

    shield_item_id: Optional[int] = None
    ###Optional: в базе колонка NOT NULL DEFAULT 0, но бот не должен падать на NULL
    shield_charges: Optional[int] = 0
    
    trash_loto_money_wins: int = 0
    trash_loto_spins: int = 0
    trash_loto_jackpots: int = 0
    trash_loto_length_wins: int = 0

    dice_games: int = 0
    dice_minor_wins: int = 0
    dice_major_wins: int = 0

    gladiators_bet_win: int = 0
    gladiators_bet: int = 0

    duels_count: int = 0
    duels_win_count: int = 0
    good_hunting_count: int = 0
    fish_caught_count: int = 0
    fish_caught_weight: float = 0
    
    inventory: List[InventoryItem] = Field(default_factory=list)

    relations:dict[int, int] = {}

    @field_validator("length", "money", "energy", mode="before")
    @classmethod
    def normalize_nullable_numbers(cls, value: Any) -> Any:
        return 0 if value is None else value

    @field_validator("is_bot", mode="before")
    @classmethod
    def normalize_nullable_is_bot(cls, value: Any) -> Any:
        return False if value is None else value
