import json
import os

import dataikuapi
import pytest

from dku_plugin_test_utils.pytest_plugin.plugin import plugin


def selected_instance():
    path = os.environ.get("PLUGIN_INTEGRATION_TEST_INSTANCE")
    if not path:
        pytest.fail("Set PLUGIN_INTEGRATION_TEST_INSTANCE to the Jenkins instance configuration file", pytrace=False)
    target_url = os.environ.get("PLUGIN_TEST_DSS_URL")

    with open(path, encoding="utf-8") as stream:
        instances = json.load(stream)
    if not isinstance(instances, dict) or (not target_url and "DSS14" not in instances):
        raise ValueError("Missing target")
    if target_url:
        # The DSS14 entry is used by existing local and shared-instance workflows.
        matches = [(name, entry) for name, entry in instances.items()
                   if name != "DSS14" and entry.get("url", "").rstrip("/") == target_url.rstrip("/")]
        shared_url = instances.get("DSS14", {}).get("url", "").rstrip("/")
        if len(matches) != 1 or target_url.rstrip("/") == shared_url:
            pytest.fail("PLUGIN_TEST_DSS_URL must uniquely match a dedicated DSS entry in the instance configuration",
                        pytrace=False)
        name, instance = matches[0]
    else:
        name, instance = "DSS14", instances["DSS14"]

    url = instance.get("url")
    api_key = instance.get("users", {}).get("admin")
    if not isinstance(url, str) or not url or not isinstance(api_key, str) or not api_key:
        pytest.fail("Invalid Jenkins instance configuration: expected {} url and admin API key".format(
            "dedicated DSS" if target_url else "DSS14"), pytrace=False)
    return name, instance


@pytest.fixture(scope="module")
def dss_clients():
    name, instance = selected_instance()
    client = dataikuapi.DSSClient(instance["url"], instance["users"]["admin"])
    return {name: {"admin": client}}


@pytest.fixture(scope="module")
def dss_client(request, dss_clients):
    if os.environ.get("PLUGIN_TEST_DSS_URL"):
        request.getfixturevalue("plugin")
    name, _ = selected_instance()
    return dss_clients[name]["admin"]


@pytest.fixture
def app_project(dss_client):
    app = dss_client.get_app("PLUGIN_ml-assisted-labeling_object-detection")
    with app.create_temporary_instance() as instance:
        yield instance.get_as_project()
