-- S3: Ferro AI's Oct-2026 growth is data per run.
select * from {{ ref('fct_account_usage_bridge') }} b
join {{ ref('dim_organization') }} o using (org_id)
where o.org_name = 'Ferro AI' and b.usage_month = '2026-10-01' and b.team_definition = 'project'
  and not (b.volume_effect_gb > 0.8 * (b.end_gb - b.start_gb))
