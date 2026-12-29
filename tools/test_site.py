#!/usr/bin/env python3
"""Cases for tools/site.py check and tools/push_pages.sh, each on a throwaway copy.

    uv run --no-project --with markdown==3.11.5 python tools/test_site.py
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
bad = 0


def report(name, ok, detail=""):
    global bad
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f"  {detail}"))


def site(root, *args):
    r = subprocess.run([sys.executable, root / "tools" / "site.py", *args], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def edit(path, old, new):
    s = path.read_text()
    assert old in s, (path, old)
    path.write_text(s.replace(old, new, 1))


def entry(root, **change):
    f = root / "posts.json"
    M = json.loads(f.read_text())
    M["posts"][0].update(change)
    f.write_text(json.dumps(M))


def retire(root, *none, **change):
    f = root / "posts.json"
    M = json.loads(f.read_text())
    M["retired"][0].update(change)
    if none:
        M["retired"] = []
    f.write_text(json.dumps(M))


NEW = """<!doctype html><html><head><title>New</title><meta name="description" content="What it says."></head><body>
<nav class="top"><a href="../">All posts</a><a href="agent-copy.txt">agent copy</a></nav>
<div class="post-head" data-nofact><p><span class="kind">Essay</span>. Published 1 December 2026.</p></div><h1>New</h1>EXTRA</body></html>"""


def new_post(root, extra="", old="", new=""):
    f = root / "posts.json"
    M = json.loads(f.read_text())
    M["posts"].append({"slug": "new", "title": "New", "summary": "What it says.", "kind": "Essay", "published": "2026-12-01"})
    f.write_text(json.dumps(M))
    (root / "new").mkdir()
    (root / "new" / "agent-copy.txt").write_text("# New\n")
    assert old in NEW
    (root / "new" / "index.html").write_text(NEW.replace("EXTRA", extra).replace(old, new) if old else NEW.replace("EXTRA", extra))


# name, change, rebuild before the check, text the refusal must hold (None: accepted)
CASES = [
    ("the site as committed", lambda r: None, False, None),
    ("home page edited by hand", lambda r: edit(r / "index.html", "yoniebans", "someone"), False, "index.html: not what"),
    ("entry changed, not rebuilt", lambda r: entry(r, summary="Other."), False, "feed.xml: not what"),
    ("unknown kind", lambda r: entry(r, kind="Rant"), False, "has kind 'Rant'"),
    ("date is not a date", lambda r: entry(r, published="20 November"), False, "is not a YYYY-MM-DD date"),
    ("slug used twice", lambda r: entry(r, slug="hermes-storage"), False, "used twice"),
    ("replaced by itself", lambda r: entry(r, replaced_by=json.loads((r / "posts.json").read_text())["posts"][0]["slug"]),
     False, "is not another post"),
    ("entry without a page", lambda r: shutil.rmtree(r / "agent-guardrails"), False, "has no agent-guardrails/index.html"),
    ("page without an entry", lambda r: shutil.copytree(r / "agent-guardrails", r / "stray"), False, "stray/: has pages"),
    ("new post", new_post, True, None),
    ("new post, other title", lambda r: new_post(r, old="<title>New", new="<title>Old"), True, "title missing or different"),
    ("new post, other date", lambda r: new_post(r, old="1 December", new="2 December"), True, "kind and dates missing or different"),
    ("new post, no way back", lambda r: new_post(r, old='href="../"', new='href="/x"'), True, "no All posts link"),
    ("new post, no agent copy", lambda r: (new_post(r), (r / "new" / "agent-copy.txt").unlink()), True, "no agent-copy.txt"),
    ("broken link", lambda r: new_post(r, '<a href="../gone/">x</a>'), True, "broken link ../gone/"),
    ("broken link by full address", lambda r: new_post(r, '<a href="https://yoniebans.github.io/gone/">x</a>'), True, "broken link"),
    ("link to a missing part", lambda r: new_post(r, '<a href="#gone">x</a>'), True, "no element 'gone'"),
    ("outside link", lambda r: new_post(r, '<a href="https://example.com/x">x</a>'), True, None),
    ("script from the network", lambda r: new_post(r, '<script src="https://cdn.example.com/x.js"></script>'), True, "links a script or stylesheet"),
    ("font from the network", lambda r: new_post(r, "<style>@import 'https://f.example.com';</style>"), True, "CSS loads"),
    ("image set from the network", lambda r: new_post(r, '<img src="data:," srcset="https://example.com/x.jpg 2x">'), True, "from the network"),
    ("network image in a style", lambda r: new_post(r, '<p style="background:url(//example.com/x.jpg)">x</p>'), True, "CSS loads"),
    ("link to a file that is not served", lambda r: new_post(r, '<a href="../tools/site.py">x</a>'), True, "broken link ../tools"),
    ("note taken out, post not rebuilt", lambda r: new_post(r, old="</p></div>", new='</p><p class="note"><b>Status:</b> Old.</p></div>'),
     True, "status note missing or different"),
    ("empty agent copy", lambda r: (new_post(r), (r / "new" / "agent-copy.txt").write_text("")), True, "or an empty one"),
    ("empty page of an older post", lambda r: (r / "agent-guardrails" / "index.html").write_text(""), False, "without content"),
    ("date without hyphens", lambda r: entry(r, published="20261120"), False, "is not a YYYY-MM-DD date"),
    ("slug with an ampersand", lambda r: entry(r, slug="a&b"), False, "lowercase words"),
    ("slug that starts like a preview", lambda r: entry(r, slug="pr-12-lessons"), False, "kept for previews"),
    ("slug is a number", lambda r: entry(r, slug=7), False, "must be text"),
    ("retired address that is also a post", lambda r: retire(r, slug="agent-guardrails"), False, "retired and still a post"),
    ("retired address outside the site", lambda r: retire(r, slug="../escape"), False, "lowercase words"),
    ("retired address of the tools", lambda r: retire(r, slug="tools"), False, "kept for previews or"),
    ("retired link is a number", lambda r: retire(r, link=7), False, "link must be text"),
    ("old page left at a retired address", lambda r: (r / "hermes-architecture" / "old.html").write_text("x"), False, "holds only its page"),
    ("numbered file in a folder", lambda r: new_post(r, "<p>docker/cont-init.d/015-supervise-perms, migrations/001-create-sessions-table.sql</p>"), True, None),
    ("work item folder on its own", lambda r: new_post(r, "<p>039-workflow-primitives-first</p>"), True, "private text"),
    ("ordinary numbers", lambda r: new_post(r, "<p>A 10,000-line file, 0.005-second steps, 007-style names.</p>"), True, None),
    ("stylesheet and style in capitals", lambda r: new_post(r, "<STYLE>@import 'https://f.example.com';</STYLE>"), True, "CSS loads"),
    ("drawing that loads an image", lambda r: new_post(r, '<svg><image href="https://example.com/x.png"/></svg>'), True, "from the network"),
    ("retired address without a text", lambda r: retire(r, text=""), False, "lacks text"),
    ("retired page edited by hand", lambda r: edit(r / "hermes-architecture" / "index.html", "retired", "alive"), False, "hermes-architecture/index.html: not what"),
    ("retired page taken out of the list", lambda r: retire(r, None), True, "hermes-architecture/: has pages"),
    ("network image in capital CSS", lambda r: new_post(r, '<p style="background:URL(//example.com/x.jpg)">x</p>'), True, "CSS loads"),
    ("tracker items in the plural", lambda r: new_post(r, "<p>Found in bugs 032, 034.</p>"), True, "private text"),
    ("no posts", lambda r: (r / "posts.json").write_text('{"site": {}, "posts": []}'), False, "needs a site block"),
    ("post is not an object", lambda r: (r / "posts.json").write_text('{"site": {}, "posts": [null]}'), False, "must be an object"),
    ("title is a number", lambda r: entry(r, title=7), False, "lacks title"),
    ("appendix without a file", lambda r: entry(r, appendices=["gone"]), False, "appendix 'gone' needs"),
    ("not JSON", lambda r: (r / "posts.json").write_text("{"), False, "not valid JSON"),
    ("private text escaped in the register", lambda r: (r / "posts.json").write_text((r / "posts.json").read_text().replace(
        "The storage interface", "\\/Users\\/someone")), True, "index.html: private text"),
    ("private text in a loose file", lambda r: (r / "draft.txt").write_text("~/work/x"), False, "draft.txt: private text"),
    ("link to the top, and an embedded image set", lambda r: new_post(r, '<a href="#top">x</a><img src="data:," srcset="data:image/gif;base64,R0lG 1x">'),
     True, None),
    ("poster from the network", lambda r: new_post(r, '<video poster="https://example.com/x.jpg"></video>'), True, "from the network"),
    ("stylesheet file", lambda r: new_post(r, '<link rel="stylesheet" href="../tools/site.css">'), True, "links a script or stylesheet"),
    ("slug that names a preview", lambda r: entry(r, slug="pr-25"), False, "kept for previews"),
    ("appendix over the post itself", lambda r: ((r / "storage-refactor-verified" / "index.md").write_text("# x\n"), entry(r, appendices=["index"])),
     False, "appendix 'index' needs"),
    ("appendix taken out, page left", lambda r: (r / "posts.json").write_text((r / "posts.json").read_text().replace('"coverage",', "")),
     True, "hermes-storage/coverage.html: not an appendix"),
    ("home path in the agent copy", lambda r: (new_post(r), (r / "new" / "agent-copy.txt").write_text("/Users/someone/x")), True, "private text"),
]


def push_cases(tmp):
    """Two runs start from the same gh-pages; the slower one must still land, and lose nothing of the other's."""
    def git(cwd, *a):
        r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", cwd, *a], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout

    origin, work = tmp / "origin.git", tmp / "work"
    subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
    subprocess.run(["git", "init", "-q", "-b", "gh-pages", work], check=True)
    for k, v in (("user.name", "t"), ("user.email", "t@example.com")):
        git(work, "config", k, v)
    git(work, "remote", "add", "origin", str(origin))
    for f in ("old.html", "pr-old/a.html", "pr-1/a.html", "pr-2/a.html"):
        (work / f).parent.mkdir(exist_ok=True)
        (work / f).write_text("old")
    git(work, "add", "-A"), git(work, "commit", "-qm", "pages"), git(work, "push", "-q", "origin", "gh-pages")
    git(work, "checkout", "-q", "--orphan", "main"), git(work, "rm", "-rqf", ".")
    for f in ("index.html", ".nojekyll", "tools/x.py", ".github/x.yml", "post/tools/kept.html"):
        (work / f).parent.mkdir(parents=True, exist_ok=True)
        (work / f).write_text("new")
    git(work, "add", "-A"), git(work, "commit", "-qm", "site")
    # The first push of the deploy finds that the cleanup of pr-1 has landed since it fetched.
    hook, script = work / ".git" / "hooks" / "pre-push", ROOT / "tools" / "push_pages.sh"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f'#!/bin/sh\n[ -e "{tmp}/once" ] && exit 0\ntouch "{tmp}/once"\nunset $(git rev-parse --local-env-vars)\ncd "{work}" && "{script}" clean 1\n')
    hook.chmod(0o755)
    r = subprocess.run([script, "deploy"], cwd=work, capture_output=True, text=True)
    files = set(git(origin, "ls-tree", "-r", "--name-only", "gh-pages").split())
    report("deploy retries after a lost race", r.returncode == 0 and "try 1 was rejected" in r.stdout, r.stdout + r.stderr)
    report("both changes are live, tools and workflows are not", files == {"index.html", ".nojekyll", "post/tools/kept.html", "pr-2/a.html"}, files)
    r = subprocess.run([script, "stage", "a dir"], cwd=work, capture_output=True, text=True)
    files = {str(f.relative_to(work / "a dir")) for f in (work / "a dir").rglob("*") if f.is_file()}
    report("a preview holds the same files", files == {"index.html", ".nojekyll", "post/tools/kept.html"}, files)
    r = subprocess.run([script, "clean", "../x"], cwd=work, capture_output=True, text=True)
    report("clean takes only a number", r.returncode == 2, r.stdout + r.stderr)


def main():
    with tempfile.TemporaryDirectory() as t:
        for i, (name, change, rebuild, want) in enumerate(CASES):
            root = Path(t) / str(i)
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(".git", ".github", "skills", "specs"))
            change(root)
            if rebuild:
                code, out = site(root, "build")
                assert code == 0, out
            code, out = site(root, "check")
            report(name, code == 0 if want is None else code == 1 and want in out and "Traceback" not in out, out[-600:])
        for md in sorted(ROOT.glob("*/*.md")):
            page = md.with_suffix(".html")
            if page.exists():
                fences, blocks = md.read_text().count("```") // 2, page.read_text().count("<pre>")
                report(f"{md.name}: every fenced block is a code block", fences == blocks, f"{fences} fences, {blocks} code blocks")
        push_cases(Path(t))
    print("all cases pass" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
