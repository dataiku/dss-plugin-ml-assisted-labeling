"""Exercise the installed plugin's annotation and sampler recipes on DSS."""

import csv
import io
import json

import pytest
from dku_plugin_test_utils import dss_scenario


def upload_csv(project, name, rows):
    buffer = io.StringIO(newline="")
    csv.writer(buffer).writerows(rows)
    dataset = project.create_upload_dataset(name)
    dataset.uploaded_add_file(io.BytesIO(buffer.getvalue().encode("utf-8")), "input.csv")
    dataset.autodetect_settings().save()
    return dataset


def dataset_rows(dataset):
    columns = [column["name"] for column in dataset.get_schema()["columns"]]
    return [dict(zip(columns, row)) for row in dataset.iter_rows()]


def session(project, queries):
    return project.get_variables()["standard"].get(
        "ML-ASSISTED-LABELING__{}__session".format(queries), 0)


TEST_PROJECT = "PLUGINTESTMLASSISTEDLABELING"


def test_sampler_scores_images_and_failed_run_does_not_advance_session(dss_client):
    """Run prepared sampler scenarios and verify their outputs and session updates."""
    project = dss_client.get_project(TEST_PROJECT)
    output = project.get_dataset("test_queries")
    before = session(project, output.name)
    dss_scenario.run({"admin": dss_client}, TEST_PROJECT, "CI_sampler", user="admin")
    result = {row["path"]: row["uncertainty"] for row in dataset_rows(output)}
    assert result == {"/a.jpg": pytest.approx(0.2), "/b.jpg": pytest.approx(1.0)}
    assert session(project, output.name) == before + 1

    incomplete = project.get_dataset("test_queries_incomplete")
    before_session = session(project, incomplete.name)
    before_rows = dataset_rows(incomplete)
    run = project.get_scenario("CI_incomplete_predictions").run_and_wait(no_fail=True)
    details = run.get_details()
    assert details["scenarioRun"]["result"]["outcome"] == "FAILED"
    assert "input images have no prediction" in json.dumps(details, default=str)
    assert session(project, incomplete.name) == before_session
    assert dataset_rows(incomplete) == before_rows


def test_annotation_export_converts_labeling_boxes(dss_client):
    """Run the prepared annotation export scenario and check the converted boxes."""
    dss_scenario.run({"admin": dss_client}, TEST_PROJECT, "CI_annotation_export", user="admin")
    rows = dataset_rows(dss_client.get_project(TEST_PROJECT).get_dataset("test_annotations"))
    assert len(rows) == 1
    assert rows[0]["path"] == "a.jpg"
    assert json.loads(rows[0]["label"]) == [{"bbox": [3, 2, 10, 12], "category": "cat"}]
