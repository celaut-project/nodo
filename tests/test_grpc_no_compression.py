"""The node does not accept and does not send compressed gRPC messages.

The server of gRPC decompresses a whole message before it examines the size of the message,
so a small compressed message makes the receiver hold a very large one. The options of
``grpc_transport.NO_COMPRESSION_OPTIONS`` permit only ``identity`` and stop the decompression.
"""
import ast
import gzip
import os
import socket
import ssl
import tempfile
import threading
import time
import unittest
import unittest.mock

IMPORT_ERROR = None
try:
    import grpc

    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src import serve
    from src.identity import grpc_transport, tls_identity
    from src.identity.node_identity import get_node_public_key_hex
    from src.routing import registry
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
_OPTION = "NO_COMPRESSION_OPTIONS"
#: The functions of ``grpc`` and of ``grpc.aio`` that make a server or a channel.
_MAKERS = {"server", "insecure_channel", "secure_channel"}
#: Many times the size of a message that a server accepts by default, so a test shows that
#: the refusal comes before the check of the size.
_LARGE = bytes(8 * 1024 * 1024)
#: What the peer below compresses. Its gzip form is small, so it arrives in one read.
_ANSWER = bytes(1024 * 1024)


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return ""
    return ".".join([node.id, *reversed(parts)])


class EveryServerAndChannelTests(unittest.TestCase):
    """A source check: a new server or channel without the option makes this test fail."""

    def test_each_server_and_channel_of_src_has_the_option(self):
        found, wrong = 0, []
        for folder, _, files in os.walk(_SRC):
            for name in files:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as f:
                    tree = ast.parse(f.read(), path)
                for node in ast.walk(tree):
                    where = f"{os.path.relpath(path, _SRC)}:{getattr(node, 'lineno', 0)}"
                    # An import by name would hide a call from the check below.
                    if isinstance(node, ast.ImportFrom) and node.module in ("grpc", "grpc.aio"):
                        if _MAKERS & {alias.name for alias in node.names} or any(
                                alias.name == "aio" for alias in node.names):
                            wrong.append(where)
                    if isinstance(node, ast.Import) and any(
                            alias.name.startswith("grpc") and alias.asname
                            for alias in node.names):
                        wrong.append(where)
                    if not isinstance(node, ast.Call):
                        continue
                    module, _, maker = _dotted(node.func).rpartition(".")
                    if module not in ("grpc", "grpc.aio") or maker not in _MAKERS:
                        continue
                    found += 1
                    options = [k.value for k in node.keywords if k.arg == "options"]
                    if not any(
                        _dotted(part).rpartition(".")[2] == _OPTION
                        for value in options for part in ast.walk(value)
                    ):
                        wrong.append(where)
        self.assertEqual(wrong, [])
        self.assertGreaterEqual(found, 3, "the check does not see the servers and channels")


def _echo_handler():
    return grpc.method_handlers_generic_handler("Echo", {
        "Echo": grpc.unary_unary_rpc_method_handler(lambda request, context: request),
    })


def _echo(channel, payload, **kwargs):
    return channel.unary_unary("/Echo/Echo")(payload, timeout=30, **kwargs)


def _frame(kind, flags, stream, body=b""):
    """A frame of HTTP/2 (RFC 9113, section 4.1)."""
    return (len(body).to_bytes(3, "big") + bytes([kind, flags])
            + stream.to_bytes(4, "big") + body)


def _header(name, value):
    """A field of HPACK as a literal that is not indexed (RFC 7541, section 6.2.2)."""
    return b"\x00" + bytes([len(name)]) + name + bytes([len(value)]) + value


def _answer_compressed(context, connection, pause):
    data, settings, headers, end_stream = 0, 4, 1, 0x1
    end_headers, ack = 0x4, 0x1
    try:
        with context.wrap_socket(connection, server_side=True) as tls:
            stream = tls.makefile("rb")
            stream.read(24)  # The preface of the client.
            tls.sendall(_frame(settings, 0, 0))
            while True:
                head = stream.read(9)
                if len(head) < 9:
                    return
                stream.read(int.from_bytes(head[:3], "big"))
                kind, flags, number = head[3], head[4], int.from_bytes(head[5:], "big")
                if kind == settings and not flags & ack:
                    tls.sendall(_frame(settings, ack, 0))
                if kind == data and flags & end_stream:
                    message = gzip.compress(_ANSWER)
                    head = _frame(headers, end_headers, number,
                                  _header(b":status", b"200")
                                  + _header(b"content-type", b"application/grpc")
                                  + _header(b"grpc-encoding", b"gzip"))
                    # The first byte is the Compressed-Flag of the message.
                    rest = (_frame(data, 0, number,
                                   b"\x01" + len(message).to_bytes(4, "big") + message)
                            + _frame(headers, end_headers | end_stream, number,
                                     _header(b"grpc-status", b"0")))
                    if pause:
                        tls.sendall(head)
                        time.sleep(pause)
                        tls.sendall(rest)
                    else:
                        tls.sendall(head + rest)
    except OSError:
        return


def _raw_call(port, encoding, compressed=False):
    """One call of Echo with the header grpc-encoding. Returns the grpc-status, as bytes."""
    data, settings, headers, end_stream, end_headers = 0, 4, 1, 0x1, 0x4
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.set_alpn_protocols(["h2"])
    message = gzip.compress(b"ping") if compressed else b"ping"
    received = b""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as plain, \
            context.wrap_socket(plain) as tls:
        tls.sendall(
            b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + _frame(settings, 0, 0)
            # 0x83 and 0x86 are ":method: POST" and ":scheme: http" (RFC 7541, appendix A).
            + _frame(headers, end_headers, 1,
                     b"\x83\x86" + _header(b":path", b"/Echo/Echo")
                     + _header(b":authority", b"node") + _header(b"te", b"trailers")
                     + _header(b"content-type", b"application/grpc")
                     + _header(b"grpc-encoding", encoding))
            + _frame(data, end_stream, 1,
                     bytes([compressed]) + len(message).to_bytes(4, "big") + message))
        while True:
            # The server of gRPC writes this field as a literal with no Huffman code:
            # the name, one byte of length and the value.
            _, _, value = received.partition(b"grpc-status")
            if value and len(value) > value[0]:
                return value[1:1 + value[0]]
            chunk = tls.recv(65536)
            if not chunk:
                return None
            received += chunk


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CompressedMessageTests(unittest.TestCase):
    def assert_refused(self, call):
        with self.assertRaises(grpc.RpcError) as raised:
            call()
        self.assertEqual(raised.exception.code(), grpc.StatusCode.UNIMPLEMENTED)
        self.assertIn("is disabled", raised.exception.details())

    def _onion_server(self, handler):
        """The port of the onion server of the node, with ``handler`` beside the gateway."""
        real_server = grpc.server
        made = []

        def server(*args, **kwargs):
            made.append(real_server(*args, **kwargs))
            made[-1].add_generic_rpc_handlers((handler,))
            return made[-1]

        with unittest.mock.patch.object(serve, "announce_onion", return_value=True), \
                unittest.mock.patch.object(serve.grpc, "server", server), \
                unittest.mock.patch.object(registry.TOR, "configure_onion",
                                           return_value="x.onion") as configure:
            onion = serve._start_onion_server(8090)
        self.assertIsNotNone(onion)
        self.addCleanup(lambda: onion.stop(0).wait())
        return configure.call_args.args[1]

    def test_the_onion_server_refuses_a_compressed_request(self):
        # An echo: the answer shows that the request arrived.
        port = self._onion_server(_echo_handler())

        # A caller of its own: it has no option, so it can compress.
        certificate = tls_identity.certificate_and_key()[0]
        with grpc.secure_channel(
            f"127.0.0.1:{port}", grpc.ssl_channel_credentials(certificate),
            options=(("grpc.ssl_target_name_override", tls_identity.TLS_SERVER_NAME),),
        ) as channel:
            self.assertEqual(_echo(channel, b"ping"), b"ping")
            for algorithm in (grpc.Compression.Gzip, grpc.Compression.Deflate):
                self.assert_refused(
                    lambda: _echo(channel, _LARGE, compression=algorithm))

    def test_no_method_runs_for_an_encoding_other_than_identity(self):
        """gRPC has no client for most of these values, so the test writes the frames of
        HTTP/2 itself. The status is not the same for all of them."""
        calls = []

        def answer(request, context):
            calls.append(request)
            return request

        port = self._onion_server(grpc.method_handlers_generic_handler(
            "Echo", {"Echo": grpc.unary_unary_rpc_method_handler(answer)}))
        self.assertEqual(_raw_call(port, b"identity"), b"0")
        self.assertEqual(calls, [b"ping"])
        del calls[:]
        for encoding in (b"gzip", b"deflate", b"br", b"snappy", b"zstd", b"GZIP", b""):
            for compressed in (False, True):
                with self.subTest(encoding=encoding, compressed=compressed):
                    self.assertNotIn(_raw_call(port, encoding, compressed), (None, b"0"))
        self.assertEqual(calls, [])

    def _channel_to_compressing_peer(self, pause):
        channel = grpc_transport.node_channel(
            self._compressing_peer(pause), expected_peer_id=get_node_public_key_hex())
        self.addCleanup(channel.close)
        return channel

    # A peer can ignore that the channel accepts only ``identity``. The server of gRPC does
    # not, so the peer of the next two tests writes the frames of HTTP/2 itself.

    def test_a_channel_of_the_node_refuses_a_compressed_answer(self):
        channel = self._channel_to_compressing_peer(pause=0.3)
        self.assert_refused(lambda: _echo(channel, b"ping"))

    def test_a_channel_of_the_node_does_not_decompress_an_answer(self):
        """The message and the status arrive together, so the refusal can come too late.
        The message must not be decompressed in that case."""
        channel = self._channel_to_compressing_peer(pause=0)
        try:
            answer = _echo(channel, b"ping")
        except grpc.RpcError as e:
            self.assertEqual(e.code(), grpc.StatusCode.UNIMPLEMENTED)
        else:
            self.assertEqual(gzip.decompress(answer), _ANSWER)

    def _compressing_peer(self, pause):
        """A TLS peer with the certificate of this node, which answers each call with a
        gzip message, ``pause`` seconds after the headers. Returns its address."""
        certificate, key = tls_identity.certificate_and_key()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        pem = os.path.join(folder.name, "peer.pem")
        with open(pem, "wb") as f:
            f.write(certificate + b"\n" + key)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(pem)
        context.set_alpn_protocols(["h2"])
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)

        def accept():
            # The channel reads the certificate on one connection and calls on the next.
            while True:
                try:
                    connection, _ = listener.accept()
                except OSError:
                    return
                threading.Thread(
                    target=_answer_compressed, args=(context, connection, pause), daemon=True,
                ).start()

        threading.Thread(target=accept, daemon=True).start()
        return f"127.0.0.1:{listener.getsockname()[1]}"


if __name__ == "__main__":
    unittest.main()
