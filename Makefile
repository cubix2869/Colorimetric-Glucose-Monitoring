PY ?= python3

.PHONY: setup data train test api web web-test bench external all

setup:            ## install Python and web dependencies
	$(PY) -m pip install -e ".[dev,boost,export]"
	cd apps/web && npm install

data:             ## ingest + audit original spreadsheet, reproduce baseline
	$(PY) -m ml.preprocessing.ingest_original
	$(PY) -m ml.training.baseline

train: data       ## model comparison, uncertainty, registry, exports
	$(PY) -m ml.training.compare
	$(PY) -m ml.training.register
	$(PY) -m scripts.build_web_data

test:
	$(PY) -m pytest

bench:            ## scanner robustness benchmark on synthetic scenes
	$(PY) -m vision.benchmark.scanner

external:         ## analyse the Castelblanco external glucose data (download it first, see docs/research/datasets.md)
	$(PY) -m ml.evaluation.castelblanco

api:
	$(PY) -m uvicorn backend.api.main:app --reload --port 8000

web:
	cd apps/web && npm run dev

web-test:
	cd apps/web && npm test && npx playwright test --trace off

all: train test
