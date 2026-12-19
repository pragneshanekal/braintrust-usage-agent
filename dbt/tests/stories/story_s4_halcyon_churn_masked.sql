-- S4: Halcyon's total barely moves in Oct-2026, but one team left and another started.
select * from {{ ref('fct_account_usage_bridge') }} b
join {{ ref('dim_organization') }} o using (org_id)
where o.org_name = 'Halcyon Health' and b.usage_month = '2026-10-01' and b.team_definition = 'project'
  and not (abs(b.end_gb - b.start_gb) < 0.1 * b.start_gb
           and b.churned_teams = 1 and b.new_teams = 1
           and b.churned_gb < -0.9 * b.start_gb)
