#!/usr/bin/env python3
"""TurboZip - a fast .zip app that adapts to the computer it runs on.

Run this file (for example with the Run button in PyCharm) to open the app. This
file is the engine and turbozip_gui.py is the window; keep them together.

How it is fast
  * Small files are grouped into batches. Every worker reads, compresses and
    writes its own batch straight into the archive, so no single process is a
    bottleneck.
  * Large files are cut into 1 MiB chunks compressed in parallel. Each chunk is
    primed with the previous 32 KiB, so the ratio stays close to normal deflate.
  * The "smallest" level uses XZ, with the pieces of a large file as blocks of one
    standard XZ stream, so that it runs in parallel too.
  * Data that cannot shrink (jpg, mp4, encrypted...) is stored as it is.

How it adapts
  * The number of workers follows the processor and the free memory.
  * On a spinning hard disk only one worker reads at a time, because jumping
    between files is what makes those disks slow. SSDs are read in parallel.
  * zlib-ng, which picks the best instructions of each processor (from SSE2 to
    AVX-512 and ARM NEON), is used when Python or the zlib-ng package has it.

The result is a standard .zip (Zip64 when needed) that Windows Explorer, macOS,
7-Zip and unzip can open.
"""
from __future__ import annotations

import fnmatch
import hashlib
import hmac
import io
import multiprocessing
import os
import re
import shutil
import signal
import stat
import struct
import sys
import tempfile
import threading
import time
import zipfile
import zlib as standard_zlib
from array import array
from collections import deque
from concurrent.futures import (FIRST_COMPLETED, ProcessPoolExecutor,
                                ThreadPoolExecutor, wait)
from contextlib import nullcontext

try:
    import lzma
except ImportError:                           # some builds of Python lack it
    lzma = None

zlib = standard_zlib
if "ng" not in standard_zlib.ZLIB_RUNTIME_VERSION:
    try:                                      # the same library, but much faster
        from zlib_ng import zlib_ng as zlib
    except ImportError:
        pass

__version__ = "2.3.0"

STORED, DEFLATED, XZ = 0, 8, 95
SMALLEST = 10                 # the level above 9: XZ, which few basic tools can open
XZ_CHUNK = 4 << 20            # it needs larger pieces to do well
CHUNK = 1 << 20               # piece size for large files
WINDOW = 32 << 10             # deflate history window
LARGE_FILE = 4 << 20          # files from this size are split into chunks
BATCH_BYTES = 4 << 20         # most data in one batch of small files
BATCH_FILES = 256             # most files in one batch
ZIP64_LIMIT = 0xFFFFFFFF
# Decided before the compressed size is known, so it leaves room for growth.
ZIP64_FILE = 0xF0000000
O_BINARY = getattr(os, "O_BINARY", 0)

ALREADY_COMPRESSED = frozenset("""
    7z aac apk avif br bz2 cab crx deb dmg docx epub flac gif gz heic heif jar
    jpeg jpg jxl lz4 lzma m4a m4v mkv mov mp3 mp4 mpeg mpg npz odp ods odt ogg
    opus png pptx rar rpm tgz txz vsix war webm webp whl wma wmv woff woff2 xapk
    xlsx xz zip zst
""".split())


# Files that systems and programs create by themselves and nobody misses.
JUNK = (".DS_Store", "._*", "__MACOSX", "Thumbs.db", "ehthumbs.db", "desktop.ini",
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".cache",
        "*.tmp", "*.swp", "~$*")


class TurboZipError(Exception):
    """A problem worth showing to the user as a plain message."""


class Cancelled(TurboZipError):
    pass


class PasswordError(TurboZipError):
    """A password is needed, or the given one is wrong."""


# --------------------------------------------------------------------------
# Passwords: the AES-256 format of WinZip, also used by 7-Zip and WinRAR.
# --------------------------------------------------------------------------
AES_METHOD = 99
AES_EXTRA = 0x9901
AES_OVERHEAD = 16 + 2 + 10    # salt, password check, authentication code


def passwords_available():
    try:
        import cryptography.hazmat.primitives.ciphers  # noqa: F401
    except ImportError:
        return False
    return True


class AesStream:
    """Encrypts or decrypts one file and authenticates the encrypted bytes."""

    def __init__(self, password, salt):
        try:
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        except ImportError:
            raise TurboZipError("Passwords need one more package. Install it with: "
                                "pip install cryptography") from None
        size = len(salt) * 2                  # 8, 12 or 16 bytes: AES-128/192/256
        keys = hashlib.pbkdf2_hmac("sha1", password.encode("utf-8"), salt, 1000,
                                   2 * size + 2)
        self.check = keys[-2:]
        self.cipher = Cipher(algorithms.AES(keys[:size]), modes.ECB()).encryptor()
        self.mac = hmac.new(keys[size:2 * size], digestmod="sha1")
        self.block, self.spare = 1, b""

    def crypt(self, data):
        # The format counts blocks in little-endian order, which ready-made CTR
        # modes do not offer, so the key stream is made from encrypted counters.
        size = len(data)
        count = (size - len(self.spare) + 15) // 16
        stream = self.spare
        if count > 0:
            counters = array("Q", bytes(16 * count))
            counters[::2] = array("Q", range(self.block, self.block + count))
            if sys.byteorder == "big":
                counters.byteswap()
            stream += self.cipher.update(counters.tobytes())
            self.block += count
        self.spare = stream[size:]
        return (int.from_bytes(data, "little") ^ int.from_bytes(stream[:size], "little")
                ).to_bytes(size, "little")

    def encrypt(self, data):
        data = self.crypt(data)
        self.mac.update(data)
        return data

    def decrypt(self, data):
        self.mac.update(data)
        return self.crypt(data)

    def code(self):
        return self.mac.digest()[:10]


def encrypt_whole(data, password):
    salt = os.urandom(16)
    stream = AesStream(password, salt)
    return b"".join((salt, stream.check, stream.encrypt(data), stream.code()))


# --------------------------------------------------------------------------
# CRC-32 combining: lets chunks be checksummed in parallel, then joined.
# --------------------------------------------------------------------------
def _gf2_multiply(a, b):
    """Multiply two polynomials modulo the CRC-32 polynomial."""
    product, mask = 0, 1 << 31
    while a:
        if a & mask:
            product ^= b
            a ^= mask
        mask >>= 1
        b = (b >> 1) ^ 0xEDB88320 if b & 1 else b >> 1
    return product


def _crc_shift(length):
    """Operator that moves a CRC past `length` further bytes."""
    result, power = 1 << 31, 1 << 23          # x^0 and x^8 (one byte)
    while length:
        if length & 1:
            result = _gf2_multiply(power, result)
        power = _gf2_multiply(power, power)
        length >>= 1
    return result


_CHUNK_SHIFT = _crc_shift(CHUNK)


def crc_combine(crc_a, crc_b, length_b):
    shift = _CHUNK_SHIFT if length_b == CHUNK else _crc_shift(length_b)
    return _gf2_multiply(shift, crc_a) ^ crc_b


# --------------------------------------------------------------------------
# Zip records
# --------------------------------------------------------------------------
def dos_datetime(mtime):
    try:
        t = time.localtime(mtime)
    except (OverflowError, ValueError, OSError):
        t = (1980, 1, 1, 0, 0, 0)
    if t[0] < 1980:
        t = (1980, 1, 1, 0, 0, 0)
    elif t[0] > 2107:
        t = (2107, 12, 31, 23, 59, 58)
    return (t[3] << 11 | t[4] << 5 | min(t[5], 59) // 2,
            (t[0] - 1980) << 9 | t[1] << 5 | t[2])


def encode_name(name):
    """Return the name as bytes and the flag that marks it as UTF-8."""
    try:
        raw = name.encode("ascii")
        flag = 0
    except UnicodeEncodeError:
        try:
            raw, flag = name.encode("utf-8"), 0x800
        except UnicodeEncodeError:            # undecodable Linux file name
            raw, flag = os.fsencode(name), 0
    if len(raw) > 0xFFFF:
        raise TurboZipError("Name too long for a zip file: " + name[:80])
    return raw, flag


def aes_fields(flag, method):
    """Header changes that mark an entry as AES-256 encrypted (version AE-2)."""
    return flag | 1, AES_METHOD, struct.pack("<HHH2sBH", AES_EXTRA, 7, 2, b"AE", 3,
                                             method)


def local_header(raw, flag, method, when, crc, csize, size, zip64=False, aes=False):
    extra, version = b"", 63 if method == XZ else 45 if zip64 else 20
    if zip64:
        extra = struct.pack("<HHQQ", 1, 16, size, csize)
        size = csize = ZIP64_LIMIT
    if aes:                                   # the plain checksum is left out
        flag, method, mark = aes_fields(flag, method)
        extra, version, crc = extra + mark, max(version, 51), 0
    return struct.pack("<IHHHHHIIIHH", 0x04034B50, version, flag,
                       method, when[0], when[1], crc, csize, size,
                       len(raw), len(extra)) + raw + extra


def central_record(raw, flag, method, when, crc, csize, size, mode, offset,
                   aes=False):
    big = b""
    if size >= ZIP64_FILE:
        big += struct.pack("<QQ", size, csize)
        size = csize = ZIP64_LIMIT
    if offset >= ZIP64_LIMIT:
        big += struct.pack("<Q", offset)
        offset = ZIP64_LIMIT
    extra = struct.pack("<HH", 1, len(big)) + big if big else b""
    attributes = (mode & 0xFFFF) << 16 | (0x10 if stat.S_ISDIR(mode) else 0)
    version = 63 if method == XZ else 45 if big else 20
    if aes:
        flag, method, mark = aes_fields(flag, method)
        extra, version, crc = extra + mark, max(version, 51), 0
    return struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 3 << 8 | version,
                       version, flag, method, when[0], when[1], crc, csize,
                       size, len(raw), len(extra), 0, 0, 0, attributes,
                       offset) + raw + extra


def end_records(count, size, offset):
    out = b""
    if count >= 0xFFFF or size >= ZIP64_LIMIT or offset >= ZIP64_LIMIT:
        out = struct.pack("<IQHHIIQQQQ", 0x06064B50, 44, 45, 45, 0, 0,
                          count, count, size, offset)
        out += struct.pack("<IIQI", 0x07064B50, 0, offset + size, 1)
    return out + struct.pack("<IHHHHIIH", 0x06054B50, 0, 0,
                             min(count, 0xFFFF), min(count, 0xFFFF),
                             min(size, ZIP64_LIMIT), min(offset, ZIP64_LIMIT), 0)


# --------------------------------------------------------------------------
# Finding files
# --------------------------------------------------------------------------
class Entry:
    __slots__ = ("path", "name", "size", "mtime", "mode")

    def __init__(self, path, name, info):
        self.path, self.name = path, name
        self.size, self.mtime, self.mode = info.st_size, info.st_mtime, info.st_mode


def name_filter(patterns, hidden=True):
    """Return a function telling whether a file or folder should be left out.

    A pattern such as *.log or node_modules is compared with names; one with a
    slash, such as docs/*.pdf, with the path inside the archive.
    """
    names, paths = [], []
    for pattern in patterns:
        pattern = pattern.strip().replace("\\", "/").strip("/").casefold()
        if pattern:
            (paths if "/" in pattern else names).append(fnmatch.translate(pattern))
    match_name = re.compile("|".join(names)).match if names else None
    match_path = re.compile("|".join(paths)).match if paths else None

    def leave_out(name, prefix, info):
        if not hidden and (name.startswith(".")
                           or getattr(info, "st_file_attributes", 0) & 2):
            return True
        name = name.casefold()
        if match_name and match_name(name):
            return True
        if match_path:
            path = prefix.casefold() + name   # with and without the top folder
            return bool(match_path(path) or match_path(path.partition("/")[2]))
        return False

    return leave_out


def scan(sources, ignore=(), exclude=(), hidden=True, inside=False):
    """Return (files, empty_folders, skipped) for the given files and folders.

    `exclude` holds patterns to leave out; hidden=False leaves out hidden items.
    The sources themselves are always included. inside=True takes what is in the
    source folders, without the folders themselves.
    """
    leave_out = name_filter(exclude, hidden) if exclude or not hidden else None
    files, folders, skipped, roots = [], [], [], set()
    ignore = {os.path.normcase(os.path.realpath(p)) for p in ignore}
    ignored_names = {os.path.basename(p) for p in ignore}

    def is_ignored(path):
        return (os.path.normcase(os.path.basename(path)) in ignored_names
                and os.path.normcase(os.path.realpath(path)) in ignore)

    def claim(name):
        if name in roots:
            raise TurboZipError(f"Two items would have the same name: {name}")
        roots.add(name)

    def add(path, name, info):
        if not stat.S_ISREG(info.st_mode):
            skipped.append((path, "not a regular file"))
        elif not is_ignored(path):
            files.append(Entry(path, name, info))

    for source in sources:
        source = os.path.abspath(source)
        root = os.path.basename(source)
        try:
            info = os.stat(source)
        except OSError as error:
            raise TurboZipError(f"Cannot open {source}: {error.strerror}") from None
        if not stat.S_ISDIR(info.st_mode):
            claim(root)
            add(source, root, info)
            continue
        cut = len(root) + 1 if inside and root else 0      # taken off every name
        if not cut:
            claim(root)
        pending = [(source, root + "/" if root else "", info)]
        while pending:
            folder, prefix, info = pending.pop()
            try:
                with os.scandir(folder) as listing:
                    children = sorted(listing, key=lambda e: e.name)
            except OSError as error:
                skipped.append((folder, error.strerror or str(error)))
                continue
            if leave_out:
                kept = []
                for child in children:
                    try:
                        info_ = child.stat(follow_symlinks=False)
                    except OSError:
                        info_ = None          # reported below
                    if not leave_out(child.name, prefix, info_):
                        kept.append(child)
                children = kept
            if cut and folder == source:
                for child in children:
                    claim(child.name)
            if not children and prefix[cut:]:
                folders.append(Entry(folder, prefix[cut:], info))
            for child in children:
                try:
                    if child.is_dir(follow_symlinks=False):
                        pending.append((child.path, prefix + child.name + "/",
                                        child.stat(follow_symlinks=False)))
                    elif child.is_dir():
                        skipped.append((child.path, "link to a folder"))
                    else:
                        add(child.path, prefix[cut:] + child.name, child.stat())
                except OSError as error:
                    skipped.append((child.path, error.strerror or str(error)))
    return files, folders, skipped


def is_precompressed(name):
    return name.rpartition(".")[2].lower() in ALREADY_COMPRESSED


def make_batches(items, size_of):
    batch, total = [], 0
    for item in items:
        size = size_of(item)
        if batch and (total + size > BATCH_BYTES or len(batch) >= BATCH_FILES):
            yield batch
            batch, total = [], 0
        batch.append(item)
        total += size
    if batch:
        yield batch


# --------------------------------------------------------------------------
# Getting to know the computer. Each answer is None when it cannot be found out.
# --------------------------------------------------------------------------
WORKER_MEMORY = 64 << 20      # what one worker process may need


def free_memory():
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/meminfo") as info:
                for line in info:
                    if line.startswith("MemAvailable:"):
                        return int(line.split()[1]) * 1024
        elif os.name == "nt":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (name, ctypes.c_ulonglong) for name in
                    ("total", "free", "total_page", "free_page", "total_virtual",
                     "free_virtual", "extended")]
            status = Status()
            status.size = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.free
    except (OSError, ValueError, AttributeError, IndexError):
        pass
    return None


def is_hard_disk(path):
    """True for a spinning disk, False for an SSD or similar."""
    try:
        path = os.path.realpath(path)
        if sys.platform.startswith("linux"):
            return _linux_hard_disk(path)
        if os.name == "nt":
            return _windows_hard_disk(path)
    except (OSError, ValueError, AttributeError, IndexError):
        pass
    return None


def _linux_hard_disk(path):
    best = device = ""
    with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as mounts:
        for line in mounts:
            before, _, after = line.partition(" - ")
            place = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)),
                           before.split()[4])
            inside = path == place or path.startswith(place.rstrip("/") + "/")
            if inside and len(place) >= len(best):
                best, device = place, after.split()[1]
    if not device.startswith("/dev/"):
        return None                           # memory or network
    node = os.path.realpath("/sys/class/block/"
                            + os.path.basename(os.path.realpath(device)))
    for folder in (node, os.path.dirname(node)):      # the disk or its partition
        setting = os.path.join(folder, "queue", "rotational")
        if os.path.exists(setting):
            with open(setting) as value:
                return value.read().strip() == "1"
    return None


def _windows_hard_disk(path):
    import ctypes
    from ctypes import wintypes
    drive = os.path.splitdrive(path)[0]
    if not re.fullmatch("[A-Za-z]:", drive):
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                   wintypes.HANDLE]
    kernel.DeviceIoControl.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateFileW("\\\\.\\" + drive, 0, 3, None, 3, 0, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        return None
    try:                                      # asks: does seeking cost time?
        question = ctypes.create_string_buffer(struct.pack("<III", 7, 0, 0), 12)
        answer, size = ctypes.create_string_buffer(12), wintypes.DWORD()
        if kernel.DeviceIoControl(handle, 0x2D1400, question, 12, answer, 12,
                                  ctypes.byref(size), None) and size.value >= 9:
            return answer.raw[8] != 0
    finally:
        kernel.CloseHandle(handle)
    return None


def best_workers(share=1.0):
    """Workers for a share of the processor, within the free memory."""
    count = max(1, int(cpu_count() * share))
    memory = free_memory()
    if memory is not None:
        count = min(count, max(1, memory // 2 // WORKER_MEMORY))
    return count


# --------------------------------------------------------------------------
# Looking ahead: what would an archive be like?
# --------------------------------------------------------------------------
# Folders that tools can create again, and that often hold most of the files.
REBUILDABLE = frozenset(("node_modules", "__pycache__", ".venv", "venv", ".tox",
                         ".gradle", ".mypy_cache", ".pytest_cache", ".ruff_cache",
                         ".next", ".parcel-cache"))


def find_clutter(files):
    """Return {folder name: [files, bytes]} for folders that can be recreated."""
    found, environments = {}, set()
    for entry in files:
        for part in entry.name.split("/")[1:-1]:
            if part in REBUILDABLE:
                totals = found.setdefault(part, [0, 0])
                totals[0] += 1
                totals[1] += entry.size
                if entry.name.endswith(part + "/pyvenv.cfg"):
                    environments.add(part)
                break
    for name in ("venv", ".venv"):            # only if it really is one
        if name not in environments:
            found.pop(name, None)
    return found


def estimate(files, level, samples=64, cancel=None):
    """Guess the archive size by compressing samples spread over all the data."""
    total = sum(f.size for f in files)
    records = sum(76 + 2 * len(f.name) for f in files) + 22
    if not total or not level:
        return total + records
    # XZ gains from seeing more at once, so it gets larger samples.
    piece = 512 << 10 if level == SMALLEST else 128 << 10
    step, position, start, places = total / samples, total / samples / 2, 0, []
    for entry in files:
        end = start + entry.size
        while position < end:
            places.append((entry, int(position - start)))
            position += step
        start = end

    def ratio(place):
        check_cancel(cancel)
        entry, inside = place
        if is_precompressed(entry.name):
            return 1.0
        try:
            with open(entry.path, "rb", buffering=0) as source:
                source.seek(max(0, min(inside, entry.size - piece)))
                data = source.read(piece)
        except OSError:
            return None
        if not data:
            return None
        sizes = [len(data), len(zlib.compress(data, min(level, 9)))]
        if level == SMALLEST:
            sizes.append(len(xz_stream(data)))
        return min(sizes) / len(data)

    # Half the processor at most: the window has to stay quick meanwhile.
    with ThreadPoolExecutor(min(4, best_workers(0.5))) as pool:
        ratios = [r for r in pool.map(ratio, places) if r is not None]
    return int(total * (sum(ratios) / len(ratios) if ratios else 1)) + records


# --------------------------------------------------------------------------
# Worker pools
# --------------------------------------------------------------------------
def cpu_count():
    return getattr(os, "process_cpu_count", os.cpu_count)() or 1


# In worker processes: where the archive ends so far, and who may read the disk.
_shared_tail = _shared_disk = None


def _worker_start(tail, disk):
    global _shared_tail, _shared_disk
    _shared_tail, _shared_disk = tail, disk
    signal.signal(signal.SIGINT, signal.SIG_IGN)   # the parent handles Ctrl+C


class Pool:
    """Processes for big jobs, threads when starting processes costs more."""

    def __init__(self, workers, use_processes, tail=None, disk=None):
        self.uses_processes = use_processes and workers > 1
        if self.uses_processes:
            methods = multiprocessing.get_all_start_methods()
            # Plain fork is unsafe once the window has started threads.
            context = multiprocessing.get_context(
                "forkserver" if "forkserver" in methods else "spawn")
            self.executor = ProcessPoolExecutor(
                min(workers, 61), mp_context=context, initializer=_worker_start,
                initargs=(tail, disk))
        else:
            self.executor = ThreadPoolExecutor(workers)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.executor.shutdown(wait=True, cancel_futures=True)

    def run(self, function, jobs, cancel):
        """Yield (index, result) as each job finishes."""
        waiting = {self.executor.submit(function, *job): i
                   for i, job in enumerate(jobs)}
        while waiting:
            check_cancel(cancel)
            done, _ = wait(waiting, timeout=0.2, return_when=FIRST_COMPLETED)
            for future in done:
                yield waiting.pop(future), future.result()


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled("Cancelled.")


# --------------------------------------------------------------------------
# Compressing
# --------------------------------------------------------------------------
def read_file(path, size):
    fd = os.open(path, os.O_RDONLY | O_BINARY)
    try:
        data = os.read(fd, size + 1)
        if len(data) == size:
            return data
        # The file changed size after the scan: read up to what is there now.
        parts, total = [data], len(data)
        while data and total < 2 * LARGE_FILE:
            data = os.read(fd, CHUNK)
            parts.append(data)
            total += len(data)
        if data:
            raise OSError(0, "file is growing while being read")
        return b"".join(parts)
    finally:
        os.close(fd)


def xz_stream(data):
    return lzma.compress(data, lzma.FORMAT_XZ, lzma.CHECK_CRC32, filters=[
        {"id": lzma.FILTER_LZMA2, "preset": 6,
         "dict_size": min(max(len(data), 4096), XZ_CHUNK)}])


class XzJoiner:
    """Turns separate .xz streams into the blocks of a single one."""

    def __init__(self):
        self.count, self.records = 0, b""

    def add(self, stream, last):
        """Return what to write for the next stream."""
        size = (int.from_bytes(stream[-8:-4], "little") + 1) * 4
        index, block = stream[-12 - size:-12], stream[12:-12 - size]
        end = 2                               # after the marker and the count, 1
        for _ in range(2):                    # two numbers of variable length
            while index[end] & 0x80:
                end += 1
            end += 1
        self.records += index[2:end]
        self.count += 1
        out = block if self.count > 1 else stream[:12] + block
        if last:
            number, left = b"", self.count
            while left > 0x7F:
                number, left = number + bytes([left & 0x7F | 0x80]), left >> 7
            index = b"\0" + number + bytes([left]) + self.records
            index += bytes(-len(index) % 4)
            index += struct.pack("<I", standard_zlib.crc32(index))
            footer = struct.pack("<I", len(index) // 4 - 1) + stream[6:8]
            out += index + struct.pack("<I", standard_zlib.crc32(footer)) + footer + b"YZ"
        return out


def seems_random(samples):
    """True if quick tries show that compressing would be a waste of time."""
    raw = packed = 0
    for sample in samples:
        raw += len(sample)
        packed += len(zlib.compress(sample, 1))
    return packed > raw * 0.98


def compress_batch(files, level, password=None, disk=None):
    """Worker: turn small files into one ready-to-write block of zip data."""
    block, records, skipped, loaded, position = [], [], [], [], 0
    with disk or nullcontext():               # a hard disk serves one at a time
        for path, name, size, mtime, mode in files:
            try:
                loaded.append((name, mtime, mode, read_file(path, size)))
            except OSError as error:
                skipped.append((path, error.strerror or str(error)))
    for name, mtime, mode, data in loaded:
        method, body = STORED, data
        if level and data and not is_precompressed(name) and not (
                len(data) > 128 << 10 and seems_random(
                    data[len(data) * i // 4:][:4096] for i in range(4))):
            packer = zlib.compressobj(min(level, 9), zlib.DEFLATED, -15)
            packed = packer.compress(data) + packer.flush()
            if len(packed) < len(data):
                method, body = DEFLATED, packed
            if level == SMALLEST and len(data) > 512:
                packed = xz_stream(data)
                if len(packed) < len(body) * 0.99:      # keep the common kind if equal
                    method, body = XZ, packed
        if password:
            body = encrypt_whole(body, password)
        raw, flag = encode_name(name)
        fields = (raw, flag, method, dos_datetime(mtime), zlib.crc32(data),
                  len(body), len(data))
        header = local_header(*fields, aes=bool(password))
        block += header, body
        records.append((*fields, mode, position))
        position += len(header) + len(body)
    return b"".join(block), records, skipped


def compress_batch_to(archive, files, level, password=None, tail=None, disk=None):
    """Worker: compress a batch and write it to its own place in the archive."""
    if tail is None:
        tail, disk = _shared_tail, _shared_disk
    block, records, skipped = compress_batch(files, level, password, disk)
    with tail.get_lock():                     # claim the next free space
        start = tail.value
        tail.value += len(block)
    with open(archive, "r+b", buffering=0) as out:
        out.seek(start)
        write_all(out, block)
    return (b"".join(central_record(*r[:-1], r[-1] + start, bool(password))
                     for r in records),
            len(records), skipped)


def write_all(out, data):
    view = memoryview(data)
    while view:
        view = view[out.write(view):]


def compress_chunk(path, offset, length, last, level, disk=None):
    """Worker: compress one piece of a large file."""
    with disk or nullcontext(), open(path, "rb", buffering=0) as source:
        history = min(offset, WINDOW) if 0 < level < SMALLEST else 0
        source.seek(offset - history)
        want, parts = history + length, []
        while want:
            part = source.read(want)
            if not part:
                raise OSError(0, "file shrank while being read")
            parts.append(part)
            want -= len(part)
    data = b"".join(parts)
    body = memoryview(data)[history:]
    crc = zlib.crc32(body)
    if not level:
        return body, crc, length
    if level == SMALLEST:
        return xz_stream(data), crc, length
    if history:
        packer = zlib.compressobj(level, zlib.DEFLATED, -15, 8,
                                  zlib.Z_DEFAULT_STRATEGY, data[:history])
    else:
        packer = zlib.compressobj(level, zlib.DEFLATED, -15)
    packed = packer.compress(body)
    # A sync flush ends on a byte boundary, so the pieces can simply be joined.
    packed += packer.flush(zlib.Z_FINISH if last else zlib.Z_SYNC_FLUSH)
    return packed, crc, length


def looks_incompressible(path, size):
    """Try a few samples of a large file before spending time on all of it."""
    with open(path, "rb", buffering=0) as source:
        samples = []
        for part in range(4):
            source.seek((size - 65536) * part // 3)
            samples.append(source.read(65536))
    return seems_random(samples)


def compress_large_files(out, position, files, level, workers, report, cancel,
                         skipped, password=None, disk=None):
    """Write large files after `position`; return (records, new position)."""
    records, aes = [], bool(password)

    def chunks():
        """Submit chunks file after file so all the workers stay busy."""
        for entry in files:
            try:
                store = (not level or is_precompressed(entry.name)
                         or looks_incompressible(entry.path, entry.size))
            except OSError as error:
                yield entry, None, error
                continue
            method = STORED if store else XZ if level == SMALLEST else DEFLATED
            step = XZ_CHUNK if method == XZ else CHUNK
            for offset in range(0, entry.size, step):
                length = min(step, entry.size - offset)
                last = offset + length == entry.size
                yield entry, pool.submit(compress_chunk, entry.path, offset,
                                         length, last, 0 if store else level,
                                         disk), \
                    (method, last)

    with ThreadPoolExecutor(workers) as pool:
        queue, source, exhausted = deque(), chunks(), False
        current = failed = None
        try:
            while True:
                while not exhausted and len(queue) < workers * 3:
                    item = next(source, None)
                    if item is None:
                        exhausted = True
                    else:
                        queue.append(item)
                if not queue:
                    return records, position
                check_cancel(cancel)
                entry, future, info = queue.popleft()
                if entry is failed:
                    if future:
                        future.cancel()
                    continue
                if entry is not current:
                    current, crc, csize, joiner = entry, 0, 0, XzJoiner()
                    raw, flag = encode_name(entry.name)
                    when = dos_datetime(entry.mtime)
                    zip64 = entry.size >= ZIP64_FILE
                    start = position
                    header_size = len(local_header(raw, flag, 0, when, 0, 0, 0,
                                                   zip64, aes))
                    position += header_size
                    if aes:
                        salt = os.urandom(16)
                        cipher = AesStream(password, salt)
                        out.seek(position)
                        write_all(out, salt + cipher.check)
                        position += len(salt) + 2
                try:
                    if future is None:
                        raise info
                    piece, piece_crc, length = future.result()
                except OSError as error:
                    skipped.append((entry.path, error.strerror or str(error)))
                    failed, position = entry, start     # reuse the space
                    report(entry.size - (csize and done_bytes), 1)
                    continue
                if info[0] == XZ:
                    piece = joiner.add(piece, info[1])
                if aes:
                    piece = cipher.encrypt(piece)
                out.seek(position)
                write_all(out, piece)
                position += len(piece)
                done_bytes = length if not csize else done_bytes + length
                csize += len(piece)
                crc = crc_combine(crc, piece_crc, length)
                method, last = info
                report(length, 1 if last else 0)
                if last:
                    if aes:
                        write_all(out, cipher.code())
                        position += 10
                        csize += AES_OVERHEAD
                    fields = (raw, flag, method, when, crc, csize, entry.size)
                    out.seek(start)
                    write_all(out, local_header(*fields, zip64, aes))
                    records.append(central_record(*fields, entry.mode, start, aes))
        finally:
            for _, future, _ in queue:
                if future:
                    future.cancel()


class Result:
    def __init__(self, path, files, size, packed, seconds, skipped):
        self.path, self.files, self.size, self.packed = path, files, size, packed
        self.seconds, self.skipped = seconds, skipped


def compress(sources, output, level=6, workers=None, overwrite=False,
             progress=None, cancel=None, password=None, exclude=(), hidden=True,
             inside=False):
    """Create a zip from files and folders.

    level is 0 to 9, or SMALLEST, which only 7-Zip and similar programs can open.
    password encrypts the contents with AES-256 (file names stay readable).
    exclude, hidden and inside choose what goes in, see scan().

    progress(done_bytes, total_bytes, done_files, total_files) is called while
    working; setting the `cancel` threading.Event stops the job.
    """
    began = time.perf_counter()
    output = os.path.abspath(output)
    workers = workers or best_workers()
    if not sources:
        raise TurboZipError("Nothing to compress.")
    if os.path.isdir(output):
        raise TurboZipError(f"The output is a folder: {output}")
    if os.path.exists(output) and not overwrite:
        raise TurboZipError(f"Already exists: {output}")
    if any(os.path.realpath(s) == os.path.realpath(output) for s in sources):
        raise TurboZipError("The output cannot replace one of the inputs.")
    if password:
        AesStream(password, bytes(16))        # stops here if it cannot work
    if level == SMALLEST and not lzma:
        raise TurboZipError("This Python was built without XZ, which the smallest "
                            "setting needs. Choose another one.")
    os.makedirs(os.path.dirname(output), exist_ok=True)
    handle, partial = tempfile.mkstemp(".part", "." + os.path.basename(output)[:80],
                                       os.path.dirname(output))
    try:
        with os.fdopen(handle, "r+b", buffering=0) as out:
            files, folders, skipped = scan(sources, (output, partial), exclude,
                                           hidden, inside)
            small = [f for f in files if f.size < LARGE_FILE]
            large = [f for f in files if f.size >= LARGE_FILE]
            total = sum(f.size for f in files)
            slow = any(is_hard_disk(source) for source in sources)
            done = [0, 0]

            def report(size, count):
                done[0] += size
                done[1] += count
                if progress:
                    progress(done[0], total, done[1], len(files))

            report(0, 0)
            directory, position, count = [], 0, 0
            for folder in folders:
                raw, flag = encode_name(folder.name)
                fields = (raw, flag, STORED, dos_datetime(folder.mtime), 0, 0, 0)
                header = local_header(*fields)
                write_all(out, header)
                directory.append(central_record(*fields, folder.mode, position))
                position += len(header)
                count += 1

            jobs = [(partial, [(f.path, f.name, f.size, f.mtime, f.mode)
                               for f in batch], level, password)
                    for batch in make_batches(small, lambda f: f.size)]
            blocks = [b""] * len(jobs)
            if jobs:
                busy = len(small) > 1500 or sum(f.size for f in small) > 64 << 20
                context = multiprocessing.get_context("spawn")
                tail = context.Value("Q", position)
                disk = context.Lock() if slow else None
                with Pool(workers, busy, tail, disk) as pool:
                    if not pool.uses_processes:
                        jobs = [(*job, tail, disk) for job in jobs]
                    for i, (block, added, missed) in pool.run(
                            compress_batch_to, jobs, cancel):
                        blocks[i] = block
                        count += added
                        skipped += missed
                        report(sum(f[2] for f in jobs[i][1]), len(jobs[i][1]))
                position = tail.value
            directory += blocks

            if large:
                records, position = compress_large_files(
                    out, position, large, level, workers, report, cancel, skipped,
                    password, threading.Lock() if slow else None)
                directory += records
                count += len(records)

            index = b"".join(directory)
            out.seek(position)
            write_all(out, index + end_records(count, len(index), position))
            out.truncate()
            packed = out.tell()
        check_cancel(cancel)
        if os.name == "posix":                # mkstemp files are private
            mask = os.umask(0)
            os.umask(mask)
            os.chmod(partial, 0o666 & ~mask)
        os.replace(partial, output)
    except BaseException:
        try:
            os.unlink(partial)
        except OSError:
            pass
        raise
    return Result(output, count - len(folders), total, packed,
                  time.perf_counter() - began, skipped)


# --------------------------------------------------------------------------
# Extracting and testing
# --------------------------------------------------------------------------
_WINDOWS_BAD = re.compile(r'[<>:"|?*\x00-\x1f]')
_WINDOWS_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.I)


def safe_parts(name):
    """Split an archive name, refusing anything that could leave the folder."""
    name = name.replace("\\", "/")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if name.startswith("/") or ".." in parts or re.match("[A-Za-z]:", name):
        raise TurboZipError(f"Unsafe path in archive: {name!r}")
    if os.name == "nt":
        parts = [_WINDOWS_BAD.sub("_", p).rstrip(". ") or "_" for p in parts]
        parts = ["_" + p if _WINDOWS_RESERVED.match(p) else p for p in parts]
    return parts


class Item:
    """One archive entry on its way to being unpacked."""
    __slots__ = ("name", "target", "offset", "method", "crc", "csize", "size", "mode",
                 "mtime", "aes", "legacy")

    def __init__(self, info, target=None):
        self.name, self.target, self.offset = info.filename, target, info.header_offset
        self.method, self.crc, self.csize = info.compress_type, info.CRC, info.compress_size
        self.size, self.mode = info.file_size, info.external_attr >> 16
        self.aes = 0                          # length of the salt, if encrypted
        try:
            self.mtime = time.mktime((*info.date_time, 0, 0, -1))
        except (OverflowError, ValueError):
            self.mtime = 315532800
        if self.method == AES_METHOD:
            self.read_aes(info.extra)
        # Old passwords and rare compression methods go through Python's zipfile.
        self.legacy = bool(info.flag_bits & 1 and not self.aes
                           or self.method not in (STORED, DEFLATED, XZ))

    def read_aes(self, extra):
        while len(extra) >= 4:
            kind, size = struct.unpack("<HH", extra[:4])
            if kind == AES_EXTRA and size >= 7 and len(extra) >= 11:
                version, _, strength, self.method = struct.unpack("<H2sBH", extra[4:11])
                if strength in (1, 2, 3):
                    self.aes = 4 + 4 * strength
                    if version == 2:
                        self.crc = None       # AE-2 has only the authentication code
                return
            extra = extra[4 + size:]


def unpack_batch(archive, items, password=None):
    """Worker: unpack entries (or only check them when they have no target)."""
    legacy = None
    try:
        with open(archive, "rb") as source:
            for item in items:
                if item.legacy and legacy is None:
                    legacy = zipfile.ZipFile(archive)
                    infos = {i.header_offset: i for i in legacy.infolist()}
                out = open(item.target, "wb") if item.target else None
                try:
                    if item.legacy:
                        unpack_legacy(legacy, infos[item.offset], out, password)
                    else:
                        unpack_entry(source, out, item, password)
                except BaseException:
                    if out:
                        out.close()
                        os.unlink(item.target)
                    raise
                if out:
                    out.close()
                    try:
                        if os.name == "posix" and item.mode & 0o777:
                            os.chmod(item.target, item.mode & 0o777)
                        os.utime(item.target, (item.mtime, item.mtime))
                    except OSError:
                        pass                  # some drives do not support this
    finally:
        if legacy:
            legacy.close()
    return sum(item.size for item in items)


def unpack_legacy(opened, info, out, password):
    try:
        with opened.open(info, pwd=password.encode("utf-8") if password else None) as data:
            piece = data.read(CHUNK)
            while piece:
                if out:
                    out.write(piece)
                piece = data.read(CHUNK)
    except NotImplementedError:
        raise TurboZipError(f"Unsupported kind of zip entry: {info.filename}") from None
    except RuntimeError as error:             # how zipfile reports passwords
        if "password" in str(error).lower():
            raise PasswordError("The password is not correct.") from None
        raise
    except (zipfile.BadZipFile, standard_zlib.error, EOFError) as error:
        raise TurboZipError(f"Damaged file in archive: {info.filename} ({error})"
                            ) from None


def unpack_entry(source, out, item, password=None):
    try:
        unpack_data(source, out, item, password)
    except PasswordError:
        raise
    except (zlib.error, lzma.LZMAError if lzma else zlib.error, EOFError,
            TurboZipError) as error:
        raise TurboZipError(f"Damaged file in archive: {item.name} ({error})") from None


def start_aes(source, item, password):
    """Read the start of an encrypted entry and check the password."""
    if not password:
        raise PasswordError("This archive needs a password.")
    salt, check = source.read(item.aes), source.read(2)
    if len(salt) + len(check) < item.aes + 2:
        raise TurboZipError("unexpected end of archive")
    stream = AesStream(password, salt)
    if stream.check != check:
        raise PasswordError("The password is not correct.")
    return stream


def seek_data(source, item):
    source.seek(item.offset)
    header = source.read(30)
    if len(header) < 30 or header[:4] != b"PK\3\4":
        raise TurboZipError("bad entry header")
    source.seek(sum(struct.unpack("<HH", header[26:30])), 1)


def unpack_data(source, out, item, password):
    seek_data(source, item)
    csize, size, aes = item.csize, item.size, None
    if item.aes:
        aes = start_aes(source, item, password)
        csize -= item.aes + 12
    if item.method == XZ:
        unpack_xz(source, out, item, aes, csize)
        return
    unpacker = zlib.decompressobj(-15) if item.method == DEFLATED else None
    left, produced, check = csize, 0, 0
    while left:
        data = source.read(min(left, CHUNK))
        if not data:
            raise TurboZipError("unexpected end of archive")
        left -= len(data)
        if aes:
            data = aes.decrypt(data)
        while data:
            if unpacker:
                piece = unpacker.decompress(data, 4 * CHUNK)
                data = unpacker.unconsumed_tail
            else:
                piece, data = data, b""
            produced += len(piece)
            if produced > size:               # stops lying "zip bomb" headers
                raise TurboZipError("larger than declared")
            check = zlib.crc32(piece, check)
            if out:
                out.write(piece)
            if unpacker and unpacker.eof:
                break
    if unpacker and not unpacker.eof:
        # The input ended exactly when an output limit was reached.
        piece = unpacker.flush()
        produced += len(piece)
        check = zlib.crc32(piece, check)
        if out:
            out.write(piece)
    if aes and not hmac.compare_digest(source.read(10), aes.code()):
        raise TurboZipError("authentication failed")
    if produced != size or item.crc is not None and check != item.crc:
        raise TurboZipError("checksum mismatch")


def unpack_xz(source, out, item, aes, left):
    if not lzma:
        raise TurboZipError("this Python was built without XZ")

    def start():
        return lzma.LZMADecompressor(lzma.FORMAT_XZ, memlimit=1 << 30)

    unpacker, produced, check = start(), 0, 0
    while left:
        data = source.read(min(left, CHUNK))
        if not data:
            raise TurboZipError("unexpected end of archive")
        left -= len(data)
        if aes:
            data = aes.decrypt(data)
        while data or not (unpacker.eof or unpacker.needs_input):
            if unpacker.eof:                  # others may write several streams
                unpacker = start()
            piece = unpacker.decompress(data, 4 * CHUNK)
            data = unpacker.unused_data if unpacker.eof else b""
            produced += len(piece)
            if produced > item.size:
                raise TurboZipError("larger than declared")
            check = zlib.crc32(piece, check)
            if out:
                out.write(piece)
    if aes and not hmac.compare_digest(source.read(10), aes.code()):
        raise TurboZipError("authentication failed")
    if not unpacker.eof or produced != item.size or (
            item.crc is not None and check != item.crc):
        raise TurboZipError("checksum mismatch")


def is_selected(name, only):
    """True if the entry, or a folder that contains it, is in `only`."""
    name = name.replace("\\", "/")
    if name in only:
        return True
    cut = name.find("/")
    while cut >= 0:
        if name[:cut + 1] in only:
            return True
        cut = name.find("/", cut + 1)
    return False


def read_directory(archive):
    try:
        with zipfile.ZipFile(archive) as opened:
            return opened.infolist()
    except (zipfile.BadZipFile, NotImplementedError):
        raise TurboZipError("This file is not a zip archive, or it is damaged."
                            ) from None
    except OSError as error:
        raise TurboZipError(f"Cannot open {archive}: {error.strerror}") from None


def check_password(archive, infos, password):
    """Raise PasswordError early, before anything has been written."""
    locked = next((i for i in infos if i.flag_bits & 1 and not i.is_dir()), None)
    if locked is None:
        return
    if not password:
        raise PasswordError("This archive needs a password.")
    item = Item(locked)
    if item.legacy:
        with zipfile.ZipFile(archive) as opened:
            try:
                opened.open(locked, pwd=password.encode("utf-8")).close()
            except NotImplementedError:
                raise TurboZipError("This kind of encryption is not supported."
                                    ) from None
            except RuntimeError:
                raise PasswordError("The password is not correct.") from None
    else:
        with open(archive, "rb") as source:
            seek_data(source, item)
            start_aes(source, item, password)


class _Enough(Exception):
    pass


class _Limited(io.BytesIO):
    limit = 0

    def write(self, data):
        super().write(data)
        if self.tell() >= self.limit:
            raise _Enough


def read_member(archive, info, limit, password=None):
    """Return up to `limit` bytes of one file in an archive, for previews."""
    check_password(archive, [info], password)
    out, item = _Limited(), Item(info)
    out.limit = limit
    try:
        if item.legacy:
            with zipfile.ZipFile(archive) as opened:
                unpack_legacy(opened, info, out, password)
        else:
            with open(archive, "rb") as source:
                unpack_entry(source, out, item, password)
    except _Enough:
        pass
    return out.getvalue()[:limit]


def extract(archive, destination=None, workers=None, overwrite=False,
            progress=None, cancel=None, only=None, password=None, strip=False,
            merge=False):
    """Extract an archive, or only verify it when destination is None.

    `only` limits the job to some names; a name ending in "/" is a whole folder.
    strip=True leaves out the top folder, for archives that hold just one.
    merge=True allows a destination that has other files, but replaces none of them.
    """
    began = time.perf_counter()
    archive = os.path.abspath(archive)
    workers = workers or best_workers()
    infos = read_directory(archive)
    if only is not None:
        only = set(only)
        infos = [i for i in infos if is_selected(i.filename, only)]
        if not infos:
            raise TurboZipError("None of the selected items are in the archive.")
    check_password(archive, infos, password)
    items, folders, skipped = {}, set(), []
    if destination is not None:
        destination = os.path.abspath(destination)
        if os.path.exists(destination) and not overwrite and not merge:
            if not os.path.isdir(destination) or os.listdir(destination):
                raise TurboZipError(f"Already exists and is not empty: {destination}")
        folders.add(destination)
    for info in infos:
        if destination is not None:
            parts = safe_parts(info.filename)[1 if strip else 0:]
            target = os.path.join(destination, *parts)
            if info.is_dir():
                folders.add(target)
                continue
            if not parts:
                raise TurboZipError(f"Unsafe path in archive: {info.filename!r}")
            if stat.S_ISLNK(info.external_attr >> 16):
                skipped.append((info.filename, "symbolic link"))
                continue
            folders.add(os.path.dirname(target))
        else:
            target = None
            if info.is_dir():
                continue
        # Keyed by target, so two workers never write the same file.
        items[os.path.normcase(target) if target else info.header_offset] = Item(
            info, target)
    if merge and not overwrite and destination is not None:
        taken = [item.target for item in items.values() if os.path.lexists(item.target)]
        if taken:
            raise TurboZipError(
                f"Nothing was extracted, because {len(taken)} of these files already "
                f"exist there, such as {os.path.relpath(taken[0], destination)}.")
    needed = sum(item.size for item in items.values())
    if destination is not None:
        existing = destination
        while not os.path.isdir(existing) and os.path.dirname(existing) != existing:
            existing = os.path.dirname(existing)
        free = shutil.disk_usage(existing).free
        if needed > free:
            raise TurboZipError(f"Not enough space: {human(needed)} needed, "
                                f"{human(free)} free on that disk.")
        if is_hard_disk(existing) or is_hard_disk(archive):
            workers = min(workers, 2)         # more would only make it seek
    try:
        for folder in sorted(folders):
            os.makedirs(folder, exist_ok=True)
    except OSError as error:
        raise TurboZipError(f"Cannot create {error.filename}: {error.strerror}"
                            ) from None

    ordered = sorted(items.values(), key=lambda item: item.offset)
    total, done, count = needed, 0, 0
    jobs = [(archive, b, password) for b in make_batches(ordered, lambda i: i.size)]
    if progress:
        progress(0, total, 0, len(ordered))
    with Pool(workers, len(ordered) > 1500) as pool:
        for i, size in pool.run(unpack_batch, jobs, cancel):
            done += size
            count += len(jobs[i][1])
            if progress:
                progress(done, total, count, len(ordered))
    return Result(destination or archive, len(ordered), total,
                  os.path.getsize(archive), time.perf_counter() - began, skipped)


def human(size):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def main():
    try:
        import turbozip_gui
    except ImportError as error:
        print(f"TurboZip cannot start: {error}.\n\n"
              "Keep turbozip.py and turbozip_gui.py in the same folder, and install "
              "what the app needs:\n\n    pip install PySide6-Essentials cryptography",
              file=sys.stderr)
        return 1
    return turbozip_gui.run(sys.argv[1:])


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
