import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

from core.consts.dictionary import Dictionary
from features.achievement.data.models.achievement_dto import Metric
from features.items import items_manager
from features.items.data.models.inventory_item_dto import InventoryItem
from features.items.items_manager import ItemsManager
from features.user.data.dtos.user_dto import User


def make_item(effects: dict, quantity: int = 5) -> InventoryItem:
    return InventoryItem(
        id=1, price=100, title="Тест-предмет", user_id=1, quantity=quantity,
        action=json.dumps({"usable": True, "effects": effects}))


def make_user(**kwargs) -> User:
    base = dict(id=1, tg_id=111, tg_name="Вася", length=100,
                is_bot=False, money=0, energy=10)
    base.update(kwargs)
    return User(**base)


class ItemSpoilageTests(unittest.IsolatedAsyncioTestCase):
    """Просрочка: независимый бросок на каждую штуку, инверсия знака эффекта."""

    def setUp(self):
        self.repo = AsyncMock(update=AsyncMock(return_value=True),
                              user_item_transaction=AsyncMock(return_value=True))
        self.mg = object.__new__(ItemsManager)
        self.mg.user_repo = self.repo
        self.mg.dict = Dictionary()

        self.ach = patch.object(items_manager, "AchievementManager").start()
        self.ach.return_value.notify = AsyncMock(return_value=[])
        self.addCleanup(patch.stopall)

    def rolls(self, values):
        """values — по одному random.random() на каждую штуку пачки."""
        return patch.object(items_manager, "random",
                            Mock(random=Mock(side_effect=values)))

    async def asyncSetUp(self):
        self.user = make_user()
        self.target = make_user(id=2, tg_id=222, tg_name="Петя", length=50)

    async def test_one_spoiled_unit_in_a_pack_nets_out(self):
        item = make_item({"add_length": 10})
        with self.rolls([0.1, 0.9, 0.9, 0.9]):
            result = await self.mg.use_item(self.user, item, self.target, quantity=4)
        # 3 свежих по +10 и 1 просрочка -10
        self.repo.update.assert_awaited_once()
        self.assertEqual(self.repo.update.await_args.kwargs["length"], self.target.length + 20)
        self.assertIn("+20см", result)
        self.assertIn("просрочены", result)
        self.repo.user_item_transaction.assert_awaited_once_with(self.user, item, -4)

    async def test_no_spoilage_keeps_the_normal_message(self):
        item = make_item({"add_length": 10})
        with self.rolls([0.9, 0.9]):
            result = await self.mg.use_item(self.user, item, self.target, quantity=2)
        self.assertEqual(self.repo.update.await_args.kwargs["length"], self.target.length + 20)
        self.assertIn("увеличил", result)
        self.assertNotIn("просрочены", result)

    async def test_negative_net_on_target_counts_as_harmful(self):
        item = make_item({"add_length": 10})
        with self.rolls([0.1, 0.1]):
            result = await self.mg.use_item(self.user, item, self.target, quantity=2)
        self.assertEqual(self.repo.update.await_args.kwargs["length"], self.target.length - 20)
        self.assertIn("-20см", result)
        ctx = self.ach.return_value.notify.await_args.args[2]
        self.assertEqual(ctx, {Metric.HARMFUL_ITEM_ON_TARGET: 1})

    async def test_spoiled_but_positive_net_is_not_harmful(self):
        item = make_item({"add_length": 10})
        with self.rolls([0.1, 0.9, 0.9, 0.9]):
            await self.mg.use_item(self.user, item, self.target, quantity=4)
        self.assertIsNone(self.ach.return_value.notify.await_args.args[2])

    async def test_spoilage_on_self_changes_own_length(self):
        item = make_item({"add_length": 10})
        with self.rolls([0.1]):
            result = await self.mg.use_item(self.user, item, quantity=1)
        self.assertEqual(self.repo.update.await_args.kwargs["length"], self.user.length - 10)
        self.assertIn("просрочены", result)
        # Вред самому себе достижением не считается
        self.assertIsNone(self.ach.return_value.notify.await_args.args[2])

    async def test_energy_spoilage_nets_zero(self):
        item = make_item({"energy": 5})
        with self.rolls([0.1, 0.9]):
            result = await self.mg.use_item(self.user, item, self.target, quantity=2)
        self.assertEqual(self.repo.update.await_args.kwargs["energy"], self.target.energy + 0)
        self.assertIn("энергия изменилась на 0", result)
        self.assertIsNone(self.ach.return_value.notify.await_args.args[2])

    async def test_length_effect_applies_to_target_length_not_sender(self):
        # Эффект subtract_length хранится отрицательным числом
        item = make_item({"subtract_length": -5})
        await self.mg.use_item(self.user, item, self.target, quantity=1)
        self.assertEqual(self.repo.update.await_args.kwargs["length"], self.target.length - 5)


if __name__ == "__main__":
    unittest.main()
