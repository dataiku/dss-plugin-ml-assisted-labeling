"""Validate the Jenkins DSS instance configuration."""

import json

import pytest

import conftest


def test_selects_requested_url_regardless_of_entry_name(tmp_path, monkeypatch):
    config = tmp_path / "instances.json"
    target = {"url": "http://target/", "users": {"admin": "test-key"}}
    config.write_text(json.dumps({"DSS14": target, "other": {"url": "http://other/"}}))
    monkeypatch.setenv("PLUGIN_INTEGRATION_TEST_INSTANCE", str(config))
    monkeypatch.setenv("PLUGIN_TEST_DSS_URL", "http://target")
    assert conftest.selected_instance() == ("DSS14", target)


@pytest.mark.parametrize("contents", ["invalid json", "[]", '{"target": {"url": "http://target/", "users": {}}}'])
def test_invalid_jenkins_instance_config_fails(tmp_path, monkeypatch, contents):
    config = tmp_path / "instances.json"
    config.write_text(contents)
    monkeypatch.setenv("PLUGIN_INTEGRATION_TEST_INSTANCE", str(config))
    monkeypatch.setenv("PLUGIN_TEST_DSS_URL", "http://target")
    with pytest.raises(pytest.fail.Exception, match="Invalid Jenkins instance configuration"):
        conftest.selected_instance()


def test_missing_jenkins_instance_config_fails(monkeypatch):
    monkeypatch.delenv("PLUGIN_INTEGRATION_TEST_INSTANCE", raising=False)
    with pytest.raises(pytest.fail.Exception, match="Set PLUGIN_INTEGRATION_TEST_INSTANCE"):
        conftest.selected_instance()


def test_missing_target_url_fails(monkeypatch):
    monkeypatch.setenv("PLUGIN_INTEGRATION_TEST_INSTANCE", "unused.json")
    monkeypatch.delenv("PLUGIN_TEST_DSS_URL", raising=False)
    with pytest.raises(pytest.fail.Exception, match="Set PLUGIN_TEST_DSS_URL"):
        conftest.selected_instance()


@pytest.mark.parametrize("entries", [{}, {"one": {"url": "http://target/"}, "two": {"url": "http://target"}}])
def test_requires_unique_url_match(tmp_path, monkeypatch, entries):
    config = tmp_path / "instances.json"
    config.write_text(json.dumps(entries))
    monkeypatch.setenv("PLUGIN_INTEGRATION_TEST_INSTANCE", str(config))
    monkeypatch.setenv("PLUGIN_TEST_DSS_URL", "http://target")
    with pytest.raises(pytest.fail.Exception, match="must uniquely match"):
        conftest.selected_instance()
