# Installing Attune

Three ways in, depending on what you want.

1. **[The installer](#1-the-installer)** if you just want to use Attune. This is the one
   almost everybody wants.
2. **[From source](#2-from-source)** if you want the Python package: the command-line
   mixer, `.m3u` export and Plex, out of a checkout.
3. **[Development](#3-development)** if you want to change Attune or build the app yourself.

---

## 1. The installer

Windows 10 or 11. Nothing else needed. No Python, no ffmpeg, no administrator password.
The one Windows component Attune relies on is Microsoft's WebView2 runtime, which draws
the window; it is part of Windows 11 and of most up-to-date Windows 10 machines. If it is
missing, Attune says so when it starts and points you at
[Microsoft's download page](https://developer.microsoft.com/microsoft-edge/webview2/).

1. Download **AttuneSetup-0.2.3.exe** (about 450 MB) from the
   [Releases page](https://github.com/Maestro8484/attune/releases). Once installed it takes
   about 900 MB of disk.
2. Run it. Windows shows **"Windows protected your PC"** because the file isn't
   code-signed. Click **More info**, then **Run anyway**.
3. It installs into `%LOCALAPPDATA%\Programs\Attune` and adds an **Attune** entry to the
   Start menu. A desktop shortcut is offered as a tick box and is off by default.

Prefer not to install anything? Take **Attune-0.2.3-win64.zip** (about 520 MB) from the same page instead,
unzip it anywhere, and run `Attune.exe` from the folder.

Either way, what happens next is in [docs/FIRST_RUN.md](docs/FIRST_RUN.md).

### Coming from 0.1

Install over the top. Your library, playlists and settings live in `%APPDATA%\Attune` and
carry on, and your mixes keep working exactly as they did.

A library analysed by 0.1.0 to 0.1.2 was made with a copy of the listening model that had
never been trained, and 0.2.0 carries the trained one. The two kinds of fingerprint are
unrelated numbers, so new songs are not added to an older library until it has been
fingerprinted again. A scan says so instead of mixing the two. To bring it across: open
Preferences, Library, find **Sound fingerprints**, and press **Fingerprint every song again**.
It asks once, makes a copy of the library beside it, and does every song again, about 1.6
seconds a song on one desktop PC's processor, so hours for a large library. **Stop** halts
it and **Continue** picks it up where it left off. When it finishes, **Load now** brings the
library up under the new recipe. That row only appears when there is something to do.

### Checking the download

`SHA256SUMS.txt` on the Releases page carries a checksum for both files.

```
Get-FileHash .\AttuneSetup-0.2.3.exe -Algorithm SHA256
```

With Git Bash, WSL, macOS or Linux, `sha256sum -c SHA256SUMS.txt` checks both at once.

### Removing it

Settings, then Apps, then Attune, then Uninstall. Or the **Uninstall Attune** entry in the
Start menu. It removes the program and deliberately leaves your settings and your analysed
library alone, in `%APPDATA%\Attune`. Delete that folder by hand if you want no trace.

If you used the portable zip, delete the folder.

---

## 2. From source

For the Python package rather than the app: the command-line tools, `.m3u` export and the
Plex integration, running out of a checkout. Works anywhere Python does, though only
Windows has been exercised.

### What you need

- **Python 3.10 or newer.**
- **ffmpeg, only if you want m4a, aac or wma.** Everything else decodes through libsndfile,
  which arrives with the `soundfile` wheel. The installed app bundles its own ffmpeg; a
  source checkout does not, so put `ffmpeg` on your PATH if you need those three
  (`winget install ffmpeg`, `brew install ffmpeg`, `apt install ffmpeg`).

### Install

```
git clone https://github.com/Maestro8484/attune.git
cd attune
python -m venv .venv
.venv\Scripts\activate
pip install -e .[app]
```

`source .venv/bin/activate` on macOS and Linux.

**Install the `[app]` extra, not the bare package.** The bare `pip install -e .` gives you
the librosa engine and **no ONNX runtime**, so the 267 MiB model cannot be loaded at all and
the good engine never starts. `[app]` adds the web UI and that runtime. (The tag reader,
mutagen, is a core dependency and comes with the bare install; this paragraph used to say
otherwise and that was stale.) The other extras:

```
pip install -e .[bridge]   # the LAN web UI over a live MusicIP Mixer
pip install -e .[dev]      # pytest
pip install -e .[neural]   # PyTorch, only if you want to re-derive embeddings the slow way
```

### Get the model

The neural model the default engine uses is **not in the repository**. It's 267 MiB, and
keeping it out is what makes a clone small and fast.

```
python tools/fetch_model.py
```

That downloads it from the project's own release assets, checks it against a pinned SHA-256,
and puts it in `src/models/`. `--check` verifies what's already there and downloads nothing.
`--force` fetches again over a good copy.

Without the model the librosa engine still works, and the CLAP-based default does not.

A checkout that still has the model from 0.1.2 or earlier: `fetch_model.py` recognises the
earlier file and replaces it. A library made with that earlier file is brought across with
`python tools/refingerprint.py --db <library> --yes`, the same steps as the Preferences
button in the app (see [Coming from 0.1](#coming-from-01)).

### Use it

```
attune-scan import-folder "D:\Music"      # walk the folder, read tags
attune-scan analyze --workers 6           # listen to each track, once
attune-scan stats                         # how far along it is
attune-mix --seed "D:\Music\Artist\Track.mp3" --size 25 --style 40 --variety 3
```

`attune-mix` is the librosa engine and works as soon as `analyze` has finished.

For the engine the app actually uses, add the embeddings and mix with `attune-hybrid`:

```
attune-embed-onnx --db data/mixer.db      # needs the model fetched above
attune-hybrid --seed "D:\Music\Artist\Track.mp3" --size 25
```

`attune-embed-onnx` is the torch-free embedder and is the one to use. There's also
`attune-embed`, which does the same job through PyTorch and needs the `[neural]` extra and
about 2.5 GB of downloads. It exists as the reference implementation; you don't need it.

### The web UI from a checkout

```
python web/app.py --db data/mixer.db --port 8778
```

Then open `http://127.0.0.1:8778/`. `python desktop/app_desktop.py` wraps that same UI in a
window instead of a browser tab.

### The LAN bridge

Only useful if you still have a working MusicIP Mixer. See
[bridge/README.md](bridge/README.md).

---

## 3. Development

Everything in section 2, plus the tests and, if you want it, the build.

### Tests

```
pip install -e .[dev]
pytest tests -q -rs
```

On a clean clone this gives **518 passed, 41 skipped** (measured 2026-12-19 on a fresh clone with
the app's own packages installed; the automated checks leave the window library out, so one more
check is skipped there). The 41 skips
are all in `test_key_compat.py` and are correct: 40 of those cases exercise a module that lives
in the author's private research workspace, not in this repository, so they can't run anywhere
else and skip loudly rather than failing, and the other one is a pair that another case covers.

**You don't need the model to run the tests.** None of them load it.

### Building the Windows app

```
pip install -r desktop/requirements-build.txt
python desktop/build.py
```

That produces `dist/Attune/`, holding `Attune.exe` and a nested `analyzer/` program.

**One thing a fresh clone doesn't have.** The build needs `desktop/ffbin/ffmpeg.exe` and
that folder is deliberately git-ignored, because the binary is about 148 MB and has no
business in a source tree. So a fresh clone or a git worktree never has it, and
`desktop/build.py` **refuses to build without it** rather than quietly producing an app that
can't read some of your music. Download an ffmpeg build for Windows, put `ffmpeg.exe` in
`desktop/ffbin/`, and build again. To build deliberately without it, pass `--no-ffmpeg`, and
understand that roughly one mp3 in fourteen from a real library then fails to analyse.

`--gui-only` rebuilds just `Attune.exe` and keeps the analyzer that's already there, which is
much faster while you're working on the UI.

### Making a release

See [docs/RELEASING.md](docs/RELEASING.md).
