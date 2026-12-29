#!/usr/bin/env python3
"""Build and check the generated parts of the site from posts.json, the register of every post.

    uv run --no-project --with markdown==3.11.5 python tools/site.py build
        writes index.html, feed.xml, each post's appendix pages and the pages of retired addresses
    uv run --no-project --with markdown==3.11.5 python tools/site.py check
        exits 1 and lists every problem; CI runs it before a deploy

A post is a folder named by its slug, holding index.html and agent-copy.txt, both written by the /site build from the
same posts.json entry. A post's "appendices" are markdown files in its folder, rendered here to .html beside them.
"retired" lists addresses that other sites still link to; each gets a short page saying what happened to it.
Never edit a generated file by hand.
"""
import datetime
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("Essay", "Explainer", "Report")
# Never served; push_pages.sh leaves out the same two.
NOT_SERVED = {".git", ".github", "tools"}
# Paths and item names from the owner's machine. The /site build refuses more, by name.
PRIVATE = re.compile(r"(?<!\w)/(?:Users|home)/\w+|~/\.hermes/data|~/(?:work|source)/|@session:"
                     r"|\b(?:specs|bugs|reviews)/\d{3}-[\w-]+|\b(?:[Ss]pec|[Bb]ug|[Rr]eview) \d{3}\b|\blocal-[0-9a-f]{16,}"
                     r"|\b(?:[Ss]pecs|[Bb]ugs|[Rr]eviews) 0\d\d\b|(?<![\w,./-])0\d\d-[a-z]\w*-[\w-]+")
e = html.escape


def long_date(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B %Y')}"


def register_problems(M):
    out = []
    if not isinstance(M, dict) or not isinstance(M.get("site"), dict) or not isinstance(M.get("posts"), list) or not M["posts"]:
        return ["posts.json needs a site block and a list of posts"]
    blank = lambda d, k: not isinstance(d.get(k), str) or not d[k].strip()
    out += [f"posts.json: site lacks {k}" for k in ("title", "url", "description") if blank(M["site"], k)]
    if not all(isinstance(p, dict) for p in M["posts"]):
        return out + ["posts.json: every post must be an object"]
    retired = M.get("retired") or []
    if not isinstance(retired, list) or not all(isinstance(r, dict) for r in retired):
        return out + ["posts.json: retired must be a list of addresses, each with slug, title and text"]
    out += [f"posts.json: retired {r.get('slug')!r} lacks {k}" for r in retired for k in ("slug", "title", "text") if blank(r, k)]
    out += [f"posts.json: retired {r.get('slug')!r}: link must be text" for r in retired if r.get("link") and blank(r, "link")]
    out += [f"posts.json: slug {p['slug']!r} must be text" for p in M["posts"] + retired if p.get("slug") and not isinstance(p["slug"], str)]
    slugs = [str(p.get("slug")) for p in M["posts"]]
    for slug in slugs + [str(r.get("slug")) for r in retired]:
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            out.append(f"posts.json: slug {slug!r} must be lowercase words joined by hyphens")
        if re.match(r"pr-\d", slug) or slug in NOT_SERVED:
            out.append(f"posts.json: slug {slug!r} is kept for previews or the site's own files")
    out += [f"posts.json: slug {s!r} is used twice" for s in sorted({s for s in slugs if slugs.count(s) > 1})]
    gone = [r.get("slug") for r in retired]
    out += [f"posts.json: {s!r} is retired twice, or retired and still a post" for s in gone if s in slugs or gone.count(s) > 1]
    for p, slug in zip(M["posts"], slugs):
        out += [f"posts.json: {slug} lacks {k}" for k in ("title", "summary", "kind", "published") if blank(p, k)]
        out += [f"posts.json: {slug}: {k} must be text" for k in ("updated", "status_note", "replaced_by") if p.get(k) and blank(p, k)]
        if p.get("kind") and p["kind"] not in KINDS:
            out.append(f"posts.json: {slug} has kind {p['kind']!r}; use one of {', '.join(KINDS)}")
        for k in ("published", "updated"):
            try:
                if p.get(k) and not (re.fullmatch(r"\d{4}-\d\d-\d\d", str(p[k])) and long_date(str(p[k]))):
                    raise ValueError
            except ValueError:
                out.append(f"posts.json: {slug}: {k} {p[k]!r} is not a YYYY-MM-DD date")
        if p.get("replaced_by") and p["replaced_by"] not in set(slugs) - {slug}:
            out.append(f"posts.json: {slug}: replaced_by {p['replaced_by']!r} is not another post")
        for name in p.get("appendices") or []:
            f = ROOT / slug / f"{name}.md"
            if name == "index" or not f.is_file() or not re.match(r"# \S", f.read_text()):
                out.append(f"posts.json: {slug}: appendix {name!r} needs {slug}/{name}.md, opening with a # heading")
    return out


def status(p, titles, up=""):
    """The status note of a post, as the home page and the post itself show it."""
    note = e(p.get("status_note") or "", quote=False)
    if p.get("replaced_by"):
        r = p["replaced_by"]
        note = f'{note} See <a href="{up}{r}/">{e(titles[r], quote=False)}</a>.'.strip()
    return note


def page(title, description, nav, body, up=""):
    css = (ROOT / "tools" / "site.css").read_text()
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<link rel="alternate" type="application/atom+xml" href="{up}feed.xml">
<style>
{css}</style></head><body>
{nav}
{body}
</body></html>
"""


def newest_first(M):
    return sorted(M["posts"], key=lambda p: p["published"], reverse=True)


def home(M):
    site, titles, rows = M["site"], {p["slug"]: p["title"] for p in M["posts"]}, []
    for p in newest_first(M):
        note = status(p, titles)
        updated = f"<span>Updated {long_date(p['updated'])}</span>" if p.get("updated") else ""
        rows.append(f'<li><div class="meta"><span class="kind">{p["kind"]}</span>'
                    f'<time datetime="{p["published"]}">{long_date(p["published"])}</time>{updated}</div>'
                    f'<div><h2><a href="{p["slug"]}/">{e(p["title"], quote=False)}</a></h2><p>{e(p["summary"], quote=False)}</p>'
                    + (f'<p class="note">{note}</p>' if note else "") + "</div></li>")
    nav = ('<nav class="top home"><div class="in"><b></b><a href="feed.xml">Feed</a>'
           '<a href="https://github.com/yoniebans">GitHub</a></div></nav>')
    body = (f'<main class="home"><header class="intro"><h1>{e(site["title"])}</h1><p class="lede">{e(site["description"])}</p>'
            '</header>\n<ul class="posts">\n' + "\n".join(rows) + "\n</ul></main>")
    return page(site["title"], site["description"], nav, body)


def feed(M):
    site, url = M["site"], M["site"]["url"].rstrip("/")
    last = max(p.get("updated") or p["published"] for p in M["posts"])
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom">',
           f"<title>{e(site['title'])}</title>", f"<subtitle>{e(site['description'])}</subtitle>", f"<id>{url}/</id>",
           f'<link href="{url}/"/>', f'<link rel="self" href="{url}/feed.xml"/>', f"<updated>{last}T00:00:00Z</updated>",
           f"<author><name>{e(site['title'])}</name></author>"]
    for p in newest_first(M):
        link = f"{url}/{p['slug']}/"
        out.append(f"<entry><title>{e(p['title'])}</title><id>{link}</id><link href=\"{link}\"/>"
                   f"<published>{p['published']}T00:00:00Z</published>"
                   f"<updated>{p.get('updated') or p['published']}T00:00:00Z</updated>"
                   f"<summary>{e(p['summary'])}</summary></entry>")
    return "\n".join(out + ["</feed>", ""])


def appendix(p, name):
    import markdown
    text = (ROOT / p["slug"] / f"{name}.md").read_text()
    # python-markdown reads a fence only at the start of a line, so move out the ones indented under a list item.
    text = re.sub(r"^( +)```.*?^\1```$", lambda m: re.sub(f"(?m)^{m[1]}", "", m[0]), text, flags=re.M | re.S)
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "toc", "sane_lists"])
    body = body.replace("<table>", '<div class="scroll"><table>').replace("</table>", "</table></div>")
    nav = (f'<nav class="top"><div class="in"><a class="home" href="../">All posts</a><b></b>'
           f'<a href="./">{e(p["title"], quote=False)}</a><a href="{name}.md">agent copy ({name}.md)</a></div></nav>')
    return page(re.match(r"# (.+)", text)[1], f"Appendix to: {p['title']}", nav, f'<main class="appendix">\n{body}\n</main>', "../")


def retired_page(r):
    nav = '<nav class="top"><div class="in"><a class="home" href="../">All posts</a><b></b></div></nav>'
    text = e(r["text"], quote=False)
    if r.get("link"):
        text += f' <a href="{e(r["link"])}">{e(r["link"], quote=False)}</a>'
    return page(r["title"], r["text"], nav, f'<main class="appendix">\n<h1>{e(r["title"], quote=False)}</h1>\n<p>{text}</p>\n</main>', "../")


def generated(M):
    out = {"index.html": home(M), "feed.xml": feed(M)}
    out.update({f"{r['slug']}/index.html": retired_page(r) for r in M.get("retired") or []})
    for p in M["posts"]:
        for name in p.get("appendices") or []:
            out[f"{p['slug']}/{name}.html"] = appendix(p, name)
    return out


class Refs(HTMLParser):
    """Links, ids and loaded resources of a page; script and style text is left out."""

    def __init__(self):
        super().__init__()
        self.links, self.ids, self.loads, self.css, self.linked = [], set(), [], "", 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        self.css += (a.get("style") or "") + ";"
        self.loads += re.findall(r"(?:https?:)?//[^\s,]+", re.sub(r"data:\S+", "", a.get("srcset") or "")) + [a.get("poster") or "data:"]
        self.linked += tag == "script" and "src" in a or tag == "link" and "stylesheet" in (a.get("rel") or "").lower().split()
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "link" and a.get("href"):
            loads = {"stylesheet", "preconnect", "preload", "icon", "modulepreload"} & set((a.get("rel") or "").lower().split())
            (self.loads if loads else self.links).append(a["href"])
        elif tag in ("script", "img", "iframe", "source", "video", "audio", "embed") and a.get("src"):
            self.loads.append(a["src"])
        elif tag in ("object", "image") and (a.get("data") or a.get("href") or a.get("xlink:href")):
            self.loads.append(a.get("data") or a.get("href") or a["xlink:href"])


def refs(path):
    r = Refs()
    r.feed(path.read_text())
    return r


def link_problems(path, site_url):
    out, r, rel = [], refs(path), path.relative_to(ROOT)
    for kind, ref in [("link", x) for x in r.links] + [("load", x) for x in r.loads]:
        u = urlsplit(ref)
        if u.scheme == "data":
            continue
        if u.scheme or u.netloc:
            if kind == "load":
                out.append(f"{rel}: loads {ref} from the network")
            if u.netloc != urlsplit(site_url).netloc:
                continue
        if u.netloc or u.path.startswith("/"):
            target = ROOT / unquote(u.path).lstrip("/")
        else:
            target = path.parent / unquote(u.path) if u.path else path
        if target.is_dir():
            target = target / "index.html"
        target = target.resolve()
        if not target.exists() or ROOT not in target.parents or target.relative_to(ROOT).parts[0] in NOT_SERVED:
            out.append(f"{rel}: broken link {ref}")
        elif u.fragment not in ("", "top") and target.suffix == ".html" and unquote(u.fragment) not in refs(target).ids:
            out.append(f"{rel}: no element {u.fragment!r} for link {ref}")
    if r.linked:
        out.append(f"{rel}: links a script or stylesheet file; a page carries its own")
    css = r.css + "".join(re.findall(r"<style.*?</style>", path.read_text(), re.S | re.I))
    if re.search(r"(?:@import\s*|url\(\s*)['\"]?(?:https?:)?//", css, re.I):
        out.append(f"{rel}: its CSS loads from the network")
    return out


def post_problems(p, titles):
    """What differs between a post's page and the page /site builds from its entry."""
    d, out = ROOT / p["slug"], []
    doc, copy = (d / "index.html").read_text(), d / "agent-copy.txt"
    if not copy.exists() or not copy.read_text().strip():
        out.append("no agent-copy.txt, or an empty one")
    find = lambda pattern, where: (re.findall(pattern, where, re.S) or [""])[0]
    nav, head = find(r'<nav class="top">.*?</nav>', doc), find(r'<div class="post-head".*?</div>', doc)
    dates = f"Published {long_date(p['published'])}" + (f", updated {long_date(p['updated'])}" if p.get("updated") else "")
    for what, found, want in (
            ("title", find(r"<title>(.*?)</title>", doc), e(p["title"])),
            ("description", find(r'<meta name="description" content="(.*?)">', doc), e(p["summary"])),
            ("kind and dates", find(r"<p>(.*?)</p>", head), f'<span class="kind">{p["kind"]}</span>. {dates}.'),
            ("status note", find(r'<p class="note"><b>Status:</b> (.*?)</p>', head), status(p, titles, "../"))):
        if found != want:
            out.append(f"{what} missing or different from posts.json; rebuild the post")
    out += [f"no {what} link in the top bar" for what, ref in (("All posts", 'href="../"'), ("agent-copy", 'href="agent-copy.txt"'))
            if ref not in nav]
    return [f"{p['slug']}/index.html: {x}" for x in out]


def check(M):
    out = register_problems(M)
    if out:
        return out
    for name, text in generated(M).items():
        f = ROOT / name
        if not f.exists() or f.read_text() != text:
            out.append(f"{name}: not what tools/site.py build writes; run it")
    slugs = {p["slug"] for p in M["posts"] + (M.get("retired") or [])}
    folders = {f.name for f in ROOT.iterdir() if f.is_dir() and f.name not in NOT_SERVED and any(f.rglob("*.html"))}
    out += [f"{s}/: has pages but no entry in posts.json" for s in sorted(folders - slugs)]
    titles = {p["slug"]: p["title"] for p in M["posts"]}
    for p in M["posts"]:
        f = ROOT / p["slug"] / "index.html"
        if not f.exists() or not re.search(r"<h[12][ >].*</html>", f.read_text(), re.S):
            out.append(f"posts.json: {p['slug']} has no {p['slug']}/index.html, or one without content")
            continue
        out += post_problems(p, titles)
        extra = {f.name for f in f.parent.glob("*.html")} - {"index.html"} - {f"{n}.html" for n in p.get("appendices") or []}
        out += [f"{p['slug']}/{n}: not an appendix in posts.json" for n in sorted(extra)]
    for r in M.get("retired") or []:
        extra = {f.name for f in (ROOT / r["slug"]).glob("*") if f.name != "index.html"}
        out += [f"{r['slug']}/{n}: a retired address holds only its page" for n in sorted(extra)]
    for f in sorted(ROOT.rglob("*")):
        rel = f.relative_to(ROOT)
        if not f.is_file() or rel.parts[0] in NOT_SERVED:
            continue
        leaks = sorted(set(PRIVATE.findall(f.read_text(errors="ignore"))))
        out += [f"{rel}: private text {leaks}"] if leaks else []
        out += link_problems(f, M["site"]["url"]) if f.suffix == ".html" else []
    return out


def main():
    if sys.argv[1:] not in (["build"], ["check"]):
        raise SystemExit(__doc__)
    try:
        M = json.loads((ROOT / "posts.json").read_text())
    except ValueError as x:
        raise SystemExit(f"posts.json is not valid JSON: {x}")
    problems = register_problems(M) if sys.argv[1] == "build" else check(M)
    if problems:
        raise SystemExit("\n".join(problems))
    if sys.argv[1] == "build":
        for name, text in generated(M).items():
            (ROOT / name).parent.mkdir(exist_ok=True)
            (ROOT / name).write_text(text)
            print(f"wrote {name}")
    else:
        print(f"{len(M['posts'])} posts, no problems")


if __name__ == "__main__":
    main()
