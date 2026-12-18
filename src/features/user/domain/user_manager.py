
from features.game_engine.data.repository.bot_settings_repository import IBotSettingsRepository
from features.user.data.repository.user_repository import IUserRepository
from features.game_engine.data.models.bot_settings_dto import BotSettings
from features.achievement.domain.achievement_manager import AchievementManager
from features.achievement.data.models.achievement_dto import Event, Metric
from features.notifications.domain.notification_manager import NotificationManager
from features.notifications.data.models.notification_dto import NotificationKind
from features.user.data.dtos.user_dto import User
from core.consts.dictionary import Dictionary
from datetime import datetime, timedelta
from core.utils.utils import Utils
from typing import Optional, Tuple
import random
import math


class UserManager:
    def __init__(self, repo:IUserRepository, settings_repo:IBotSettingsRepository):
        self.dictionary:Dictionary = Dictionary()
        self.settings_repo = settings_repo
        self.repo = repo

    async def pencil_change(self, user:User, chat_id: Optional[int] = None):
        delta:timedelta = Utils.get_time_delta(user.last_length_check)
        if math.floor(delta.total_seconds() / 3600) < 0:
            return {"error": self.dictionary.timer_message(user, Utils.timedelta_to_hhmm(delta)),
                    "timer": True}

        length_change:int = random.choice([-4, -3, -2, - 1, 1, 2, 3, 4, 5, 6])
        length_from_behind:int = 0

        if (await self.repo.get_place_in_top_by_member(user.tg_id) > 3):
            length_from_behind = random.choice([0, 1])

        checked_at = datetime.now()
        if (await self.repo.update(user, length=user.length + length_change + length_from_behind, 
                                   last_length_check=checked_at)):
            await NotificationManager().schedule_cooldown(user.tg_id, NotificationKind.PENCIL_READY, checked_at)
            await AchievementManager().notify(user, Event.PENCIL,
                                              {Metric.PENCIL_FAIL: 1} if length_change < 0 else None,
                                              chat_id=chat_id)
            return {"msg": self.dictionary.length_change(user.tg_name, length_change), "length_change":length_change}
        else:
            return {"error": "что-то пошло не по плану..."}
        
    async def get_menu(self, user:User, chat_id:int, energy_restore_time:Optional[datetime] = None,
                       achievements:Optional[Tuple[int, int]] = None):
        place_in_top:int = await self.repo.get_place_in_top_by_member(user.tg_id)
        settings:BotSettings = await self.settings_repo.get_settings(chat_id)
        
        delta:timedelta = Utils.get_time_delta(user.last_length_check)
        if math.floor(delta.total_seconds() / 3600) < 0:
            time_to_pencil = Utils.timedelta_to_hhmm(delta)
        else:
            time_to_pencil = "Готов"
        
        delta_dice:timedelta = Utils.get_time_delta(user.last_dice_play, 1)
        if math.floor(delta_dice.total_seconds() / 3600) < 0:
            time_to_dice = Utils.timedelta_to_hhmm(delta_dice)
        else:
            time_to_dice = "Готов"

        time_to_energy_restore = ""
        if (energy_restore_time):
            energy_restore_time_delta = datetime.now() - energy_restore_time
            if math.floor(energy_restore_time_delta.total_seconds() / 3600) < 0:
                time_to_energy_restore = f"({Utils.timedelta_to_hhmm(energy_restore_time_delta)})"
            else:
                time_to_energy_restore = "(Готов)"
        
        return {
            "msg": self.dictionary.user_information(user, 
                                         place_in_top, 
                                         time_to_pencil, 
                                         time_to_dice,
                                         max_energy=settings.max_users_energy,
                                         time_to_energy_restore=time_to_energy_restore,
                                         achievements=achievements,
                                         shield_note=await self.shield_note(user))
        }

    async def shield_note(self, user:User) -> str:
        """Строка про активный щит в профиле: предмет берём из каталога по сохранённому id."""
        charges:int = user.shield_charges or 0
        if (charges <= 0 or not user.shield_item_id):
            return ""
        return self.dictionary.shield_profile_note(await self.repo.get_item_by_id(user.shield_item_id), charges)
    
    async def is_admin(self, tg_id:int) -> bool:
        return await self.repo.is_admin(tg_id)
    
    async def is_registered(self, tg_id:int) -> int:
        user:Optional[User] = await self.repo.get_user(tg_id)
        return -1 if (user is None) else 1
    
    @staticmethod
    def check_pencil_ready(last_length_check:datetime) -> bool:
        delta:timedelta = Utils.get_time_delta(last_length_check)
        return not math.floor(delta.total_seconds() / 3600) < 0
    
