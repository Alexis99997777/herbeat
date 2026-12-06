"""Stage 4 — validation (grammar).

Generated SQL must pass every check before it reaches the database:
  1. parses as a single PostgreSQL statement (sqlglot)
  2. is read-only: SELECT / WITH … SELECT, no DML, DDL or commands
  3. touches only allowed schemas (the hospital schemas and hub)
  4. calls no dangerous functions
  5. every hospital table except patients is filtered by patient_id in its own SELECT
  6. PostgreSQL accepts the plan (EXPLAIN, no execution)"""
import sqlglot
from sqlglot import exp

from .. import db

ALLOWED_SCHEMAS = {"uw", "swedish", "evergreen", "vmason", "hub"}
HOSPITAL_SCHEMAS = ALLOWED_SCHEMAS - {"hub"}
BLOCKED_FUNCS = {"pg_sleep", "dblink", "dblink_exec", "pg_read_file", "pg_read_binary_file", "lo_import",
                 "lo_export", "set_config", "pg_terminate_backend", "pg_cancel_backend", "copy"}
WRITE_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
               exp.Command, exp.TruncateTable, exp.Grant)


def _filtered_by_patient(table: exp.Table) -> bool:
    """patient_id = … (or IN …) must appear in the table's own SELECT: in WHERE,
    or in the ON clause of the JOIN that brings the table in."""
    select = table.find_ancestor(exp.Select)
    if not select:
        return False
    alias = table.alias_or_name
    scopes = [select.args.get("where")]
    join = table.find_ancestor(exp.Join)
    if join is not None and join.find_ancestor(exp.Select) is select:
        scopes.append(join.args.get("on"))
    for scope in filter(None, scopes):
        for col in scope.find_all(exp.Column):
            if col.name == "patient_id" and col.table in (alias, "", table.name) and isinstance(col.parent, (exp.EQ, exp.In)):
                return True
    return False


def validate(sql: str, explain: bool = True) -> dict:
    checks, errors = [], []

    def check(name, ok, msg=""):
        checks.append({"check": name, "ok": ok})
        if not ok:
            errors.append(f"{name}: {msg}")
        return ok

    try:
        trees = sqlglot.parse(sql, read="postgres")
    except sqlglot.errors.ParseError as e:
        check("Parses as PostgreSQL", False, str(e).splitlines()[0])
        return {"ok": False, "checks": checks, "errors": errors}
    check("Parses as PostgreSQL", True)
    if not check("Single statement", len(trees) == 1, f"{len(trees)} statements"):
        return {"ok": False, "checks": checks, "errors": errors}
    tree = trees[0]

    read_only = isinstance(tree, (exp.Select, exp.Union)) and not any(tree.find_all(*WRITE_NODES))
    check("Read-only (SELECT only)", read_only, "statement is not a pure SELECT")

    ctes = {c.alias for c in tree.find_all(exp.CTE)}
    tables = [t for t in tree.find_all(exp.Table) if t.name not in ctes or t.db]
    bad = sorted({f"{t.db or '(none)'}.{t.name}" for t in tables if t.db not in ALLOWED_SCHEMAS})
    check("Allowed schemas only", not bad, ", ".join(bad))

    funcs = {(f.name or f.sql_name()).lower() for f in tree.find_all(exp.Func)}
    funcs |= {f.name.lower() for f in tree.find_all(exp.Anonymous)}
    blocked = sorted(funcs & BLOCKED_FUNCS)
    check("No blocked functions", not blocked, ", ".join(blocked))

    unfiltered = sorted({f"{t.db}.{t.name}" for t in tables
                         if t.db in HOSPITAL_SCHEMAS and t.name != "patients" and not _filtered_by_patient(t)})
    check("Patient filter on every hospital table", not unfiltered, ", ".join(unfiltered))

    if explain and not errors:
        try:
            with db.readonly_conn() as conn:
                conn.execute("EXPLAIN " + sql)
            check("PostgreSQL EXPLAIN", True)
        except Exception as e:  # noqa: BLE001
            check("PostgreSQL EXPLAIN", False, str(e).splitlines()[0])

    return {"ok": not errors, "checks": checks, "errors": errors,
            "tables": sorted({f"{t.db}.{t.name}" for t in tables if t.db})}
