import json
import os

import dataikuapi
import pytest


@pytest.fixture(scope="session")
def dss_client():
    path = os.environ.get("PLUGIN_INTEGRATION_TEST_INSTANCE")
    if not path:
        pytest.fail("Set PLUGIN_INTEGRATION_TEST_INSTANCE to the Jenkins instance configuration file", pytrace=False)
    with open(path, encoding="utf-8") as stream:
        instance = json.load(stream)["DSS14"]
    url = instance["url"]
    api_key = instance["users"]["admin"]
    if not isinstance(url, str) or not url or not isinstance(api_key, str) or not api_key:
        pytest.fail("Invalid Jenkins instance configuration: expected DSS14 url and admin API key", pytrace=False)
    return dataikuapi.DSSClient(url, api_key)


@pytest.fixture
def app_project(dss_client):
    app = dss_client.get_app("PLUGIN_ml-assisted-labeling_object-detection")
    with app.create_temporary_instance() as instance:
        yield instance.get_as_project()
