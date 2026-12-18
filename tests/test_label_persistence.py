import importlib.util
import json
import sys
import types
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd


class TestLabelPersistence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        utils = types.ModuleType("lal.utils")
        utils.get_local_categories = lambda: []
        path = Path(__file__).resolve().parents[1] / 'python-lib/lal/handlers/lal_handler.py'
        spec = importlib.util.spec_from_file_location('test_lal_handler', path)
        cls.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"lal.utils": utils}):
            from lal.classifiers.image_object_classifier import ImageObjectClassifier

            cls.image_classifier = ImageObjectClassifier
            cls.base_classifier = sys.modules["lal.classifiers.base_classifier"]
            spec.loader.exec_module(cls.module)

    def setUp(self):
        classifier = MagicMock()
        classifier.use_prelabeling = False
        classifier.get_raw_item_by_id.return_value = {'path': '/image.jpg'}
        classifier.serialize_label.side_effect = lambda label: str(label)
        classifier.get_session.return_value = 3
        meta = pd.DataFrame(columns=['label_id', 'label', 'date', 'data_id', 'status', 'comment', 'session', 'annotator'])
        labels = pd.DataFrame(columns=['label_id', 'path', 'label'])
        self.handler = self.module.LALHandler(classifier, 'label', meta, labels)
        self.handler.calculate_stats = MagicMock(return_value={})
        self.handler.save_item_label = MagicMock()
        self.handler.save_item_meta = MagicMock()

    def test_history_navigation_after_reloading_saved_annotations(self):
        for image in ("first-image", "second-image"):
            self.handler.label({"id": image, "label": ["cat"]}, "user")

        restarted = self.module.LALHandler(
            self.handler.classifier, "label",
            self.handler.meta_df.iloc[::-1], self.handler.labels_df,
        )
        restarted.classifier.deserialize_label.return_value = ["cat"]

        first = restarted.first("user")
        second = restarted.next(first["item"]["labelId"], "user")
        back = restarted.previous(second["item"]["labelId"], "user")

        self.assertEqual(first["item"]["id"], "first-image")
        self.assertEqual(second["item"]["id"], "second-image")
        self.assertEqual(back, first)

    def test_history_can_revisit_image_filtered_out_of_active_queue(self):
        box = {"label": "cat", "top": 0, "left": 0, "width": 10, "height": 10}
        self.handler.classifier.serialize_label.side_effect = json.dumps
        for image in ("/filtered.jpg", "/queued.jpg"):
            self.handler.label({"id": image, "label": [box]}, "user")

        folder = MagicMock()
        folder.list_paths_in_partition.return_value = ["/filtered.jpg", "/queued.jpg"]
        folder.get_download_stream.side_effect = lambda path: BytesIO(path.encode())
        queries = pd.DataFrame({"path": ["/queued.jpg"], "uncertainty": [1.0]})
        classifier = self.image_classifier(queries_df=queries, folder=folder,
                                           config={"labels_ds": "labels", "unlabeled": "images"})
        restarted = self.module.LALHandler(
            classifier, "label", self.handler.meta_df, self.handler.labels_df,
        )

        first = restarted.first("user")
        second = restarted.next(first["item"]["labelId"], "user")
        back = restarted.previous(second["item"]["labelId"], "user")

        self.assertEqual(classifier.get_all_item_ids_list(), ["/queued.jpg"])
        self.assertEqual(first["item"]["id"], "/filtered.jpg")
        self.assertEqual(first["annotation"]["label"], [box])
        self.assertIn("img", first["item"]["data"]["enriched"])
        self.assertNotIn("halting", first["item"]["data"])
        self.assertEqual(second["item"]["data"]["halting"], 0.0)
        self.assertEqual(back, first)

    def test_queue_and_halting_values_use_the_same_sorted_rows(self):
        folder = MagicMock()
        folder.list_paths_in_partition.return_value = ["/a.jpg", "/b.jpg", "/c.jpg", "/d.jpg"]
        folder.get_download_stream.side_effect = lambda path: BytesIO(path.encode())
        queries = pd.DataFrame({
            "path": ["/a.jpg", "/b.jpg", "/c.jpg", "/d.jpg"],
            "uncertainty": [0.8, 0.2, 0.2, 0.5],
        })
        sort_values = pd.DataFrame.sort_values
        calls = []

        def track_sort(frame, *args, **kwargs):
            calls.append(frame)
            return sort_values(frame, *args, **kwargs)

        with patch.object(pd.DataFrame, "sort_values", track_sort):
            with patch.object(self.base_classifier, "get_halting_values",
                              return_value=([10, 20, 30, 40], 0, 1)) as scores:
                classifier = self.image_classifier(
                    folder=folder, queries_df=queries,
                    config={"labels_ds": "labels", "unlabeled": "images"},
                )

        self.assertEqual(len(calls), 1)
        self.assertEqual(classifier.ordered_ids, ["/b.jpg", "/c.jpg", "/d.jpg", "/a.jpg"])
        self.assertEqual(scores.call_args.args[0].tolist(), [0.2, 0.2, 0.5, 0.8])
        self.assertEqual(classifier.halting_values_by_id,
                         {"/b.jpg": 10, "/c.jpg": 20, "/d.jpg": 30, "/a.jpg": 40})
        self.assertEqual(list(classifier.df_to_label.columns), ["path"])
        self.assertEqual(classifier.get_item_by_id("/b.jpg")["halting"], 10)
        self.assertEqual(classifier.get_item_by_id("/c.jpg")["halting"], 20)

    def test_label_relabel_and_skip_persist_single_record(self):
        result = self.handler.label({'id': 'image', 'label': ['cat']}, 'user')
        self.assertEqual(result['label_id'], 1)
        self.handler.label({'id': 'image', 'label': ['dog']}, 'user')
        self.assertEqual(len(self.handler.labels_df), 1)
        self.assertEqual(self.handler.labels_df.iloc[0]['label'], "['dog']")
        self.assertEqual(self.handler.meta_df.iloc[0]['status'], 'LABELED')
        self.handler.skip({'dataId': 'image', 'labelId': 1}, 'user')
        self.assertTrue(self.handler.labels_df.empty)
        self.assertEqual(len(self.handler.meta_df), 1)
        self.assertEqual(self.handler.meta_df.iloc[0]['status'], 'SKIPPED')
        self.assertEqual(self.handler.meta_df.iloc[0]['data_id'], 'image')
        self.handler.save_item_meta.assert_called()
        self.handler.save_item_label.assert_called()

    def test_history_count_is_specific_to_the_annotator(self):
        self.handler.label({'id': 'alice-image', 'label': ['cat']}, 'alice')
        self.handler.skip({'dataId': 'bob-image'}, 'bob')
        self.handler.classifier.format_labels_for_stats.return_value = pd.Series(['cat'])

        alice = self.module.LALHandler.calculate_stats(self.handler, 'alice')
        bob = self.module.LALHandler.calculate_stats(self.handler, 'bob')
        other = self.module.LALHandler.calculate_stats(self.handler, 'other')
        self.assertEqual((alice['history_count'], bob['history_count'], other['history_count']), (1, 1, 0))
        self.assertEqual(other['labeled'], 1)  # Shared totals do not indicate this user's history.

    def test_halting_is_neutral_only_for_finite_identical_scores(self):
        for scores, tied in [([0, 0], True), ([1, 1], True), ([0.7], True),
                             ([0.7, 0.7000001], False), ([0.1, 0.9], False),
                             ([float('nan'), 0.5], False), ([float('inf'), float('inf')], False)]:
            with self.subTest(scores=scores):
                paths = ['/{}.png'.format(i) for i in range(len(scores))]
                folder = MagicMock()
                folder.list_paths_in_partition.return_value = paths
                queries = pd.DataFrame({'path': paths, 'uncertainty': scores})
                with patch.object(self.base_classifier, 'get_halting_values',
                                  return_value=([0.5] * len(scores), 0.2, 0.8)):
                    classifier = self.image_classifier(folder, queries, {'labels_ds': 'labels', 'unlabeled': 'images'})
                self.assertIs(classifier.halting_tied, tied)
                self.assertEqual(classifier.ordered_ids, [row['path'] for _, row in queries.sort_values('uncertainty').iterrows()])


if __name__ == '__main__':
    unittest.main()
