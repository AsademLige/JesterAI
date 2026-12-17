-- Рейд: следующий босс на 100 000 HP + сундуки за 1-2-3 места.
-- Горшок монет остался в reward_money_min/max: теперь это вклад ОДНОГО участника,
-- итог = randint(min, max) × число участников (было — столько же каждому на руки).

BEGIN;

ALTER TABLE raid_config
    ADD COLUMN IF NOT EXISTS reward_chest_1 integer,
    ADD COLUMN IF NOT EXISTS reward_chest_2 integer,
    ADD COLUMN IF NOT EXISTS reward_chest_3 integer;

-- Множитель сбрасывается: hp_for = clamp(base_hp × multiplier, min_hp, max_hp),
-- поэтому потолок тоже поднят — иначе 100 000 обрезались бы до прежних 62 500.
UPDATE raid_config
SET base_hp = 100000,
    min_hp = 20000,
    max_hp = 250000,
    difficulty_multiplier = 1.000,
    reward_money_min = 30,
    reward_money_max = 30,
    reward_chest_1 = (SELECT id FROM store_goods WHERE title = 'Золотой сундук' LIMIT 1),
    reward_chest_2 = (SELECT id FROM store_goods WHERE title = 'Железный сундук' LIMIT 1),
    reward_chest_3 = (SELECT id FROM store_goods WHERE title = 'Деревянный сундук' LIMIT 1)
WHERE id = 1;

COMMIT;
