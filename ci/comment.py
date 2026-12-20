#!/usr/bin/env python3
"""comment.py FILE - put FILE on the open pull request of this branch, or update the earlier comment.

Runs in the plan job. Uses the job's own GITHUB_TOKEN, which may only write to pull requests.
A branch without a pull request is fine: the plan is in the job summary. Open the pull request, then
run the workflow again by hand (action `plan`) on that branch.
"""
import json
import os
import sys
import urllib.parse
import urllib.request

MARK = "<!-- paas-plan -->"
api, repo = os.environ.get("GITHUB_API_URL", "https://api.github.com"), os.environ["GITHUB_REPOSITORY"]
branch, sha = os.environ["GITHUB_REF_NAME"], os.environ["GITHUB_SHA"]


def call(method, path, body=None):
    request = urllib.request.Request(f"{api}/repos/{repo}{path}", method=method, data=json.dumps(body).encode() if body else None,
                                     headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                                              "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=30) as r:
        return json.load(r)


try:
    plan = open(sys.argv[1]).read()
except FileNotFoundError:
    sys.exit("no plan was written: see the step before this one")
head = urllib.parse.quote(f"{repo.split('/')[0]}:{branch}")
pulls = call("GET", f"/pulls?state=open&head={head}")
if not pulls:
    print(f"no open pull request for {branch}: the plan is in the job summary")
    sys.exit()
run = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
body = f"{MARK}\n{plan[:60000]}\nCommit {sha[:7]}, [run]({run}). Nothing was changed."
number = pulls[0]["number"]
mine = [c for c in call("GET", f"/issues/{number}/comments?per_page=100") if c["body"].startswith(MARK)]
if mine:
    call("PATCH", f"/issues/comments/{mine[0]['id']}", {"body": body})
else:
    call("POST", f"/issues/{number}/comments", {"body": body})
print(f"the plan is on pull request #{number}")
