import importlib.util
import sys
import types
from pathlib import Path
from unittest.mock import patch


def test_local_qualified_queries_share_session_and_foreign_keys_remain_distinct():
    variables = {"standard": {}}

    class Project:
        project_key = "CURRENT"

        def get_variables(self):
            return variables

        def set_variables(self, updated):
            assert updated is variables

    dataiku = types.ModuleType("dataiku")
    dataiku.Project = Project
    path = Path(__file__).resolve().parents[1] / "python-lib/lal/utils.py"
    spec = importlib.util.spec_from_file_location("session_test_utils", path)
    utils = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"dataiku": dataiku}):
        spec.loader.exec_module(utils)

    assert utils.get_current_session_id() == 0
    assert utils.increment_queries_session("queries") == 1
    assert utils.get_current_session_id("CURRENT.queries") == 1
    assert utils.increment_queries_session("CURRENT.queries") == 2
    assert utils.get_current_session_id("queries") == 2
    assert utils.get_current_session_id("OTHER.queries") == 0
    assert utils.increment_queries_session("OTHER.queries") == 1
    assert utils.get_current_session_id("queries") == 2
