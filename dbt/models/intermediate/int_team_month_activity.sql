-- Usage per team per month, for both team definitions. Built from events
-- (not from project-month rollups) so active_users is a true distinct count
-- when a lineage team spans several projects.
with ev as (
    select e.*, l.lineage_team_id
    from {{ ref('stg_events__usage') }} e
    join {{ ref('int_project_lineage') }} l using (project_id)
    join {{ ref('stg_app__organizations') }} o on o.org_id = e.org_id
    where not o.is_internal
      and e.usage_month between date '{{ var("window_start") }}' and date '{{ var("window_end") }}'
),
both_defs as (
    select 'project' as team_definition, project_id as team_id, * exclude (lineage_team_id) from ev
    union all
    select 'lineage' as team_definition, lineage_team_id as team_id, * exclude (lineage_team_id) from ev
)
select
    team_definition,
    team_id,
    org_id,
    usage_month,
    count(distinct user_id)                                        as active_users,
    count(*) filter (where not is_automated)                       as human_runs,
    coalesce(sum(processed_gb) filter (where not is_automated), 0) as human_gb,
    count(*) filter (where is_automated)                           as automated_runs,
    coalesce(sum(processed_gb) filter (where is_automated), 0)     as automated_gb,
    sum(processed_gb)                                              as total_gb,
    sum(score_count)                                               as scores
from both_defs
group by 1, 2, 3, 4
