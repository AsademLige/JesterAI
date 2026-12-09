-- Уведомления и таймеры энергии.
--
-- energy_timers              — срок следующего восстановления энергии per user.
--                                Живёт в базе, а не в памяти процесса: рестарт API
--                                больше не сбрасывает прогресс восстановления.
-- queued_notifications       — очередь отложенных уведомлений (кулдауны готовы,
--                                энергия полная). Пишется из обоих процессов,
--                                разбирает её только бот. source_ts хранит момент
--                                старта кулдауна: если поле пользователя изменилось,
--                                уведомление устарело и молча выбрасывается.
-- user_notification_settings — личные переключатели уведомлений (пункт
--                                «Настройки» в /me). Строка создаётся лениво,
--                                отсутствие строки означает «всё включено».
--
-- Плюс приведение last_length_check / last_dice_play / last_gladiators_bet
-- к timestamp: часовой кулдаун на колонке типа date не работает (прецедент —
-- last_raid_attack в db/raid.sql).
--
-- Применение: psql "$POSTGRES_URI" -f db/notifications.sql

CREATE TABLE IF NOT EXISTS energy_timers (
    user_tg_id BIGINT PRIMARY KEY,
    restore_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_energy_timers_restore_at ON energy_timers (restore_at);

CREATE TABLE IF NOT EXISTS queued_notifications (
    id           SERIAL PRIMARY KEY,
    user_tg_id   BIGINT NOT NULL,
    -- energy_full | arena_ready | dice_ready | pencil_ready
    kind         TEXT NOT NULL,
    scheduled_at TIMESTAMP NOT NULL,
    source_ts    TIMESTAMP,
    attempts     INTEGER NOT NULL DEFAULT 0,
    created_at   TIMESTAMP NOT NULL DEFAULT now(),
    -- Один вид уведомления на пользователя: повторная игра перезаписывает срок,
    -- а не плодит дубликаты.
    CONSTRAINT uq_queued_notification UNIQUE (user_tg_id, kind)
);

CREATE INDEX IF NOT EXISTS ix_queued_notifications_due ON queued_notifications (scheduled_at);

CREATE TABLE IF NOT EXISTS user_notification_settings (
    user_tg_id   BIGINT PRIMARY KEY,
    energy_full  BOOLEAN NOT NULL DEFAULT TRUE,
    arena_ready  BOOLEAN NOT NULL DEFAULT TRUE,
    dice_ready   BOOLEAN NOT NULL DEFAULT TRUE,
    pencil_ready BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at   TIMESTAMP NOT NULL DEFAULT now()
);

-- Кулдауны кубиков и арены — часовые, а /pencil сверяет часы с минутами;
-- на колонке типа date всё это превращается в «готово на следующий день».
DO $$
DECLARE
    col TEXT;
BEGIN
    FOREACH col IN ARRAY ARRAY['last_length_check', 'last_dice_play', 'last_gladiators_bet']
    LOOP
        IF EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'users' AND column_name = col
                     AND data_type = 'date') THEN
            EXECUTE format('ALTER TABLE users ALTER COLUMN %I TYPE timestamp USING %I::timestamp', col, col);
        END IF;
    END LOOP;
END $$;
