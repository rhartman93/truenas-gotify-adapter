"""Black-box tests against Python directly or the image in ADAPTER_IMAGE.

Container tests use host networking and therefore require Linux.
"""

import json
import os
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-gotify-token"


class MockGotify(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.messages.put((self.path, self.headers["X-Gotify-Key"], body))
        self.send_response(self.server.response_status)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Do not accidentally test an already-running adapter.
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", 31662))
        cls.gotify = ThreadingHTTPServer(("127.0.0.1", 0), MockGotify)
        cls.addClassCleanup(cls.gotify.server_close)
        cls.gotify.messages = queue.Queue()
        cls.gotify.response_status = 200
        threading.Thread(target=cls.gotify.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.gotify.shutdown)
        environment = {
            "GOTIFY_URL": f"http://127.0.0.1:{cls.gotify.server_port}/",
            "GOTIFY_TOKEN": TOKEN,
            "LISTEN_HOST": "127.0.0.1",
        }
        image = os.environ.get("ADAPTER_IMAGE")
        if image:
            name = f"adapter-test-{uuid4().hex}"
            command = ["docker", "run", "--rm", "--network", "host", "--name", name]
            for key, value in environment.items():
                command.extend(["--env", f"{key}={value}"])
            command.append(image)
            # Stop the container even if startup or a test fails.
            cls.addClassCleanup(
                subprocess.run,
                ["docker", "rm", "--force", name],
                check=False,
            )
        else:
            command = [sys.executable, "-u", str(ROOT / "truenas-gotify.py")]

        # Capture logs without risking a full stdout pipe blocking the server.
        cls.logs = cls.enterClassContext(tempfile.TemporaryFile(mode="w+"))
        cls.process = subprocess.Popen(
            command,
            cwd=ROOT,
            env={**os.environ, **environment},
            stdout=cls.logs,
            stderr=subprocess.STDOUT,
        )
        cls.addClassCleanup(cls.stop_process)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if cls.process.poll() is not None:
                break
            try:
                # GET is intentionally unsupported: 405 means the server is ready.
                with urlopen("http://127.0.0.1:31662/", timeout=1):
                    pass
            except HTTPError as error:
                error.close()
                if error.code == 405:
                    return
                raise
            except (URLError, TimeoutError):
                time.sleep(0.1)
            else:
                raise AssertionError("Unexpected service on port 31662")
        cls.logs.seek(0)
        raise AssertionError(f"Adapter failed to start:\n{cls.logs.read()}")

    @classmethod
    def stop_process(cls):
        cls.process.terminate()
        try:
            cls.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            cls.process.kill()
            cls.process.wait(timeout=5)

    def setUp(self):
        self.gotify.response_status = 200

    def send_notification(self, path, text):
        request = Request(
            f"http://127.0.0.1:31662{path}",
            data=json.dumps({"text": text}).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=5) as response:
                return response.status
        except HTTPError as error:
            error.close()
            return error.code

    def assert_forwarded(self, title, message):
        path, token, body = self.gotify.messages.get(timeout=5)
        self.assertEqual(path, "/message")
        self.assertEqual(token, TOKEN)
        self.assertEqual(body, {"title": title, "message": message})

    def test_both_webhook_routes_forward_title_body_and_token(self):
        for path in ("/", "/message"):
            with self.subTest(path=path):
                self.assertEqual(
                    self.send_notification(path, "  Pool alert \n Disk failed\n Check pool  "),
                    200,
                )
                self.assert_forwarded("Pool alert", "Disk failed\n Check pool")

    def test_title_only_notification(self):
        self.assertEqual(self.send_notification("/", " Test alert "), 200)
        self.assert_forwarded("Test alert", "")

    def test_gotify_errors_are_returned_to_sender(self):
        for status in (400, 401, 403, 500):
            with self.subTest(status=status):
                self.gotify.response_status = status
                self.assertEqual(self.send_notification("/message", "Alert\nBody"), status)
                self.assert_forwarded("Alert", "Body")


if __name__ == "__main__":
    unittest.main()
