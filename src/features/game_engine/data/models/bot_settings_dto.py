from pydantic import BaseModel, ConfigDict
from datetime import datetime
from typing import Optional

class BotSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    chat_id: int
    last_captcha_time: Optional[datetime] = None
    max_users_energy:int

    ###Время восстановления энергии в секундах
    energy_restore_time:int = 1800
    events_enabled:bool = True
    alias: str

    me_enabled:bool = True
    hub_enabled:bool = True
    pencil_enabled:bool = True
    gamba_house_enabled:bool = True
    ###Техработы: мидлвар перехватывает весь явный ввод в этом чате
    maintenance_enabled:bool = False