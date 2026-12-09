"""Validate the Jenkins DSS instance configuration."""

import json

import pytest

import conftest


def test_jenkins_instance_config_is_used(tmp_path, monkeypatch):
    config = tmp_path / "instances.json"
    config.write_text(json.dumps({"DSS14": {"url": "http://localhost:1400", "users": {"admin": "test-key"}}}))
    monkeypatch.setenv("PLUGIN_INTEGRATION_TEST_INSTANCE", str(config))
    monkeypatch.setattr(conftest.dataikuapi, "DSSClient", lambda url, api_key: (url, api_key))
    assert conftest.dss_client.__wrapped__() == ("http://localhost:1400", "test-key")


@pytest.mark.parametrize("contents", ["invalid json", "{}", '{"DSS14": {"url": "", "users": {"admin": "key"}}}'])
def test_invalid_jenkins_instance_config_fails(tmp_path, monkeypatch, contents):
    config = tmp_path / "instances.json"
    config.write_text(contents)
    monkeypatch.setenv("PLUGIN_INTEGRATION_TEST_INSTANCE", str(config))
    with pytest.raises(pytest.fail.Exception, match="Invalid Jenkins instance configuration"):
        conftest.dss_client.__wrapped__()


def test_missing_jenkins_instance_config_fails(monkeypatch):
    monkeypatch.delenv("PLUGIN_INTEGRATION_TEST_INSTANCE", raising=False)
    with pytest.raises(pytest.fail.Exception, match="Set PLUGIN_INTEGRATION_TEST_INSTANCE"):
        conftest.dss_client.__wrapped__()
