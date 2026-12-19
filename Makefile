PY  := .venv/bin/python
DBT := ../.venv/bin/dbt

.PHONY: setup data dbt prove eval-dry eval all site

setup:      ## Python env
	uv venv -q .venv && uv pip install -q --python $(PY) -r requirements.txt

data:       ## synthetic raw sources -> warehouse/bt.duckdb
	$(PY) generator/generate.py

dbt:        ## models, semantic layer and tests
	cd dbt && $(DBT) build --profiles-dir . && ../.venv/bin/mf validate-configs

prove:      ## show each guarded defect is really in the data
	$(PY) scripts/check_tests_can_fail.py

eval-dry:   ## print the golden answers (no model calls)
	$(PY) evals/run_eval.py --dry-run

eval:       ## agent eval, all three context conditions (calls the Claude API)
	$(PY) evals/run_eval.py

all: data dbt prove eval-dry

site:  ## export dashboard data to site/data.json (needs a built warehouse and an eval run)
	.venv/bin/python scripts/export_site_data.py
