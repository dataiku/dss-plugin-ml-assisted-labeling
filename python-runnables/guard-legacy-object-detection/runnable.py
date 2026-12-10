import html

import dataiku
from dataiku.runnables import Runnable
from lal.legacy_migration import guard_legacy_scenarios


class MyRunnable(Runnable):
    def __init__(self, project_key, config, plugin_config):
        self.project_key = project_key

    def get_progress_target(self):
        return None

    def run(self, progress_callback):
        project = dataiku.api_client().get_project(self.project_key)
        result = guard_legacy_scenarios(project)
        return "<p>Guarded: {}.</p><p>Already guarded: {}.</p>".format(
            html.escape(", ".join(result["guarded"]) or "none"),
            html.escape(", ".join(result["already_guarded"]) or "none"))
