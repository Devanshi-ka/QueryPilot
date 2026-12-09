"""Create the local database and load a repeatable set of fictional sales."""

from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from random import Random

from .connection import DATABASE_PATH, connect_db


CUSTOMERS = [
    ("Aarav Sharma", "Delhi"),
    ("Diya Patel", "Ahmedabad"),
    ("Vivaan Rao", "Hyderabad"),
    ("Ananya Iyer", "Chennai"),
    ("Ishaan Kapoor", "Mumbai"),
    ("Meera Nair", "Kochi"),
    ("Arjun Kulkarni", "Pune"),
    ("Saanvi Das", "Kolkata"),
    ("Kabir Mehta", "Bengaluru"),
    ("Tara Singh", "Jaipur"),
    ("Aditya Verma", "Lucknow"),
    ("Nisha Joshi", "Indore"),
    ("Rohan Menon", "Thiruvananthapuram"),
    ("Ira Shah", "Surat"),
    ("Neel Bhat", "Mangaluru"),
    ("Aditi Mishra", "Bhubaneswar"),
    ("Dev Yadav", "Patna"),
    ("Kavya Reddy", "Visakhapatnam"),
    ("Neil Banerjee", "Kolkata"),
    ("Riya Jadhav", "Nashik"),
    ("Ayaan Jain", "Udaipur"),
    ("Avni Sethi", "Chandigarh"),
    ("Yash Saxena", "Bhopal"),
    ("Sneha Pillai", "Kochi"),
]

# Product name, category, price in rupees, and stock on hand.
PRODUCTS = [
    ("Wireless Mouse", "Electronics", 799, 42),
    ("USB-C Hub", "Electronics", 1699, 25),
    ("Bluetooth Speaker", "Electronics", 2499, 20),
    ("Power Bank", "Electronics", 1399, 32),
    ("Wired Earphones", "Electronics", 599, 55),
    ("Cotton Kurta", "Fashion", 1099, 28),
    ("Canvas Sneakers", "Fashion", 1599, 24),
    ("Everyday Backpack", "Fashion", 1299, 30),
    ("Cotton T-Shirt", "Fashion", 499, 60),
    ("Linen Scarf", "Fashion", 649, 35),
    ("Python for Beginners", "Books", 599, 26),
    ("Indian Home Cooking", "Books", 749, 19),
    ("A Guide to the Night Sky", "Books", 449, 31),
    ("Illustrated Atlas of India", "Books", 699, 21),
    ("Electric Kettle", "Home Appliances", 1499, 22),
    ("Hand Blender", "Home Appliances", 1799, 16),
    ("Sandwich Maker", "Home Appliances", 2199, 14),
    ("Dry Iron", "Home Appliances", 999, 29),
]


def sample_orders():
    """Generate the same 15 orders per month from January through June 2025."""
    random = Random(42)
    for order_id in range(1, 91):
        month = (order_id - 1) // 15 + 1
        order_date = date(2025, month, random.randint(1, 28)).isoformat()
        customer_id = random.randint(1, len(CUSTOMERS))
        product_id = random.randint(1, len(PRODUCTS))
        quantity = random.randint(1, 4)
        price = PRODUCTS[product_id - 1][2]
        yield order_id, customer_id, product_id, quantity, order_date, quantity * price


def initialize_database(db_path: Path = DATABASE_PATH) -> None:
    """Create and seed the database without replacing existing rows."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    first_registration = date(2024, 1, 15)

    # Start a transaction inside executescript so schema and seed changes commit together.
    with closing(connect_db(db_path)) as connection, connection:
        connection.executescript("BEGIN;\n" + schema)
        connection.executemany(
            """
            INSERT INTO customers (customer_id, name, email, city, registration_date)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(customer_id) DO NOTHING
            """,
            [
                (
                    customer_id,
                    name,
                    f"{name.lower().replace(' ', '.')}@example.com",
                    city,
                    (first_registration + timedelta(days=customer_id * 12)).isoformat(),
                )
                for customer_id, (name, city) in enumerate(CUSTOMERS, start=1)
            ],
        )
        connection.executemany(
            """
            INSERT INTO products (product_id, product_name, category, price, stock_quantity)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(product_id) DO NOTHING
            """,
            [
                (product_id, *product)
                for product_id, product in enumerate(PRODUCTS, start=1)
            ],
        )
        connection.executemany(
            """
            INSERT INTO orders (order_id, customer_id, product_id, quantity, order_date, total_amount)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(order_id) DO NOTHING
            """,
            sample_orders(),
        )


if __name__ == "__main__":
    initialize_database()
    print(f"Sample database ready at {DATABASE_PATH}")
