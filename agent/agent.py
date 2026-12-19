"""A data agent that answers business questions about account usage and revenue.

It runs in one of three context conditions, so evals can measure what each
layer of context is worth:

  raw            the raw landing tables and a SQL tool, nothing else
  semantic       the governed metrics (MetricFlow) + SQL over the marts
  semantic_docs  semantic, plus the written metric definitions (docs/definitions.md)

Every answer ends with a submit_answer call, so the result is structured:
a number or a label, the metrics and SQL used, or a clarifying question.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parents[1]
DBT_DIR = ROOT / "dbt"
MODEL = "claude-opus-5-5"
CONDITIONS = ("raw", "semantic", "semantic_docs")
MAX_TURNS = 20
MAX_ROWS = 60


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Read KEY=VALUE lines from the repo's .env (gitignored) into os.environ.

    Variables already set in the environment win. Blank lines and # comments
    are skipped; an optional `export ` prefix and surrounding quotes are allowed.
    """
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


load_dotenv()

# --------------------------------------------------------------------------
# MetricFlow engine (one per process; DuckDB access is serialized)
# --------------------------------------------------------------------------
_mf = None
_mf_lock = threading.Lock()


def mf():
    global _mf
    if _mf is None:
        cwd = os.getcwd()
        os.chdir(DBT_DIR)
        try:
            from dbt_metricflow.cli.cli_configuration import CLIConfiguration

            cfg = CLIConfiguration()
            cfg.setup()
            _mf = cfg.mf
        finally:
            os.chdir(cwd)
    return _mf


def _table_text(names, rows, limit=MAX_ROWS) -> str:
    rows = list(rows)
    out = [" | ".join(names)]
    for r in rows[:limit]:
        out.append(" | ".join("" if v is None else (f"{v:.6g}" if isinstance(v, float) else str(v)) for v in r))
    if len(rows) > limit:
        out.append(f"... {len(rows) - limit} more rows (add filters or a limit)")
    return "\n".join(out)


FORBIDDEN = re.compile(
    r"\b(insert|update|delete|create|drop|alter|attach|detach|copy|pragma|install|load|export|import|call|set|checkpoint)\b",
    re.I,
)
SCHEMA_REF = re.compile(r"\b(raw|staging|intermediate|marts|main|information_schema)\s*\.", re.I)


def run_sql(sql: str, allowed_schemas: set[str]) -> str:
    s = sql.strip().rstrip(";")
    if ";" in s:
        raise ValueError("one statement at a time")
    if not re.match(r"^\s*(select|with)\b", s, re.I) or FORBIDDEN.search(s):
        raise ValueError("read-only: SELECT or WITH queries only")
    bad = {m.lower() for m in SCHEMA_REF.findall(s)} - allowed_schemas
    if bad:
        raise ValueError(f"schema not available in this context: {', '.join(sorted(bad))}. Allowed: {', '.join(sorted(allowed_schemas))}")
    with _mf_lock:
        t = mf()._sql_client.query(f"select * from ({s}) as q limit {MAX_ROWS + 1}")
    return _table_text(t.column_names, t.rows)


# --------------------------------------------------------------------------
# tools
# --------------------------------------------------------------------------
SUBMIT = {
    "name": "submit_answer",
    "description": (
        "Submit the final answer. Call exactly once, at the end. Give answer_value for a numeric answer "
        "or answer_label for a categorical one. If the question cannot be answered without a choice only "
        "the asker can make, set needs_clarification true and put the question in clarifying_question."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["answer_text", "answer_value", "answer_label", "unit", "needs_clarification",
                     "clarifying_question", "metrics_used", "sql_used"],
        "properties": {
            "answer_text": {"type": "string", "description": "One or two sentences for the asker."},
            "answer_value": {"type": ["number", "null"]},
            "answer_label": {"type": ["string", "null"]},
            "unit": {"type": ["string", "null"], "description": "GB, USD, users, teams, share (0-1), ..."},
            "needs_clarification": {"type": "boolean"},
            "clarifying_question": {"type": ["string", "null"]},
            "metrics_used": {"type": "array", "items": {"type": "string"}},
            "sql_used": {"type": ["string", "null"]},
        },
    },
}

LIST_TABLES = {
    "name": "list_tables",
    "description": "List the tables you can query, with their columns.",
    "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
}


def sql_tool(schemas: list[str]) -> dict:
    return {
        "name": "run_sql",
        "description": f"Run one read-only DuckDB SELECT against schema(s) {', '.join(schemas)}. Returns at most {MAX_ROWS} rows.",
        "input_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["sql"],
            "properties": {"sql": {"type": "string"}},
        },
    }


LIST_METRICS = {
    "name": "list_metrics",
    "description": "List the governed metrics with their definitions and the dimensions you can group or filter by.",
    "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
}

QUERY_METRICS = {
    "name": "query_metrics",
    "description": (
        "Query governed metrics through the semantic layer. Returns rows and the SQL it compiled. "
        "group_by uses names like metric_time__month, organization__org_name, organization__current_plan, "
        "team_month__team_name, team_month__status. where uses MetricFlow templates, e.g. "
        "\"{{ Dimension('organization__org_name') }} = 'Acme'\" or "
        "\"{{ TimeDimension('metric_time', 'month') }} = '2026-10-01'\"."
    ),
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["metrics"],
        "properties": {
            "metrics": {"type": "array", "items": {"type": "string"}, "minItems": 1},
            "group_by": {"type": "array", "items": {"type": "string"}},
            "where": {"type": "array", "items": {"type": "string"}},
            "order_by": {"type": "array", "items": {"type": "string"}, "description": "Prefix with - for descending."},
            "limit": {"type": "integer"},
        },
    },
}


def list_tables(schemas: list[str]) -> str:
    sql = (
        "select table_schema || '.' || table_name as t, string_agg(column_name || ' ' || data_type, ', ' order by ordinal_position) "
        "from information_schema.columns where table_schema in ({}) group by 1 order by 1"
    ).format(", ".join(f"'{s}'" for s in schemas))
    with _mf_lock:
        t = mf()._sql_client.query(sql)
    return "\n".join(f"{r[0]}: {r[1]}" for r in t.rows)


def list_metrics() -> str:
    with _mf_lock:
        metrics = mf().list_metrics()
    out = []
    for m in sorted(metrics, key=lambda m: m.name):
        dims = sorted({d.dunder_name for d in m.dimensions})
        out.append(f"- {m.name}: {m.description or m.label or ''}\n    dimensions: {', '.join(dims)}")
    return "\n".join(out)


def query_metrics(metrics, group_by=None, where=None, order_by=None, limit=None) -> str:
    from metricflow.engine.metricflow_engine import MetricFlowQueryRequest

    req = MetricFlowQueryRequest.create(
        metric_names=metrics,
        group_by_names=group_by or None,
        where_constraints=where or None,
        order_by_names=order_by or None,
        limit=limit,
    )
    with _mf_lock:
        res = mf().query(req)
        sql = mf().explain(req).sql_statement.sql
    t = res.result_df
    return _table_text(t.column_names, t.rows) + "\n\n-- compiled SQL --\n" + sql


# --------------------------------------------------------------------------
# prompts
# --------------------------------------------------------------------------
BASE_PROMPT = """You are the internal data agent for an AI evaluation and observability platform.
Finance, Product and go-to-market teams ask you questions about customer accounts, their
usage and revenue. Data is complete through 2026-11-30.

Work from the data with your tools; do not guess numbers. When the question is answered,
call submit_answer once. If the question cannot have one correct answer without a choice
only the asker can make (for example which measure or which period they mean), do not
guess: submit with needs_clarification true and a short clarifying question.
Report GB to two decimals, USD to cents, and shares as a number between 0 and 1."""

CONTEXT = {
    "raw": "You can query the raw landing tables in schema `raw` (all columns arrive as text).",
    "semantic": (
        "Prefer the governed metrics (list_metrics, query_metrics): they encode the agreed definitions. "
        "You can also run SQL against the modeled tables in schema `marts`."
    ),
}


@dataclass
class Condition:
    name: str
    tools: list[dict]
    system: str
    schemas: list[str] = field(default_factory=list)


def condition(name: str) -> Condition:
    if name == "raw":
        return Condition(name, [LIST_TABLES, sql_tool(["raw"]), SUBMIT], f"{BASE_PROMPT}\n\n{CONTEXT['raw']}", ["raw"])
    tools = [LIST_METRICS, QUERY_METRICS, LIST_TABLES, sql_tool(["marts"]), SUBMIT]
    system = f"{BASE_PROMPT}\n\n{CONTEXT['semantic']}"
    if name == "semantic_docs":
        system += "\n\n<definitions>\n" + (ROOT / "docs" / "definitions.md").read_text() + "\n</definitions>"
    return Condition(name, tools, system, ["marts"])


def execute(cond: Condition, name: str, args: dict) -> str:
    if name == "list_tables":
        return list_tables(cond.schemas)
    if name == "run_sql":
        return run_sql(args["sql"], set(cond.schemas))
    if name == "list_metrics":
        return list_metrics()
    if name == "query_metrics":
        return query_metrics(**args)
    raise ValueError(f"unknown tool {name}")


# --------------------------------------------------------------------------
# loop
# --------------------------------------------------------------------------
def make_client():
    client = anthropic.Anthropic()
    if os.environ.get("BRAINTRUST_API_KEY"):
        from braintrust import wrap_anthropic

        client = wrap_anthropic(client)
    return client


def ask(question: str, condition_name: str = "semantic_docs", client=None, effort: str = "medium") -> dict:
    cond = condition(condition_name)
    client = client or make_client()
    messages = [{"role": "user", "content": question}]
    trace, usage = [], {"input_tokens": 0, "output_tokens": 0}
    started = time.time()

    for turn in range(MAX_TURNS):
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=cond.system,
            tools=cond.tools,
            messages=messages,
            output_config={"effort": effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        usage["input_tokens"] += resp.usage.input_tokens
        usage["output_tokens"] += resp.usage.output_tokens
        if resp.stop_reason == "refusal":
            return _result(None, trace, usage, started, error="refusal")
        messages.append({"role": "assistant", "content": resp.content})
        calls = [b for b in resp.content if b.type == "tool_use"]
        submitted = next((c for c in calls if c.name == "submit_answer"), None)
        if submitted:
            return _result(dict(submitted.input), trace, usage, started)
        if not calls:
            messages.append({"role": "user", "content": "Please finish by calling submit_answer."})
            continue
        results = []
        for c in calls:
            try:
                out, err = execute(cond, c.name, dict(c.input)), False
            except Exception as e:  # tool errors go back to the model
                out, err = f"Error: {e}", True
            trace.append({"tool": c.name, "input": c.input, "output": out[:4000], "is_error": err})
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": out, "is_error": err})
        messages.append({"role": "user", "content": results})

    return _result(None, trace, usage, started, error="max_turns")


def _result(answer, trace, usage, started, error=None) -> dict:
    return {
        "answer": answer,
        "error": error,
        "tool_calls": len(trace),
        "trace": trace,
        "usage": usage,
        "seconds": round(time.time() - started, 1),
    }


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("question")
    p.add_argument("--condition", default="semantic_docs", choices=CONDITIONS)
    a = p.parse_args()
    r = ask(a.question, a.condition)
    print(json.dumps({k: v for k, v in r.items() if k != "trace"}, indent=2, default=str))
