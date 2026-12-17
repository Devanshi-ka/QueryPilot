"""Check that generated SQL fits QueryPilot's supported read-only SQL."""

from sqlglot import exp, parse
from sqlglot.errors import ErrorLevel, SqlglotError
from sqlglot.optimizer.scope import traverse_scope


SAMPLE_TABLES = frozenset({"customers", "products", "orders"})
ALLOWED_EXPRESSIONS = frozenset({
    # Query structure, including ordinary CTEs and nested SELECTs.
    exp.Select, exp.With, exp.CTE, exp.Subquery, exp.From, exp.Join, exp.Table,
    exp.TableAlias, exp.Column, exp.Identifier, exp.Alias, exp.Star, exp.Distinct,
    exp.Where, exp.Group, exp.Having, exp.Order, exp.Ordered, exp.Limit, exp.Offset,
    # Filter values and operators.
    exp.Literal, exp.Boolean, exp.Null, exp.Placeholder, exp.Paren,
    exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Is, exp.In, exp.Between,
    exp.And, exp.Or, exp.Not, exp.Like, exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Neg,
    exp.Case, exp.If,
    # Common analytics functions.
    exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max, exp.Coalesce, exp.Substring,
    exp.Round, exp.Abs, exp.Lower, exp.Upper, exp.Length,
})


class SQLValidationError(ValueError):
    """Generated SQL is invalid or outside the local query policy."""


def _check_expression(node: exp.Expr) -> None:
    if type(node) not in ALLOWED_EXPRESSIONS:
        raise SQLValidationError("SQL contains an unsupported operation.")
    if isinstance(node, exp.Select) and not node.expressions:
        raise SQLValidationError("SELECT must include at least one result column.")
    if isinstance(node, exp.With) and node.args.get("recursive"):
        raise SQLValidationError("Recursive CTEs are not supported.")
    if isinstance(node, exp.Table) and (
        not isinstance(node.this, exp.Identifier) or node.db or node.catalog
    ):
        raise SQLValidationError("Only unqualified tables or CTEs are supported.")


def validate_select(sql: str, *, allowed_tables: frozenset[str] = SAMPLE_TABLES) -> str:
    """Return the parsed statement rendered as SQLite SQL, or reject it."""
    if len(sql) > 8_000:
        raise SQLValidationError("SQL is too long.")

    try:
        statements = parse(sql, read="sqlite")
        if len(statements) != 1 or not isinstance(statements[0], exp.Select):
            raise SQLValidationError("Expected one read-only SELECT statement.")

        statement = statements[0]
        for node in statement.walk():
            _check_expression(node)

        # A CTE reference resolves to another scope. Only physical tables need
        # to match the allowlist, including ones inside a CTE.
        for scope in traverse_scope(statement):
            for _, source in scope.selected_sources.values():
                if isinstance(source, exp.Table) and source.name.casefold() not in allowed_tables:
                    raise SQLValidationError("SQL references a table outside the selected dataset.")

        return statement.sql(dialect="sqlite", comments=False, unsupported_level=ErrorLevel.RAISE)
    except (SqlglotError, RecursionError) as error:
        raise SQLValidationError("SQL could not be parsed as a supported SQLite SELECT.") from error
