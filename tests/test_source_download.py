"""`source_download.download_to_file` -- the capped, guarded download of a service source.

The paths that a service or a peer can trigger (`maintain.check_wanted_service`) download
from a URL that a public registry gave. The tests serve from 127.0.0.1, which the guard
refuses, so they patch `address_is_allowed` and test the guard on its own.
"""
import http.server
import os
import socket
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from src.core_services import source_download as sd
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    sd = None  # type: ignore[assignment]

MIB = 1 << 20


class _Handler(http.server.BaseHTTPRequestHandler):
    """Serves what `server.routes` says: path -> (status, headers, body or a generator)."""

    def log_message(self, *args):  # keep the test output quiet
        pass

    def do_GET(self):
        self.server.requests.append((self.path, dict(self.headers)))
        status, headers, body = self.server.routes.get(self.path, (404, {}, b"not found"))
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        if isinstance(body, (bytes, bytearray)):
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:  # no Content-Length: the connection closing ends the body
            self.send_header("Connection", "close")
            self.end_headers()
            for chunk in body:
                self.wfile.write(chunk)
        self.close_connection = True


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DownloadToFileTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="nodo-source-download-")
        self.addCleanup(self._tmp.cleanup)
        self.dest = os.path.join(self._tmp.name, "out.bee")
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.routes = {}
        self.server.requests = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        patcher = patch.object(sd, "address_is_allowed", lambda address: address == "127.0.0.1")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _read(self):
        with open(self.dest, "rb") as f:
            return f.read()

    def test_a_celaut_bee_url_is_the_file(self):
        self.server.routes["/s.celaut.bee"] = (200, {}, b"\x00\x01binary")

        written = sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=0)

        self.assertEqual(self._read(), b"\x00\x01binary")
        self.assertEqual(written, 8)

    def test_a_url_with_other_binary_content_is_the_file_too(self):
        self.server.routes["/download"] = (200, {}, b"\xff\xfe\x00 not text")

        sd.download_to_file(f"{self.base}/download", self.dest, max_bytes=0)

        self.assertEqual(self._read(), b"\xff\xfe\x00 not text")

    def test_a_manifest_of_two_parts_is_joined_in_order(self):
        self.server.routes["/manifest"] = (
            200, {}, f"{self.base}/p1\n\n{self.base}/p2\n".encode()
        )
        self.server.routes["/p1"] = (200, {}, b"AAAA")
        self.server.routes["/p2"] = (200, {}, b"BB")

        written = sd.download_to_file(f"{self.base}/manifest", self.dest, max_bytes=0)

        self.assertEqual(self._read(), b"AAAABB")
        self.assertEqual(written, 6)

    def test_the_limit_is_for_all_the_parts_together(self):
        self.server.routes["/manifest"] = (200, {}, f"{self.base}/p1\n{self.base}/p2".encode())
        self.server.routes["/p1"] = (200, {}, b"A" * 600)
        self.server.routes["/p2"] = (200, {}, b"B" * 600)

        with self.assertRaises(sd.SourceDownloadError):
            sd.download_to_file(f"{self.base}/manifest", self.dest, max_bytes=1000)

    def test_a_declared_length_over_the_limit_is_refused_before_reading(self):
        self.server.routes["/big.celaut.bee"] = (200, {}, b"A" * 2000)

        with self.assertRaises(sd.SourceDownloadError) as caught:
            sd.download_to_file(f"{self.base}/big.celaut.bee", self.dest, max_bytes=1000)

        self.assertIn("larger than the limit", str(caught.exception))
        self.assertEqual(self._read(), b"")  # nothing of it was written

    def test_a_declared_length_is_ascii_digits(self):
        """``1*DIGIT`` (RFC 9110 8.6). ``str.isdigit`` took ``"\u00b2"``, a byte that a
        header can carry, and ``int`` then raised on it."""
        def declared(value):
            headers = {} if value is None else {"Content-Length": value}
            return sd._declared_length(SimpleNamespace(headers=headers))

        self.assertEqual(declared("12"), 12)
        self.assertEqual(declared("0012"), 12)
        self.assertEqual(declared("0"), 0)
        self.assertEqual(declared("000"), 0)
        self.assertEqual(declared("9" * 5000), int("9" * 2500) * 10 ** 2500 + int("9" * 2500))
        for value in (None, "", "\u00b2", "\u0661\u0662", "+12", "-1", " 12", "1_2", "1.0", "0x10"):
            with self.subTest(value=value):
                self.assertIsNone(declared(value))

    def test_a_body_that_does_not_say_its_length_is_cut_at_the_limit(self):
        def endless():
            for _ in range(100):
                yield b"A" * 100

        self.server.routes["/s.celaut.bee"] = (200, {}, endless())

        with self.assertRaises(sd.SourceDownloadError):
            sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=1000)

        self.assertLessEqual(len(self._read()), 1000 + sd.CHUNK_BYTES)

    def test_zero_is_no_limit(self):
        self.server.routes["/s.celaut.bee"] = (200, {}, b"A" * (3 * MIB))

        self.assertEqual(
            sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=0), 3 * MIB
        )

    def test_a_redirect_to_a_host_that_is_not_allowed_is_refused(self):
        self.server.routes["/s.celaut.bee"] = (
            302, {"Location": f"http://127.0.0.2:{self.server.server_address[1]}/x"}, b""
        )

        with self.assertRaises(sd.SourceDownloadError) as caught:
            sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=0)

        self.assertIn("not a public host", str(caught.exception))

    def test_a_redirect_to_an_allowed_host_is_followed(self):
        self.server.routes["/s.celaut.bee"] = (302, {"Location": "/real.celaut.bee"}, b"")
        self.server.routes["/real.celaut.bee"] = (200, {}, b"payload")

        sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=0)

        self.assertEqual(self._read(), b"payload")

    def test_a_loop_of_redirects_ends(self):
        self.server.routes["/a.celaut.bee"] = (302, {"Location": "/a.celaut.bee"}, b"")

        with self.assertRaises(sd.SourceDownloadError) as caught:
            sd.download_to_file(f"{self.base}/a.celaut.bee", self.dest, max_bytes=0)

        self.assertIn("redirects", str(caught.exception))
        self.assertEqual(len(self.server.requests), sd.MAX_REDIRECTS + 1)

    def test_only_http_and_https(self):
        for url in ("file:///etc/passwd", "ftp://127.0.0.1/s.celaut.bee", "gopher://x/y"):
            with self.assertRaises(sd.SourceDownloadError):
                sd.download_to_file(url, self.dest, max_bytes=0)

    def test_an_error_status_is_an_error(self):
        with self.assertRaises(sd.SourceDownloadError) as caught:
            sd.download_to_file(f"{self.base}/missing.celaut.bee", self.dest, max_bytes=0)

        self.assertIn("404", str(caught.exception))

    def test_no_credentials_are_sent(self):
        self.server.routes["/s.celaut.bee"] = (200, {}, b"x")

        sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=0)

        sent = {k.lower() for k in self.server.requests[0][1]}
        self.assertFalse(sent & {"authorization", "cookie"})

    def test_an_unreachable_source_is_an_error_and_not_an_exception_of_requests(self):
        with self.assertRaises(sd.SourceDownloadError):
            sd.download_to_file("http://127.0.0.1:1/s.celaut.bee", self.dest, max_bytes=0, timeout_s=2)

    def test_a_body_that_ends_before_its_content_length_is_an_error(self):
        self.server.routes["/s.celaut.bee"] = (200, {"Content-Length": "100"}, [b"x" * 12])
        with self.assertRaises(sd.SourceDownloadError) as caught:
            sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=0)
        self.assertIn("88 bytes before the end", str(caught.exception))

    # N10 of the audit.

    def test_a_body_in_another_encoding_is_refused(self):
        # It asks for identity; a gzip body of 1 MiB was a file of 1 GiB on the disk.
        self.server.routes["/s.celaut.bee"] = (200, {"Content-Encoding": "gzip"}, b"\x1f\x8b" + b"x" * 100)
        with self.assertRaises(sd.SourceDownloadError) as caught:
            sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=0)
        self.assertIn("Content-Encoding 'gzip'", str(caught.exception))
        self.assertEqual(self._read(), b"")

    def test_a_download_needs_room_on_the_disk(self):
        self.server.routes["/s.celaut.bee"] = (200, {}, b"x" * 1000)
        usage = sd.shutil.disk_usage(self._tmp.name)
        full = usage._replace(free=sd.FREE_DISK_RESERVE_BYTES + 1500)
        with patch.object(sd.shutil, "disk_usage", return_value=full):
            with self.assertRaises(sd.SourceDownloadError) as caught:
                sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=0)
        self.assertIn("not enough free disk", str(caught.exception))
        self.assertEqual(self._read(), b"")

    def test_a_body_with_no_length_needs_room_for_what_the_limit_allows(self):
        self.server.routes["/s.celaut.bee"] = (200, {}, [b"x" * 1000])  # a list: no Content-Length, and it can be served twice
        usage = sd.shutil.disk_usage(self._tmp.name)
        with patch.object(sd.shutil, "disk_usage", return_value=usage._replace(free=sd.FREE_DISK_RESERVE_BYTES + 5 * MIB)):
            with self.assertRaises(sd.SourceDownloadError):
                sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=10 * MIB)
            self.assertEqual(sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=2 * MIB), 1000)

    # N1 of the audit: two URL parsers that do not agree on the host.

    def _refused_with_no_request(self, url):
        with self.assertRaises(sd.SourceDownloadError) as caught:
            sd.download_to_file(url, self.dest, max_bytes=0)
        self.assertIn("refused", str(caught.exception))
        return caught.exception

    def test_a_backslash_before_an_at_sign_does_not_reach_the_host_before_it(self):
        # urlsplit reads the host example.com here; urllib3 and requests read 127.0.0.1.
        self.server.routes["/%5C@example.com/x.celaut.bee"] = (200, {}, b"INTERNAL")
        with patch.object(sd, "address_is_allowed", lambda address: True):
            self._refused_with_no_request(
                f"http://127.0.0.1:{self.server.server_address[1]}\\@example.com/x.celaut.bee"
            )
        self.assertEqual(self.server.requests, [])

    def test_the_same_url_in_a_redirect_is_refused(self):
        port = self.server.server_address[1]
        self.server.routes["/s.celaut.bee"] = (
            302, {"Location": f"http://127.0.0.2:{port}\\@example.com/x.celaut.bee"}, b""
        )
        self._refused_with_no_request(f"{self.base}/s.celaut.bee")
        self.assertEqual([path for path, _ in self.server.requests], ["/s.celaut.bee"])

    def test_a_user_or_a_password_in_the_url_is_refused(self):
        for url in (
            f"http://user@127.0.0.1:{self.server.server_address[1]}/s.celaut.bee",
            f"http://user:pw@127.0.0.1:{self.server.server_address[1]}/s.celaut.bee",
            f"http://example.com@127.0.0.1:{self.server.server_address[1]}/s.celaut.bee",
        ):
            self._refused_with_no_request(url)
        self.assertEqual(self.server.requests, [])

    def test_the_name_is_resolved_once_and_the_checked_address_is_used(self):
        # A name that answers 127.0.0.1 (allowed in these tests) and then another address:
        # the request goes to the address that was checked, and the name is not asked again.
        self.server.routes["/s.celaut.bee"] = (200, {}, b"payload")
        real = sd.socket.getaddrinfo
        lookups = []

        def rebinding(host, *args, **kwargs):
            if host == "rebind.example":
                lookups.append(host)
                return real("127.0.0.1" if len(lookups) == 1 else "10.255.255.1", *args, **kwargs)
            return real(host, *args, **kwargs)

        with patch.object(sd.socket, "getaddrinfo", side_effect=rebinding):
            sd.download_to_file(
                f"http://rebind.example:{self.server.server_address[1]}/s.celaut.bee",
                self.dest, max_bytes=0, timeout_s=5,
            )

        self.assertEqual(self._read(), b"payload")
        self.assertEqual(lookups, ["rebind.example"])
        self.assertEqual(self.server.requests[0][1].get("Host"), f"rebind.example:{self.server.server_address[1]}")

    def test_no_netrc_and_no_proxy_of_the_environment_are_used(self):
        # N7 of the audit: requests read ~/.netrc and the *_PROXY variables.
        self.server.routes["/s.celaut.bee"] = (200, {}, b"x")
        home = os.path.join(self._tmp.name, "home")
        os.makedirs(home)
        with open(os.path.join(home, ".netrc"), "w") as f:
            f.write("default login op password s3cret\n")
        os.chmod(os.path.join(home, ".netrc"), 0o600)
        proxy = "http://10.255.255.1:3128"
        with patch.dict(os.environ, {"HOME": home, "HTTP_PROXY": proxy, "http_proxy": proxy, "ALL_PROXY": proxy}):
            sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=0, timeout_s=5)

        self.assertEqual(self._read(), b"x")
        self.assertNotIn("authorization", {k.lower() for k in self.server.requests[0][1]})


def _drip(byte_every_s: float, count: int):
    for _ in range(count):
        yield b"x"
        time.sleep(byte_every_s)


class _RawServer:
    """A TCP server on 127.0.0.1 that sends ``data`` one byte every ``every_s`` seconds,
    whatever the request is (a source that is slow in its headers)."""

    def __init__(self, data: bytes, every_s: float):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, args=(data, every_s), daemon=True).start()

    def _serve(self, data, every_s):
        try:
            conn, _ = self.sock.accept()
            conn.recv(65536)
            for i in range(len(data)):
                conn.sendall(data[i:i + 1])
                time.sleep(every_s)
        except OSError:
            pass

    def close(self):
        self.sock.close()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LimitsTests(unittest.TestCase):
    """Audit F2: the timeout is for each read, so a source that sends a byte before each
    timeout held the download (and the manager thread) for as long as it wanted."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="nodo-source-limits-")
        self.addCleanup(self._tmp.cleanup)
        self.dest = os.path.join(self._tmp.name, "out.bee")
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.daemon_threads = True
        self.server.routes = {}
        self.server.requests = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        patcher = patch.object(sd, "address_is_allowed", lambda address: address == "127.0.0.1")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _timed(self, url, limits, timeout_s=3):
        start = time.monotonic()
        with self.assertRaises(sd.SourceDownloadError) as caught:
            sd.download_to_file(url, self.dest, max_bytes=0, timeout_s=timeout_s, limits=limits)
        return str(caught.exception), time.monotonic() - start

    def test_a_body_that_drips_ends_at_the_deadline(self):
        # One byte every 0.2 s, for 60 s; the timeout of each read (3 s) is never reached.
        self.server.routes["/s.celaut.bee"] = (200, {}, _drip(0.2, 300))
        message, took = self._timed(f"{self.base}/s.celaut.bee", sd.Limits(deadline_s=1.5))
        self.assertIn("1.5 seconds", message)
        self.assertLess(took, 4)

    def test_headers_that_drip_end_at_the_deadline(self):
        raw = _RawServer(b"HTTP/1.1 200 OK\r\n" + b"X-Slow: " + b"y" * 4000, every_s=0.05)
        self.addCleanup(raw.close)
        message, took = self._timed(f"http://127.0.0.1:{raw.port}/s.celaut.bee", sd.Limits(deadline_s=1.5))
        self.assertIn("1.5 seconds", message)
        self.assertLess(took, 4)

    def test_the_deadline_is_for_all_the_parts_together(self):
        self.server.routes["/m"] = (200, {}, f"{self.base}/p1\n{self.base}/p2\n".encode())
        self.server.routes["/p1"] = (200, {}, _drip(0.1, 8))  # about 0.8 s
        self.server.routes["/p2"] = (200, {}, _drip(0.1, 8))
        message, took = self._timed(f"{self.base}/m", sd.Limits(deadline_s=1.2))
        self.assertIn("seconds", message)
        self.assertLess(took, 3)

    def test_a_body_that_is_too_slow_is_given_up_after_the_timeout(self):
        # 5 bytes each second against a minimum of 1 KiB each second; the timeout is 1 s.
        self.server.routes["/s.celaut.bee"] = (200, {}, _drip(0.2, 300))
        message, took = self._timed(
            f"{self.base}/s.celaut.bee", sd.Limits(min_bytes_per_s=1024), timeout_s=1
        )
        self.assertIn("too slow", message)
        self.assertLess(took, 4)

    def test_a_download_within_the_limits_is_whole(self):
        self.server.routes["/s.celaut.bee"] = (200, {}, b"z" * (3 * MIB))
        sd.download_to_file(
            f"{self.base}/s.celaut.bee", self.dest, max_bytes=0, timeout_s=5,
            limits=sd.Limits(deadline_s=30, min_bytes_per_s=1024),
        )
        with open(self.dest, "rb") as f:
            self.assertEqual(len(f.read()), 3 * MIB)

    # Audit N4: one manifest of a made-up id made 4096 GETs to a site that is not a source.

    def test_a_manifest_with_more_parts_than_the_limit_is_refused_before_any_part(self):
        self.server.routes["/m"] = (200, {}, "".join(f"{self.base}/p{i}\n" for i in range(4096)).encode())
        message, _ = self._timed(f"{self.base}/m", sd.Limits())
        self.assertIn(f"more than {sd.MAX_PARTS} parts", message)
        self.assertEqual([path for path, _ in self.server.requests], ["/m"])

    def test_the_requests_to_one_host_have_a_limit(self):
        self.server.routes["/m"] = (200, {}, "".join(f"{self.base}/p{i}\n" for i in range(10)).encode())
        for i in range(10):
            self.server.routes[f"/p{i}"] = (200, {}, b"x")
        message, _ = self._timed(f"{self.base}/m", sd.Limits(max_requests_per_host=5))
        self.assertIn("more than 5 requests to 127.0.0.1", message)
        self.assertEqual(len(self.server.requests), 5)

    def test_redirects_count_against_the_limit_of_the_host(self):
        self.server.routes["/a.celaut.bee"] = (302, {"Location": "/b.celaut.bee"}, b"")
        self.server.routes["/b.celaut.bee"] = (302, {"Location": "/c.celaut.bee"}, b"")
        self.server.routes["/c.celaut.bee"] = (200, {}, b"x")
        message, _ = self._timed(f"{self.base}/a.celaut.bee", sd.Limits(max_requests_per_host=2))
        self.assertIn("more than 2 requests", message)

    def test_the_hosts_of_one_service_have_a_limit(self):
        limits = sd.Limits(max_hosts=2)
        limits.request("a.example")
        limits.request("b.example")
        limits.request("a.example")
        with self.assertRaises(sd.SourceDownloadError) as caught:
            limits.request("c.example")
        self.assertIn("more than 2 hosts", str(caught.exception))
        self.assertEqual(limits.requests, {"a.example": 2, "b.example": 1})

    def test_no_limits_is_the_old_behaviour(self):
        self.server.routes["/s.celaut.bee"] = (200, {}, _drip(0.01, 20))
        self.assertEqual(sd.download_to_file(f"{self.base}/s.celaut.bee", self.dest, max_bytes=0), 20)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ParseSourceURLTests(unittest.TestCase):
    def test_a_plain_url(self):
        self.assertEqual(
            sd.parse_source_url("https://Example.COM/a/b.celaut.bee?x=1#frag"),
            ("https", "example.com", 443, "/a/b.celaut.bee?x=1"),
        )
        self.assertEqual(sd.parse_source_url("http://[2606:4700::1]:8080/m"), ("http", "2606:4700::1", 8080, "/m"))
        self.assertEqual(sd.parse_source_url("http://h"), ("http", "h", 80, "/"))

    def test_urls_that_two_parsers_could_read_in_two_ways_are_refused(self):
        for url in (
            "http://127.0.0.1:9053\\@example.com/x.celaut.bee",
            "http://example.com\\.127.0.0.1/x",
            "http://u@example.com/x",
            "http://:@example.com/x",
            "http://example.com /x",
            "http://example.com/a\tb",
            "http://ex\u00e4mple.com/x",
            "http://example.com:99999/x",
            "http://example.com:80:80/x",
            "http://[::1%25eth0]/x",
            "http://exa%6dple.com/x",
            "ftp://example.com/x",
            "//example.com/x",
        ):
            with self.assertRaises(sd.SourceDownloadError, msg=url):
                sd.parse_source_url(url)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PublicHostTests(unittest.TestCase):
    def test_addresses_that_are_not_public_are_refused(self):
        for host in (
            "127.0.0.1", "127.1.2.3", "10.0.0.1", "172.16.5.4", "192.168.1.1",
            "169.254.169.254", "0.0.0.0", "100.64.0.1", "::1", "fe80::1", "fc00::1",
            "::ffff:127.0.0.1", "::ffff:10.0.0.1",
        ):
            self.assertFalse(sd.is_public_host(host), host)

    def test_a_public_address_is_allowed(self):
        self.assertTrue(sd.is_public_host("8.8.8.8"))
        self.assertTrue(sd.is_public_host("2606:4700:4700::1111"))
        self.assertTrue(sd.is_public_address("64:ff9b::808:808"))  # NAT64 of 8.8.8.8

    def test_an_ipv4_address_inside_an_ipv6_one_is_judged_as_the_ipv4_address(self):
        # Audit N9: on a NAT64 network, 64:ff9b::a9fe:a9fe is 169.254.169.254.
        for address in (
            "64:ff9b::a9fe:a9fe", "64:ff9b::7f00:1", "64:ff9b::a00:1", "64:ff9b::c0a8:101",
            "64:ff9b:1::808:808", "::127.0.0.1", "::a9fe:a9fe", "::", "2002:7f00:1::1",
            "2002:a9fe:a9fe::1",
        ):
            self.assertFalse(sd.is_public_address(address), address)

    def test_a_multicast_address_is_refused(self):
        for address in ("224.0.0.1", "239.255.255.250", "233.252.0.1", "ff02::1", "ff0e::1"):
            self.assertFalse(sd.is_public_address(address), address)

    def test_a_name_that_does_not_resolve_is_refused(self):
        self.assertFalse(sd.is_public_host("name.that.does.not.exist.invalid"))

    def test_one_address_that_is_not_public_is_enough_to_refuse_a_name(self):
        answers = [(2, 1, 6, "", ("8.8.8.8", 0)), (2, 1, 6, "", ("10.0.0.5", 0))]
        with patch.object(sd.socket, "getaddrinfo", return_value=answers):
            self.assertFalse(sd.is_public_host("both.example"))


if __name__ == "__main__":
    unittest.main()
