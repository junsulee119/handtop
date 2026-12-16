"""Exercise the deployed-site checks without contacting either site."""
import hashlib
import io
import tempfile
import unittest
from types import SimpleNamespace
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import probe


class ProbeTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tree = Path(directory.name)
        self.suites = ("trixie-stable", "trixie-testing")
        self.responses = {}
        self.requests = []

        def publish(name, data):
            path = self.tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            self.responses["/" + name] = (200, data, {"ETag": '"current"'})

        for suite, day in zip(self.suites, (20, 16)):
            prefix = f"dists/{suite}"
            publish(prefix + "/Release", f"Valid-Until: {day} Jan 2030 12:00:00 UTC\n".encode())
            publish(prefix + "/InRelease", b"signed")
            publish(prefix + "/Release.gpg", b"signature")
            for arch in ("arm64", "all"):
                index = f"{prefix}/main/binary-{arch}"
                publish(index + "/Packages", b"index")
                for alg in ("SHA256", "SHA512"):
                    digest = hashlib.new(alg.lower(), b"index").hexdigest()
                    publish(f"{index}/by-hash/{alg}/{digest}", b"index")
        publish("migrate/handtop-migrate", b"installer")
        publish("handtop-archive.asc", b"key")
        publish("pool/main/previous.deb", b"x" * 128)
        self.responses["/migrate/does-not-exist"] = (404, b"", {})
        self.first = "/dists/trixie-stable/InRelease"

    def connection(self, host, timeout):
        class Response(io.BytesIO):
            pass

        def request(method, name, headers):
            self.requests.append((host, method, name, headers))
            code, data, fields = self.responses[name.removeprefix("/handtop-apt")]
            if method == "HEAD":
                data = b""
            if headers.get("Range") == "bytes=0-63":
                code, data, fields = 206, data[:64], {"Content-Range": "bytes 0-63/128"}
            if headers.get("If-None-Match") == '"current"':
                code, data = 304, b""
            response = Response(data)
            response.status, response.headers = code, fields
            conn.getresponse = lambda: response

        conn = SimpleNamespace(request=request, close=lambda: None)
        return conn

    def check(self, site=probe.OFFICIAL):
        with patch.object(probe, "HTTPSConnection", self.connection), redirect_stdout(io.StringIO()) as out:
            probe.main(self.tree, site, self.tree / "handtop-archive.asc", *self.suites)
        self.assertIn("Renew by 2030-01-09T12:00:00+00:00", out.getvalue())

    def test_origin_then_worker(self):
        self.check()
        self.assertEqual(self.requests[0][:3], ("handtop.github.io", "GET", "/handtop-apt" + self.first))
        self.assertIn(("apt.handtop.org", "HEAD", self.first, {}), self.requests)
        self.assertTrue(any("If-None-Match" in headers for _, _, _, headers in self.requests))

    def test_legacy_only(self):
        self.check("https://junsulee119.github.io/handtop-apt")
        self.assertTrue(all(host == "junsulee119.github.io" and "bridge" not in path
                            for host, _, path, _ in self.requests))

    def test_upstream_redirect(self):
        self.responses[self.first] = (301, b"", {"Location": "https://example.com"})
        with self.assertRaisesRegex(ValueError, "HTTP 301"):
            self.check()
        self.assertEqual(len(self.requests), 1)

    def test_stale_metadata_and_missing_history(self):
        path = "/dists/trixie-testing/Release"
        good = self.responses[path]
        self.responses[path] = (200, b"stale", {})
        with self.assertRaisesRegex(ValueError, "stale"):
            self.check()
        self.responses[path] = good
        self.responses["/pool/main/previous.deb"] = (404, b"", {})
        with self.assertRaisesRegex(ValueError, "HTTP 404"):
            self.check("https://junsulee119.github.io/handtop-apt")
