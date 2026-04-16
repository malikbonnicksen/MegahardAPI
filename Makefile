.PHONY: install install-dev run test

install:
	python -m pip install -r requirements.txt

install-dev:
	python -m pip install -r requirements-dev.txt

run:
	python run_server.py

test:
	PYTHONDONTWRITEBYTECODE=1 pytest -q
