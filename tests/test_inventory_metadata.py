"""Tests for inventory metadata and repository names."""
import pathlib
import sys
import tempfile
import threading
import urllib.error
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


class InventoryCacheTest(unittest.TestCase):
    def test_only_tagged_or_unavailable_repositories_are_listed(self):
        missing = urllib.error.HTTPError("", 404, "", {}, None)
        with mock.patch.object(inventory, "paged", side_effect=[
            ["tagged", "empty", "missing", "unavailable"], ["one"], [], missing, OSError(),
        ]), mock.patch.object(inventory, "tag_entry", return_value={"tag": "one", "tag_updated_at": None}):
            result = inventory.inventory()
        self.assertEqual(result["repository_count"], 2)
        self.assertEqual(result["tag_count"], 1)
        self.assertEqual({entry["name"]: entry.get("error") for entry in result["repositories"]},
                         {"tagged": None, "unavailable": "tags_unavailable"})

    def test_cache_lifetime_starts_after_refresh_finishes(self):
        values = [{"repositories": []}, {"repositories": ["repo"]}]
        with mock.patch.object(inventory, "CACHE", {"at": 0, "data": None}), \
                mock.patch.object(inventory, "inventory", side_effect=values) as refresh, \
                mock.patch.object(inventory.time, "monotonic", side_effect=[5, 35, 54, 55, 57]):
            self.assertIs(inventory.cached_inventory(), values[0])
            self.assertIs(inventory.cached_inventory(), values[0])
            self.assertIs(inventory.cached_inventory(), values[1])
            self.assertEqual(refresh.call_count, 2)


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


class HealthTest(unittest.TestCase):
    def test_storage_recovers_after_a_full_disk(self):
        def full(path, _):
            path.touch()
            raise OSError(28, "No space left on device")
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(inventory, "DATA", pathlib.Path(directory)), \
                mock.patch.object(inventory, "request", return_value=({}, {})):
            with mock.patch.object(pathlib.Path, "write_text", full):
                self.assertFalse(inventory.health()["storage"]["writable"])
            self.assertEqual(list(pathlib.Path(directory).iterdir()), [])
            self.assertEqual(inventory.health()["status"], "ok")


class ManifestDependencyTest(unittest.TestCase):
    def test_null_lists_and_subject_mean_no_dependencies(self):
        manifest = {"schemaVersion": 2, "manifests": None, "subject": None}
        with mock.patch.object(inventory, "request", return_value=(manifest, {})):
            self.assertEqual(inventory.manifest_dependencies("repo", "digest"), (set(), set(), None))

    def test_malformed_dependencies_are_still_refused(self):
        for extra in ({"manifests": {}}, {"manifests": [None]}, {"subject": {}}):
            with self.subTest(extra=extra), mock.patch.object(
                    inventory, "request", return_value=({"schemaVersion": 2, **extra}, {})):
                with self.assertRaises(ValueError):
                    inventory.manifest_dependencies("repo", "digest")


class DeleteCollectionTest(unittest.TestCase):
    child = "sha256:" + "a" * 64
    index = "sha256:" + "b" * 64
    other = "sha256:" + "c" * 64

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.data = pathlib.Path(directory)
        self.enterContext(mock.patch.object(inventory, "DATA", self.data))
        self.enterContext(mock.patch.object(inventory.maintenance, "DATA", self.data))
        self.enterContext(mock.patch.object(inventory.maintenance, "LOCK", self.data / "gc.lock"))
        self.tags = {"latest": self.child}
        self.references = {}
        self.subjects = {}
        self.enterContext(mock.patch.object(inventory, "paged", side_effect=lambda *_: list(self.tags)))
        self.enterContext(mock.patch.object(inventory, "tag_digests", side_effect=lambda *_: self.tags))
        self.enterContext(mock.patch.object(inventory, "request", side_effect=self.manifest))
        self.revision(self.child)

    def manifest(self, path, _):
        digest = path.rsplit("/", 1)[-1]
        subject = self.subjects.get(digest)
        return {"schemaVersion": 2, "manifests": [{"digest": child} for child in self.references.get(digest, set())],
                "subject": subject and {"digest": subject}}, {}

    def revision(self, digest):
        path = self.data / "docker/registry/v2/repositories/team/_manifests/revisions/sha256" / digest[7:]
        path.mkdir(parents=True)
        (path / "link").write_text(digest)

    def preview(self, **kwargs):
        return inventory.delete_images({"repo": "team", "preview": True, **kwargs})

    def confirm(self, preview):
        return inventory.delete_images({"repo": "team", "tag": preview["tag"], "plan_id": preview["plan_id"]})

    def test_empty_repository_keeps_metadata(self):
        self.tags.clear()
        with self.assertRaisesRegex(ValueError, "no tags"):
            self.preview()
        self.assertTrue((self.data / "docker/registry/v2/repositories/team/_manifests").exists())

    def test_alias_and_retained_index_refused(self):
        self.tags["alias"] = self.child
        with self.assertRaisesRegex(ValueError, "also has tags: alias"):
            self.preview(tag="latest")
        del self.tags["alias"]
        preview = self.preview(tag="latest")
        self.revision(self.index)
        self.references[self.index] = {self.child}
        with self.assertRaisesRegex(ValueError, "referenced by retained manifest"):
            self.confirm(preview)

    def test_changed_tags_refused_before_mutation(self):
        preview = self.preview()
        self.tags["new"] = self.child
        with self.assertRaises(inventory.Conflict):
            self.confirm(preview)

    def test_bulk_delete_order_and_partial_outcome(self):
        self.tags.update(index=self.index, other=self.other)
        self.revision(self.index)
        self.revision(self.other)
        self.references[self.index] = {self.child}
        preview = self.preview()
        self.assertLess(preview["digests"].index(self.index), preview["digests"].index(self.child))
        marker = self.data / inventory.maintenance.PENDING
        self.assertFalse(marker.exists())

        def remove(_, digest):
            self.assertTrue(marker.exists())
            return "deleted" if digest == self.index else "unknown"

        with mock.patch.object(inventory, "remove_manifest", side_effect=remove) as deletion:
            result = self.confirm(preview)
        self.assertEqual(deletion.call_count, 2)
        self.assertEqual(result["outcome"], "partial")
        self.assertEqual([row["status"] for row in result["outcomes"]], ["deleted", "unknown", "unattempted"])
        self.assertTrue(marker.exists())
        self.assertFalse(inventory.maintenance.active())

    def test_selected_subset_preview_and_confirm(self):
        self.tags.update(index=self.index, other=self.other)
        self.revision(self.index)
        self.revision(self.other)
        self.references[self.index] = {self.child}
        preview = inventory.delete_images({"repo": "team", "tags": ["latest", "index"], "preview": True})
        self.assertEqual(preview["scope"], "selected")
        self.assertEqual(preview["tags"], ["index", "latest"])
        self.assertEqual(preview["digests"], [self.index, self.child])
        with mock.patch.object(inventory, "remove_manifest", return_value="deleted") as deletion:
            result = inventory.delete_images({"repo": "team", "tags": preview["tags"], "plan_id": preview["plan_id"]})
        self.assertEqual(result["outcome"], "confirmed")
        self.assertEqual([call.args[1] for call in deletion.call_args_list], [self.index, self.child])

    def test_selected_subset_refusals(self):
        self.tags.update(index=self.index, other=self.other, alias=self.child)
        self.revision(self.index)
        self.revision(self.other)
        self.references[self.index] = {self.child}
        with self.assertRaisesRegex(ValueError, "also has tags: alias"):
            inventory.delete_images({"repo": "team", "tags": ["latest"], "preview": True})
        del self.tags["alias"]
        with self.assertRaisesRegex(ValueError, "referenced by retained manifest"):
            inventory.delete_images({"repo": "team", "tags": ["latest"], "preview": True})
        with self.assertRaisesRegex(ValueError, "tag not found"):
            inventory.delete_images({"repo": "team", "tags": ["index", "nope"], "preview": True})
        for body in ({"tags": []}, {"tags": ["bad tag"]}, {"tags": "latest"}):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "invalid tags"):
                inventory.delete_images({"repo": "team", "preview": True, **body})
        with self.assertRaisesRegex(ValueError, "either tag or tags"):
            inventory.delete_images({"repo": "team", "tag": "latest", "tags": ["latest"], "preview": True})
        preview = inventory.delete_images({"repo": "team", "tags": ["latest", "index", "latest"], "preview": True})
        self.assertEqual(preview["tags"], ["index", "latest"])
        with self.assertRaises(inventory.Conflict):
            inventory.delete_images({"repo": "team", "tags": ["index", "latest", "other"], "plan_id": preview["plan_id"]})
        del self.tags["latest"]
        with self.assertRaises(inventory.Conflict):
            inventory.delete_images({"repo": "team", "tags": preview["tags"], "plan_id": preview["plan_id"]})

    def test_index_cleanup_rechecks_tags_and_retained_references(self):
        nested, shared, retagged, retained, by_digest = ("sha256:" + c * 64 for c in "def01")
        self.tags = {"latest": self.index}
        for digest in (self.index, nested, shared, retagged, retained, by_digest):
            self.revision(digest)
        self.references.update({self.index: {nested}, nested: {self.child, shared, retagged}, retained: {shared}})

        def remove(_, digest):
            revision = self.data / "docker/registry/v2/repositories/team/_manifests/revisions/sha256" / digest[7:]
            (revision / "link").unlink()
            return "deleted"

        with mock.patch.object(inventory, "remove_manifest", side_effect=remove) as deletion:
            self.assertTrue(self.confirm(self.preview())["deleted"])
            self.assertEqual(deletion.call_args_list, [mock.call("team", self.index)])
            self.tags = {"new": retagged}
            inventory.prune_index_children()
            self.assertEqual(deletion.call_args_list, [mock.call("team", digest) for digest in
                                                      (self.index, nested, self.child)])
            inventory.prune_index_children()
            self.assertEqual(deletion.call_count, 3)

    def attach(self, digest, subject):
        self.revision(digest)
        self.subjects[digest] = subject

    def remove(self, _, digest):
        revision = self.data / "docker/registry/v2/repositories/team/_manifests/revisions/sha256" / digest[7:]
        (revision / "link").unlink()
        self.tags = {tag: target for tag, target in self.tags.items() if target != digest}
        return "deleted"

    def test_attachments_and_their_lists_go_with_the_image(self):
        signature, nested, current, old, unrelated = ("sha256:" + c * 64 for c in "def01")
        self.tags.update({"other": self.other, self.child.replace(":", "-"): current})
        self.revision(self.other)
        self.attach(signature, self.child)
        self.attach(nested, signature)
        self.attach(unrelated, self.other)
        for digest in (current, old):
            self.revision(digest)
            self.references[digest] = {signature}
        preview = self.preview(tag="latest")
        self.assertEqual((preview["attachments"], preview["attachments_at_collection"]), (2, 0))
        self.assertEqual(set(preview["digests"]), {self.child, signature, nested, current, old})
        self.assertEqual(set(preview["digests"]) - set(preview["attachment_digests"]), {self.child})
        self.assertEqual(preview["digests"][-1], self.child)
        with mock.patch.object(inventory, "remove_manifest", side_effect=self.remove):
            self.assertEqual(self.confirm(preview)["outcome"], "confirmed")
        self.assertEqual(self.tags, {"other": self.other})

    def test_attachment_changes_make_the_plan_stale(self):
        preview = self.preview(tag="latest")
        self.attach(self.other, self.child)
        with mock.patch.object(inventory, "remove_manifest") as deletion, self.assertRaises(inventory.Conflict):
            self.confirm(preview)
        deletion.assert_not_called()

    def test_tagged_or_shared_attachments_are_not_removed(self):
        self.attach(self.other, self.child)
        self.tags["signature"] = self.other
        with self.assertRaisesRegex(ValueError, "referenced by retained manifest"):
            self.preview(tag="latest")
        del self.tags["signature"]
        self.revision(self.index)
        self.tags["release"] = self.index
        self.references[self.index] = {self.other}
        with self.assertRaisesRegex(ValueError, "referenced by retained manifest"):
            self.preview(tag="latest")

    def test_child_attachments_are_collected_unless_the_child_is_used_again(self):
        signature, listing, reused = ("sha256:" + c * 64 for c in "def")
        for reuse in (True, False):
            self.tags = {"latest": self.index, self.child.replace(":", "-"): listing}
            if reuse:
                self.attach(signature, self.child)
                self.revision(listing)
                self.references.update({self.index: {self.child}, listing: {signature}, reused: {self.child}})
                self.revision(reused)
                (self.data / "docker/registry/v2/repositories/team/_manifests/revisions/sha256" / reused[7:] / "link").unlink()
            link = self.data / "docker/registry/v2/repositories/team/_manifests/revisions/sha256" / self.index[7:] / "link"
            link.parent.mkdir(exist_ok=True)
            link.write_text(self.index)
            with self.subTest(reuse=reuse), \
                    mock.patch.object(inventory, "remove_manifest", side_effect=self.remove) as deletion:
                preview = self.preview(tag="latest")
                self.assertEqual((preview["attachments"], preview["attachments_at_collection"]), (0, 1))
                self.confirm(preview)
                self.assertEqual([call.args[1] for call in deletion.call_args_list], [self.index])
                again = link.parent.parent / reused[7:] / "link"
                if reuse:
                    again.write_text(reused)
                inventory.prune_index_children()
                removed = [call.args[1] for call in deletion.call_args_list[1:]]
                self.assertEqual(removed, [] if reuse else [listing, signature, self.child])
                again.unlink(missing_ok=True)

    def test_http_error_and_timeout_have_distinct_outcomes(self):
        for effect, status in ((urllib.error.HTTPError("", 404, "", {}, None), "refused"),
                               (urllib.error.HTTPError("", 500, "", {}, None), "unknown"),
                               (TimeoutError(), "unknown"), ((202, {}), "deleted")):
            with self.subTest(status=status), mock.patch.object(inventory, "call") as call:
                if isinstance(effect, Exception):
                    call.side_effect = effect
                else:
                    call.return_value = effect
                self.assertEqual(inventory.remove_manifest("team", self.child), status)


class RepositoryGateTest(unittest.TestCase):
    def test_delete_holds_only_its_own_repository(self):
        gate, order = inventory.RepositoryGate(), []

        def push(repo):
            with gate.push(repo) as waited:
                order.append((repo, waited))

        with gate.delete("team"):
            push("other")
            held = threading.Thread(target=push, args=("team",))
            held.start()
            held.join(0.1)
            self.assertTrue(held.is_alive())
            order.append("deleted")
        held.join(5)
        self.assertEqual(order, [("other", False), "deleted", ("team", True)])
        self.assertEqual((gate.pushes, gate.deleting), ({}, set()))

    def test_waits_are_bounded_and_release_the_repository(self):
        gate = inventory.RepositoryGate()
        with mock.patch.object(inventory, "PUSH_WAIT_SECONDS", 0.01), \
                mock.patch.object(inventory, "DELETE_WAIT_SECONDS", 0.01):
            with gate.delete("team"), self.assertRaises(inventory.PushBlocked):
                with gate.push("team"):
                    self.fail("the push ran during a delete")
            with gate.push("team"), gate.push("team"), self.assertRaises(inventory.Conflict):
                with gate.delete("team"):
                    self.fail("the delete ran during a push")
        with gate.delete("team"):
            pass
