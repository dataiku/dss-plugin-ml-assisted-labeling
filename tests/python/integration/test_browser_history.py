"""Exercise persisted annotation history in real authenticated browser sessions.

Requires the dedicated test DSS, two temporary local users, and Playwright's Chromium.
"""

import io
import json
import os
import secrets
import uuid
from contextlib import ExitStack
from dataclasses import dataclass, field

import pytest
from PIL import Image
from playwright.sync_api import sync_playwright, expect

from test_deephub_workflow import dataset_rows, upload_csv


@dataclass
class Credentials:
    login: str
    password: str = field(repr=False)


@pytest.fixture
def annotators(dss_client):
    """Use isolated local DSS users and always remove successfully created resources."""
    suffix = uuid.uuid4().hex[:12]
    group = 'ml_history_' + suffix
    users = []
    with ExitStack() as cleanup:
        dss_client.create_group(group)
        cleanup.callback(dss_client.get_group(group).delete)
        for number in range(2):
            login = group + '_' + str(number)
            password = secrets.token_urlsafe(24)
            dss_client.create_user(login, password, display_name=login, groups=[group])
            cleanup.callback(dss_client.get_user(login).delete)
            users.append(Credentials(login, password))
        yield group, users


@pytest.fixture(params=['object-detection', 'text-labeling'])
def history_app(request, dss_client, annotators):
    group, _ = annotators
    app = dss_client.get_app('PLUGIN_ml-assisted-labeling_' + request.param)
    with app.create_temporary_instance() as instance, ExitStack() as cleanup:
        project = instance.get_as_project()
        permissions = project.get_permissions()
        permissions['permissions'].append({
            'group': group, 'readProjectContent': True, 'writeProjectContent': True,
            'readDashboards': True,
        })
        project.set_permissions(permissions)
        image = request.param == 'object-detection'
        webapp_id = 'xFUUnCL' if image else 'heKpJXW'
        webapp = project.get_webapp(webapp_id)
        settings = webapp.get_settings()
        config = settings.get_raw()['config']
        config['categories'] = [{'from': 'cat', 'to': 'Cat'}, {'from': 'dog', 'to': 'Dog'}]
        count = (1 if request.node.originalname == 'test_single_skipped_history' else
                 8 if request.node.originalname == 'test_history_after_queue_exhaustion' else 45)
        if image:
            folder = project.get_managed_folder(config['unlabeled'])
            raw_folder = folder.get_settings().get_raw()
            assert raw_folder['type'] == 'Filesystem'
            assert raw_folder['params']['connection'] == 'filesystem_folders'
            assert raw_folder['params']['path'] == '${projectKey}/${odbId}'
            assert any(item['id'] == folder.id and item['projectKey'] == project.project_key
                       for item in project.list_managed_folders())
            cleanup.callback(folder.delete, drop_data=True)
            content = io.BytesIO()
            Image.new('RGB', (160, 120), color='white').save(content, format='PNG')
            for i in range(count):
                folder.put_file('sample-{}.png'.format(i), io.BytesIO(content.getvalue()))
        else:
            upload_csv(project, 'history_input', [('id', 'text')] + [
                (i, 'sample{} 👩‍👩‍👧‍👦 target'.format(i)) for i in range(count)
            ])
            config.update(unlabeled='history_input', text_column='text', language='none',
                          text_direction='ltr', tokenization_engine='white_space', use_prelabeling=False)
        settings.save()
        webapp.start_or_restart_backend().wait_for_result()
        yield project, webapp, webapp_id, image


def app_frame(page):
    """Wait for the labeling UI in the webapp frame."""
    page.frame_locator("iframe.webapp-container").locator(".main").wait_for()
    for frame in page.frames:
        if frame.locator(".main").count():
            return frame
    raise AssertionError("The labeling webapp frame did not load")


def press(frame, label):
    counter = frame.locator('.counter-container').inner_text()
    frame.locator('.control-buttons button').filter(has_text=label).click()
    frame.wait_for_function("old => document.querySelector('.counter-container')?.innerText !== old", arg=counter)


def label_sample(page, frame, image):
    frame.locator('.category-button').filter(has_text='Cat').click(timeout=10000)
    if image:
        box = frame.locator('canvas.upper-canvas').bounding_box()
        assert box, 'Image canvas must be visible'
        page.mouse.move(box['x'] + 15, box['y'] + 15)
        page.mouse.down()
        page.mouse.move(box['x'] + 80, box['y'] + 70, steps=8)
        page.mouse.up()
    else:
        frame.locator('#textarea .token').filter(has_text='target').dblclick()
    expect(frame.locator('.annotation')).to_have_count(1)
    press(frame, 'save & next')


def login_page(browser, url, credentials):
    context = browser.new_context()
    response = context.request.post(url + '/dip/api/login', form={'login': credentials.login, 'password': credentials.password})
    assert response.ok, 'DSS login failed for temporary annotator'
    return context


def test_history_after_restart_with_two_annotators(dss_client, annotators, history_app):
    """Save, skip, relabel and navigate each annotator's history after restart."""
    _, users = annotators
    project, webapp, webapp_id, image = history_app
    base_url = dss_client.host.rstrip('/')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.environ.get('PLUGIN_TEST_BROWSER_CHANNEL'))
        with ExitStack() as stack:
            stack.callback(browser.close)
            pages = []
            for credentials in users:
                context = login_page(browser, base_url, credentials)
                stack.callback(context.close)
                page = context.new_page()
                page.goto('{}/projects/{}/webapps/{}_/view'.format(base_url, project.project_key, webapp_id))
                frame = app_frame(page)
                label_sample(page, frame, image)
                press(frame, 'skip')
                pages.append(page)

            history = dataset_rows(project.get_dataset('object-metadata' if image else 'text-metadata'))
            first_ids = {user.login: min((row for row in history if row['annotator'] == user.login),
                                        key=lambda row: int(row['label_id']))['data_id'] for user in users}
            assert len(set(first_ids.values())) == 2
            if image:
                # Exclude every previously annotated image from the fresh queue,
                # but keep unannotated source images available after the restart.
                labeled_paths = {row['data_id'] for row in history}
                paths = [item['path'] for item in project.get_managed_folder('Sz5YxlDP').list_contents()['items']]
                remaining = [path for path in paths if path not in labeled_paths]
                assert remaining
                assert labeled_paths.isdisjoint(remaining)
                upload_csv(project, 'history_queries', [('path', 'uncertainty')] +
                           [(path, (i + 1) / (len(remaining) + 1)) for i, path in enumerate(remaining)])
                settings = webapp.get_settings()
                settings.get_raw()['config']['queries_ds'] = 'history_queries'
                settings.save()
            webapp.start_or_restart_backend().wait_for_result()
            for page, user in zip(pages, users):
                page.reload()
                frame = app_frame(page)
                with page.expect_response(lambda response: response.url.split('?')[0].endswith('/first')) as first:
                    press(frame, 'first')
                assert first.value.json()['item']['id'] == first_ids[user.login]
                expect(frame.locator('.annotation')).to_have_count(1)
                if image:
                    expect(frame.locator('.halting-criterion, .halting-neutral')).to_have_count(0)
                if not image:
                    expect(frame.locator('#textarea mark')).to_contain_text('target')
                frame.locator('.annotation').click()
                frame.locator('.category-button').filter(has_text='Dog').click()
                press(frame, 'save & next')
                expect(frame.get_by_text('Sample was skipped')).to_be_visible()
                press(frame, 'back')
                expect(frame.locator('.annotation')).to_contain_text('Dog')
                press(frame, 'next')
                expect(frame.get_by_text('Sample was skipped')).to_be_visible()
            metadata = dataset_rows(project.get_dataset('object-metadata' if image else 'text-metadata'))
            assert {row['annotator'] for row in metadata} == {user.login for user in users}
            if not image:
                labels = dataset_rows(project.get_dataset('text-labels'))
                for row in labels:
                    for annotation in json.loads(row['label']):
                        assert annotation['text'] == 'target'
                        assert row['text'][annotation['start']:annotation['end']] == 'target'


@pytest.mark.parametrize('all_skipped', [False, True], ids=['mixed-history', 'all-skipped'])
def test_history_after_queue_exhaustion(dss_client, annotators, history_app, all_skipped):
    """First and Back reopen each user's history after exhaustion and restart."""
    _, users = annotators
    project, webapp, webapp_id, image = history_app
    base_url = dss_client.host.rstrip('/')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.environ.get('PLUGIN_TEST_BROWSER_CHANNEL'))
        try:
            context = login_page(browser, base_url, users[0])
            page = context.new_page()
            page.goto('{}/projects/{}/webapps/{}_/view'.format(base_url, project.project_key, webapp_id))
            frame = app_frame(page)
            if not all_skipped:
                label_sample(page, frame, image)
            for _ in range(8 if all_skipped else 7):
                press(frame, 'skip')
            metadata = dataset_rows(project.get_dataset('object-metadata' if image else 'text-metadata'))
            labels = dataset_rows(project.get_dataset('object-labels' if image else 'text-labels'))
            own_rows = sorted((row for row in metadata if row['annotator'] == users[0].login),
                              key=lambda row: int(row['label_id']))
            assert len(own_rows) == 8
            requests = []
            page.on('request', lambda request: requests.append(request.url) if request.url.split('?')[0].endswith('/next') else None)
            other_context = login_page(browser, base_url, users[1])
            other_page = other_context.new_page()
            other_page.goto('{}/projects/{}/webapps/{}_/view'.format(base_url, project.project_key, webapp_id))
            other_frame = app_frame(other_page)
            expect(other_frame.get_by_text('No more samples available')).to_be_visible()
            expect(other_frame.locator('.control-buttons button').filter(has_text='first')).to_be_disabled()
            expect(other_frame.locator('.control-buttons button').filter(has_text='back')).to_be_disabled()

            for after_restart in (False, True):
                if after_restart:
                    webapp.start_or_restart_backend().wait_for_result()
                    page.reload()
                    frame = app_frame(page)
                expect(frame.get_by_text('No more samples available')).to_be_visible()
                with page.expect_response(lambda response: response.url.split('?')[0].endswith('/back')) as back:
                    if after_restart:
                        frame.locator('.control-buttons button').filter(has_text='back').focus()
                        page.keyboard.press('ArrowLeft')
                    else:
                        frame.locator('.control-buttons button').filter(has_text='back').click()
                assert back.value.json()['item']['id'] == own_rows[-1]['data_id']
                expect(frame.get_by_text('Sample was skipped')).to_be_visible()
                press(frame, 'next')
                expect(frame.get_by_text('No more samples available')).to_be_visible()
                with page.expect_response(lambda response: response.url.split('?')[0].endswith('/first')) as first:
                    if after_restart:
                        frame.locator('.control-buttons button').filter(has_text='first').focus()
                        page.keyboard.press('ArrowUp')
                    else:
                        frame.locator('.control-buttons button').filter(has_text='first').click()
                assert first.value.json()['item']['id'] == own_rows[0]['data_id']
                expect(frame.locator('.annotation')).to_have_count(0 if all_skipped else 1)
                before_requests = len(requests)
                with page.expect_response(lambda response: response.url.split('?')[0].endswith('/next')):
                    frame.locator('body').press('ArrowRight')
                expect(frame.get_by_text('Sample was skipped')).to_be_visible()
                assert len(requests) == before_requests + 1, 'A keyboard action must not run twice after remount'
                press(frame, 'back')
                expect(frame.locator('.annotation')).to_have_count(0 if all_skipped else 1)
                press(frame, 'Last')
                expect(frame.get_by_text('No more samples available')).to_be_visible()
            assert dataset_rows(project.get_dataset('object-metadata' if image else 'text-metadata')) == metadata
            assert dataset_rows(project.get_dataset('object-labels' if image else 'text-labels')) == labels
            other_context.close()
        finally:
            browser.close()


def test_single_skipped_history(dss_client, annotators, history_app):
    """A single skipped item remains navigable after the queue is exhausted."""
    _, users = annotators
    project, webapp, webapp_id, _ = history_app
    base_url = dss_client.host.rstrip('/')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.environ.get('PLUGIN_TEST_BROWSER_CHANNEL'))
        try:
            context = login_page(browser, base_url, users[0])
            page = context.new_page()
            page.goto('{}/projects/{}/webapps/{}_/view'.format(base_url, project.project_key, webapp_id))
            frame = app_frame(page)
            press(frame, 'skip')
            for after_restart in (False, True):
                if after_restart:
                    webapp.start_or_restart_backend().wait_for_result()
                    page.reload()
                    frame = app_frame(page)
                expect(frame.get_by_text('No more samples available')).to_be_visible()
                frame.locator('.control-buttons button').filter(has_text='back').click()
                expect(frame.get_by_text('Sample was skipped')).to_be_visible()
                expect(frame.locator('.control-buttons button').filter(has_text='first')).to_be_disabled()
                press(frame, 'next')
        finally:
            browser.close()


@pytest.mark.parametrize('history_app', ['object-detection'], indirect=True)
def test_halting_gauge_for_equal_and_distinct_scores(dss_client, annotators, history_app):
    """Show a neutral indicator only for finite identical query scores."""
    _, users = annotators
    project, webapp, webapp_id, _ = history_app
    base_url = dss_client.host.rstrip('/')
    paths = [item['path'] for item in project.get_managed_folder('Sz5YxlDP').list_contents()['items']]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.environ.get('PLUGIN_TEST_BROWSER_CHANNEL'))
        try:
            context = login_page(browser, base_url, users[0])
            page = context.new_page()
            page.goto('{}/projects/{}/webapps/{}_/view'.format(base_url, project.project_key, webapp_id))
            frame = app_frame(page)
            expect(frame.get_by_text('Active learning unavailable')).to_be_visible()
            expect(frame.locator('.halting-criterion, .halting-neutral')).to_have_count(0)
            for name, scores, neutral in [('zero', [0.0, 0.0], True), ('one', [1.0, 1.0], True),
                                          ('single', [0.5], True), ('near', [0.5, 0.5001], False),
                                          ('mixed', [0.2, 0.8], False)]:
                dataset = upload_csv(project, 'gauge_' + name, [('path', 'uncertainty')] + list(zip(paths, scores)))
                settings = webapp.get_settings()
                settings.get_raw()['config']['queries_ds'] = dataset.name
                settings.save()
                webapp.start_or_restart_backend().wait_for_result()
                page.reload()
                frame = app_frame(page)
                expect(frame.get_by_text('Active learning enabled')).to_be_visible()
                if neutral:
                    expect(frame.locator('.halting-neutral')).to_be_visible()
                    expect(frame.locator('.halting-criterion')).to_have_count(0)
                else:
                    expect(frame.locator('.halting-neutral')).to_have_count(0)
                    expect(frame.locator('.halting-criterion')).to_be_visible()
                assert sorted(float(row['uncertainty']) for row in dataset_rows(dataset)) == sorted(scores)
        finally:
            browser.close()
