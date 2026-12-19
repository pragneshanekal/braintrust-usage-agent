-- S8: Pinecrest stops in Aug-2026 and returns in Sep-2026 (reactivated, not new).
select o.org_name from {{ ref('dim_organization') }} o
join {{ ref('fct_account_usage_bridge') }} a on a.org_id = o.org_id and a.team_definition = 'project' and a.usage_month = '2026-08-01'
join {{ ref('fct_account_usage_bridge') }} s on s.org_id = o.org_id and s.team_definition = 'project' and s.usage_month = '2026-09-01'
where o.org_name = 'Pinecrest' and not (a.churned_teams = 1 and s.reactivated_teams = 1 and s.new_teams = 0)
