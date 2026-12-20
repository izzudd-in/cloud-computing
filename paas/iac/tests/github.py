#!/usr/bin/env python3
"""A stand-in for the four calls of ci/comment.py to GitHub's API: one open pull request, number 7."""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

comments = []


class Api(BaseHTTPRequestHandler):
    def answer(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "{}")
        path, out = self.path.split("?")[0], {}
        if path.endswith("/pulls"):
            out = [{"number": 7}]
        elif self.command == "GET":
            out = comments
        elif self.command == "POST":
            comments.append({"id": 1, "body": body["body"]})
        else:
            comments[0]["body"] = body["body"]
        if self.command != "GET":
            print(f"{self.command} {path}: {len(body['body'])} characters, {len(comments)} comment(s) now", flush=True)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(out).encode())

    do_GET = do_POST = do_PATCH = answer

    def log_message(self, *args):
        pass


HTTPServer(("127.0.0.1", int(sys.argv[1])), Api).serve_forever()
