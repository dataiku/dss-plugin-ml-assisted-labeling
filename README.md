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

The legacy RetinaNet training and query sampling implementations were removed. Create a new object-detection app instance to use DeepHub. Images, categories, annotations, and labeling history are not automatically transferred to the new instance; re-add the images and categories and label the images again. RetinaNet weights cannot be reused.

1. Pause labeling and wait for any legacy training or query jobs to finish. In the old project, deactivate **Retrain model** (`Retrain_model`) and any custom scenario that runs the legacy recipes. Do not run the old **Generate queries** action: it may report success without updating queries. Deactivating a scenario stops automatic triggers but still allows manual runs.
2. In the plugin settings, open **Code Environment**, select **Change**, then **Create a new one**. Choose Python 3.11–3.13 if available (Python 3.9 and 3.10 are supported for compatibility but deprecated in DSS 15), select **Build new environment**, and wait for the build to finish. Confirm the new environment is selected for the plugin. Do not rely on **Update** for an old environment: it can retain its original Python version. If a supported interpreter is unavailable, ask a DSS administrator to install or configure one.
3. Create a new instance of the **Object detection - ML Assisted Labeling** app. Upload the images to **Source images**, re-add the categories, start the labeling webapp, and label the images again. Keep the old project until you have saved any data you need from it; creating the new instance does not transfer the old labels or history.
4. To enable active learning, set up the [DeepHub Flow](#query-sampling-with-deephub-object-detection) in the new app project, build the new queries dataset, and select it as **Queries** in the labeling webapp settings. Restart the webapp, then check that the new queue loads before resuming labeling.


## Running tests

Run `make tests` with Python 3.11–3.13, `venv` and pip. Python 3.9 and 3.10 are supported for compatibility but deprecated in DSS 15. Use `make tests PYTHON=python3.11` to select a different interpreter. The tests install their requirements with pip in temporary environments. Unit test results are written to `tests/allure_report`.

Edit runtime dependencies directly in `code-env/python/spec/requirements.txt`. The unit tests include those dependencies and add their tooling through `tests/python/unit/requirements.txt`. The integration tests also install the DSS API client through `tests/python/integration/requirements.txt`.

Edit the plugin version and metadata directly in `plugin.json`. `make plugin` packages the committed `HEAD` snapshot, so commit manifest changes before building the archive.

To run integration tests, set `PLUGIN_INTEGRATION_TEST_INSTANCE` to a Jenkins-format JSON configuration file and `PLUGIN_TEST_DSS_URL` to the URL of the test DSS, then run `make integration-tests`. The URL must uniquely match an entry in the file, with an admin API key under `users.admin`, a user name under `users.default`, and the available `python_interpreter` values. Never commit this file. The API key must be able to install plugins and create and delete app instances, datasets, and recipes. `make tests` also runs integration tests; use `make unit-tests` to run without DSS. The standard integration tests use the pre-existing `PLUGINTESTMLASSISTEDLABELING` project on the selected DSS. Its `CI_sampler`, `CI_incomplete_predictions` and `CI_annotation_export` scenarios exercise query sampling and annotation conversion with synthetic inputs. Keep this project and its test data available; the tests rebuild its output datasets. They do not train a DeepHub model or test labeling through the webapp.

For Jenkins PR runs, the Jenkinsfile selects `http://localhost:15000/` from Jenkins’s existing instance configuration. No GitHub variable or GitHub token is required.

For all integration test targets, including local, refresh and browser tests, the shared plugin test utility builds the archive from committed HEAD (excluding uncommitted changes), installs or updates it on the selected instance, and recreates its managed code environment before tests. The utility does not verify the installed SHA. Builds of the same Jenkins job are serialized, but different PR jobs can run concurrently and replace the plugin on the same test DSS. Avoid overlapping runs against that instance. The Jenkins stage is limited to trusted repository builds.


For a real retraining and query refresh, create a dedicated test-only app instance and set up the DeepHub Flow described above, including labeled images, an active model, the query sampler and the webapp's Queries setting. The DSS DeepHub object-detection code environment and any required model resources must be available. Set `DSS_ML_LABELING_FIXTURE_PROJECT` to its project key and run `make integration-refresh-test`. The API key also needs permission to duplicate and delete projects, train models, run scenarios and start webapps. The test duplicates the fixture, runs the shipped refresh scenario on the copy, checks the new model version, query values and webapp restart, and removes the copy. For safe duplication, use local managed datasets on `filesystem_managed` with paths of the form `${projectKey}/name`, and folders on `filesystem_folders` with paths of the form `${projectKey}/name` or `${projectKey}/${odbId}`; `name` must be a single component containing only letters, digits, underscores or hyphens. Shared objects and partitioned datasets are rejected. This test does not automate the initial creation of the DeepHub model or exercise the labeling UI.

Run the browser history tests separately with `make integration-browser-test`. Use a dedicated test DSS: the admin API key must allow creating and deleting local users, groups, app instances and webapps, and the instance must have capacity for two temporary users. The tests create and clean up their own users, app instances and input images. To install the browser, install `playwright==1.60.0` in a Python environment and run `python -m playwright install chromium`; alternatively, set `PLUGIN_TEST_BROWSER_CHANNEL=chrome` to use an installed Google Chrome. The browser test is not part of `make tests` or the Jenkins integration stage.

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
