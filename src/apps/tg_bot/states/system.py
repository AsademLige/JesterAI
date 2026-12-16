from aiogram.fsm.state import State, StatesGroup

class AdminSettings(StatesGroup):
    main = State()
    chat_list = State()
    chat_edit = State()
    jobs = State()