#!/usr/bin/env python3
"""Build the digital garden: notes/*.md and notes/*.html -> garden/*.html, plus sitemap.xml.

No dependencies. Run from the repo root:  python3 tools/build_garden.py

The pages follow the home page: plain HTML, the browser's default serif, a
40rem column. The only decoration is the header painting on /garden, made by
tools/paint_garden.py (run that first if the painting files are missing).

Note format: a front-matter block between '---' lines (title, author,
published, source, planted, tended, stage, takeaway), then a small Markdown
subset: '## ' / '### ' headings, paragraphs, '- ' bullet lists, **bold**,
*italic*, `code`, [text](url) and [[other-note-slug]] links.

Concept format (notes/*.html): a front-matter block (title, tended, takeaway),
then a <style> block, then the HTML that goes below the title. A script with the
same name (notes/<slug>.js) is copied to garden/ and loaded at the end of the page.
Notes link to a concept in the same way: [[concept-slug]].

Seeds (things to read later) live in notes/_seeds.md, one per line:
    - [Title](link) · Author · Year · why (optional, may contain [[note-slug]])
A seed whose link equals a note's `source` is hidden: it has been planted.
"""
import datetime as dt
import html
import json
import pathlib
import re
import sys
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
NOTES = ROOT / "notes"
OUT = ROOT / "garden"
SITE = "https://www.maxim.bayern"
STAGES = {"seedling": "Seedling", "budding": "Budding", "evergreen": "Evergreen"}
PAPER = "#fdfcf8"  # the painting's paper colour, so its torn edge melts into the page

STYLE = f"""    <style>
        html {{
            background: {PAPER};
            font-size: clamp(1rem, 0.81rem + 0.33vw, 1.375rem);   /* grows on big screens, 16 px below 900 px */
        }}
        body {{
            max-width: 40rem;
            margin: 0 auto;
            padding: 2rem 1rem;
        }}
        a {{
            color: inherit;
            text-underline-offset: 2px;
        }}
        .meta {{
            color: #666;
        }}
        .original {{
            display: inline-block;
            padding: 0.3em 0;   /* a taller target for fingers */
            color: #2d6a2d;     /* the green of the garden link on the home page */
        }}
        li {{
            margin-bottom: 0.4em;
        }}
        code {{
            white-space: nowrap;
        }}
        .painting {{
            width: min(72rem, calc(100vw - 1rem));
            margin: 1.5rem 0 0.5rem 50%;
            transform: translateX(-50%);
        }}
        .painting .frame {{
            aspect-ratio: 3 / 1;
        }}
        @media (max-width: 40rem) {{
            .painting .frame {{
                aspect-ratio: 1000 / 606;
            }}
        }}
        .painting img {{
            display: block;
            width: 100%;
            height: auto;
        }}
        .painting figcaption {{
            text-align: right;
            font-size: 0.8rem;
            color: #888;
            padding: 0 1.5%;
        }}
    </style>"""

# The garden header shows one of these paintings at random on each visit (garden/painting.js).
# Files: tools/build_paintings.py. Without JavaScript the first one shows.
PAINTINGS = [
    dict(slug="monet", caption="Painted with code, after Claude Monet.",
         alt="A Bavarian lake in spring in the style of Claude Monet: snowy Alps, a village with an onion-dome church, "
             "a blossoming branch and a flowering meadow."),
    dict(slug="van-gogh", caption="Painted with code, after Vincent van Gogh.",
         alt="A Bavarian lake in spring in the style of Vincent van Gogh: a swirling sky over snowy Alps, a village with "
             "an onion-dome church and a blossoming branch."),
]
MOBILE = "(max-width: 40rem)"   # below this width the page shows the mobile crop (1000x606)


def site(url):
    """'https://www.example.com/a/b' -> 'example.com'"""
    return urllib.parse.urlparse(url).netloc.removeprefix("www.")


def picture_html(p):
    b = f"/garden/painting-{p['slug']}"
    return f"""<picture>
                <source media="{MOBILE}" type="image/avif" srcset="{b}-m1000.avif" width="1000" height="606">
                <source media="{MOBILE}" type="image/webp" srcset="{b}-m1000.webp" width="1000" height="606">
                <source type="image/avif" srcset="{b}-1200.avif 1200w, {b}-2400.avif 2400w" sizes="min(calc(72 * clamp(16px, 12.96px + 0.33vw, 22px)), 100vw)">
                <source type="image/webp" srcset="{b}-1200.webp 1200w, {b}-2400.webp 2400w" sizes="min(calc(72 * clamp(16px, 12.96px + 0.33vw, 22px)), 100vw)">
                <img src="{b}-1200.jpg" width="2400" height="800" alt="{html.escape(p['alt'])}">
            </picture>"""


PAINTING = f"""    <figure class="painting" id="painting">
        <div class="frame"><noscript>
            {picture_html(PAINTINGS[0])}
        </noscript></div>
        <figcaption>{html.escape(PAINTINGS[0]['caption'])}</figcaption>
    </figure>
    <script src="/garden/painting.js"></script>
"""

PAINTING_JS = """// Show one of the garden paintings at random (generated by tools/build_garden.py).
// ?painting=<slug> picks one on purpose. Without JavaScript, the <noscript> picture shows.
(function () {
    var paintings = %s;
    var mobile = %s;
    var wanted = new URLSearchParams(location.search).get("painting");
    var p = paintings.filter(function (x) { return x.slug === wanted; })[0] ||
            paintings[Math.floor(Math.random() * paintings.length)];
    var fig = document.getElementById("painting");
    var base = "/garden/painting-" + p.slug;
    var pic = document.createElement("picture");
    function source(media, type, srcset, sizes, w, h) {
        var s = document.createElement("source");
        if (media) { s.media = media; }
        s.type = type;
        s.srcset = srcset;
        if (sizes) { s.sizes = sizes; }
        if (w) { s.width = w; s.height = h; }
        pic.appendChild(s);
    }
    source(mobile, "image/avif", base + "-m1000.avif", "", 1000, 606);
    source(mobile, "image/webp", base + "-m1000.webp", "", 1000, 606);
    source("", "image/avif", base + "-1200.avif 1200w, " + base + "-2400.avif 2400w", "min(calc(72 * clamp(16px, 12.96px + 0.33vw, 22px)), 100vw)");
    source("", "image/webp", base + "-1200.webp 1200w, " + base + "-2400.webp 2400w", "min(calc(72 * clamp(16px, 12.96px + 0.33vw, 22px)), 100vw)");
    var img = document.createElement("img");
    img.width = 2400;
    img.height = 800;
    img.alt = p.alt;
    img.setAttribute("fetchpriority", "high");
    pic.appendChild(img);
    fig.querySelector(".frame").appendChild(pic);
    img.src = base + "-1200.jpg";   // last, so the browser chooses among the sources first
    fig.querySelector("figcaption").textContent = p.caption;
})();
"""


def head(title, description, path, og_type="website", style=""):
    t, d = html.escape(title), html.escape(description)
    return f"""<!doctype html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
    <title>{t}</title>
    <meta name="description" content="{d}"/>
    <link rel="canonical" href="{SITE}{path}"/>
    <link rel="icon" type="image/png" href="/favicon.png"/>
    <link rel="apple-touch-icon" href="/apple-touch-icon.png"/>
    <meta property="og:type" content="{og_type}"/>
    <meta property="og:url" content="{SITE}{path}"/>
    <meta property="og:title" content="{t}"/>
    <meta property="og:description" content="{d}"/>
    <meta property="og:image" content="{SITE}/og.png"/>
    <meta name="twitter:card" content="summary_large_image"/>
    <script defer src="/_vercel/insights/script.js"></script>
{STYLE}{style}
</head>
<body>
<main>
"""


FOOT = """</main>
</body>
</html>
"""


def parse(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        sys.exit(f"{path.name}: missing front matter")
    meta = {}
    for line in m.group(1).splitlines():
        if line.strip():
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
    meta["concept"] = path.suffix == ".html"
    needed = ("title", "tended", "takeaway") if meta["concept"] else (
        "title", "author", "published", "source", "planted", "tended", "stage", "takeaway")
    for key in needed:
        if key not in meta:
            sys.exit(f"{path.name}: front matter needs '{key}'")
    if not meta["concept"] and meta["stage"] not in STAGES:
        sys.exit(f"{path.name}: stage must be one of {', '.join(STAGES)}")
    meta["slug"] = path.stem
    meta["body"] = text[m.end():]
    return meta


def concept_page(n):
    """A hand-made page. The generator adds only the head, the back link, the title and the script."""
    m = re.match(r"\s*(<style>.*?</style>)\n", n["body"], re.S)
    if not m:
        sys.exit(f"{n['slug']}.html: a <style> block must follow the front matter")
    page = head(f'{n["title"]} · Digital garden · Maxim Akishin', n["takeaway"], f"/garden/{n['slug']}", "article",
                "\n" + m.group(1))
    page += f'    <p><a href="/garden">← Digital garden</a></p>\n    <h1>{html.escape(n["title"])}</h1>\n'
    page += n["body"][m.end():]
    script = NOTES / f"{n['slug']}.js"
    if script.exists():
        (OUT / script.name).write_text(script.read_text(encoding="utf-8"), encoding="utf-8")
        page += f'    <script src="/garden/{script.name}"></script>\n'
    return page


def parse_seeds(path):
    seeds = []
    if not path.exists():
        return seeds
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line.startswith("- "):
            continue
        m = re.match(r"- \[([^\]]+)\]\((\S+)\)(.*)$", line)
        if not m:
            sys.exit(f"{path.name}: cannot read this line: {line}")
        title, url, rest = m.groups()
        parts = [x.strip() for x in rest.split("·") if x.strip()]
        parts += [""] * (3 - len(parts))
        seeds.append(dict(title=title, url=url, author=parts[0], year=parts[1], why=" · ".join(parts[2:]).strip(" ·")))
    return seeds


def inline(text, notes):
    codes = []

    def keep_code(m):
        codes.append(f"<code>{m.group(1)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    s = html.escape(text, quote=False)
    s = re.sub(r"`([^`]+)`", keep_code, s)

    def wiki(m):
        slug = m.group(1)
        if slug in notes:
            return f'<a href="/garden/{slug}">{html.escape(notes[slug]["title"])}</a>'
        return f"{slug} (not planted yet)"

    s = re.sub(r"\[\[([a-z0-9-]+)\]\]", wiki, s)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<em>\1</em>", s)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], s)


def render(body, notes):
    out, para, items = [], [], []

    def flush():
        if para:
            out.append(f"    <p>{inline(' '.join(para), notes)}</p>")
            para.clear()
        if items:
            out.append("    <ul>")
            out.extend(f"        <li>{inline(i, notes)}</li>" for i in items)
            out.append("    </ul>")
            items.clear()

    for raw in body.splitlines():
        line = raw.rstrip()
        if not line.strip():
            flush()
        elif line.startswith("### "):
            flush()
            out.append(f"    <h3>{inline(line[4:], notes)}</h3>")
        elif line.startswith("## "):
            flush()
            out.append(f"    <h2>{inline(line[3:], notes)}</h2>")
        elif line.startswith("- "):
            if para:
                flush()
            items.append(line[2:])
        elif items and raw.startswith("  "):
            items[-1] += " " + line.strip()
        else:
            if items:
                flush()
            para.append(line.strip())
    flush()
    return "\n".join(out) + "\n"


def day(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%b %Y}"


def month(iso):
    return f"{dt.date.fromisoformat(iso):%b %Y}"


def main():
    missing = [p["slug"] for p in PAINTINGS if not (OUT / f"painting-{p['slug']}-1200.jpg").exists()]
    if missing:
        sys.exit(f"paintings missing ({', '.join(missing)}): run python3 tools/build_paintings.py first")
    (OUT / "painting.js").write_text(PAINTING_JS % (json.dumps(PAINTINGS, indent=4).replace("\n", "\n    "),
                                                    json.dumps(MOBILE)), encoding="utf-8")
    notes = {}
    for p in sorted([*NOTES.glob("*.md"), *NOTES.glob("*.html")]):
        if p.name.startswith("_"):
            continue
        n = parse(p)
        if n["slug"] in notes:
            sys.exit(f"{p.name}: there are two notes with this name")
        notes[n["slug"]] = n

    backlinks = {slug: [] for slug in notes}
    for n in notes.values():
        for target in set(re.findall(r"\[\[([a-z0-9-]+)\]\]", n["body"])):
            if target in backlinks and target != n["slug"]:
                backlinks[target].append(n["slug"])

    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.html"):
        old.unlink()

    for slug, n in notes.items():
        if n["concept"]:
            (OUT / f"{slug}.html").write_text(concept_page(n) + FOOT, encoding="utf-8")
            continue
        page = head(f'{n["title"]} · Digital garden · Maxim Akishin', n["takeaway"], f"/garden/{slug}", "article")
        page += '    <p><a href="/garden">← Digital garden</a></p>\n\n'
        page += f'    <h1>{html.escape(n["title"])}</h1>\n\n'
        page += (
            f'    <p class="meta">{html.escape(n["author"])} · {month(n["published"])}<br>\n'
            f'        {STAGES[n["stage"]]} · Planted {day(n["planted"])} · Last tended {day(n["tended"])}</p>\n\n'
            f'    <p><a class="original" href="{html.escape(n["source"])}">Read the original on {html.escape(site(n["source"]))} →</a></p>\n\n'
        )
        page += render(n["body"], notes)
        if backlinks[slug]:
            page += "\n    <h2>Linked from</h2>\n    <ul>\n"
            for b in sorted(backlinks[slug]):
                page += f'        <li><a href="/garden/{b}">{html.escape(notes[b]["title"])}</a></li>\n'
            page += "    </ul>\n"
        (OUT / f"{slug}.html").write_text(page + FOOT, encoding="utf-8")

    order = sorted(notes.values(), key=lambda n: (n["tended"], n["title"]), reverse=True)
    page = head("Digital garden · Maxim Akishin", "My notes on things I read.", "/garden")
    page += '    <p><a href="/">← Maxim Akishin</a></p>\n\n'
    page += PAINTING + "\n"
    page += "    <h1>Digital garden</h1>\n\n"
    page += "    <p>My notes on things I read.</p>\n\n"
    for n in order:
        about = "Concept" if n["concept"] else (
            f'{html.escape(n["author"])} · {dt.date.fromisoformat(n["published"]).year} · {STAGES[n["stage"]]}')
        page += (
            f'    <p>\n        <strong><a href="/garden/{n["slug"]}">{html.escape(n["title"])}</a></strong><br>\n'
            f'        {about}<br>\n'
            f'        {inline(n["takeaway"], notes)}\n    </p>\n\n'
        )
    planted = {n.get("source") for n in notes.values()}
    seeds = [sd for sd in parse_seeds(NOTES / "_seeds.md") if sd["url"] not in planted]
    if seeds:
        page += "    <h2>Seeds</h2>\n\n"
        page += '    <p class="meta">Things I want to read but have not yet.</p>\n\n'
        page += "    <ul>\n"
        for sd in seeds:
            meta = ", ".join(html.escape(x) for x in (sd["author"], sd["year"]) if x)
            why = f' · {inline(sd["why"], notes)}' if sd["why"] else ""
            page += (f'        <li><a href="{html.escape(sd["url"])}">{html.escape(sd["title"])}</a><br>\n'
                     f'            <span class="meta">{meta}{why}</span></li>\n')
        page += "    </ul>\n"
    (OUT / "index.html").write_text(page + FOOT, encoding="utf-8")

    newest = max([n["tended"] for n in notes.values()], default=dt.date.today().isoformat())
    urls = [("/", None), ("/garden", newest)] + [(f"/garden/{s}", n["tended"]) for s, n in notes.items()]
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, lastmod in urls:
        sm.append(f"    <url>\n        <loc>{SITE}{path}</loc>")
        if lastmod:
            sm.append(f"        <lastmod>{lastmod}</lastmod>")
        sm.append("    </url>")
    sm.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(sm) + "\n", encoding="utf-8")

    print(f"built {len(notes)} note(s) and {len(seeds)} seed(s) -> garden/, sitemap.xml updated")


if __name__ == "__main__":
    main()
