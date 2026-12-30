import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from app import APIError, Database, product_values


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp_dir.name) / "test.db")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_product_creation_and_update(self):
        product = self.db.create_product("Kopi susu", 15000, 10)
        self.assertEqual(product["name"], "Kopi susu")
        self.assertEqual(product["price"], 15000)
        self.assertEqual(product["stock"], 10)

        updated = self.db.update_product(product["id"], "Kopi susu large", 18000, 7)
        self.assertEqual(updated["name"], "Kopi susu large")
        self.assertEqual(updated["price"], 18000)
        self.assertEqual(updated["stock"], 7)

        with self.assertRaises(APIError):
            self.db.update_product(999, "Tidak ada", 1000, 1)

    def test_checkout_decreases_stock_and_creates_receipt(self):
        coffee = self.db.create_product("Kopi susu", 15000, 10)
        bread = self.db.create_product("Roti tawar", 8000, 5)

        sale = self.db.create_sale(
            [
                {"product_id": coffee["id"], "quantity": 2},
                {"product_id": bread["id"], "quantity": 1},
            ]
        )

        self.assertEqual(sale["total"], 38000)
        self.assertEqual(len(sale["items"]), 2)
        self.assertEqual(sale["items"][0]["subtotal"], 30000)
        products = {product["id"]: product for product in self.db.list_products()}
        self.assertEqual(products[coffee["id"]]["stock"], 8)
        self.assertEqual(products[bread["id"]]["stock"], 4)
        self.assertEqual(self.db.list_sales()[0]["item_count"], 3)

    def test_insufficient_stock_rolls_back_entire_sale(self):
        coffee = self.db.create_product("Kopi susu", 15000, 2)
        bread = self.db.create_product("Roti tawar", 8000, 1)

        with self.assertRaises(APIError):
            self.db.create_sale(
                [
                    {"product_id": coffee["id"], "quantity": 2},
                    {"product_id": bread["id"], "quantity": 2},
                ]
            )

        products = {product["id"]: product for product in self.db.list_products()}
        self.assertEqual(products[coffee["id"]]["stock"], 2)
        self.assertEqual(products[bread["id"]]["stock"], 1)
        self.assertEqual(self.db.list_sales(), [])

    def test_duplicate_items_are_combined(self):
        coffee = self.db.create_product("Kopi susu", 15000, 5)

        sale = self.db.create_sale(
            [
                {"product_id": coffee["id"], "quantity": 2},
                {"product_id": coffee["id"], "quantity": 3},
            ]
        )

        self.assertEqual(len(sale["items"]), 1)
        self.assertEqual(sale["items"][0]["quantity"], 5)
        self.assertEqual(sale["total"], 75000)
        self.assertEqual(self.db.list_products()[0]["stock"], 0)

    def test_report_groups_sales_by_day(self):
        coffee = self.db.create_product("Kopi susu", 15000, 10)
        self.db.create_sale([{"product_id": coffee["id"], "quantity": 2}])
        today = datetime.now().strftime("%Y-%m-%d")
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

        report = self.db.get_report(today)
        self.assertEqual(report["transaction_count"], 1)
        self.assertEqual(report["total_sales"], 30000)
        self.assertEqual(report["top_products"][0]["product_name"], "Kopi susu")
        self.assertEqual(report["top_products"][0]["quantity"], 2)

        empty_report = self.db.get_report(yesterday)
        self.assertEqual(empty_report["transaction_count"], 0)
        self.assertEqual(empty_report["total_sales"], 0)
        self.assertEqual(empty_report["top_products"], [])

    def test_monthly_report(self):
        coffee = self.db.create_product("Kopi susu", 15000, 10)
        sale = self.db.create_sale([{"product_id": coffee["id"], "quantity": 2}])
        connection = self.db.connect()
        try:
            connection.execute(
                "UPDATE sales SET created_at = ? WHERE id = ?",
                ("2024-02-10T10:00:00", sale["id"]),
            )
            connection.commit()
        finally:
            connection.close()

        report = self.db.get_monthly_report("2024-02")
        self.assertEqual(report["transaction_count"], 1)
        self.assertEqual(report["total_sales"], 30000)
        self.assertEqual(report["daily_sales"][0]["day"], "2024-02-10")
        self.assertEqual(report["top_products"][0]["quantity"], 2)

        empty_report = self.db.get_monthly_report("2024-03")
        self.assertEqual(empty_report["transaction_count"], 0)
        self.assertEqual(empty_report["total_sales"], 0)
        with self.assertRaises(APIError):
            self.db.get_monthly_report("2024-13")

    def test_product_validation(self):
        with self.assertRaises(APIError):
            product_values({"name": "", "price": 1000, "stock": 1})
        with self.assertRaises(APIError):
            product_values({"name": None, "price": 1000, "stock": 1})
        with self.assertRaises(APIError):
            product_values({"name": "Kopi", "price": -1, "stock": 1})
        with self.assertRaises(APIError):
            product_values({"name": "Kopi", "price": 1000, "stock": 1.5})


if __name__ == "__main__":
    unittest.main()
