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

    @unittest.skipUnless(tz.lzma, "this Python has no XZ")
    def test_smallest(self):
        self.sample()
        self.put("words.txt", b"".join(b"%d squared is %d\n" % (i, i * i)
                                       for i in range(400_000)))     # several blocks
        sizes = {}
        for level in (9, tz.SMALLEST):
            sizes[level] = tz.compress([self.src], self.zip, level, overwrite=True).packed
        self.assertLess(sizes[tz.SMALLEST], sizes[9] * 0.9)
        with zipfile.ZipFile(self.zip) as made:
            kinds = {i.filename: i.compress_type for i in made.infolist()}
        self.assertEqual(kinds["src/words.txt"], tz.XZ)
        self.assertTrue(set(kinds.values()) <= {tz.STORED, tz.DEFLATED, tz.XZ})
        out = os.path.join(self.tmp, "own")
        tz.extract(self.zip, out)
        self.assertEqual(tree(self.src), tree(os.path.join(out, "src")))
        if shutil.which("7z"):
            subprocess.run(["7z", "t", self.zip], check=True, capture_output=True)
        info = next(i for i in tz.read_directory(self.zip) if "words" in i.filename)
        self.assertEqual(tz.read_member(self.zip, info, 11), b"0 squared i")
        with open(self.zip, "r+b") as f:
            f.seek(info.header_offset + info.compress_size // 2)
            old = f.read(1)
            f.seek(-1, 1)
            f.write(bytes([old[0] ^ 0xFF]))
        with self.assertRaisesRegex(tz.TurboZipError, "Damaged"):
            tz.extract(self.zip)

    @unittest.skipUnless(tz.lzma and tz.passwords_available(), "packages missing")
    def test_smallest_with_a_password(self):
        self.put("big.txt", b"".join(b"line %d\n" % i for i in range(700_000)))
        self.put("small.txt", b"some words " * 300)
        tz.compress([self.src], self.zip, tz.SMALLEST, password="secret")
        out = os.path.join(self.tmp, "own")
        tz.extract(self.zip, out, password="secret")
        self.assertEqual(tree(self.src), tree(os.path.join(out, "src")))
        with self.assertRaises(tz.PasswordError):
            tz.extract(self.zip, password="wrong")
        if shutil.which("7z"):
            subprocess.run(["7z", "t", "-psecret", self.zip], check=True,
                           capture_output=True)

    @unittest.skipUnless(tz.lzma, "this Python has no XZ")
    def test_joining_xz_blocks(self):
        for count in (1, 2, 127, 128, 300):   # the counts are stored in 7-bit parts
            joiner, parts = tz.XzJoiner(), [b"%d" % i * (i + 1) for i in range(count)]
            made = b"".join(joiner.add(tz.xz_stream(p), i == count - 1)
                            for i, p in enumerate(parts))
            reader = tz.lzma.LZMADecompressor(tz.lzma.FORMAT_XZ)
            self.assertEqual(reader.decompress(made), b"".join(parts))
            self.assertTrue(reader.eof and not reader.unused_data)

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

    @unittest.skipUnless(tz.passwords_available(), "cryptography is not installed")
    def test_passwords(self):
        self.sample()
        secret = "p\u00e4ss w0rd"
        tz.compress([self.src], self.zip, password=secret)
        out = os.path.join(self.tmp, "own")
        for wrong in (None, "nope"):
            with self.assertRaises(tz.PasswordError):
                tz.extract(self.zip, out, password=wrong)
            self.assertFalse(os.path.exists(out))
        tz.extract(self.zip, out, password=secret)
        self.assertEqual(tree(self.src), tree(os.path.join(out, "src")))
        salts, start = set(), 0
        with open(self.zip, "rb") as f:
            data = f.read()
        with zipfile.ZipFile(self.zip) as z:
            for info in z.infolist():
                self.assertEqual(info.CRC, 0)       # would reveal the content
                if not info.is_dir():
                    start = info.header_offset + 30 + len(info.filename.encode()) + 11
                    salts.add(data[start:start + 16])
            self.assertEqual(len(salts), sum(not i.is_dir() for i in z.infolist()))
        with open(self.zip, "r+b") as f:            # change one encrypted byte
            f.seek(start + 40)
            f.write(bytes([data[start + 40] ^ 1]))
        with self.assertRaises(tz.TurboZipError):
            tz.extract(self.zip, password=secret)

    @unittest.skipUnless(shutil.which("7z") and tz.passwords_available(), "needs 7z")
    def test_passwords_work_with_7zip(self):
        self.sample()
        tz.compress([self.src], self.zip, password="secret")
        out = os.path.join(self.tmp, "seven")
        done = subprocess.run(["7z", "x", "-psecret", "-o" + out, self.zip],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(tree(self.src), tree(os.path.join(out, "src")))
        for method in ("AES128", "AES192", "AES256", "ZipCrypto"):
            with self.subTest(method=method):
                theirs = os.path.join(self.tmp, method + ".zip")
                subprocess.run(["7z", "a", "-tzip", "-psecret", "-mem=" + method,
                                theirs, os.path.join(self.src, "sub"),
                                os.path.join(self.src, "one.bin")],
                               capture_output=True, check=True)
                for wrong in (None, "nope"):
                    # The old format cannot always tell a wrong password at once.
                    with self.assertRaises(tz.TurboZipError):
                        tz.extract(theirs, password=wrong)
                self.assertEqual(tz.extract(theirs, password="secret").files, 2)

    def test_other_compression_methods(self):
        for method in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            with zipfile.ZipFile(self.zip, "w", method) as z:
                z.writestr("a.txt", b"hello" * 1000)
            out = os.path.join(self.tmp, str(method))
            tz.extract(self.zip, out)
            self.assertEqual(os.path.getsize(os.path.join(out, "a.txt")), 5000)

    def test_leaving_things_out(self):
        for name in ("keep.txt", "x.LOG", ".hidden", "node_modules/a.js", ".DS_Store",
                     "docs/a.pdf", "docs/b.txt", "deep/docs/c.pdf", "a.tmp"):
            self.put(name, b"x")

        def names(**options):
            return sorted(f.name[4:] for f in tz.scan([self.src], **options)[0])
        self.assertEqual(len(names()), 9)
        self.assertEqual(names(exclude=["*.log", "node_modules/", "docs/*.pdf", *tz.JUNK],
                               hidden=False),
                         ["deep/docs/c.pdf", "docs/b.txt", "keep.txt"])
        only = os.path.join(self.src, "x.LOG")      # chosen by hand: always kept
        self.assertEqual(len(tz.scan([only], exclude=["*.log"])[0]), 1)

    def test_read_member(self):
        self.put("a.txt", b"0123456789" * 100_000)
        tz.compress([self.src], self.zip)
        info = tz.read_directory(self.zip)[0]
        self.assertEqual(tz.read_member(self.zip, info, 15), b"012345678901234")
        self.assertEqual(len(tz.read_member(self.zip, info, 1 << 30)), 1_000_000)

    def test_hard_disk_mode(self):
        self.sample()
        for i in range(1600):                 # enough to use processes
            self.put(f"many/{i}", b"x" * i)
        with mock.patch.object(tz, "is_hard_disk", return_value=True):
            self.round_trip()

    def test_computer_details(self):
        self.assertIn(tz.is_hard_disk(self.tmp), (True, False, None))
        self.assertIsNone(tz.is_hard_disk("/proc/version"))
        with mock.patch.object(tz, "cpu_count", return_value=16):
            for memory, share, expected in ((64 << 30, 1, 16), (64 << 30, 0.5, 8),
                                            (512 << 20, 1, 4), (10 << 20, 1, 1),
                                            (None, 1, 16), (64 << 30, 0, 1)):
                with mock.patch.object(tz, "free_memory", return_value=memory):
                    self.assertEqual(tz.best_workers(share), expected)

    def test_estimate_is_close(self):
        self.sample()
        files = tz.scan([self.src])[0]
        for level in (0, 1, 6):
            real = tz.compress([self.src], self.zip, level, overwrite=True).packed
            self.assertAlmostEqual(tz.estimate(files, level) / real, 1, delta=0.1)
        self.assertEqual(tz.estimate([], 6), 22)

    def test_clutter(self):
        for name in ("node_modules/a/node_modules/b.js", "node_modules/c.js", "x.js",
                     ".venv/pyvenv.cfg", ".venv/lib/z.py", "venv/song.txt"):
            self.put(name, b"12")
        self.assertEqual(tz.find_clutter(tz.scan([self.src])[0]),
                         {"node_modules": [2, 4], ".venv": [2, 4]})

    def test_extract_without_the_top_folder(self):
        self.put("a/1.txt", b"x")
        tz.compress([self.src], self.zip)
        out = os.path.join(self.tmp, "own")
        tz.extract(self.zip, out, strip=True)
        self.assertEqual(list(tree(out)), [os.path.join("a", "1.txt")])

    def test_only_what_is_inside(self):
        for name in ("one/a.txt", "one/deep/b.txt", "c.txt"):
            self.put(name, b"x")
        os.mkdir(os.path.join(self.src, "empty"))
        self.put("big.bin", os.urandom(5 << 20))
        tz.compress([self.src], self.zip, inside=True)
        with zipfile.ZipFile(self.zip) as made:
            self.assertIsNone(made.testzip())
            self.assertEqual(sorted(made.namelist()), [
                "big.bin", "c.txt", "empty/", "one/a.txt", "one/deep/b.txt"])
        out = os.path.join(self.tmp, "there")
        os.mkdir(out)
        with open(os.path.join(out, "mine.txt"), "w") as f:
            f.write("mine")
        tz.extract(self.zip, out, merge=True)
        self.assertEqual(sorted(os.listdir(out)),
                         ["big.bin", "c.txt", "empty", "mine.txt", "one"])
        os.remove(os.path.join(out, "big.bin"))
        with self.assertRaisesRegex(tz.TurboZipError, "3 of these files already"):
            tz.extract(self.zip, out, merge=True)
        self.assertFalse(os.path.exists(os.path.join(out, "big.bin")))

        other = os.path.join(self.tmp, "other")
        os.mkdir(other)
        with open(os.path.join(other, "c.txt"), "w") as f:
            f.write("different")
        with self.assertRaisesRegex(tz.TurboZipError, "same name: c.txt"):
            tz.scan([self.src, other], inside=True)
        self.assertEqual(len(tz.scan([self.src, other], exclude=["c.txt"],
                                     inside=True)[0]), 3)

    def test_not_enough_space(self):
        self.put("a.txt", b"x" * 100)
        tz.compress([self.src], self.zip)
        with mock.patch.object(tz.shutil, "disk_usage",
                               return_value=mock.Mock(free=99)):
            with self.assertRaisesRegex(tz.TurboZipError, "Not enough space"):
                tz.extract(self.zip, os.path.join(self.tmp, "own"))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "own")))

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
