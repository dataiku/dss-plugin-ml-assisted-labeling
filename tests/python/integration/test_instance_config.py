"""Validate the Jenkins DSS instance configuration."""

import json

import pytest

import conftest


def test_jenkins_instance_config_is_used(tmp_path, monkeypatch):
    config = tmp_path / "instances.json"
    config.write_text(json.dumps({"DSS14": {"url": "http://localhost:1400", "users": {"admin": "test-key"}}}))
    monkeypatch.setenv("PLUGIN_INTEGRATION_TEST_INSTANCE", str(config))
    monkeypatch.setattr(conftest.dataikuapi, "DSSClient", lambda url, api_key: (url, api_key))
    assert conftest.selected_instance() == ("DSS14", {"url": "http://localhost:1400", "users": {"admin": "test-key"}})


@pytest.mark.parametrize("contents", ["invalid json", "{}", '{"DSS14": {"url": "", "users": {"admin": "key"}}}'])
def test_invalid_jenkins_instance_config_fails(tmp_path, monkeypatch, contents):
    config = tmp_path / "instances.json"
    config.write_text(contents)
    monkeypatch.setenv("PLUGIN_INTEGRATION_TEST_INSTANCE", str(config))
    with pytest.raises(pytest.fail.Exception, match="Invalid Jenkins instance configuration"):
        conftest.selected_instance()


def test_missing_jenkins_instance_config_fails(monkeypatch):
    monkeypatch.delenv("PLUGIN_INTEGRATION_TEST_INSTANCE", raising=False)
    with pytest.raises(pytest.fail.Exception, match="Set PLUGIN_INTEGRATION_TEST_INSTANCE"):
        conftest.selected_instance()


def test_selects_only_the_requested_dss(tmp_path, monkeypatch):
    config = tmp_path / "instances.json"
    shared = {"url": "http://shared/", "users": {"admin": "shared-key"}}
    dedicated = {"url": "http://dedicated/", "users": {"admin": "dedicated-key"}}
    config.write_text(json.dumps({"DSS14": shared, "DSS15": dedicated}))
    monkeypatch.setenv("PLUGIN_INTEGRATION_TEST_INSTANCE", str(config))
    monkeypatch.setenv("PLUGIN_TEST_DSS_URL", "http://dedicated")

    assert conftest.selected_instance() == ("DSS15", dedicated)


def test_refuses_shared_dss_for_deployment(tmp_path, monkeypatch):
    config = tmp_path / "instances.json"
    shared = {"url": "http://shared/", "users": {"admin": "shared-key"}}
    config.write_text(json.dumps({"DSS14": shared, "duplicate": shared}))
    monkeypatch.setenv("PLUGIN_INTEGRATION_TEST_INSTANCE", str(config))
    monkeypatch.setenv("PLUGIN_TEST_DSS_URL", "http://shared")

    with pytest.raises(pytest.fail.Exception, match="dedicated DSS"):
        conftest.selected_instance()
