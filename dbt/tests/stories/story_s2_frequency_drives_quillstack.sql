-- S2: Quillstack's Oct-2026 growth is runs per person, not people or data per run.
select * from {{ ref('fct_account_usage_bridge') }} b
join {{ ref('dim_organization') }} o using (org_id)
where o.org_name = 'Quillstack' and b.usage_month = '2026-10-01' and b.team_definition = 'project'
  and not (b.frequency_effect_gb > 0.8 * (b.end_gb - b.start_gb) and b.new_teams = 0)
