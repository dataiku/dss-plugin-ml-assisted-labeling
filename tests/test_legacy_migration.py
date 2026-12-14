import json
import runpy
from pathlib import Path

import pytest


def test_retired_recipe_keeps_legacy_roles_and_always_fails_with_guidance():
    folder = Path(__file__).resolve().parents[1] / "custom-recipes/object-detection-query-sampler"
    desc = json.loads((folder / "recipe.json").read_text())
    assert [role["name"] for role in desc["inputRoles"]] == ["saved_model", "unlabeled_samples"]
    assert [role["name"] for role in desc["outputRoles"]] == ["queries"]
    with pytest.raises(RuntimeError, match="migrate.*DeepHub"):
        runpy.run_path(str(folder / "recipe.py"))
