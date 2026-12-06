# LDOCE5 Viewer – Flask Edition

![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![Flask](https://img.shields.io/badge/built%20with-Flask-black)
![License](https://img.shields.io/badge/license-GPLv3-green)

A browser-based dictionary viewer for the **Longman Dictionary of Contemporary English, 5th edition (LDOCE5)**.

This project is a Flask port of [ciscorn/ldoce5viewer](https://github.com/ciscorn/ldoce5viewer) (originally a PySide6/Qt desktop application by Taku Fukada). The Qt interface is replaced by a web interface served by Flask. The dictionary reader, the XML-to-HTML transformers, the search indexes and the stylesheets are the **original code, used unmodified**, so entries look and behave like they do in the desktop viewer.

> **You need your own copy of LDOCE5.** This repository contains no dictionary data. It reads the `ldoce5.data` folder from a legally obtained LDOCE5 DVD-ROM (or a copy of it) that you already own.

---

## Table of contents

- [Features](#features)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Usage](#usage)
  - [Searching](#searching)
  - [Keyboard shortcuts](#keyboard-shortcuts)
  - [Advanced search](#advanced-search)
  - [Toolbar](#toolbar)
- [Command-line options](#command-line-options)
- [Where files are stored](#where-files-are-stored)
- [Project layout](#project-layout)
- [HTTP routes](#http-routes)
- [Differences from the desktop version](#differences-from-the-desktop-version)
- [Security notes](#security-notes)
- [Running the tests](#running-the-tests)
- [Troubleshooting](#troubleshooting)
- [The original desktop (Qt) version](#the-original-desktop-qt-version)
- [Credits](#credits)
- [License](#license)

---

## Features

- **Instant search** with incremental prefix matching as you type, merged with full-text headword/phrase results (the same logic as the desktop app).
- **Wildcards** (`*`, `?`) and **spelling suggestions** ("Did you mean …") when nothing matches.
- **Complete entries**: definitions, examples, collocations, thesaurus, word sets, phrase bank, word families, etymologies, Language Activator, pictures (with lightbox) and sound effects.
- **Audio playback** for British and American headword pronunciations and for example sentences, plus an **auto-play** option.
- **Advanced search**: headwords, phrasal verbs, phrases, collocations, example sentences and definitions, with a criteria tree (frequency, part of speech, register, region, subject, language of origin, …).
- **Index builder in the browser**: a setup page indexes your `ldoce5.data` folder with a live progress log and a Cancel button.
- **Back / Forward**, **zoom**, and **"look up selected text"**.
- Runs wherever Python runs (Linux, macOS, Windows) and can be used from any modern browser.
- Works on **Python 3.12+** (see [Troubleshooting](#troubleshooting) for the compatibility shim).

## How it works

```
 Browser                                   Flask (ldoce5viewer/webgui)                Original code (unchanged)
┌──────────────────────────┐   HTTP    ┌───────────────────────────────┐        ┌────────────────────────────┐
│ search box + result list │ ───────►  │ /api/search     ────────────────────►   │ incremental.py             │
│ (assets/app.js)          │           │ /api/fulltext   ────────────────────►   │ fulltext.py  (Whoosh)      │
│                          │           │ /search, /advanced                      │                            │
│ <iframe> entry view      │ ───────►  │ /dict/…  /audio/…  ─────────────────►   │ ldoce5/  (reader,          │
│ (+ assets/bridge.js)     │           │ /static/…  (rewrites URL schemes)       │  filemap, transform*, …)   │
│                          │           │ /setup + /api/index/* ──────────────►   │ indexing code (verbatim)   │
└──────────────────────────┘           └───────────────────────────────┘        └────────────────────────────┘
```

The desktop application serves content through Qt custom URL schemes (`dict:`, `static:`, `audio:`, `lookup:`, `search:`). The original transformers still generate links in those schemes; the Flask layer translates them to ordinary HTTP paths on the way out (`rewrite_schemes()` in `webgui/app.py`). That is why the original `ldoce5/transform*.py` files and CSS did not need any changes.

The page shown in the iframe gets a small script injected (`assets/bridge.js`) that plays audio in the browser, forwards `lookup` clicks to the search box, and reports the page title and pronunciations to the main window.

## Requirements

- Python 3.8 or newer (developed and tested on 3.12)
- [Flask](https://flask.palletsprojects.com/) ≥ 2.2
- [lxml](https://lxml.de/) ≥ 4.9.1
- [Whoosh](https://whoosh.readthedocs.io/) ≥ 2.7.4 (or its maintained fork, `Whoosh-Reloaded`)
- An LDOCE5 `ldoce5.data` folder (≈ 3–10 minutes of indexing the first time)

## Installation

```bash
git clone https://github.com/mohammadkad/ldoce5viewer-flask.git
cd ldoce5viewer-flask

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements-web.txt
```

If Whoosh 2.7.4 gives errors on your Python version, install the fork instead:

```bash
pip install Whoosh-Reloaded
```

## Quick start

```bash
python ldoce5viewer_web.py
```

Open <http://127.0.0.1:5000/>.

On the first start you are redirected to **/setup**:

1. Enter the path to your `ldoce5.data` folder (the folder *on the machine running the server*). If you pass `--data-dir` / set `LDOCE5_DATA_DIR`, or it is installed in a default Windows location, the field is pre-filled.
2. Click **Start indexing** and wait for *"Index successfully created!"* – the log shows progress, and **Cancel** aborts and cleans up.
3. Click **Open the dictionary**.

You only index once. After that, the server starts straight into the dictionary.

## Usage

### Searching

| Query                | Meaning                                                           |
|----------------------|-------------------------------------------------------------------|
| `hello`              | Prefix match on headwords and phrases while typing, plus full-text matches |
| `colo?r`, `inter*`   | Wildcard headword search (`?` = one character, `*` = any number)  |
| `take off`           | Phrases / phrasal verbs containing these words                    |
| `give & up`, `give AND up` | Both words must match                                       |
| `run -fast`, `run NOT fast` | Exclude a word                                             |

Words are matched across their inflected forms using the word-variation database built during indexing. Accents are ignored.

Clicking a result opens the entry on the right. Cross-references inside an entry open other entries; links to words that are not dictionary entries (`NonDV`) run a new search.

### Keyboard shortcuts

| Keys                         | Action                                                  |
|------------------------------|---------------------------------------------------------|
| *(just start typing)*        | Focus the search box and search (also from inside an entry) |
| `↓` / `Enter` / `Ctrl+J`     | Select the best match, then the next result             |
| `↑` / `Shift+Enter` / `Ctrl+K` | Previous result                                       |
| `Backspace` (outside the box) | Focus the box and delete the last character            |
| `Alt+←` / `Alt+→`            | Browser back / forward (or use the ◀ ▶ buttons)         |

### Advanced search

Click **Advanced** in the toolbar:

- Type an optional phrase (wildcards allowed).
- Tick criteria in the tree. Items ticked **inside one group are OR-ed**, **different groups are AND-ed**. For example *Most frequent spoken words → 1000* **and** *Part of speech → noun*.
- **Search** shows the matching headwords and also fills the result list on the left.
- On the results page, switch between **Headwords, Phrasal Verbs, Phrases, Collocations, Examples** and **Definitions**.

The **Examples** and **Definitions** toolbar buttons search those texts for whatever is in the search box.

### Toolbar

| Control            | Purpose                                                                    |
|--------------------|----------------------------------------------------------------------------|
| ◀ ▶                | Back / forward in the entry pane                                           |
| Examples / Definitions | Search example sentences / definitions for the current phrase          |
| Advanced           | Open the advanced-search form                                              |
| Auto-play          | Off / British / American: play the headword audio when an entry opens      |
| Selection          | Look up the text currently selected in the entry                           |
| A− / A+            | Zoom the entry pane (remembered by the browser)                            |
| Index              | Go to the setup page to rebuild the index                                  |
| About              | Version, credits                                                           |

Browsers may block auto-play until you have interacted with the page (a click or a key press is enough).

## Command-line options

```text
python ldoce5viewer_web.py [--host HOST] [--port PORT]
                           [--data-dir PATH] [--index-dir PATH] [--debug]
```

| Option         | Environment variable   | Default                    | Description                                   |
|----------------|------------------------|----------------------------|-----------------------------------------------|
| `--host`       |                        | `127.0.0.1`                | Interface to bind                             |
| `--port`       |                        | `5000`                     | Port                                          |
| `--data-dir`   | `LDOCE5_DATA_DIR`      | from the setup page        | Path to the `ldoce5.data` folder              |
| `--index-dir`  | `LDOCE5_INDEX_DIR`     | see below                  | Where the index files and settings live       |
| `--debug`      |                        | off                        | Flask debug mode / reloader                   |

To **reuse an index** created earlier (for example by the desktop viewer), start with `--index-dir` pointing at that folder and press **Use existing index** on the setup page: no re-indexing is needed.

## Where files are stored

Index files and `settings.json` are written to:

| OS      | Default location                                         |
|---------|----------------------------------------------------------|
| Linux   | `~/.local/share/ldoce5viewer-web` (or `$XDG_DATA_HOME/ldoce5viewer-web`) |
| macOS   | `~/Library/Application Support/LDOCE5ViewerWeb`          |
| Windows | `%LOCALAPPDATA%\LDOCE5ViewerWeb`                         |

The folder is deliberately different from the desktop viewer's, so the two never overwrite each other. Contents (same names as the desktop app): `filemap.cdb`, `incremental.db`, `variations.cdb`, `fulltext_hp/`, `fulltext_de/`, plus `settings.json`. Delete the folder to start over.

## Project layout

```
ldoce5viewer_web.py            Launcher for the Flask edition
requirements-web.txt           Dependencies of the Flask edition
ldoce5viewer/
├── webgui/                    ★ The Flask front-end (new)
│   ├── app.py                 Routes, URL-scheme rewriting, CLI
│   ├── config.py              Paths and settings.json (replaces qtgui/config.py)
│   ├── services.py            Lazily opened searchers, shared by requests
│   ├── indexer.py             Indexing job (original code + a thread)
│   ├── advsearch.py           Advanced-search modes and renderers
│   ├── compat.py              Python 3.12 shim for the original idmreader.py
│   ├── templates/             index.html, setup.html, advanced.html
│   └── assets/                app.js, bridge.js, setup.js, advanced.js, CSS
├── ldoce5/                    Original: DVD reader, filemap, XML → HTML transformers
├── incremental.py             Original: incremental headword search
├── fulltext.py                Original: Whoosh full-text search
├── utils/                     Original: cdb, text helpers
├── static/                    Original: CSS, jQuery, colorbox, images, about page
└── qtgui/                     Original Qt GUI (untouched, not used by the Flask edition)
tests/
├── test_webgui.py             Unit/integration tests (fake dictionary data)
└── e2e_browser.py             Optional browser test (Playwright)
```

## HTTP routes

| Route                         | Purpose                                                              |
|-------------------------------|----------------------------------------------------------------------|
| `GET /`                       | Main window (redirects to `/setup` until an index exists)            |
| `GET /lookup?q=…`             | Fill the search box and open the first match (replaces `lookup:`)    |
| `GET /dict/<archive>/<name>`  | Dictionary content: entries, collocations, pictures, … (replaces `dict:`) |
| `GET /audio/<archive>/<name>` | MP3 data for pronunciations and sound effects (replaces `audio:`)    |
| `GET /static/…`               | Original static files (CSS gets scheme rewriting)                    |
| `GET /assets/…`               | Front-end scripts and styles of the Flask edition                    |
| `GET /search?mode=&phrase=&filters=` | Advanced-search results page (replaces `search:`)             |
| `GET /advanced`, `/advanced/go` | Advanced-search form and its form target                           |
| `GET /api/search?q=`          | Incremental search → `{"items": [[labelHtml, path, sortkey, prio], …]}` |
| `GET /api/fulltext?q=&types=&filters=&limit=` | Full-text headword/phrase search                     |
| `GET /api/suggest?q=`         | Spelling suggestions                                                 |
| `GET /setup`, `GET /about`    | Setup page, About page                                               |
| `POST /api/index/check`       | Is this path a valid `ldoce5.data` folder?                           |
| `POST /api/index/start`       | Start indexing (`{"path": …}`)                                       |
| `GET /api/index/status?since=` | Poll progress messages                                              |
| `POST /api/index/cancel`      | Abort a running job                                                  |
| `POST /api/index/use-existing`| Adopt index files that are already present                           |

## Differences from the desktop version

Not carried over (the browser provides most of them already):

- Clipboard monitoring and the system tray / single-instance handling
- Native printing and print preview (use the browser's *Print*)
- Find-in-page bar (use the browser's *Find*, `Ctrl+F`)
- Window-geometry and splitter persistence (the sidebar is resizable with its drag handle)

Added for the web: a setup page with progress log, a combined advanced-search form, and browser audio playback.

## Security notes

- The server binds to **`127.0.0.1`** by default and is meant for **personal, single-user use**. It serves copyrighted dictionary content; do not expose it to the internet.
- The setup page reads a path **on the server's file system** and only accepts it if it passes the original `is_ldoce5_dir()` check. Index-management endpoints require a JSON content type (which blocks cross-site form submissions).
- Run **one process**: the state of a running indexing job is kept in memory. Threads are fine (the default Flask server is threaded).

## Running the tests

```bash
python -m unittest tests.test_webgui
```

The tests generate a small fake `ldoce5.data` tree in the real archive format and run the original file-map builder and incremental index writer on it, then exercise every route. Parts that need Whoosh are tested with a stub unless Whoosh is installed.

Optional browser test (drives the real UI with Chromium):

```bash
pip install playwright && playwright install chromium
python tests/e2e_browser.py
```

> **Honest scope of testing:** the suite uses fake data because the real dictionary is proprietary. Indexing a real DVD and Whoosh-backed searches on real data have not been verified by the automated tests – if you hit a problem there, please open an issue with the log from the setup page.

## Troubleshooting

**`ImportError: cannot import name 'SafeConfigParser'`**  
The original `ldoce5/idmreader.py` uses APIs removed in Python 3.12. `ldoce5viewer/webgui/compat.py` restores them, and it is imported automatically by `ldoce5viewer.webgui`. If you import `ldoce5viewer.ldoce5` yourself, do `import ldoce5viewer.webgui` first.

**The setup page says the folder is "not the LDOCE5 archive"**  
Select the `ldoce5.data` folder itself (the one that contains `fs.skn`, `picture.skn`, `activator.skn`, …), and make sure the path is on the machine running the server.

**"The full-text search index has not been created yet or broken"** or **"Whoosh is not available"**  
Install Whoosh (`pip install Whoosh` or `Whoosh-Reloaded`), then re-run indexing from `/setup`.

**Indexing was cancelled or failed**  
The partially written index is removed automatically. Fix the cause shown in the log and start again.

**No sound**  
Check that the *Auto-play* selector is not blocked by the browser's autoplay policy (click somewhere on the page first) and that the entry has audio in your LDOCE5 data.

**Port already in use**  
Start with `--port 8000` (or any free port).

**Entries look unstyled**  
Make sure `ldoce5viewer/static/` is present (it is part of the original repository) and force-refresh the page.

## The original desktop (Qt) version

The original PySide6 application is still in the repository under `ldoce5viewer/qtgui` and is untouched. To run it, install the original requirements and start the original launcher:

```bash
pip install -r requirements.txt
python ldoce5viewer.py
```

## Credits

- **Flask edition** – Mohammad Kadkhodaei – [github.com/mohammadkad](https://github.com/mohammadkad)
- **LDOCE5 Viewer** (original application, reader, transformers, indexes, stylesheets) – Taku Fukada – <https://github.com/ciscorn/ldoce5viewer>. The upstream project is no longer maintained.
- Stylesheet improvements in the original were contributed by Tomasz P. Szynalski ([Antimoon](http://www.antimoon.com/)).
- Libraries: [Flask](https://flask.palletsprojects.com/), [lxml](https://lxml.de/), [Whoosh](https://github.com/mchaput/whoosh), [jQuery](https://jquery.com/) and [ColorBox](http://www.jacklmoore.com/colorbox/), and a pure-Python implementation of [cdb](http://cr.yp.to/cdb.html) (see `COPYING.txt`).

*Longman Dictionary of Contemporary English* is a trademark and copyrighted work of Pearson Education Limited. This project is not affiliated with or endorsed by Pearson or Longman.

## License

This project is free software licensed under the **GNU General Public License, version 3 or later**, like the original LDOCE5 Viewer. See [`LICENSE.txt`](LICENSE.txt) and [`COPYING.txt`](COPYING.txt).
