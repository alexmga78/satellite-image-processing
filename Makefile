# Every command the team uses (docs/PLAN.md, section 5). B owns this file.
#
#   make help     lists the commands
#   make setup    once per clone
#
# PYTHON picks the interpreter the venv is made from:  make setup PYTHON=python3.11
# PY replaces the venv's interpreter altogether:       make test PY=python3

VENV   ?= .venv
PYTHON ?= python3
ifeq ($(OS),Windows_NT)
PY     ?= $(VENV)/Scripts/python
else
PY     ?= $(VENV)/bin/python
endif

# make submit
MANIFEST  ?=
WINDOW    ?= 2048
EXECUTORS ?= 3
CORES     ?= 2
RUN_ID    ?=
# make bench
EXP       ?= e1
DRY_RUN   ?=
# make check-commits
RANGE     ?= HEAD

.DEFAULT_GOAL := help
.PHONY: help setup test fixture smoke doctor data-verify cluster-up cluster-down \
        cluster-status submit bench check-commits lint clean

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed -e 's/:.*## /|/' | \
	  awk -F'|' '{printf "  make %-15s %s\n", $$1, $$2}'

setup: ## Create .venv, install the packages, turn on the commit hooks
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install --quiet --upgrade pip
	$(PY) -m pip install -r requirements.txt -r requirements-dev.txt
	git config core.hooksPath .githooks
	@echo "setup done. Next: make test, then make doctor"

test: ## Unit tests on the synthetic fixture; needs no cloud access
	$(PY) -m pytest

fixture: ## Write the synthetic dataset to .fixture/
	@$(PY) -m tests.fixtures.make_fixture --out .fixture

smoke: fixture ## The whole pipeline on the fixture in Spark local mode; needs Java
	@rm -rf .smoke
	@PYSPARK_PYTHON="$$($(PY) -c 'import sys; print(sys.executable)')" \
	  $(PY) -m pipeline.ndvi.job --manifest .fixture/manifests/tier_04.json \
	    --window 128 --out .smoke --run-id smoke; \
	code=$$?; \
	if [ $$code -eq 3 ]; then \
	  echo "smoke: SKIPPED, pipeline.ndvi.job is still a stub (C · sprint 1)"; exit 0; \
	fi; \
	if [ $$code -ne 0 ]; then echo "smoke: FAILED"; exit $$code; fi; \
	$(PY) -m pipeline.common.contracts run-record .smoke/results/smoke.json && echo "smoke: OK"

doctor: ## Check tools, git identity, hooks and settings (cloud checks: B · sprint 1)
	@PY="$(PY)" sh infra/doctor.sh

data-verify: ## Check that every manifest and every file it names is in the bucket
	@$(PY) -m pipeline.data.ingest --verify

cluster-up: ## Create the cluster; it deletes itself when idle
	@PY="$(PY)" sh infra/cluster_up.sh

cluster-down: ## Delete the cluster
	@PY="$(PY)" sh infra/cluster_down.sh

cluster-status: ## Show whether a cluster is running
	@PY="$(PY)" sh infra/cluster_status.sh

submit: ## Submit one run: MANIFEST=<uri> WINDOW=2048 EXECUTORS=3 CORES=2 [RUN_ID=<id>]
	@PY="$(PY)" sh infra/submit.sh --manifest "$(MANIFEST)" --window "$(WINDOW)" \
	  --executors "$(EXECUTORS)" --cores "$(CORES)" --run-id "$(RUN_ID)"

bench: ## Run one experiment file: EXP=e1 [DRY_RUN=1]
	@$(PY) -m benchmarks.run_experiments --experiment "$(EXP)" $(if $(DRY_RUN),--dry-run)

check-commits: ## Fail on AI attribution or tool accounts: RANGE=origin/main..HEAD
	@sh .githooks/check-history "$(RANGE)"

lint: ## Style check with ruff; not part of the checks
	$(PY) -m ruff check .

clean: ## Remove local outputs and caches; keeps .venv and .env
	rm -rf .fixture .smoke .pytest_cache .ruff_cache spark-warehouse build
	find . -path ./$(VENV) -prune -o -name __pycache__ -type d -exec rm -rf {} +
