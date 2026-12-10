import copy
import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python-lib"))
from lal.legacy_migration import GUARD, GUARD_ID, guard_legacy_scenarios


class Settings:
    def __init__(self, raw):
        self.raw = raw
        self.saves = 0

    def get_raw(self):
        return self.raw

    def save(self):
        self.saves += 1


class Scenario:
    def __init__(self, name, steps, active=False, running=False):
        self.id = name
        self.settings = Settings({"type": "step_based", "active": active,
                                  "triggers": [{"id": "unchanged"}], "params": {"steps": steps}})
        self.running = running

    def get_settings(self):
        return self.settings

    def get_current_run(self):
        return object() if self.running else None


def build(ref="object-queries"):
    return {"id": "build_queries", "type": "build_flowitem", "runConditionType": "RUN_IF_STATUS_MATCH",
            "runConditionStatuses": ["SUCCESS", "WARNING"], "resetScenarioStatus": False,
            "params": {"builds": [{"type": "DATASET", "itemId": ref}]}}


def project(*scenarios):
    raw = {"type": "CustomCode_object-detection-query-sampler", "outputs": {
        "queries": {"items": [{"ref": "object-queries"}]}}}
    recipe = SimpleNamespace(get_settings=lambda: SimpleNamespace(get_recipe_raw_definition=lambda: raw))
    return SimpleNamespace(project_key="PROJECT", list_recipes=lambda **kwargs: [recipe],
                           list_scenarios=lambda **kwargs: scenarios)


def test_guards_matching_scenarios_and_preserves_steps_and_triggers():
    one = Scenario("one", [build(), {"id": "restart", "type": "restart_webapp"}])
    two = Scenario("two", [build("PROJECT.object-queries")])
    other = Scenario("other", [build("different")])
    before = copy.deepcopy(one.settings.raw)
    assert guard_legacy_scenarios(project(one, two, other)) == {"guarded": ["one", "two"], "already_guarded": []}
    assert one.settings.raw["params"]["steps"] == [GUARD] + before["params"]["steps"]
    assert one.settings.raw["triggers"] == before["triggers"]
    assert other.settings.saves == 0
    assert guard_legacy_scenarios(project(one, two, other)) == {"guarded": [], "already_guarded": ["one", "two"]}
    assert one.settings.saves == 1


@pytest.mark.parametrize("unsafe", [
    {"runConditionType": "RUN_ALWAYS"},
    {"runConditionStatuses": ["SUCCESS", "FAILED"]},
    {"resetScenarioStatus": True},
])
def test_rejects_all_matching_scenarios_before_saving_if_any_step_is_unsafe(unsafe):
    safe = Scenario("safe", [build()])
    step = build()
    step.update(unsafe)
    bad = Scenario("bad", [step])
    with pytest.raises(ValueError, match="after failure or reset status"):
        guard_legacy_scenarios(project(safe, bad))
    assert safe.settings.saves == bad.settings.saves == 0


@pytest.mark.parametrize("state", ["active", "running", "collision"])
def test_rejects_running_active_or_modified_guard(state):
    s = Scenario("legacy", [build()], active=state == "active", running=state == "running")
    if state == "collision":
        s.settings.raw["params"]["steps"].insert(0, {"id": GUARD_ID})
    with pytest.raises(ValueError):
        guard_legacy_scenarios(project(s))
    assert s.settings.saves == 0


def test_reports_partial_save_failure():
    one = Scenario("one", [build()])
    two = Scenario("two", [build()])
    def fail():
        raise ValueError("save failed")
    two.settings.save = fail
    with pytest.raises(RuntimeError, match="Failed to save scenario two. Previously guarded scenarios: one"):
        guard_legacy_scenarios(project(one, two))
    assert one.settings.saves == 1


def test_finds_canonical_scenario_when_dss_hides_unknown_recipe():
    init = {"type": "custom_python", "params": {"script":
        "type = 'CustomCode_object-detection-retrain-object-detection-model-cpu'"}}
    legacy = Scenario("Retrain_model", [init, build()])
    p = project(legacy)
    p.list_recipes = lambda **kwargs: []
    assert guard_legacy_scenarios(p)["guarded"] == ["Retrain_model"]


def test_retired_recipe_keeps_legacy_roles_and_always_fails_with_guidance():
    folder = Path(__file__).resolve().parents[1] / "custom-recipes/object-detection-query-sampler"
    desc = json.loads((folder / "recipe.json").read_text())
    assert [role["name"] for role in desc["inputRoles"]] == ["saved_model", "unlabeled_samples"]
    assert [role["name"] for role in desc["outputRoles"]] == ["queries"]
    with pytest.raises(RuntimeError, match="migrate.*DeepHub"):
        runpy.run_path(str(folder / "recipe.py"))
