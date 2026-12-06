"""Tests for the Flask front-end.

A tiny fake 'ldoce5.data' tree is generated on the fly (the real data is
proprietary), and the real ``filemap`` / ``incremental`` writers from the
original code base build the indexes.  Whoosh-dependent behaviour is tested
with a stub searcher, and with the real library when it is installed.
"""

import importlib.util
import os
import shutil
import struct
import sys
import types
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# The indexer module imports Whoosh at the top.  When Whoosh is not installed,
# provide an empty stand-in so the (Whoosh-free) file-map code can be tested.
if importlib.util.find_spec("whoosh") is None:
    import ldoce5viewer

    _stub = types.ModuleType("ldoce5viewer.fulltext")
    _stub.IndexError = IndexError
    sys.modules["ldoce5viewer.fulltext"] = _stub
    ldoce5viewer.fulltext = _stub

# importing the webgui package first installs the Python 3.12 compat shim
from ldoce5viewer.webgui import advsearch, create_app  # noqa: E402
from ldoce5viewer import incremental  # noqa: E402
from ldoce5viewer.ldoce5 import filemap, idmreader  # noqa: E402
from ldoce5viewer.webgui.app import (  # noqa: E402
    inject_bridge,
    replace_htmltags,
    rewrite_schemes,
    scope_css,
)
from ldoce5viewer.webgui.config import Config  # noqa: E402
from ldoce5viewer.webgui.services import SearchUnavailable  # noqa: E402

ENTRY_XML = """<Entry id="ldoce5.1.hello.h0001">
<Head>
  <HWD><BASE>hello</BASE></HWD>
  <POS>exclamation</POS>
  <Audio resource="GB_HWD_PRON" topic="/gb_hwd_pron/hello_gb.mp3"/>
  <Audio resource="US_HWD_PRON" topic="/us_hwd_pron/hello_us.mp3"/>
</Head>
<Sense id="ldoce5.1.hello.s1">
  <DEF>used as a greeting</DEF>
  <EXAMPLE>Hello, how are you?
    <Audio resource="EXA_PRON" topic="/exa_pron/ex1.mp3"/></EXAMPLE>
  <Ref topic="ldoce5.1.world.w0001">world</Ref>
  <NonDV><REFHWD>good morning</REFHWD></NonDV>
  <ILLUSTRATION thumb="/picture/thumbnail/pic1.jpg"/>
</Sense>
</Entry>"""

JPEG = b"\xff\xd8\xff\xe0fake-jpeg"
MP3 = b"ID3fake-mp3"


def write_idm_archive(data_dir, archive_name, dirnames, files):
    """Write an archive in the IDM layout that ``idmreader`` parses.

    *files* is a list of ``(name, dir_index, bytes)``.  Everything goes into a
    single zlib block, each payload followed by a NUL byte.
    """
    base = os.path.join(data_dir, idmreader._ARCHIVE_DIRS[archive_name])
    dbase = os.path.join(base, "dirs.skn")
    fbase = os.path.join(base, "files.skn")
    os.makedirs(dbase, exist_ok=True)
    os.makedirs(fbase, exist_ok=True)

    def w(path, data, mode="wb"):
        with open(path, mode) as f:
            f.write(data)

    w(os.path.join(dbase, "config.cft"), "[DAT]\n$parent,0 = USHORT\n", "w")
    w(os.path.join(dbase, "NAME.tda"), b"".join(n.encode() + b"\0" for n in dirnames))
    w(os.path.join(dbase, "dirs.dat"), b"".join(struct.pack("<H", 0) for _ in dirnames))

    w(os.path.join(fbase, "config.cft"), "[DAT]\n$content,0 = ULONG\n$a_dirs,1 = USHORT\n", "w")
    w(os.path.join(fbase, "NAME.tda"), b"".join(n.encode() + b"\0" for (n, _, _) in files))
    blob, recs = b"", b""
    for (name, dir_index, data) in files:
        recs += struct.pack("<IH", len(blob), dir_index)
        blob += data + b"\0"
    w(os.path.join(fbase, "files.dat"), recs)
    comp = zlib.compress(blob) if files else b""
    w(os.path.join(fbase, "CONTENT.tda"), comp)
    w(os.path.join(fbase, "CONTENT.tda.tdz"), struct.pack("<LL", len(blob), len(comp)) if files else b"")


def build_fake_data(root):
    data_dir = os.path.join(root, "ldoce5.data")
    payloads = {
        "fs": [("hello.xml", 0, ENTRY_XML.encode())],
        "picture": [("pic1.jpg", 0, JPEG)],  # dir 0 is named "thumbnail"
        "gb_hwd_pron": [("hello_gb.mp3", 0, MP3)],
    }
    for archive in idmreader.get_archive_names():
        dirname = "thumbnail" if archive == "picture" else "root"
        write_idm_archive(data_dir, archive, [dirname], payloads.get(archive, []))
    assert idmreader.is_ldoce5_dir(data_dir)
    return data_dir, None


def build_indexes(config, _unused=None):
    """Build the file map with the *real* indexer code, and the incremental
    index with the real ``incremental.Maker``."""
    from ldoce5viewer.webgui.indexer import IndexingJob

    IndexingJob(config, config.data_dir)._make_filemap()

    mk = incremental.Maker(config.incremental_path, config.incremental_path + ".tmp")
    for plain, label, path, prio in [
        ("hello", "<h><n>hello</n> <p>exclamation</p></h>", "/fs/hello.h0001", 1),
        ("help", "<h><n>help</n></h>", "/fs/help.h0002", 1),
        ("helmet", "<h><n>helmet</n></h>", "/fs/helmet.h0003", 1),
        ("world", "<h><n>world</n></h>", "/fs/world.w0001", 1),
    ]:
        mk.add_item(plain, "hm", label, path, prio)
    mk.finalize()
    # stand-ins for the Whoosh directories (only their existence matters here)
    os.makedirs(config.fulltext_hwdphr_path, exist_ok=True)
    os.makedirs(config.fulltext_defexa_path, exist_ok=True)


class FakeSearcher(object):
    """Stands in for fulltext.Searcher (Whoosh)."""

    def __init__(self):
        self.calls = []

    def make_collector(self, limit=None):
        return ("collector", limit)

    def search(self, collector, query_str1=None, query_str2=None, itemtypes=(), highlight=False):
        self.calls.append((collector, query_str1, query_str2, tuple(itemtypes), highlight))
        if query_str1 == "zzzq":
            return []
        text = "a <span class=\"s_match\">greeting</span>" if highlight else None
        return [("<h><n>hello</n></h>", "/fs/hello.h0001", "hello", 1, text)]

    def correct(self, word, limit=5):
        return ["hello", "help"][:limit]

    def close(self):
        pass


class WebTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data_dir, _ = build_fake_data(self.tmp)
        self.config = Config(index_dir=os.path.join(self.tmp, "idx"), data_dir=self.data_dir)
        build_indexes(self.config)
        self.app = create_app(config=self.config)
        self.client = self.app.test_client()
        self.services = self.app.config["LDOCE_SERVICES"]
        self.fake = FakeSearcher()
        self.services._hp = self.fake
        self.services._de = self.fake

    def tearDown(self):
        self.services.close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class ContentTests(WebTestCase):
    def test_entry_is_transformed_and_links_rewritten(self):
        r = self.client.get("/dict/fs/hello.h0001")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.mimetype == "text/html")
        html = r.get_data(as_text=True)
        self.assertIn("used as a greeting", html)
        for scheme in ("dict:///", "static:///", "audio:///", "lookup:///"):
            self.assertNotIn(scheme, html)
        self.assertIn('href="/static/styles/entry.css"', html)
        self.assertIn("/audio/gb_hwd_pron/hello_gb.mp3", html)
        self.assertIn("/dict/fs/world.w0001", html)          # <Ref> link
        self.assertIn("/lookup?q=good+morning", html)         # <NonDV> link
        self.assertIn("/dict/picture/thumbnail/pic1.jpg", html)
        self.assertIn("/assets/bridge.js", html)
        self.assertIn('name="gb_pron" content="hello_gb.mp3"', html)

    def test_picture_and_audio(self):
        r = self.client.get("/dict/picture/thumbnail/pic1.jpg")
        self.assertEqual((r.status_code, r.mimetype, r.data), (200, "image/jpeg", JPEG))
        r = self.client.get("/audio/gb_hwd_pron/hello_gb.mp3")
        self.assertEqual((r.status_code, r.mimetype, r.data), (200, "audio/mpeg", MP3))

    def test_not_found(self):
        r = self.client.get("/dict/fs/nope")
        self.assertEqual(r.status_code, 404)
        self.assertIn(b"Content Not Found", r.data)
        self.assertEqual(self.client.get("/audio/gb_hwd_pron/nope").status_code, 404)
        self.assertEqual(self.client.get("/audio/fs/hello.h0001").status_code, 404)  # not audio
        self.assertEqual(self.client.get("/dict/unknown/x").status_code, 404)

    def test_static_css_rewritten(self):
        r = self.client.get("/static/styles/entry.css")
        self.assertEqual(r.mimetype, "text/css")
        self.assertNotIn(b"static:///", r.data)
        self.assertIn(b'url("/static/images/external.png")', r.data)
        self.assertEqual(self.client.get("/static/scripts/jquery.js").status_code, 200)
        self.assertEqual(self.client.get("/static/images/speaker_am.png").mimetype, "image/png")

    def test_static_traversal_blocked(self):
        for url in ("/static/../incremental.py", "/static/styles/../../incremental.py",
                    "/static/..%2fincremental.py", "/static/..%2f..%2fcdb.css"):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_about_page(self):
        r = self.client.get("/about")
        html = r.get_data(as_text=True)
        self.assertIn("About LDOCE5 Viewer", html)
        self.assertNotIn("{% current_version %}", html)
        self.assertIn("Web Edition (Flask)", html)
        self.assertIn("Mohammad Kadkhodaei", html)
        self.assertIn("https://github.com/mohammadkad", html)
        self.assertNotIn("qrc:", html)
        self.assertNotIn("static:///", html)


class SearchTests(WebTestCase):
    def test_incremental(self):
        r = self.client.get("/api/search?q=hel")
        self.assertEqual(r.status_code, 200)
        items = r.get_json()["items"]
        self.assertEqual([i[2] for i in items], ["hello", "helmet", "help"])
        self.assertEqual(items[0][0], '<span class="h"><span class="n">hello</span> <span class="p">exclamation</span></span>')
        self.assertEqual(items[0][1], "/fs/hello.h0001")

    def test_incremental_empty_and_nomatch(self):
        self.assertEqual(self.client.get("/api/search?q=").get_json()["items"], [])
        self.assertEqual(self.client.get("/api/search?q=zzz").get_json()["items"], [])

    def test_fulltext_uses_original_searcher_api(self):
        r = self.client.get("/api/fulltext?q=hel*&types=hm")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["items"][0][1], "/fs/hello.h0001")
        collector, q1, q2, types, hl = self.fake.calls[-1]
        self.assertEqual((q1, q2, types), ("hel*", None, ("hm",)))
        self.assertEqual(collector[1], 10001)  # _FTS_HWDPHR_LIMIT + 1
        self.client.get("/api/fulltext?q=x&limit=none&filters=asfilter:233")
        collector, q1, q2, types, hl = self.fake.calls[-1]
        self.assertEqual((collector[1], q2, types), (None, "asfilter:233", ()))

    def test_suggest(self):
        self.assertEqual(self.client.get("/api/suggest?q=helo").get_json()["words"], ["hello", "help"])
        self.assertEqual(self.client.get("/api/suggest?q=two words").get_json()["words"], [])

    def test_lookup_redirect(self):
        r = self.client.get("/lookup?q=good+morning")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["Location"], "/?q=good+morning&go=1")

    def test_results_page_modes(self):
        r = self.client.get("/search?mode=examples&phrase=hello")
        html = r.get_data(as_text=True)
        self.assertIn('<a href="/dict/fs/hello.h0001">', html)
        self.assertIn("s_match", html)
        self.assertIn("/search?phrase=hello&amp;mode=headwords", html)  # mode nav links
        self.assertNotIn("sidebar", html)
        self.assertIn("/static/styles/search.css", html)
        r = self.client.get("/search?mode=headwords&phrase=hel*&sidebar=1")
        self.assertIn("ldoce-sidebar", r.get_data(as_text=True))
        self.assertIn("Hide extra information", r.get_data(as_text=True))
        collector, q1, q2, types, hl = self.fake.calls[-1]
        self.assertEqual((q1, types, hl, collector[1]), ("hel*", ("hm",), False, None))

    def test_results_page_unknown_mode(self):
        html = self.client.get("/search?mode=bogus").get_data(as_text=True)
        self.assertIn("Advanced Search", html)


class AdvancedTests(WebTestCase):
    def test_form_renders_tree(self):
        html = self.client.get("/advanced").get_data(as_text=True)
        self.assertIn('name="code" value="233"', html)
        self.assertIn("Most frequent spoken words", html)
        self.assertIn("Language of origin", html)

    def test_go_redirects_with_filter(self):
        r = self.client.get("/advanced/go?phrase=take&code=233&code=234&code=236")
        loc = r.headers["Location"]
        self.assertEqual(r.status_code, 302)
        self.assertIn("mode=headwords", loc)
        self.assertIn("phrase=take", loc)
        self.assertIn("sidebar=1", loc)
        self.assertIn("%28asfilter%3A233+OR+asfilter%3A234%29+AND+%28asfilter%3A236%29", loc)

    def test_make_filter(self):
        self.assertEqual(advsearch.make_filter([]), "")
        self.assertEqual(advsearch.make_filter(["bogus"]), "")
        self.assertEqual(
            advsearch.make_filter(["234", "233"]), "(asfilter:233 OR asfilter:234)"
        )


class HelperTests(unittest.TestCase):
    def test_rewrite_schemes(self):
        s = b'<a href="dict:///fs/a#b"><img src="static:///images/x.png"><a href="audio:///sfx/z"><a href="lookup:///?q=a+b">'
        out = rewrite_schemes(s)
        self.assertEqual(
            out,
            b'<a href="/dict/fs/a#b"><img src="/static/images/x.png"><a href="/audio/sfx/z"><a href="/lookup?q=a+b">',
        )

    def test_inject_bridge(self):
        self.assertIn(b'bridge.js"></script></head>', inject_bridge(b"<html><head></head><body/></html>"))
        self.assertTrue(inject_bridge(b"<h2>x</h2>").endswith(b"</script>"))

    def test_replace_htmltags(self):
        self.assertEqual(
            replace_htmltags("<a><c>x</c></a>"),
            '<span class="a"><span class="c">x</span></span>',
        )

    def test_scope_css(self):
        css = scope_css("body { color: red; }\n.p, .s { x: y }\n.c .o { z: 1 }", "#results")
        self.assertIn("#results {", css)
        self.assertIn("#results .p, #results .s {", css)
        self.assertIn("#results .c .o {", css)


class SetupTests(WebTestCase):
    def test_check_index_states(self):
        self.assertEqual(self.config.check_index(), (True, ""))
        self.config["versionIndexed"] = "2001.01.01"
        self.assertFalse(self.config.check_index()[0])
        self.config.pop("versionIndexed")
        self.config.remove_index_files()
        self.assertFalse(self.config.check_index()[0])

    def test_redirects_to_setup_until_ready(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.config.remove_index_files()
        r = self.client.get("/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].startswith("/setup"))
        r = self.client.get("/api/search?q=a")
        self.assertEqual(r.status_code, 503)
        self.assertTrue(r.get_json()["setup"])

    def test_index_api_requires_json(self):
        r = self.client.post("/api/index/start", data="path=/x")
        self.assertEqual(r.status_code, 415)
        r = self.client.post("/api/index/start", json={"path": "/nonexistent"})
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/index/check", json={"path": self.data_dir})
        self.assertTrue(r.get_json()["valid"])
        r = self.client.post("/api/index/check", json={"path": "/nonexistent"})
        self.assertFalse(r.get_json()["valid"])

    def test_use_existing(self):
        cfg2 = Config(index_dir=self.config.index_dir)
        app2 = create_app(config=cfg2)
        c2 = app2.test_client()
        self.assertEqual(c2.get("/").status_code, 302)
        r = c2.post("/api/index/use-existing", json={"path": self.data_dir})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(c2.get("/").status_code, 200)
        # persisted
        self.assertEqual(Config(index_dir=self.config.index_dir).data_dir, self.data_dir)

    def test_status_idle(self):
        self.assertEqual(self.client.get("/api/index/status").get_json()["state"], "idle")

    def test_index_page(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="q"', html)
        self.assertIn("/assets/app.js", html)


@unittest.skipUnless(importlib.util.find_spec("whoosh"), "Whoosh not installed")
class RealIndexingTests(unittest.TestCase):
    """End-to-end indexing needs a real LDOCE5 DVD; only check the job object."""

    def test_job_reports_failure_for_bad_source(self):
        from ldoce5viewer.webgui.indexer import IndexingJob

        tmp = tempfile.mkdtemp()
        try:
            cfg = Config(index_dir=os.path.join(tmp, "idx"))
            job = IndexingJob(cfg, os.path.join(tmp, "missing"))
            job.run()
            self.assertEqual(job.state, "failed")
            self.assertIn("Error occurred", "\n".join(job.status()["messages"]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
