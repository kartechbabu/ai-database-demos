"""Check a query before it runs: one SELECT statement, nothing that changes data.

This is the second of three safety layers in the text-to-SQL app:
1. a person reads and edits the query;
2. this check refuses anything that is not a single read-only SELECT;
3. the database account itself can only read (itom6265_student).
The check is deliberately simple, so it can be wrong in both directions
(for example, the word DELETE inside a text value is refused). Layer 3 is
what makes the app safe even when a check like this misses something.
"""
import re

# Statements and functions a read-only query never needs.
FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|REPLACE|MERGE|DROP|ALTER|CREATE|TRUNCATE|RENAME|"
    r"GRANT|REVOKE|SET|CALL|DO|LOAD|HANDLER|LOCK|UNLOCK|SLEEP|BENCHMARK|OUTFILE|DUMPFILE)\b",
    re.IGNORECASE,
)


def check_sql(sql):
    """Return (ok, message, cleaned_sql)."""
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        return False, "The query is empty.", cleaned
    if ";" in cleaned:
        return False, "Only one statement is allowed (remove the extra semicolon).", cleaned
    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        return False, "Only queries that start with SELECT (or WITH) can run here.", cleaned
    bad = FORBIDDEN.search(cleaned)
    if bad:
        return False, f"The keyword {bad.group(0).upper()} is not allowed in a read-only query.", cleaned
    return True, "Looks like a single read-only query.", cleaned
