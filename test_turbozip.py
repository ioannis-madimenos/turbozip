"""Run with:  python -m unittest -v"""
import os
import random
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
import zipfile
import zlib
from unittest import mock

import turbozip as tz


def tree(root):
    found = {}
    for folder, folders, files in os.walk(root):
        for name in files:
            path = os.path.join(folder, name)
            with open(path, "rb") as f:
                found[os.path.relpath(path, root)] = zlib.crc32(f.read())
        if not folders and not files:
            found[os.path.relpath(folder, root) + "/"] = None
    return found


class TurboZipTests(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = os.path.join(self.tmp, "src")
        self.zip = os.path.join(self.tmp, "out.zip")
        os.mkdir(self.src)

    def put(self, name, data=b""):
        path = os.path.join(self.src, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def sample(self):
        rng = random.Random(1)
        words = [rng.randbytes(5).hex().encode() for _ in range(500)]
        text = b" ".join(rng.choices(words, k=900_000))
        self.put("empty.txt")
        self.put("one.bin", b"x")
        self.put("sub/\u03b1\u03c1\u03c7\u03b5\u03af\u03bf \U0001f600.txt", text[:5000])
        self.put("photo.jpg", text[:9000])
        self.put("noise.bin", rng.randbytes(50_000))
        self.put("big_text.log", text)
        self.put("big_noise.dat", rng.randbytes(5_000_001))
        for size in (tz.LARGE_FILE - 1, tz.LARGE_FILE, tz.LARGE_FILE + 1):
            self.put(f"edge{size}", text[:size])
        os.makedirs(os.path.join(self.src, "nothing", "here"))

    def round_trip(self, **options):
        result = tz.compress([self.src], self.zip, **options)
        self.assertEqual(result.skipped, [])
        with zipfile.ZipFile(self.zip) as z:         # independent reader
            self.assertIsNone(z.testzip())
            z.extractall(os.path.join(self.tmp, "std"))
        self.assertEqual(tree(self.src), tree(os.path.join(self.tmp, "std", "src")))
        out = os.path.join(self.tmp, "own")
        tz.extract(self.zip, out)
        self.assertEqual(tree(self.src), tree(os.path.join(out, "src")))
        tz.extract(self.zip)
        return result

    def test_levels(self):
        self.sample()
        for level in (0, 1, 6, 9):
            with self.subTest(level=level):
                self.round_trip(level=level, overwrite=True)
                shutil.rmtree(os.path.join(self.tmp, "own"))

    def test_many_files_uses_processes(self):
        for i in range(2500):
            self.put(f"d{i % 40}/f{i}.txt", b"line %d\n" % i * (i % 300))
        self.assertEqual(self.round_trip().files, 2500)

    def test_empty_folder(self):
        self.round_trip()

    def test_zip64_large_file_records(self):
        self.sample()
        with mock.patch.object(tz, "ZIP64_FILE", 4_500_000), \
                mock.patch.object(tz, "ZIP64_LIMIT", 0xFFFFFFFF):
            self.round_trip()

    def test_more_than_65535_entries(self):
        records = tz.end_records(70000, 10, 20)
        self.assertEqual(records[:4], b"PK\6\6")

    def test_other_tools_accept_it(self):
        self.sample()
        tz.compress([self.src], self.zip)
        for tool in (["7z", "t"], ["unzip", "-tqq"]):
            if shutil.which(tool[0]):
                done = subprocess.run([*tool, self.zip], capture_output=True)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_crc_combine(self):
        a, b = os.urandom(1000), os.urandom(12345)
        self.assertEqual(tz.crc_combine(zlib.crc32(a), zlib.crc32(b), len(b)),
                         zlib.crc32(a + b))

    def test_output_inside_source(self):
        self.put("a.txt", b"a")
        self.zip = os.path.join(self.src, "out.zip")
        for _ in range(2):
            tz.compress([self.src], self.zip, overwrite=True)
            self.assertEqual(zipfile.ZipFile(self.zip).namelist(), ["src/a.txt"])

    def test_refuses_to_overwrite(self):
        self.put("a.txt", b"a")
        with open(self.zip, "wb") as f:
            f.write(b"precious")
        with self.assertRaises(tz.TurboZipError):
            tz.compress([self.src], self.zip)
        with self.assertRaises(tz.TurboZipError):
            tz.extract(self.zip, self.src)

    def test_cancel_keeps_old_archive_and_cleans_up(self):
        self.sample()
        with open(self.zip, "wb") as f:
            f.write(b"precious")
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(tz.Cancelled):
            tz.compress([self.src], self.zip, overwrite=True, cancel=cancel)
        self.assertEqual(sorted(os.listdir(self.tmp)), ["out.zip", "src"])
        with open(self.zip, "rb") as f:
            self.assertEqual(f.read(), b"precious")

    def test_file_shrinking_midway_is_skipped(self):
        rng = random.Random(2)
        for name in ("a.dat", "b.dat", "c.dat"):
            self.put(name, rng.randbytes(1000) * 9000)
        real = tz.compress_chunk

        def flaky(path, offset, *rest):
            if path.endswith("b.dat") and offset >= 3 * tz.CHUNK:
                raise OSError(5, "read failed")
            return real(path, offset, *rest)

        seen = []
        with mock.patch.object(tz, "compress_chunk", flaky):
            result = tz.compress([self.src], self.zip,
                                 progress=lambda *v: seen.append(v))
        self.assertEqual(len(result.skipped), 1)
        self.assertEqual(result.files, 2)
        self.assertEqual(seen[-1], (27_000_000, 27_000_000, 3, 3))
        with zipfile.ZipFile(self.zip) as z:
            self.assertIsNone(z.testzip())
        tz.extract(self.zip)

    @unittest.skipUnless(os.name == "posix", "POSIX only")
    def test_special_files_and_permissions(self):
        os.chmod(self.put("run.sh", b"#!/bin/sh\n"), 0o755)
        os.symlink("missing", os.path.join(self.src, "broken"))
        os.symlink("..", os.path.join(self.src, "loop"))
        os.mkfifo(os.path.join(self.src, "pipe"))
        result = tz.compress([self.src], self.zip)
        self.assertEqual((result.files, len(result.skipped)), (1, 3))
        out = os.path.join(self.tmp, "own")
        tz.extract(self.zip, out)
        mode = os.stat(os.path.join(out, "src", "run.sh")).st_mode
        self.assertEqual(stat.S_IMODE(mode), 0o755)

    def test_unsafe_paths_are_refused(self):
        for name in ("../evil", "/evil", "a/../../evil", "C:/evil", "..\\evil"):
            with self.subTest(name=name):
                with zipfile.ZipFile(self.zip, "w") as z:
                    z.writestr(name, b"x")
                with self.assertRaises(tz.TurboZipError):
                    tz.extract(self.zip, os.path.join(self.tmp, "own"))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil")))

    def test_extract_selected(self):
        for name in ("a/1.txt", "a/b/2.txt", "ab/3.txt", "4.txt"):
            self.put(name, b"x")
        tz.compress([self.src], self.zip)
        out = os.path.join(self.tmp, "own")
        tz.extract(self.zip, out, only=["src/a/", "src/4.txt"])
        self.assertEqual(sorted(tree(os.path.join(out, "src"))),
                         sorted([os.path.join("a", "1.txt"), "4.txt",
                                 os.path.join("a", "b", "2.txt")]))
        with self.assertRaises(tz.TurboZipError):
            tz.extract(self.zip, os.path.join(self.tmp, "no"), only=["nope"])

    def test_damage_is_detected(self):
        self.put("a.txt", bytes(range(256)) * 300)
        tz.compress([self.src], self.zip)
        with open(self.zip, "r+b") as f:
            f.seek(80)
            f.write(b"\xff\xff\xff\xff")
        with self.assertRaises(tz.TurboZipError):
            tz.extract(self.zip)

    def test_highly_compressible(self):
        self.put("zeros", bytes(30_000_000))
        self.put("small_zeros", bytes(4_000_000))
        self.round_trip()


if __name__ == "__main__":
    unittest.main()
