# Where did the usage come from?

An account-level usage bridge and an evaluated data agent for a usage-based
AI platform (eval runs, trace logging, scores). All data is synthetic; pricing
and plan shapes are illustrative.

An account whose usage grew 40% could have:

| What happened | What it means |
|---|---|
| a new team started building | the product is spreading inside the account |
| one team ran far more evals | deep use, concentrated in one team |
| one team left and another started | the total hides a lost team |
| usage rose inside a prepaid commit | no revenue change yet; renewal signal |
| CI pipelines ran more | machine traffic, not adoption |

This project answers **where an account's usage change came from**, encodes the
answer as governed metrics, and measures how well a data agent answers business
questions with and without those metrics.

```
generator/generate.py   seeded sources: orgs, projects, users, usage events, subscriptions, invoices
        │               with planted stories (S1–S9) and planted source defects (D1–D3)
        ▼
dbt (duckdb)            staging → team lineage → team-month fact → account bridge, revenue
        │               20 data tests + 8 story tests
        ▼
MetricFlow              semantic models and ~30 metrics (usage, bridge, effects, revenue)
        ▼
agent/agent.py          Claude with tools, in three context conditions
        ▼
evals/run_eval.py       31 golden questions, scored per condition (Braintrust experiments)
```

## The model

**"Team" is not in the data.** Two definitions are modeled and kept side by side:
`project` (each project is a team, the default) and `lineage` (a new project
started mostly by people from an existing project inherits its team). A project
split by the same people is a new team under one and not the other; the
difference is a finding, not noise.

**The bridge.** Per account per month:
`end = start + new + reactivated + expansion + contraction + churned`,
built from a `team × month` fact that includes the month a team stops.

**Why a continuing team changed.** Human usage = people × runs per person ×
data per run. A log-mean (LMDI) split divides the change exactly into
`user_effect + frequency_effect + volume_effect`; automated usage is its own
`automation_effect`. A test checks the parts add up on every row.

**Usage is not revenue.** `fct_org_month_revenue` keeps invoiced revenue,
consumption value at the contract rate, commit drawdown and projected overage
apart, and recomputes every invoice from usage and contract terms.

Definitions and edge-case decisions: [docs/definitions.md](docs/definitions.md).

## Tests that can fail

Each test guards something that is really in its input, and
`make prove` shows it:

- D1 the event pipeline re-delivers events (same `event_id`)
- D2 late events arrive after their month closed
- D3 a plan change writes `ended_on = next started_on`, so a `BETWEEN` join fans out
- the internal org's usage is in the raw stream
- team-level active users double count people on two projects
- `fct_team_month` holds every row once per team definition

Cross-artifact checks compare independently built numbers: the team bridge
must land on the account total built straight from events, and every invoice
must match the charge recomputed from usage and contract terms.

Story tests check each planted account is recovered: Northwind's growth is a
new team, Quillstack's is runs per person, Ferro's is data per run, Kestrel's
is automation, Halcyon's flat total hides a churned team, Orbital's usage rose
inside its commit, Lumen's split depends on the team definition, Pinecrest
paused and returned.

## The agent and its evals

The same agent runs with three levels of context:

| Condition | Tools and context |
|---|---|
| `raw` | raw landing tables + read-only SQL |
| `semantic` | governed metrics (MetricFlow) + SQL over the marts |
| `semantic_docs` | `semantic` + the written definitions |

Every answer ends in a structured `submit_answer` (value or label, metrics and
SQL used, or a clarifying question). The 31 questions cover usage, the bridge,
growth drivers, revenue, and questions that need a clarifying question (for
example "which account grew the most?" has a different answer in GB and in USD).
Expected values are computed from the marts at eval time, not typed in.

Scores: `correct` (right number within 1%, right label, or a clarifying
question when one is needed), `clarification`, and `governed_metrics` (whether
the answer went through the semantic layer).

## Run it

```bash
make setup
make all          # data, dbt build + tests, defect proof, golden answers
make eval         # calls the Claude API; set BRAINTRUST_API_KEY to log experiments
```

Put keys in a `.env` file at the repo root (see `.env.example`; it is gitignored and loaded on startup)
or export them in your shell. Without `BRAINTRUST_API_KEY` the eval runs locally and writes `evals/results/`.
Ask one question:

```bash
.venv/bin/python agent/agent.py "What drove Kestrel Robotics' growth in October 2026?" --condition semantic_docs
```
