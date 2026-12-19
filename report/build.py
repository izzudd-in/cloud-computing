#!/usr/bin/env python3
"""Builds report.pdf at the root of the repository from report/src/*.md, and lists what is still open.

    python3 report/build.py            needs Google Chrome or Chromium, and: pip install markdown
    python3 report/build.py --final    the same, but fails if a placeholder is left or the text is too long

Placeholders in the text. They fill themselves in as soon as the file exists, so nothing has to be edited twice:
    {{file: PATH | TEXT}}                     a link to an evidence file
    {{figure: PATH | CAPTION}}                a picture. With "| PATH2 | CAPTION2" a simulated one is shown until then
    {{include: PATH | WHAT}}                  a Markdown file, such as the contribution ledger
These two are replaced by hand, with your own words or the number from the file:
    {{result: WHAT | PATH}}                   a result from the cluster, and the file it is in
    {{write: WHO | QUESTION}}                 text that only that person can write
"""
import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile

try:
    import markdown
except ImportError:
    sys.exit("pip install markdown (or: sudo apt-get install python3-markdown)")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LIMIT = 15
REPO = "https://github.com/izzudd-in/cloud-computing/blob/main/"
left, simulated = [], []


def exists(path):
    return os.path.exists(os.path.join(ROOT, path))


def link(path, text):
    return f'<a href="{REPO}{html.escape(path)}">{html.escape(text)}</a>'


def picture(path, caption, klass=""):
    full = os.path.join(ROOT, path)
    return (f'<figure class="{klass}"><img src="file://{html.escape(full)}" alt="">'
            f'<figcaption>{markdown.markdown(caption)[3:-4]} <span class="path">{link(path, path)}</span></figcaption></figure>')


def fill(match, source):
    kind = match[1]
    part = [p.strip() for p in match[2].split("|")]
    note = lambda what, path: left.append((source, kind, what, path))
    if kind == "file":
        path, text = part[0], part[1]
        if exists(path):
            return link(path, text)
        note(text, path)
        return f'<span class="open">{html.escape(text)}: waits for {html.escape(path)}</span>'
    if kind == "figure":
        if exists(part[0]):
            return picture(part[0], part[1])
        note(part[1], part[0])
        if len(part) > 3 and exists(part[2]):
            simulated.append((source, part[2]))
            return picture(part[2], "**SIMULATED, not our cluster.** " + part[3], "simulated") + \
                f'\n\n<p class="open">To be replaced by {html.escape(part[0])}</p>'
        return f'<div class="open box">Figure: {html.escape(part[1])}<br>waits for {html.escape(part[0])}</div>'
    if kind == "include":
        if exists(part[0]):
            return open(os.path.join(ROOT, part[0])).read()
        note(part[1], part[0])
        return f'<div class="open box">{html.escape(part[1])}<br>waits for {html.escape(part[0])}</div>'
    if kind == "result":
        note(part[0], part[1])
        return f'<span class="open">{html.escape(part[0])}: see {html.escape(part[1])}</span>'
    if kind == "write":
        note(part[1], "by " + part[0])
        return f'<span class="open">{html.escape(part[0])}: {html.escape(part[1])}</span>'
    raise SystemExit(f"{source}: unknown placeholder {kind}")


def chapter(name):
    text = open(os.path.join(HERE, "src", name)).read()
    text = re.sub(r"\{\{(\w+): (.*?)\}\}", lambda m: fill(m, name), text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\(repo:([^)]+)\)", lambda m: check_link(m, name), text)
    return markdown.markdown(text, extensions=["tables", "attr_list", "md_in_html", "sane_lists"])


def check_link(match, name):
    path = match[2].split("#")[0]
    if not exists(path):
        raise SystemExit(f"{name}: links to {path}, which doesn't exist")
    return f'<a href="{REPO}{match[2]}">{match[1]}</a>'


def team_log():
    rows = [line for line in open(os.path.join(ROOT, "provider/team-log.md")) if line.startswith("|")]
    return markdown.markdown("".join(rows), extensions=["tables"])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--final", action="store_true")
    ap.add_argument("-o", "--out", default=os.path.join(ROOT, "report.pdf"))
    a = ap.parse_args()
    chrome = next((c for c in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser") if shutil.which(c)), None) \
        or sys.exit("needs Google Chrome or Chromium")
    body = "\n".join(f'<section class="{n[3:-3]}">{chapter(n)}</section>' for n in sorted(os.listdir(os.path.join(HERE, "src"))) if n.endswith(".md"))
    body = body.replace("<!-- diagram -->", open(os.path.join(HERE, "architecture.svg")).read())
    body = body.replace("<!-- team log -->", team_log())
    style = open(os.path.join(HERE, "style.css")).read()
    page = f'<!doctype html><html lang="en"><meta charset="utf-8"><title>A cloud provider on two laptops</title><style>{style}</style><body>{body}</body></html>'
    address = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
    own = re.compile(r"^(10\.(19|20)\.|10\.(1\d\d|2[0-4]\d|25[0-4])\.20\.|127\.|0\.0\.0\.0$)")
    found = sorted({m for m in address.findall(re.sub(r"<svg.*?</svg>|<style.*?</style>", "", page, flags=re.S)) if not own.match(m)})
    if found:
        sys.exit(f"real addresses in the report? {', '.join(found)}")
    with tempfile.TemporaryDirectory() as tmp:
        source = os.path.join(tmp, "report.html")
        open(source, "w").write(page)
        done = subprocess.run([chrome, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp}/profile", "--no-pdf-header-footer",
                               f"--print-to-pdf={a.out}", f"file://{source}"], capture_output=True, text=True, timeout=180)
        if done.returncode or not os.path.exists(a.out):
            sys.exit(f"Chrome failed:\n{done.stderr[-2000:]}")
    pages = None
    if shutil.which("pdftotext"):
        texts = subprocess.run(["pdftotext", "-layout", a.out, "-"], capture_output=True, text=True).stdout.split("\f")[:-1]
        appendix = next((i for i, t in enumerate(texts) if re.search(r"^\s*Appendix A\b", t, re.M)), len(texts))
        pages = appendix
        print(f"{os.path.relpath(a.out)}: {appendix} pages (limit {LIMIT}) and {len(texts) - appendix} of appendices")
    print(f"\n{len(left)} placeholders left:")
    for source, kind, what, path in left:
        short = " ".join(what.split())[:70]
        print(f"  {source:<24} {kind:<8} {short:<70}  {path}")
    for source, path in simulated:
        print(f"  {source:<24} shows a SIMULATED figure for now: {path}")
    long = pages is not None and pages > LIMIT
    if long:
        print(f"TOO LONG: {pages} pages, the assignment allows {LIMIT}")
    if a.final and (left or long):
        sys.exit(1)


if __name__ == "__main__":
    main()
