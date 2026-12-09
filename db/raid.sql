-- Рейды: общий босс, которого все игроки вместе добивают за сутки.
--
-- raid_runs   — состояние конкретного рейда (общее здоровье, окно жизни, исход);
-- raid_config — параметры баланса одним рядом, чтобы крутить сложность и награды
--               без релиза;
-- raid_rewards— реестр участников и их выплаты: строка создаётся на первом
--               зачтённом уроне, rewarded_at IS NULL означает «награда ещё не
--               выдана», поэтому повторное закрытие рейда не раздаст монеты дважды.
--
-- Применение: psql "$POSTGRES_URI" -f db/raid.sql

CREATE TABLE IF NOT EXISTS raid_config (
    -- Один ряд на всю игру: CHECK не даёт завести второй набор параметров.
    id                    INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    base_hp               INTEGER NOT NULL DEFAULT 25000,
    min_hp                INTEGER NOT NULL DEFAULT 5000,
    max_hp                INTEGER NOT NULL DEFAULT 62500,

    -- Множитель живёт между рейдами: убили — умножить на kill_step,
    -- не убили — на fail_step. Симметричные шаги сходятся к ~50% успешных рейдов.
    difficulty_multiplier NUMERIC(6,3) NOT NULL DEFAULT 1.000,
    kill_step             NUMERIC(6,3) NOT NULL DEFAULT 1.100,
    fail_step             NUMERIC(6,3) NOT NULL DEFAULT 0.900,
    adaptive_enabled      BOOLEAN NOT NULL DEFAULT TRUE,

    -- Единственный за рейд хил на случай всплеска: срабатывает, когда фактический
    -- урон опережает линейный план в heal_ratio раз и прошло не меньше
    -- heal_min_elapsed от окна. heal_enabled — выключатель всей механики.
    --
    -- План считается линейно, поэтому условие выглядит как «снято больше
    -- heal_ratio * elapsed от здоровья». Порог по времени нельзя задирать: рейд
    -- на 24 часа с базовыми 25000 HP обычно умирает за первые пару часов, и при
    -- heal_min_elapsed = 0.35 хил не успевал сработать ни разу. Значение 0.10
    -- (~2.4 часа) отсекает медленные рейды и ловит именно всплеск: к этому
    -- моменту должно быть снято больше 18% здоровья.
    heal_enabled          BOOLEAN NOT NULL DEFAULT TRUE,
    heal_ratio            NUMERIC(5,2) NOT NULL DEFAULT 1.80,
    heal_step             NUMERIC(5,2) NOT NULL DEFAULT 0.15,
    heal_min_elapsed      NUMERIC(4,2) NOT NULL DEFAULT 0.10,

    duration_hours        INTEGER NOT NULL DEFAULT 24,
    cooldown_hours        INTEGER NOT NULL DEFAULT 1,
    reward_money_min      INTEGER NOT NULL DEFAULT 30,
    reward_money_max      INTEGER NOT NULL DEFAULT 50,
    updated_at            TIMESTAMP NOT NULL DEFAULT now()
);

INSERT INTO raid_config (id)
SELECT 1
WHERE NOT EXISTS (SELECT 1 FROM raid_config);

CREATE TABLE IF NOT EXISTS raid_runs (
    id                    SERIAL PRIMARY KEY,
    monster_id            INTEGER NOT NULL REFERENCES monsters(id),
    difficulty_multiplier NUMERIC(6,3) NOT NULL DEFAULT 1.000,
    max_hp                INTEGER NOT NULL,
    current_hp            INTEGER NOT NULL,
    spawned_at            TIMESTAMP NOT NULL DEFAULT now(),
    deadline              TIMESTAMP NOT NULL,
    closed_at             TIMESTAMP,
    -- active | killed | expired
    status                TEXT NOT NULL DEFAULT 'active',
    healed                BOOLEAN NOT NULL DEFAULT FALSE,
    heal_at               TIMESTAMP,
    heal_amount           INTEGER,
    rewarded_at           TIMESTAMP,
    updated_at            TIMESTAMP NOT NULL DEFAULT now()
);

-- Активный рейд ровно один: все строки с таким статусом имеют одинаковое значение
-- колонки, поэтому уникальный индекс по ней оставляет в таблице максимум одну.
CREATE UNIQUE INDEX IF NOT EXISTS uq_raid_runs_active
    ON raid_runs (status) WHERE status = 'active';

CREATE INDEX IF NOT EXISTS ix_raid_runs_spawned_at ON raid_runs (spawned_at DESC);

CREATE TABLE IF NOT EXISTS raid_rewards (
    id              SERIAL PRIMARY KEY,
    raid_run_id     INTEGER NOT NULL REFERENCES raid_runs(id),
    -- В battles.user_id лежит tg_id, а не users.id, поэтому участники рейда
    -- ключуются так же — иначе пришлось бы сопоставлять при каждой выборке.
    user_tg_id      BIGINT NOT NULL,
    damage          INTEGER NOT NULL DEFAULT 0,
    money           INTEGER NOT NULL DEFAULT 0,
    item_id         INTEGER,
    first_damage_at TIMESTAMP NOT NULL DEFAULT now(),
    rewarded_at     TIMESTAMP,
    CONSTRAINT uq_raid_reward UNIQUE (raid_run_id, user_tg_id)
);

CREATE INDEX IF NOT EXISTS ix_raid_rewards_run ON raid_rewards (raid_run_id);

-- Рейдовые боссы. Тег строго 'raid' без подстроки 'mob': обычная охота берёт
-- монстров через ilike('%mob%'), и составной тег затянул бы босса в лес.
-- health здесь не используется — здоровье рейда считается из raid_config,
-- строка нужна только ради имени, описания, иконки и спрайта мини-аппа.
--
-- id заданы явно и живут в зарезервированном блоке 9001+: имена файлов спрайтов
-- (assets/9001.png, assets/9001.json) становятся известны до применения миграции,
-- а SERIAL выдал бы номера только в момент вставки. Последовательность
-- monsters_id_seq не трогаем — обычные монстры продолжают нумероваться сами и до
-- 9001 не дойдут.
--
-- monsters.id — GENERATED ALWAYS identity, и без OVERRIDING SYSTEM VALUE такой
-- вставляемый id сервер отвергает.
INSERT INTO monsters (id, health, name, description, drop_rules, utf8_icon, tag,
                      fighting_style, min_damage, max_damage, crit_chance)
OVERRIDING SYSTEM VALUE
SELECT v.id, v.health, v.name, v.description, v.drop_rules, v.utf8_icon, v.tag,
       v.fighting_style, v.min_damage, v.max_damage, v.crit_chance
FROM (VALUES
    (9001, 25000, 'Рейд на сервера Шуткомнадзора', 'Задудосить скам дудосера!',
     '{"tags": {"none": 1}}', '🖥️', 'raid',
     '{"strategy": {"AGGRESSIVE": 2, "CONTR_STRIKE": 1, "DEFENSE": 0}}', 8, 16, 10),
    (9002, 25000, 'Рейд на казну Шута',
     'Вы же эти деньги ему и проиграли. Вы не грабите, а просто забираете свое',
     '{"tags": {"none": 1}}', '💰', 'raid',
     '{"strategy": {"AGGRESSIVE": 1, "CONTR_STRIKE": 2, "DEFENSE": 0}}', 8, 16, 10)
) AS v(id, health, name, description, drop_rules, utf8_icon, tag,
       fighting_style, min_damage, max_damage, crit_chance)
WHERE NOT EXISTS (SELECT 1 FROM monsters WHERE tag = 'raid');

-- last_hunt не читается с тех пор, как бой уехал в мини-апп, а last_boss_hunt
-- переименовывается под кулдаун рейдовой атаки. Приведение к timestamp обязательно:
-- часовой кулдаун на колонке типа date не работает.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'users' AND column_name = 'last_hunt') THEN
        ALTER TABLE users DROP COLUMN last_hunt;
    END IF;

    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'users' AND column_name = 'last_boss_hunt') THEN
        ALTER TABLE users RENAME COLUMN last_boss_hunt TO last_raid_attack;
    END IF;

    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'users' AND column_name = 'last_raid_attack') THEN
        ALTER TABLE users ALTER COLUMN last_raid_attack TYPE timestamp
            USING last_raid_attack::timestamp;
    END IF;
END $$;
