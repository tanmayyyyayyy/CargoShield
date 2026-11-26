.PHONY: setup sim eval demo test build typecheck

PY := $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)
PYTEST := $(shell if [ -x .venv/bin/pytest ]; then echo .venv/bin/pytest; else echo pytest; fi)
UVICORN := $(shell if [ -x .venv/bin/uvicorn ]; then echo .venv/bin/uvicorn; else echo uvicorn; fi)

setup:
	python3 -m venv .venv
	.venv/bin/pip install -r requirements.txt
	npm install

sim:
	$(PY) -m sim.simulator --scenario demo_drift --seed 1707 --trucks 1

eval:
	$(PY) eval/run_all.py

test:
	$(PYTEST) -v

demo:
	@echo "Starting CargoShield Gateway (http://127.0.0.1:8000) + Dashboard (http://localhost:5173)..."
	@trap 'kill 0' EXIT; \
	CARGOSHIELD_DEMO_LOOP=1 $(UVICORN) pipeline.gateway:app --host 127.0.0.1 --port 8000 & \
	sleep 1 && npm run dev

typecheck:
	npm run typecheck

build: typecheck
	npm run build
