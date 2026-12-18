from features.battles.battle_unit_entity import BattleUnit, BodyParts, AttackResult
from features.bestiary.data.models.bestiary_dto import BestiaryEntry, BestiaryKind
from features.achievement.data.models.achievement_dto import (AchievementDef, AchievementKind,
                                                              AchievementState, Metric)
from features.items.data.models.inventory_item_dto import InventoryItem
from features.items.data.models.store_item_dto import StoreItem
from features.items.data.models.base_item_dto import BaseItem
from features.raid.data.models.raid_dto import RaidAttempt, RaidPayout
from aiogram.utils.markdown import hbold, hcode, hblockquote
from features.battles.data.models.monster_dto import Monster
from core.utils.text_processing import TextProcessing as tp
from core.data.models.winners_log_model import WinnersLog
from core.utils.enums import AttackStatus, BattleMode
from typing import Optional, List, Dict, Tuple, Union
from features.user.data.dtos.user_dto import User
from core.data.data_base import DataBase
from core.utils.utils import Utils
import random
import html
import re

INVENTORY_PAGE_SIZE = 9
INVENTORY_ROW_SIZE = 3

BESTIARY_SECTIONS = (
    (BestiaryKind.monster, "👹", "Монстры"),
    (BestiaryKind.fish, "🐟", "Рыба"),
    (BestiaryKind.item, "🎒", "Предметы"),
)

ACHIEVEMENT_SECTIONS = (
    (AchievementKind.bestiary, "📚", "Бестиарий"),
    (AchievementKind.fishing, "🎣", "Рыбалка"),
    (AchievementKind.hunting, "🏹", "Охота"),
    (AchievementKind.pencil, "📏", "Стержень"),
    (AchievementKind.unique, "⭐", "Особые"),
)

# Лимит подписи к фото в Telegram (газета уходит как caption к картинке)
TELEGRAM_CAPTION_LIMIT = 1024


def visible_text_length(markup: str) -> int:
    """Длина текста после парсинга HTML-разметки — именно так Telegram считает лимит
    (теги и entity не учитываются, учитывается только видимый текст)."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", markup)))

def inventory_page_bounds(total:int) -> List[Tuple[int, int]]:
    """Разбивка инвентаря на страницы по INVENTORY_PAGE_SIZE записей;
    последняя страница может содержать неполный ряд."""
    pages:List[Tuple[int, int]] = []
    start = 0
    while start < total:
        count = min(INVENTORY_PAGE_SIZE, total - start)
        pages.append((start, count))
        start += count
    return pages or [(0, 0)]

def group_inventory_items(items:List[InventoryItem]) -> List[InventoryItem]:
    """Экземпляры одного предмета (рыба) сливаются в одну запись: количество и вес суммируются.
    instance_id группы — id первого экземпляра, все id лежат в meta['instance_ids']."""
    grouped:List[InventoryItem] = []
    positions:Dict[int, int] = {}

    for item in items:
        if item.quantity <= 0:
            continue

        if item.instance_id is None:
            grouped.append(item)
            continue

        weight = float((item.meta or {}).get("weight_kg") or 0)
        position = positions.get(item.id)

        if position is None:
            merged = item.model_copy(deep=True)
            merged.meta = {
                **(item.meta or {}),
                "weight_kg": round(weight, 2),
                "weights": [weight],
                "instance_ids": [item.instance_id],
            }
            positions[item.id] = len(grouped)
            grouped.append(merged)
        else:
            merged = grouped[position]
            meta = merged.meta
            merged.quantity += item.quantity
            meta["weight_kg"] = round(float(meta["weight_kg"]) + weight, 2)
            meta["weights"].append(weight)
            meta["instance_ids"].append(item.instance_id)

    return grouped

###------------------------------------------------------------
###Разделы справки /help: (действие, текст на кнопке, сам текст)
###------------------------------------------------------------

HELP_SECTIONS:Tuple[Tuple[str, str, str], ...] = (
    ("hunt", "🏹 Охота",
     "<blockquote>🏹 Охота: одноинополая дрочильня</blockquote>\n\n"
     "Заходи через <code>/hub</code> → «⚔️ Охота»: "
     "Один выход в лес стоит <b>1⚡</b>, и столько же — если решишь переиграть бой заново.\n\n"
     "<b>Как бить:</b>\n"
     "→ по шкале туда-сюда летает бегунок\n"
     "→ за раунд надо попасть во <b>желто-зеленые зоны</b>, их две-три (узкие крит зоны и зеленые зоны лечения не обязательны)\n"
     "→ на раунд <b>3 секунды</b>, но есть небольшое восстановление за попадание по зоне, и полное восстановление за крит\n\n"
     "<b>Сердца:</b> ❤️❤️❤️ ровно три. Промах мимо зоны или сгоревший таймер — минус сердце и обнуление комбо. "
     "Кончились сердца — ты соснул, и чат об этом узнает.\n\n"
     "<b>Боссы:</b> примерно один из десяти выходит с пометкой <code>[БОСС]</code>. Толще, злее, "
     "но и монет с него больше\n\n"
     "<b>Что падает в карман:</b> монеты самого чудища, плюс надбавки — за каждые 5 подряд комбо, "
     "<b>2💰</b> за каждый крит и <b>5💰</b> если ты прошёл бой без единой царапины. "
     "Сверху может выпасть предмет: от хлама до эпика.\n\n"
     "Каждая победа идёт в счётчик убитых чудовищ и открывает запись в коллекциях.\n\n"
     "<i>Совет: жадность до критов иногда стоит сердца. И не вздумай писать скрипты для клиента — "
     "сервер пересчитывает весь бой, и команда зачистки будет оповещена по первому же подозрению</i>"),

    ("fishing", "🎣 Рыбалка",
     "<blockquote>🎣 Рыбалка: полутора кнопочная дрочильня</blockquote>\n\n"
     "<code>/hub</code> → «🎣 Рыбалка», один заброс — <b>1⚡</b>.\n\n"
     "<b>Как вываживать:</b>\n"
     "→ держишь палец — бегунок ползёт вверх, отпустил — падает\n"
     "→ держишь бегунок на рыбе — прогресс поимки растёт\n"
     "→ ушёл мимо — прогресс тает на глазах\n"
     "→ заполнил шкалу до конца — рыба твоя\n\n"
     "Чем тяжелее рыба — тем резче она мечется, тем уже окно подсечки и тем меньше у тебя времени.\n\n"
     "<b>Подсёк раньше времени</b> — и рыба ушла на глубину, а энергия уже потрачена. Обидно, да.\n\n"),

    ("arena", "🏟️ Арена",
     "<blockquote>🏟️ Арена: двухкнопочная дрочильня (есть кнопка ПРОПУСТИТЬ)</blockquote>\n\n"
     "<code>/gamba_house</code> → «🏟️ Арена». Дерутся две туши, ты только ставишь и кричишь с трибуны.\n\n"
     "<b>Ставка:</b> <b>5💰</b> или <b>15💰</b> на одного из бойцов\n"
     "<b>Выигрыш:</b> ставка возвращается <b>×2</b>\n"
     "<b>Ничья:</b> оба легли — ставка сгорела, твоя жопа тоже\n"
     "<b>Кулдаун:</b> одна ставка в час\n\n"),

    ("gamba", "🎰 Гамба-хаус",
     "<blockquote>🎰 Гамба-хаус: за твои деньги мы знатно тебя РАЗВЕДЕМ</blockquote>\n\n"
     "Открывается командой <code>/gamba_house</code> или через <code>/hub</code>. "
     "<b>🎰 Треш-лото</b> — ставки <b>5</b>, <b>10</b> и <b>20💰</b>:\n"
     "💎 <code>777</code> — ДЖЕКПОТ: <b>4–6×</b> от ставки деньгами, <b>3–5⚡</b> и <b>+10см</b> сверху\n"
     "🍀 три одинаковых — деньги <b>2–3×</b> ставки, либо мазь на сантиметры, либо энергия размером со ставку\n"
     "🌱 две одинаковые подряд — чуть-чуть сантиметров, монет или <b>2⚡</b>\n"
     "☘️ совпали крайние — утешительная мелочь\n"
     "Чем жирнее ставка, тем жирнее множители!\n\n"
     "<b>🎲 Кубики</b> — бесплатно, раз в час:\n"
     "🍀 угадал «меньше 7» или «больше 7» — <b>15💰</b>\n"
     "💎 угадал ровно 7 — <b>55💰</b>"),

    ("store", "🛒 Торгомат и рюкзак",
     "<blockquote>🛒 Торгомат DICKSI: пакетик брать будете?</blockquote>\n\n"
     "<b>Торгомат</b> — <code>/hub</code> → «🛒 Торгомат DICKSI». Цены на витрине заканчиваются на «,99», "
     "потому что маркетинг.\n\n"
     "📦 Каждый день в <b>9:00</b> привоз: полки пополняются, два товара исчезают, "
     "а на два других скидка <b>25–50%</b>.\n\n"
     "<b>Рюкзак</b> — <code>/me</code> → «🎒 Инвентарь» "
     "Варианты взаимодействия с предметом:\n"
     "📤 применить на себя\n"
     "🎯 порадовать товарища\n"
     "💰 продать — за половину цены"),

    ("pencil", "🍆 Стержень и /me",
     "<blockquote>🍆 Стержень: главный предмет спора в этом чате</blockquote>\n\n"
     "<b><code>/pencil</code></b> — раз в 24 часа. Разброс от <b>−4</b> до <b>+6</b> см за подход.\n\n"
     "Недоволен результатом? Либо жди сутки, либо используй предмет из рюкзака, который сбрасывает таймер проверки.\n\n"
     "<b><code>/me</code></b> — вся подноготная одним сообщением:\n"
     "🏅 место в топе по длине\n"
     "💰 монеты и ⚡ энергия\n"
     "📊 статистика: спины и джекпоты, выигрыши в треш-лото, кубики, арена, убитые чудовища, килограммы рыбы, достижения\n"
     "⏰ таймеры до следующей проверки стержня и до кубиков\n"
     "🎒 рюкзак, 📖 коллекции и 🏅 достижения — кнопки под сообщением\n\n"
     "<b>⚡ Энергия</b> — топливо для охоты и рыбалки: 1⚡ за выход. Капает по 1⚡ каждые <b>30 минут</b>, "
     "потолок у каждого чата свой. Бачок заполнился — бот шепнёт об этом в личку"),

    ("collections", "📖 Коллекции и ачивки",
     "<blockquote>📖 Коллекции и 🏅 достижения</blockquote>\n\n"
     "<b>📖 Коллекции</b> — <code>/me</code> → «📖 Коллекции», три раздела:\n"
     "👹 Монстры — запись открывается за убийство на охоте\n"
     "🐟 Рыба — за пойманный хвост, отдельно хранится твой рекорд веса\n"
     "🎒 Предметы — за любую добытую вещь: купил, выбил с чудища, вытащил из слота или билетика\n\n"
     "Неоткрытое показывается как <code>???</code>.\n\n"
     "<b>🏅 Достижения</b> — <code>/me</code> → «🏅 Достижения». Пять разделов: бестиарий, рыбалка, охота, "
     "стержень и особые"),

    ("events", "📰 Газета и события",
     "<blockquote>📰 Чумные вести и расписание дня</blockquote>\n\n"
     "<b>📰 «Чумные вести»</b> — каждое воскресенье в <b>19:00</b> по Москве. Внутри:\n"
     "🎣 рыбак недели — самая тяжёлая рыба за семь дней, премия <b>50💰</b>\n"
     "🏹 лучший охотник недели — премия <b>50💰</b> и слёзная жалоба от союза нечисти\n"
     "💸 главный транжира гамба-хауса — без премии, зато с уважением казино\n"
     "🌧 пара блоков анекдотов, чтобы не забывал, зачем всё это\n\n"
     "Выпуски листаются кнопками под газетой — старые номера никуда не деваются.\n\n"
     "<b>Что ещё происходит:</b>\n"
     "🏪 <b>9:00</b> — привоз в торгомате и новые скидки\n"
     "🎁 <b>10:30</b> — розыгрыш мази: случайному игроку не из топов прилетает <b>+1…+2 см</b>\n"
     "💵 <b>18:00</b> — получка, <b>+10💰</b> всем работягам чата"),
)

HELP_SECTION_TEXT:Dict[str, str] = {action: text for action, _, text in HELP_SECTIONS}

class Dictionary():
    _instance = None
    db = DataBase()

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not hasattr(self, 'initialized'):
            self.initialized = True

    async def init(self):
        await self.load_strings()

    ###------------------------------------------------------------
    ###Описание команд бота
    ###------------------------------------------------------------

    help:str = "Что умеет бот"

    me:str = "Информация обо мне"

    pencil:str = "Недоволен своим размером? ЖМИ СЮДА"

    leaderboard_description:str = "ЧСВ жмет? Покажи им свое место! (и их заодно)"

    sticker_pack:str = "Аудио стикеры!"

    winners_log_description:str = "🗒 Список выигрышей игроков"

    edit_sticker_set:str = "Изменить набор стикеров"

    create_sticker_set:str = "Создать набор стикеров"

    trash_loto:str = "🎰 Деньги карман жгут? Попытай удачу за 5💰"

    dice_game:str = "🎲 Кидаешь кубик и выигрываешь!"

    gamba_house:str = "🎲 🎰 Оставь надежду, всяк сюда входящий!"

    hub:str = "🪧 Пора найти приключений себе на жепу"

    hunt:str = "⚔️ Бери наперевес свой pencil и вперед, геройствовать!"

    ###------------------------------------------------------------
    ###Общее
    ###------------------------------------------------------------

    __access_denied:List[str] = ["🚧 Отказано 🚧", "⛔️ Запрещено ⛔️", "❗️ Нет ❗️", "‼️ Нельзя ‼️"]

    error:str = "Что-то мне сегодня плохо, приходи попозже..."

    tech_works:str = "🚧 Ведутся технические работы 🚧"

    access_denied_mem:str = "🤡 А ты у нас самый смелый или хитрый? -5см 🤡"

    exit:str = "❌ Выход"

    back:str = "↩ Назад"

    skip:str = "⏩ Пропустить"

    trigger:str = "🚀 Запустить"

    rules:str = "❓ Правила"

    bot_description:str = "<blockquote>🤡 Я Шут Ромашковый. У нас тут что-то вроде интерактивной игры</blockquote>\n\n"\
                        "🪧 Всё веселье живёт в <code>/hub</code>: охота на нечисть, рыбалка, торгомат и гамба-хаус\n"\
                        "🍆 <code>/pencil</code> — меряйся хозяйством с другими участниками! Поможет получить БОЛЬШОЕ признание <i>(но есть шанс, что уменьшит его)</i>. "\
                        "Бот все же заскамил тебя? Подожди 24 часа и пробуй еще раз!\n"\
                        "ℹ️ <code>/me</code> — сводка твоих успехов, рюкзак, коллекции и достижения\n"\
                        "🎲 <code>/gamba_house</code> — за твои деньги мы знатно тебя <s>разведем</s>РАЗВЛЕЧЕМ\n"\
                        "🎬 <code>/sticker_pack</code> — отправит ссылку на стикеры, которые МАГИЧЕСКИМ образом превращаются в видео!\n\n"\
                        "❓ Команда <code>/help</code> расскажет про каждую механику подробнее — жми кнопки, не стесняйся\n\n"\
                        "<i>Все вопросы и предложения отправлять на почтовый ящик:</i> <code>2202202000651657</code>"

    __help_intro:str = "<blockquote>🤡 Справочник Шута Ромашкового: чем тут можно занять руки</blockquote>\n\n"\
                        "Схема простая: монетки 💰 капают за охоту, рыбалку, казино и ежедневную получку, "\
                        "а тратятся на сантиметры {{pencil_gen}}, шмот в торгомате и 💎СТАВКИ💎.\n\n"\
                        "🪧 <code>/hub</code> — чтобы не потеряться, все в одном месте: охота, рыбалка, торгомат, гамба-хаус\n"\
                        "🍆 <code>/pencil</code> — раз в сутки проводим опасные операции без анестезии\n"\
                        "ℹ️ <code>/me</code> — статистика, рюкзак, коллекции и достижения\n"\
                        "🎲 <code>/gamba_house</code> — слоты, кубики и арена\n"\
                        "🎬 <code>/sticker_pack</code> — видео-стикеры\n\n"\
                        "⚡ Охота и рыбалка жрут энергию: 1⚡ за выход, капает по 1⚡ каждые 30 минут.\n\n"\
                        "<i>А вопросы и предложения кидай на почтовый ящик:</i> "\
                        "<code>2202202000651657</code>"
    
    __answer_restricted:str = "⛔️ Команду вызвал {{user_link}}, так что руки прочь!"

    bot_names:List = [
        "Егор", "Сеня", "Виталий", "Николай", "Толя", "Яша"
    ]

    bot_custom_titles:List = [
        "Black hole", "SVO", "Балтика шестерка", "Рядовой LGBTK+", "Трубоеб", "Рептайл", "Шнейне"
    ]

    ###------------------------------------------------------------
    ###Взаимодействие с пользователем
    ###------------------------------------------------------------
    
    __first_meet:str = 'А тебя я раньше здесь не видел... Ты, значится, {{user_link}}! '\
    'А я Шут. Ромашковый.🤡 Я работаю на мобильных разработчиков в их мобильном подвале. '\
    'Дай-ка я на тебя взгляну...\nИзмерим {{pencil_accu}}...'\
    '\nОго! Вот это питон! {{length}}\n'\
    '{{custom_title}}'
    
    __user_information:str = f'{hblockquote("🔍 {{user_link}} {{custom_title}} Имеет {{pencil_accu}} длинной {{length}}!")}\n'\
    '{{medal}} Место в топе: {{place_in_top}}\n'\
    '💰 Монет на руках: {{money}}\n'\
    '⚡️ {{energy}} {{time_to_energy_restore}}\n'\
    '{{shield_note}}'\
    '\n{{user_stats}}\n\n'\
    '⏰ <i>До проверки {{pencil_gen}}: {{time_to_pencil}}</i>\n'\
    '⏰ <i>До игры в кости: {{time_to_dice}}</i>'

    __inventory_info:str = "<blockquote>🎒 Инвентарь {{user_link}}</blockquote>\n{{items}}"

    __inventory_item_info:str = "<blockquote>{{title}}</blockquote>\n<i>{{description}}</i>"

    __inventory_sell:list[str] = ["💰 Ты бы еще консервных банок насобирал! Держи копейки: {{money}}", 
                                  "💰 Не пользованные, надеюсь? Ладно, держи копейки: {{money}}",
                                  "💰 Вот так бы всегда? Держи копейки: {{money}}"]

    __bestiary_menu:str = "<blockquote>📖 Коллекции {{user_link}}</blockquote>\n{{sections}}"

    __bestiary_section:str = "<blockquote>{{icon}} {{title}} · {{found}} из {{total}}</blockquote>\n{{entries}}"

    __bestiary_empty:str = "<i>Ни одной записи — самое время выбраться на охоту.</i>"

    __achievements_menu:str = "<blockquote>🏅 Достижения {{user_link}}: {{earned}} из {{total}}</blockquote>\n{{sections}}"

    __achievements_section:str = "<blockquote>{{icon}} {{title}}: {{earned}} из {{total}}</blockquote>\n{{entries}}"

    __achievements_empty:str = "<i>Ни одного достижения. Полученные здесь не сгорают — заглядывай после охоты.</i>"

    __achievement_instant:str = "?"

    __achievement_unlock:str = "<blockquote>🏅 {{user_link}}, {{header}}!</blockquote>\n{{achievements}}\nНаграда: {{reward}}"

    select_target:str = "🎁 Кто получит твой подарок?"

    use_myself:str = "📤 На себя"
    open_chest:str = "🔓 Открыть"
    equip_shield:str = "🍳 Взять в руки"
    select_target:str = "🎯 На цель"
    sell_item:str = "💰 Продать"
    target_left_chat:str = "🚫 Цель вышла из этого чата: применить предмет можно только на его участника"

    pencil_timer_decresc_target:str = "⏰ {{user_link1}} использовал {{item_title}} на {{user_link2}} и сбросил его таймер на проверку {{pencil_gen}}"
    pencil_timer_decresc:str = "⏰ {{user_link1}} использовал {{item_title}} на себя и сбросил таймер на проверку {{pencil_gen}}"

    dice_game_timer_decresc_target:str = "⏰ {{user_link1}} использовал {{item_title}} на {{user_link2}} и сбросил его таймер на игру в кости"
    dice_game_timer_decresc:str = "⏰ {{user_link1}} использовал {{item_title}} на себя и сбросил таймер на игру в кости"

    timer_reset_button:str = "Сбросить (-1 ⏱️)"

    item_steal_usage:str = "🐀 {{user_link1}} использовал {{item_title}} на {{user_link2}} и украл {{steal_item_title}}"
    item_steal_money:str = "🐀 {{user_link1}} использовал {{item_title}} на {{user_link2}} и украл {{money}}"

    length_decresc_target:str = "🔪 {{user_link1}} взял <code>{{item_title}}</code> и отрезал у {{user_link2}} {{length}} {{pencil_gen}}!"
    length_decresc:str = "🔪 {{user_link1}} взял {{item_title}} и отрезал у себя {{length}} {{pencil_gen}}, ненормальный..."

    energy_add_target:str = "⚡️ {{user_link1}} взял {{item_title}} и восстановил у {{user_link2}} {{energy}} энергии!"
    energy_add:str = "⚡️ {{user_link1}} взял {{item_title}} и восстановил {{energy}} энергии"

    length_add_target:str = "💊 {{user_link1}} взял {{item_title}} и увеличил у {{user_link2}} {{pencil_accu}} на {{length}}!"
    length_add:str = "💊 {{user_link1}} взял {{item_title}} и увеличил {{pencil_accu}} на {{length}}!"

    length_spoiled_target:str = "🤢 {{spoiled_note}} — {{pencil_accu}} изменился на {{length}}!"
    length_spoiled:str = "🤢 {{spoiled_note}} — {{pencil_accu}} изменился на {{length}}!"

    energy_spoiled_target:str = "🤢 {{spoiled_note}} — энергия изменилась на {{energy}}!"
    energy_spoiled:str = "🤢 {{spoiled_note}} — энергия изменилась на {{energy}}!"

    length_lucky_target:str = "🍀 {{user_link1}} провёл {{item_title}} по {{user_link2}} и попал мимо вреда: {{pencil_accu}} вырос на {{length}}!"
    length_lucky:str = "🍀 {{user_link1}} провёл {{item_title}} по себе и вышло в плюс: {{pencil_accu}} вырос на {{length}}!"
    energy_lucky_target:str = "🍀 {{item_title}} оказалась полезной: {{user_link2}} получил {{energy}} энергии!"
    energy_lucky:str = "🍀 {{item_title}} оказалась полезной: {{user_link1}} восстановил {{energy}} энергии!"
    energy_hurt_target:str = "🩸 {{user_link1}} влил {{item_title}} в {{user_link2}}: энергия просела на {{energy}}!"
    energy_hurt:str = "🩸 {{user_link1}} сам принял {{item_title}}: энергия просела на {{energy}}!"

    __shield_activated:str = "🍳 {{user_link}} надевает {{shield_title}}. Запас прочности: <b>{{charges}}</b>"
    __shield_already_active:str = "🛡 {{user_link}} уже держит {{shield_title}} — второй щит в руки не возьмёшь!"
    __shield_absorbed:str = "🛡 {{shield_title}} отражает удар {{victim_link}}. Зарядов осталось: <b>{{left}}</b>"
    __shield_broken:str = "💥 {{shield_title}} выдерживает последний удар и ломается!"
    __shield_profile_note:str = "🛡 <i>Под защитой {{shield_title}}, зарядов: <b>{{charges}}</b></i>\n"

    private_messages_restriction:str = "🚧 такое тебе(🤡) тут делать ПОКА ЧТО запрещено 🚧"

    __user_link_m2 : str = '[{{full_name}}](tg://user?id={{tg_id}})'

    __user_link_html : str = '<a href="tg://user?id={{tg_id}}">{{full_name}}</a>'

    __not_enough_money:str = '🤡 {{user_link}}, у тебя карман дырявый, иди подкопи:D'

    ###------------------------------------------------------------
    ###Создание набора стикеров
    ###------------------------------------------------------------

    error_sticker_set_create:str = "Ошибка создания набора стикеров"

    use_this:str = "Использовать видео стикера"

    send_sticker_placeholder:str = "Отправь видео, которым будет заменяться стикер"

    __sticker_set_create_success: str = "🟢 Набор стикеров создан: https://t.me/addstickers/{{sticker_set_name}}"

    ###------------------------------------------------------------
    ###Изменение набора стикеров
    ###------------------------------------------------------------

    __sticker_add_to_set_success: str = "🟢 Стикер добавлен: https://t.me/addstickers/{{sticker_set_name}}"
    
    __sticker_set_link: str = "https://t.me/addstickers/{{sticker_set_name}}"
    
    choice_sticker_set:str = "Выбери набор стикеров, который хочешь изменить"

    sticker_set_list_is_empty:str = "Нет наборов стикеров!"

    sticker_edit_variants:str = "Вот что мы можем с ним сделать:"

    delete_sticker_set_success:str = "🟢 Удалили удачно!"

    delete_sticker_set:str = "🚫 Удалить набор"

    add_sticker_to_set:str = "📥 Добавить стикер"

    delete_sticker_from_set:str = "🗑️ Удалить стикер"

    ###------------------------------------------------------------
    ###Текстовые переменные треш лото
    ###------------------------------------------------------------

    __gamba_house_description:str = "<blockquote>🎰🎲 Шут и Госпожа Удача приветствуют тебя, {{user}}! Как пожелаешь заскамить тебя сегодня?</blockquote>\n\n<i>Скам-хаус заработал: {{total}}</i>"
    
    __trash_loto_consolation_money_award: str = "🌱 чут-чут повезло, держи копейку, {{user_link}}: {{money}}"
    
    __trash_loto_minor_length_award: str = "🍆 {{user_link}} выиграл мазь для увеличения {{pencil_gen}} на целых {{length}}!"

    __trash_loto_minor_energy_award: str = "⚡️ {{user_link}} выиграл энергетик объемом {{energy}}!"

    __trash_loto_minor_money_award: str = "☘️ Сегодня твой день, {{user_link}}! Выигрыш составил: {{money}}"

    __trash_loto_major_energy_award: str = "<blockquote>⚡️ ВОТ ЭТО УДАЧА!</blockquote> {{user_link}}, бочку энергетика за счет заведения {{energy}}!"
    
    __trash_loto_major_length_award: str = "<blockquote>🍆 ВОТ ЭТО УДАЧА!</blockquote> {{user_link}}, весь персонал казино тянул за твой {{pencil_accu}}, и вытянул на целых {{length}}!"

    __trash_loto_major_money_award: str = "<blockquote>🍀 ВОТ ЭТО УДАЧА!</blockquote> {{user_link}}, на твоей совести наша бабка-бухгалтер! Выигрыш составил: {{money}}"

    __trash_loto_jackpot_money_award: str = "<blockquote>💎 ДЖЕКПОТ!!! 💎</blockquote>\n Однорукий бандит сегодня ты, {{user_link}}! Казино ОГРАБЛЕНО! Выигрыш составил: {{money}}, а еще {{length}}, и в довесок {{energy}}!"

    __trash_loto_lose:List[str] = [
        "🎰 Жена плачет, дочь рыдает, {{user_link}} снова доливает! Минус бабки...",
        "🧻 Додеп, додеп, еще додеп! Денег нет теперь на хлеб..."
    ]

    trash_loto_error:str = "Ошибочка вышла... Зато деньги твои целы!"

    ###------------------------------------------------------------
    ###Текстовые переменные игры с дайсами
    ###------------------------------------------------------------
    
    dice_game_start:str = "<blockquote>🎲 Кубики!</blockquote>\n Сделай свой прогноз:"

    __trash_loto_game_start:str = "<blockquote>🎰 Гамба! Кошель: {{money}}</blockquote>\n Сделай ставку:"

    dice_game_rules:str = "<b>🎲 Выше или ниже семи</b>\n"\
                          "Игрок перед броском делает «ставку»: будет ли сумма двух кубиков меньше 7, больше 7 или ровно 7\n"\
                          "<b>Выигрыш:</b> \n"\
                          "🍀 Угадал меньше или больше 7 - <b>15</b>💰\n" \
                          "💎 Угадал ровно 7 - <b>55</b>💰"
    
    __dice_lose:str = "🪗 <b>{{combination}}</b> Мимо! Повезет в следующий раз, {{user_link}}, но я не то чтобы гарантирую..."
    __dice_minor_win:str = "🎯 <b>{{combination}}</b> Угадал! Выигрыш твой, {{user_link}}! Ну чертяка! {{money}}"
    __dice_major_win:str = "<blockquote>💎 <b>{{combination}}</b> {{user_link}} супер угадал!</blockquote>\n"\
                           "Забирай свои грязные бумажки! {{money}}"

    __dice_combinations:Dict[List[int], List[str]] = {
        (1, 1) : ["Змеиные глазки", "Близнецы-подкидыши", "Копейки"],
        (1, 2) : ["Третий лишний", "Полторашка"],
        (1, 4) : ["Четыре шлюхи и сутенёр"],
        (2, 2) : ["Гуси лебеди"],
        (2, 3) : ["Пятый угол"],
        (3, 3) : ["Две косички", "Усы", "Барабаны"],
        (3, 4) : ["Топор"],
        (2, 5) : ["Топор", "Четвертак"],
        (1, 6) : ["Топор"],
        (4, 4) : ["Стулья", "Квадратная пара"],
        (5, 5) : ["Десятка червонная"],
        (4, 6) : ["Десятка червонная"],
        (6, 6) : ["Чертова дюжина", "Pay Day", "Вагоны"],
    }

    dice_smaller:str = "💵 <7 💵"
    dice_bigger:str = "💴 >7 💴"
    dice_equal:str = "💎 =7 💎"

    dice_error:str = "Ошибочка вышла..."

    ###------------------------------------------------------------
    ###Текстовые переменные битвы
    ###------------------------------------------------------------
    
    combat_interface:str = "\n{{player1_icon}} : {{player1}}\n"\
                             "HP: {{health1}} {{player1_status_change}}\n"\
                             "MP: {{mana1}}\n\n"\
                             "{{player2_icon}} : {{player2}} {{player2_strategy}}\n"\
                             "HP: {{health2}} {{player2_status_change}}"
                             
    gladiators_interface:str = "{{player1_icon}} : {{player1}}\n"\
                               "HP: {{health1}}\n\n"\
                               "{{player2_icon}} : {{player2}}\n"\
                               "HP: {{health2}}\n"\
    
    __monster_meeting:List[str] = [
        "❗️<code>{{monster_name}}</code>"
    ]

    __boss_meeting:List[str] = [
        "<blockquote>🚧 ОПАСНОСТЬ! Сильный противник <code>{{monster_name}}</code> 🚧</blockquote>"
    ]

    __gladiators_introduce:List[str] = [
        "📣 Под общие овации на арену выбрасывают ({{gladiator1_icon}}) <code>{{gladiator1_name}}</code>! Его соперник ({{gladiator2_icon}}) <code>{{gladiator2_name}}</code> уже стоит в боевой стойке и ждет сигнала!",
        "📣 На арене появляются наши бедолаги! ({{gladiator1_icon}}) <code>{{gladiator1_name}}</code> под грибами и не понимает, где находится, а ({{gladiator2_icon}}) <code>{{gladiator2_name}}</code> еле стоит на ногах от страха!",
    ]

    __battle_escape:List[str] = [
        "💨 {{member}} бежит, роняя кал и спотыкаясь о {{pencil_accu}}...",
        "💨 Ну что, {{member}}, помог тебе {{pencil}} {{length}}?",
        "💨 Пора дать на пятку, пока при памяти!"
    ]

    battle_protect_description:List[str] = [
        "прячется за {{pencil_inst}}",
        "спасается бегством за ближайший камень",
        "игнорирует любые попытки атаки",
        "не чувствует урона",
        "взывает к здравому смыслу и не получает урон",
        "демонстративно закатывает глаза, игнорируя урон",
        "использует режим бога и игнорирует любой урон",
        "отпрыгивает в последний момент",
        "делает вид, что это не больно",
        "жалуется на качество удара",
        "выставляет вперед стажера из тестеров, заблокировав им урон",
        "отрицает существование оппонента",
        "откатывается к прошлому состоянию без урона"
    ]

    battle_attacked_description:List[str] = [
        "драматично берется за окровавленное место",
        "выдает синий экран смерти",
        "падает, прижимая руки к {{part_dat}}",
        "медленно оседает на пол",
        "хватается за {{pencil_accu}}, хотя били в {{part_accu}}",
        "закатывает глаза и падает плашмя",
        "готовиться к флешбекам перед паверапом",
        "смотрит на новую дырень в теле, но делает вид, что так и было",
        "выдает ошибку <b>404 (ebalo not found)</b>",
        "вытирает пот со лба и кровь с {{pencil_gen}}",
    ]

    battle_attack_description:List[str] = [
        "выходит на удушающий {{pencil_inst}}",
        "прописывает двоечку в {{part_accu}}",
        "проводит психологическую атаку",
        "распахивает плащ",
        "стреляет сомнительной жидкостью",
        "давит интеплектом",
        "пытается насадить на {{pencil_accu}}",
        "втыкает {{pencil_accu}} в {{part}} оппонента",
        "начинает газлайтинг",
        "ломает через колено {{pencil_accu}} оппонента",
        "спамит один удар",
        "натягивает {{pencil_accu}} оппонента на глобус"
    ]

    battle_none_status_description:List[str] = [
        "удивляется пассивностью противника",
        "видит, как противник застрял в текстурах и не может атаковать"
    ]

    battle_dead_description:List[str] = [
        "сдох, обоссавшись и обосравшись!",
        "прикрывает болт рукой, затем падает без дыхания!",
        "становиться отрицательно живым!",
        "Добыча сбежала, порвав на прощание твой туз!"
    ]

    gladiators_cheer_up:List[str] = [
        "⚔️ Снеси ему кабину!",
        "⚔️ Переломи его об хуй!",
        "⚔️ Харкни ему в очко!",
        "⚔️ Двоечку этой пенсии!",
        "⚔️ Трахай, родной!",
        "⚔️ В помоечку!",
        "⚔️ Туда эту шмару!",
        "⚔️ Дай ему на клык!",
        "⚔️ Я щас трусы сниму!",
        "⚔️ Добить выживших!",
        "⚔️ Глубже, глубже давай!",
        "⚔️ Кончай в него! То есть его!!",
        "⚔️ ЭТОТ ПРИЦЕЛ ПРОСТО ИМБА!",
    ]

    gladiators_sucks:List[str] = [
        "🌧 Ну ты и кляча!",
        "🌧 Вставай, помойка!",
        "🌧 Вытри сопли и дерись!",
        "🌧 Вытри сопли и дерись!",
        "🌧 ГГ, проебали...",
        "🌧 Ну и на кого я поставил!?",
        "🌧 Я сейчас выйду тебя добить!",
        "🌧 Какой же ты нищий!",
        "🌧 После боя еще и от меня получишь!",
        "🌧 За что мне этот инвалид!",
        "🌧 Хватит уже нализывать яйца!",
    ]

    __hunt_loot:List[str] = [
        "Пошарим в воровском кармане... Ага! <code>{{item_icon}} {{item_name}}</code>!"
    ]

    ###------------------------------------------------------------
    ###Текстовые переменные магазина
    ###------------------------------------------------------------

    __store_description:str = "<blockquote>🛒 Приветствуем в <b>DICKSI</b>, {{user_link}}!</blockquote>\n"\
                              "<i>Пакетик брать будете или Вы со своим?</i>\n\n{{products}}\n<i>Баланс: {{money}}</i>"
    
    __product_description:str = "<blockquote>{{title}}</blockquote>\n<i>{{description}}</i>\n\n<b>Стоимость</b>: {{price}}"
    
    __buttons_types:List[str] = ['🈶','🈚️','🈸','🈺', '🈷️']

    __buttons_types_disabled:List[str] = ['🈴','🈵','🈹','🈲']

    __store_exit:List[str] = [
        "🚪 {{user_link}}, не задерживайте очередь, там за вами бабушка с 30 мешками сахара в руках уже сознание теряет!",
        "🚪 Ты бы еще консервных банок насобирал! Как проветришься, заходи...",
        "🚪 {{user_link}} стоит, копейки свои дрочит! Пропусти людей, не задерживай очередь!",
        "🚪 Слил вcю котлету треш лото, чудик, теперь даже на пакет денег нет"
    ]

    __product_buying_thanks:List[str] = ["💳 Оплата прошла, спасибо за покупку, {{user_link}}!", 
                                         "💳 Не желаете гречку по акции, корм для голубей, передние стойки стабилизатора на гранту? Спасибо за покупку, {{user_link}}, приходите еще!",
                                         "💳 За покупку вам бонус в виде наклейки! Наклеите 999 штук на свой {{pencil}}, и он увеличится на <b>1cm</b>"]
    
    __warehouse_update:str = "<blockquote>🏪 В магазине привоз, бегом за покупками!</blockquote>\n" \
                                                    "<i>Специальные предложения:\n</i>"\
                                                    "{{discounts_description}}"\
                                                    "<i>Этого сегодня нет, погрызли мыши:\n</i>"\
                                                    "{{out_of_stock_today}}"\
                                                    "<code>Поторопись опередить бабок в гонке за просрочкой!\n</code>"

    ###------------------------------------------------------------
    ###Описания розыгрышей
    ###------------------------------------------------------------

    __draw_list:List[str] = [
        '🎁 Запускаем розыгрыш мази для увеличения {{pencil_gen}} среди лоутабов! '\
        'И сегодняшним победителем становится... 🎉{{user_link}}🎊, поздравляем победителя!\n'\
        'Его выигрыш составил: {{length}}'
    ]

    __day_salary:str = "<blockquote>💵 <b>ПОЛУЧКА</b>!</blockquote>\nРаботяги получают свои честно заработанные {{money}}! "\
                        "\nНе забывайте проставить время в карточке!"
    
    __tech_work_compensation:str = "<blockquote>🚧 <b>ОБНОВЛЕНИЕ!</b>!</blockquote>\nА работяги в честь праздника получают премию: {{money}}!"

    ###------------------------------------------------------------
    ###Описания подведения итогов
    ###------------------------------------------------------------

    __weekly_winners:List[str] = [
        "<blockquote>🏆 Начинаем подведение итогов в номинации «Самый длинный {{pencil}} недели»!</blockquote>\n{{winners}}"
    ]

    __leaderboard:str = "<blockquote>🍆 Длинный {{pencil}} - это про них!</blockquote>\n{{leaderboard}}"
    __leaderboard_empty:str = "<blockquote>🍆 Длинный {{pencil}} - это про них!</blockquote>\nПока в этом чате некому похвастаться {{pencil_gen}}. Твой выход!"

    __leaderboard_monsters:str = "<blockquote>⚔️ Истребители чудовищ · {{period}}</blockquote>\n{{rows}}"
    __leaderboard_monsters_empty:str = "<blockquote>⚔️ Истребители чудовищ · {{period}}</blockquote>\nПока никто не завалил ни одного чудовища. Твой выход!"
    __leaderboard_fish:str = "<blockquote>🎣 Самый тяжёлый улов · {{period}}</blockquote>\n{{rows}}"
    __leaderboard_fish_empty:str = "<blockquote>🎣 Самый тяжёлый улов · {{period}}</blockquote>\nПока никто ничего не выловил. Закидывай удочку!"

    __winners_log:str = "<blockquote>🗓 Таблица данных о выигрышах пользователей</blockquote>\n{{logs}}"

    ###------------------------------------------------------------
    ###Еженедельная газета «Чумные вести»
    ###------------------------------------------------------------

    __newspaper_header:List[str] = [
        "<blockquote>📰 Чумные вести №{{number}} — выпуск от {{date}}</blockquote>",
        "<blockquote>🗞 Чумные вести №{{number}}\nСвежий выпуск от {{date}}! Читайте, завидуйте, ловите.</blockquote>",
        "<blockquote>📰 Чумные вести №{{number}} · {{date}}\nВсё самое важное за неделю — в одном листке.</blockquote>",
    ]

    __newspaper_fish:List[str] = [
        "🎣 <b>Рыбак недели</b>\n{{user_link}} вытащил <code>{{fish_name}}</code> на <b>{{weight}} кг</b> и забирает {{reward}}! А весь чат за неделю наловил <b>{{total_weight}} кг</b> — леска до сих пор дымится.",
        "🐟 <b>Чудовище глубин повержено</b>\n{{user_link}} добыл <code>{{fish_name}}</code> весом <b>{{weight}} кг</b>. Награда — {{reward}}. Суммарный улов недели: <b>{{total_weight}} кг</b>.",
        "🏆 <b>Золотой крючок</b> уходит {{user_link}} — <code>{{fish_name}}</code> на <b>{{weight}} кг</b> и {{reward}} в карман. Общий улов чата за неделю — <b>{{total_weight}} кг</b>.",
        "⚓ <b>{{weight}} кг</b> живого серебра!\n{{user_link}} поймал <code>{{fish_name}}</code>, и редакция высылает приз: {{reward}}. Все рыбаки вместе вытащили <b>{{total_weight}} кг</b> за неделю.",
    ]

    __newspaper_no_fish:List[str] = [
        "🎣 <b>Рыбак недели</b>\nНа этой неделе рыба ушла в отпуск — ни одного хвоста на всю округу. Удочки сохнут, рыбаки грустят.",
        "🐟 <b>Тишь да гладь</b>\nНи одной поимки за неделю. Водоём хранит молчание, а рыба — девственность рекордов.",
    ]

    __newspaper_spender:List[str] = [
        "💸 <b>Спонсор недели</b>\n{{user_link}} спустил {{spent}} в гамба-хаусе. Все игроки вместе оставили там {{total_spent}}. Казино благодарит за щедрость.",
        "🎰 <b>Главный транжира</b>\n{{user_link}} вложил {{spent}} в слот-машину. Общий навар казино за неделю — {{total_spent}}. Отдача? Не, не слышали.",
        "💰 <b>Щедрость без границ</b>\n{{user_link}} оставил в гамба-хаусе {{spent}}. А все игроки суммарно спустили {{total_spent}}. Автоматы аплодируют стоя.",
    ]

    __newspaper_no_spender:List[str] = [
        "💸 <b>Спонсор недели</b>\nНа этой неделе в гамба-хаусе царила подозрительная экономия — никто не сделал ни ставки. Казино скучает.",
    ]

    __newspaper_monsters:List[str] = [
        "👹 <b>Жалоба из союза нечисти</b>\nВ редакцию поступила жалоба: <code>{{monster_name}}</code> пишет — «За неделю вы истребили <b>{{kills}}</b> моих сородичей! Требую компенсации и отпуск». Больше всех отличился {{user_link}} — ему выписана премия {{reward}}!",
        "🧟 <b>Стон из подземелья</b>\n<code>{{monster_name}}</code> слёзно жалуется: «<b>{{kills}}</b> убитых за неделю — это уже не охота, а геноцид!». Ударнику {{user_link}}, премия {{reward}}!",
        "📜 <b>Петиция нечисти</b>\nСоюз монстров в лице <code>{{monster_name}}</code> сообщает: «Мы потеряли <b>{{kills}}</b> бойцов за неделю и настаиваем на перемирии». Почётный истребитель — {{user_link}}, премия {{reward}}!",
        "⚔️ <b>Хроника охоты</b>\nЗа неделю полегло <b>{{kills}}</b> монстров, и <code>{{monster_name}}</code> уже готов мстить. Лучший охотник — {{user_link}}, ему выписана премия {{reward}}!",
    ]

    __newspaper_no_monsters:List[str] = [
        "👹 <b>Союз нечисти ликует</b>\nЗа неделю не пострадал ни один монстр. <code>{{monster_name}}</code> шлёт охотникам благодарности и просит не расслабляться — вы явно спали.",
        "🕊 <b>Перемирие в подземелье</b>\nНи одного убитого монстра за неделю. <code>{{monster_name}}</code> устраивает праздник и напоминает: охотники, вы где?",
    ]

    ###------------------------------------------------------------
    ###интерактивные действия изменения размера
    ###------------------------------------------------------------
    
    __positive_length_change:List[str] = [
        "плюс {{pencil}}"
    ]

    __negative_length_change:List[str] = [
        "минус {{pencil}}"
    ]

    ### 0 - Именительный падеж
    ### 1 - Родительный
    ### 2 - Дательный
    ### 3 - Винительный
    ### 4 - Творительный
    ### 5 - Предложный 
    member_names:List[List[str]] = [
        ["член", "члена", "члену","член","членом",""],
        ["нефритовый стержень", "нефритового стержня", "нефритовому стержню","нефритовый стержень","нефритовым стержнем",""],
        ["питон", "питона", "питону","питон","питоном",""],
        ["смычок", "смычка", "смычку","смычок","смычком",""],
        ["дрын", "дрына", "дрыну","дрын","дрыном",""],
        ["хер", "хера", "херу","хер","хером",""],
        ["елда", "елды", "елде","елду","елдой",""],
        ["болт", "болта", "болту","болт","болтом",""],
        ["прибор", "прибора", "прибору","прибор","прибором",""],
        ["чучундрик", "чучундрика", "чучундрику","чучундрик","чучундриком",""],
        ["пистон", "пистона", "пистону","пистон","пистоном",""]
    ]

    __timer_message:str = "{{user_link}}, с тебя уже хватит, приходи позже...\n"\
    "<blockquote>⏰ Осталось потерпеть: {{time_left}}</blockquote>"

    __hunt_timer_message:str = "{{user_link}}, отдохни, вылечи раны с последней охоты!\n"\
    "<blockquote>⏰ Осталось потерпеть: {{time_left}}</blockquote>"
    
    __energy_drain:str = "<blockquote>⚡️ {{user_link}}, у тебя недостаточно энергии!</blockquote>"

    ###------------------------------------------------------------
    ###Уведомления о кулдаунах (уходят в личку из очереди уведомлений)
    ###------------------------------------------------------------

    __energy_full_notification:str = "⚡️ {{user_link}}, твой бачок энергии заполнен до отказа!"

    __dice_ready_notification:str = "🎲 {{user_link}}, Ставка на дайсы ждет — жду тебя в гамба-хаусе!"

    __arena_ready_notification:str = "🏟 {{user_link}}, нашли новых гладиаторов, пора сделать ставку!"

    __pencil_ready_notification:str = "🍆 {{user_link}}, <code>/pencil</code> снова в строю — самое время помериться!"

    __raid_ready_notification:str = "👹 {{user_link}}, жду в рейде!"

    __notification_settings:str = "<blockquote>🔔 Настройки уведомлений</blockquote>\n\n"\
    "Выбери, о чём Шут может напоминать тебе в личке:\n\n"\
    "⚡️ — энергия заполнилась до отказа\n"\
    "🏟 — остыла ставка на арене\n"\
    "🎲 — остыли кубики\n"\
    "🍆 — снова готов <code>/pencil</code>\n"\
    "👹 — остыл кулдаун рейда\n\n"\
    "<i>Настройки личные и действуют во всех чатах.</i>"
    
    ###------------------------------------------------------------
    ###Методы
    ###------------------------------------------------------------
    
    async def load_strings(self) -> bool:
        try:
            self.__negative_length_change.extend(await self.db.get_negative_length_change_assets())
            self.__positive_length_change.extend(await self.db.get_positive_length_change_assets())
            return True
        except Exception as error:
            print(f"load assets error: {error}")
            return False

    def access_denied(self) -> str:
        return f'<blockquote>{random.choice(self.__access_denied)}</blockquote><i>Раздел временно недоступен...</i>'
    
    def help_intro(self) -> str:
        return tp.text_replacement(self.__help_intro, {
            **self.random_member(),
        })

    def help_section(self, action:str) -> Optional[str]:
        return HELP_SECTION_TEXT.get(action)
        
    def gamba_house_description(self, total_gamba_house_win, user:User) -> str:
        return tp.text_replacement(self.__gamba_house_description, {
            "total":self.money_wrapper(total_gamba_house_win, False),
            "user":self.get_user_link(user.tg_name, user.tg_id),
        })
    
    def trash_loto_game_start(self, user:User) -> str:
        return tp.text_replacement(self.__trash_loto_game_start, {
            "money":self.money_wrapper(user.money, False),
        })
    
    def hunt_monster_meeting(self, monster:Monster, strategy:str, fighting_style_visual:str) -> str:
        return tp.text_replacement(random.choice(self.__monster_meeting if (monster.tag == "mob") else self.__boss_meeting) + f" ({strategy})" + \
                                   f"\n\n❤️ <b>Здоровье: {monster.health}</b>\n"\
                                   f"🔪 <b>Атака: {monster.min_damage}-{monster.max_damage}</b>\n"\
                                   f"🎯 <b>Крит. шанс: {monster.crit_chance}%</b>\n"\
                                   f"🥋 <b>Стиль боя</b>: {fighting_style_visual}\n"
                                   f"\n<b>Описание:</b> <i>{monster.description}</i>" , {
            "monster_name": monster.name,
            **self.random_member(),
        })

    def hunt_monster_meeting_short(self, monster:Monster, strategy:str, fighting_style_visual:str) -> str:
            return tp.text_replacement(random.choice(self.__monster_meeting if (monster.tag == "mob") else self.__boss_meeting) + \
                                       f"\n\n❤️ <b>Здоровье: {monster.health}</b>\n"\
                                       f"🔪 <b>Атака: {monster.min_damage}-{monster.max_damage}</b>\n"\
                                       f"🎯 <b>Крит. шанс: {monster.crit_chance}%</b>\n"\
                                       f"\n<b>Описание:</b> <i>{monster.description}</i>" , {
                "monster_name": monster.name,
                **self.random_member(),
            })
    
    def gladiators_introduce(self, members:List[BattleUnit], ui_data:Dict[str, str]) -> str:
        return tp.text_replacement(random.choice(self.__gladiators_introduce) + 
                                   "\n\n{{gladiators_ui}}" + 
                                   "━━━━━━━━━━━━━\n"+ \
                                   "<i>Делайте ваши ставки, господа!</i>", {
            "gladiator1_name" :members[0].entity.name,
            "gladiator1_icon" :members[0].utf8_icon,
            "gladiator2_name" :members[1].entity.name,
            "gladiator2_icon" :members[1].utf8_icon,
            "gladiators_ui":tp.text_replacement(self.gladiators_interface, {**ui_data})
        })
    
    def battle_escape(self, member:Union[User, Monster]) -> str:
        return tp.text_replacement(random.choice(self.__battle_escape), {
            "member" : self.get_user_link(member.tg_name, member.tg_id) if type(member) is User else f"<code>{member.name}</code>",
            "length": self.length_wrapper(member.length if type(member) is User else random.randint(1, 30)), 
            **self.random_member(),
        })
        
    def store_description(self, products:List[StoreItem], user:User) -> str:
        return tp.text_replacement(self.__store_description, {
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            "products": self.__generate_products_list(products),
            "money": self.money_wrapper(user.money, False),
            **self.random_member(),
        }, recursive_parse_args = True)
    
    def __generate_products_list(self, products:List[StoreItem]) -> str:
        products_str:str = ""
        index:int = 1
        for product in products:
            price_formatted:str = f"{self.price_wrapper(product.price, False)}"
            button_icon:str = random.choice(self.__buttons_types) if (product.warehouse_quantity > 0) \
                else random.choice(self.__buttons_types_disabled)

            if (product.is_discount_active):
                discount_price:int = round(product.price - (product.price * (product.discount_percent / 100)))
                price_formatted = f"{self.price_wrapper(discount_price)} <s>{price_formatted}</s>💰"
            icon:str = f"<b>({index})</b> {button_icon}{product.utf8_icon}"
            body:str = icon + f"{hcode(product.title)}<b>({product.warehouse_quantity}/{product.max_capacity})</b> - {price_formatted}"

            products_str += f"{body}\n"
            index+=1

        return products_str
    
    def product_description(self, product:StoreItem) -> str:
        price_formatted:str = f"{self.price_wrapper(product.price, False)}"
        if (product):
            discount_price:int = round(product.price - (product.price * (product.discount_percent / 100)))
            price_formatted = f"{self.price_wrapper(discount_price)} <s>{price_formatted}</s>💰"
        else:
            price_formatted = f"{price_formatted}💰"
        return tp.text_replacement(self.__product_description, {
            "title": product.title,
            "description": product.description,
            "price": f"{price_formatted}" if (product.warehouse_quantity > 0) else "<b>Нет в наличии!</b>",
            **self.random_member(),
        }, recursive_parse_args = True)
    
    def store_exit(self, user:User) -> str:
        return tp.text_replacement(random.choice(self.__store_exit), {
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            **self.random_member(),
        })
    
    def product_buying_thanks(self, user:User) -> str:
        return tp.text_replacement(random.choice(self.__product_buying_thanks), {
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            **self.random_member(),
        })
    
    def warehouse_update(self, discounts:List[StoreItem], out_of_stock_today:List[StoreItem]) -> str:
        discounts_description:str = ""
        out_of_stock_today_description:str = ""
        for i, discount in enumerate(discounts):
            discounts_description += f"<blockquote>{discount.utf8_icon} {discount.title} "\
                f"<b>-{discount.discount_percent}%</b>!</blockquote>\n"
            
        for i, out_of_stock_today_item in enumerate(out_of_stock_today):
            out_of_stock_today_description += f"<blockquote>{out_of_stock_today_item.utf8_icon} {out_of_stock_today_item.title} "\
                f"🚧</blockquote>\n"
            
        return tp.text_replacement(self.__warehouse_update, {
            "discounts_description": discounts_description,
            "out_of_stock_today":out_of_stock_today_description,
            **self.random_member(),
        }, recursive_parse_args = True)
    
    def answer_restricted(self, full_name: str, tg_id:int) -> str:
        return tp.text_replacement(self.__answer_restricted, {
            "user_link" : self.get_user_link(full_name, tg_id),
        })
    
    def get_sticker_set_link(self, sticker_set_name:str) -> str:
        return tp.text_replacement(self.__sticker_set_link, {"sticker_set_name" : sticker_set_name})

    def get_user_link(self, full_name: str, tg_id:int) -> str:
        return tp.text_replacement(self.__user_link_html, {
            "tg_id" : tg_id,
            "full_name" : full_name,
        })
    
    def not_enough_money(self, user:User) -> str:
        return tp.text_replacement(self.__not_enough_money, {
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
        })
    
    def dice_combination_name(self, combination:List[int]) -> str:
        list:List[str] = []
        
        if (tuple(sorted(combination)) in self.__dice_combinations):
            list = self.__dice_combinations[tuple(sorted(combination))]
        
        if (tuple(sorted(combination, reverse=True)) in self.__dice_combinations):
            list = self.__dice_combinations[tuple(sorted(combination, reverse=True))]

        return f"{random.choice(list)}!" if list else ""

    
    def dice_lose(self, user:User, combination:List[int], ) -> str:
        return tp.text_replacement(self.__dice_lose, {
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            "combination" : self.dice_combination_name(combination)
        })
    
    def dice_minor_win(self, user:User, combination:List[int], money:int) -> str:
        return tp.text_replacement(self.__dice_minor_win, {
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            "combination" : self.dice_combination_name(combination),
            "money" : self.money_wrapper(money), 
        })
    
    def dice_major_win(self, user:User, combination:List[int], money:int) -> str:
        return tp.text_replacement(self.__dice_major_win, {
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            "combination" : self.dice_combination_name(combination),
            "money" : self.money_wrapper(money), 
        })
    
    def trash_loto_minor_length_award(self, full_name:str, tg_id:int, length:int) -> str:
        return tp.text_replacement(self.__trash_loto_minor_length_award, {
            "user_link" : self.get_user_link(full_name, tg_id),
            "length" : self.length_wrapper(length, False), 
            **self.random_member(),
        })
    
    def trash_loto_minor_energy_award(self, full_name:str, tg_id:int, energy:int) -> str:
        return tp.text_replacement(self.__trash_loto_minor_energy_award, {
            "user_link" : self.get_user_link(full_name, tg_id),
            "energy" : hcode(f"⚡️{energy}"),
        })
    
    def trash_loto_consolation_money_award(self, full_name:str, tg_id:int, money:int) -> str:
        return tp.text_replacement(self.__trash_loto_consolation_money_award, {
            "user_link" : self.get_user_link(full_name, tg_id),
            "money" : self.money_wrapper(money, False), 
        })
    
    def trash_loto_minor_money_award(self, full_name:str, tg_id:int, money:int) -> str:
        return tp.text_replacement(self.__trash_loto_minor_money_award, {
            "user_link" : self.get_user_link(full_name, tg_id),
            "money" : self.money_wrapper(money, False), 
        })
    
    def trash_loto_major_length_award(self, full_name:str, tg_id:int, length:int) -> str:
        return tp.text_replacement(self.__trash_loto_major_length_award, {
            "user_link" : self.get_user_link(full_name, tg_id),
            "length" : self.length_wrapper(length, False), 
            **self.random_member(),
        })
    
    def trash_loto_major_energy_award(self, full_name:str, tg_id:int, energy:int) -> str:
        return tp.text_replacement(self.__trash_loto_major_energy_award, {
            "user_link" : self.get_user_link(full_name, tg_id),
            "energy" : hcode(f"⚡️{energy}"), 
        })
    
    def trash_loto_major_money_award(self, full_name:str, tg_id:int, money:int) -> str:
        return tp.text_replacement(self.__trash_loto_major_money_award, {
            "user_link" : self.get_user_link(full_name, tg_id),
            "money" : self.money_wrapper(money, False), 
        })
    
    def trash_loto_jackpot_money_award(self, full_name:str, tg_id:int, money:int, length:int, energy:int) -> str:
        return tp.text_replacement(self.__trash_loto_jackpot_money_award, {
            "user_link" : self.get_user_link(full_name, tg_id),
            "money" : self.money_wrapper(money, False),
            "length": self.length_wrapper(length, False),
            "energy" : hcode(f"⚡️{energy}") 
        })
    
    
    def trash_loto_lose(self, full_name:str, tg_id:int) -> str:
        return tp.text_replacement(self.__trash_loto_lose[random.randint(0, len(self.__trash_loto_lose) - 1)], {
            "user_link" : self.get_user_link(full_name, tg_id),
        })

    
    def first_meet(self, full_name:str, tg_id:int, length:int,  custom_title: Optional[str]) -> str:  
        return tp.text_replacement(self.__first_meet, {
            "user_link" : self.get_user_link(full_name, tg_id),
            "length" : self.length_wrapper(length, False), 
            "custom_title": f'А погоняло твое... Ага! {custom_title}' if type(custom_title) is str else '',
            **self.random_member(),
        }) 

    def user_information(self, user:User, place_in_top:int, time_to_pencil:str = "Готов", 
                         time_to_dice:str = "Готов", max_energy:int = 5, time_to_energy_restore:str="",
                         achievements:Optional[Tuple[int, int]] = None, shield_note:str = "") -> str:
        return tp.text_replacement(self.__user_information,
                                   {**self.random_member(),
                                    "user_link" : self.get_user_link(user.tg_name, user.tg_id),
                                    "money": user.money,
                                    "energy": f"{Utils.progress_bar(user.energy, max_energy)}",
                                    "time_to_energy_restore": time_to_energy_restore,
                                    "medal": self.get_medal_emoji(place_in_top),
                                    "user_stats": self.generate_user_stats(user, achievements),
                                    "place_in_top": place_in_top,
                                    "custom_title" : hcode(f'[{user.custom_title}]') if user.custom_title is not None else '',
                                    "length":self.length_wrapper(user.length, False),
                                    "time_to_pencil" : time_to_pencil,
                                    "time_to_dice" : time_to_dice,
                                    "shield_note": shield_note})
    
    def generate_user_stats(self, user:User, achievements:Optional[Tuple[int, int]] = None) -> str:
        stats_str:str = ""

        stats_str += f"🎰 Всего спинов\джекпотов: <b>{user.trash_loto_spins} \ {user.trash_loto_jackpots}</b>\n"
        stats_str += f"🍀 Выигрыш в треш-лото: <b>{self.money_wrapper(user.trash_loto_money_wins)} \ {self.length_wrapper(user.trash_loto_length_wins)}</b>\n"
        stats_str += f"🎲 Статистика игры в кости: <b>{user.dice_games} \ 🎯{user.dice_minor_wins + user.dice_major_wins}</b>\n"
        stats_str += f"🏟 Всадил/выиграл на арене: <b>{user.gladiators_bet} \ {user.gladiators_bet_win}</b>\n"
        stats_str += f"🏹 Уничтожил чудовищ: <b>{user.good_hunting_count}</b>\n"
        stats_str += f"🎣 Поймал рыбы: <b>{user.fish_caught_count}</b><code>({round(user.fish_caught_weight, 2)}kg.)</code>\n"

        if achievements and achievements[1]:
            stats_str += f"🏅 Достижения: <b>{achievements[0]} из {achievements[1]}</b>\n"

        return stats_str
    
    def user_inventory(self, user:User, page:int = 1) -> str:
        return tp.text_replacement(self.__inventory_info, {
            "items" : self.__generate_inventory_items_list(group_inventory_items(user.inventory), page) if user.inventory else "<b>В рюкзаке пусто!</b>",
            "user_link": self.get_user_link(user.tg_name, user.tg_id),
            **self.random_member(), 
        }, recursive_parse_args = True)
    
    def __generate_inventory_items_list(self, items:List[InventoryItem], page:int = 1) -> str:
        pages = inventory_page_bounds(len(items))
        total_pages = len(pages)
        page = max(1, min(page, total_pages))
        start, count = pages[page - 1]

        items_str:str = ""
        index:int = start + 1
        for item in items[start:start + count]:
            weight = (item.meta or {}).get("weight_kg") if item.meta else None
            weight_str = f" · {float(weight):.2f} кг" if weight else ""
            items_str += f"<b>({index})</b> {item.utf8_icon} {hcode(item.title)}{weight_str}<b> ({item.quantity}шт.)</b>\n"
            index+=1

        if total_pages > 1:
            items_str += f"\n<b>Страница {page}/{total_pages}</b>\n"

        return items_str
    
    def inventory_item_info(self, item:InventoryItem) -> str:
        description = item.description
        meta = item.meta or {}
        weight = meta.get("weight_kg")
        if weight:
            if meta.get("instance_ids") and item.quantity > 1:
                description = f"{description}\n⚖️ Общий вес: {float(weight):.2f} кг ({item.quantity} шт.)"
            else:
                description = f"{description}\n⚖️ Вес: {float(weight):.2f} кг"
        return tp.text_replacement(self.__inventory_item_info, {
            "title": item.title,
            "description": description,
            **self.random_member(),
        }, recursive_parse_args = True)
    
    def __shield_title(self, shield:Optional[BaseItem]) -> str:
        """Подпись щита в сообщениях: иконка и название предмета из каталога."""
        if (not shield):
            return hcode("щит")
        return f"{shield.utf8_icon or '🛡'} {hcode(shield.title)}"

    def shield_activated(self, user:User, shield:BaseItem, charges:int) -> str:
        return tp.text_replacement(self.__shield_activated, {
            "user_link": self.get_user_link(user.tg_name, user.tg_id),
            "shield_title": self.__shield_title(shield),
            "charges": charges,
        }, recursive_parse_args = True)

    def shield_already_active(self, user:User, shield:Optional[BaseItem]) -> str:
        return tp.text_replacement(self.__shield_already_active, {
            "user_link": self.get_user_link(user.tg_name, user.tg_id),
            "shield_title": self.__shield_title(shield),
        }, recursive_parse_args = True)

    def shield_absorbed(self, victim:User, shield:Optional[BaseItem], left:int) -> str:
        """Итог защиты за одно применение предмета: щит держит удар или лопается."""
        template:str = self.__shield_broken if (left <= 0) else self.__shield_absorbed
        return tp.text_replacement(template, {
            "victim_link": self.get_user_link(victim.tg_name, victim.tg_id),
            "shield_title": self.__shield_title(shield),
            "left": left,
        }, recursive_parse_args = True)

    def shield_profile_note(self, shield:Optional[BaseItem], charges:int) -> str:
        if (not shield or charges <= 0):
            return ""
        return tp.text_replacement(self.__shield_profile_note, {
            "shield_title": self.__shield_title(shield),
            "charges": charges,
        }, recursive_parse_args = True)

    def inventory_sell(self, sell_price:int) -> str:
        return tp.text_replacement(random.choice(self.__inventory_sell), {
            "money": self.money_wrapper(sell_price),
        })
    
    def bestiary_menu(self, user:User, sections:Dict[str, List[BestiaryEntry]]) -> str:
        lines:str = ""
        for kind, icon, title in BESTIARY_SECTIONS:
            entries = sections.get(kind) or []
            found = sum(1 for entry in entries if entry.discovered)
            lines += f"{icon} <b>{title}:</b> {found} из {len(entries)}\n"

        return tp.text_replacement(self.__bestiary_menu, {
            "sections": lines or self.__bestiary_empty,
            "user_link": self.get_user_link(user.tg_name, user.tg_id),
            **self.random_member(),
        }, recursive_parse_args = True)

    def bestiary_section(self, kind:str, entries:List[BestiaryEntry]) -> str:
        icon, title = next(((section_icon, section_title) for section_kind, section_icon, section_title
                            in BESTIARY_SECTIONS if section_kind == kind), ("📖", "Коллекции"))
        found = sum(1 for entry in entries if entry.discovered)

        lines:str = ""
        for entry in entries:
            if not entry.discovered:
                lines += "❓ <code>???</code>\n"
                continue

            times = f" <b>×{entry.times}</b>" if entry.times > 1 else ""
            record = f" · рекорд <b>{entry.record_value:.2f} кг</b>" if entry.record_value else ""
            lines += f"{entry.utf8_icon} <code>{entry.title}</code>{times}{record}\n"

        return tp.text_replacement(self.__bestiary_section, {
            "icon": icon,
            "title": title,
            "found": found,
            "total": len(entries),
            "entries": lines or self.__bestiary_empty,
            **self.random_member(),
        }, recursive_parse_args = True)
    
    def achievements_menu(self, user:User, states:List[AchievementState]) -> str:
        lines:str = ""
        for kind, icon, title in ACHIEVEMENT_SECTIONS:
            group = [state for state in states if state.definition.kind == kind]
            if not group: continue
            earned = sum(1 for state in group if state.granted)
            lines += f"{icon} <b>{title}:</b> {earned} из {len(group)}\n"

        return tp.text_replacement(self.__achievements_menu, {
            "earned": sum(1 for state in states if state.granted),
            "total": len(states),
            "sections": lines or self.__achievements_empty,
            "user_link": self.get_user_link(user.tg_name, user.tg_id),
            **self.random_member(),
        }, recursive_parse_args = True)

    def achievements_section(self, kind:str, states:List[AchievementState]) -> str:
        icon, title = next(((section_icon, section_title) for section_kind, section_icon, section_title
                            in ACHIEVEMENT_SECTIONS if section_kind == kind), ("🏅", "Достижения"))
        group = [state for state in states if state.definition.kind == kind]

        lines:str = ""
        for state in group:
            definition = state.definition
            if state.granted:
                mark = "✔"
            elif Metric.is_instant(definition.metric):
                mark = f"<i>({self.__achievement_instant})</i>"
            else:
                mark = f"<i>({self.achievement_progress(state)})</i>"
            lines += (f"{definition.icon} <b>{definition.title}</b> {mark}\n"
                      f"<i>{definition.hint}</i>\n")

        return tp.text_replacement(self.__achievements_section, {
            "icon": icon,
            "title": title,
            "earned": sum(1 for state in group if state.granted),
            "total": len(group),
            "entries": lines or self.__achievements_empty,
            **self.random_member(),
        }, recursive_parse_args = True)

    def achievements_unlocked(self, user:User, unlocked:List[AchievementDef]) -> str:
        lines = "\n".join(f"{a.icon} <b>{a.title}</b>" for a in unlocked)

        money:int = sum(a.reward.money for a in unlocked)
        energy:int = sum(a.reward.energy for a in unlocked)
        length:int = sum(a.reward.length for a in unlocked)
        parts:List[str] = []
        if money: parts.append(self.money_wrapper(money))
        if length: parts.append(self.length_wrapper(length))
        if energy: parts.append(hbold(f"+{energy}⚡"))

        return tp.text_replacement(self.__achievement_unlock, {
            "user_link": self.get_user_link(user.tg_name, user.tg_id),
            "header": "новое достижение" if len(unlocked) == 1 else "новые достижения",
            "achievements": lines,
            "reward": ", ".join(parts) or "только слава",
        })

    @staticmethod
    def achievement_unit(metric:str) -> str:
        """Как подписывать число метрики: проценты и килограммы не выглядят счётчиками."""
        if metric.endswith(".pct"): return "%"
        if metric in (Metric.FISH_WEIGHT, Metric.FISH_RECORD_WEIGHT): return " кг"
        return ""

    @staticmethod
    def __trim_number(value:float) -> str:
        return str(int(value)) if abs(value - int(value)) < 0.01 else f"{value:.1f}"

    def achievement_progress(self, state:AchievementState) -> str:
        unit = self.achievement_unit(state.definition.metric)
        return (f"{self.__trim_number(state.value)}{unit} из "
                f"{self.__trim_number(state.definition.threshold)}{unit}")

    def day_salary(self, money:int) -> str:
        return tp.text_replacement(self.__day_salary, {"money" : self.money_wrapper(money)})
    
    def tech_work_compensation(self, money:int) -> str:
        return tp.text_replacement(self.__tech_work_compensation, {"money" : self.money_wrapper(money)})
    
    def draw(self, user:User, length_change:int) -> str:
        return tp.text_replacement(self.__draw_list[random.randint(0, len(self.__draw_list) - 1)], {
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            **self.random_member(), 
            "length":self.length_wrapper(length_change), 
        })
    
    def weekly_winners(self, users:List[User], rewards:List[int]) -> str:
        return tp.text_replacement(self.__weekly_winners[random.randint(0, len(self.__weekly_winners) - 1)],{
            "winners" : self.__generate_leaderboard(users, rewards),
            **self.random_member(),
        })

    def newspaper(self, number:int, date_str:str,
                  fish_winner:Optional[User] = None, fish_name:Optional[str] = None,
                  fish_weight:Optional[float] = None, total_fish_weight:float = 0.0,
                  fish_reward:int = 0,
                  monster_killer:Optional[User] = None, total_monster_kills:int = 0,
                  monster_name:Optional[str] = None, monster_reward:int = 0,
                  spender:Optional[User] = None, spent:int = 0, total_spent:int = 0,
                  humor_blocks:Optional[List[dict]] = None) -> str:
        """Собирает полный текст выпуска еженедельной газеты «Чумные вести»."""
        parts:List[str] = []

        parts.append(tp.text_replacement(
            self.__newspaper_header[random.randint(0, len(self.__newspaper_header) - 1)], {
                "number": number,
                "date": date_str,
            }))

        if fish_winner is not None:
            parts.append(tp.text_replacement(
                self.__newspaper_fish[random.randint(0, len(self.__newspaper_fish) - 1)], {
                    "user_link": self.get_user_link(fish_winner.tg_name, fish_winner.tg_id),
                    "fish_name": fish_name or "Рыба",
                    "weight": f"{float(fish_weight or 0):.2f}",
                    "total_weight": f"{float(total_fish_weight or 0):.2f}",
                    "reward": self.money_wrapper(fish_reward, False),
                }))
        else:
            parts.append(self.__newspaper_no_fish[random.randint(0, len(self.__newspaper_no_fish) - 1)])

        if monster_killer is not None and total_monster_kills > 0:
            parts.append(tp.text_replacement(
                self.__newspaper_monsters[random.randint(0, len(self.__newspaper_monsters) - 1)], {
                    "monster_name": monster_name or "Монстр",
                    "kills": total_monster_kills,
                    "user_link": self.get_user_link(monster_killer.tg_name, monster_killer.tg_id),
                    "reward": self.money_wrapper(monster_reward, False),
                }))
        else:
            parts.append(tp.text_replacement(
                self.__newspaper_no_monsters[random.randint(0, len(self.__newspaper_no_monsters) - 1)], {
                    "monster_name": monster_name or "Монстр",
                }))

        if spender is not None and spent > 0:
            parts.append(tp.text_replacement(
                self.__newspaper_spender[random.randint(0, len(self.__newspaper_spender) - 1)], {
                    "user_link": self.get_user_link(spender.tg_name, spender.tg_id),
                    "spent": self.money_wrapper(spent, False),
                    "total_spent": self.money_wrapper(total_spent, False),
                }))
        else:
            parts.append(self.__newspaper_no_spender[random.randint(0, len(self.__newspaper_no_spender) - 1)])

        humor_parts:List[str] = []
        for block in (humor_blocks or []):
            ###Один автор на блок: иначе склонение в заголовке разойдётся со склонением в тексте
            member:Dict[str, str] = self.random_member()
            humor_parts.append(
                f"<blockquote>{self.flavor_text(block.get('title', ''), member)}</blockquote>\n"
                f"{self.flavor_text(block.get('text', ''), member)}"
            )

        full = "\n\n".join(parts + humor_parts)
        if visible_text_length(full) <= TELEGRAM_CAPTION_LIMIT:
            return full

        # Не влезаем в лимит подписи — оставляем только первый юмор-блок (анекдот обязателен)
        return "\n\n".join(parts + humor_parts[:1])
    
    def __generate_leaderboard(self, users:List[User], rewards:List[int] = [], use_link:bool = True) -> str:
        winners:str = ""
        for index, user in enumerate(users):
            winners += f"{self.get_medal_emoji(index+1, True)}"\
            f" {self.length_wrapper(user.length, False)} - "\
            f" {self.get_user_link(user.tg_name, user.tg_id) if use_link else hbold(user.tg_name)}"\
            f"{f' [{user.custom_title}] ' if type(user.custom_title) is str else ''}"\
            f" ({self.money_wrapper(user.money, False)})"\
            f" { f'{self.money_wrapper(rewards[index])}' if (len(rewards) > index) else ''}\n"
        return winners
    
    def leaderboard(self, users:List[User]) -> str:
        return tp.text_replacement(self.__leaderboard if users else self.__leaderboard_empty,{
            "leaderboard" : self.__generate_leaderboard(users, use_link=False),
            **self.random_member(),
        })

    def __generate_value_leaderboard(self, entries:List[Tuple[User, Union[int, float]]],
                                     value_fmt) -> str:
        rows:str = ""
        for index, (user, value) in enumerate(entries):
            rows += f"{self.get_medal_emoji(index+1)} {value_fmt(value)} - "\
            f" {hbold(user.tg_name)}"\
            f"{f' [{user.custom_title}] ' if type(user.custom_title) is str else ''}\n"
        return rows

    def leaderboard_monsters(self, entries:List[Tuple[User, int]], period:str) -> str:
        if not entries:
            return tp.text_replacement(self.__leaderboard_monsters_empty, {"period": period})
        return tp.text_replacement(self.__leaderboard_monsters, {
            "period": period,
            "rows": self.__generate_value_leaderboard(entries, lambda v: hcode(f"{v} ⚔️")),
        })

    def leaderboard_fish(self, entries:List[Tuple[User, float]], period:str) -> str:
        if not entries:
            return tp.text_replacement(self.__leaderboard_fish_empty, {"period": period})
        return tp.text_replacement(self.__leaderboard_fish, {
            "period": period,
            "rows": self.__generate_value_leaderboard(entries, lambda v: hcode(f"{round(float(v), 2)} кг")),
        })
    
    def __generate_winners_logs(self, logs:List[WinnersLog], users:List[User]) -> str:
        winners:str = ""
        for index, log in enumerate(logs):
            user:List[User] = [user for user in users if user.id == log.user_id]

            winners += f"{hcode(Utils.format_datetime(log.win_date))}"\
            f" {self.__winner_log_event_by_index(log.event_type)} "\
            f" {self.get_user_link(user[0].tg_name, user[0].tg_id)} - "\
            f" {self.money_wrapper(log.money) if log.money > 0 else self.length_wrapper(log.length)}\n"\
           
        return winners
    
    def __winner_log_event_by_index(self, index:int) -> str:
        if (index == 0):
            return "🎰💎 Джекпот"
        elif (index == 1):
            return "🎰☘️ средняя"
        elif (index == 2):
            return "🎰🍀 большая"
        elif (index == 3):
            return "🎰🌱 мини"
        elif (index == 4):
            return "🎲🍀 мини"
        elif (index == 5):
            return "🎲💎 большая"
        else:
            return ""
    
    def winners_logs(self, logs:List[WinnersLog], users:List[User]) -> str:
        return tp.text_replacement(self.__winners_log,{
            "logs" : self.__generate_winners_logs(logs, users),
        })
    
    def sticker_set_create_success(self, sticker_set_name:str) -> str:
        return tp.text_replacement(self.__sticker_set_create_success, {
            "sticker_set_name":sticker_set_name
        })
    
    def sticker_add_to_set_success(self, sticker_set_name:str) -> str:
        return tp.text_replacement(self.__sticker_add_to_set_success, {
            "sticker_set_name":sticker_set_name
        })

    def length_change(self, tg_name:str, length_change:int) -> str:
        params: Dict = {**self.random_member(), 
                        "length":self.length_wrapper(length_change), 
                        "tg_name": hbold(tg_name)}
        
        if (length_change > 0):
            return tp.text_replacement(f"⚠️ {self.__positive_length_change[random.randint(0, len(self.__positive_length_change) - 1)]}",
                                       params)
        else:
            return tp.text_replacement(
                f"⚠️ {self.__negative_length_change[random.randint(0, len(self.__negative_length_change) - 1)]}",
                                       params)
        
    def user_wrapper(self, user:User, show_length:bool = True) -> str:
        return tp.text_replacement("{{user_link}} {{custom_title}}" + " - {{length}}" if (show_length) else "", {
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            "custom_title" : hcode(f'[{user.custom_title}]') if user.custom_title is not None else '',
            "length":self.length_wrapper(user.length, False)
        })
    
    def random_member(self) -> Dict[str, str]:
        member:List[str] = random.choice(self.member_names)
        return {
            "pencil":member[0],
            "pencil_gen":member[1],
            "pencil_dat":member[2],
            "pencil_accu":member[3],
            "pencil_inst":member[4],
            "pencil_prep":member[5]
        }

    def flavor_text(self, text:Optional[str], member:Optional[Dict[str, str]] = None) -> str:
        return tp.text_replacement(text or "", member or self.random_member(), ignore_missing_keys=True)
    
    def get_part_cases(self, parts:List[BodyParts], prefix:str = "") -> Dict[str, str]:
        parts_str:dict[BodyParts, dict[str, str]] = {
            BodyParts.HEAD: {
                f"{prefix}part": "кабина",
                f"{prefix}part_gen": "кабины",
                f"{prefix}part_dat": "кабине",
                f"{prefix}part_accu": "кабину",
                f"{prefix}part_inst": "кабиной",
                f"{prefix}part_prep": "о кабине",
                f"{prefix}part_prep_ob": "об кабину",
            },
            BodyParts.CHEST: {
                f"{prefix}part": "туз",
                f"{prefix}part_gen": "туза",
                f"{prefix}part_dat": "тузу",
                f"{prefix}part_accu": "туз",
                f"{prefix}part_inst": "тузом",
                f"{prefix}part_prep": "о тузе",
                f"{prefix}part_prep_ob": "о тузе",
            },
            BodyParts.KNEES: {
                f"{prefix}part": "костыли",
                f"{prefix}part_gen": "костылей",
                f"{prefix}part_dat": "костылям",
                f"{prefix}part_accu": "костыли",
                f"{prefix}part_inst": "костылями",
                f"{prefix}part_prep": "о костылях",
                f"{prefix}part_prep_ob": "о костылях",
            },
        }

        return parts_str[parts[0]] if (parts) else random.choice(list(parts_str.values()))
    
    def timer_message(self, user:User, time_left:str) -> str:
        return tp.text_replacement(self.__timer_message, {
            "time_left" : time_left,
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            })
    
    def hunt_timer_message(self, user:User, time_left:str) -> str:
        return tp.text_replacement(self.__hunt_timer_message, {
            "time_left" : time_left,
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            })
    
    def energy_drain(self, user:User) -> str:
        return tp.text_replacement(self.__energy_drain, {
            "user_link" : self.get_user_link(user.tg_name, user.tg_id),
            })
    
    def energy_full_notification(self, full_name:str, tg_id:int) -> str:
        return tp.text_replacement(self.__energy_full_notification, {
            "user_link" : self.get_user_link(full_name, tg_id),
            })
    
    def dice_ready_notification(self, full_name:str, tg_id:int) -> str:
        return tp.text_replacement(self.__dice_ready_notification, {
            "user_link" : self.get_user_link(full_name, tg_id),
            })
    
    def arena_ready_notification(self, full_name:str, tg_id:int) -> str:
        return tp.text_replacement(self.__arena_ready_notification, {
            "user_link" : self.get_user_link(full_name, tg_id),
            })
    
    def pencil_ready_notification(self, full_name:str, tg_id:int) -> str:
        return tp.text_replacement(self.__pencil_ready_notification, {
            "user_link" : self.get_user_link(full_name, tg_id),
            })
    
    def raid_ready_notification(self, full_name:str, tg_id:int) -> str:
        return tp.text_replacement(self.__raid_ready_notification, {
            "user_link" : self.get_user_link(full_name, tg_id),
            })
    
    def notification_settings(self) -> str:
        return self.__notification_settings
    
    def length_wrapper(self, length:int, plus_visible:bool = True) -> str:
        return hcode(f'{"+" if (length > 0 and plus_visible) else ""}{length}см')

    def spoiled_note(self, spoiled:int) -> str:
        if spoiled == 1:
            return "1 шт. оказалась просрочена"
        return f"{spoiled} шт. оказались просрочены"
    
    def money_wrapper(self, money:int, plus_visible:bool = True) -> str:
        return hbold(f'{"+" if (money > 0 and plus_visible) else ""}{money}💰')
    
    def price_wrapper(self, money:int, bold:bool = True) -> str:
        return hbold(f'{money - 1},99') if (bold) else f"{money - 1},99"
    
    def get_medal_emoji(self, place_in_top:int, only_tops:bool = False):
        if (place_in_top == 1):
            return "🥇"
        elif (place_in_top == 2):
            return "🥈"
        elif (place_in_top == 3):
            return "🥉"
        else:
            return "" if only_tops else "🏅"
        
    ###------------------------------------------------------------
    ###Методы битвы
    ###------------------------------------------------------------

    def battle_end_draft(self, deads:List[BattleUnit]) -> str:
        return "⚰️⚰️ Бой кровавый, и победителя в нем нет, лежат все без дыхания..."
    
    def battle_turn_log(self, active:BattleUnit, opponent:BattleUnit,
                        active_status:Optional[AttackResult], 
                        opponent_status:Optional[AttackResult],
                        mode:BattleMode = BattleMode.HUNT):
        full_log:str = ""
        status_icon:str = "🩸" if (active_status and active_status.status == AttackStatus.DAMAGED) else \
                          "🛡" if (active_status and active_status.status == AttackStatus.DEFENDED) else "⏳"

        opponent_damage_str:str = ""
        active_damage_str:str = ""

        if (active_status):
            opponent_damage_str = f"Получено: <code>{(f'🎯{active_status.damage}!') if (active_status.attack_dice == 20) else (f'💥{active_status.damage}') }</code>" if active_status.damage else ""

        if (opponent_status):
            active_damage_str = f"Нанесено: <code>{(f'🎯{opponent_status.damage}!') if (opponent_status.attack_dice == 20) else (f'💥{opponent_status.damage}') }</code>" if opponent_status.damage else ""

        action_protect:str = tp.text_replacement(random.choice(self.battle_protect_description), 
                                                {**self.get_part_cases(active.protected_parts),
                                                 **self.random_member()}) 
            
        action_attack:str = tp.text_replacement(random.choice(self.battle_attack_description), {
                        **self.get_part_cases(active.attack_target),
                        **self.random_member()
                    })
        
        action_damaged:str = tp.text_replacement(random.choice(self.battle_attacked_description), {
                        **self.get_part_cases(opponent.attack_target),
                        **self.random_member()
                    })
        
        action_none_attacked:str = tp.text_replacement(random.choice(self.battle_none_status_description), {
            **self.random_member()
        })

        if (active_status and active_status.status in [AttackStatus.NONE, AttackStatus.DEFENDED]):
            full_log += f"{active.short_battle_name} {action_none_attacked if (active_status.status == AttackStatus.NONE) else action_protect}"    

        if (active_status and active_status.status == AttackStatus.DAMAGED):
            full_log += f"{active.short_battle_name} {action_damaged}"    
        
        full_log += f'{active.short_battle_name if (not full_log) else ", затем"} {action_attack}'\
              if (opponent_status and opponent_status.status == AttackStatus.DAMAGED) else ''

        if (mode == BattleMode.HUNT):
            full_log += f"\n[{active_damage_str}{' | ' if (active_damage_str and opponent_damage_str) else ''}{opponent_damage_str}]" \
                if (active_damage_str or opponent_damage_str) else ''

        return tp.text_replacement(status_icon + full_log, {**self.random_member()})

    def battle_dice_turn_log(self, active:BattleUnit, opponent:BattleUnit,
                            active_status:Optional[AttackResult], 
                            opponent_status:Optional[AttackResult],
                            mode:BattleMode = BattleMode.HUNT):

        full_log:str = ""

        if (opponent_status and opponent_status.status == AttackStatus.DAMAGED):
            if (opponent_status.defense_dice > 0 and opponent_status.defense_dice <= opponent_status.attack_dice):
                full_log += "\n" + opponent.short_battle_name + f" защищается (🎲{opponent_status.defense_dice}), " + \
                                                        f"но {active.short_battle_name} пробивает (🎲{opponent_status.attack_dice})"

        if (opponent_status and opponent_status.status == AttackStatus.DEFENDED and opponent_status.defense_dice > 0):
            full_log += "\n" + opponent.short_battle_name + f" защищается (🎲{opponent_status.defense_dice}), и " + \
                                                    f"{active.short_battle_name} не может пробить (🎲{opponent_status.attack_dice})\n"

        if (active_status and active_status.status == AttackStatus.DAMAGED):
            if (active_status.defense_dice > 0 and active_status.defense_dice <= active_status.attack_dice):
                full_log += "\n" + active.short_battle_name + f" защищается (🎲{active_status.defense_dice}), " + \
                                                       f"но {opponent.short_battle_name} пробивает (🎲{active_status.attack_dice})"

        if (active_status and active_status.status == AttackStatus.DEFENDED and active_status.defense_dice > 0):
            full_log += "\n" + active.short_battle_name + f"Защищается (🎲{active_status.defense_dice}), и " + \
                                                    f"{opponent.short_battle_name} не может пробить (🎲{active_status.attack_dice})\n"

        if (full_log):
            full_log = "\n━━━━━━━━━━━━━" + full_log
        
        return full_log
    
    def hunt_loot(self, inventory:Optional[Tuple[List[BaseItem], int]], bonus:int) -> str:
        if (not inventory): return ""
        money:str = f" {'А так же монеты' if inventory[0] else 'Собрали с трупа горсть монет'} {self.money_wrapper(inventory[1] + bonus)}" if (inventory[1]) else ""

        item:str = ""
        if (inventory[0]):
            item = tp.text_replacement(random.choice(self.__hunt_loot), {
            "item_name": inventory[0][0].title,
            "item_icon": inventory[0][0].utf8_icon,
            **self.random_member()
        }, recursive_parse_args = True)

        return item + money


    def battle_end(self, dead:BattleUnit, winner:BattleUnit, mode:BattleMode, damage:AttackResult) -> str:
        icon_hunt:str = "☠️" if (mode == BattleMode.HUNT and type(dead.entity) is User) else "🎯"
        icon_gladiators:str = "💰" if (dead.bet_money == 0) else "🚽"

        icon:str = icon_hunt if (mode == BattleMode.HUNT) else icon_gladiators
        return tp.text_replacement(icon + " {{player1}} {{dead}}, получив {{opponent_hit}}, {{winner}} празднует победу!", {
            "player1": dead.short_battle_name,
            "winner" : winner.short_battle_name,
            "dead": tp.text_replacement(random.choice(self.battle_dead_description), {
                **self.random_member(),
                **self.get_part_cases(dead.protected_parts),
            }),
            "opponent_hit" : f"<code>[{(f'🎯{damage.damage}!') if (damage.attack_dice == 20) else (f'💥{damage.damage}') }]</code>",
        })

    ###------------------------------------------------------------
    ###Рейд
    ###------------------------------------------------------------

    __raid_next:str = "👹 Следующий рейд через {{time}} — заходи к этому времени!"

    __raid_cooldown:str = "⏳ Босс ещё не остыл от твоего удара. Следующая атака через {{time}}."

    __raid_damage:str = "<blockquote>{{utf8_icon}} <b>{{monster_name}}</b></blockquote>\n"\
                        "{{user_link}} снёс <b>{{damage}} HP</b> за эту попытку.\n"\
                        "У рейда еще <b>{{current_hp}}/{{max_hp}} HP</b>"

    __raid_spawn:str = "<blockquote>{{utf8_icon}} <b>{{monster_name}}</b></blockquote>\n"\
                           "<i>{{monster_desc}}</i>\n\n"\
                           "<b>{{max_hp}} HP</b> и <b>{{hours}}</b>, чтобы завалить эту дрянь. Объединимся! \n"\
                           "<code>Каждый участник рейда получит награду!</code>"

    __raid_heal:str = "<blockquote>{{utf8_icon}} <b>{{monster_name}} не сдается!</b></blockquote>\n"\
                      "Восстановлено <b>{{healed}} HP</b>.\n"\
                      "Сейчас на нём <b>{{current_hp}}/{{max_hp}} HP</b>, до конца рейда {{time}}"

    __raid_kill:str = "<blockquote>{{utf8_icon}} <b>{{monster_name}} завершен!</b></blockquote>\n"\
                      "<b>Рейд закрыт:</b> добили сообща {{participants}}.\n"\
                      "💎 <b>Награды:</b>\n {{prizes}}\n"\
                      "<code>Все участвовавшие суетологи могут депать награбленное!</code>"

    __raid_expire:str = "<blockquote>{{utf8_icon}} <b>{{monster_name}} не пройден</b></blockquote>\n"\
                        "Рейд завершён: сняли {{total_damage}}/{{max_hp}} HP при участии {{participants}}.\n"\
                        "<i>Наград в этот раз не будет, расходимся</i>"

    __raid_reward:str = "<blockquote>👹 <b>РЕЙДОВАЯ НАГРАДА</b></blockquote>\n"\
                        "{{user_link}}, рейд завершен — забирай свою долю: {{money}}{{item}}\n"\
                        "<i>Спасибо, что портил ему здоровье!</i>"

    @staticmethod
    def hhmm(seconds:int) -> str:
        """Секунды в ЧЧ:ММ — так же, как кулдауны арены и кубиков."""
        seconds = max(0, int(seconds))
        return f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}"

    @staticmethod
    def __raid_hp(value:int) -> str:
        """Рейдовое здоровье пятизначное, без разделителя оно сливается в кашу."""
        return f"{int(value):,}".replace(",", " ")

    @staticmethod
    def __plural(value:int, one:str, few:str, many:str) -> str:
        """Число вместе с нужной формой существительного: 1 игрок, 2 игрока, 5 игроков."""
        value = abs(int(value))
        tail = value % 100
        if 11 <= tail <= 14:
            return f"{value} {many}"
        last = tail % 10
        if last == 1:
            return f"{value} {one}"
        if 2 <= last <= 4:
            return f"{value} {few}"
        return f"{value} {many}"

    def __players(self, value:int) -> str:
        return self.__plural(value, "игрок", "игрока", "игроков")

    def __hours(self, value:int) -> str:
        return self.__plural(value, "час", "часа", "часов")

    def __days(self, value:int) -> str:
        return self.__plural(value, "день", "дня", "дней")

    def __minutes(self, value:int) -> str:
        """Винительный падеж: срок стоит после «через» — 1 минуту, 2 минуты, 5 минут."""
        return self.__plural(value, "минуту", "минуты", "минут") if value else "минуту"

    def __time_left(self, seconds:int) -> str:
        """Срок крупными частями: «2 дня 5 часов», «18 часов», «40 минут»."""
        seconds = max(0, int(seconds))
        days, hours, minutes = seconds // 86400, (seconds % 86400) // 3600, (seconds % 3600) // 60
        if days:
            return " ".join(part for part in (self.__days(days),
                                              self.__hours(hours) if hours else "") if part)
        if hours:
            return self.__hours(hours)
        return self.__minutes(minutes)

    def raid_inactive(self, seconds:int) -> str:
        """Тост на кнопке хаба: заходить в мини-апп ради «рейда нет» бессмысленно,
        поэтому вместо констатации говорим, когда босс вернётся."""
        return tp.text_replacement(self.__raid_next, {"time": self.__time_left(seconds)})

    def raid_cooldown(self, seconds:int) -> str:
        return tp.text_replacement(self.__raid_cooldown, {"time": self.hhmm(seconds)})

    def raid_damage(self, user:User, attempt:RaidAttempt,
                    monster_name:str, utf8_icon:str) -> str:
        """Отчёт об уроне попытки: рейд общий, поэтому вклад игрока виден всему чату."""
        return tp.text_replacement(self.__raid_damage, {
            "monster_name": monster_name,
            "utf8_icon": utf8_icon or "👹",
            "user_link": self.get_user_link(user.tg_name, user.tg_id),
            "damage": self.__raid_hp(attempt.credited),
            "current_hp": self.__raid_hp(attempt.remaining_hp),
            "max_hp": self.__raid_hp(attempt.max_hp),
        })

    def raid_spawn(self, monster_name:str, monster_desc:str, utf8_icon:str,
                   max_hp:int, hours:int, cooldown_hours:int) -> str:
        return tp.text_replacement(self.__raid_spawn, {
            "monster_name": monster_name,
            "monster_desc": self.flavor_text(monster_desc),
            "utf8_icon": utf8_icon or "👹",
            "max_hp": self.__raid_hp(max_hp),
            "hours": self.__hours(hours),
            "cooldown": self.__hours(cooldown_hours),
        })

    def raid_heal(self, monster_name:str, utf8_icon:str, healed:int,
                  current_hp:int, max_hp:int, seconds_left:int) -> str:
        return tp.text_replacement(self.__raid_heal, {
            "monster_name": monster_name,
            "utf8_icon": utf8_icon or "👹",
            "healed": self.__raid_hp(healed),
            "current_hp": self.__raid_hp(current_hp),
            "max_hp": self.__raid_hp(max_hp),
            "time": self.hhmm(seconds_left),
        })

    def raid_kill(self, monster_name:str, utf8_icon:str, participants:int,
                  prizes:str, leaderboard:List[Dict]) -> List[str]:
        text = tp.text_replacement(self.__raid_kill, {
            "monster_name": html.escape(monster_name),
            "utf8_icon": html.escape(utf8_icon or "👹"),
            "participants": self.__players(participants),
            "prizes": html.escape(prizes),
        })
        heading = "<b>Участники:</b>"
        text += f"\n\n{heading}"
        if not leaderboard:
            return [f"{text}\nУчастников не было."]

        messages = []
        for rank, participant in enumerate(leaderboard, 1):
            name = self.get_user_link(html.escape(participant["user_name"]), participant["user_tg_id"])
            damage = self.__raid_hp(participant["damage"])
            line = f"{rank}. {name} — <b>{damage} HP</b>"
            if (participant.get("payout")):
                line += f" → {html.escape(participant['payout'])}"
            if len(f"{text}\n{line}".encode("utf-16-le")) // 2 > 4096:
                messages.append(text)
                text = heading
            text += f"\n{line}"
        messages.append(text)
        return messages

    def raid_expire(self, monster_name:str, utf8_icon:str,
                    total_damage:int, max_hp:int, participants:int) -> str:
        return tp.text_replacement(self.__raid_expire, {
            "monster_name": monster_name,
            "utf8_icon": utf8_icon or "👹",
            "total_damage": self.__raid_hp(total_damage),
            "max_hp": self.__raid_hp(max_hp),
            ###Родительный падеж: «при участии 1 игрока», но «при участии 5 игроков»
            "participants": self.__plural(participants, "игрока", "игроков", "игроков"),
        })

    def raid_reward(self, user:User, payout:RaidPayout) -> str:
        item:str = ""
        if (payout.item_title):
            item = f" и предмет <code>{payout.item_icon} {payout.item_title}</code>"

        return tp.text_replacement(self.__raid_reward, {
            "user_link": self.get_user_link(user.tg_name, user.tg_id),
            "money": self.money_wrapper(payout.money),
            "item": item,
        })
    