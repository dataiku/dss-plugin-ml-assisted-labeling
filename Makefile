# Makefile variables set automatically
plugin_id=`cat plugin.json | python -c "import sys, json; print(str(json.load(sys.stdin)['id']).replace('/',''))"`
plugin_version=`cat plugin.json | python -c "import sys, json; print(str(json.load(sys.stdin)['version']).replace('/',''))"`
archive_file_name="dss-plugin-${plugin_id}-${plugin_version}.zip"
remote_url=`git config --get remote.origin.url`
last_commit_id=`git rev-parse HEAD`


plugin:
	@git cat-file -e HEAD:plugin.json 2>/dev/null && \
		git diff --quiet HEAD -- plugin.json || \
		(echo "Commit plugin.json before packaging"; exit 1)
	@echo "[START] Archiving plugin to dist/ folder..."
	@cat plugin.json | json_pp > /dev/null
	@rm -rf dist
	@mkdir dist
	@git archive -v -9 --format zip -o dist/${archive_file_name} HEAD
	@zip --delete dist/${archive_file_name} "tests/*"
	@set -e; tmp=$$(mktemp -d); trap 'rm -rf "$$tmp"' EXIT; \
		echo "{\"remote_url\":\"${remote_url}\",\"last_commit_id\":\"${last_commit_id}\"}" > "$$tmp/release_info.json"; \
		archive="$(CURDIR)/dist/"${archive_file_name}; \
		(cd "$$tmp" && zip -u "$$archive" release_info.json)
	@echo "[SUCCESS] Archiving plugin to dist/ folder: Done!"

PYTHON ?= python3

define run_tests
	@set -e; tmp=$$(mktemp -d); trap 'rm -rf "$$tmp"' EXIT; \
		$(PYTHON) -m venv "$$tmp"; \
		"$$tmp/bin/python" -m pip install --upgrade pip; \
		"$$tmp/bin/python" -m pip install -r $(1); \
		PATH="$$tmp/bin:$$PATH" PYTHONPATH="$(CURDIR)/python-lib$${PYTHONPATH:+:$$PYTHONPATH}" \
			"$$tmp/bin/python" -m pytest -p no:pytest_plugin $(2) --alluredir=tests/allure_report
endef

.PHONY: plugin tests unit-tests integration-tests integration-refresh-test integration-browser-test dist-clean

unit-tests:
	@$(PYTHON) -c 'import json, sys; v = "PYTHON{}{}".format(*sys.version_info[:2]); accepted = json.load(open("code-env/python/desc.json"))["acceptedPythonInterpreters"]; print("Python version {} is {}in acceptedPythonInterpreters".format(v, "" if v in accepted else "not ")); sys.exit(v not in accepted)'
	$(call run_tests,tests/python/unit/requirements.txt,tests --ignore=tests/python/integration)

integration-tests:
	$(call run_tests,tests/python/integration/requirements.txt,tests/python/integration --ignore=tests/python/integration/test_refresh_fixture.py --ignore=tests/python/integration/test_browser_history.py)

integration-refresh-test:
	$(call run_tests,tests/python/integration/requirements.txt,tests/python/integration/test_refresh_fixture.py)

integration-browser-test:
	$(call run_tests,tests/python/integration/browser-requirements.txt,tests/python/integration/test_browser_history.py)

tests: unit-tests integration-tests

dist-clean:
	rm -rf dist
