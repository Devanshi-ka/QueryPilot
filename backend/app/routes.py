"""Read-only HTTP endpoints for the sample sales data."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request

from backend.database.queries import fetch_rows
from backend.database.sql_execution import SQLExecutionError, execute_select
from backend.database.sql_validation import SQLValidationError

from .question_to_sql import SQL_BY_QUESTION


router = APIRouter(prefix="/api")
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=2**63 - 1)]
ChartName = Literal["monthly-revenue", "revenue-by-category", "top-products"]
CHART_SQL = {
    "monthly-revenue": SQL_BY_QUESTION["show monthly sales"],
    "revenue-by-category": SQL_BY_QUESTION["show revenue by product category"],
    "top-products": SQL_BY_QUESTION["show the top 5 products by revenue"],
}


def read_page(request: Request, sql: str, limit: int, offset: int) -> dict:
    items = fetch_rows(request.app.state.database_path, sql, (limit, offset))
    return {"items": items, "limit": limit, "offset": offset}


@router.get("/health")
def health() -> dict[str, str]:
    """Check that the API server is running."""
    return {"status": "ok"}


@router.get("/customers")
def customers(request: Request, limit: Limit = 20, offset: Offset = 0) -> dict:
    """List customers in customer ID order."""
    return read_page(
        request,
        """
        SELECT customer_id, name, email, city, registration_date
        FROM customers
        ORDER BY customer_id
        LIMIT ? OFFSET ?
        """,
        limit,
        offset,
    )


@router.get("/products")
def products(request: Request, limit: Limit = 20, offset: Offset = 0) -> dict:
    """List products in product ID order."""
    return read_page(
        request,
        """
        SELECT product_id, product_name, category, price, stock_quantity
        FROM products
        ORDER BY product_id
        LIMIT ? OFFSET ?
        """,
        limit,
        offset,
    )


@router.get("/orders")
def orders(request: Request, limit: Limit = 20, offset: Offset = 0) -> dict:
    """List orders in order ID order."""
    return read_page(
        request,
        """
        SELECT order_id, customer_id, product_id, quantity, order_date, total_amount
        FROM orders
        ORDER BY order_id
        LIMIT ? OFFSET ?
        """,
        limit,
        offset,
    )


@router.get("/dashboard/stats")
def dashboard_stats(request: Request) -> dict[str, int]:
    """Return record counts and total revenue in whole rupees."""
    rows = fetch_rows(
        request.app.state.database_path,
        """
        SELECT (SELECT COUNT(*) FROM customers) AS total_customers,
               (SELECT COUNT(*) FROM products) AS total_products,
               COUNT(*) AS total_orders,
               COALESCE(SUM(total_amount), 0) AS total_revenue
        FROM orders
        """,
    )
    return rows[0]


@router.get("/dashboard/charts/{chart}")
def dashboard_chart(request: Request, chart: ChartName) -> dict:
    """Return one of the fixed dashboard reports."""
    try:
        result = execute_select(request.app.state.database_path, CHART_SQL[chart])
    except SQLValidationError as error:
        raise HTTPException(status_code=500, detail="The chart query was rejected.") from error
    except SQLExecutionError as error:
        raise HTTPException(status_code=503, detail="The sample database is unavailable.") from error
    return {"columns": result.columns, "rows": result.rows}


@router.get("/database/info")
def database_info(request: Request) -> dict:
    """List the QueryPilot tables present in SQLite."""
    rows = fetch_rows(
        request.app.state.database_path,
        """
        SELECT name
        FROM sqlite_schema
        WHERE type = 'table' AND name IN ('customers', 'products', 'orders')
        ORDER BY name
        """,
    )
    return {"engine": "SQLite", "tables": [row["name"] for row in rows]}
