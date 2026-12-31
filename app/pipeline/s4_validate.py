"""Stage 4 — validation (grammar).

Generated SQL must pass every check before it reaches the database:
  1. parses as a single PostgreSQL statement (sqlglot)
  2. is read-only: SELECT / WITH … SELECT, no DML, DDL or commands
  3. touches only allowed schemas (portal + hub)
  4. calls no dangerous functions
  5. every portal table except patients is filtered by patient_id in its own SELECT
  6. when `expected_patient_id` is passed, every pinned patient_id literal equals it
     — the hard guard against a model querying a different patient than the portal
     session is scoped to
  7. PostgreSQL accepts the plan (EXPLAIN, no execution)"""
import sqlglot
from sqlglot import exp

from .. import db

ALLOWED_SCHEMAS = {"portal", "hub"}
# Tables that are inherently patient-scoped — every SELECT against them must
# pin patient_id to a literal. `patients` is on this list: without it, the LLM
# could issue `SELECT * FROM portal.patients` and exfiltrate every patient's
# name + DOB + mrn. With it on the list, the session guard
# (expected_patient_id) further confines access to the session's own row.
PATIENT_FILTERED_TABLES = {"patients", "observations", "encounters", "diagnoses",
                           "medications", "social_history", "reports", "report_chunks", "needs_review"}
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


def _pid_literals(term, names) -> list[str] | None:
    """If `term` pins patient_id to literal(s), return the literal values. Else None.

    Recognises `patient_id = 'x'` and `patient_id IN ('a','b')`. Patterns, columns,
    and subqueries are not accepted."""
    def is_pid(c):
        return isinstance(c, exp.Column) and c.name == "patient_id" and c.table in names
    if isinstance(term, exp.EQ):
        l, r = term.left, term.right
        if is_pid(l) and isinstance(r, exp.Literal):
            return [r.this]
        if is_pid(r) and isinstance(l, exp.Literal):
            return [l.this]
        return None
    if isinstance(term, exp.In) and is_pid(term.this) and not term.args.get("query"):
        vals = term.expressions
        if vals and all(isinstance(v, exp.Literal) for v in vals):
            return [v.this for v in vals]
    return None


def _patient_filter_literals(table: exp.Table) -> list[str] | None:
    """If the table's own SELECT pins patient_id to literal values in a top-level AND
    of its WHERE (or of the ON clause that joins it in), return those literals. Else
    None. OR 1=1, patient_id = patient_id and IN (SELECT ...) do not count."""
    select = table.find_ancestor(exp.Select)
    if not select:
        return None
    names = {table.alias_or_name, "", table.name}
    scopes = [select.args.get("where") and select.args["where"].this]
    join = table.find_ancestor(exp.Join)
    if join is not None and join.find_ancestor(exp.Select) is select:
        scopes.append(join.args.get("on"))
    for scope in scopes:
        for t in _and_terms(scope):
            lits = _pid_literals(t, names)
            if lits is not None:
                return lits
    # A join partner pinned in WHERE pins this table too, through ON this.patient_id = partner.patient_id.
    where_terms = _and_terms(scopes[0])
    for t in _and_terms(scopes[1] if len(scopes) > 1 else None):
        if isinstance(t, exp.EQ) and all(isinstance(c, exp.Column) and c.name == "patient_id" for c in (t.left, t.right)):
            mine = [c for c in (t.left, t.right) if c.table in names]
            other = [c for c in (t.left, t.right) if c.table not in names]
            if mine and other:
                for w in where_terms:
                    lits = _pid_literals(w, {other[0].table})
                    if lits is not None:
                        return lits
    return None


def validate(sql: str, explain: bool = True, expected_patient_id: str | None = None) -> dict:
    """Validate a generated SQL query.

    If `expected_patient_id` is supplied, every literal patient_id pin in the
    query must equal it — this prevents a model from retrieving data for a
    different patient than the portal session owns."""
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

    # Collect all patient_id literals seen across every patient-scoped table.
    unfiltered: list[str] = []
    seen_pids: set[str] = set()
    for t in tables:
        if t.db != "portal" or t.name not in PATIENT_FILTERED_TABLES:
            continue
        lits = _patient_filter_literals(t)
        if lits is None:
            unfiltered.append(f"{t.db}.{t.name}")
        else:
            seen_pids.update(lits)
    check("Patient filter on every portal clinical table", not unfiltered, ", ".join(sorted(set(unfiltered))))

    if expected_patient_id is not None:
        wrong = sorted(p for p in seen_pids if p != expected_patient_id)
        check("Patient filter matches session patient_id", not wrong,
              f"query pins patient_id to {wrong}, session is {expected_patient_id!r}")

    if explain and not errors:
        try:
            with db.readonly_conn() as conn:
                conn.execute("EXPLAIN " + sql)
            check("PostgreSQL EXPLAIN", True)
        except Exception as e:  # noqa: BLE001
            check("PostgreSQL EXPLAIN", False, str(e).splitlines()[0])

    return {"ok": not errors, "checks": checks, "errors": errors,
            "tables": sorted({f"{t.db}.{t.name}" for t in tables if t.db})}
