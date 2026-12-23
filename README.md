# TurboZip

A fast `.zip` app that adapts to the computer it runs on, from old laptops to new
many-core machines. It makes standard `.zip` archives that Windows Explorer, macOS,
7-Zip and `unzip` can open.

![Compressing files](docs/compress.png)
![Choosing files and folders](docs/choose.png)
![Browsing an archive](docs/browse.png)
![More options](docs/options.png)

## Start it

You need Python 3.10 or newer. Get the project, then:

```bash
pip install -r requirements.txt
python turbozip.py
```

In PyCharm: open `turbozip.py` and press Run.

## What it does

- **Compress:** drop, paste or add files and folders, then press *Compress*.
- **Choosing files:** one window picks files and folders together. It has your usual
  places, recent folders and drives at the side, searches the folders below, and can
  add the folder you are in or everything inside it.
- **Open archives:** drop a `.zip` to browse, search, preview and extract all of it or
  only what you select.
- **Leave out the top folder:** packs only what is inside a folder, without the folder
  around it. When extracting, turn off *New folder* to put the files straight into the
  folder you choose. Files already there are never replaced.
- **Compression:** five settings, each showing the size to expect before you start.
  *Smallest* uses XZ. Those archives open in TurboZip and 7-Zip, but not in Windows
  Explorer and other basic tools; the other settings open everywhere.
- **More options:** password, files to leave out, processor use, a separate `.zip` per
  item, and opening the folder when done. It shows how many options are on.
- Light and dark appearance, following the system unless you choose one.
- Shortcuts: Ctrl+V paste, Ctrl+O choose files, Ctrl+N new, Ctrl+F search, Ctrl+Enter start.

## Smart help

![A suggestion](docs/suggestion.png)

- Estimates the archive size before you start, by compressing small samples.
- Points out folders such as `node_modules` that tools can create again, and leaves
  them out only if you agree.
- Notices data that cannot shrink and stores it, instead of wasting time on it.
- Warns when there may not be enough disk space.
- Extracts `Photos.zip` containing `Photos/` to `Photos`, not `Photos/Photos`.

## Adapts to the computer

- **Processor and memory:** the number of workers follows the cores and the free memory.
- **Disk:** SSDs are read in parallel. On a spinning hard disk only one worker reads at a
  time, since jumping between files is what makes those slow. Detected on Linux and
  Windows; other systems are treated as having an SSD.
- **Instructions:** uses zlib-ng, which picks the best code for each processor when it
  runs, from SSE2 to AVX-512 and ARM NEON.

## Speed

Best of three runs for TurboZip, as shown in the app, and best of two whole commands
for the others (one for 7-Zip `-mx5`), on an 8-core Intel Core Ultra 7
256V, Linux, Python 3.14 with zlib-ng, files already in the disk cache and other
programs running. Your numbers will differ.

| | 37,981 small files, 427 MB | | 2 large binaries, 345 MB | |
|---|---:|---:|---:|---:|
| | **time** | **size** | **time** | **size** |
| TurboZip Fast | 0.34 s | 144.8 MB | 0.25 s | 180.3 MB |
| **TurboZip Balanced (default)** | **0.69 s** | 102.8 MB | **0.64 s** | 142.3 MB |
| TurboZip Small | 1.14 s | 102.4 MB | 1.85 s | 138.4 MB |
| 7-Zip `-tzip -mx1` | 1.38 s | 107.9 MB | 3.22 s | 142.8 MB |
| 7-Zip `-tzip -mx5` | 6.07 s | 102.5 MB | 13.80 s | 135.2 MB |
| Python `zipfile` | 3.93 s | 103.1 MB | 3.82 s | 142.3 MB |

## How it works

- Small files are grouped into batches. Worker processes compress each batch and
  write it directly into its own place in the archive.
- Files of 4 MiB or more are split into 1 MiB chunks compressed in parallel. Each
  chunk is primed with the 32 KiB before it, which keeps the ratio close to normal.
- *Smallest* compresses each file with both deflate and XZ and keeps the better one.
  Large files are split into 4 MiB blocks of one standard XZ stream.
- Formats that are already compressed (jpg, mp4, zip...) are stored as they are.
- The archive is built in a temporary file and only takes its final name when
  complete, so a cancelled job never leaves a broken archive.

## Limits

- Creates `.zip`, not `.7z`.
- Passwords use AES-256 (WinZip AE-2), which 7-Zip and WinRAR open but Windows
  Explorer does not. File names stay readable. There is no way to recover a lost
  password. Encrypting many small files is several times slower, because the format
  derives a new key for every file.
- Archives with older ZipCrypto passwords, or with bzip2 or LZMA compression, can be
  extracted, but more slowly.
- Links to folders, broken links and unreadable files are skipped and listed in a
  warning. Links to files are stored as the file itself.

## Tests

```bash
python -m unittest -v
```

Tested on Linux only so far. The app's tests are skipped without PySide6.
