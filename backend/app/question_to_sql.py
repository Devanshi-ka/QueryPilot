"""Match supported English questions to fixed SQL templates."""

import re

from .dataset_import import DatasetColumn, UPLOADED_TABLE
from .filter_intent import FilterIntent


SQL_TEMPLATES = {
    ("show all customers", "list all customers", "show customers", "list customers"): (
        "SELECT customer_id, name, email, city, registration_date "
        "FROM customers ORDER BY customer_id"
    ),
    ("show all products", "list all products", "show products", "list products"): (
        "SELECT product_id, product_name, category, price, stock_quantity "
        "FROM products ORDER BY product_id"
    ),
    ("show all orders", "list all orders", "show orders", "list orders"): (
        "SELECT order_id, customer_id, product_id, quantity, order_date, total_amount "
        "FROM orders ORDER BY order_id"
    ),
    ("calculate total sales", "show total sales", "what are the total sales", "total sales"): (
        "SELECT COALESCE(SUM(total_amount), 0) AS total_sales FROM orders"
    ),
    (
        "show the top 5 products by revenue",
        "top 5 products by revenue",
        "show top 5 products by revenue",
        "show the top five products by revenue",
        "top five products by revenue",
    ): (
        "SELECT p.product_id, p.product_name, SUM(o.total_amount) AS revenue "
        "FROM orders AS o JOIN products AS p ON o.product_id = p.product_id "
        "GROUP BY p.product_id, p.product_name ORDER BY revenue DESC, p.product_id LIMIT 5"
    ),
    ("show monthly sales", "monthly sales", "show sales by month", "sales by month"): (
        "SELECT SUBSTR(order_date, 1, 7) AS month, SUM(total_amount) AS revenue "
        "FROM orders GROUP BY month ORDER BY month"
    ),
    (
        "find customers with the most orders",
        "show customers with the most orders",
        "which customers placed the most orders",
        "customers with the most orders",
    ): (
        "SELECT c.customer_id, c.name, COUNT(*) AS order_count "
        "FROM orders AS o JOIN customers AS c ON o.customer_id = c.customer_id "
        "GROUP BY c.customer_id, c.name ORDER BY order_count DESC, c.customer_id LIMIT 5"
    ),
    (
        "show revenue by product category",
        "revenue by product category",
        "show revenue by category",
        "revenue by category",
    ): (
        "SELECT p.category, SUM(o.total_amount) AS revenue "
        "FROM orders AS o JOIN products AS p ON o.product_id = p.product_id "
        "GROUP BY p.category ORDER BY revenue DESC, p.category"
    ),
}

EXAMPLE_QUESTIONS = tuple(f"{phrases[0].capitalize()}." for phrases in SQL_TEMPLATES)
CSV_EXAMPLE_QUESTIONS = (
    "Show all rows.",
    "Show the first 10 rows.",
    "Count the total rows.",
    'Count records grouped by "column name".',
)
SQL_BY_QUESTION = {
    phrase: sql
    for phrases, sql in SQL_TEMPLATES.items()
    for phrase in phrases
}


def generate_sql(question: str) -> str | None:
    """Look up a normalized question without putting its text into SQL."""
    normalized = " ".join(question.casefold().split()).rstrip(".!?").rstrip()
    normalized = re.sub(r"^(?:please |(?:can|could|would) you )+", "", normalized)
    normalized = re.sub(r"^show me ", "show ", normalized)
    return SQL_BY_QUESTION.get(normalized)


def generate_csv_filter_sql(intent: FilterIntent, column: DatasetColumn) -> str:
    """Use a column from imported metadata and leave a placeholder for the value."""
    where = f"FROM {UPLOADED_TABLE} WHERE {column.sql_name} = ?"
    if intent == "count":
        return f"SELECT COUNT(*) AS record_count {where}"
    return f"SELECT * {where} ORDER BY rowid"


def generate_csv_sql(question: str, columns: tuple[DatasetColumn, ...]) -> str | None:
    """Use fixed reports and resolve grouping labels to server-generated identifiers."""
    question = question.strip().casefold()
    normalized = " ".join(question.split()).rstrip(".!?").rstrip()
    ordered_rows = f"SELECT * FROM {UPLOADED_TABLE} ORDER BY rowid"
    if normalized in {"show all rows", "show rows", "list all rows"}:
        return ordered_rows
    if normalized in {"show the first 10 rows", "show first 10 rows", "show the first 10 records"}:
        return f"{ordered_rows} LIMIT 10"
    if normalized in {"count the total rows", "count total rows", "count rows", "count the rows", "how many records are there"}:
        return f"SELECT COUNT(*) AS row_count FROM {UPLOADED_TABLE}"

    group = re.fullmatch(r"count\s+records\s+(?:grouped\s+)?by\s+(.+)", question, flags=re.DOTALL)
    if group:
        label = group[1].strip()
        for candidate in (label, label.removesuffix(".").strip() if label.endswith(".") else label):
            if len(candidate) >= 2 and candidate.startswith('"') and candidate.endswith('"'):
                candidate = candidate[1:-1].strip()
            for column in columns:
                if candidate == column.label.strip().casefold():
                    return (
                        f"SELECT {column.sql_name}, COUNT(*) AS record_count FROM {UPLOADED_TABLE} "
                        f"GROUP BY {column.sql_name} ORDER BY record_count DESC, {column.sql_name}"
                    )
    return None
