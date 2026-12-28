"""``nodo tunnel`` does not listen for an instance that runs on a peer (#879).

The local gateway relays only to its local instances. No instance, listener relay or
database of the host is used: each one is replaced.
"""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from src.commands import tunnel as tunnel_command
from src.database.sql_connection import SQLConnection
from src.utils import tunnel_registry as registry

ALIAS, TOKEN, PEER = "alias-of-the-child", "token-on-the-peer", "peer-id"


def _by_alias(self, alias, with_dead=False):
    return {"id": ALIAS, "token_delegation": TOKEN, "peer_id": PEER} if alias == ALIAS else None


def _by_token(self, token):
    return {"id": ALIAS, "token": TOKEN, "peer_id": PEER} if token == TOKEN else None


class TunnelToADelegatedInstanceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="nodo-tunnels-")
        self.addCleanup(directory.cleanup)
        for patcher in (
            patch.dict(os.environ, {registry.DIR_ENV: directory.name}),
            patch.object(SQLConnection, "get_delegated_instance_by_alias", _by_alias),
            patch.object(SQLConnection, "get_delegated_row", _by_token),
            patch.object(tunnel_command, "resolve_instance_token", return_value=None),
            patch.object(tunnel_command, "get_node_public_key_hex", return_value="self"),
            patch.object(tunnel_command.env_manager, "get_gateway_port", return_value=1),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        serve = patch.object(tunnel_command, "serve_tcp")
        self.serve = serve.start()
        self.addCleanup(serve.stop)

    def _tunnel(self, instance, **kwargs):
        output = io.StringIO()
        with redirect_stdout(output):
            ok = tunnel_command.tunnel(instance, 8080, as_json=True, **kwargs)
        return ok, json.loads(output.getvalue().splitlines()[0])

    def test_it_fails_before_it_listens_and_says_to_use_peer(self):
        for reference in (ALIAS, TOKEN):
            with self.subTest(reference=reference):
                ok, answer = self._tunnel(reference)

                self.assertFalse(ok)
                self.serve.assert_not_called()
                self.assertIn(f"nodo tunnel {TOKEN} 8080 --peer", answer["error"])
                self.assertIn(PEER, answer["error"])

    def test_with_peer_it_listens(self):
        ok, answer = self._tunnel(TOKEN, peer="10.0.0.1:8090")

        self.assertTrue(ok)
        self.serve.assert_called_once()
        self.assertEqual(answer["tunnel"]["token"], TOKEN)


if __name__ == "__main__":
    unittest.main()
