import re


READ_ONLY_PREFIXES = ("select", "show", "describe", "desc", "explain", "with")
FORBIDDEN_SQL_PATTERNS = (
    r"\binsert\b",
    r"\bupdate\b",
    r"\bdelete\b",
    r"\bdrop\b",
    r"\balter\b",
    r"\btruncate\b",
    r"\bcreate\b",
    r"\breplace\b",
    r"\bgrant\b",
    r"\brevoke\b",
)


def ensure_read_only_sql(sql: str) -> str:
    normalized = sql.strip().rstrip(";")
    if not normalized:
        raise ValueError("SQL cannot be empty.")

    lowered = normalized.lower()
    if ";" in normalized:
        raise ValueError("Only single-statement SQL is allowed.")
    if not lowered.startswith(READ_ONLY_PREFIXES):
        raise ValueError("Only read-only SQL is allowed.")
    for pattern in FORBIDDEN_SQL_PATTERNS:
        if re.search(pattern, lowered):
            raise ValueError("SQL contains forbidden keywords.")
    return normalized


def apply_limit(sql: str, max_limit: int) -> str:
    lowered = sql.lower()
    if lowered.startswith(("show", "describe", "desc", "explain")):
        return sql
    if " limit " in lowered:
        return sql
    return f"{sql} LIMIT {max_limit}"
