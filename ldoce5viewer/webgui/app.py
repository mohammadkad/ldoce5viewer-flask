"""The Flask application: HTTP equivalents of the Qt URL-scheme handler
(``qtgui/access.py``) and of the main window's search behaviour
(``qtgui/main.py``)."""

import os
import re
import sys
import threading
import traceback
from urllib.parse import urlencode

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
)

from .. import __version__
from ..ldoce5 import ArchiveError, FilemapError, NotFoundError
from ..ldoce5.idmreader import is_ldoce5_dir
from ..utils.text import MATCH_CLOSE_TAG, MATCH_OPEN_TAG
from . import advsearch
from .config import Config, discover_sources
from .services import INCREMENTAL_LIMIT, FTS_HWDPHR_LIMIT, SearchUnavailable, Services

_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_STATIC_DIR = os.path.join(os.path.dirname(_PKG_DIR), "static")  # original assets
_ASSETS_DIR = os.path.join(_PKG_DIR, "assets")

# The generated HTML/CSS uses Qt's custom URL schemes.  They are translated
# to plain HTTP paths on the way out, so the original transformers
# (ldoce5/transform*.py) and stylesheets need no changes.
_SCHEME_REWRITES = (
    (b"static:///", b"/static/"),
    (b"dict:///", b"/dict/"),
    (b"audio:///", b"/audio/"),
    (b"lookup:///?", b"/lookup?"),
    (b"search:///?", b"/search?"),
)
_BRIDGE_TAG = b'<script src="/assets/bridge.js"></script>'


def rewrite_schemes(data):
    for old, new in _SCHEME_REWRITES:
        data = data.replace(old, new)
    return data


def inject_bridge(data):
    i = data.find(b"</head>")
    if i >= 0:
        return data[:i] + _BRIDGE_TAG + data[i:]
    return data + _BRIDGE_TAG


def replace_htmltags(s):
    """Port of the helper inside ``MainWindow._updateIndex``."""
    s = MATCH_CLOSE_TAG.sub("</span>", s)
    return MATCH_OPEN_TAG.sub(lambda m: '<span class="%s">' % m.group(1), s)


def scope_css(css, scope):
    """Prefix every selector of a (flat) stylesheet with *scope*."""
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        sels = [s.strip() for s in m.group(1).split(",") if s.strip()]
        sels = [scope if s == "body" else "%s %s" % (scope, s) for s in sels]
        out.append("%s {%s}" % (", ".join(sels), m.group(2)))
    return "\n".join(out)


def _item_json(items):
    return [
        [replace_htmltags(it[0]), it[1], it[2], it[3]] for it in items
    ]


def create_app(config=None, index_dir=None, data_dir=None):
    app = Flask(
        __name__,
        static_folder=None,  # /static is served from the original static dir
        template_folder=os.path.join(_PKG_DIR, "templates"),
    )
    config = config or Config(index_dir=index_dir, data_dir=data_dir)
    services = Services(config)
    app.config["LDOCE_CONFIG"] = config
    app.config["LDOCE_SERVICES"] = services
    job_holder = {"job": None}
    job_lock = threading.Lock()

    # ------------------------------------------------------------------ helpers

    def index_ready():
        return config.check_index()[0]

    def not_ready_json():
        ok, reason = config.check_index()
        return jsonify(error=reason, setup=True), 503

    # ------------------------------------------------------------------ pages

    @app.route("/")
    def index():
        ok, reason = config.check_index()
        if not ok:
            return redirect("/setup?" + urlencode({"reason": reason}))
        return render_template(
            "index.html",
            version=__version__,
            q=request.args.get("q", ""),
            go=request.args.get("go", ""),
            incr_limit=INCREMENTAL_LIMIT,
            fts_limit=FTS_HWDPHR_LIMIT,
        )

    @app.route("/lookup")
    def lookup():
        """``lookup:///?q=...`` - fill the search box and open the first hit."""
        q = request.args.get("q", "").replace("+", " ")
        return redirect("/?" + urlencode({"q": q, "go": "1"}))

    @app.route("/about")
    def about():
        with open(
            os.path.join(_REPO_STATIC_DIR, "documents", "about.html"), "rb"
        ) as f:
            data = f.read()
        data = data.replace(b"{% current_version %}", __version__.encode("ascii"))
        data = re.sub(rb'<img src="qrc:[^>]*>', b"", data)
        data = rewrite_schemes(data)
        return Response(inject_bridge(data), mimetype="text/html")

    # ------------------------------------------------------- original static files

    @app.route("/static/<path:filename>")
    def repo_static(filename):
        if filename.endswith(".css"):
            full = os.path.normpath(os.path.join(_REPO_STATIC_DIR, filename))
            if not full.startswith(_REPO_STATIC_DIR + os.sep) or not os.path.isfile(
                full
            ):
                abort(404)
            with open(full, "rb") as f:
                data = rewrite_schemes(f.read())
            resp = Response(data, mimetype="text/css")
        else:
            resp = send_from_directory(_REPO_STATIC_DIR, filename)
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.route("/assets/list-scoped.css")
    def list_css():
        """static/styles/list.css (the sidebar's stylesheet in the Qt app),
        scoped to the results list."""
        with open(os.path.join(_REPO_STATIC_DIR, "styles", "list.css"), "r") as f:
            css = scope_css(f.read(), "#results")
        return Response(css, mimetype="text/css")

    @app.route("/assets/<path:filename>")
    def assets(filename):
        resp = send_from_directory(_ASSETS_DIR, filename)
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    # --------------------------------------------------------- dictionary content

    @app.route("/dict/<path:path>")
    def dict_content(path):
        """Equivalent of the ``dict:`` scheme."""
        try:
            (data, mime) = services.ldoce5().get_content("/" + path)
        except NotFoundError:
            return Response(
                b"<h2>Content Not Found</h2>", status=404, mimetype="text/html"
            )
        except FilemapError:
            return Response(
                b"<h2>File-Location Map Not Available</h2>",
                status=503,
                mimetype="text/html",
            )
        except ArchiveError:
            return Response(
                b"<h2>Dictionary Data Not Available</h2>",
                status=503,
                mimetype="text/html",
            )

        if data is None:
            abort(404)

        if mime.startswith("text/html"):
            data = inject_bridge(rewrite_schemes(data))
            return Response(data, mimetype="text/html")

        resp = Response(data, mimetype=mime)
        resp.headers["Cache-Control"] = "private, max-age=86400"
        return resp

    @app.route("/audio/<path:path>")
    def audio(path):
        """Equivalent of the ``audio:`` scheme (the browser plays the MP3
        instead of QMediaPlayer)."""
        try:
            (data, mime) = services.ldoce5().get_content("/" + path)
        except (NotFoundError, FilemapError, ArchiveError):
            abort(404)
        if data is None or not mime or not mime.startswith("audio/"):
            abort(404)
        resp = Response(data, mimetype=mime)
        resp.headers["Cache-Control"] = "private, max-age=86400"
        return resp

    # ----------------------------------------------------------------- search API

    @app.route("/api/search")
    def api_search():
        """Incremental search (``MainWindow._incremental_search``)."""
        if not index_ready():
            return not_ready_json()
        q = request.args.get("q", "")
        try:
            results = services.incremental_search(q, INCREMENTAL_LIMIT)
        except SearchUnavailable as e:
            return jsonify(error=str(e)), 503
        return jsonify(items=_item_json(results))

    @app.route("/api/fulltext")
    def api_fulltext():
        """Full-text headword/phrase search (``AsyncFTSearcher``)."""
        if not index_ready():
            return not_ready_json()
        q = request.args.get("q", "")
        filters = request.args.get("filters") or None
        types = tuple(t for t in request.args.get("types", "").split(",") if t)
        unlimited = request.args.get("limit") == "none"
        limit = None if unlimited else FTS_HWDPHR_LIMIT + 1
        try:
            results = services.fulltext_search(
                q, filters=filters, itemtypes=types, limit=limit
            )
        except SearchUnavailable as e:
            return jsonify(error=str(e)), 503
        except Exception:
            return (
                jsonify(error="The full-text search index has not been created "
                        "yet or broken."),
                503,
            )
        return jsonify(items=_item_json(results))

    @app.route("/api/suggest")
    def api_suggest():
        """Spell correction (``MainWindow._onTimerSpellCorrection``)."""
        if not index_ready():
            return not_ready_json()
        q = request.args.get("q", "").strip()
        if not q or len(q.split()) != 1:
            return jsonify(words=[])
        try:
            return jsonify(words=services.correct(q))
        except Exception:
            return jsonify(words=[])

    # ------------------------------------------------------- advanced search pages

    @app.route("/advanced")
    def advanced():
        return render_template(
            "advanced.html",
            tree=advsearch.load_tree(),
            modes=sorted(
                advsearch.MODE_DICT.items(), key=lambda kv: kv[1]["prio"]
            ),
        )

    @app.route("/advanced/go")
    def advanced_go():
        """Form target: build the AND/OR filter and show the results."""
        phrase = request.args.get("phrase", "").strip()
        filters = advsearch.make_filter(request.args.getlist("code"))
        q = [("mode", "headwords"), ("sidebar", "1")]
        if phrase:
            q.append(("phrase", phrase))
        if filters:
            q.append(("filters", filters))
        return redirect("/search?" + urlencode(q))

    @app.route("/search")
    def search():
        """Equivalent of the ``search:`` scheme."""
        if not index_ready():
            return Response(
                "<p>The index has not been created yet. "
                '<a href="/setup" target="_top">Create it</a>.</p>',
                mimetype="text/html",
            )
        try:
            hp = services.fts_hwdphr()
            de = services.fts_defexa()
        except SearchUnavailable:
            return Response(
                "<p>The full-text search index has not been created yet or broken.</p>",
                mimetype="text/html",
            )
        try:
            html = advsearch.search_and_render(request.args, hp, de)
        except Exception:
            s = "<h2>Error</h2><div>{0}</div>".format(
                "<br>".join(
                    _escape(l) for l in traceback.format_exc().splitlines()
                )
            )
            return Response(s, mimetype="text/html")

        if request.args.get("sidebar"):
            # let the main window mirror the search in its result list
            meta = '<meta name="ldoce-sidebar" content="1">'
            html = html.replace("</head>", meta + "</head>", 1)
        return Response(html, mimetype="text/html")

    # ------------------------------------------------------------- indexing / setup

    @app.route("/setup")
    def setup():
        ok, reason = config.check_index()
        return render_template(
            "setup.html",
            reason=request.args.get("reason", "") or reason,
            ready=ok,
            data_dir=config.data_dir or discover_sources(),
            index_dir=config.index_dir,
            has_index_files=config.index_files_exist(),
            version=__version__,
        )

    def _json_body():
        # Requiring a JSON content type forces a CORS preflight, so other
        # websites cannot trigger these endpoints from a visitor's browser.
        if not request.is_json:
            abort(415)
        return request.get_json(silent=True) or {}

    @app.route("/api/index/check", methods=["POST"])
    def index_check():
        path = (_json_body().get("path") or "").strip()
        return jsonify(valid=bool(path) and is_ldoce5_dir(path))

    @app.route("/api/index/start", methods=["POST"])
    def index_start():
        path = (_json_body().get("path") or "").strip()
        if not path or not is_ldoce5_dir(path):
            return jsonify(error="{0} is not the LDOCE5 archive.".format(path)), 400
        try:
            from .indexer import IndexingJob
        except ImportError as e:
            return jsonify(error="Cannot build the index: {0}".format(e)), 500

        with job_lock:
            job = job_holder["job"]
            if job is not None and job.running:
                return jsonify(error="Indexing is already running."), 409
            services.close()
            config.pop("dataDir", None)
            config.pop("versionIndexed", None)
            job = IndexingJob(config, path, on_finished=lambda j: services.close())
            job_holder["job"] = job
            job.start()
        return jsonify(ok=True)

    @app.route("/api/index/status")
    def index_status():
        job = job_holder["job"]
        if job is None:
            return jsonify(state="idle", messages=[], next=0)
        try:
            since = int(request.args.get("since", "0"))
        except ValueError:
            since = 0
        return jsonify(job.status(since))

    @app.route("/api/index/cancel", methods=["POST"])
    def index_cancel():
        _json_body()
        job = job_holder["job"]
        if job is not None and job.running:
            job.abort()
        return jsonify(ok=True)

    @app.route("/api/index/use-existing", methods=["POST"])
    def index_use_existing():
        """Skip indexing when the index files already exist (for instance
        after pointing --index-dir at the desktop viewer's data folder)."""
        path = (_json_body().get("path") or "").strip()
        if not path or not is_ldoce5_dir(path):
            return jsonify(error="{0} is not the LDOCE5 archive.".format(path)), 400
        if not config.index_files_exist():
            return jsonify(error="No index files found in " + config.index_dir), 400
        services.close()
        config["dataDir"] = path
        config.save()
        return jsonify(ok=True)

    return app


def _escape(s):
    from html import escape

    return escape(s)


def main(argv=None):
    import argparse

    p = argparse.ArgumentParser(description="LDOCE5 Viewer - Flask edition")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5000)
    p.add_argument(
        "--data-dir",
        default=os.environ.get("LDOCE5_DATA_DIR"),
        help="path of the 'ldoce5.data' folder (env: LDOCE5_DATA_DIR)",
    )
    p.add_argument(
        "--index-dir",
        default=os.environ.get("LDOCE5_INDEX_DIR"),
        help="where index files are stored (env: LDOCE5_INDEX_DIR)",
    )
    p.add_argument("--debug", action="store_true")
    args = p.parse_args(argv)

    app = create_app(index_dir=args.index_dir, data_dir=args.data_dir)
    print("LDOCE5 Viewer (Flask) - http://{0}:{1}/".format(args.host, args.port))
    app.run(host=args.host, port=args.port, debug=args.debug, threaded=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
