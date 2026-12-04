"""Check a query before it runs: one SELECT statement, nothing that changes data.

This is the second of three safety layers in the text-to-SQL app:
1. a person reads and edits the query;
2. this check refuses anything that is not a single read-only SELECT on this database;
3. the database account itself can only read (itom6265_student); connect() also
   limits each query to 5 seconds, a session setting that the hint rule below protects,
   and turns off multi-statement mode, so MySQL itself runs at most one statement.
The check is deliberately simple, so it can be wrong in both directions
(for example, the word DELETE inside a text value is refused). Layer 3 is
what makes the app safe even when a check like this misses something.
"""
import re

# Statements and functions a read-only query never needs. DELIMITER is a client
# command that would let the driver split the text into several statements.
FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|REPLACE|MERGE|DROP|ALTER|CREATE|TRUNCATE|RENAME|"
    r"GRANT|REVOKE|SET|CALL|DO|LOAD|HANDLER|LOCK|UNLOCK|SLEEP|BENCHMARK|OUTFILE|DUMPFILE|"
    r"DELIMITER)\b",
    re.IGNORECASE,
)

# MySQL's own system databases: never needed to answer a question about the data.
SYSTEM_DATABASES = ("information_schema", "mysql", "performance_schema", "sys")


def check_sql(sql, other_databases=()):
    """Return (ok, message, cleaned_sql).

    other_databases: names of databases the query must not reach into (for example
    the other course databases the class account can read). A reference such as
    ap.vendors or `ap`.`vendors` is refused. Pass nothing to skip this rule.
    """
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        return False, "The query is empty.", cleaned
    if ";" in cleaned:
        return False, "Only one statement is allowed (remove the extra semicolon).", cleaned
    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        return False, "Only queries that start with SELECT (or WITH) can run here.", cleaned
    if "/*+" in cleaned:
        # An optimizer hint such as /*+ MAX_EXECUTION_TIME(60000) */ could raise the
        # 5-second limit that connect() sets for the session, so hints are refused.
        return False, "Optimizer hints (/*+ ... */) are not allowed here.", cleaned
    bad = FORBIDDEN.search(cleaned)
    if bad:
        return False, f"The keyword {bad.group(0).upper()} is not allowed in a read-only query.", cleaned
    if other_databases:
        names = "|".join(re.escape(name) for name in other_databases)
        other = re.search(rf"`?\b({names})\b`?\s*\.", cleaned, re.IGNORECASE)
        if other:
            return False, (f"The query reaches into another database ({other.group(1)}). "
                           "Only this database's tables may be used."), cleaned
    return True, "Looks like a single read-only query.", cleaned
