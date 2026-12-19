-- Grain: team_definition x team_id x month. One row for every month a team
-- is active, plus one row for the month it stops (status = churned).
-- ALWAYS filter team_definition: every unit of usage appears once per
-- definition, so summing across both double counts.
with act as (
    select * from {{ ref('int_team_month_activity') }}
),
teams as (
    select team_definition, team_id, org_id, min(usage_month) as first_month
    from act
    group by 1, 2, 3
),
spine as (
    select t.team_definition, t.team_id, t.org_id, cast(m.month as date) as usage_month
    from teams t,
         range(t.first_month, date '{{ var("window_end") }}' + interval 1 day, interval 1 month) m(month)
),
filled as (
    select
        s.team_definition, s.team_id, s.org_id, s.usage_month,
        coalesce(a.active_users, 0)   as active_users,
        coalesce(a.human_runs, 0)     as human_runs,
        coalesce(a.human_gb, 0)       as human_gb,
        coalesce(a.automated_runs, 0) as automated_runs,
        coalesce(a.automated_gb, 0)   as automated_gb,
        coalesce(a.total_gb, 0)       as total_gb,
        coalesce(a.scores, 0)         as scores
    from spine s
    left join act a using (team_definition, team_id, org_id, usage_month)
),
lagged as (
    select
        *,
        lag(active_users, 1, 0) over w  as prev_active_users,
        lag(human_runs, 1, 0)   over w  as prev_human_runs,
        lag(human_gb, 1, 0)     over w  as prev_human_gb,
        lag(automated_gb, 1, 0) over w  as prev_automated_gb,
        lag(total_gb, 1, 0)     over w  as prev_total_gb,
        coalesce(sum(case when total_gb > 0 then 1 else 0 end) over (
            partition by team_definition, team_id order by usage_month
            rows between unbounded preceding and 1 preceding), 0) > 0 as was_active_before
    from filled
    window w as (partition by team_definition, team_id order by usage_month)
),
classified as (
    select
        *,
        total_gb - prev_total_gb as delta_gb,
        case
            when usage_month = date '{{ var("window_start") }}'            then 'baseline'
            when total_gb > 0 and prev_total_gb > 0 then
                case
                    when total_gb - prev_total_gb >  {{ var('flat_band') }} * prev_total_gb then 'expansion'
                    when total_gb - prev_total_gb < -{{ var('flat_band') }} * prev_total_gb then 'contraction'
                    else 'flat'
                end
            when total_gb > 0 and not was_active_before                      then 'new'
            when total_gb > 0                                                 then 'reactivated'
            when prev_total_gb > 0                                            then 'churned'
        end as status
    from lagged
),
decomposed as (
    select
        *,
        -- log-mean weight for the exact multiplicative split of human usage
        case
            when human_gb > 0 and prev_human_gb > 0 and human_gb <> prev_human_gb
                then (human_gb - prev_human_gb) / (ln(human_gb) - ln(prev_human_gb))
            else human_gb
        end as lmdi_weight,
        human_gb > 0 and prev_human_gb > 0 and active_users > 0 and prev_active_users > 0 as can_split
    from classified
    where status is not null
)
select
    team_definition || ':' || team_id || ':' || strftime(usage_month, '%Y-%m') as team_month_key,
    d.team_definition,
    d.team_id,
    p.project_name                                                  as team_name,
    d.org_id,
    d.usage_month,
    d.status,
    d.active_users,
    d.human_runs,
    d.automated_runs,
    d.human_gb,
    d.automated_gb,
    d.total_gb,
    d.prev_total_gb,
    d.delta_gb,
    d.scores,
    -- bridge components (sum to delta_gb on every non-baseline row)
    case when status = 'new'         then total_gb else 0 end      as new_gb,
    case when status = 'reactivated' then total_gb else 0 end      as reactivated_gb,
    case when status = 'churned'     then -prev_total_gb else 0 end as churned_gb,
    case when status in ('expansion', 'contraction', 'flat') and delta_gb > 0 then delta_gb else 0 end as expansion_gb,
    case when status in ('expansion', 'contraction', 'flat') and delta_gb < 0 then delta_gb else 0 end as contraction_gb,
    -- why a continuing team changed (sum to delta_gb on continuing rows)
    case when status in ('expansion', 'contraction', 'flat') then
        case when can_split then lmdi_weight * ln(active_users / prev_active_users)
             else human_gb - prev_human_gb end
    else 0 end                                                      as user_effect_gb,
    case when status in ('expansion', 'contraction', 'flat') and can_split then
        lmdi_weight * ln((human_runs::double / active_users) / (prev_human_runs::double / prev_active_users))
    else 0 end                                                      as frequency_effect_gb,
    case when status in ('expansion', 'contraction', 'flat') and can_split then
        lmdi_weight * ln((human_gb / human_runs) / (prev_human_gb / prev_human_runs))
    else 0 end                                                      as volume_effect_gb,
    case when status in ('expansion', 'contraction', 'flat') then automated_gb - prev_automated_gb
    else 0 end                                                      as automation_effect_gb
from decomposed d
join {{ ref('stg_app__projects') }} p on p.project_id = d.team_id
