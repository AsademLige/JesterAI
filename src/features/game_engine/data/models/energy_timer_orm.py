from core.services.data_base.db_model import BaseModel
import sqlalchemy as sa


class EnergyTimerORM(BaseModel):
    """Срок следующего восстановления энергии. Строка есть только пока энергия
    ниже максимума: достигнув максимума, движок удаляет её и ставит уведомление."""
    __tablename__ = "energy_timers"
    user_tg_id = sa.Column(sa.BigInteger, primary_key=True)
    restore_at = sa.Column(sa.DateTime, nullable=False)
    updated_at = sa.Column(sa.DateTime, server_default=sa.func.now(), onupdate=sa.func.now())
