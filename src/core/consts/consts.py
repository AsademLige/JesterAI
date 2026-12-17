import os

class Consts():
    CUR_DIR = f"{os.path.abspath(os.curdir)}/"
    MEDIA_DIR = f"{CUR_DIR}media"
    IMAGES_DIR = f"{CUR_DIR}assets/images"
    LOGS_DIR = f"{CUR_DIR}.logs"

    # Выключает менеджмент достижений целиком: проверки, награды и уведомления.
    ACHIEVEMENTS_ENABLED = os.getenv("ACHIEVEMENTS_ENABLED", "1") == "1"

    # Шанс просрочки положительного предмета (длина/энергия): эффект единицы
    # инвертируется. Бросок независим для каждой штуки в применяемой пачке.
    # 0 полностью отключает механику.
    ITEM_SPOILAGE_CHANCE = float(os.getenv("ITEM_SPOILAGE_CHANCE", "0.25"))

    # Выключает авто-списание котлов на таймерах: кнопка «Кубики» и сообщение
    # /pencil снова просто показывают кулдаун, предмет надо применять из инвентаря.
    TIMER_RESET_ITEMS_ENABLED = os.getenv("TIMER_RESET_ITEMS_ENABLED", "1") == "1"

    # Временно выключает кэш репозиториев (пользователи, настройки чата, магазин,
    # размеры достижений): каждое чтение идёт в базу. Бот и API держат по своему
    # кэшу на сутки и не знают о записях друг друга, из-за чего энергия в /me
    # и в мини-играх разъезжалась. Включение — REPOSITORY_CACHE_ENABLED=1 в .env.
    REPOSITORY_CACHE_ENABLED = os.getenv("REPOSITORY_CACHE_ENABLED", "0") == "1"

    # Готовые пачки на экране количества в спавнере предметов админ-панели.
    ADMIN_SPAWN_QUANTITIES = [1, 2, 3, 5, 10, 25, 50, 100]
    # Выключает вскрытие сундуков: кнопка остаётся, но сундук с ключом не тратятся
    # и награда не выдаётся. Пулы лута и горсть монет заданы в action предмета в базе.
    CHESTS_ENABLED = os.getenv("CHESTS_ENABLED", "1") == "1"
