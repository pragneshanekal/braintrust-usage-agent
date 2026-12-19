select
    p.project_id,
    p.org_id,
    p.project_name,
    p.created_at,
    l.first_usage_month,
    l.lineage_parent_project_id,
    l.lineage_shared_user_share,
    l.lineage_team_id,
    root.project_name as lineage_team_name
from {{ ref('stg_app__projects') }} p
left join {{ ref('int_project_lineage') }} l using (project_id)
left join {{ ref('stg_app__projects') }} root on root.project_id = l.lineage_team_id
