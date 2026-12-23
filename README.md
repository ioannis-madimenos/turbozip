# TurboZip

A fast, multi-core `.zip` compressor with a desktop app. It uses every CPU
core, handles folders with tens of thousands of files, and creates standard
`.zip` archives that Windows Explorer, macOS, 7-Zip and `unzip` can open.

![Compressing files](docs/compress.png)
![Browsing an archive](docs/browse.png)
![More options](docs/options.png)

## Use it

**Desktop app:** install the two packages it uses, then run `turbozip.py` (the Run
button in PyCharm works too).

```bash
pip install -r requirements.txt
python turbozip.py
```

- Drop files or folders on the window to compress them, or drop a `.zip` to open it.
- Browse and search an archive, preview text and pictures, and extract all of it or
  only what you select.
- *More options* holds the rest: password, files to leave out, processor use, a
  separate `.zip` per item, and opening the folder when done. It shows how many
  options are on, so nothing is active without you noticing.
- Light and dark appearance, following the system unless you choose one.
- Shortcuts: Ctrl+O open, Ctrl+N new, Ctrl+F search, Ctrl+Enter start.

**Without installing anything:** `turbozip.py` works alone, with only the Python
standard library (3.9 or newer). It then shows a simpler window.

**From a terminal:**

```bash
python turbozip.py compress MyFolder                      # creates MyFolder.zip
python turbozip.py compress A B notes.txt -o out.zip -l 9 # smallest
python turbozip.py compress MyFolder -l 1 --verify        # fastest, then checked
python turbozip.py extract out.zip -d destination
python turbozip.py test out.zip
python turbozip.py compress MyFolder -p                   # asks for a password
python turbozip.py compress MyFolder --skip-junk -x "*.log" -x node_modules
```

**From Python:**

```python
import turbozip

if __name__ == "__main__":          # needed on Windows and macOS
    result = turbozip.compress(["MyFolder"], "MyFolder.zip", level=6)
    print(result.files, result.packed, result.skipped)
```

## Speed

Best time of two runs (one run for 7-Zip `-mx5`) on an 8-core Intel Core Ultra 7
256V, Linux, Python 3.14 with zlib-ng, files already in the disk cache and other
programs running. Your numbers will differ.

| | 37,981 small files, 427 MB | | 2 large binaries, 345 MB | |
|---|---:|---:|---:|---:|
| | **time** | **size** | **time** | **size** |
| TurboZip level 1 | 0.49 s | 144.8 MB | 0.36 s | 180.3 MB |
| **TurboZip level 6 (default)** | **0.86 s** | 102.8 MB | **0.72 s** | 142.3 MB |
| TurboZip level 9 | 1.35 s | 102.4 MB | 1.96 s | 138.4 MB |
| 7-Zip `-tzip -mx1` | 1.38 s | 107.9 MB | 3.22 s | 142.8 MB |
| 7-Zip `-tzip -mx5` | 6.07 s | 102.5 MB | 13.80 s | 135.2 MB |
| Python `zipfile` | 3.93 s | 103.1 MB | 3.82 s | 142.3 MB |

## How it works

- Small files are grouped into batches. Worker processes compress each batch and
  write it directly into its own place in the archive.
- Files of 4 MiB or more are split into 1 MiB chunks compressed in parallel. Each
  chunk is primed with the 32 KiB before it, which keeps the ratio close to normal.
- Formats that are already compressed (jpg, mp4, zip...) are stored as they are.
- The archive is built in a temporary file and only takes its final name when
  complete, so a cancelled job never leaves a broken archive.

## Limits

- Creates `.zip`, not `.7z`. The `.7z` format makes smaller files but is slower.
- Passwords use AES-256 (WinZip AE-2), which 7-Zip and WinRAR open but Windows
  Explorer does not. File names stay readable. There is no way to recover a lost
  password. Encrypting many small files is several times slower, because the format
  derives a new key for every file.
- Archives with older ZipCrypto passwords, or with bzip2 or LZMA compression, can be
  extracted, but more slowly.
- Links to folders, broken links and unreadable files are skipped and listed in a
  warning (the exit code is then 1). Links to files are stored as the file itself.

## Tests

```bash
python -m unittest -v
```

The app's tests are skipped when PySide6 is not installed.
