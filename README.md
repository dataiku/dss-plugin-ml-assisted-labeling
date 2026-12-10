# ML Assisted Labeling Plugin  

This plugin lets you label your text, tabular, image or audio data efficiently by leveraging webapps and active learning recipes.

Not all samples bring the same amount of information when it comes to training a model. Labeling a very similar to an already labeled sample might not bring any improvement to the model performance. Active learning aims at estimating how much additional information labeling a sample can bring to a model and select the next sample to label accordingly.

Read the complete documentation on our [website](https://www.dataiku.com/product/plugins/ml-assisted-labeling/).

### Query sampling with DeepHub object detection

The object-detection app starts in manual-labeling mode. Upload images to **Source images**, configure the categories, start the labeling webapp and label some images. To enable its **Retrain model and refresh queries** action, first set up this Flow in the same project:

1. Use **Reformat image annotations** on the app's labels dataset, and train and deploy a native DeepHub object detection model using its output and the app's image folder.
2. Use **List folder contents** on that folder to create an image paths dataset. Use Prepare or Sample/Filter if needed to exclude non-image files and provide the path column expected by the model.
3. Score the image paths with the deployed model, keeping the path column. Connect the scored dataset, original image paths dataset and same image folder to **DeepHub object detection query sampler**. Set its output as **Queries** in the labeling webapp settings.

Pause labeling for all users before running the refresh action, and resume only after it succeeds and restarts the webapp. It rebuilds the annotations, trains the model, rebuilds the image paths, scores them, refreshes queries and restarts the webapp. A failure stops the remaining steps; in particular, training must activate a new model version. The check for labels changing during the refresh cannot prevent concurrent writes, so pausing labeling is required. If a new category is missing from the model, update and redeploy the model before refreshing. DeepHub excludes images with no object annotations from training.

If the **Retrain DeepHub and refresh queries** scenario reports that **Retrain and refresh queries** succeeded but **Restart labeling webapp** failed, keep labeling paused and fix the reported webapp backend issue. Then run **Start / Restart the labeling webapp** from the app homepage. This action only restarts the backend; it does not retrain the model or rebuild queries. Check that the backend is running and the new query queue loads before resuming labeling. Do not rerun **Retrain model and refresh queries** just to retry the restart, because it trains a new model again. If the refresh step itself failed, inspect that failure and resolve it before retrying the refresh; the restart-only action does not complete an unfinished refresh.

The sampler uses `1 - confidence` for the highest-confidence detection per image; an empty detection list receives 1.0 and is prioritized for labeling. DSS and the underlying model can filter detections by confidence, so their thresholds affect the resulting order. The original dataset must list each image once, and every input image must have a prediction. Folder images not listed in that dataset are excluded from the queue. This recipe supports confidence sampling; margin and entropy require class scores that DeepHub's scoring output does not provide.

### Migrate an existing RetinaNet app

Migrate in the existing app project so it keeps its saved annotations and labeling history. The legacy RetinaNet training and query sampling implementations were removed from the plugin. Train a native DeepHub object detection model using your existing annotations. RetinaNet weights cannot be reused.

1. Pause labeling and wait for any legacy training or query jobs to finish. In **Scenarios**, deactivate **Retrain model** (`Retrain_model`) and any custom scenario that runs the legacy recipes. Stop using the old retraining action. Deactivating a scenario stops automatic triggers but still allows manual runs.
2. In the plugin settings, open **Code Environment**, select **Change**, then **Create a new one**. Choose a supported Python interpreter (3.9–3.13), select **Build new environment**, and wait for the build to finish. Confirm the new environment is selected for the plugin. Do not rely on **Update** for an old environment: it can retain its original Python version. If a supported interpreter is unavailable, ask a DSS administrator to install or configure one.
3. Keep all users from starting or editing the legacy scenarios during migration. In the existing project, open **Macros** and run **Guard legacy RetinaNet scenarios**. It adds an initial failing step to recognized legacy scenarios, so their old actions stop with migration instructions instead of reporting success with stale queries. Review the macro result for the scenario names. Run it in each affected project; until it completes, old actions remain unprotected. It recognizes native build steps that directly target legacy sampler outputs and the original `Retrain_model` scenario; inspect custom Python, indirect builds and other customized scenarios manually. It does not guard running a later scenario step directly. If a scenario is active, running, or has steps that can run after failure or reset status, the macro refuses to change it. Stop or adjust those steps and retry. Do not edit or start scenarios concurrently with the macro.
4. Open the **Image object labeling** webapp settings and clear **Queries** to switch to manual labeling while you set up DeepHub. Keep **Images to label**, **Labels dataset**, **Labeling metadata dataset**, and **Labels target column name** as configured. Keep the existing categories and image paths so saved annotations still refer to the same images and classes.
5. Build the [DeepHub Flow](#query-sampling-with-deephub-object-detection) in the same project. Use the existing **Labels dataset** as input to **Reformat image annotations** and set its target column to match the webapp. Train and deploy DeepHub with the converted annotations and the existing image folder. Use a list of paths from that folder as the scoring input and connect the scored dataset, path list, and folder to **DeepHub object detection query sampler**. Write the converted annotations, image paths, predictions, and queries to separate datasets so the Flow never overwrites the original labels or metadata.
6. Build the new queries dataset. Set **Queries** in the existing webapp to that dataset, save the settings, and restart the webapp backend. Before resuming labeling, check that the webapp can open existing annotations through **First**, **Next**, and **Back** and can load a new sample from the DeepHub queue.

The **Retrain model and refresh queries** action is supplied by the new app template. If the existing instance lacks it, build the DeepHub Flow manually until you configure an equivalent scenario for that project. Keep the legacy scenario disabled.


## Running tests

Run `make tests` with a supported Python version (3.9–3.13), `venv` and pip. Use `make tests PYTHON=python3.11` to select a different interpreter. The tests install their requirements with pip in temporary environments. Unit test results are written to `tests/allure_report`.

Edit runtime dependencies directly in `code-env/python/spec/requirements.txt`. The unit tests include those dependencies and add their tooling through `tests/python/unit/requirements.txt`. The integration tests also install the DSS API client through `tests/python/integration/requirements.txt`.

Edit the plugin version and metadata directly in `plugin.json`. `make plugin` packages the committed `HEAD` snapshot, so commit manifest changes before building the archive.

To run the integration tests, set `PLUGIN_INTEGRATION_TEST_INSTANCE` to the Jenkins-format JSON configuration file and run `make integration-tests`. The file must contain a `DSS14` entry with a `url` and an admin API key under `users.admin`; for local testing, point that entry to your local instance. Never commit this file. The API key must be able to create and delete app instances, datasets, and recipes. The plugin and its code environment must be installed and usable on that DSS instance. Local runs use the plugin already installed on that instance. `make tests` also runs the integration tests and requires these settings; use `make unit-tests` to run without DSS. The integration tests create temporary object-detection app instances and delete them after each test. They exercise annotation conversion and query sampling with synthetic predictions; they do not train a DeepHub model or test labeling through the webapp.


For Jenkins PR runs, set the GitHub repository variable **PLUGIN_TEST_DSS_URL** under **Settings → Secrets and variables → Actions → Variables** to the dedicated test DSS URL. Add a separate entry for that URL to Jenkins’s instance configuration with its own admin API key under `users.admin`. Jenkins needs `gh`, a secret-text credential named `ml-assisted-labeling-github-variables` with read access to repository Actions variables, and the Lockable Resources plugin. Use the same lock for any job that replaces this plugin on that test instance.

For Jenkins, the shared plugin test utility builds the archive from the checkout, installs or updates it on the selected instance, and recreates its managed code environment before tests. The instance configuration must include its available `python_interpreter` values and `users.default` as a user name. The utility does not verify the installed SHA. The lock covers deployment, tests, and test cleanup. This stage is limited to trusted repository builds. Local integration tests use the already installed plugin when `PLUGIN_TEST_DSS_URL` is unset.

For a real retraining and query refresh, create a dedicated test-only app instance and set up the DeepHub Flow described above, including labeled images, an active model, the query sampler and the webapp's Queries setting. The DSS DeepHub object-detection code environment and any required model resources must be available. Set `DSS_ML_LABELING_FIXTURE_PROJECT` to its project key and run `make integration-refresh-test`. The API key also needs permission to duplicate and delete projects, train models, run scenarios and start webapps. The test duplicates the fixture, runs the shipped refresh scenario on the copy, checks the new model version, query values and webapp restart, and removes the copy. For safe duplication, use local managed datasets on `filesystem_managed` with paths of the form `${projectKey}/name`, and folders on `filesystem_folders` with paths of the form `${projectKey}/name` or `${projectKey}/${odbId}`; `name` must be a single component containing only letters, digits, underscores or hyphens. Shared objects and partitioned datasets are rejected. This test does not automate the initial creation of the DeepHub model or exercise the labeling UI.

Run the browser history tests separately with `make integration-browser-test`. Use a dedicated test DSS: the admin API key must allow creating and deleting local users, groups, app instances and webapps, and the instance must have capacity for two temporary users. The tests create and clean up their own users, app instances and input images. To install the browser, install `playwright==1.60.0` in a Python environment and run `python -m playwright install chromium`; alternatively, set `PLUGIN_TEST_BROWSER_CHANNEL=chrome` to use an installed Google Chrome. The browser test is not part of `make tests` or the Jenkins integration stage. The exhausted-queue cases are expected failures because the webapp currently hides history controls when no samples remain.

## License

The ML Assisted labeling plugin is:

   Copyright (c) 2019 Dataiku SAS

   Licensed under the Apache License, Version 2.0 (the "License");
   you may not use this file except in compliance with the License.
   You may obtain a copy of the License at

       http://www.apache.org/licenses/LICENSE-2.0

   Unless required by applicable law or agreed to in writing, software
   distributed under the License is distributed on an "AS IS" BASIS,
   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
   See the License for the specific language governing permissions and
   limitations under the License.

## Contributing

When you contribute code, you affirm that the contribution is your original work
and that you license the work to the project under the project's open source license.

Whether or not you state this explicitly, by submitting any copyrighted material via
pull request, email, or other means you agree to license the material under the
project's open source license and warrant that you have the legal authority to do so.
