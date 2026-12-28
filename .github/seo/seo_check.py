#!/usr/bin/env python3
"""SEO check for a plain HTML website. Python standard library only.

  seo_check.py                       check the files, print a report (exit 1 on problems)
  seo_check.py --write-sitemap       rewrite sitemap.xml from the pages
  seo_check.py --write-sitemap --updated about.html
                                     same, and mark about.html as updated today
  seo_check.py --live                check the published site over the internet
  seo_check.py --before DIR --alert  compare with the previous version, open GitHub issues

Settings are in seo.json beside this file; see the seo-process skill.
"""
import argparse, datetime, json, os, re, subprocess, sys, urllib.error, urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from xml.sax.saxutils import escape

SKIP = {".git", ".github", ".claude", "node_modules"}
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
ISSUE_FILES = "SEO: problems to fix"
ISSUE_LIVE = "SEO: problems on the live site"
ISSUE_MAP = "SEO: pages added or removed, steps to do"
ISSUE_LAUNCH = "SEO: go-live checklist"


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.title, self.h1s, self.words = "", [], []
        self.meta, self.links, self.ids, self.imgs, self.ld = {}, [], set(), [], []
        self.canonicals, self.lang, self.refresh = [], None, None
        self._in, self._buf = [], ""
        self.feed(html)
        self.close()
        self.text = " ".join(" ".join(self.words).split())

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "a" and "href" in a:
            self.links.append(a["href"])
        elif tag == "img":
            self.imgs.append(a)
        elif tag == "link" and "canonical" in a.get("rel", "").lower().split():
            self.canonicals.append(a.get("href", ""))
        elif tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name:
                self.meta[name] = a.get("content", "")
            if a.get("http-equiv", "").lower() == "refresh":
                m = re.match(r"\s*0\s*[;,]\s*url\s*=\s*['\"]?([^'\"]+)", a.get("content", ""), re.I)
                if m:
                    self.refresh = m.group(1).strip()
        elif tag == "h1":
            self.h1s.append("")
        if tag == "title" and self.title:
            tag = "svgtitle"  # an inline drawing's own title, not the page's
        if tag in ("title", "h1", "style") or tag == "script":
            self._in.append("ld" if a.get("type") == "application/ld+json" else tag)
            if self._in[-1] == "ld":
                self.ld.append("")

    def handle_endtag(self, tag):
        if self._in and (tag == self._in[-1] or (tag == "script" and self._in[-1] == "ld")):
            self._in.pop()

    def handle_data(self, data):
        where = self._in[-1] if self._in else ""
        if where == "title":
            self.title += data
        elif where == "ld":
            self.ld[-1] += data
        elif where not in ("script", "style"):
            self.words.append(data)
            if where == "h1":
                self.h1s[-1] += data

    @property
    def noindex(self):
        robots = self.meta.get("robots", "") + "," + self.meta.get("googlebot", "")
        return bool(re.search(r"\b(noindex|none)\b", robots.lower()))


class Site:
    def __init__(self, repo, config_path):
        self.cfg = json.loads(Path(config_path).read_text("utf-8"))
        self.base = self.cfg["site"].rstrip("/") + "/"
        self.root = (Path(repo) / self.cfg.get("root", ".")).resolve()
        self.pages = {}
        for f in sorted(self.root.rglob("*.html")):
            rel = f.relative_to(self.root)
            if not SKIP & set(rel.parts):
                self.pages[rel.as_posix()] = Page(f.read_text("utf-8", errors="replace"))
        allowed = set(self.cfg.get("noindex", []))
        self.listed = {n: p for n, p in self.pages.items()
                       if Path(n).name != "404.html" and not p.refresh and n not in allowed}

    def default_url(self, name):
        return self.base + (name[:-len("index.html")] if Path(name).name == "index.html" else name)

    def file_for(self, url):
        """Site file that a URL on this site is served from, or None."""
        path = unquote(urlsplit(url).path).lstrip("/")
        for cand in ([path + "index.html"] if not path or path.endswith("/")
                     else [path, path + ".html", path + "/index.html"]):
            f = (self.root / cand).resolve()
            if f.is_file() and f.is_relative_to(self.root):
                return f.relative_to(self.root).as_posix()
        return None

    def ours(self, url):
        return urlsplit(url).netloc.lower() == urlsplit(self.base).netloc.lower()

    def url(self, name):
        """The address search engines should use: the canonical if it is valid."""
        c = self.pages[name].canonicals
        if len(c) == 1 and c[0].startswith("https://") and self.ours(c[0]) and self.file_for(c[0]) == name:
            return c[0]
        return self.default_url(name)

    def urls(self):
        return {self.url(n): n for n in self.listed}

    def sitemap(self):
        return read_sitemap((self.root / "sitemap.xml").read_bytes())


def read_sitemap(data):
    tree = ET.fromstring(data)
    if tree.tag != NS + "urlset":
        raise ValueError("it is not a plain <urlset> sitemap")
    return {(u.findtext(NS + "loc") or "").strip(): (u.findtext(NS + "lastmod") or "").strip()
            for u in tree.iter(NS + "url")}


def stems(text):
    words = re.findall(r"[a-z0-9]+", text.lower().replace("’", "'").replace("'", ""))
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words}


def check_files(site):
    bad, note = [], []
    titles, descs, mains, linked = {}, {}, {}, set()

    for name, p in site.pages.items():
        home = site.base if Path(name).name == "404.html" else site.default_url(name)
        if p.refresh:
            target = urljoin(home, p.refresh)
            f = site.file_for(target) if site.ours(target) else None
            if site.ours(target) and not f:
                bad.append(f"`{name}` redirects to {target}, which does not exist.")
            elif f and site.pages.get(f) and site.pages[f].refresh:
                bad.append(f"`{name}` redirects to another redirect. Point it straight at the final page.")
            continue
        for img in p.imgs:
            src = img.get("src", "(no src)")
            if "alt" not in img:
                bad.append(f"`{name}`: image `{src}` has no alt text.")
            elif not img["alt"].strip() and img.get("role") != "presentation":
                note.append(f"`{name}`: image `{src}` has empty alt text. Describe it, or add role=\"presentation\" if it is only decoration.")
            elif len(img["alt"]) > 160:
                note.append(f"`{name}`: alt text for `{src}` is over 160 characters.")
            full = urljoin(home, src)
            if src != "(no src)" and not src.startswith("data:") and site.ours(full):
                f = site.file_for(full)
                if not f:
                    bad.append(f"`{name}`: image `{src}` does not exist.")
                elif (site.root / f).stat().st_size > 500_000:
                    note.append(f"`{name}`: image `{src}` is over 500 KB.")
        for href in p.links:
            full = urljoin(home, href)
            if not full.startswith(("http://", "https://")) or not site.ours(full):
                continue
            f, frag = site.file_for(full), unquote(urlsplit(full).fragment)
            if not f:
                bad.append(f"`{name}`: link `{href}` goes to a page that does not exist.")
                continue
            if f != name:
                linked.add(f)
            if frag and frag != "top" and f in site.pages and frag not in site.pages[f].ids:
                bad.append(f"`{name}`: link `{href}` points at a section that does not exist.")
        for block in p.ld:
            try:
                json.loads(block)
            except ValueError as e:
                bad.append(f"`{name}`: business data (JSON-LD) is broken: {e}.")

    for name, p in site.listed.items():
        title, desc = " ".join(p.title.split()), " ".join(p.meta.get("description", "").split())
        if p.noindex:
            bad.append(f"`{name}` tells search engines not to list it (noindex). Remove that, or add it to \"noindex\" in seo.json if intended.")
        if not title:
            bad.append(f"`{name}` has no title.")
        elif title in titles:
            bad.append(f"`{name}` has the same title as `{titles[title]}`.")
        elif len(title) > 60:
            note.append(f"`{name}`: title is {len(title)} characters; Google may cut it after about 60.")
        titles.setdefault(title, name)
        if not desc:
            bad.append(f"`{name}` has no meta description.")
        elif desc in descs:
            bad.append(f"`{name}` has the same description as `{descs[desc]}`.")
        elif not 70 <= len(desc) <= 160:
            note.append(f"`{name}`: description is {len(desc)} characters; aim for 70 to 160.")
        descs.setdefault(desc, name)
        if len(p.h1s) != 1 or not p.h1s[0].strip():
            bad.append(f"`{name}` needs exactly one main heading (h1) with text; it has {len(p.h1s)}.")
        if len(p.canonicals) != 1 or site.url(name) != p.canonicals[0]:
            bad.append(f"`{name}`: canonical address is missing or wrong. Expected {site.default_url(name)}")
        if not p.lang:
            bad.append(f"`{name}` does not say its language (html lang).")
        if "viewport" not in p.meta:
            bad.append(f"`{name}` has no mobile viewport tag.")
        if not (p.meta.get("og:title") and p.meta.get("og:image")):
            note.append(f"`{name}` has no sharing title or picture (og:title, og:image).")
        if Path(name).as_posix() != "index.html" and name not in linked:
            bad.append(f"`{name}` is not linked from any other page.")

        kw = site.cfg.get("keywords", {}).get(name)
        if not kw:
            bad.append(f"`{name}` has no keywords chosen in seo.json.")
        elif kw.get("main"):
            key = " ".join(sorted(stems(kw["main"])))
            if key in mains:
                bad.append(f"`{name}` and `{mains[key]}` target the same main keyword, \"{kw['main']}\".")
            mains.setdefault(key, name)
            want = stems(kw["main"])
            missing = [w for w, t in (("title", title), ("main heading", " ".join(p.h1s)),
                                      ("page text", p.text)) if not want <= stems(t)]
            if {"title", "main heading"} <= set(missing) or "page text" in missing:
                bad.append(f"`{name}`: main keyword \"{kw['main']}\" is missing from the {' and '.join(missing)}.")
            elif missing:
                note.append(f"`{name}`: main keyword \"{kw['main']}\" is not in the {missing[0]}.")
    for name in site.cfg.get("keywords", {}):
        if name not in site.listed:
            note.append(f"seo.json has keywords for `{name}`, which is not a listed page.")

    try:
        have, want = set(site.sitemap()), set(site.urls())
        bad += [f"Sitemap is missing {u}" for u in sorted(want - have)]
        bad += [f"Sitemap lists {u}, which is not a page to be listed." for u in sorted(have - want)]
    except (OSError, ET.ParseError, ValueError) as e:
        bad.append(f"sitemap.xml is missing or unreadable: {e}")
    robots = site.root / "robots.txt"
    if robots.is_file():
        bad += check_robots(robots.read_text("utf-8", errors="replace"), site.base, site.urls())
    else:
        bad.append("robots.txt is missing.")
    return bad, note


def check_robots(text, base, urls):
    bad, rp = [], RobotFileParser()
    rp.parse(text.splitlines())
    if base + "sitemap.xml" not in re.findall(r"(?im)^\s*sitemap:\s*(\S+)", text):
        bad.append(f"robots.txt does not name the sitemap. Add: Sitemap: {base}sitemap.xml")
    bad += [f"robots.txt blocks Google from {u}" for u in urls if not rp.can_fetch("Googlebot", u)]
    return bad


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "site-seo-check/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.url, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.url, e.headers, b""
    except (OSError, ValueError) as e:
        return 0, url, {}, str(e).encode()


def check_live(site):
    bad, base = [], site.base
    status, _, _, body = fetch(base)
    if status != 200:
        return [f"The site does not open: {base} ({status or body.decode(errors='replace')})."]
    host = urlsplit(base).netloc
    twin = host[4:] if host.startswith("www.") else "www." + host
    others = ["http://" + host + "/"]
    if site.cfg.get("check_www", True):
        others.append("https://" + twin + "/")
    for u in others:
        s, final, _, _ = fetch(u)
        if s != 200 or final != base:
            bad.append(f"{u} should forward to {base} but ends at {final} ({s or 'no answer'}).")
    s, _, _, robots = fetch(base + "robots.txt")
    if s != 200:
        bad.append(f"robots.txt does not open ({s}).")
    s, _, _, data = fetch(base + "sitemap.xml")
    try:
        urls = set(read_sitemap(data)) if s == 200 else set()
    except (ET.ParseError, ValueError) as e:
        urls = set()
        bad.append(f"The live sitemap is unreadable: {e}")
    if s != 200:
        bad.append(f"The sitemap does not open ({s}).")
    elif urls != set(site.urls()):
        bad.append("The live sitemap does not match the pages in the repository. The last change may not have been published.")
    if robots:
        bad += check_robots(robots.decode("utf-8", "replace"), base, sorted(urls))
    for u in sorted(urls):
        if not site.ours(u):
            continue
        s, final, head, html = fetch(u)
        if s != 200 or final != u:
            bad.append(f"{u} ends at {final} ({s or 'no answer'}).")
            continue
        p = Page(html.decode("utf-8", "replace"))
        if p.noindex or "noindex" in (head.get("X-Robots-Tag") or "").lower():
            bad.append(f"{u} tells search engines not to list it.")
        if p.canonicals != [u]:
            bad.append(f"{u} has the wrong canonical address.")
    if fetch(base + "seo-check-missing-page")[0] != 404:
        bad.append("A made-up address does not give a proper \"not found\" answer.")
    return bad


def write_sitemap(site, updated):
    today = datetime.date.today().isoformat()
    try:
        old = site.sitemap()
    except (OSError, ET.ParseError, ValueError):
        old = {}
    unknown = set(updated) - set(site.listed)
    if unknown:
        sys.exit(f"Not a listed page: {', '.join(sorted(unknown))}")
    rows = []
    for name in sorted(site.listed, key=lambda n: (n != "index.html", n)):
        u = site.url(name)
        mod = today if name in updated or u not in old else old[u]
        rows.append(f"<url><loc>{escape(u)}</loc>{f'<lastmod>{mod}</lastmod>' if mod else ''}</url>")
    (site.root / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(rows) + "\n</urlset>\n", "utf-8")
    print(f"sitemap.xml written with {len(rows)} pages.")


def gh(*args):
    r = subprocess.run(["gh", *args], text=True, capture_output=True)
    if r.returncode:
        sys.exit(f"gh {args[0]} {args[1]} failed: {r.stderr}")
    return r.stdout


def open_issue(title):
    found = json.loads(gh("issue", "list", "--state", "open", "--limit", "200", "--json", "number,title,body"))
    return next((i for i in found if i["title"] == title), None)


def alert(cfg, title, body):
    """Open an issue, or comment on the open one. Both email the person assigned."""
    old = open_issue(title)
    if not old:
        who = cfg.get("assign")
        gh("issue", "create", "--title", title, "--body", body, *(["--assignee", who] if who else []))
    elif old["body"].strip() != body.strip():
        gh("issue", "edit", str(old["number"]), "--body", body)
        gh("issue", "comment", str(old["number"]), "--body", "This changed. The list above is now:\n\n" + body)


def clear(title):
    old = open_issue(title)
    if old:
        gh("issue", "close", str(old["number"]), "--comment", "The latest check found no problems, so this is closed.")


def bullets(items, box=""):
    return "\n".join(f"- {box}{i}" for i in items)


def sitemap_steps(site, added, removed):
    out = []
    if added:
        out.append("**Added**\n" + bullets(added))
    if removed:
        out.append("**Removed or renamed**\n" + bullets(removed))
    steps = [f"In [Google Search Console](https://search.google.com/search-console), open Sitemaps and submit `{site.base}sitemap.xml` again."]
    steps += [f"Paste {u} in the search bar at the top, then press Request indexing once." for u in added]
    steps += [f"Check that {u} forwards to its replacement, and update the Google Business Profile or ads if they used it." for u in removed]
    steps.append("Submit the same sitemap in [Bing Webmaster Tools](https://www.bing.com/webmasters).")
    return "\n\n".join(out) + "\n\n**To do, then close this issue**\n" + bullets(steps, "[ ] ")


def launch_steps(site):
    return "The site is marked live.\n\n" + bullets([
        "Run the live check: Actions tab, SEO check, Run workflow.",
        "Add the domain in [Google Search Console](https://search.google.com/search-console) and prove ownership with the DNS record it gives you.",
        f"In Search Console, open Sitemaps and submit `{site.base}sitemap.xml`.",
        "Paste the home page address in the search bar at the top, then press Request indexing once.",
        "Import the site into [Bing Webmaster Tools](https://www.bing.com/webmasters).",
        f"Set the website on the Google Business Profile to {site.base} with matching name and phone.",
        f"Test the home page in the [Rich Results Test](https://search.google.com/test/rich-results) and [PageSpeed Insights](https://pagespeed.web.dev/).",
    ], "[ ] ")


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=here.parent.parent, help="repository folder (default: two levels up)")
    ap.add_argument("--config", default=here / "seo.json")
    ap.add_argument("--write-sitemap", action="store_true")
    ap.add_argument("--updated", nargs="*", default=[])
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--before", help="folder with the previous version of the repository")
    ap.add_argument("--alert", action="store_true", help="open GitHub issues instead of failing")
    a = ap.parse_args()
    site = Site(a.repo, a.config)

    if a.write_sitemap:
        return write_sitemap(site, a.updated)

    if a.live:
        if not site.cfg.get("live"):
            print("Not live yet (\"live\" is false in seo.json), so nothing to check.")
            return
        bad, note, title = check_live(site), [], ISSUE_LIVE
    else:
        bad, note = check_files(site)
        title = ISSUE_FILES

    added = removed = []
    launched = False
    old_cfg = Path(a.before) / ".github/seo/seo.json" if a.before else None
    if old_cfg and old_cfg.is_file():
        old = Site(a.before, old_cfg)
        now, then = set(site.urls()), set(old.urls())
        if site.base == old.base:
            added, removed = sorted(now - then), sorted(then - now)
        for u in removed:
            if not site.file_for(u):
                bad.append(f"{u} was removed and nothing replaces it. Leave a small page there that forwards to the best remaining page.")
        launched = bool(site.cfg.get("live")) and not old.cfg.get("live")

    bad, note = list(dict.fromkeys(bad)), list(dict.fromkeys(note))
    problems = report = "**Problems**\n" + bullets(bad) if bad else "No problems."
    if note:
        report += "\n\n**Worth a look**\n" + bullets(note)
    if added or removed:
        report += "\n\n**Pages changed**\n" + bullets([f"added {u}" for u in added] + [f"removed {u}" for u in removed])
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(report + "\n")

    if not a.alert:
        sys.exit(1 if bad else 0)
    if bad:
        alert(site.cfg, title, problems)
    else:
        clear(title)
    if launched:
        alert(site.cfg, ISSUE_LAUNCH, launch_steps(site))
    elif (added or removed) and site.cfg.get("live"):
        alert(site.cfg, ISSUE_MAP, sitemap_steps(site, added, removed))


if __name__ == "__main__":
    main()
