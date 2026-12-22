"""Tests of the desktop app. Skipped when PySide6 is not installed."""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from unittest import mock

import turbozip as tz

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QMimeData, QPointF, QSettings, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    from PySide6.QtWidgets import QApplication

    import turbozip_gui as gui
except ImportError:
    gui = None


@unittest.skipIf(gui is None, "PySide6 is not installed")
class AppTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = os.path.realpath(folder.name)
        self.src = os.path.join(self.tmp, "My files")
        os.makedirs(os.path.join(self.src, "sub", "deep"))
        for name, data in (("a.txt", b"a" * 5000), ("sub/b.txt", b"b"),
                           ("sub/deep/c & d.txt", b"c")):
            with open(os.path.join(self.src, name), "wb") as f:
                f.write(data)
        settings = QSettings(os.path.join(self.tmp, "s.ini"), QSettings.IniFormat)
        self.window = gui.Window(settings)
        self.window.show()
        self.addCleanup(self.finish)

    def finish(self):
        self.until(lambda: not self.window.busy())
        self.window.close()

    def until(self, condition, limit=20):
        end = time.monotonic() + limit
        while not condition():
            self.app.processEvents()
            time.sleep(0.002)
            self.assertLess(time.monotonic(), end, "timed out")

    def drop(self, path, x=0.5):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(path)])
        place = QPointF(self.window.width() * x, 200)
        self.window.dragEnterEvent(QDragEnterEvent(
            place.toPoint(), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier))
        self.assertTrue(self.window.overlay.isVisible())
        self.window.dropEvent(QDropEvent(place, Qt.CopyAction, data, Qt.LeftButton,
                                         Qt.NoModifier))
        self.assertFalse(self.window.overlay.isVisible())

    def compressed(self):
        self.drop(self.src)
        page = self.window.compress
        self.until(lambda: page.rows()[0].files is not None)
        self.assertEqual(page.rows()[0].files, 3)
        page.go.click()
        self.until(lambda: not self.window.busy())
        return os.path.join(self.tmp, "My files.zip")

    def opened(self):
        path = self.compressed()
        self.drop(path, 0.2)                  # left half: open the archive
        page = self.window.archive
        self.until(lambda: page.listing)
        return page

    def test_drop_and_compress(self):
        path = self.compressed()
        self.assertEqual(len(zipfile.ZipFile(path).namelist()), 3)
        self.assertIn("is ready", self.window.job.title.full)
        # The next suggestion must not replace the archive just made.
        self.assertEqual(self.window.compress.name.text(), "My files (2).zip")

    def test_drop_zip_on_right_half_adds_it(self):
        path = self.compressed()
        self.drop(path, 0.8)
        self.assertEqual(len(self.window.compress.rows()), 2)

    def test_browse_search_and_extract_selection(self):
        page = self.opened()
        self.assertEqual([r.name for r in page.model.rows], ["My files"])
        page.enter(page.model.index(0, 0))
        self.assertEqual([r.name for r in page.model.rows], ["sub", "a.txt"])
        page.table.selectRow(0)
        self.assertEqual(page.go.text(), "Extract 1 item")
        page.go.click()
        self.until(lambda: not self.window.busy())
        out = os.path.join(self.tmp, "My files (2)", "My files")
        self.assertEqual(os.listdir(out), ["sub"])
        self.assertTrue(os.path.exists(os.path.join(out, "sub", "deep", "c & d.txt")))
        page.search.setText("DEEP txt")
        self.until(lambda: page.model.flat)
        self.assertEqual(len(page.model.rows), 1)
        page.search.setText("zzz")
        self.until(lambda: not page.model.rows)
        self.assertIn("No files match", page.nothing.text())

    def test_sorting_keeps_selection_and_folders_first(self):
        page = self.opened()
        page.go_to("My files/")
        page.table.selectRow(1)
        page.table.sortByColumn(1, Qt.DescendingOrder)
        self.assertEqual([r.name for r in page.model.rows], ["sub", "a.txt"])
        self.assertEqual([r.name for r in page.selected()], ["a.txt"])

    def test_integrity_check(self):
        page = self.opened()
        page.test.click()
        self.until(lambda: not self.window.busy())
        self.assertIn("intact", self.window.job.title.full)

    def test_broken_archive_shows_a_message(self):
        path = os.path.join(self.tmp, "bad.zip")
        with open(path, "wb") as f:
            f.write(b"not a zip")
        self.window.open_archive(path)
        self.until(lambda: self.window.job.isVisible())
        self.assertIn("not a zip archive", self.window.job.detail.text())

    def test_replace_asks_first(self):
        path = os.path.join(self.tmp, "old.zip")
        with open(path, "wb") as f:
            f.write(b"precious")
        self.window.compress.add([self.src])
        self.window.compress.name.setText("old")
        with mock.patch.object(self.window, "confirm", return_value=False) as ask:
            self.window.compress.start()
        ask.assert_called_once()
        self.assertFalse(self.window.busy())
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"precious")

    def test_cancel_and_close_while_working(self):
        def slow(task):
            while not task.cancel.is_set():
                time.sleep(0.005)
            raise tz.Cancelled()
        job = self.window.job
        job.run("Compressing", "x.zip", slow, None)
        job.stop.click()
        self.until(lambda: not self.window.busy())
        self.assertIn("cancelled", job.title.full)
        job.run("Compressing", "x.zip", slow, None)
        with mock.patch.object(self.window, "confirm", return_value=True):
            self.window.close()
        self.assertTrue(self.window.isVisible())
        self.until(lambda: not self.window.isVisible())

    def test_callbacks_run_in_the_window_thread(self):
        seen = []

        def note(*_):
            seen.append(threading.current_thread())

        def work(task):
            task.report(1, 2, 0, 1)
            return 1
        task = gui.Task(work)
        task.progress.connect(note)
        task.done.connect(lambda _: note())
        task.start()
        self.until(lambda: len(seen) == 2)
        self.assertEqual(set(seen), {threading.main_thread()})

    def test_odd_archive_layouts(self):
        path = os.path.join(self.tmp, "odd.zip")
        with zipfile.ZipFile(path, "w") as z:
            for name in ("a/b/c/", "/abs/x", "..\\up", "a//double", "top"):
                z.writestr(name, b"")
        listing = gui.Listing(path)
        self.assertEqual(listing.root.count, 4)

    def test_workers_do_not_load_the_interface(self):
        for name in ("turbozip.py", "turbozip_gui.py"):
            code = subprocess.run(
                [sys.executable, "-c", PROBE, name], capture_output=True, text=True,
                timeout=60, cwd=os.path.dirname(os.path.abspath(tz.__file__)))
            self.assertIn("LOADED False", code.stdout, code.stderr)


# Starts the app the way the Run button does, then asks a worker what it loaded.
PROBE = """
import os, runpy, sys
sys.path.insert(0, os.getcwd())
import PySide6.QtWidgets as w, turbozip
def fake(*_):
    main = sys.modules["__main__"]
    main.__dict__.setdefault("__file__", None)
    with turbozip.Pool(2, True) as pool:
        future = pool.executor.submit(eval, "'PySide6' in __import__('sys').modules")
        print("LOADED", future.result(), flush=True)
    return 0
w.QApplication.exec = fake
sys.argv = [sys.argv[1]]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


if __name__ == "__main__":
    unittest.main()
