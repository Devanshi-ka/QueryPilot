import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.database.connection import connect_db
from backend.database.seed import initialize_database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name) / "data" / "test.db"
        initialize_database(self.db_path)
        self.connection = connect_db(self.db_path)
        self.addCleanup(self.connection.close)

    def test_database_file_is_created(self):
        self.assertTrue(self.db_path.is_file())
        self.assertEqual(self.connection.execute("PRAGMA integrity_check").fetchone(), ("ok",))

    def test_tables_and_sample_data(self):
        tables = self.connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
        self.assertCountEqual(tables, [("customers",), ("products",), ("orders",)])
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*), COUNT(DISTINCT city) FROM customers"
            ).fetchone(),
            (24, 22),
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*), COUNT(DISTINCT category) FROM products"
            ).fetchone(),
            (18, 4),
        )
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM orders").fetchone(), (90,))

    def test_foreign_keys_reject_unknown_customers_and_products(self):
        self.assertEqual(self.connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        for customer_id, product_id in [(999, 1), (1, 999)]:
            with self.subTest(customer_id=customer_id, product_id=product_id):
                with self.assertRaisesRegex(sqlite3.IntegrityError, "FOREIGN KEY"):
                    self.connection.execute(
                        """
                        INSERT INTO orders (customer_id, product_id, quantity, order_date, total_amount)
                        VALUES (?, ?, 1, '2025-06-01', 799)
                        """,
                        (customer_id, product_id),
                    )

    def test_constraints_reject_invalid_values(self):
        statements = (
            "UPDATE customers SET email = 'AARAV.SHARMA@example.com' WHERE customer_id = 2",
            "UPDATE products SET price = 1.5 WHERE product_id = 1",
            "UPDATE products SET stock_quantity = -1 WHERE product_id = 1",
            "UPDATE orders SET quantity = 0 WHERE order_id = 1",
            "UPDATE orders SET total_amount = 0 WHERE order_id = 1",
            "UPDATE orders SET order_date = '2025-02-30' WHERE order_id = 1",
        )
        for statement in statements:
            with self.subTest(statement=statement):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.connection.execute(statement)

    def test_join_links_all_orders_to_customers_and_products(self):
        count, incorrect_amounts, orders_before_registration = self.connection.execute(
            """
            SELECT COUNT(*),
                   SUM(o.total_amount <> o.quantity * p.price),
                   SUM(o.order_date < c.registration_date)
            FROM orders AS o
            JOIN customers AS c ON o.customer_id = c.customer_id
            JOIN products AS p ON o.product_id = p.product_id
            """
        ).fetchone()
        self.assertEqual((count, incorrect_amounts, orders_before_registration), (90, 0, 0))

    def test_total_sales_and_monthly_revenue(self):
        total_units, total_revenue = self.connection.execute(
            "SELECT SUM(quantity), SUM(total_amount) FROM orders"
        ).fetchone()
        self.assertEqual((total_units, total_revenue), (203, 240147))

        monthly_revenue = self.connection.execute(
            """
            SELECT substr(order_date, 1, 7) AS month, SUM(total_amount)
            FROM orders
            GROUP BY month
            ORDER BY month
            """
        ).fetchall()
        self.assertEqual(
            monthly_revenue,
            [
                ("2025-01", 28222),
                ("2025-02", 49007),
                ("2025-03", 36171),
                ("2025-04", 35565),
                ("2025-05", 53615),
                ("2025-06", 37567),
            ],
        )

    def test_initialization_can_run_twice_without_duplicates(self):
        with self.connection:
            self.connection.execute(
                "UPDATE products SET stock_quantity = 99 WHERE product_id = 1"
            )
        original_data = list(self.connection.iterdump())

        initialize_database(self.db_path)

        self.assertEqual(list(self.connection.iterdump()), original_data)

    def test_read_only_connection_allows_select_and_rejects_writes(self):
        with closing(connect_db(self.db_path, read_only=True)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM orders").fetchone(), (90,))
            with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
                connection.execute("UPDATE orders SET quantity = 2 WHERE order_id = 1")


if __name__ == "__main__":
    unittest.main()
