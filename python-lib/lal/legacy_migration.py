"""Guard project scenarios that still build RetinaNet query datasets."""

LEGACY_RECIPE_TYPE = "CustomCode_object-detection-query-sampler"
GUARD_ID = "ml_assisted_labeling_legacy_retinanet_guard"
MESSAGE = ("RetinaNet query generation is no longer supported. Disable this legacy scenario and migrate "
           "the app to DeepHub using the 'Migrate an existing RetinaNet app' instructions in the plugin README.")
GUARD = {
    "id": GUARD_ID,
    "type": "custom_python",
    "name": "Stop obsolete RetinaNet query generation",
    "runConditionType": "RUN_ALWAYS",
    "runConditionStatuses": ["SUCCESS", "WARNING"],
    "runConditionExpression": "",
    "resetScenarioStatus": False,
    "delayBetweenRetries": 10,
    "maxRetriesOnFail": 0,
    "params": {"script": "raise RuntimeError({!r})\n".format(MESSAGE),
               "envSelection": {"envMode": "INHERIT"}, "proceedOnFailure": False},
}


def _local_ref(ref, project_key):
    prefix = project_key + "."
    return ref[len(prefix):] if ref.startswith(prefix) else ref


def _is_guard(step):
    params = step.get("params", {})
    return (step.get("id") == GUARD_ID and step.get("type") == "custom_python" and
            step.get("enabled", True) and step.get("runConditionType") == "RUN_ALWAYS" and
            not step.get("resetScenarioStatus", False) and
            params.get("script") == GUARD["params"]["script"] and
            not params.get("proceedOnFailure", False))


def _legacy_outputs(project):
    outputs = set()
    for recipe in project.list_recipes(as_type="objects"):
        raw = recipe.get_settings().get_recipe_raw_definition()
        if raw.get("type") == LEGACY_RECIPE_TYPE:
            outputs.update(_local_ref(item["ref"], project.project_key)
                           for item in raw.get("outputs", {}).get("queries", {}).get("items", []))
    return outputs


def _matches_legacy_scenario(scenario, steps, project_key, outputs):
    direct_builds = {_local_ref(build.get("itemId", ""), project_key)
                     for step in steps if step.get("type") == "build_flowitem"
                     for build in step.get("params", {}).get("builds", []) if build.get("type") == "DATASET"}
    # DSS may omit the unknown legacy sampler from list_recipes after upgrade.
    canonical_legacy = (scenario.id == "Retrain_model" and "object-queries" in direct_builds and
                        any(step.get("type") == "custom_python" and
                            "CustomCode_object-detection-retrain-object-detection-model" in
                            step.get("params", {}).get("script", "") for step in steps))
    return canonical_legacy or bool(direct_builds & outputs)


def _validate_scenario(scenario, raw, steps):
    guards = [step for step in steps if step.get("id") == GUARD_ID]
    if guards and (len(guards) != 1 or not _is_guard(steps[0])):
        raise ValueError("Scenario {} contains a modified or misplaced migration guard; no scenarios were changed.".format(scenario.id))
    if raw.get("active"):
        raise ValueError("Disable automatic triggers for scenario {} before migrating; no scenarios were changed.".format(scenario.id))
    if scenario.get_current_run() is not None:
        raise ValueError("Wait for scenario {} to finish before migrating; no scenarios were changed.".format(scenario.id))
    for step in steps[1:] if guards else steps:
        if (step.get("runConditionType", "RUN_IF_STATUS_MATCH") != "RUN_IF_STATUS_MATCH" or
                not set(step.get("runConditionStatuses", ["SUCCESS", "WARNING"])).issubset({"SUCCESS", "WARNING"}) or
                step.get("resetScenarioStatus", False)):
            raise ValueError("Scenario {} has a step that may run after failure or reset status; no scenarios were changed. Disable or update it manually.".format(scenario.id))
    return bool(guards)


def _save_guards(to_guard):
    saved = []
    for scenario_id, settings in to_guard:
        settings.get_raw()["params"]["steps"].insert(0, dict(GUARD))
        try:
            settings.save()
        except Exception as exc:
            raise RuntimeError("Failed to save scenario {}. Previously guarded scenarios: {}. "
                               "Check scenario settings before retrying.".format(
                                   scenario_id, ", ".join(saved) or "none")) from exc
        saved.append(scenario_id)


def guard_legacy_scenarios(project):
    """Guard direct native builds of old query outputs; reject unsafe scenario settings."""
    outputs = _legacy_outputs(project)
    to_guard = []
    already_guarded = []
    for scenario in project.list_scenarios(as_type="objects"):
        settings = scenario.get_settings()
        raw = settings.get_raw()
        if raw.get("type") != "step_based":
            continue
        steps = raw.get("params", {}).get("steps", [])
        if not _matches_legacy_scenario(scenario, steps, project.project_key, outputs):
            continue
        if _validate_scenario(scenario, raw, steps):
            already_guarded.append(scenario.id)
        else:
            to_guard.append((scenario.id, settings))
    if not to_guard and not already_guarded:
        raise ValueError("No step-based scenario directly building a legacy query dataset was found; inspect custom scenarios manually.")
    _save_guards(to_guard)
    return {"guarded": [scenario_id for scenario_id, _ in to_guard], "already_guarded": already_guarded}
