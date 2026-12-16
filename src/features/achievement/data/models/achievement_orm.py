from core.services.data_base.db_model import BaseModel
from datetime import datetime
import sqlalchemy as sa


class AchievementORM(BaseModel):
    """Зеркало каталога из catalog.py: синхронизируется при старте, нужно для админки."""
    __tablename__ = "achievements"
    id = sa.Column(sa.Integer, primary_key=True)
    code = sa.Column(sa.Text)
    kind = sa.Column(sa.Text)
    icon = sa.Column(sa.Text)
    title = sa.Column(sa.Text)
    hint = sa.Column(sa.Text)
    metric = sa.Column(sa.Text)
    op = sa.Column(sa.Text, server_default="ge")
    threshold = sa.Column(sa.Numeric)
    reward = sa.Column(sa.JSON)
    sort_order = sa.Column(sa.Integer, server_default="0")
    is_active = sa.Column(sa.Boolean, server_default="true")
    created_at = sa.Column(sa.DateTime(), server_default=sa.func.now())
    updated_at = sa.Column(sa.DateTime(), default=datetime.now, onupdate=datetime.now)


class UserAchievementORM(BaseModel):
    """Только полученные достижения. Неоткрытые не пишутся — прогресс считается на лету."""
    __tablename__ = "user_achievements"
    id = sa.Column(sa.Integer, primary_key=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.id'))
    code = sa.Column(sa.Text)
    value = sa.Column(sa.Numeric)
    granted_at = sa.Column(sa.DateTime(), server_default=sa.func.now())
