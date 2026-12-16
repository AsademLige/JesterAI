from features.store.data.repository.gino_store_repository import GinoStoreRepository
from features.user.data.repository.gino_user_repository import GinoUserRepository
from apps.tg_bot.keyboards.interactive_keyboard import InteractiveKeyboard
from apps.tg_bot.keyboards.store_keyboard import StoreKeyboard
from aiogram.types import FSInputFile, Message, CallbackQuery
from features.store.domain.store_manager import StoreManager
from features.items.data.models.inventory_item_dto import InventoryItem
from apps.tg_bot.keyboards.callback_fabrics import PurchasedItemCF, StoreCF
from core.consts.dictionary import Dictionary, group_inventory_items
from features.user.data.dtos.user_dto import User
from aiogram.fsm.context import FSMContext
from aiogram.filters import StateFilter
from core.consts.config import Prefs
from aiogram.enums import ParseMode
from core.utils.utils import Utils
from aiogram.types import Message
from aiogram import Router, F
from typing import Optional
from aiogram import Bot

prefs = Prefs()
dict = Dictionary()
bot = Bot(token=prefs.bot_token)
interactive_kb = InteractiveKeyboard()
user_repo:GinoUserRepository = GinoUserRepository()
store_repo:GinoStoreRepository = GinoStoreRepository()
store_kb = StoreKeyboard()
rt = Router()

###Сколько живёт экран магазина до прощального сообщения
STORE_WINDOW_SECONDS:int = 60

###Сообщение о покупке живёт дольше прочих: в нём есть кнопки, по которым игрок
###должен успеть нажать (переход в инвентарь)
PURCHASE_WINDOW_SECONDS:int = 15

@rt.callback_query(StateFilter(None), F.data == "hub_store")
async def store(callback_query: CallbackQuery, state: FSMContext):
    message = callback_query.message 

    store_mr = StoreManager(dict, user_repo, store_repo)
    user: User = await user_repo.get_user(callback_query.from_user.id)
    result = await store_mr.openStore(user)

    await state.update_data(store_mr=store_mr)

    if (result["error"]):
        answer = await message.answer(result["error"])
        await callback_query.answer()
        Utils.spawn(Utils.delete_old_message([message, answer], 3))
        return

    await callback_query.answer()
    await message.delete()

    photo = FSInputFile(result["photo_path"])
    answer = await bot.send_photo(message.chat.id, photo, caption=dict.store_description(store_mr.products, user),
                                  reply_markup = store_kb.store_products(store_mr.products, user),
                                  parse_mode=ParseMode.HTML)

    Utils.spawn(close_store_window(answer, message.chat.id, user, store_mr))

async def close_store_window(answer:Message, chat_id:int, user:User, store_mr:StoreManager):
    if (await Utils.delete_old_message([answer], STORE_WINDOW_SECONDS)):
        exit_message = await bot.send_message(chat_id, dict.store_exit(user), parse_mode=ParseMode.HTML)
        Utils.spawn(Utils.delete_old_message([exit_message], 5))
    store_mr.closeStore()

@rt.callback_query(StoreCF.filter(F.action == "choice"))
async def choice_product(callback: CallbackQuery, callback_data: StoreCF, state: FSMContext):
    answer:Message = None
    state_data = await state.get_data()
    if (not 'store_mr' in state_data): return
    store_mr: StoreManager = state_data["store_mr"]

    if (store_mr.customer.tg_id != callback_data.user_id):
        return
    
    store_mr.select_product(callback_data.id)

    await callback.message.edit_caption(caption=dict.product_description(store_mr.selected_product),
        reply_markup = store_kb.product_buying(store_mr.selected_product, store_mr.customer, callback_data.quantity),
        parse_mode=ParseMode.HTML
    )
        
    if (answer):
        await Utils.delete_old_message([answer], 5)


@rt.callback_query(StoreCF.filter(F.action == "buy"))
async def buy_product(callback: CallbackQuery, callback_data: StoreCF, state: FSMContext):
    answer:Message = None

    state_data = await state.get_data()
    if (not 'store_mr' in state_data): return
    store_mr: StoreManager = state_data["store_mr"]

    if (store_mr.customer.tg_id != callback.from_user.id):
        return

    ###closeStore() внутри buy_product обнуляет customer — id покупателя берём заранее
    buyer_tg_id:int = store_mr.customer.tg_id
    await callback.message.delete()

    result = await store_mr.buy_product(callback_data.quantity, chat_id=callback.message.chat.id)

    answer = await bot.send_message(callback.message.chat.id, result["msg"],
                                        reply_markup= store_kb.buy_more(result.get("product_id"),
                                                                        buyer_tg_id),
                                        parse_mode=ParseMode.HTML)
    store_mr.closeStore()

    if (answer):
        await Utils.delete_old_message([answer], PURCHASE_WINDOW_SECONDS)

###Переход из сообщения о покупке на карточку купленного предмета
@rt.callback_query(PurchasedItemCF.filter(F.action == "inv"))
async def open_purchased_item(callback: CallbackQuery, callback_data: PurchasedItemCF, state: FSMContext):
    if (callback_data.user_id != callback.from_user.id):
        return

    await callback.answer()

    user: User = await user_repo.get_user(callback_data.user_id)
    if (not user):
        return

    item:InventoryItem = next((p for p in group_inventory_items(user.inventory or [])
                               if p.id == callback_data.item_id), None)
    if (not item):
        return

    await state.update_data(user=user, item=item)

    try:
        await callback.message.delete()
    except:
        pass

    answer = await bot.send_message(callback.message.chat.id, dict.inventory_item_info(item),
                                    reply_markup=interactive_kb.item_keyboard(user, item, 1),
                                    parse_mode=ParseMode.HTML)
    await Utils.delete_old_message([answer], 60)

@rt.callback_query(StoreCF.filter(F.action == "cancel"))
async def cancel_choice_product(callback: CallbackQuery, callback_data: StoreCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'store_mr' in state_data): return
    store_mr: StoreManager = state_data["store_mr"]
    
    if (store_mr.customer.tg_id != callback.from_user.id):
        return

    await callback.message.edit_caption(caption=dict.store_description(store_mr.products, store_mr.customer),
        reply_markup = store_kb.store_products(store_mr.products, store_mr.customer),
        parse_mode=ParseMode.HTML
    )

@rt.callback_query(StoreCF.filter(F.action == "exit"))
async def exit_store(callback: CallbackQuery, callback_data: StoreCF, state: FSMContext):
    state_data = await state.get_data()
    if (not 'store_mr' in state_data): return
    store_mr: StoreManager = state_data["store_mr"]

    try:
        user:Optional[User] = await user_repo.get_user(store_mr.customer.tg_id)
        answer:Message = None

        await callback.message.delete()
        answer = await bot.send_message(callback.message.chat.id, dict.store_exit(user),
                                        parse_mode=ParseMode.HTML)
        store_mr.closeStore()

        if (answer):
            await Utils.delete_old_message([answer], 5)
    except:
        await callback.message.delete()