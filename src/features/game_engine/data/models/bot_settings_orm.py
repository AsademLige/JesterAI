from core.services.data_base.db_model import BaseModel
import sqlalchemy as sa


class BotSettingsORM(BaseModel):
    __tablename__ = "bot_settings"
    id = sa.Column(sa.Integer, primary_key=True)
    last_captcha_time = sa.Column(sa.Date)
    chat_id = sa.Column(sa.BigInteger)
    max_users_energy = sa.Column(sa.Integer)
    alias = sa.Column(sa.Text)
    events_enabled = sa.Column(sa.Boolean)

    me_enabled = sa.Column(sa.Boolean)
    hub_enabled = sa.Column(sa.Boolean)
    pencil_enabled = sa.Column(sa.Boolean)
    gamba_house_enabled = sa.Column(sa.Boolean)
    maintenance_enabled = sa.Column(sa.Boolean)