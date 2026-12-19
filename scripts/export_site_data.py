"""Export the marts and the latest eval run to site/data.json for the static site.

    python scripts/export_site_data.py

Reads warehouse/bt.duckdb (run `make all` first) and the newest
evals/results/<stamp>-{raw,semantic,semantic_docs}.json set.
"""

from __future__ import annotations

import glob
import json
import re
from collections import defaultdict
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "warehouse" / "bt.duckdb"
OUT = ROOT / "site" / "data.json"
CONDITIONS = ["raw", "semantic", "semantic_docs"]

STORIES = {
    "Northwind Labs": "A new team (new project, new people) starts in Oct 2026.",
    "Quillstack": "Its one team runs about 3x more evals per person from Oct 2026.",
    "Ferro AI": "Same people, same run count, about 2.5x more data per run from Oct 2026.",
    "Halcyon Health": "One team stops after Sep 2026 and an unrelated team starts in Oct 2026. The total barely moves.",
    "Orbital Freight": "Usage up about 50% from Sep 2026, still inside its annual commit, so the invoice does not move.",
    "Kestrel Robotics": "CI (automated) runs jump about 6x from Oct 2026; human usage is flat.",
    "Lumen Bank": "The same people split one project into two in Oct 2026. New team or not depends on the team definition.",
    "Pinecrest": "No usage in Aug 2026; the team returns in Sep 2026.",
}

DRIVERS = [
    ("new_gb", "new team"),
    ("reactivated_gb", "returning team"),
    ("churned_gb", "team stopped"),
    ("user_effect_gb", "more or fewer people"),
    ("frequency_effect_gb", "runs per person"),
    ("volume_effect_gb", "data per run"),
    ("automation_effect_gb", "automation"),
]


def rows(con, sql):
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def r2(x, n=2):
    return None if x is None else round(float(x), n)


def month(d) -> str:
    return d.strftime("%Y-%m")


def main():
    con = duckdb.connect(str(DB), read_only=True)

    accounts = rows(con, """
        select org_id, org_name, coalesce(current_plan, 'free') as plan
        from marts.dim_organization where not is_internal order by org_name""")
    for a in accounts:
        a["story"] = STORIES.get(a["org_name"])

    usage = defaultdict(list)
    for r in rows(con, "select * from marts.fct_org_month order by org_id, usage_month"):
        usage[r["org_id"]].append({
            "m": month(r["usage_month"]), "gb": r2(r["total_gb"]), "human_gb": r2(r["human_gb"]),
            "auto_gb": r2(r["automated_gb"]), "users": r["active_users"], "runs": r["runs"],
            "projects": r["active_projects"],
        })

    bridge = defaultdict(lambda: defaultdict(list))
    for r in rows(con, "select * from marts.fct_account_usage_bridge order by org_id, team_definition, usage_month"):
        b = {"m": month(r["usage_month"])}
        for k in ["start_gb", "new_gb", "reactivated_gb", "expansion_gb", "contraction_gb", "churned_gb", "end_gb",
                  "user_effect_gb", "frequency_effect_gb", "volume_effect_gb", "automation_effect_gb"]:
            b[k] = r2(r[k], 3)
        for k in ["new_teams", "reactivated_teams", "churned_teams", "active_teams"]:
            b[k] = r[k]
        delta = b["end_gb"] - b["start_gb"]
        top = max(DRIVERS, key=lambda d: abs(b[d[0]] or 0))
        base = max(b["start_gb"], 1e-9)
        clear = abs(delta) >= 0.05 * base or abs(b[top[0]] or 0) >= 0.05 * base
        b["driver"] = top[1] if clear else "no clear change"
        b["driver_gb"] = b[top[0]]
        b["delta_gb"] = round(delta, 3)
        bridge[r["org_id"]][r["team_definition"]].append(b)

    teams = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in rows(con, """
        select org_id, team_definition, usage_month, team_name, status, active_users, total_gb, prev_total_gb, delta_gb,
               human_runs, automated_runs
        from marts.fct_team_month where status <> 'baseline' order by total_gb desc"""):
        teams[r["org_id"]][r["team_definition"]][month(r["usage_month"])].append({
            "team": r["team_name"], "status": r["status"], "users": r["active_users"],
            "gb": r2(r["total_gb"]), "prev_gb": r2(r["prev_total_gb"]), "delta_gb": r2(r["delta_gb"]),
            "runs": r["human_runs"], "auto_runs": r["automated_runs"],
        })

    revenue = defaultdict(list)
    for r in rows(con, "select * from marts.fct_org_month_revenue order by org_id, month"):
        revenue[r["org_id"]].append({
            "m": month(r["month"]), "plan": r["plan"], "usage_gb": r2(r["usage_gb"]),
            "invoiced": r2(r["invoiced_usd"]), "overage": r2(r["invoiced_overage_usd"]),
            "consumption": r2(r["consumption_value_usd"]), "commit": r2(r["annual_commit_usd"]),
            "commit_used": r2(r["commit_used_share"], 4), "projected_overage": r2(r["projected_overage_usd"]),
            "expected": r2(r["expected_invoice_usd"]),
        })

    months = [month(r["m"]) for r in rows(con, "select distinct usage_month as m from marts.fct_org_month order by 1")]

    # ---- evals: newest complete set of result files ----
    stamps = sorted({re.match(r"(\d{8}-\d{6})", Path(p).name).group(1)
                     for p in glob.glob(str(ROOT / "evals" / "results" / "*.json"))})
    stamp = next(s for s in reversed(stamps)
                 if all((ROOT / "evals" / "results" / f"{s}-{c}.json").exists() for c in CONDITIONS))
    qmeta = {q["id"]: q for q in yaml.safe_load((ROOT / "evals" / "questions.yaml").read_text())}
    questions: dict[str, dict] = {}
    summary = {}
    for c in CONDITIONS:
        res = json.loads((ROOT / "evals" / "results" / f"{stamp}-{c}.json").read_text())
        tot = defaultdict(lambda: [0, 0])
        tin = tout = 0
        for r in res:
            q = questions.setdefault(r["id"], {
                "id": r["id"], "category": r["category"], "question": qmeta[r["id"]]["question"],
                "trap": qmeta[r["id"]].get("trap"), "expected": r["expected"], "results": {},
            })
            a = r["answer"] or {}
            ok = (r["scores"] or {}).get("correct") or 0
            q["results"][c] = {
                "correct": ok, "error": r["error"],
                "text": a.get("answer_text"), "value": a.get("answer_value"), "label": a.get("answer_label"),
                "clarify": a.get("needs_clarification"), "clarifying_question": a.get("clarifying_question"),
                "metrics": a.get("metrics_used") or [], "sql": a.get("sql_used"),
                "tools": [t["tool"] for t in (r.get("trace") or [])],
                "tool_calls": r["tool_calls"], "seconds": r["seconds"],
            }
            tot[r["category"]][0] += ok
            tot[r["category"]][1] += 1
            tot["overall"][0] += ok
            tot["overall"][1] += 1
            tin += (r["usage"] or {}).get("input_tokens", 0)
            tout += (r["usage"] or {}).get("output_tokens", 0)
        summary[c] = {
            "by_category": {k: {"correct": v[0], "total": v[1]} for k, v in tot.items()},
            "cost_usd": round(tin * 4e-6 + tout * 20e-6, 2),
            "avg_tool_calls": round(sum(r["tool_calls"] or 0 for r in res) / len(res), 1),
            "avg_seconds": round(sum(r["seconds"] or 0 for r in res) / len(res), 1),
        }

    data = {
        "months": months,
        "accounts": accounts,
        "usage": usage, "bridge": bridge, "teams": teams, "revenue": revenue,
        "evals": {"run": stamp, "model": "claude-opus-5-5", "summary": summary,
                  "questions": sorted(questions.values(), key=lambda q: q["id"])},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":"), default=str))
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f} KB), eval run {stamp}")


if __name__ == "__main__":
    main()
