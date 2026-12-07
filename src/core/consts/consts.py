import os

class Consts():
    CUR_DIR = f"{os.path.abspath(os.curdir)}/"
    MEDIA_DIR = f"{CUR_DIR}media"
    IMAGES_DIR = f"{CUR_DIR}assets/images"
    LOGS_DIR = f"{CUR_DIR}.logs"

    # Выключает менеджмент достижений целиком: проверки, награды и уведомления.
    ACHIEVEMENTS_ENABLED = os.getenv("ACHIEVEMENTS_ENABLED", "1") == "1"