.PHONY: eval test

VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

$(VENV)/bin/python:
	python3 -m venv $(VENV)
	$(PIP) install -r backend/requirements.txt

eval: $(VENV)/bin/python
	PYTHONPATH=backend $(PY) eval/run_eval.py

test: $(VENV)/bin/python
	$(PIP) install -q -r backend/requirements-dev.txt
	PYTHONPATH=backend $(PY) -m pytest -q backend/tests
