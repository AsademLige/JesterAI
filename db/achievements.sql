-- Система достижений.
-- Источник истины — src/features/achievement/data/catalog.py: он выгружается в
-- achievements при старте бота и API (AchievementManager.sync_catalog).
-- Зеркальная таблица нужна, чтобы список был виден в админке и в самой базе;
-- правки порогов прямо в ней перетираются каталогом при следующем старте.

CREATE TABLE IF NOT EXISTS achievements (
    id          SERIAL PRIMARY KEY,
    code        TEXT UNIQUE NOT NULL,
    kind        TEXT NOT NULL,
    icon        TEXT,
    title       TEXT NOT NULL,
    hint        TEXT,
    metric      TEXT NOT NULL,
    op          TEXT NOT NULL DEFAULT 'ge',
    threshold   NUMERIC NOT NULL,
    reward      JSONB,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMP NOT NULL DEFAULT now(),
    updated_at  TIMESTAMP NOT NULL DEFAULT now()
);

-- Строки заводятся только за полученные достижения, поэтому уникальность
-- (user_id, code) — это и защита от двойной выдачи, когда один и тот же игрок
-- играет через бота и через API одновременно.
-- code без внешнего ключа: переименование или удаление ачивки в каталоге
-- не должно лишать игрока уже заработанной истории.
CREATE TABLE IF NOT EXISTS user_achievements (
    id          SERIAL PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    code        TEXT NOT NULL,
    value       NUMERIC,
    granted_at  TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT uq_user_achievement UNIQUE (user_id, code)
);

CREATE INDEX IF NOT EXISTS ix_user_achievements_user_id ON user_achievements(user_id);
