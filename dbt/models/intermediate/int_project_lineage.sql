-- "Team" is not recorded anywhere. Two definitions are modeled:
--   project : every project is its own team
--   lineage : a new project whose first-month users mostly came from an
--             existing project in the same org (active there in the prior
--             3 months) inherits that project's team. Chains resolve to the
--             root project.
with ev as (
    select e.*
    from {{ ref('stg_events__usage') }} e
),
first_month as (
    select project_id, org_id, min(usage_month) as first_month
    from ev
    group by 1, 2
),
first_users as (
    select distinct f.project_id, f.org_id, f.first_month, e.user_id
    from first_month f
    join ev e on e.project_id = f.project_id and e.usage_month = f.first_month
    where e.user_id is not null
),
first_user_counts as (
    select project_id, count(*) as n_first_users
    from first_users
    group by 1
),
prior_activity as (
    select distinct project_id, org_id, usage_month, user_id
    from ev
    where user_id is not null
),
overlap as (
    select
        fu.project_id,
        pa.project_id                     as candidate_parent_id,
        count(distinct fu.user_id)        as shared_users
    from first_users fu
    join prior_activity pa
      on pa.org_id = fu.org_id
     and pa.user_id = fu.user_id
     and pa.project_id <> fu.project_id
     and pa.usage_month >= fu.first_month - interval 3 month
     and pa.usage_month <  fu.first_month
    join first_month pf
      on pf.project_id = pa.project_id
     and pf.first_month < fu.first_month
    group by 1, 2
),
best_parent as (
    select
        o.project_id,
        o.candidate_parent_id             as parent_project_id,
        o.shared_users / c.n_first_users  as shared_user_share
    from overlap o
    join first_user_counts c using (project_id)
    join first_month pf on pf.project_id = o.candidate_parent_id
    where o.shared_users / c.n_first_users >= {{ var('lineage_min_user_share') }}
    qualify row_number() over (
        partition by o.project_id
        order by o.shared_users desc, pf.first_month, o.candidate_parent_id
    ) = 1
),
recursive_root as (
    with recursive walk(project_id, ancestor_id, depth) as (
        select project_id, project_id, 0 from first_month
        union all
        select w.project_id, b.parent_project_id, w.depth + 1
        from walk w
        join best_parent b on b.project_id = w.ancestor_id
        where w.depth < 20
    )
    select project_id, ancestor_id as lineage_team_id
    from walk
    qualify row_number() over (partition by project_id order by depth desc) = 1
)
select
    f.project_id,
    f.org_id,
    f.first_month                          as first_usage_month,
    b.parent_project_id                    as lineage_parent_project_id,
    b.shared_user_share                    as lineage_shared_user_share,
    r.lineage_team_id
from first_month f
left join best_parent b using (project_id)
join recursive_root r using (project_id)
