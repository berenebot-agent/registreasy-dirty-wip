"""Tests for inventory metadata and repository names."""
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import inventory


class RepositoryNameTest(unittest.TestCase):
    def test_distribution_repository_paths(self):
        for name in ("team/my__app", "team/my---app", "a.b/c_d", "a" * 255):
            with self.subTest(name=name):
                self.assertTrue(inventory.valid_repo(name))
        for name in ("../app", "team//app", "team/APP", "my___app", "my.-app", "a" * 256):
            with self.subTest(name=name):
                self.assertFalse(inventory.valid_repo(name))

    def test_registry_paths_allow_a_leading_underscore(self):
        # The API may not name such a repository, but inventory must still
        # report its tag dates instead of silently showing none.
        self.assertTrue(inventory.valid_repo("test/test__app", inventory.REPO_DIR_RE))
        self.assertFalse(inventory.valid_repo("test/_app", inventory.REPO_DIR_RE))
        self.assertTrue(inventory.valid_repo("_test/app", inventory.REPO_DIR_RE))
        self.assertFalse(inventory.valid_repo("_test/app"))


class ManifestMetadataTest(unittest.TestCase):
    def test_size_for_selected_platform(self):
        index = {"manifests": [
            {"digest": "sha256:arm", "platform": {"os": "linux", "architecture": "arm64", "variant": "v8"}},
            {"digest": "sha256:child", "platform": {"os": "linux", "architecture": "amd64"}},
            {"digest": "sha256:attestation", "platform": {"os": "unknown", "architecture": "unknown"}},
        ]}
        manifest = {"config": {"digest": "sha256:config", "size": 10}, "layers": [{"size": 100}, {"size": 200}]}
        with mock.patch.object(inventory, "request", side_effect=[(index, {"Docker-Content-Digest": "sha256:index"}), (manifest, {}), ({"created": "date"}, {})]):
            result = inventory.tag_metadata("repo", "latest")
        self.assertEqual((result["digest"], result["size_bytes"], result["platform"], result["built_at"]), ("sha256:index", 310, "linux/amd64", "date"))
        self.assertEqual(result["platforms"], ["linux/arm64/v8", "linux/amd64"])

    def test_single_platform_from_config(self):
        manifest = {"config": {"digest": "sha256:config", "size": 10}, "layers": []}
        with mock.patch.object(inventory, "request", side_effect=[(manifest, {}), ({"os": "linux", "architecture": "arm64"}, {})]):
            result = inventory.tag_metadata("repo", "tag")
        self.assertEqual((result["platform"], result["platforms"]), ("linux/arm64", ["linux/arm64"]))

    def test_arm_only_index(self):
        index = {"manifests": [{"digest": "sha256:arm", "platform": {"os": "linux", "architecture": "arm64"}}]}
        with mock.patch.object(inventory, "request", side_effect=[(index, {}), ({"config": {"size": 10}, "layers": []}, {})]):
            result = inventory.tag_metadata("repo", "tag")
        self.assertEqual((result["platform"], result["platforms"]), ("linux/arm64", ["linux/arm64"]))

    def test_missing_platform_metadata(self):
        manifest = {"config": {"size": 10}, "layers": []}
        with mock.patch.object(inventory, "request", return_value=(manifest, {})):
            self.assertEqual(inventory.tag_metadata("repo", "tag")["platforms"], [])

    def test_incomplete_sizes_are_unavailable(self):
        manifest = {"config": {"size": 10}, "layers": [{"size": 100}, {}]}
        with mock.patch.object(inventory, "request", return_value=(manifest, {})):
            self.assertIsNone(inventory.tag_metadata("repo", "tag")["size_bytes"])

    def test_empty_image_and_failed_metadata(self):
        manifest = {"config": {"size": 10}, "layers": []}
        with mock.patch.object(inventory, "request", return_value=(manifest, {})):
            self.assertEqual(inventory.tag_metadata("repo", "tag")["size_bytes"], 10)
        with mock.patch.object(inventory, "request", side_effect=ValueError), mock.patch.object(inventory, "tag_updated", return_value=None):
            self.assertIsNone(inventory.tag_entry("repo", "tag")["size_bytes"])


class RegistrySizeTest(unittest.TestCase):
    def test_stored_files_and_empty_registry(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(inventory, "DATA", pathlib.Path(directory)):
            self.assertEqual(inventory.registry_size(), 0)
            root = pathlib.Path(directory) / "docker/registry/v2"
            (root / "blobs").mkdir(parents=True)
            (root / "blobs" / "data").write_bytes(b"12345")
            (root / "metadata").write_bytes(b"123")
            self.assertEqual(inventory.registry_size(), 8)

    def test_unreadable_registry_is_unavailable(self):
        with mock.patch.object(inventory, "DATA", pathlib.Path("/data")), mock.patch.object(pathlib.Path, "exists", return_value=True), mock.patch.object(inventory.os, "walk", side_effect=OSError):
            self.assertIsNone(inventory.registry_size())


class DeleteCollectionTest(unittest.TestCase):
    def test_empty_repository_delete_preserves_nested_repository(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(inventory, 'DATA', pathlib.Path(directory)), \
                mock.patch.object(inventory, 'GC_LOCK', pathlib.Path(directory) / 'gc.lock'), \
                mock.patch.object(inventory, 'paged', side_effect=lambda path, key: ['team'] if key == 'repositories' else []):
            root = pathlib.Path(directory) / 'docker/registry/v2/repositories/team'
            (root / '_manifests/revisions').mkdir(parents=True)
            (root / '_manifests/revisions/link').write_text('untagged')
            (root / 'child/_manifests').mkdir(parents=True)
            preview = inventory.delete_images({'repo': 'team', 'preview': True})
            self.assertEqual(preview['scope'], 'empty_repository')
            self.assertTrue((root / '_manifests').exists())
            result = inventory.delete_images({'repo': 'team', 'plan_id': preview['plan_id']})
            self.assertTrue(result['deleted'])
            self.assertFalse((root / '_manifests').exists())
            self.assertTrue((root / 'child/_manifests').exists())
            self.assertTrue((pathlib.Path(directory) / '.registreasy-gc-pending').exists())

    def test_empty_repository_rejects_changed_state_and_uploads(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(inventory, 'DATA', pathlib.Path(directory)), \
                mock.patch.object(inventory, 'GC_LOCK', pathlib.Path(directory) / 'gc.lock'), \
                mock.patch.object(inventory, 'paged', side_effect=lambda path, key: ['team'] if key == 'repositories' else []):
            root = pathlib.Path(directory) / 'docker/registry/v2/repositories/team'
            (root / '_manifests').mkdir(parents=True)
            preview = inventory.delete_images({'repo': 'team', 'preview': True})
            (root / '_manifests/new').write_text('changed')
            with self.assertRaises(inventory.Conflict):
                inventory.delete_images({'repo': 'team', 'plan_id': preview['plan_id']})
            (root / '_uploads/upload').mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, 'uploads in progress'):
                inventory.delete_images({'repo': 'team', 'preview': True})
            self.assertTrue((root / '_manifests/new').exists())

    def test_empty_repository_must_exist_in_catalog(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(inventory, 'DATA', pathlib.Path(directory)), \
                mock.patch.object(inventory, 'GC_LOCK', pathlib.Path(directory) / 'gc.lock'), \
                mock.patch.object(inventory, 'paged', return_value=[]):
            (pathlib.Path(directory) / 'docker/registry/v2/repositories/missing').mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, 'repository not found'):
                inventory.delete_images({'repo': 'missing', 'preview': True})

    def test_confirmed_delete_queues_collection_before_mutation(self):
        digest = 'sha256:' + 'a' * 64
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(inventory, 'DATA', pathlib.Path(directory)), \
                mock.patch.object(inventory, 'GC_LOCK', pathlib.Path(directory) / 'gc.lock'), \
                mock.patch.object(inventory, 'paged', return_value=['latest']), \
                mock.patch.object(inventory, 'tag_digests', return_value={'latest': digest}):
            preview = inventory.delete_images({'repo': 'example', 'tag': 'latest', 'preview': True})
            marker = pathlib.Path(directory) / '.registreasy-gc-pending'
            self.assertFalse(marker.exists())

            def delete(*args):
                self.assertTrue(marker.exists())
                return 202, {}

            with mock.patch.object(inventory, 'call', side_effect=delete):
                result = inventory.delete_images({'repo': 'example', 'tag': 'latest', 'plan_id': preview['plan_id']})
            self.assertTrue(result['deleted'])
            self.assertTrue(marker.exists())

    def test_failed_delete_leaves_collection_pending(self):
        digest = 'sha256:' + 'b' * 64
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(inventory, 'DATA', pathlib.Path(directory)), \
                mock.patch.object(inventory, 'GC_LOCK', pathlib.Path(directory) / 'gc.lock'), \
                mock.patch.object(inventory, 'paged', return_value=['latest']), \
                mock.patch.object(inventory, 'tag_digests', return_value={'latest': digest}):
            preview = inventory.delete_images({'repo': 'example', 'preview': True})
            with mock.patch.object(inventory, 'call', return_value=(500, {})), self.assertRaises(ValueError):
                inventory.delete_images({'repo': 'example', 'plan_id': preview['plan_id']})
            self.assertTrue((pathlib.Path(directory) / '.registreasy-gc-pending').exists())
