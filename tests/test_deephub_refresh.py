"""The refresh must validate its Flow and stop before publishing stale queries."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python-lib"))
from lal.deephub_refresh import refresh_queries


def recipe(kind, inputs, output_role, output, config=None):
    return {"type": kind, "name": output, "params": {"customConfig": config or {}},
            "inputs": {k: {"items": [{"ref": v}]} for k, v in inputs.items()},
            "outputs": {output_role: {"items": [{"ref": output}]}}}


def flow():
    recipes = [
        recipe("CustomCode_deephub-object-detection-query-sampler", {"predictions": "scored", "input_images": "manifest", "images": "folder"}, "queries", "queries"),
        recipe("prediction_scoring", {"main": "manifest", "model": "model", "data": "folder"}, "main", "scored"),
        recipe("prediction_training", {"main": "converted", "data": "folder"}, "main", "model"),
        recipe("CustomCode_ml-assisted-labeling-deephub-export", {"input_dataset": "labels"}, "output_dataset", "converted"),
        recipe("list_folder_contents", {"main": "folder"}, "main", "all_files"),
        recipe("shaker", {"main": "all_files"}, "main", "manifest"),
    ]
    config = {"unlabeled": "folder", "labels_ds": "labels", "metadata_ds": "metadata", "queries_ds": "queries"}
    model = Mock()
    model.get_settings.return_value.get_raw.return_value = {"contentType": "prediction/deep_hub", "miniTask": {"predictionType": "DEEP_HUB_IMAGE_OBJECT_DETECTION", "targetVariable": "label"}}
    model.get_active_version.side_effect = [{"id": "old"}, {"id": "new"}]
    model.client._perform_json.return_value = {"preprocessing": {"target_remapping": [{"sourceValue": "cat"}]}}
    project = Mock(project_key="PROJECT")
    project.get_webapp.return_value.get_settings.return_value.get_raw.return_value = {"config": config}
    project.list_recipes.return_value = [SimpleNamespace(get_settings=lambda r=r: SimpleNamespace(get_recipe_raw_definition=lambda: r)) for r in recipes]
    project.get_saved_model.return_value = model
    frames = {"labels": pd.DataFrame({"label": [json.dumps([{"label": "cat"}])]}),
              "metadata": pd.DataFrame({"session": [1]})}
    dataset = lambda name: SimpleNamespace(get_dataframe=lambda: frames[name])
    scenario = Mock()
    return SimpleNamespace(project=project, model=model, scenario=scenario, recipes=recipes,
                           frames=frames, dataset=dataset, config=config)


def run(flow):
    refresh_queries(flow.project, flow.scenario, flow.dataset, "webapp")


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.flow = flow()

    def test_refresh_builds_in_order(self):
        f = self.flow
        run(f)
        f.model.client._perform_json.assert_called_once_with(
            "GET", "/projects/PROJECT/savedmodels/model/versions/old/details")
        self.assertEqual([call.args[0] for call in f.scenario.method_calls],
                         ["converted", "model", "all_files", "manifest", "scored", "queries"])
        self.assertTrue(all(call.kwargs["build_mode"] == "NON_RECURSIVE_FORCED_BUILD"
                            for call in f.scenario.method_calls))

    def test_backend_user_is_checked_before_building(self):
        for configured in (True, False):
            for enabled in (False, None):
                f = flow()
                webapp = f.project.get_webapp.return_value.get_settings.return_value.get_raw.return_value
                webapp["versionTag"] = {"lastModifiedBy": {"login": "editor"}}
                if configured:
                    webapp["params"] = {"runAs": "backend"}
                user = "backend" if configured else "editor"
                f.project.client.list_users_info.return_value = ([] if enabled is None else
                    [SimpleNamespace(login=user, enabled=enabled)])
                with self.subTest(configured=configured, enabled=enabled), self.assertRaisesRegex(ValueError, "missing or disabled"):
                    run(f)
                self.assertFalse(f.scenario.method_calls)

    def test_configured_backend_user_takes_precedence_over_editor(self):
        f = self.flow
        webapp = f.project.get_webapp.return_value.get_settings.return_value.get_raw.return_value
        webapp["params"] = {"runAs": "backend"}
        webapp["versionTag"] = {"lastModifiedBy": {"login": "deleted_editor"}}
        f.project.client.list_users_info.return_value = [SimpleNamespace(login="backend", enabled=True)]
        run(f)
        self.assertTrue(f.scenario.train_model.called)

    def test_last_editor_is_used_without_configured_backend_user(self):
        f = self.flow
        webapp = f.project.get_webapp.return_value.get_settings.return_value.get_raw.return_value
        webapp["versionTag"] = {"lastModifiedBy": {"login": "editor"}}
        f.project.client.list_users_info.return_value = [SimpleNamespace(login="editor", enabled=True)]
        run(f)
        self.assertTrue(f.scenario.train_model.called)

    def test_bad_setup_does_not_build(self):
        for change in ("folder", "category", "missing_queries", "duplicate", "malformed", "model_type", "target", "missing_remapping"):
            f = flow()
            if change == "folder":
                f.recipes[1]["inputs"]["data"]["items"][0]["ref"] = "another_folder"
            elif change == "category":
                f.frames["labels"]["label"] = ['[{"label":"dog"}]']
            elif change == "malformed":
                f.frames["labels"]["label"] = ['[null]']
            elif change == "missing_queries":
                f.config.pop("queries_ds")
            elif change == "model_type":
                f.model.get_settings.return_value.get_raw.return_value["miniTask"]["predictionType"] = "BINARY_CLASSIFICATION"
            elif change == "target":
                f.model.get_settings.return_value.get_raw.return_value["miniTask"]["targetVariable"] = "another_target"
            elif change == "missing_remapping":
                f.model.client._perform_json.return_value = {"preprocessing": {}}
            else:
                f.project.list_recipes.return_value.append(f.project.list_recipes.return_value[0])
            with self.subTest(change=change), self.assertRaises(ValueError):
                run(f)
            self.assertFalse(f.scenario.method_calls)

    def test_invalid_flow_guards_do_not_build(self):
        for change in ("foreign", "cycle", "append", "multi_output", "other_role"):
            f = flow()
            if change == "foreign":
                f.config["labels_ds"] = "OTHER.labels"
            elif change == "cycle":
                f.recipes[4]["type"] = "shaker"
                f.recipes[4]["inputs"]["main"]["items"][0]["ref"] = "manifest"
            elif change == "append":
                f.recipes[0]["outputs"]["queries"]["items"][0]["appendMode"] = True
            elif change == "multi_output":
                f.recipes[0]["outputs"]["extra"] = {"items": [{"ref": "extra"}]}
            elif change == "other_role":
                f.recipes[4]["outputs"]["extra"] = {"items": [{"ref": "queries"}]}
            with self.subTest(change=change), self.assertRaises(ValueError):
                run(f)
            self.assertFalse(f.scenario.method_calls)

    def test_project_qualified_references_are_supported(self):
        f = self.flow
        f.config["labels_ds"] = "PROJECT.labels"
        f.recipes[1]["inputs"]["data"]["items"][0]["ref"] = "PROJECT.folder"
        f.recipes[0]["outputs"]["queries"]["items"][0]["ref"] = "PROJECT.queries"
        run(f)
        self.assertEqual(f.scenario.method_calls[-1].args[0], "queries")

    def test_no_new_active_model_stops_before_scoring(self):
        f = self.flow
        f.model.get_active_version.side_effect = [{"id": "old"}, {"id": "old"}]
        with self.assertRaisesRegex(ValueError, "did not activate"):
            run(f)
        self.assertEqual([call.args[0] for call in f.scenario.method_calls], ["converted", "model"])

    def test_changed_labels_stop_before_queries(self):
        f = self.flow
        f.scenario.train_model.side_effect = lambda *a, **kw: f.frames["labels"].__setitem__("label", ['[]'])
        with self.assertRaisesRegex(ValueError, "Labels changed"):
            run(f)
        self.assertEqual(f.scenario.method_calls[-1].args[0], "scored")

    def test_failed_scoring_does_not_build_queries(self):
        f = self.flow
        def build(name, **kwargs):
            if name == "scored":
                raise RuntimeError("scoring failed")
        f.scenario.build_dataset.side_effect = build
        with self.assertRaisesRegex(RuntimeError, "scoring failed"):
            run(f)
        self.assertEqual(f.scenario.method_calls[-1].args[0], "scored")

    def test_changed_metadata_stops_before_queries(self):
        f = self.flow
        f.scenario.train_model.side_effect = lambda *a, **kw: f.frames["metadata"].__setitem__("session", [2])
        with self.assertRaisesRegex(ValueError, "Labels changed"):
            run(f)
        self.assertEqual(f.scenario.method_calls[-1].args[0], "scored")


if __name__ == "__main__":
    unittest.main()
