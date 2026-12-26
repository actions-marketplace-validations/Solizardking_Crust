"""The SolanaBench race media on crust.trade, /competition and benchmarks.crust.trade."""
import hashlib
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from studio import gateway
from studio.__main__ import LocalHandler

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
PNG = "/benchmarks/solanabench-race-comparison.png"
MP4 = "/benchmarks/solanabench-race-10s.mp4"
PAGES = {"crust.trade": ("/", "/competition"), "benchmarks.crust.trade": ("/",)}


class SolanaBenchMediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
        cls.server.public_mode = True
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, host, path, method="GET", **headers):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            conn.request(method, path, headers={"Host": host, **headers})
            res = conn.getresponse()
            return res.status, res.read(), dict(res.headers)
        finally:
            conn.close()

    def test_pages_show_the_race_with_honest_labels(self):
        for host, paths in PAGES.items():
            for path in paths:
                with self.subTest(host=host, path=path):
                    status, body, headers = self.call(host, path)
                    self.assertEqual(status, 200)
                    page = body.decode("utf-8")
                    self.assertIn('id="solanabench"', page)
                    self.assertIn("<video class=\"race-video\" autoplay muted loop playsinline controls", page)
                    self.assertIn('poster="benchmarks/solanabench-race-comparison.png"', page)
                    self.assertIn(f'<source src="{MP4.lstrip("/")}" type="video/mp4">', page)
                    self.assertIn(f'src="{PNG.lstrip("/")}"', page)
                    self.assertIn("race-media.css", page)
                    self.assertIn("race-media.js", page)
                    for text in ("35.61 CU", "35.6115 CU", "48/48", "480,000 of 480,000", "672 of 672",
                                 "Local LiteSVM 1.6.4 replay", "38.83 CU", "44.28 CU", "63.54 CU",
                                 "Published baseline", "not an independent SolanaBench replay",
                                 "not an official win", "pull/773"):
                        self.assertIn(text, page)
                    self.assertIn("media-src 'self'", headers["Content-Security-Policy"])

    def test_homepage_links_to_competition_benchmarks_and_the_draft(self):
        page = self.call("crust.trade", "/")[1].decode("utf-8")
        for href in ('href="/competition#solanabench"', 'href="https://benchmarks.crust.trade/#solanabench"',
                     'href="https://github.com/Solizardking/Crust/pull/773"'):
            self.assertIn(href, page)

    def test_png_is_served_as_image_png(self):
        for host in PAGES:
            status, body, headers = self.call(host, PNG)
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Type"], "image/png")
            self.assertEqual(body, (SITE / PNG.lstrip("/")).read_bytes())
            self.assertEqual(hashlib.sha256(body).hexdigest(),
                             "8d7c4ac7b04868ae18fdb2e01e42d63343e73323ca6a1e24c1a89738ea3f9b3c")

    def test_mp4_is_served_as_video_mp4_with_ranges(self):
        full = (SITE / MP4.lstrip("/")).read_bytes()
        for host in PAGES:
            status, body, headers = self.call(host, MP4)
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Type"], "video/mp4")
            self.assertEqual(headers["Accept-Ranges"], "bytes")
            self.assertEqual(body, full)
            status, body, headers = self.call(host, MP4, Range="bytes=0-1")
            self.assertEqual((status, body), (206, full[:2]))
            self.assertEqual(headers["Content-Range"], f"bytes 0-1/{len(full)}")
            self.assertEqual(headers["Content-Type"], "video/mp4")
            status, body, headers = self.call(host, MP4, Range="bytes=-16")
            self.assertEqual((status, body), (206, full[-16:]))
            status, body, headers = self.call(host, MP4, Range=f"bytes={len(full) + 5}-")
            self.assertEqual(status, 416)
            self.assertEqual(headers["Content-Range"], f"bytes */{len(full)}")
            status, body, headers = self.call(host, MP4, method="HEAD")
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Length"], str(len(full)))

    def test_mp4_is_faststart(self):
        data = (SITE / MP4.lstrip("/")).read_bytes()
        self.assertLess(data.index(b"moov"), data.index(b"mdat"))

    def test_other_files_ignore_range(self):
        status, body, headers = self.call("crust.trade", "/", Range="bytes=0-1")
        self.assertEqual(status, 200)
        self.assertEqual(body, (SITE / "index.html").read_bytes())


if __name__ == "__main__":
    unittest.main()
