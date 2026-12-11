"""Exercise the guard against the object-detection app from the old plugin."""

import copy
import uuid
from pathlib import Path

import pytest

from test_deephub_workflow import dataset_rows

@pytest.fixture
def legacy_project(dss_client):
    key = "MLLEGACYTEST_" + uuid.uuid4().hex[:12].upper()
    archive = Path(__file__).parent / "fixtures" / "legacy-object-detection-project.zip"
    with archive.open("rb") as stream:
        imported = dss_client.prepare_project_import(stream).execute({"targetProjectKey": key})
    assert imported["success"], imported
    project = dss_client.get_project(key)
    safe = False
    try:
        # Refuse to clear any pre-existing/shared paths if import remapping changes.
        for dataset in project.list_datasets(as_type="objects"):
            raw = dataset.get_settings().get_raw()
            assert raw.get("projectKey") == key
            assert raw.get("managed")
            assert raw["params"]["connection"] == "filesystem_managed"
            assert raw["params"]["path"] == "${projectKey}/" + dataset.name
        for folder in project.list_managed_folders():
            raw = project.get_managed_folder(folder["id"]).get_settings().get_raw()
            assert folder["projectKey"] == key
            assert raw["params"]["connection"] == "filesystem_folders"
            assert raw["params"]["path"] == "${projectKey}/${odbId}"
        safe = True
        yield project
    finally:
        project.delete(clear_managed_datasets=safe, clear_output_managed_folders=safe)


def test_guard_real_legacy_scenario_after_upgrade(legacy_project):
    """The old action fails before training, building queries or restarting the webapp."""
    project = legacy_project
    assert any(recipe.get_settings().get_recipe_raw_definition()["type"] == "CustomCode_object-detection-query-sampler"
               for recipe in project.list_recipes(as_type="objects")), "Legacy sampler must remain discoverable"
    seed_script = """import dataiku
import pandas as pd
dataiku.Dataset('object-labels').write_with_schema(pd.DataFrame([{'label_id': '1', 'path': '/labeled.jpg', 'label': '[]'}]))
dataiku.Dataset('object-metadata').write_with_schema(pd.DataFrame([{'label_id': '1', 'data_id': '/labeled.jpg', 'status': 'LABELED', 'annotator': 'test', 'session': '1', 'label': '[]', 'comment': 'keep'}]))
dataiku.Dataset('object-queries').write_with_schema(pd.DataFrame([{'path': '/queued.jpg', 'uncertainty': 0.75}]))
"""
    seed = project.create_scenario("Seed preserved records", "step_based", definition={"params": {"steps": [{
        "id": "seed", "name": "Seed data", "type": "custom_python",
        "params": {"script": seed_script, "envSelection": {"envMode": "INHERIT"}, "proceedOnFailure": False}}]}})
    seed.run_and_wait()
    before_data = {name: dataset_rows(project.get_dataset(name))
                   for name in ("object-labels", "object-metadata", "object-queries")}
    assert all(before_data.values()), "The legacy fixture must contain labels, metadata and queries"
    scenario = project.get_scenario("Retrain_model")
    old = copy.deepcopy(scenario.get_settings().get_raw())
    labels = copy.deepcopy(project.get_dataset("object-labels").get_settings().get_raw())
    metadata = copy.deepcopy(project.get_dataset("object-metadata").get_settings().get_raw())
    macro = project.get_macro("pyrunnable_ml-assisted-labeling_guard-legacy-object-detection")
    for _ in range(2):
        run = macro.run(wait=True)
        macro.get_result(run, as_type="string")
    current = scenario.get_settings().get_raw()
    assert current["params"]["steps"][0]["id"] == "ml_assisted_labeling_legacy_retinanet_guard"
    assert current["params"]["steps"][1:] == old["params"]["steps"]
    assert current["triggers"] == old["triggers"]
    for _ in range(2):
        details = scenario.run_and_wait(no_fail=True).get_details()
        assert details["scenarioRun"]["result"]["outcome"] == "FAILED"
        assert [step["step"]["id"] for step in details["stepRuns"]] == ["ml_assisted_labeling_legacy_retinanet_guard"]
        assert details["stepRuns"][0]["result"]["outcome"] == "FAILED"
    assert project.get_dataset("object-labels").get_settings().get_raw() == labels
    assert project.get_dataset("object-metadata").get_settings().get_raw() == metadata
    assert {name: dataset_rows(project.get_dataset(name)) for name in before_data} == before_data
