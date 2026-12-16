from core.services.data_base.db_model import BaseModel
import sqlalchemy as sa


class QueuedNotificationORM(BaseModel):
    """Отложенное уведомление: строка создаётся в момент старта кулдауна (или
    заполнения энергии) и удаляется после отправки либо когда устаревает."""
    __tablename__ = "queued_notifications"
    id = sa.Column(sa.Integer, primary_key=True)
    user_tg_id = sa.Column(sa.BigInteger, nullable=False)
    kind = sa.Column(sa.Text, nullable=False)
    scheduled_at = sa.Column(sa.DateTime, nullable=False)
    source_ts = sa.Column(sa.DateTime)
    attempts = sa.Column(sa.Integer, server_default="0")
    created_at = sa.Column(sa.DateTime, server_default=sa.func.now())


class UserNotificationSettingsORM(BaseModel):
    """Личные переключатели уведомлений. Строки может не быть — значит всё включено."""
    __tablename__ = "user_notification_settings"
    user_tg_id = sa.Column(sa.BigInteger, primary_key=True)
    energy_full = sa.Column(sa.Boolean, server_default="true", nullable=False)
    arena_ready = sa.Column(sa.Boolean, server_default="true", nullable=False)
    dice_ready = sa.Column(sa.Boolean, server_default="true", nullable=False)
    pencil_ready = sa.Column(sa.Boolean, server_default="true", nullable=False)
    raid_ready = sa.Column(sa.Boolean, server_default="true", nullable=False)
    updated_at = sa.Column(sa.DateTime, server_default=sa.func.now(), onupdate=sa.func.now())
