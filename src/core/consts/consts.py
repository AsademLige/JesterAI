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