"""Seeded synthetic source data for an AI eval / observability platform.

Writes raw landing tables (all VARCHAR) into warehouse/bt.duckdb, schema `raw`.
The same SEED always produces the same data.

The shape approximates what such a platform's systems would hold: an app
database (organizations, projects, users), a usage event stream (one row per
experiment run or log-ingest batch), and a billing system (subscriptions,
invoice lines). Pricing and plan shapes are illustrative, not any real
company's price list.

PLANTED STORIES (what the usage bridge and the agent must recover)
  S1  Northwind Labs: a new team (new project, new people) starts in Oct 2026.
  S2  Quillstack: its one team runs ~3x more evals per person from Oct 2026.
  S3  Ferro AI: same people, same run count, ~2.5x more data per run from Oct 2026.
  S4  Halcyon Health: team "triage" stops after Sep 2026 and an unrelated team
      "claims" starts in Oct 2026 at a similar size. The account total is flat.
  S5  Orbital Freight: usage up ~50% from Sep 2026 but still inside its annual
      commit, so invoiced revenue does not move.
  S6  Kestrel Robotics: CI (API-key, no user) runs jump ~6x from Oct 2026;
      human usage is flat.
  S7  Lumen Bank: project kyc-agent is split in Oct 2026 into kyc-agent and
      kyc-agent-evals by the same people. Team = project calls it a new team;
      project lineage calls it the same team.
  S8  Pinecrest: its team has no usage in Aug 2026 and returns in Sep 2026.
  S9  The platform's own internal org generates usage that must be excluded.

SOURCE DEFECTS (what the dbt tests exist to catch)
  D1  The event pipeline re-delivers ~1% of events with the same event_id.
  D2  ~2% of events arrive 1-10 days late (received_at well after event_ts),
      some across a month boundary.
  D3  A plan change writes the old subscription's ended_on equal to the new
      one's started_on, so a date-range join on that day matches two rows.
"""

from __future__ import annotations

import csv
import math
import random
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb

SEED = 11
ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "warehouse" / "bt.duckdb"
CSV_DIR = ROOT / "warehouse" / "raw_csv"

MONTHS = []
_d = date(2025, 7, 1)
while _d <= date(2026, 11, 1):
    MONTHS.append(_d)
    _d = date(_d.year + (_d.month == 12), _d.month % 12 + 1, 1)
M = {m: i for i, m in enumerate(MONTHS)}
OCT26, SEP26, AUG26 = date(2026, 10, 1), date(2026, 9, 1), date(2026, 8, 1)

GB = 10**9  # decimal gigabyte, as billed
rng = random.Random(SEED)


def month_end(m: date) -> date:
    nxt = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


# --------------------------------------------------------------------------
# entities
# --------------------------------------------------------------------------
orgs: list[dict] = []
projects: list[dict] = []
users: list[dict] = []
# plan per project-month: {project_id: {month: dict(users=[...], rpu, gbpr, ci_runs, ci_gbpr)}}
activity: dict[str, dict[date, dict]] = {}
subs: list[dict] = []

_ids = {"org": 0, "proj": 0, "user": 0}


def nid(kind: str) -> str:
    _ids[kind] += 1
    return f"{kind}_{_ids[kind]:05d}"


def new_org(name: str, plan: str, created: date, internal: bool = False) -> dict:
    o = {
        "org_id": nid("org"),
        "org_name": name,
        "created_at": datetime.combine(created, datetime.min.time()) + timedelta(hours=rng.randint(8, 20)),
        "is_internal": internal,
        "plan": plan,
    }
    orgs.append(o)
    return o


def new_users(org: dict, n: int, created: date) -> list[str]:
    out = []
    slug = org["org_name"].lower().split()[0].replace("(", "").replace(")", "")
    for _ in range(n):
        uid = nid("user")
        users.append(
            {
                "user_id": uid,
                "org_id": org["org_id"],
                "email": f"{uid}@{slug}.example",
                "created_at": datetime.combine(created, datetime.min.time()) + timedelta(hours=rng.randint(0, 23)),
            }
        )
        out.append(uid)
    return out


def new_project(org: dict, name: str, created: date) -> str:
    pid = nid("proj")
    projects.append(
        {
            "project_id": pid,
            "org_id": org["org_id"],
            "project_name": name,
            "created_at": datetime.combine(created, datetime.min.time()) + timedelta(hours=rng.randint(8, 20)),
        }
    )
    activity[pid] = {}
    return pid


def set_activity(pid, month, team_users, rpu, gbpr, ci_runs=0, ci_gbpr=0.0):
    activity[pid][month] = dict(users=list(team_users), rpu=rpu, gbpr=gbpr, ci_runs=ci_runs, ci_gbpr=ci_gbpr)


def steady(pid, team_users, start, end, rpu, gbpr, ci_runs=0, ci_gbpr=0.0, noise=0.04, drift=0.0):
    """Fill months [start, end] with small noise around a level."""
    for m in MONTHS:
        if start <= m <= end:
            k = (1 + drift) ** (M[m] - M[start])
            set_activity(
                pid,
                m,
                team_users,
                max(1, round(rpu * k * rng.uniform(1 - noise, 1 + noise))),
                gbpr * rng.uniform(1 - noise / 2, 1 + noise / 2),
                round(ci_runs * k * rng.uniform(1 - noise, 1 + noise)),
                ci_gbpr,
            )


def subscribe(org, plan, start, end=None, annual_commit=0.0, rate_per_gb=0.0):
    subs.append(
        {
            "subscription_id": f"sub_{len(subs) + 1:05d}",
            "org_id": org["org_id"],
            "plan": plan,
            "started_on": start,
            "ended_on": end,
            "annual_commit_usd": annual_commit,
            "rate_per_gb_usd": rate_per_gb,
        }
    )


FIRST, LAST = MONTHS[0], MONTHS[-1]

# ---------------- planted stories ----------------
# S1 Northwind Labs: new team in Oct 2026
o = new_org("Northwind Labs", "enterprise", date(2025, 3, 2))
subscribe(o, "enterprise", date(2025, 3, 1), None, 60000, 2.0)
u_support = new_users(o, 6, date(2025, 3, 2))
p = new_project(o, "support-bot", date(2025, 3, 3))
steady(p, u_support, FIRST, LAST, rpu=90, gbpr=3.5)
u_voice = new_users(o, 4, date(2026, 9, 24))
p = new_project(o, "voice-agent", date(2026, 9, 25))
steady(p, u_voice, OCT26, LAST, rpu=95, gbpr=3.8)

# S2 Quillstack: frequency growth
o = new_org("Quillstack", "pro", date(2025, 5, 10))
subscribe(o, "pro", date(2025, 5, 10))
u = new_users(o, 4, date(2025, 5, 10))
p = new_project(o, "rag-assistant", date(2025, 5, 11))
steady(p, u, FIRST, date(2026, 9, 1), rpu=40, gbpr=0.03)
steady(p, u, OCT26, LAST, rpu=120, gbpr=0.03)

# S3 Ferro AI: volume-per-run growth
o = new_org("Ferro AI", "pro", date(2025, 6, 1))
subscribe(o, "pro", date(2025, 6, 1))
u = new_users(o, 3, date(2025, 6, 1))
p = new_project(o, "code-review-agent", date(2025, 6, 2))
steady(p, u, FIRST, date(2026, 9, 1), rpu=50, gbpr=0.04)
steady(p, u, OCT26, LAST, rpu=50, gbpr=0.10)

# S4 Halcyon Health: churn masked by new team
o = new_org("Halcyon Health", "enterprise", date(2025, 1, 15))
subscribe(o, "enterprise", date(2025, 1, 1), None, 36000, 2.2)
u_tri = new_users(o, 5, date(2025, 1, 15))
p = new_project(o, "triage", date(2025, 1, 16))
steady(p, u_tri, FIRST, SEP26, rpu=80, gbpr=2.9)
u_cl = new_users(o, 5, date(2026, 9, 20))
p = new_project(o, "claims", date(2026, 9, 21))
steady(p, u_cl, OCT26, LAST, rpu=80, gbpr=2.9)

# S5 Orbital Freight: usage up inside commit
o = new_org("Orbital Freight", "enterprise", date(2025, 2, 1))
subscribe(o, "enterprise", date(2025, 2, 1), None, 120000, 2.0)
u = new_users(o, 8, date(2025, 2, 1))
p = new_project(o, "dispatch-copilot", date(2025, 2, 2))
steady(p, u, FIRST, date(2026, 8, 1), rpu=70, gbpr=6.25)
steady(p, u, SEP26, LAST, rpu=105, gbpr=6.25)

# S6 Kestrel Robotics: CI spike
o = new_org("Kestrel Robotics", "pro", date(2025, 4, 4))
subscribe(o, "pro", date(2025, 4, 4))
u = new_users(o, 3, date(2025, 4, 4))
p = new_project(o, "planner-evals", date(2025, 4, 5))
steady(p, u, FIRST, date(2026, 9, 1), rpu=30, gbpr=0.03, ci_runs=40, ci_gbpr=0.03)
steady(p, u, OCT26, LAST, rpu=30, gbpr=0.03, ci_runs=240, ci_gbpr=0.03)

# S7 Lumen Bank: project split by the same people
o = new_org("Lumen Bank", "enterprise", date(2025, 1, 5))
subscribe(o, "enterprise", date(2025, 1, 1), None, 48000, 2.0)
u = new_users(o, 6, date(2025, 1, 5))
p1 = new_project(o, "kyc-agent", date(2025, 1, 6))
steady(p1, u, FIRST, date(2026, 9, 1), rpu=80, gbpr=3.3)
p2 = new_project(o, "kyc-agent-evals", date(2026, 9, 29))
for m in (OCT26, LAST):
    set_activity(p1, m, u, round(80 * 0.55 * rng.uniform(0.97, 1.03)), 3.3)
    set_activity(p2, m, u[:5], round(80 * 0.45 * 6 / 5 * rng.uniform(0.97, 1.03)), 3.3)

# S8 Pinecrest: pause in Aug 2026, back in Sep 2026
o = new_org("Pinecrest", "pro", date(2025, 3, 20))
subscribe(o, "pro", date(2025, 3, 20))
u = new_users(o, 2, date(2025, 3, 20))
p = new_project(o, "listing-writer", date(2025, 3, 21))
steady(p, u, FIRST, date(2026, 7, 1), rpu=35, gbpr=0.03)
steady(p, u, SEP26, LAST, rpu=35, gbpr=0.03)

# S9 internal org
o = new_org("Platform (internal)", "enterprise", date(2024, 6, 1), internal=True)
subscribe(o, "enterprise", date(2024, 6, 1), None, 0, 0)
u = new_users(o, 12, date(2024, 6, 1))
for name in ("dogfood-evals", "release-gates"):
    p = new_project(o, name, date(2024, 6, 2))
    steady(p, u, FIRST, LAST, rpu=150, gbpr=0.6, ci_runs=400, ci_gbpr=0.2, drift=0.03)

# ---------------- background accounts ----------------
ADJ = ["Amber", "Bright", "Cobalt", "Delta", "Ember", "Fable", "Granite", "Harbor", "Iris", "Juniper",
       "Kite", "Lattice", "Mosaic", "Nimbus", "Onyx", "Prism", "Quartz", "Ridge", "Summit", "Tidal",
       "Umber", "Vector", "Willow", "Yarrow", "Zenith", "Atlas", "Beacon", "Cinder", "Drift", "Echo",
       "Falcon", "Glade", "Helix", "Indigo", "Jasper", "Keystone", "Lumen", "Meridian", "North", "Orbit"]
NOUN = ["Health", "Labs", "AI", "Systems", "Finance", "Logistics", "Learning", "Retail", "Legal", "Media"]
PROJ = ["chat-assistant", "search-rag", "summarizer", "agent-evals", "support-copilot", "doc-extract",
        "sql-agent", "voice-bot", "classifier", "onboarding-agent", "prod-logs", "eval-suite"]

used = {o["org_name"] for o in orgs}
for i in range(54):
    while True:
        name = f"{rng.choice(ADJ)} {rng.choice(NOUN)}"
        if name not in used:
            used.add(name)
            break
    plan = rng.choices(["free", "pro", "enterprise"], [0.35, 0.45, 0.20])[0]
    start_m = rng.choice(MONTHS[:12])
    o = new_org(name, plan, start_m - timedelta(days=rng.randint(0, 40)))
    if plan == "enterprise":
        pass  # subscription written below, once the account's expected consumption is known
    elif plan == "pro":
        subscribe(o, "pro", start_m)
    else:
        if rng.random() < 0.3:
            # D3: free -> pro upgrade; old row's ended_on == new row's started_on
            up = rng.choice([m for m in MONTHS if m > start_m] or [LAST]) + timedelta(days=rng.randint(3, 20))
            subscribe(o, "free", start_m, up)
            subscribe(o, "pro", up)
            o["plan"] = "pro"
        else:
            subscribe(o, "free", start_m)
    size = {"free": (1, 2), "pro": (2, 5), "enterprise": (5, 12)}[plan]
    gbpr = {"free": 0.01, "pro": 0.03, "enterprise": 2.5}[plan]
    expected_gb = 0.0
    churn_m = rng.choice(MONTHS[M[start_m] + 3:]) if rng.random() < 0.15 and M[start_m] + 3 < len(MONTHS) else None
    end_m = (churn_m - timedelta(days=1)).replace(day=1) if churn_m else LAST
    n_proj = rng.choices([1, 2, 3], [0.55, 0.3, 0.15])[0]
    team_users = new_users(o, rng.randint(*size), start_m)
    names = rng.sample(PROJ, n_proj)
    for j, pname in enumerate(names):
        ps = start_m if j == 0 else rng.choice([m for m in MONTHS if start_m < m <= end_m] or [start_m])
        if ps > end_m:
            continue
        p = new_project(o, pname, ps - timedelta(days=rng.randint(1, 6)))
        if j > 0 and rng.random() < 0.5:
            # a second project started by people already on the account (lineage should merge it)
            tu = rng.sample(team_users, max(1, math.ceil(len(team_users) * 0.7)))
        else:
            tu = new_users(o, rng.randint(*size), ps)
        ci = rng.choice([0, 0, 0, 20, 60]) if plan != "free" else 0
        rpu, g = rng.randint(15, 90), gbpr * rng.uniform(0.6, 1.6)
        steady(p, tu, ps, end_m, rpu=rpu, gbpr=g,
               ci_runs=ci, ci_gbpr=gbpr * 0.5, noise=0.12, drift=rng.uniform(-0.03, 0.06))
        if j == 0:
            expected_gb = len(tu) * rpu * g + ci * gbpr * 0.5
    if plan == "enterprise":
        rate = rng.choice([1.8, 2.0, 2.2, 2.5])
        commit = max(12000, round(expected_gb * rate * 12 * rng.uniform(1.0, 1.8) / 6000) * 6000)
        subscribe(o, "enterprise", date(start_m.year, start_m.month, 1), None, commit, rate)

# --------------------------------------------------------------------------
# usage events
# --------------------------------------------------------------------------
proj_org = {p["project_id"]: p["org_id"] for p in projects}
events: list[dict] = []
ev_n = 0


def rand_ts(m: date) -> datetime:
    days = (month_end(m) - m).days + 1
    return datetime.combine(m, datetime.min.time()) + timedelta(
        days=rng.randrange(days), seconds=rng.randrange(86400)
    )


def emit(pid, m, user_id, source, gb_mean):
    global ev_n
    ev_n += 1
    ts = rand_ts(m)
    late = rng.random() < 0.02  # D2
    received = ts + (timedelta(days=rng.uniform(1, 10)) if late else timedelta(seconds=rng.uniform(1, 90)))
    gbv = max(0.0005, rng.lognormvariate(math.log(gb_mean) - 0.08, 0.4))
    spans = max(1, int(gbv * 40000 * rng.uniform(0.8, 1.2)))
    kind = "experiment_run" if (source != "sdk_logs") else "log_batch"
    row = {
        "event_id": f"ev_{ev_n:08d}",
        "org_id": proj_org[pid],
        "project_id": pid,
        "user_id": user_id or "",
        "event_type": kind,
        "source": source,
        "processed_bytes": str(int(gbv * GB)),
        "span_count": str(spans),
        "score_count": str(spans * rng.choice([0, 1, 2, 3]) if kind == "experiment_run" else 0),
        "event_ts": ts.isoformat(sep=" ", timespec="seconds"),
        "received_at": received.isoformat(sep=" ", timespec="seconds"),
    }
    events.append(row)
    if rng.random() < 0.01:  # D1 redelivery
        dup = dict(row)
        dup["received_at"] = (received + timedelta(minutes=rng.randint(1, 240))).isoformat(sep=" ", timespec="seconds")
        events.append(dup)


for pid, months in activity.items():
    for m, a in months.items():
        for uid in a["users"]:
            n = max(0, round(rng.gauss(a["rpu"], a["rpu"] * 0.05)))
            for _ in range(n):
                emit(pid, m, uid, rng.choices(["ui", "sdk", "sdk_logs"], [0.3, 0.5, 0.2])[0], a["gbpr"])
        for _ in range(a["ci_runs"]):
            emit(pid, m, None, "ci", a["ci_gbpr"] or a["gbpr"])

rng.shuffle(events)

# --------------------------------------------------------------------------
# billing: invoice lines (what the billing system says was charged)
# --------------------------------------------------------------------------
PRO_FEE, PRO_INCLUDED_GB, PRO_OVERAGE = 249.0, 10.0, 3.0

org_month_gb: dict[tuple[str, date], float] = {}
seen = set()
for e in events:
    if e["event_id"] in seen:
        continue
    seen.add(e["event_id"])
    ts = datetime.fromisoformat(e["event_ts"])
    k = (e["org_id"], date(ts.year, ts.month, 1))
    org_month_gb[k] = org_month_gb.get(k, 0.0) + int(e["processed_bytes"]) / GB

lines: list[dict] = []
by_org_subs: dict[str, list[dict]] = {}
for s in subs:
    by_org_subs.setdefault(s["org_id"], []).append(s)
internal = {o["org_id"] for o in orgs if o["is_internal"]}

for org_id, ss in by_org_subs.items():
    if org_id in internal:
        continue
    consumed_this_contract_year = 0.0
    for m in MONTHS:
        # plan in force on the last day of the month (billing system rule)
        me = month_end(m)
        active = [s for s in ss if s["started_on"] <= me and (s["ended_on"] is None or s["ended_on"] > me)]
        if not active:
            continue
        s = active[-1]
        gb = org_month_gb.get((org_id, m), 0.0)
        inv = f"inv_{org_id[-5:]}_{m:%Y%m}"
        if s["plan"] == "pro":
            lines.append(dict(invoice_id=inv, org_id=org_id, invoice_month=m, line_type="platform_fee",
                              quantity=1, amount_usd=PRO_FEE))
            over = max(0.0, gb - PRO_INCLUDED_GB)
            if over > 0:
                lines.append(dict(invoice_id=inv, org_id=org_id, invoice_month=m, line_type="overage_gb",
                                  quantity=round(over, 3), amount_usd=round(over * PRO_OVERAGE, 2)))
        elif s["plan"] == "enterprise":
            if (m.month - s["started_on"].month) % 12 == 0 and m >= s["started_on"]:
                consumed_this_contract_year = 0.0
            lines.append(dict(invoice_id=inv, org_id=org_id, invoice_month=m, line_type="commit_installment",
                              quantity=1, amount_usd=round(s["annual_commit_usd"] / 12, 2)))
            before = consumed_this_contract_year
            consumed_this_contract_year += gb * s["rate_per_gb_usd"]
            over_usd = max(0.0, consumed_this_contract_year - max(before, s["annual_commit_usd"]))
            if over_usd > 0:
                lines.append(dict(invoice_id=inv, org_id=org_id, invoice_month=m, line_type="commit_overage",
                                  quantity=round(over_usd / s["rate_per_gb_usd"], 3), amount_usd=round(over_usd, 2)))

for i, l in enumerate(lines):
    l["invoice_line_id"] = f"il_{i + 1:06d}"

# --------------------------------------------------------------------------
# write
# --------------------------------------------------------------------------
CSV_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def write(name: str, rows: list[dict], cols: list[str]):
    path = CSV_DIR / f"{name}.csv"
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in cols})
    return path


tables = {
    "app_organizations": (orgs, ["org_id", "org_name", "created_at", "is_internal"]),
    "app_projects": (projects, ["project_id", "org_id", "project_name", "created_at"]),
    "app_users": (users, ["user_id", "org_id", "email", "created_at"]),
    "events_usage": (events, ["event_id", "org_id", "project_id", "user_id", "event_type", "source",
                              "processed_bytes", "span_count", "score_count", "event_ts", "received_at"]),
    "billing_subscriptions": (subs, ["subscription_id", "org_id", "plan", "started_on", "ended_on",
                                     "annual_commit_usd", "rate_per_gb_usd"]),
    "billing_invoice_lines": (lines, ["invoice_line_id", "invoice_id", "org_id", "invoice_month",
                                      "line_type", "quantity", "amount_usd"]),
}

if DB_PATH.exists():
    DB_PATH.unlink()
con = duckdb.connect(str(DB_PATH))
con.execute("create schema raw")
for name, (rows, cols) in tables.items():
    path = write(name, rows, cols)
    con.execute(f"create table raw.{name} as select * from read_csv('{path}', all_varchar=true, header=true)")
    print(f"raw.{name:<24} {con.execute(f'select count(*) from raw.{name}').fetchone()[0]:>9,} rows")
con.close()
