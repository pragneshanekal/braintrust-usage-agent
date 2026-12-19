-- S7: Lumen's Oct-2026 project split is a new team under team = project and
-- no new team under team = lineage.
select o.org_name from {{ ref('dim_organization') }} o
join {{ ref('fct_account_usage_bridge') }} p on p.org_id = o.org_id and p.team_definition = 'project' and p.usage_month = '2026-10-01'
join {{ ref('fct_account_usage_bridge') }} l on l.org_id = o.org_id and l.team_definition = 'lineage' and l.usage_month = '2026-10-01'
where o.org_name = 'Lumen Bank' and not (p.new_teams = 1 and l.new_teams = 0)
