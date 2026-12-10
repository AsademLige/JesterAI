from apps.tg_bot.keyboards.system_keyboard import SystemKeyboard
from apps.tg_bot.keyboards.callback_fabrics import HelpCF
from aiogram.types import CallbackQuery, Message, InlineKeyboardMarkup
from aiogram.exceptions import TelegramAPIError
from apps.tg_bot.commands import Commands as cn
from core.data.data_base import DataBase
from core.consts.dictionary import HELP_SECTIONS, Dictionary
from core.utils.utils import Utils
from aiogram.filters import Command, StateFilter
from aiogram.enums import ParseMode
from core.consts.config import Prefs
from aiogram import Router, F
from aiogram import Bot

prefs = Prefs()
bot = Bot(token=prefs.bot_token)
system_kb = SystemKeyboard()
dict = Dictionary()
db = DataBase()
rt = Router()

async def edit_help(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup):
    """Двойной тап по одной кнопке Telegram считает «сообщение не изменено» — гасим это молча."""
    try:
        await callback.message.edit_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
    except TelegramAPIError:
        pass
    await callback.answer()

### Запустить бота
@rt.message(StateFilter(None), Command(cn.start))
async def start_handler(message: Message):
    await message.answer(dict.bot_description, parse_mode=ParseMode.HTML)

### Что умеет бот
@rt.message(StateFilter(None), Command(cn.help))
async def help_handler(message: Message):
    await message.answer(dict.help_intro(), 
                         reply_markup=system_kb.help_btns(),
                         parse_mode=ParseMode.HTML)
    Utils.spawn(Utils.delete_old_message([message], 5))

###Меню разделов справки
@rt.callback_query(HelpCF.filter(F.action == "menu"))
async def on_help_menu(callback: CallbackQuery):
    await edit_help(callback, dict.help_intro(), system_kb.help_btns())

###Раздел справки
@rt.callback_query(HelpCF.filter(F.action.in_([action for action, _, _ in HELP_SECTIONS])))
async def on_help_section(callback: CallbackQuery, callback_data: HelpCF):
    section = dict.help_section(callback_data.action)
    if (section is None): return

    await edit_help(callback, section, system_kb.help_section_btns())

###Закрыть справку
@rt.callback_query(HelpCF.filter(F.action == "exit"))
async def on_help_close(callback: CallbackQuery):
    await callback.message.delete()
    