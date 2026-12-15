"""Translation output integrity, repeat runs, and interrupted publishing."""

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import translate
from translation_io import write_text_if_changed, write_zip_if_changed


class TranslationOutputTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def test_unchanged_json_keeps_original_file(self):
        target = self.root / "text.json"
        self.assertTrue(translate.write_json(target, {"Name": "台灣"}))
        before = target.stat()
        self.assertFalse(translate.write_json(target, {"Name": "台灣"}))
        self.assertEqual(target.stat().st_ino, before.st_ino)
        self.assertEqual(target.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertEqual(json.loads(target.read_text()), {"Name": "台灣"})

    def test_failed_publish_preserves_old_file_and_cleans_temporary(self):
        target = self.root / "text.json"
        target.write_text("old")
        with patch("translation_io.os.replace", side_effect=PermissionError("blocked")):
            with self.assertRaises(PermissionError):
                write_text_if_changed(target, "new")
        self.assertEqual(target.read_text(), "old")
        self.assertEqual(list(self.root.iterdir()), [target])

    def test_zip_updates_changed_members_and_removes_obsolete_members(self):
        source = self.root / "text.json"
        source.write_text("first")
        target = self.root / "data.zip"
        self.assertTrue(write_zip_if_changed(target, [source]))
        before = target.stat()
        self.assertFalse(write_zip_if_changed(target, [source]))
        self.assertEqual(target.stat().st_ino, before.st_ino)
        self.assertEqual(target.stat().st_mtime_ns, before.st_mtime_ns)
        source.write_text("changed")
        self.assertTrue(write_zip_if_changed(target, [source]))
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(archive.read(source.name), b"changed")
            self.assertIsNone(archive.testzip())
        with zipfile.ZipFile(target, "a") as archive:
            archive.writestr("obsolete.json", "old")
        self.assertTrue(write_zip_if_changed(target, [source]))
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(archive.namelist(), [source.name])

    def test_damaged_zip_is_rebuilt(self):
        source = self.root / "text.json"
        source.write_text("valid")
        target = self.root / "data.zip"
        target.write_bytes(b"incomplete archive")
        self.assertTrue(write_zip_if_changed(target, [source]))
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(archive.read(source.name), b"valid")

    def test_zip_failure_preserves_old_archive(self):
        source = self.root / "text.json"
        source.write_text("old")
        target = self.root / "data.zip"
        write_zip_if_changed(target, [source])
        original = target.read_bytes()
        source.write_text("new")
        with patch("translation_io.zipfile.ZipFile.write", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                write_zip_if_changed(target, [source])
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(set(self.root.iterdir()), {source, target})

    def test_language_build_is_repeatable_and_translates_zip_contents(self):
        source = self.root / "zh"
        source.mkdir()
        document = {"Language": "Zh", "Name": "台灣", "id": 7}
        (source / "EventList.json").write_text(json.dumps(document))
        with patch.object(translate, "DATA_DIR", self.root), \
             patch.object(translate, "SOURCE_DIR", source), \
             patch.object(translate, "load_translations", return_value=({"台灣": "Taiwan"}, None)), \
             patch.object(translate, "log"):
            self.assertTrue(translate.build_language("en"))
            outputs = list((self.root / "en").iterdir())
            before = {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in outputs}
            self.assertTrue(translate.build_language("en"))
            self.assertEqual(before, {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in outputs})
        with zipfile.ZipFile(self.root / "en/Event-json.zip") as archive:
            self.assertEqual(json.loads(archive.read("EventList.json")),
                             {"Language": "En", "Name": "Taiwan", "id": 7})


if __name__ == "__main__":
    unittest.main()
