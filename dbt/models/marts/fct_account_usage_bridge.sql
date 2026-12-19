-- Grain: org x team_definition x month (excludes the first window month,
-- which has no prior month to bridge from).
-- end_gb = start_gb + new_gb + reactivated_gb + expansion_gb + contraction_gb + churned_gb
select
    org_id,
    team_definition,
    usage_month,
    sum(prev_total_gb)                                         as start_gb,
    sum(new_gb)                                                as new_gb,
    sum(reactivated_gb)                                        as reactivated_gb,
    sum(expansion_gb)                                          as expansion_gb,
    sum(contraction_gb)                                        as contraction_gb,
    sum(churned_gb)                                            as churned_gb,
    sum(total_gb)                                              as end_gb,
    sum(user_effect_gb)                                        as user_effect_gb,
    sum(frequency_effect_gb)                                   as frequency_effect_gb,
    sum(volume_effect_gb)                                      as volume_effect_gb,
    sum(automation_effect_gb)                                  as automation_effect_gb,
    count(*) filter (where status = 'new')                     as new_teams,
    count(*) filter (where status = 'reactivated')             as reactivated_teams,
    count(*) filter (where status = 'churned')                 as churned_teams,
    count(*) filter (where status <> 'churned')                as active_teams
from {{ ref('fct_team_month') }}
where status <> 'baseline'
group by 1, 2, 3
