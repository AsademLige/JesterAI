from features.gamba_house.data.repository.gino_winners_log_repository import GinoWinnersLogRepository
from features.user.data.repository.gino_user_repository import GinoUserRepository
from features.achievement.domain.achievement_manager import AchievementManager
from features.achievement.data.models.achievement_dto import Event
from features.notifications.domain.notification_manager import NotificationManager
from features.notifications.data.models.notification_dto import NotificationKind
from src.core.providers.random_provider import IRandomProvider
from features.user.data.dtos.user_dto import User
from core.consts.dictionary import Dictionary
from datetime import datetime, timedelta
from core.utils.utils import Utils
from typing import Optional
import math

MINOR_WIN_AWARD = 15
MAJOR_WIN_AWARD = 55

class DiceGameManager:
    user_repo:GinoUserRepository = GinoUserRepository()
    winners_log_repo:GinoWinnersLogRepository = GinoWinnersLogRepository()

    def __init__(self, dictionary:Dictionary):
        self.dict = dictionary

    async def check_cool_down(self, user:User) -> Optional[timedelta]:
        delta = Utils.get_time_delta(user.last_dice_play, 1)
        if math.floor(delta.total_seconds() / 3600) < 0: 
            return delta
        return None

    async def play(self, user:User, chat_id:int, action: str, provider: IRandomProvider) -> dict:
        dice_values, roll_result = await provider.roll_dice(chat_id)
        result = sum(dice_values)
        
        is_minor_win = (result > 7 and action == "bigger") or (result < 7 and action == "smaller")
        is_major_win = result == 7 and action == "equal"
        
        award = MINOR_WIN_AWARD if is_minor_win else (MAJOR_WIN_AWARD if is_major_win else 0)

        played_at = datetime.now()

        if award > 0:
            updated = await self.user_repo.update(user, money=user.money + award,
                                        dice_games=user.dice_games + 1,
                                        last_dice_play=played_at,
                                        dice_minor_wins=user.dice_minor_wins + (1 if is_minor_win else 0),
                                        dice_major_wins=user.dice_major_wins + (1 if is_major_win else 0))
            
            await self.winners_log_repo.add_win_log(user.id, event_type=4 if is_minor_win else 5, money=award)
        else:
            updated = await self.user_repo.update(user, dice_games=user.dice_games + 1,
                                        last_dice_play=played_at)

        ###Уведомление ставится тем же значением, что записано в last_dice_play:
        ###диспетчер сверит их перед отправкой
        if updated:
            await NotificationManager().schedule_cooldown(user.tg_id, NotificationKind.DICE_READY, played_at)

        await AchievementManager().notify(user, Event.DICE_END, chat_id=chat_id)

        msg:str

        if is_minor_win:
            msg = self.dict.dice_minor_win(user, dice_values, award)
        elif is_major_win:
            msg = self.dict.dice_major_win(user, dice_values, award)
        else:
            msg = self.dict.dice_lose(user, dice_values)
        
        return {
            "msg": msg,
            "roll_result": roll_result 
        }