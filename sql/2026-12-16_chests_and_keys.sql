-- Сундуки и ключи: 6 предметов с tag IS NULL, чтобы не попадать в дропы
-- (get_random_item_by_tag фильтрует по ilike, NULL-тег не совпадает ни с одним).
-- Повторный запуск безопасен: строки вставляются только при отсутствии такого же title.

BEGIN;

-- Колонка была NOT NULL DEFAULT 'common' — служебным предметам нужен настоящий NULL.
ALTER TABLE store_goods ALTER COLUMN tag DROP NOT NULL;

INSERT INTO store_goods (title, tag, price, utf8_icon, description, action)
SELECT v.title, NULL, v.price, v.utf8_icon, v.description, v.action
FROM (VALUES
  ('Простой ключ', 25, '🗝',
   $$Ржавый, но честный. Открывает то, что не прибито гвоздями.$$ || chr(10) || chr(10) ||
   '<i>Эффект: вскрывает деревянный сундук</i>',
   '{"usable": false, "effects": {}}'),

  ('Стальной ключ', 60, '⚙️',
   $$Калёный, зубцы чистые — таким и замок сбить, и себе пальцы не отмыть.$$ || chr(10) || chr(10) ||
   '<i>Эффект: вскрывает железный сундук</i>',
   '{"usable": false, "effects": {}}'),

  ('Золотой ключ', 150, '🔑',
   $$Не для дверей — для понтов. Держать в руке приятно, тратить ещё приятнее.$$ || chr(10) || chr(10) ||
   '<i>Эффект: вскрывает золотой сундук</i>',
   '{"usable": false, "effects": {}}'),

  ('Деревянный сундук', 40, '🪵',
   $$Дощечки, верёвочки и чьё-то позабытое богатство. Пахнет погребом.$$ || chr(10) || chr(10) ||
   '<i>Эффект: вскрывается простым ключом; внутри горсть монет и 1 предмет</i>',
   '{"usable": true, "can_target": false, "effects": {"chest": {"key_item_id": 0, "money": [20, 50], "items": 1, "tags": ["common"]}}}'),

  ('Железный сундук', 90, '🧰',
   $$Окован, заклёпан, пахнет кузницей. Простым ключом его не взять.$$ || chr(10) || chr(10) ||
   '<i>Эффект: вскрывается стальным ключом; внутри горсть монет и 2 предмета</i>',
   '{"usable": true, "can_target": false, "effects": {"chest": {"key_item_id": 0, "money": [50, 120], "items": 2, "tags": ["common", "rare"]}}}'),

  ('Золотой сундук', 200, '💰',
   $$Тяжеленный, блестит, обещает золотые горы — и, вообще-то, держит слово.$$ || chr(10) || chr(10) ||
   '<i>Эффект: вскрывается золотым ключом; внутри горсть монет и 3 предмета</i>',
   '{"usable": true, "can_target": false, "effects": {"chest": {"key_item_id": 0, "money": [120, 300], "items": 3, "tags": ["common", "rare", "epic"]}}}')
) AS v(title, price, utf8_icon, description, action)
WHERE NOT EXISTS (SELECT 1 FROM store_goods e WHERE e.title = v.title);

-- Ключ подставляется уже вставленным id: в каждой базе нумерация своя.
UPDATE store_goods c
SET action = jsonb_set(c.action::jsonb, '{effects,chest,key_item_id}', to_jsonb(k.id))::text
FROM store_goods k
WHERE c.title = 'Деревянный сундук' AND k.title = 'Простой ключ' AND c.tag IS NULL;

UPDATE store_goods c
SET action = jsonb_set(c.action::jsonb, '{effects,chest,key_item_id}', to_jsonb(k.id))::text
FROM store_goods k
WHERE c.title = 'Железный сундук' AND k.title = 'Стальной ключ' AND c.tag IS NULL;

UPDATE store_goods c
SET action = jsonb_set(c.action::jsonb, '{effects,chest,key_item_id}', to_jsonb(k.id))::text
FROM store_goods k
WHERE c.title = 'Золотой сундук' AND k.title = 'Золотой ключ' AND c.tag IS NULL;

COMMIT;
