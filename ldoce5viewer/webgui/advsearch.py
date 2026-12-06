"""Advanced search pages (port of ``qtgui/advanced.py``).

``MODE_DICT`` and the two item renderers are the same as in the original;
what changed is the glue: ``QUrlQuery`` -> ``urllib``, the custom
``dict:``/``search:``/``static:`` URL schemes -> plain HTTP paths, and the
``QDialog`` check-box tree -> an HTML form (``templates/advanced.html``).
"""

from html import escape
from operator import itemgetter
from urllib.parse import urlencode

from ..ldoce5 import advtree
from ..utils.text import MATCH_CLOSE_TAG, MATCH_OPEN_TAG

ADV_HEADER = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<link rel="stylesheet" href="/static/styles/search.css">
<script src="/static/scripts/jquery.js"></script>
<script src="/static/scripts/search.js"></script>
<script src="/assets/bridge.js"></script>
</head>
<body>"""


def _render_header(title, mode, phrase, filters):
    r = []
    r.append(ADV_HEADER)
    r.append("<h1>{0}</h1>".format(escape(title)))
    r.append('<ul class="nav">\n')

    modes = [(name, spec) for (name, spec) in MODE_DICT.items()]
    modes.sort(key=itemgetter(0))

    for (name, spec) in modes:
        q = []
        if phrase:
            q.append(("phrase", phrase))
        if filters:
            q.append(("filters", filters))
        q.append(("mode", name))
        href = "/search?" + urlencode(q)
        if name != mode:
            r.append(
                '<li><a href="{href}">{title}</a></li>\n'.format(
                    href=escape(href), title=spec["title"]
                )
            )
        else:
            r.append(
                '<li><span class="sel">{title}<span></li>\n'.format(title=spec["title"])
            )

    r.append("</ul>\n")
    return "".join(r)


def _render_footer():
    # (the original returns "</head></body>", which is malformed)
    return "</body></html>"


def _replace_tags(s):
    s = MATCH_OPEN_TAG.sub(r'<span class="label_\1">', s)
    return MATCH_CLOSE_TAG.sub("</span>", s)


def _render_defexa(items, mode):
    r = []

    if not items:
        r.append('<p class="no">No Items Found</p>\n')
    else:
        r.append('<ul class="result r_{0}">\n'.format(mode))
        for item in items:
            (label, path, sortkey, prio, text) = item
            r.append(
                "<li>"
                '<a href="/dict{path}">'
                '<span class="entry">{label}</span>'
                ' <span class="text">{text}</span>'
                "</a>"
                "</li>\n".format(
                    label=_replace_tags(label),
                    path=path,
                    text=text,
                )
            )
        r.append("</ul>\n")

    return "".join(r)


def _render_hwdphr(items, mode):
    r = []
    if not items:
        r.append('<p class="no">No Items Found</p>\n')
    else:
        r.append('<ul class="excmd">\n')
        if mode in ("headwords", "phrasalverbs"):
            r.append(
                """<li><a href="javascript:void(0)" onclick="$('.label_p').hide();"""
                """$('.label_s').hide(); $(this).hide();">"""
                """Hide extra information</a></li>"""
            )
        r.append("</ul>\n")

        r.append('<ul class="result r_{0}">\n'.format(mode))
        for item in items:
            (label, path, sortkey, prio, text) = item
            r.append(
                '<li><a href="/dict{path}">{label}</a></li>\n'.format(
                    label=_replace_tags(label), path=path
                )
            )
        r.append("</ul>\n")

    return "".join(r)


def search_and_render(args, fulltext_hp, fulltext_de, sidebar=False):
    """*args* is a mapping with optional ``mode``, ``phrase``, ``filters``."""
    mode = args.get("mode", None)
    phrase = args.get("phrase", None)
    filters = args.get("filters", None)

    r = []
    if mode in MODE_DICT:
        spec = MODE_DICT[mode]
        searcher = fulltext_hp if (spec["searcher"] == "hp") else fulltext_de
        collector = searcher.make_collector(spec["limit"])
        res = searcher.search(
            collector,
            query_str1=phrase,
            query_str2=filters,
            itemtypes=spec["itemtypes"],
            highlight=spec["highlight"],
        )
        r.append(_render_header(spec["title"], mode, phrase, filters))
        r.append(spec["renderer"](res, mode))
        r.append(_render_footer())
    else:
        r.append(_render_header("Advanced Search", mode, phrase, filters))
        r.append(_render_footer())

    return "".join(r)


MODE_DICT = {
    "headwords": dict(
        title="Headwords",
        itemtypes=("hm",),
        searcher="hp",
        wildcard=True,
        limit=None,
        highlight=False,
        renderer=_render_hwdphr,
        prio=1,
    ),
    "phrasalverbs": dict(
        title="Phrasal Verbs",
        itemtypes=("hp",),
        searcher="hp",
        wildcard=False,
        limit=None,
        highlight=False,
        renderer=_render_hwdphr,
        prio=2,
    ),
    "phrases": dict(
        title="Phrases",
        itemtypes=("pl",),
        searcher="hp",
        wildcard=False,
        limit=3000,
        highlight=False,
        renderer=_render_hwdphr,
        prio=3,
    ),
    "collocations": dict(
        title="Collocations",
        itemtypes=("p",),
        searcher="hp",
        wildcard=False,
        limit=3000,
        highlight=False,
        renderer=_render_hwdphr,
        prio=4,
    ),
    "examples": dict(
        title="Examples",
        itemtypes=("e",),
        searcher="de",
        wildcard=False,
        limit=3000,
        highlight=True,
        renderer=_render_defexa,
        prio=5,
    ),
    "definitions": dict(
        title="Definitions",
        itemtypes=("d",),
        searcher="de",
        wildcard=False,
        limit=3000,
        highlight=True,
        renderer=_render_defexa,
        prio=6,
    ),
}


# ---------------------------------------------------------------------------
# Criteria tree (the check-box tree of the original AdvancedSearchDialog)
# ---------------------------------------------------------------------------


def load_tree():
    return advtree.load()


def _codes_by_group():
    """Map every criteria code to the index of its top-level group."""
    mapping = {}

    def scan(node, idx):
        if "code" in node:
            mapping[node["code"]] = idx
        for child in node.get("children", ()):
            scan(child, idx)

    for idx, top in enumerate(advtree.load()):
        scan(top, idx)
    return mapping


_GROUP_OF_CODE = _codes_by_group()


def make_filter(codes):
    """Port of ``AdvancedSearchDialog._make_filter``.

    Checked codes inside one top-level group are OR-ed; the groups are AND-ed.
    (Codes are sorted so the generated query is deterministic.)
    """
    groups = {}
    for code in codes:
        idx = _GROUP_OF_CODE.get(code)
        if idx is None:
            continue
        groups.setdefault(idx, set()).add("asfilter:" + code)

    andlist = []
    for idx in sorted(groups):
        andlist.append("(" + " OR ".join(sorted(groups[idx])) + ")")
    return " AND ".join(andlist)
