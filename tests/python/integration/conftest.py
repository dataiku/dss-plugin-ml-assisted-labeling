import json
import os
from urllib.parse import urlsplit

import dataikuapi
import pytest

from dku_plugin_test_utils.pytest_plugin.plugin import plugin


def selected_instance():
    path = os.environ.get("PLUGIN_INTEGRATION_TEST_INSTANCE")
    if not path:
        pytest.fail("Set PLUGIN_INTEGRATION_TEST_INSTANCE to the Jenkins instance configuration file", pytrace=False)
    target_url = os.environ.get("PLUGIN_TEST_DSS_URL")
    if not target_url:
        pytest.fail("Set PLUGIN_TEST_DSS_URL to the test DSS URL", pytrace=False)

    try:
        with open(path, encoding="utf-8") as stream:
            instances = json.load(stream)
        if not isinstance(instances, dict):
            raise ValueError("Expected an object of DSS instances")
    except (OSError, ValueError) as exc:
        pytest.fail("Invalid Jenkins instance configuration: {}".format(exc), pytrace=False)
    matches = [(name, entry) for name, entry in instances.items()
               if isinstance(entry, dict) and isinstance(entry.get("url"), str)
               and entry["url"].rstrip("/") == target_url.rstrip("/")]
    if len(matches) != 1:
        entries = []
        for name, entry in instances.items():
            value = entry.get("url") if isinstance(entry, dict) else None
            try:
                url = urlsplit(value) if isinstance(value, str) else None
                origin = "{}://{}".format(url.scheme, url.netloc.rsplit("@", 1)[-1]) if url and url.scheme and url.hostname else "<invalid URL>"
            except ValueError:
                origin = "<invalid URL>"
            entries.append("{}: {}".format(name, origin))
        pytest.fail("PLUGIN_TEST_DSS_URL matched {} DSS entries; expected exactly one. Configured instances: {}".format(
            len(matches), ", ".join(entries) or "none"), pytrace=False)
    name, instance = matches[0]

    url = instance.get("url")
    api_key = instance.get("users", {}).get("admin")
    if not isinstance(url, str) or not url or not isinstance(api_key, str) or not api_key:
        pytest.fail("Invalid Jenkins instance configuration: expected url and admin API key", pytrace=False)
    return name, instance


@pytest.fixture(scope="module")
def dss_clients():
    name, instance = selected_instance()
    client = dataikuapi.DSSClient(instance["url"], instance["users"]["admin"])
    return {name: {"admin": client}}


@pytest.fixture(scope="module")
def dss_client(plugin, dss_clients):
    name, _ = selected_instance()
    return dss_clients[name]["admin"]


@pytest.fixture
def app_project(dss_client):
    app = dss_client.get_app("PLUGIN_ml-assisted-labeling_object-detection")
    with app.create_temporary_instance() as instance:
        yield instance.get_as_project()
