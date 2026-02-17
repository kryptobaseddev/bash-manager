.PHONY: run install dev build clean lint

VERSION := $(shell cat VERSION)

run:
	python3 app.py

install:
	./install.sh

dev:
	FLASK_DEBUG=1 python3 app.py

build:
	python3 -m build

clean:
	rm -rf dist/ build/ *.egg-info/ __pycache__/ bashrc_parser/__pycache__/ routes/__pycache__/

lint:
	python3 -m py_compile app.py
	python3 -m py_compile bashrc_parser/parser.py
	python3 -m py_compile bashrc_parser/models.py
	python3 -m py_compile bashrc_parser/writer.py
	python3 -m py_compile bashrc_parser/analyzer.py
	python3 -m py_compile bashrc_parser/secrets.py
	python3 -m py_compile routes/variables.py
	python3 -m py_compile routes/aliases.py
	python3 -m py_compile routes/path.py
	python3 -m py_compile routes/issues.py
	python3 -m py_compile routes/backup.py
	python3 -m py_compile routes/server.py
	@echo "All files compile OK"

version:
	@echo $(VERSION)
