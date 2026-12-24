"""The large bodies of ``nodo pack`` and ``nodo download`` go through files, not through
one buffer in memory."""
import io
import os
import tempfile
import tracemalloc
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.config_bootstrap import load_example_config
from tests.own_process import in_own_process

load_example_config()

import requests  # noqa: E402

from src.commands import import_bee as import_bee_module  # noqa: E402
from src.commands.packer.zip_with_dockerfile import pack as pack_mod  # noqa: E402
from src.commands.packer.zip_with_dockerfile import packer_service_client  # noqa: E402
from src.commands.publisher import publisher  # noqa: E402


class _Response:
    """A streamed answer. ``content`` would read the whole body into memory."""

    def __init__(self, pieces, status_code=200, headers=None):
        self.pieces = pieces
        self.status_code = status_code
        self.headers = headers or {}
        self.text = "an error"

    @property
    def content(self):
        raise AssertionError("the whole body was read into memory")

    def iter_content(self, size):
        for piece in self.pieces:
            if isinstance(piece, Exception):
                raise piece
            yield piece

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


MB = 1024 * 1024


def _pieces(count):
    """``count`` pieces of 1 MB, each made when the reader asks for it."""
    return (bytes([1 + i % 200]) * MB for i in range(count))


def _peak(action):
    tracemalloc.start()
    try:
        action()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def _settings(target):
    return {"output_dir": target, "token": "", "timeout_s": 5, "max_retry": 2,
            "backoff_s": 0, "keep_artifacts": True, "auto_import": False}


class DownloadTests(unittest.TestCase):

    def _download(self, url, bodies):
        calls = []

        def request(method, url, **kwargs):
            self.assertTrue(kwargs["stream"])
            calls.append(url)
            return bodies[url].pop(0)

        with tempfile.TemporaryDirectory() as target, \
                patch.object(publisher, "_get_publisher_settings",
                             return_value=_settings(target)), \
                patch.object(publisher.requests, "request", side_effect=request), \
                redirect_stdout(io.StringIO()):
            try:
                result = publisher.download_from_manifest_url(url)
            except Exception as error:
                self.assertEqual(list(Path(target).iterdir()), [])
                return error, calls
            return Path(result["output_path"]).read_bytes(), calls

    def test_an_artifact_is_written_piece_by_piece(self):
        url = "https://h/a/x.celaut.bee"
        data, calls = self._download(url, {url: [_Response([b"ab", b"cd"])]})

        self.assertEqual(data, b"abcd")
        self.assertEqual(calls, [url])

    def test_parts_are_joined_and_a_part_that_stops_starts_again(self):
        url = "https://h/a/manifest"
        data, calls = self._download(url, {
            url: [_Response([b"https://h/1\nhtt", b"ps://h/2\n"])],
            "https://h/1": [_Response([b"one "])],
            "https://h/2": [_Response([b"half", requests.exceptions.ChunkedEncodingError("cut")]),
                            _Response([b"two"])],
        })

        self.assertEqual(data, b"one two")
        self.assertEqual(calls, [url, "https://h/1", "https://h/2", "https://h/2"])

    def test_a_body_that_is_not_text_is_the_artifact(self):
        url = "https://h/a/manifest"
        data, _ = self._download(url, {url: [_Response([b"\xff\x00", b"binary"])]})

        self.assertEqual(data, b"\xff\x00binary")

    def test_a_download_that_fails_leaves_no_file(self):
        url = "https://h/a/manifest"
        for response in (_Response([], status_code=404), _Response([b"\n"])):
            error, _ = self._download(url, {url: [response]})
            self.assertIsInstance(error, publisher.PublisherError)


class MemoryPeakTests(unittest.TestCase):
    """The peak of the memory of Python does not grow with the size of the body."""

    SIZE = 64  # MB

    @in_own_process
    def test_a_download_of_an_artifact_and_of_parts(self):
        for url, bodies in (
                ("https://h/a/x.celaut.bee",
                 {"https://h/a/x.celaut.bee": _pieces(self.SIZE)}),
                ("https://h/a/manifest",
                 {"https://h/a/manifest": [b"https://h/1\nhttps://h/2\n"],
                  "https://h/1": _pieces(self.SIZE // 2),
                  "https://h/2": _pieces(self.SIZE // 2)})):
            sizes = []

            def download():
                with patch.object(publisher.requests, "request",
                                  side_effect=lambda method, url, **k: _Response(bodies[url])):
                    result = publisher.download_from_manifest_url(url)
                sizes.append(os.path.getsize(result["output_path"]))

            with self.subTest(url), tempfile.TemporaryDirectory() as target, \
                    patch.object(publisher, "_get_publisher_settings",
                                 return_value=_settings(target)), \
                    redirect_stdout(io.StringIO()):
                self.assertLess(_peak(download), 8 * MB)
                self.assertEqual(sizes, [self.SIZE * MB])

    @in_own_process
    def test_the_answer_of_the_packer(self):
        results = []
        peak = _peak(lambda: results.append(
            PackTests._pack(self, _Response(_pieces(self.SIZE)), read=os.path.getsize)))

        self.assertEqual(results[0][1], [self.SIZE * MB])
        self.assertLess(peak, 8 * MB)

    @in_own_process
    def test_the_upload_of_a_dependency(self):
        sent = []

        def urlopen(request, timeout):
            sent.append(sum(len(p) for p in iter(lambda: request.data.read(MB), b"")))
            return io.BytesIO(b"{}")

        with tempfile.TemporaryDirectory() as root:
            services = Path(root) / "services"
            services.mkdir()
            with (services / "dep").open("wb") as f:
                for _ in range(self.SIZE):
                    f.write(os.urandom(MB))  # gzip cannot make it small.
            Path(root, "pack_config.json").write_text('{"dependencies": ["dep"]}')
            with patch.object(packer_service_client, "dependency_present", return_value=False), \
                    patch.object(packer_service_client, "scratch_dir", return_value=root), \
                    patch.object(packer_service_client.urllib.request, "urlopen",
                                 side_effect=urlopen):
                peak = _peak(lambda: packer_service_client.resolve_and_upload_dependencies(
                    root, "http://p", services_dir=str(services), metadata_dir=root,
                    blocks_dir=root, get_id_fn=lambda dependency: dependency))

        self.assertGreater(sent[0], self.SIZE * MB)
        self.assertLess(peak, 8 * MB)


class PackTests(unittest.TestCase):

    def _pack(self, response, read=lambda path: Path(path).read_bytes()):
        imported = []

        def post(url, data=None, **kwargs):
            self.assertTrue(kwargs["stream"])
            return response

        def import_bee(path):
            imported.append(read(path))
            return "ab" * 32

        with tempfile.TemporaryDirectory() as project:
            zip_path = Path(project) / "project.zip"
            zip_path.write_bytes(b"zip")
            with patch.object(pack_mod, "_resolve_packer_endpoint", return_value="http://p"), \
                    patch.object(pack_mod, "_wait_for_packer_health", return_value=True), \
                    patch.object(pack_mod, "prepare_directory", return_value=(False, project)), \
                    patch.object(packer_service_client, "resolve_and_upload_dependencies",
                                 return_value={"uploaded": [], "already_present": []}), \
                    patch.object(pack_mod, "generate_service_zip", return_value=str(zip_path)), \
                    patch.object(import_bee_module, "import_bee", side_effect=import_bee), \
                    patch("requests.post", side_effect=post), \
                    redirect_stdout(io.StringIO()):
                return pack_mod._pack_via_service(project), imported

    def test_the_packed_service_is_written_piece_by_piece(self):
        result, imported = self._pack(_Response([b"be", b"e!"]))

        self.assertEqual(result, "ab" * 32)
        self.assertEqual(imported, [b"bee!"])

    def test_an_empty_answer_is_not_imported(self):
        self.assertEqual(self._pack(_Response([])), (None, []))


class DependencyUploadTests(unittest.TestCase):

    def test_the_bundle_goes_from_a_file_with_its_length(self):
        sent = {}

        def urlopen(request, timeout):
            sent["data"] = request.data.read()
            sent["length"] = request.get_header("Content-length")
            return io.BytesIO(b"{}")

        with tempfile.TemporaryDirectory() as root:
            services = Path(root) / "services"
            services.mkdir()
            (services / "dep").write_bytes(b"a service")
            Path(root, "pack_config.json").write_text('{"dependencies": ["dep"]}')
            with patch.object(packer_service_client, "dependency_present", return_value=False), \
                    patch.object(packer_service_client.urllib.request, "urlopen",
                                 side_effect=urlopen):
                summary = packer_service_client.resolve_and_upload_dependencies(
                    root, "http://p", services_dir=str(services), metadata_dir=root,
                    blocks_dir=root)

        self.assertEqual(summary["uploaded"], ["dep"])
        self.assertEqual(int(sent["length"]), len(sent["data"]))
        self.assertTrue(sent["data"].startswith(b"\x1f\x8b"))


if __name__ == "__main__":
    unittest.main()
