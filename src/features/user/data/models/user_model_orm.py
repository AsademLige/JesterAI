from core.services.data_base.db_model import TimedBaseModel
import sqlalchemy as sa


class UserORM(TimedBaseModel):
    __tablename__ = "users"
    id = sa.Column(sa.Integer, primary_key=True)
    tg_id = sa.Column(sa.BigInteger)
    length = sa.Column(sa.BigInteger)
    is_bot = sa.Column(sa.Boolean)
    tg_name = sa.Column(sa.Text)
    utf8_icon = sa.Column(sa.Text)
    custom_title = sa.Column(sa.Text)
    chat_id = sa.Column(sa.BigInteger)
    money = sa.Column(sa.Integer)
    energy = sa.Column(sa.Integer)
    behavior = sa.Column(sa.Text)

    last_daily_draw_winner = sa.Column(sa.Boolean)
    ###Кулдауны /pencil, кубиков и арены сверяют часы и минуты, поэтому timestamp
    ###(конвертация из date — в db/notifications.sql)
    last_length_check = sa.Column(sa.DateTime)
    last_dice_play = sa.Column(sa.DateTime)
    last_gladiators_bet = sa.Column(sa.DateTime)
    ###Кулдаун рейдовой атаки: час на дату не положить, поэтому timestamp
    last_raid_attack = sa.Column(sa.DateTime)
    
    role_id = sa.Column(sa.Integer, sa.ForeignKey('roles.id'))