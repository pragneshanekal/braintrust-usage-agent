-- Grain: org x month (months with usage). active_users is distinct across
-- projects: a person on two projects counts once here, but once per team in
-- fct_team_month, so do not sum team-level active_users to get account users.
select
    e.org_id,
    e.usage_month,
    count(distinct e.user_id)                                         as active_users,
    count(distinct e.project_id)                                      as active_projects,
    count(*)                                                          as runs,
    sum(e.processed_gb)                                               as total_gb,
    coalesce(sum(e.processed_gb) filter (where not e.is_automated), 0) as human_gb,
    coalesce(sum(e.processed_gb) filter (where e.is_automated), 0)     as automated_gb,
    sum(e.score_count)                                                as scores,
    count(*) filter (where e.arrived_after_close)                     as late_events
from {{ ref('stg_events__usage') }} e
join {{ ref('stg_app__organizations') }} o using (org_id)
where not o.is_internal
  and e.usage_month between date '{{ var("window_start") }}' and date '{{ var("window_end") }}'
group by 1, 2
