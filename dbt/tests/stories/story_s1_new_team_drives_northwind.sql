-- S1: Northwind's Oct-2026 growth is mostly a new team.
select * from {{ ref('fct_account_usage_bridge') }} b
join {{ ref('dim_organization') }} o using (org_id)
where o.org_name = 'Northwind Labs' and b.usage_month = '2026-10-01' and b.team_definition = 'project'
  and not (b.new_teams = 1 and b.new_gb > 0.7 * (b.end_gb - b.start_gb))
