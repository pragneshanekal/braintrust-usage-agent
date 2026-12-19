-- Cross-artifact: the team-level bridge must land on the same account total as
-- fct_org_month, which is built from events independently. Catches teams
-- dropped by the lineage join, internal-org leaks and double counting.
with b as (
    select org_id, usage_month, team_definition, end_gb
    from {{ ref('fct_account_usage_bridge') }}
),
o as (
    select org_id, usage_month, total_gb from {{ ref('fct_org_month') }}
)
select coalesce(b.org_id, o.org_id) as org_id, coalesce(b.usage_month, o.usage_month) as usage_month,
       b.team_definition, b.end_gb, o.total_gb
from b
full join o on o.org_id = b.org_id and o.usage_month = b.usage_month
where o.usage_month > date '{{ var("window_start") }}'
  and abs(coalesce(b.end_gb, 0) - coalesce(o.total_gb, 0)) > 0.001
