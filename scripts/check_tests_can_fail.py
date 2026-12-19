"""Show that every defect the dbt tests guard against is really in the data.

A test that passes on data with no defect proves nothing. For each guard,
this runs the naive version of the logic (what a model would do without the
fix) and checks that it goes wrong on this data.
"""

from pathlib import Path

import duckdb

DB = Path(__file__).resolve().parents[1] / "warehouse" / "bt.duckdb"
con = duckdb.connect(str(DB), read_only=True)

checks = {
    "D1 raw event_id repeats (unique test on stg would fail without dedup)": """
        select count(*) from (select event_id from raw.events_usage group by 1 having count(*) > 1)
    """,
    "D1 org-months whose usage would be overstated without dedup": """
        with naive as (
            select org_id, date_trunc('month', cast(event_ts as timestamp))::date m,
                   sum(cast(processed_bytes as bigint)) / 1e9 gb
            from raw.events_usage group by 1, 2
        )
        select count(*) from naive n
        join marts.fct_org_month f on f.org_id = n.org_id and f.usage_month = n.m
        where n.gb - f.total_gb > 0.001
    """,
    "D2 events whose arrival month differs from their event month": """
        select count(*) from staging.stg_events__usage
        where date_trunc('month', received_at) <> date_trunc('month', event_ts)
    """,
    "D3 org-days matched by two subscriptions under an inclusive BETWEEN join": """
        select count(*) from staging.stg_billing__subscriptions a
        join staging.stg_billing__subscriptions b
          on a.org_id = b.org_id and a.subscription_id < b.subscription_id
         and a.valid_from <= b.valid_to and b.valid_from <= a.valid_to
    """,
    "internal org events present in raw (exclusion test would fail without the filter)": """
        select count(*) from raw.events_usage e
        join raw.app_organizations o using (org_id) where o.is_internal = 'True'
    """,
    "team-level active users that double count account users if summed (Lumen Oct-2026)": """
        select sum(t.active_users) - max(o.active_users)
        from marts.fct_team_month t
        join marts.fct_org_month o on o.org_id = t.org_id and o.usage_month = t.usage_month
        join marts.dim_organization d on d.org_id = t.org_id
        where d.org_name = 'Lumen Bank' and t.usage_month = '2026-10-01' and t.team_definition = 'project'
    """,
    "rows that double count if fct_team_month is summed without a team_definition filter": """
        select count(*) from marts.fct_team_month where team_definition = 'lineage'
    """,
}

ok = True
for name, sql in checks.items():
    n = con.execute(sql).fetchone()[0] or 0
    flag = "present" if n > 0 else "MISSING"
    ok &= n > 0
    print(f"  [{flag:>7}] {n:>7,.0f}  {name}")

print("\nevery guarded defect is present" if ok else "\nsome guards protect against nothing on this data")
raise SystemExit(0 if ok else 1)
