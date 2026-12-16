#!/usr/bin/python3
"""Stub Teams webhook of testing/test-backup-pull.yml: appends the text of each posted card to
a file, one JSON string per line.

Usage: webhook-stub.py <address> <port> <file>
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

address, port, output = sys.argv[1], int(sys.argv[2]), sys.argv[3]


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = body["attachments"][0]["content"]["body"][0]["text"]
        with open(output, "a") as file:
            file.write(json.dumps(text) + "\n")
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


HTTPServer((address, port), Handler).serve_forever()
