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


def _and_terms(node):
    """The predicates joined by top-level AND. Anything under OR / NOT is not a guarantee."""
    if node is None:
        return []
    if isinstance(node, exp.Paren):
        return _and_terms(node.this)
    if isinstance(node, exp.And):
        return _and_terms(node.left) + _and_terms(node.right)
    return [node]


def _pins_patient(term, names) -> bool:
    """patient_id = 'literal' or patient_id IN ('a', 'b'): pinned to known patients, not a pattern,
    a column, or a subquery."""
    def is_pid(c):
        return isinstance(c, exp.Column) and c.name == "patient_id" and c.table in names
    if isinstance(term, exp.EQ):
        l, r = term.left, term.right
        return (is_pid(l) and isinstance(r, exp.Literal)) or (is_pid(r) and isinstance(l, exp.Literal))
    if isinstance(term, exp.In) and is_pid(term.this) and not term.args.get("query"):
        vals = term.expressions
        return bool(vals) and all(isinstance(v, exp.Literal) for v in vals)
    return False


def _filtered_by_patient(table: exp.Table) -> bool:
    """The table's own SELECT must pin patient_id to literal values in a top-level AND of its
    WHERE (or of the ON clause that joins it in). OR 1=1, patient_id = patient_id and
    IN (SELECT ...) do not count."""
    select = table.find_ancestor(exp.Select)
    if not select:
        return False
    names = {table.alias_or_name, "", table.name}
    scopes = [select.args.get("where") and select.args["where"].this]
    join = table.find_ancestor(exp.Join)
    if join is not None and join.find_ancestor(exp.Select) is select:
        scopes.append(join.args.get("on"))
    if any(_pins_patient(t, names) for scope in scopes for t in _and_terms(scope)):
        return True
    # A join partner pinned in WHERE pins this table too, through ON this.patient_id = partner.patient_id.
    where_terms = _and_terms(scopes[0])
    for t in _and_terms(scopes[1] if len(scopes) > 1 else None):
        if isinstance(t, exp.EQ) and all(isinstance(c, exp.Column) and c.name == "patient_id" for c in (t.left, t.right)):
            mine = [c for c in (t.left, t.right) if c.table in names]
            other = [c for c in (t.left, t.right) if c.table not in names]
            if mine and other and any(_pins_patient(w, {other[0].table}) for w in where_terms):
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
