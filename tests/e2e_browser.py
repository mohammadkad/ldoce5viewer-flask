"""Optional end-to-end browser test (needs `pip install playwright` + Chromium).

Starts the Flask app on a fake dictionary (see test_webgui.py) and drives the
real UI.  Run:  python tests/e2e_browser.py
"""

import os
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from werkzeug.serving import make_server  # noqa: E402

from ldoce5viewer.webgui import create_app  # noqa: E402
from ldoce5viewer.webgui.config import Config  # noqa: E402
from test_webgui import FakeSearcher, build_fake_data, build_indexes  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402


def check(cond, msg):
    print(("PASS  " if cond else "FAIL  ") + msg)
    if not cond:
        check.failed += 1


check.failed = 0


def main():
    tmp = tempfile.mkdtemp()
    data_dir, _ = build_fake_data(tmp)
    cfg = Config(index_dir=os.path.join(tmp, "idx"), data_dir=data_dir)
    build_indexes(cfg)
    app = create_app(config=cfg)
    svc = app.config["LDOCE_SERVICES"]
    svc._hp = svc._de = FakeSearcher()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % port

    errors, requests = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 750})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append(r.url))

        page.goto(base + "/")
        frame = lambda: page.frame(name="content")  # noqa: E731

        # 1. instant search: incremental + (stub) full-text merged, de-duplicated
        page.fill("#q", "hel")
        page.wait_for_selector("#results li")
        page.wait_for_function("document.querySelectorAll('#results li').length === 3")
        texts = page.eval_on_selector_all("#results li", "els => els.map(e => e.textContent.trim())")
        check(texts == ["hello exclamation", "helmet", "help"], "list shows merged results: %r" % texts)
        check(page.locator("#results li .h .n").first.inner_text() == "hello", "label markup rendered as spans")

        # 2. ArrowDown in the box selects the prefix match and loads it
        page.press("#q", "ArrowDown")
        page.wait_for_function("document.querySelector('#results li.sel')")
        check(page.inner_text("#results li.sel").startswith("hello"), "ArrowDown selects first prefix match")
        page.wait_for_function("document.getElementById('content').contentWindow.location.pathname === '/dict/fs/hello.h0001'")
        page.wait_for_function("document.getElementById('content').contentDocument.body && document.getElementById('content').contentDocument.body.innerText.includes('used as a greeting')")
        check(True, "entry loaded in the iframe")
        check("hello" in page.title().lower(), "window title follows entry: %r" % page.title())

        # 3. entry styled via rewritten static URLs
        color = frame().evaluate("getComputedStyle(document.body).fontFamily")
        check(bool(color), "entry stylesheet applied (font-family=%r)" % color[:30])
        imgs_ok = frame().evaluate("Array.from(document.querySelectorAll('img[src*=speaker]')).every(i => i.complete && i.naturalWidth > 0)")
        check(imgs_ok, "speaker icons load through /static")

        # 4. audio link plays through /audio/ without navigating
        before = len(requests)
        frame().click("a.audio[title=British]")
        page.wait_for_timeout(500)
        check(any("/audio/gb_hwd_pron/hello_gb.mp3" in u for u in requests[before:]), "audio link requests the MP3")
        check(frame().evaluate("location.pathname") == "/dict/fs/hello.h0001", "audio click does not navigate away")

        # 5. lookup link in the entry drives the main search box
        frame().click("a.nondv")
        page.wait_for_function("document.getElementById('q').value === 'good morning'")
        check(True, "lookup link fills the search box")

        # 6. Examples / Definitions buttons
        page.fill("#q", "hello")
        page.click("#btn-examples")
        page.wait_for_function("document.getElementById('content').contentWindow.location.pathname === '/search'")
        page.wait_for_function("document.getElementById('content').contentDocument.querySelector('ul.result')")
        check("greeting" in frame().inner_text("ul.result"), "examples page rendered in the iframe")
        check(frame().inner_text("h1").lower() == "examples", "examples title")

        # result links inside the iframe open entries inside the iframe
        frame().click("ul.result a")
        page.wait_for_function("document.getElementById('content').contentWindow.location.pathname === '/dict/fs/hello.h0001'")
        check(True, "search-result link opens the entry")

        # 7. Back button
        page.click("#btn-back")
        page.wait_for_function("document.getElementById('content').contentWindow.location.pathname === '/search'")
        check(True, "back button navigates the iframe history")

        # 8. Advanced search -> sidebar mirrors the headword search
        page.click("#btn-advanced")
        page.wait_for_function("document.getElementById('content').contentWindow.location.pathname === '/advanced'")
        frame().fill("#phrase", "take")
        frame().click("summary:has-text('Most frequent spoken words')")   # expand the group
        frame().check("input[value='233']")
        frame().click("#go")
        page.wait_for_function("document.getElementById('content').contentWindow.location.pathname === '/search'")
        page.wait_for_function("document.getElementById('q').value === 'take'")
        page.wait_for_function("document.querySelectorAll('#results li').length === 1")
        check(True, "advanced search updates the box and the sidebar list")
        last = svc._hp.calls[-1]
        check(last[2] == "(asfilter:233)" and last[3] == ("hm",), "full-text query got the filter: %r" % (last[1:4],))

        # 9. zoom persisted + applied
        page.click("#zoom-in")
        z = page.evaluate("localStorage.getItem('ldoce.zoom')")
        check(z == "1.10", "zoom stored (%s)" % z)
        check(frame().evaluate("document.documentElement.style.zoom") == "1.1", "zoom applied to iframe")

        # 10. typing outside the box starts a new search
        page.click("#results li")  # focus leaves the input
        page.keyboard.press("w")
        page.wait_for_function("document.getElementById('q').value === 'w'")
        check(page.evaluate("document.activeElement.id") == "q", "typing outside focuses the search box")

        # 11. /lookup redirect selects and opens the first hit automatically
        page.goto(base + "/lookup?q=hello")
        page.wait_for_function("document.getElementById('content').contentWindow.location.pathname === '/dict/fs/hello.h0001'")
        check(page.input_value("#q") == "hello", "lookup URL opens first match")
        check("go=1" in page.url, "lookup redirected to main page")

        # 12. spell suggestions when nothing matches
        page.goto(base + "/")
        page.fill("#q", "zzzq")
        page.wait_for_selector("#suggest:not([hidden])")
        check("Did you mean" in page.inner_text("#suggest") and "hello" in page.inner_text("#suggest"),
              "spell suggestions shown when nothing matches")
        page.click("#suggest a[data-word=hello]")
        page.wait_for_function("document.getElementById('content').contentWindow.location.pathname === '/dict/fs/hello.h0001'")
        check(page.input_value("#q") == "hello", "clicking a suggestion searches and opens it")

        # 13. setup page validation UI
        page.goto(base + "/setup")
        page.fill("#path", "/definitely/not/here")
        page.wait_for_function("document.getElementById('path-state').textContent.includes('not the LDOCE5')")
        check(page.is_disabled("#start"), "setup: start disabled for a bad path")
        page.fill("#path", data_dir)
        page.wait_for_function("!document.getElementById('start').disabled")
        check(True, "setup: start enabled for a valid ldoce5.data folder")

        browser.close()

    server.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)
    real_errors = [e for e in errors if "favicon" not in e]
    check(not real_errors, "no console/page errors %r" % real_errors[:3])
    print("\n%d failure(s)" % check.failed)
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
