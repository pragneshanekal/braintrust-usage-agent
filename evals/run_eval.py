"""Evaluate the data agent on golden business questions, once per context condition.

    python evals/run_eval.py                       # all questions, all three conditions
    python evals/run_eval.py --conditions semantic_docs --ids u01 d02
    python evals/run_eval.py --dry-run             # print expected answers, no model calls

With BRAINTRUST_API_KEY set, each condition is logged as a Braintrust
experiment in project "usage-data-agent", so the three runs can be compared
side by side. Without it the same Eval runs locally (no_send_logs). Results
are also written to evals/results/.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import duckdb
import yaml
from braintrust import Eval, Score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))
import agent  # noqa: E402

PROJECT = "usage-data-agent"
QUESTIONS = ROOT / "evals" / "questions.yaml"
RESULTS = ROOT / "evals" / "results"
DB = ROOT / "warehouse" / "bt.duckdb"


# --------------------------------------------------------------------------
# golden data: expected values are computed from the marts, not typed in
# --------------------------------------------------------------------------
def load_cases(ids: list[str] | None) -> list[dict]:
    qs = yaml.safe_load(QUESTIONS.read_text())
    con = duckdb.connect(str(DB), read_only=True)
    cases = []
    for q in qs:
        if ids and q["id"] not in ids:
            continue
        expected = {"clarify": bool(q.get("expected_clarify", False))}
        if "expected_sql" in q:
            expected["value"] = float(con.execute(q["expected_sql"]).fetchone()[0])
        if "expected_label_sql" in q:
            expected["label"] = con.execute(q["expected_label_sql"]).fetchone()[0]
        if "expected_label" in q:
            expected["label"] = q["expected_label"]
        cases.append({
            "input": q["question"],
            "expected": expected,
            "metadata": {"id": q["id"], "category": q["category"], "trap": q.get("trap")},
        })
    con.close()
    return cases


# --------------------------------------------------------------------------
# scorers
# --------------------------------------------------------------------------
def _norm(s) -> str:
    return str(s or "").strip().lower().replace("-", "_").replace(" ", "_")


def _value_ok(got, want) -> bool:
    if got is None:
        return False
    return abs(float(got) - want) <= max(0.01 * abs(want), 0.01)


def correct(input, output, expected, **kw):
    """The answer a stakeholder would accept: right number/label, or a clarifying question when one is needed."""
    a = (output or {}).get("answer")
    if not a:
        return Score(name="correct", score=0, metadata={"reason": (output or {}).get("error")})
    if expected["clarify"]:
        return Score(name="correct", score=1 if a["needs_clarification"] else 0)
    if a["needs_clarification"]:
        return Score(name="correct", score=0, metadata={"reason": "asked for clarification on an answerable question"})
    ok = True
    if "value" in expected:
        ok &= _value_ok(a["answer_value"], expected["value"])
    if "label" in expected:
        ok &= _norm(a["answer_label"]) == _norm(expected["label"])
    return Score(name="correct", score=1 if ok else 0,
                 metadata={"got": a["answer_value"], "got_label": a["answer_label"], "expected": expected})


def clarification(input, output, expected, **kw):
    """Asks for clarification exactly when the question needs it."""
    a = (output or {}).get("answer")
    if not a:
        return None
    return Score(name="clarification", score=1 if a["needs_clarification"] == expected["clarify"] else 0)


def governed_metrics(input, output, expected, **kw):
    """Answer went through the semantic layer (only meaningful where the layer is available)."""
    if not output or not output.get("answer") or output.get("condition") == "raw":
        return None
    used = any(t["tool"] == "query_metrics" and not t["is_error"] for t in output.get("trace", []))
    return Score(name="governed_metrics", score=1 if used else 0)


# --------------------------------------------------------------------------
def run(conditions, ids, concurrency, effort):
    cases = load_cases(ids)
    send = bool(os.environ.get("BRAINTRUST_API_KEY"))
    client = agent.make_client()
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    summary = {}

    for cond in conditions:
        def task(question, hooks=None, _cond=cond):
            out = agent.ask(question, _cond, client=client, effort=effort)
            out["condition"] = _cond
            return out

        res = Eval(
            PROJECT,
            data=lambda: cases,
            task=task,
            scores=[correct, clarification, governed_metrics],
            experiment_name=f"{cond}-{stamp}",
            metadata={"condition": cond, "model": agent.MODEL, "effort": effort},
            max_concurrency=concurrency,
            no_send_logs=not send,
        )
        rows = []
        for r in res.results:
            out = r.output or {}
            rows.append({
                "id": r.metadata["id"], "category": r.metadata["category"],
                "scores": r.scores, "expected": r.expected,
                "answer": out.get("answer"), "error": out.get("error") or (str(r.error) if r.error else None),
                "tool_calls": out.get("tool_calls"), "usage": out.get("usage"), "seconds": out.get("seconds"),
                "trace": out.get("trace"),
            })
        (RESULTS / f"{stamp}-{cond}.json").write_text(json.dumps(rows, indent=2, default=str))
        summary[cond] = rows

    print_summary(summary)


def print_summary(summary):
    cats = sorted({r["category"] for rows in summary.values() for r in rows})
    print("\ncorrect, by category")
    print(f"{'condition':<15}" + "".join(f"{c:>10}" for c in cats) + f"{'overall':>10}{'in tok':>10}{'out tok':>9}")
    for cond, rows in summary.items():
        line = f"{cond:<15}"
        for c in cats:
            rs = [r for r in rows if r["category"] == c]
            line += f"{sum((r['scores'] or {}).get('correct') or 0 for r in rs)}/{len(rs)}".rjust(10)
        tot = sum((r["scores"] or {}).get("correct") or 0 for r in rows)
        tin = sum((r["usage"] or {}).get("input_tokens", 0) for r in rows)
        tout = sum((r["usage"] or {}).get("output_tokens", 0) for r in rows)
        line += f"{tot}/{len(rows)}".rjust(10) + f"{tin:>10,}{tout:>9,}"
        print(line)
    print("\nmisses")
    for cond, rows in summary.items():
        for r in rows:
            if not (r["scores"] or {}).get("correct"):
                a = r["answer"] or {}
                got = "clarify: " + str(a.get("clarifying_question")) if a.get("needs_clarification") else a.get("answer_label") or a.get("answer_value")
                print(f"  {cond:<14} {r['id']:<4} expected {r['expected']}  got {got}  {r['error'] or ''}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--conditions", nargs="+", default=list(agent.CONDITIONS), choices=agent.CONDITIONS)
    p.add_argument("--ids", nargs="*")
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if a.dry_run:
        for c in load_cases(a.ids):
            print(c["metadata"]["id"], c["expected"], "|", c["input"])
    else:
        run(a.conditions, a.ids, a.concurrency, a.effort)
