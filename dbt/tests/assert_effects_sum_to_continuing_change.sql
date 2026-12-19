-- The user/frequency/volume/automation split must add up exactly to the change
-- of every continuing team (log-mean weights make it exact; a wrong ratio
-- definition breaks it).
select team_month_key, delta_gb,
       user_effect_gb + frequency_effect_gb + volume_effect_gb + automation_effect_gb as effects
from {{ ref('fct_team_month') }}
where status in ('expansion', 'contraction', 'flat')
  and abs(delta_gb - (user_effect_gb + frequency_effect_gb + volume_effect_gb + automation_effect_gb)) > 0.001
