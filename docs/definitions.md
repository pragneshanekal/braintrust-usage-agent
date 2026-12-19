# Metric definitions and modeling decisions

These definitions are the contract between Finance, Product and GTM. The
semantic layer (`dbt/models/semantic/`) encodes them; this page explains the
choices behind them.

## Entities

- **Account / organization / customer**: the billing customer (`org_id`).
  The platform's own internal org is excluded from every metric.
- **Project**: a workspace inside an account where experiments and logs live.
- **Team**: not recorded by the product. Two definitions are modeled:
  - `project` (the default): each project is a team.
  - `lineage`: a new project inherits an existing project's team when at least
    half of its first-month users were active on that project in the prior
    three months. A project split by the same people is then the same team.
  Metrics without a suffix use `project`; `_lineage` metrics use `lineage`.

## Usage

- **Usage** is processed data in GB (`usage_gb`), where 1 GB = 10^9 bytes (decimal,
  the unit billing uses; not 1024^3), deduplicated by `event_id`,
  attributed to the month the work happened (`event_ts`), not the month the
  event arrived. A late event restates its own month.
- **Automated usage** has no user (API key, CI pipelines, scheduled jobs). It
  is billed like any usage but is not a sign of wider adoption.
- **Active users** are distinct people with a run in the month. A person on two
  projects counts once for the account. Never add team-level active users.

## The usage bridge (month over month, per account)

`end = start + new + reactivated + expansion + contraction + churned`

| Status | Meaning |
|---|---|
| new | a team's first active month |
| reactivated | active now, inactive last month, active at some point before |
| expansion / contraction | active both months, usage up / down more than 5% |
| flat | active both months, within ±5% (its change still counts in expansion/contraction GB) |
| churned | active last month, no usage this month (a one-month pause counts) |

For teams active in both months the change is split exactly into:
`user_effect` (more or fewer people) + `frequency_effect` (runs per person) +
`volume_effect` (data per run) + `automation_effect` (automated usage). The
first three use a log-mean split of human usage, so they add up exactly.

The first month of history (2025-07) has no prior month and no bridge.

## Revenue

- **Invoiced revenue** is what the billing system charged: Pro platform fees
  and overage, enterprise commit installments and commit overage.
- **Consumption value** is enterprise usage priced at the contract rate. It
  draws down the annual commit. It is not revenue.
- **Commit used share** is contract-year-to-date consumption value divided by
  the annual commit. Contract years start in the subscription's start month.
- **Projected overage** is the contract-year run rate times 12 minus the
  commit, floored at zero. Not additive across months.
- Pro plan (illustrative terms): $249 per month including 10 GB, then $3/GB.

## Questions that need a choice before they have one answer

- "Growth", "size", "biggest", "how much is X worth" without a measure: usage
  (GB) and revenue (USD) can rank accounts differently. Ask which one.
- A period like "last month" or "recently" when the asker has not given one:
  data runs through 2026-11-30; ask, or state the month you used.
