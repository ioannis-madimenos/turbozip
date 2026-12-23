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
        out = os.path.join(self.tmp, "My files (2)")    # not "My files/My files"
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

    def set_up_items(self):
        page = self.window.compress
        page.add([self.src])
        self.until(lambda: page.rows()[0].files is not None)
        return page

    def test_filters_update_the_count_and_the_archive(self):
        page = self.set_up_items()
        page.exclude.setText("deep, *.log")
        self.until(lambda: page.rows()[0].files == 2)
        self.assertIn("(1 on)", page.more.text())
        page.go.click()
        self.until(lambda: not self.window.busy())
        names = zipfile.ZipFile(os.path.join(self.tmp, "My files.zip")).namelist()
        self.assertEqual(sorted(names), ["My files/a.txt", "My files/sub/b.txt"])
        page.reset_more()
        self.assertEqual(page.more.text(), "More options")

    def test_without_the_top_folder(self):
        page = self.set_up_items()
        self.assertTrue(page.inside.isVisible())
        page.inside.setChecked(True)
        self.assertIn("Only what is inside", page.inside_hint.text())
        page.go.click()
        self.until(lambda: not self.window.busy())
        path = os.path.join(self.tmp, "My files.zip")
        self.assertEqual(sorted(zipfile.ZipFile(path).namelist()),
                         ["a.txt", "sub/b.txt", "sub/deep/c & d.txt"])
        out = os.path.join(self.tmp, "target")
        os.mkdir(out)
        self.window.open_archive(path)
        archive = self.window.archive
        self.until(lambda: archive.listing)
        with mock.patch.object(gui.Picker, "ask", return_value=[out]):
            archive.pick_destination()
        self.assertEqual(archive.destination, os.path.join(out, "My files"))
        archive.wrap.setChecked(False)
        self.assertEqual(archive.destination, out)
        archive.go.click()
        self.until(lambda: not self.window.busy())
        self.assertEqual(sorted(os.listdir(out)), ["a.txt", "sub"])
        archive.go.click()                    # again: nothing is replaced
        self.until(lambda: not self.window.busy())
        self.assertIn("already exist", self.window.job.detail.text())
        archive.wrap.setChecked(True)
        self.assertEqual(archive.destination, os.path.join(out, "My files"))
        page.clear()
        page.add([os.path.join(self.src, "a.txt")])
        self.assertFalse(page.inside.isVisible())

    def picker(self, kind, start=None):
        made = gui.Picker(self.window, kind, "Title", "Add", start or self.src)
        self.addCleanup(made.done, 0)
        made.show()
        self.until(lambda: made.here and not made.loading)
        return made

    def names(self, picker):
        return [r.name for r in picker.model.rows]

    def test_picker_takes_files_and_folders_together(self):
        page = self.picker("items")
        self.assertEqual(self.names(page), ["sub", "a.txt"])
        self.assertEqual(page.go.text(), "Add this folder")
        page.select_all()
        self.assertEqual(page.go.text(), "Add 2 items")
        self.assertIn("1 folder and 1 file selected", page.note.full)
        page.go.click()
        self.assertEqual(sorted(page.chosen), [os.path.join(self.src, "a.txt"),
                                               os.path.join(self.src, "sub")])
        self.assertEqual(self.window.settings.value("folder"), self.src)
        page = self.picker("items")
        page.go.click()
        self.assertEqual(page.chosen, [self.src])

    def test_choosing_from_the_page(self):
        self.window.settings.setValue("folder", self.src)

        def choose():
            page = self.app.activeModalWidget()
            if not page or not page.here or page.loading:
                gui.QTimer.singleShot(20, choose)
                return
            page.select_all()
            page.go.click()

        gui.QTimer.singleShot(0, choose)
        self.window.compress.pick()
        self.assertEqual(len(self.window.compress.rows()), 2)

        def cancel():
            page = self.app.activeModalWidget()
            page.close() if page else gui.QTimer.singleShot(20, cancel)

        gui.QTimer.singleShot(0, cancel)
        self.window.compress.pick()
        self.assertEqual(len(self.window.compress.rows()), 2)

    def test_picker_moves_around(self):
        page = self.picker("items")
        sub = os.path.join(self.src, "sub")

        def arrive(path):
            self.until(lambda: page.here == path and not page.loading)
        page.enter(page.model.index(0, 0))
        arrive(sub)
        page.up()
        arrive(self.src)
        self.assertEqual([r.name for r in page.selected()], ["sub"])
        page.go_back()
        arrive(sub)
        page.go_back()
        arrive(self.src)
        self.assertFalse(page.back)
        page.go_forward()
        arrive(sub)
        page.type_path()
        page.typed.setText("..")
        page.go_typed()
        arrive(self.src)
        page.type_path()
        page.typed.setText("missing")
        page.go_typed()
        self.assertIn("Nothing was found", page.note.full)
        page.reject()                         # Escape: leaves the field, not the window
        self.assertTrue(page.isVisible())
        page.go_to(os.path.join(self.src, "missing"))
        self.until(lambda: page.problem)
        self.assertIn("no longer exists", page.nothing.text())
        self.assertFalse(page.go.isEnabled())

    def test_picker_searches_below_and_hides_hidden_files(self):
        for name in (".secret.txt", "photo 10.jpg", "photo 2.jpg"):
            with open(os.path.join(self.src, name), "w") as f:
                f.write("x")
        page = self.picker("items")
        self.assertEqual(self.names(page), ["sub", "a.txt", "photo 2.jpg", "photo 10.jpg"])
        page.search.setText("txt")
        self.until(lambda: len(page.model.rows) == 3)
        self.assertEqual(page.model.data(page.model.index(2, 0)),
                         os.path.join("sub", "deep", "c & d.txt"))
        self.assertFalse(page.go.isEnabled())    # nothing chosen among the results
        page.first_result()
        self.assertEqual(page.go.text(), "Add 1 item")
        page.hidden.toggle()
        self.until(lambda: ".secret.txt" in self.names(page))
        rows, every = gui.search_folder(gui.Task(None), self.src, ["txt"], "items",
                                        False, limit=2)
        self.assertEqual((len(rows), every), (2, False))

    def test_picker_for_archives_and_for_a_destination(self):
        path = self.compressed()
        page = self.picker("archive", self.tmp)
        self.assertEqual(self.names(page), ["My files", "My files.zip"])
        self.assertFalse(page.go.isEnabled())
        page.enter(page.model.index(1, 0))
        self.assertEqual(page.chosen, [path])

        page = self.picker("folder", self.tmp)
        self.assertEqual(self.names(page), ["My files"])
        with mock.patch.object(gui.QInputDialog, "getText", return_value=("New", True)):
            page.make_folder()
        new = os.path.join(self.tmp, "New")
        self.until(lambda: page.here == new)
        page.go.click()
        self.assertEqual(page.chosen, [new])
        with mock.patch.object(gui.os, "access", return_value=False):
            page = self.picker("folder", self.tmp)
            self.assertFalse(page.go.isEnabled())

    def test_picker_starts_nearby_when_a_folder_is_gone(self):
        page = self.picker("items", os.path.join(self.src, "gone", "too"))
        self.assertEqual(page.here, self.src)
        self.until(lambda: page.side.count() > 1)

    def test_separate_archives(self):
        page = self.set_up_items()
        page.add([os.path.join(self.src, "a.txt")])
        page.name.setText("typed")
        page.name_edited("typed")
        page.verify.setChecked(True)
        page.separate.setChecked(True)
        self.assertFalse(page.name.isEnabled())
        page.separate.setChecked(False)
        self.assertEqual(page.name.text(), "typed")
        page.separate.setChecked(True)
        page.go.click()
        self.until(lambda: not self.window.busy())
        self.assertIn("2 archives", self.window.job.title.full)
        self.assertEqual(sorted(n for n in os.listdir(self.tmp) if n.endswith("zip")),
                         ["My files.zip", "a.zip"])

    @unittest.skipUnless(tz.passwords_available(), "cryptography is not installed")
    def test_password_from_start_to_end(self):
        page = self.set_up_items()
        page.password.setText("secret")
        page.go.click()
        self.until(lambda: not self.window.busy())
        page = self.window.archive
        self.window.job.inside.click()
        self.until(lambda: page.listing)
        self.assertIn("password protected", page.stats.text())
        answers = ["wrong", "secret"]
        with mock.patch.object(self.window, "ask_password",
                               side_effect=lambda *_: answers.pop(0)) as ask:
            page.go.click()
            self.until(lambda: "Extracted" in self.window.job.title.full)
            self.assertEqual(ask.call_count, 2)
            page.test.click()                 # remembered while the archive is open
            self.until(lambda: "intact" in self.window.job.title.full)
            self.assertEqual(ask.call_count, 2)
        self.window.close()
        settings = self.window.settings
        self.assertNotIn("secret", str([settings.value(k) for k in settings.allKeys()]))

    def test_preview(self):
        page = self.opened()
        page.go_to("My files/")
        page.table.selectRow(0)
        self.assertFalse(page.view_button.isEnabled())
        page.table.selectRow(1)
        shown = []
        with mock.patch.object(gui.Preview, "exec",
                               lambda box: shown.append(box.body.toPlainText())):
            page.view_button.click()
            self.until(lambda: shown)
        self.assertEqual(shown, ["a" * 5000])

    def test_preview_of_a_picture_and_unknown_data(self):
        from PySide6.QtCore import QBuffer, QByteArray
        from PySide6.QtGui import QImage
        store = QByteArray()
        buffer = QBuffer(store)
        buffer.open(QBuffer.WriteOnly)
        image = QImage(1600, 900, QImage.Format_RGB32)
        image.fill(0)
        image.save(buffer, "PNG")
        row = gui.Row("x.png", "x.png", False, store.size())
        box = gui.Preview(self.window, row, store.data(), True)
        self.assertIn("1,600", box.note.text())
        self.assertLessEqual(box.body.pixmap().width(), 720)
        for data, picture in ((b"broken", True), (b"\0\1\2", False)):
            box = gui.Preview(self.window, row, data, picture)
            self.assertIn("no preview", box.body.text())

    def test_recent_archives(self):
        page = self.opened()
        self.assertEqual(self.window.recent(), [page.listing.path])
        again = gui.Window(self.window.settings)
        self.assertEqual(again.archive.recent.count(), 2)
        again.close()

    def test_archives_without_a_single_folder_keep_their_layout(self):
        for names, top in ((["a/x", "b/y"], ""), (["x"], ""), (["../x"], ""),
                           (["/x"], ""), (["a/x", "a/b/y"], "a")):
            path = os.path.join(self.tmp, "layout.zip")
            with zipfile.ZipFile(path, "w") as z:
                for name in names:
                    z.writestr(name, b"")
            self.assertEqual(gui.Listing(path).top, top, names)

    def test_estimate_and_space_warning(self):
        page = self.set_up_items()
        self.until(lambda: page.expected)
        self.until(lambda: len(page.guesses) == len(page.LEVELS))
        self.assertIn("about", page.level.group.button(1).note)
        with mock.patch.object(gui.shutil, "disk_usage",
                               return_value=mock.Mock(free=1)), \
                mock.patch.object(self.window, "confirm", return_value=False) as ask:
            page.start()
        self.assertIn("enough space", ask.call_args[0][0])
        self.assertFalse(self.window.busy())
        page.clear()
        self.assertEqual(page.level.group.button(1).note, "")

    def test_changing_the_compression_between_jobs(self):
        with open(os.path.join(self.src, "a.txt"), "wb") as f:
            f.write(b"".join(b"%d squared is %d\n" % (i, i * i) for i in range(30_000)))
        page = self.set_up_items()
        self.assertEqual(page.go.text(), "Compress")
        sizes = []
        for i in (1, 0, 3, 4, 1):
            page.level.group.button(i).click()
            page.go.click()
            self.assertFalse(page.level.group.button(0).isEnabled())    # locked
            self.until(lambda: not self.window.busy())
            self.assertTrue(page.level.group.button(0).isEnabled())
            self.assertIn(page.NAMES[i], self.window.job.detail.text())
            sizes.append(os.path.getsize(self.window.job.path))
        self.until(lambda: page.guess_key and page.go.text() == "Compress again")
        self.assertEqual(sizes[0], sizes[4])
        self.assertTrue(sizes[2] < sizes[0] < sizes[1] < sizes[3], sizes)
        page.level.choose(3)
        self.window.close()
        self.assertEqual(gui.Window(self.window.settings).compress.level.value(), 3)

    def test_already_compressed_files_are_explained(self):
        path = os.path.join(self.tmp, "film.mp4")
        with open(path, "wb") as f:
            f.write(os.urandom(2 << 20))
        page = self.window.compress
        page.add([path])
        self.until(lambda: page.guess.text())
        self.assertIn("already compressed", page.guess.text())

    def test_clutter_suggestion(self):
        folder = os.path.join(self.src, "node_modules")
        os.mkdir(folder)
        for i in range(120):
            with open(os.path.join(folder, f"{i}.js"), "w") as f:
                f.write("x")
        page = self.set_up_items()
        self.assertFalse(page.tip.isHidden())
        self.assertIn("node_modules: 120 files", page.tip.text.text())
        page.tip.yes.click()
        self.until(lambda: page.rows()[0].files == 3)
        self.assertTrue(page.tip.isHidden())
        page.exclude.clear()
        self.until(lambda: page.rows()[0].files == 123)
        page.tip.no.click()
        self.assertTrue(page.tip.isHidden())
        page.count_all()
        self.until(lambda: page.rows()[0].files == 123)
        self.assertTrue(page.tip.isHidden())

    def test_paste_and_starting_with_files(self):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(self.src)])
        self.app.clipboard().setMimeData(data)
        self.addCleanup(self.app.clipboard().clear)    # before Python shuts down
        self.window.paste()
        self.assertEqual(len(self.window.compress.rows()), 1)
        path = os.path.join(self.tmp, "x.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("a", b"")
        self.window.add([path])
        self.until(lambda: self.window.archive.listing)

    def test_missing_packages_are_explained(self):
        code = subprocess.run(
            [sys.executable, "-c", "import sys; sys.modules['PySide6'] = None; "
             "import turbozip; sys.exit(turbozip.main())"], capture_output=True,
            text=True, cwd=os.path.dirname(os.path.abspath(tz.__file__)))
        self.assertEqual(code.returncode, 1)
        self.assertIn("pip install", code.stderr)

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
