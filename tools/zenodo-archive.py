#!/usr/bin/env python3
"""Archive releases on Zenodo: one concept DOI for the project, one version (with its own DOI) per release.

Each version holds the release tag's source (git archive), with the release notes as its description and the
release's own date as its publication date. The versions follow the releases in order; a release already on Zenodo
(its tag is a version's "version") is skipped, so a run can be repeated.

  tools/zenodo-archive.py --all            every vYYYY.MM.DD[.N] release not on Zenodo yet, oldest first
  tools/zenodo-archive.py --tag TAG        that release (the newest version: run it for releases in order)
  --draft                                  leave the new version a draft (to check it on zenodo.org), publish nothing
  --refresh                                rewrite the metadata of every published version (same DOIs, same files)

Token: ZENODO_TOKEN, else ~/.config/zenodo-token (scopes deposit:write, deposit:actions). GitHub: gh (GH_TOKEN in CI).
The GitHub integration of Zenodo is off for this repository: it would start a second concept DOI. zenodo.yml runs this
script for each new release. A published version is permanent: Zenodo deletes none.
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

API = os.environ.get("ZENODO_API", "https://zenodo.org/api")
REPO = os.environ.get("MU300_REPO", "dikeckaan/mu300-linux")
# the project's concept record (all versions); empty until the first version exists, then fixed here
CONCEPT_RECID = os.environ.get("ZENODO_CONCEPT", "25152563")

TITLE = "MU300 Linux: Linux on the ZTE F50 / MU300, U30 Air and V50 5G hotspots"
ABSTRACT = (
    "Linux (Ubuntu or OpenWrt) next to Android on the ZTE F50 / MU300, U30 Air and V50 5G hotspots "
    "(Unisoc T760 / UMS9620): installer, vendor and mainline kernels, 5G modem, Wi-Fi, battery, LEDs, NFC, "
    "and research findings."
)
CREATORS = [{"name": "Dikeç, Abdurrahman Kaan"}]
KEYWORDS = ["linux", "embedded-linux", "openwrt", "ubuntu", "unisoc", "ums9620", "5g", "mobile-hotspot", "zte"]
TAG_RE = re.compile(r"^v\d{4}\.\d{2}\.\d{2}(\.\d+)?$")


def token():
    t = os.environ.get("ZENODO_TOKEN")
    if not t:
        with open(os.path.expanduser("~/.config/zenodo-token")) as f:
            t = f.read().strip()
    return t


def call(method, url, body=None, raw=None, ctype="application/json", tries=6):
    if not url.startswith("http"):
        url = API + url
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    for i in range(tries):
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", "Bearer " + token())
        if data is not None:
            req.add_header("Content-Type", ctype)
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                text = r.read()
                return json.loads(text) if text else None
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")
            if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                wait = int(e.headers.get("Retry-After") or 0) or 10 * (i + 1)
                print(f"  {method} {url}: {e.code}, again in {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            sys.exit(f"{method} {url}: {e.code} {msg}")
        except urllib.error.URLError as e:
            if i < tries - 1:
                time.sleep(10 * (i + 1))
                continue
            sys.exit(f"{method} {url}: {e}")


def depositions():
    """Every deposition of the token's account, every version of each (published and drafts). Without all_versions
    Zenodo lists only the newest version of each record: on 2026-12-13 that made --all publish 16 versions twice."""
    out, page = [], 1
    while True:
        batch = call("GET", f"/deposit/depositions?all_versions=true&page={page}&size=100&sort=mostrecent")
        out += batch
        if len(batch) < 100:
            return out
        page += 1


def project_versions(deps):
    if not CONCEPT_RECID:
        return []
    return [d for d in deps if str(d.get("conceptrecid")) == CONCEPT_RECID]


def releases():
    out = subprocess.run(
        ["gh", "release", "list", "-R", REPO, "-L", "1000", "--json", "tagName,publishedAt,isDraft,isPrerelease"],
        check=True, capture_output=True, text=True).stdout
    rel = [r for r in json.loads(out) if not r["isDraft"] and TAG_RE.match(r["tagName"])]
    return sorted(rel, key=lambda r: r["publishedAt"])


def release(tag):
    out = subprocess.run(["gh", "release", "view", tag, "-R", REPO, "--json", "tagName,publishedAt,isPrerelease,body,url"],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def inline(s):
    s = html.escape(s, quote=True)  # quotes too: a URL with " cannot leave its href
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
    return s


def md2html(md):
    """The release notes' Markdown, as the small HTML Zenodo's description takes (headings, lists, code, quotes)."""
    out, para, lst, code, table = [], [], False, None, False

    def flush():
        nonlocal para, lst
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para = []
        if lst:
            out.append("</ul>")
            lst = False

    for line in md.splitlines():
        bare = re.sub(r"^>\s?", "", line) if line.startswith(">") else line
        if code is not None:
            if bare.strip().startswith("```"):
                out.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
                code = None
            else:
                code.append(bare)
            continue
        if bare.strip().startswith("```"):
            flush()
            code = []
            continue
        m = re.match(r"^\[!(\w+)\]\s*$", bare.strip())
        if m:
            flush()
            out.append(f"<p><strong>{m.group(1).capitalize()}</strong></p>")
            continue
        m = re.match(r"^(#{1,6})\s+(.*)", bare)
        if m:
            flush()
            n = min(len(m.group(1)) + 1, 6)
            out.append(f"<h{n}>{inline(m.group(2))}</h{n}>")
            continue
        m = re.match(r"^\s*[-*]\s+(.*)", bare)
        if m:
            if para:
                out.append("<p>" + inline(" ".join(para)) + "</p>")
                para = []
            if not lst:
                out.append("<ul>")
                lst = True
            out.append("<li>" + inline(m.group(1)) + "</li>")
            continue
        if bare.strip().startswith("|"):
            cells = [c.strip() for c in bare.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
                continue
            if not (out and out[-1] == "</table>" and table):
                flush()
                out.append("<table>")
                tag = "th"
            else:
                out.pop()
                tag = "td"
            out.append("<tr>" + "".join(f"<{tag}>{inline(c)}</{tag}>" for c in cells) + "</tr>")
            out.append("</table>")
            table = True
            continue
        table = False
        if not bare.strip():
            flush()
            continue
        if lst and bare.startswith(" "):
            out[-1] = out[-1][:-5] + " " + inline(bare.strip()) + "</li>"
            continue
        if lst:
            out.append("</ul>")
            lst = False
        para.append(bare.strip())
    if code is not None:
        out.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
    flush()
    return "\n".join(out)


def metadata(rel):
    tag = rel["tagName"]
    kind = "Pre-release" if rel["isPrerelease"] else "Release"
    desc = (f"<p>{html.escape(ABSTRACT)}</p>"
            f"<p>{kind} {tag}: the source of the tag. The prebuilt images and installers are on "
            f'<a href="{rel["url"]}">its GitHub release page</a>; the project is at '
            f'<a href="https://github.com/{REPO}">github.com/{REPO}</a> and '
            f'<a href="https://kaandikec.com/mu300-linux/">kaandikec.com/mu300-linux</a>.</p>'
            "<p>Licenses: the scripts, tools and documentation are MIT; the kernel patches (kernel/patches) are "
            "GPL-2.0, as the kernels they apply to.</p>"
            "<h2>Release notes</h2>\n" + md2html(rel.get("body") or ""))
    return {
        "upload_type": "software",
        "title": f"{TITLE} ({tag})",
        "version": tag,
        "publication_date": rel["publishedAt"][:10],
        "creators": CREATORS,
        "description": desc,
        "access_right": "open",
        "license": "mit",
        "keywords": KEYWORDS,
        "related_identifiers": [
            {"identifier": f"https://github.com/{REPO}/tree/{tag}", "relation": "isSupplementTo", "scheme": "url",
             "resource_type": "software"},
            {"identifier": rel["url"], "relation": "isDocumentedBy", "scheme": "url"},
        ],
    }


def source_zip(tag, d):
    path = os.path.join(d, f"mu300-linux-{tag}.zip")
    subprocess.run(["git", "archive", "--format=zip", f"--prefix=mu300-linux-{tag}/", "-o", path, f"refs/tags/{tag}"],
                   check=True)
    return path


def archive(tag, latest, draft, resume=None):
    """A new version for tag after the deposition latest (None: the first version, a new concept), or the unpublished
    draft resume of it, left by a run that stopped. Returns it."""
    rel = release(tag)
    if resume is not None:
        dep = call("GET", f"/deposit/depositions/{resume['id']}")
        for f in dep.get("files") or []:
            call("DELETE", f"/deposit/depositions/{dep['id']}/files/{f['id']}")
    elif latest is None:
        dep = call("POST", "/deposit/depositions", {})
    else:
        nv = call("POST", f"/deposit/depositions/{latest['id']}/actions/newversion")
        dep = call("GET", nv["links"]["latest_draft"])
        for f in dep.get("files") or []:
            call("DELETE", f"/deposit/depositions/{dep['id']}/files/{f['id']}")
    call("PUT", f"/deposit/depositions/{dep['id']}", {"metadata": metadata(rel)})
    with tempfile.TemporaryDirectory() as d:
        path = source_zip(tag, d)
        with open(path, "rb") as f:
            call("PUT", f"{dep['links']['bucket']}/{os.path.basename(path)}", raw=f.read(),
                 ctype="application/octet-stream")
    if draft:
        print(f"{tag}: draft {dep['links']['html']}")
        return dep
    pub = call("POST", f"/deposit/depositions/{dep['id']}/actions/publish")
    print(f"{tag}: {pub['doi']}  (concept {pub.get('conceptdoi')})", flush=True)
    return pub


def main():
    global CONCEPT_RECID
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--all", action="store_true")
    g.add_argument("--tag")
    g.add_argument("--refresh", action="store_true")
    ap.add_argument("--draft", action="store_true")
    a = ap.parse_args()

    deps = depositions()
    versions = project_versions(deps)
    drafts = [d for d in versions if not d.get("submitted")]
    versions = [d for d in versions if d.get("submitted")]
    done = {(d.get("metadata") or {}).get("version") for d in versions}
    if a.refresh:
        # a tag's first version is the release's; a later one of the same tag (16 published twice on 2026-12-13,
        # which Zenodo cannot unpublish) says it is a duplicate and points to the first
        first, notes = {}, {}
        for d in sorted(versions, key=lambda d: d["id"]):
            tag = d["metadata"]["version"]
            if tag not in notes:
                notes[tag] = release(tag)
            m = metadata(notes[tag])
            if tag in first:
                doi = first[tag]
                m["title"] = f"[Duplicate of {doi}] {m['title']}"
                m["description"] = (f'<p><strong>Duplicate</strong>: published twice by mistake. Cite '
                                    f'<a href="https://doi.org/{doi}">{doi}</a>, the {tag} version.</p>'
                                    + m["description"])
                m["related_identifiers"] = [{"identifier": doi, "relation": "isIdenticalTo", "scheme": "doi"}] \
                    + m["related_identifiers"]
            else:
                first[tag] = d["doi"]
            call("POST", f"/deposit/depositions/{d['id']}/actions/edit")
            call("PUT", f"/deposit/depositions/{d['id']}", {"metadata": m})
            call("POST", f"/deposit/depositions/{d['id']}/actions/publish")
            print(f"{tag}: {d['doi']} metadata rewritten" + (" (duplicate)" if m["title"].startswith("[") else ""),
                  flush=True)
        return
    tags = [r["tagName"] for r in releases()] if a.all else [a.tag]
    todo = [t for t in tags if t not in done]
    if CONCEPT_RECID and not versions and not drafts:
        sys.exit(f"Zenodo lists no version of the concept record {CONCEPT_RECID}: refusing to start it again")
    # versions only ever go on the end: a release older than the newest version on Zenodo is never published, so a
    # listing that misses versions cannot publish old releases twice
    if versions:
        newest = max(versions, key=lambda d: d["id"])
        rdate = {r["tagName"]: r["publishedAt"] for r in releases()}
        last = rdate.get(newest["metadata"]["version"], "")
        old = [t for t in todo if rdate.get(t, "9") <= last]
        if old:
            sys.exit(f"{', '.join(old)}: older than the newest version on Zenodo ({newest['metadata']['version']}); "
                     "versions follow the releases in order, so these are not archived")
    if not todo:
        print("nothing to archive: " + ", ".join(tags) + " already on Zenodo")
        return
    latest = max(versions, key=lambda d: d["id"]) if versions else None
    resume = None
    if drafts:
        resume = drafts[0]
        if len(drafts) > 1 or (resume.get("metadata") or {}).get("version") not in (todo[0], None):
            sys.exit(f"the project has an unpublished draft on Zenodo ({resume['links']['html']}), not of {todo[0]}: "
                     "publish or discard it first")
    for tag in todo:
        if not TAG_RE.match(tag):
            sys.exit(f"{tag}: not a release tag (vYYYY.MM.DD.N)")
        latest = archive(tag, latest, a.draft, resume)
        resume = None
        if not CONCEPT_RECID:
            CONCEPT_RECID = str(latest["conceptrecid"])
            print(f"concept record {CONCEPT_RECID}: set ZENODO_CONCEPT to it", flush=True)
        if a.draft:
            return


if __name__ == "__main__":
    main()
