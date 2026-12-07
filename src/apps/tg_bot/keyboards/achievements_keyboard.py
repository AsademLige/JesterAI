from apps.tg_bot.keyboards.callback_fabrics import AchievementCF
from aiogram.utils.keyboard import InlineKeyboardBuilder
from features.user.data.dtos.user_dto import User
from aiogram.types import InlineKeyboardMarkup
from core.consts.dictionary import ACHIEVEMENT_SECTIONS, Dictionary


dict = Dictionary()


class AchievementKeyboard():
    def menu(self, user: User) -> InlineKeyboardMarkup:
        """Группы достижений."""
        builder = InlineKeyboardBuilder()

        for kind, icon, title in ACHIEVEMENT_SECTIONS:
            builder.button(text=f"{icon} {title}",
                           callback_data=AchievementCF(action="section", kind=kind,
                                                       user_id=user.tg_id).pack())

        builder.button(text=dict.exit,
                       callback_data=AchievementCF(action="close", user_id=user.tg_id).pack())

        builder.adjust(2, 2, 2)
        return builder.as_markup()

    def section(self, user: User) -> InlineKeyboardMarkup:
        """Навигация внутри группы."""
        builder = InlineKeyboardBuilder()

        builder.button(text=dict.back,
                       callback_data=AchievementCF(action="menu", user_id=user.tg_id).pack())
        builder.button(text=dict.exit,
                       callback_data=AchievementCF(action="close", user_id=user.tg_id).pack())

        builder.adjust(2)
        return builder.as_markup()
