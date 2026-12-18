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
    last_length_check = sa.Column(sa.DateTime)
    last_dice_play = sa.Column(sa.DateTime)
    last_gladiators_bet = sa.Column(sa.DateTime)
    last_raid_attack = sa.Column(sa.DateTime)

    shield_item_id = sa.Column(sa.Integer)
    shield_charges = sa.Column(sa.Integer)
    
    role_id = sa.Column(sa.Integer, sa.ForeignKey('roles.id'))