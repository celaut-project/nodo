"""`pow:<chain>` network resolution: reading `formal`, and picking peers from it.

No test touches the network or the clock. `requests.get` is replaced with a table
of canned answers keyed by path, so what is asserted is which requests would go
out, how each answer is read, and -- the part that matters -- which *shape* of peer
comes back, since the firewall's behaviour depends on it (one Instance per endpoint).

Two halves, matching the module: the parser, whose whole job is to refuse things;
and the resolver, whose whole job is to refuse peers.

Issue #78.
"""
import importlib.util
import json
import sys
import types
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()

    from protos import celaut_pb2 as celaut
    from src.identity.transport_stack import layer_descriptor
    from src.manager import pow_networks
    from src.utils import descriptor_blocks, descriptor_file, network_domain
    from tests import network_fixtures
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    celaut = None  # type: ignore[assignment]
    pow_networks = None  # type: ignore[assignment]


def _load_networks_module():
    """Load ``src/manager/networks.py`` from its file, with its db seam stubbed.

    Importing it by name pulls in ``src.database.sql_connection`` and therefore
    ``bee_rpc``/grpc, which these tests never touch and a minimal checkout does not
    have. Same device as ``tests/test_networks_ancestors.py``, and the stubs are
    removed immediately so no other test module sees them.
    """
    stubbed = ("src.database.sql_connection", "src.utils.utils")
    saved = {name: sys.modules.get(name) for name in stubbed}

    sql_stub = types.ModuleType("src.database.sql_connection")
    sql_stub.SQLConnection = type(
        "SQLConnection", (),
        # A node running no instances: `resolve_network` asks the registry for
        # local members of every non-PoW domain (#387), and these tests are
        # about the other sources.
        {"get_all_internal_containers_ids": lambda self: []},
    )
    utils_stub = types.ModuleType("src.utils.utils")
    utils_stub.load_service_outline = lambda service_hash: None
    sys.modules[stubbed[0]] = sql_stub
    sys.modules[stubbed[1]] = utils_stub
    try:
        path = Path(__file__).resolve().parents[1] / "src" / "manager" / "networks.py"
        spec = importlib.util.spec_from_file_location("networks_under_pow_test", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:  # pragma: no cover - environment-dependent
        return None
    finally:
        for name, previous in saved.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous


def _hash(name):
    """What ``network_discovery.ask_peer`` gives for a slot with the layer ``name``."""
    return descriptor_file.local_hash(layer_descriptor(name))


GENESIS = "b0244dfc267baca974a4caee06120321562784303a8a688976ae56170e4d175b"
BLOCK = "f35a8aa47ab6e950ba1a8cd10dc92bade42928dd985575d7fe46e759379690e0"
HEIGHT = 1000001
SCORE = 2749889727692749668352


def _formal(**overrides):
    """A ``formal`` in the shape every celaut component declares one: key=value lines.

    The four keys this module reads are written unprefixed for legibility and get the
    ``pow.`` here; every other keyword is passed through verbatim, which is how a test
    states a key from somebody else's vocabulary.
    """
    shorthand = ("block_id", "min_cumulative_difficulty", "min_height", "max_tip_age_s",
                 "rules", "first_block")
    if "chain" in overrides:
        # The chain is named by the id of the concept of its rules (pow.rules).
        chain = overrides.pop("chain")
        overrides["rules"] = (network_domain.rules_id(chain)
                              if chain in ("ergo", "bitcoin") else chain)
    document = {
        "pow.rules": network_domain.rules_id("ergo"),
        "pow.first_block": GENESIS,
        "pow.block_id": BLOCK,
        "pow.min_cumulative_difficulty": "1000",
    }
    document.update(
        {(f"pow.{key}" if key in shorthand else key): value
         for key, value in overrides.items()}
    )
    for key, value in list(document.items()):
        if value is None:
            del document[key]
    return _lines(document)


def _lines(document):
    """``key=value`` lines, unsorted, so the parser is never handed its own output."""
    return "\n".join(f"{key}={value}" for key, value in document.items()).encode("utf-8")


def _network(formal=None, tags=("pow:ergo",)):
    """A network of the kind proof-of-work, with the value ``formal``."""
    (tag,) = tags
    result = network_fixtures.network(tag)
    result.domain.value = formal if formal is not None else _formal()
    return result


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PowFormalParsingTests(unittest.TestCase):
    def test_a_well_formed_formal_parses_into_its_fields(self):
        requirement = pow_networks.parse_pow_formal(
            _formal(min_cumulative_difficulty="2749889727692749668352", min_height=1873000),
            tag="pow:ergo",
        )

        self.assertEqual(requirement.chain, "ergo")
        self.assertEqual(requirement.block_id, BLOCK)
        self.assertEqual(requirement.min_cumulative_difficulty, 2749889727692749668352)
        self.assertEqual(requirement.min_height, 1873000)
        self.assertIsNone(requirement.max_tip_age_s)

    def test_cumulative_work_survives_being_larger_than_a_double(self):
        """The value Ergo reports today already loses precision as a float.

        Carried as a decimal string and compared as an exact int, so a requirement
        and a peer's score one unit apart are one unit apart here too.
        """
        big = str(2 ** 71 + 1)
        requirement = pow_networks.parse_pow_formal(
            _formal(min_cumulative_difficulty=big), tag="pow:ergo"
        )

        self.assertEqual(requirement.min_cumulative_difficulty, 2 ** 71 + 1)
        self.assertNotEqual(float(big), requirement.min_cumulative_difficulty)

    def test_an_empty_formal_is_refused_rather_than_read_as_no_constraints(self):
        with self.assertRaises(pow_networks.PowFormalError):
            pow_networks.parse_pow_formal(b"", tag="pow:ergo")

    def test_an_unknown_key_is_refused(self):
        """The formal of the kind proof-of-work: "Another key is not valid."

        A key outside the vocabulary of the kind is refused, also inside the ``pow.``
        prefix, and the error names it.
        """
        with self.assertRaises(pow_networks.PowFormalError) as raised:
            pow_networks.parse_pow_formal(
                _formal(**{"publisher.note": "extra metadata", "pow.min_miners": "3"}),
                tag="pow:ergo",
            )
        self.assertIn("pow.min_miners", str(raised.exception))
        self.assertIn("publisher.note", str(raised.exception))

    def test_the_round_trip_gives_the_same_requirement(self):
        """A value that travelled through this node says what it came in saying."""
        requirement = pow_networks.parse_pow_formal(_formal(), tag="pow:ergo")
        canonical = pow_networks.canonical_formal(requirement)

        self.assertIn(b"pow.first_block=" + GENESIS.encode(), canonical)
        self.assertEqual(
            pow_networks.parse_pow_formal(canonical, tag="pow:ergo"), requirement
        )

    def test_there_is_no_version_key_to_get_wrong(self):
        """A version belongs to the vocabulary, which the formal of the kind names.

        So ``v`` is not required, and a value that carries it is refused: it is not a
        key of the kind.
        """
        without = pow_networks.parse_pow_formal(_formal(), tag="pow:ergo")
        self.assertEqual(without.chain, "ergo")
        self.assertEqual(without.extensions, {})

        with self.assertRaises(pow_networks.PowFormalError):
            pow_networks.parse_pow_formal(_formal(**{"v": "2"}), tag="pow:ergo")

    def test_the_unprefixed_keys_of_the_old_shape_are_not_this_vocabulary(self):
        """`chain=ergo` is somebody else's `chain`, not this module's: it is refused."""
        formal = _lines(
            {"chain": "ergo", "block_id": BLOCK, "min_cumulative_difficulty": "1000"}
        )

        with self.assertRaises(pow_networks.PowFormalError) as raised:
            pow_networks.parse_pow_formal(formal, tag="pow:ergo")

        self.assertIn("block_id", str(raised.exception))

    def test_protocol_and_peer_discovery_are_not_keys_of_this_body(self):
        """They are layers of `Service.Network.protocol`, not keys of the value: refused."""
        with self.assertRaises(pow_networks.PowFormalError) as raised:
            pow_networks.parse_pow_formal(
                _formal(**{"protocol": "pow/ergo-v1", "peerDiscovery": "environment_variable"}),
                tag="pow:ergo",
            )
        self.assertIn("peerDiscovery", str(raised.exception))

    def test_a_tag_and_a_chain_that_disagree_are_a_malformed_spec(self):
        """The tag is what the operator's policy vetted, so the two have to agree."""
        with self.assertRaises(pow_networks.PowFormalError) as raised:
            pow_networks.parse_pow_formal(_formal(chain="bitcoin"), tag="pow:ergo")

        self.assertIn("pow:ergo", str(raised.exception))

    def test_a_missing_required_field_is_named(self):
        formal = _lines({"pow.rules": network_domain.rules_id("ergo"),
                         "pow.first_block": GENESIS, "pow.block_id": BLOCK})

        with self.assertRaises(pow_networks.PowFormalError) as raised:
            pow_networks.parse_pow_formal(formal, tag="pow:ergo")

        self.assertIn("pow.min_cumulative_difficulty", str(raised.exception))

    def test_a_non_hex_block_id_is_refused(self):
        with self.assertRaises(pow_networks.PowFormalError):
            pow_networks.parse_pow_formal(_formal(block_id="not-a-block"), tag="pow:ergo")

    def test_a_negative_threshold_is_refused(self):
        with self.assertRaises(pow_networks.PowFormalError):
            pow_networks.parse_pow_formal(
                _formal(min_cumulative_difficulty="-1"), tag="pow:ergo"
            )

    def test_a_word_is_not_an_integer(self):
        with self.assertRaises(pow_networks.PowFormalError):
            pow_networks.parse_pow_formal(_formal(min_height="true"), tag="pow:ergo")

    def test_garbage_bytes_are_refused_rather_than_read(self):
        with self.assertRaises(pow_networks.PowFormalError):
            pow_networks.parse_pow_formal(b"\xff\xfe not a formal", tag="pow:ergo")

    def test_a_line_that_is_not_a_pair_is_refused(self):
        """The body is key=value lines, and a line that is not one is not ignorable.

        Malformed text is where `ComponentFormalError` is raised, and it surfaces here
        as `PowFormalError`: a caller of this module handles one exception type, not
        the parser's as well.
        """
        with self.assertRaises(pow_networks.PowFormalError) as raised:
            pow_networks.parse_pow_formal(b"pow.chain=ergo\nwhatever", tag="pow:ergo")

        self.assertIn("key=value", str(raised.exception))

    def test_a_key_declared_twice_is_refused_rather_than_resolved(self):
        """Which of the two was meant is not something a parser gets to decide."""
        formal = _formal() + b"\npow.block_id=" + BLOCK.encode()

        with self.assertRaises(pow_networks.PowFormalError) as raised:
            pow_networks.parse_pow_formal(formal, tag="pow:ergo")

        self.assertIn("twice", str(raised.exception))

    def test_a_hand_written_formal_may_end_in_a_newline(self):
        """Whitespace around the document is ignored; nothing inside it is."""
        requirement = pow_networks.parse_pow_formal(_formal() + b"\n", tag="pow:ergo")

        self.assertEqual(requirement.chain, "ergo")

    def test_an_extension_may_not_shadow_one_of_this_modules_own_keys(self):
        """Unreachable through the parser, which refuses every other key.

        Reachable from a hand-built requirement, where taking it would mean the
        serializer picking one of two values for a key on the author's behalf.
        """
        requirement = pow_networks.PowRequirement(
            chain="ergo",
            block_id=BLOCK,
            min_cumulative_difficulty=1000,
            extensions={"pow.block_id": "00"},
            first_block=GENESIS,
        )

        with self.assertRaises(pow_networks.PowFormalError) as raised:
            pow_networks.canonical_formal(requirement)

        self.assertIn("pow.block_id", str(raised.exception))

    def test_an_unknown_chain_is_refused(self):
        with self.assertRaises(pow_networks.PowFormalError):
            pow_networks.parse_pow_formal(_formal(chain="dogecoin"), tag="pow:dogecoin")

    def test_the_canonical_form_round_trips_and_is_sorted(self):
        requirement = pow_networks.parse_pow_formal(
            _formal(min_cumulative_difficulty=str(SCORE), max_tip_age_s="3600"), tag="pow:ergo"
        )
        canonical = pow_networks.canonical_formal(requirement)

        self.assertEqual(pow_networks.parse_pow_formal(canonical, tag="pow:ergo"), requirement)
        self.assertEqual(canonical, pow_networks.canonical_formal(requirement))
        keys = [line.split("=", 1)[0] for line in canonical.decode("utf-8").split("\n")]
        self.assertEqual(keys, sorted(keys))

    def test_the_canonical_form_does_not_depend_on_the_order_it_was_written_in(self):
        """It is what `match_networks` compares byte for byte down the ancestor chain."""
        document = {
            "pow.rules": network_domain.rules_id("ergo"),
            "pow.first_block": GENESIS,
            "pow.block_id": BLOCK,
            "pow.min_cumulative_difficulty": "1000",
        }
        forwards = pow_networks.parse_pow_formal(_lines(document), tag="pow:ergo")
        backwards = pow_networks.parse_pow_formal(
            _lines(dict(reversed(list(document.items())))), tag="pow:ergo")

        self.assertEqual(pow_networks.canonical_formal(forwards),
                         pow_networks.canonical_formal(backwards))

    def test_the_threshold_survives_the_round_trip_as_an_exact_integer(self):
        """Every value is text, so nothing on this path can round it to a double."""
        requirement = pow_networks.parse_pow_formal(
            _formal(min_cumulative_difficulty=str(2 ** 71 + 1)), tag="pow:ergo"
        )

        self.assertIn(
            f"pow.min_cumulative_difficulty={2 ** 71 + 1}",
            pow_networks.canonical_formal(requirement).decode("utf-8"),
        )


def _answers(**overrides):
    """The canned REST answers of a peer that satisfies the default requirement."""
    table = {
        "/info": {
            "genesisBlockId": GENESIS,
            "fullBlocksScore": str(SCORE),
            "fullHeight": 1873681,
            "headersHeight": 1873682,
        },
        f"/blocks/{BLOCK}/header": {"height": HEIGHT, "id": BLOCK, "timestamp": 1683634664810},
        f"/blocks/at/{HEIGHT}": [BLOCK],
        "/blocks/lastHeaders/1": [{"timestamp": 1683634664810}],
    }
    table.update(overrides)
    return table


def _response(payload, status=200):
    answer = MagicMock()
    answer.status_code = status
    answer.json = MagicMock(return_value=payload)
    return answer


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ErgoPeerVerificationTests(unittest.TestCase):
    """What disqualifies a candidate, one reason at a time."""

    def _ask(self, requirement=None, answers=None, url="http://peer.test:9053", **kwargs):
        answers = _answers() if answers is None else answers
        requirement = requirement or pow_networks.parse_pow_formal(_formal(), tag="pow:ergo")
        calls = []

        def fake_get(full_url, timeout=None):
            calls.append(full_url)
            path = full_url[len(url):]
            if path not in answers:
                return _response(None, status=404)
            return _response(answers[path])

        with patch.object(pow_networks, "env_manager") as env, patch.object(
            pow_networks.requests, "get", side_effect=fake_get
        ):
            env.get.side_effect = lambda key, default=None: (
                GENESIS if key == "ledgers.ergo.GENESIS_BLOCK_ID" else default
            )
            verdict = pow_networks.ergo_peer_satisfies(url, requirement, timeout=1, **kwargs)
        return verdict, calls

    def test_a_synced_peer_holding_the_block_qualifies(self):
        verdict, calls = self._ask()

        self.assertTrue(verdict)
        self.assertIn(f"http://peer.test:9053/blocks/at/{HEIGHT}", calls)

    def test_a_peer_on_another_chain_is_refused_before_anything_else(self):
        """A testnet node is not a peer on this network, whatever it holds."""
        verdict, calls = self._ask(
            answers=_answers(**{"/info": {"genesisBlockId": "00" * 32, "fullBlocksScore": str(SCORE)}})
        )

        self.assertFalse(verdict)
        self.assertEqual(calls, ["http://peer.test:9053/info"])

    def test_a_chain_carrying_too_little_work_is_refused(self):
        requirement = pow_networks.parse_pow_formal(
            _formal(min_cumulative_difficulty=str(SCORE + 1)), tag="pow:ergo"
        )
        verdict, calls = self._ask(requirement=requirement)

        self.assertFalse(verdict)
        self.assertEqual(calls, ["http://peer.test:9053/info"])

    def test_work_exactly_at_the_threshold_qualifies(self):
        requirement = pow_networks.parse_pow_formal(
            _formal(min_cumulative_difficulty=str(SCORE)), tag="pow:ergo"
        )

        self.assertTrue(self._ask(requirement=requirement)[0])

    def test_headers_score_is_not_accepted_in_place_of_full_blocks_score(self):
        """A header-only chain is not one this peer can serve blocks from."""
        verdict, _ = self._ask(
            answers=_answers(
                **{"/info": {"genesisBlockId": GENESIS, "headersScore": str(SCORE)}}
            )
        )

        self.assertFalse(verdict)

    def test_a_peer_below_min_height_is_refused(self):
        requirement = pow_networks.parse_pow_formal(
            _formal(min_height=9_000_000), tag="pow:ergo"
        )

        self.assertFalse(self._ask(requirement=requirement)[0])

    def test_a_peer_that_does_not_have_the_block_is_refused(self):
        answers = _answers()
        del answers[f"/blocks/{BLOCK}/header"]

        self.assertFalse(self._ask(answers=answers)[0])

    def test_a_block_the_peer_holds_only_as_an_orphan_is_refused(self):
        """Containment means *main chain*. Storing an orphan is not containing it."""
        verdict, calls = self._ask(answers=_answers(**{f"/blocks/at/{HEIGHT}": ["ab" * 32]}))

        self.assertFalse(verdict)
        self.assertIn(f"http://peer.test:9053/blocks/at/{HEIGHT}", calls)

    def test_the_block_as_the_first_id_at_its_height_qualifies(self):
        """The Ergo node lists the best chain first (#740)."""
        self.assertTrue(self._ask(answers=_answers(**{f"/blocks/at/{HEIGHT}": [BLOCK, "ab" * 32]}))[0])

    def test_the_block_as_the_second_id_at_its_height_is_a_fork_and_is_refused(self):
        verdict, calls = self._ask(answers=_answers(**{f"/blocks/at/{HEIGHT}": ["ab" * 32, BLOCK]}))

        self.assertFalse(verdict)
        self.assertIn(f"http://peer.test:9053/blocks/at/{HEIGHT}", calls)

    def test_an_empty_list_at_the_height_is_refused(self):
        self.assertFalse(self._ask(answers=_answers(**{f"/blocks/at/{HEIGHT}": []}))[0])

    def test_no_list_at_the_height_is_refused(self):
        self.assertFalse(self._ask(answers=_answers(**{f"/blocks/at/{HEIGHT}": {"id": BLOCK}}))[0])

    def test_a_stalled_peer_is_refused_against_our_clock_not_its_own(self):
        requirement = pow_networks.parse_pow_formal(_formal(max_tip_age_s=600), tag="pow:ergo")
        far_later = 1683634664810 + 3600 * 1000

        self.assertFalse(self._ask(requirement=requirement, now_ms=far_later)[0])
        self.assertTrue(
            self._ask(requirement=requirement, now_ms=1683634664810 + 60 * 1000)[0]
        )

    def test_a_peer_of_another_chain_is_refused_with_an_empty_setting_too(self):
        """The peer is compared with pow.first_block, not with the setting (#741)."""
        with patch.object(pow_networks, "env_manager") as env, patch.object(
            pow_networks.requests, "get",
            return_value=_response({"genesisBlockId": "00" * 32, "fullBlocksScore": str(SCORE)}),
        ):
            env.get.side_effect = lambda key, default=None: (
                "" if key == "ledgers.ergo.GENESIS_BLOCK_ID" else default)
            requirement = pow_networks.parse_pow_formal(_formal(), tag="pow:ergo")
            self.assertFalse(pow_networks.ergo_peer_satisfies("http://x:9053", requirement, timeout=1))

    def test_an_unreachable_peer_is_a_no_rather_than_an_exception(self):
        with patch.object(pow_networks, "env_manager") as env, patch.object(
            pow_networks.requests,
            "get",
            side_effect=pow_networks.requests.exceptions.ConnectionError("no route"),
        ):
            env.get.side_effect = lambda key, default=None: default
            requirement = pow_networks.parse_pow_formal(_formal(), tag="pow:ergo")

            self.assertFalse(pow_networks.ergo_peer_satisfies("http://x:9053", requirement, timeout=1))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ResolvePowNetworkTests(unittest.TestCase):
    def _resolve(self, network=None, qualifying=("http://a.test:9053", "http://b.test:9053"),
                 candidates=("http://a.test:9053", "http://b.test:9053")):
        network = network or _network()
        # The port is the P2P one now, not the REST one the url names: these peers
        # have no observed P2P address, so they are defaulted (9030).
        addresses = {
            "http://a.test:9053": ("203.0.113.10", 9030),
            "http://b.test:9053": ("203.0.113.11", 9030),
        }
        with patch.object(
            pow_networks, "candidate_urls", return_value=list(candidates)
        ), patch.object(
            pow_networks, "ergo_peer_satisfies", side_effect=lambda url, *a, **k: url in qualifying
        ), patch.object(
            pow_networks, "crawled_p2p_addresses", return_value={}
        ), patch.object(
            pow_networks, "_p2p_uri_for", side_effect=lambda url, hint=None: addresses.get(url)
        ):
            return pow_networks.resolve_pow_network(network, tag="pow:ergo")

    def test_every_qualifying_peer_is_its_own_instance(self):
        """They are separate operators, separately verified and separately reachable.

        One Instance with N uris is the shape of "one peer at several addresses",
        which is what `resolve_domain` builds out of the A records of one name. These
        are not that, and the guest is handed the same list the firewall is.
        """
        peers = self._resolve()

        self.assertEqual(len(peers), 2)
        self.assertEqual(
            [(u.ip, u.port) for peer in peers for u in peer.uri_slot[0].uri],
            [("203.0.113.10", 9030), ("203.0.113.11", 9030)],
        )
        for peer in peers:
            self.assertEqual(len(peer.uri_slot), 1)
            # Still exactly one uri: the REST endpoint is NOT also emitted. A guest
            # asking for chain peers is not asking for a REST API, and an
            # `Instance.Uri` carries no role it could tell the two apart by.
            self.assertEqual(len(peer.uri_slot[0].uri), 1)

    def test_a_peer_that_fails_verification_is_left_out(self):
        peers = self._resolve(qualifying=("http://b.test:9053",))

        self.assertEqual(
            [(u.ip, u.port) for peer in peers for u in peer.uri_slot[0].uri],
            [("203.0.113.11", 9030)],
        )

    def test_a_network_that_is_not_on_the_chain_of_this_node_is_refused(self):
        """pow.first_block must be the first block of the chain of this node (#741)."""
        with self.assertRaises(pow_networks.PowFormalError):
            self._resolve(network=_network(_formal(first_block="ab" * 32)))

    def test_packing_and_checking_give_the_same_first_block_with_an_empty_setting(self):
        from src.utils.config import ConfigManager
        real = ConfigManager().get
        empty = lambda key, default=None: (  # noqa: E731
            "" if key == "ledgers.ergo.GENESIS_BLOCK_ID" else real(key, default))
        with patch.object(ConfigManager, "get", side_effect=empty):
            packed = network_fixtures.network("pow:ergo", _formal(first_block=None))
            first_block = network_domain.first_block_of("pow:ergo")
            self.assertEqual(first_block, GENESIS)
            self.assertIn(f"pow.first_block={first_block}".encode(), packed.domain.value)
            self.assertEqual(len(self._resolve(network=packed)), 2)

    def test_no_qualifying_peer_resolves_to_nothing_rather_than_aborting(self):
        """"Nobody meets D right now" is a statement about the world, and transient.

        A policy rejection and an unreadable ancestor spec do abort; this does not.
        """
        self.assertEqual(self._resolve(qualifying=()), [])

    def test_the_p2p_slot_carries_its_own_tag_never_the_askers(self):
        """Unlike the DNS path, the P2P slot is not the requester's own
        `protocol_stack` echoed back: that describes what the *asker* wants,
        identically for every candidate of one resolution, never what a specific
        peer's port speaks (see the proposal document). What `network.protocol_stack`
        declares does not change which slot this node's own `pow:ergo` answer names
        its P2P one."""
        network = _network()
        network.protocol.extend(network_fixtures.stack(["http"]))

        peers = self._resolve(network=network)

        self.assertEqual(
            descriptor_file.label(peers[0].api.slot[0].protocol[0].above[0].protocol),
            pow_networks.P2P_SLOT_TAG,
        )
        self.assertEqual(descriptor_file.label(peers[0].api.slot[0].protocol[0].protocol), "tcp")

    def test_a_malformed_formal_stops_the_resolution_rather_than_returning_peers(self):
        with self.assertRaises(pow_networks.PowFormalError):
            self._resolve(network=_network(formal=b"chain=ergo"))

    def test_bitcoin_parses_and_says_it_does_not_resolve_yet(self):
        network = network_fixtures.network(
            tags=["pow:bitcoin"], formal=_formal(chain="bitcoin")
        )

        with self.assertRaises(NotImplementedError) as raised:
            pow_networks.resolve_pow_network(network, tag="pow:bitcoin")

        self.assertIn("ergo", str(raised.exception))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CandidateSourceTests(unittest.TestCase):
    def test_the_crawl_file_is_read_as_urls_and_never_split_on_a_colon(self):
        """Its keys are `restApiUrl` values, which the old stub would have crashed on.

        `src/manager/ergo.py` writes full URLs; the unreachable code in
        `resolve_ergo_network` did `ip, port = uri.split(":")` on them.
        """
        import tempfile, os

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "peers.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"https://node.sigmaspace.io": {}, "http://10.0.0.5:9053": {}}, handle)

            settings = {
                "ledgers.ergo.NODE_URL": "https://configured.test",
                "ledgers.ergo.HTTP_PEERS_PATH": path,
                "service_networks.default_instances": {
                    "proof-of-work": {
                        "pow:ergo": ["http://mine.test:9053"],
                        "pow:bitcoin": ["http://not-for-this-chain.test:8332"],
                    },
                    # Another kind of network with the same name.
                    "celaut-instances": {"pow:ergo": ["http://not-for-this-kind.test:1"]},
                },
            }
            urls = self._candidates(settings)

        # Configured node first, then the operator's own for THIS chain, then strangers.
        # The bitcoin entry is not an Ergo endpoint and is never asked.
        self.assertEqual(
            urls,
            [
                "https://configured.test",
                "http://mine.test:9053",
                "https://node.sigmaspace.io",
                "http://10.0.0.5:9053",
            ],
        )

    def test_an_unreadable_crawl_file_leaves_the_other_sources_alone(self):
        settings = {
            "ledgers.ergo.NODE_URL": "https://configured.test",
            "ledgers.ergo.HTTP_PEERS_PATH": "/nonexistent/peers.json",
        }

        self.assertEqual(self._candidates(settings), ["https://configured.test"])

    def test_seeds_with_no_kind_are_an_error_that_names_the_key(self):
        from src.utils.config_validation import ConfigValidationError
        settings = {
            "ledgers.ergo.NODE_URL": "https://configured.test",
            "service_networks.default_instances": [
                "http://flat-list.test:9053"
            ],
        }

        with self.assertRaisesRegex(ConfigValidationError, "service_networks.default_instances"):
            self._candidates(settings)

    def test_a_lone_uri_is_accepted_where_a_list_was_meant(self):
        settings = {
            "service_networks.default_instances": {
                "proof-of-work": {"pow:ergo": "http://alone.test:9053"}
            },
        }

        self.assertEqual(self._candidates(settings), ["http://alone.test:9053"])

    def test_the_operator_is_asked_before_the_strangers(self):
        """Trust order: the node the operator configured, then what they wrote down."""
        settings = {
            "ledgers.ergo.NODE_URL": "https://configured.test",
            "service_networks.default_instances": {
                "proof-of-work": {
                    "pow:ergo": ["http://mine.test:9053", "http://also-mine.test:9053"]}
            },
        }

        self.assertEqual(
            self._candidates(settings),
            [
                "https://configured.test",
                "http://mine.test:9053",
                "http://also-mine.test:9053",
            ],
        )

    def test_what_peers_suggest_is_asked_last_and_only_when_relaying_is_allowed(self):
        """A node answering ResolveNetwork passes ask_peers=False, so it cannot relay."""
        with patch.object(pow_networks, "_peer_suggested_endpoints") as suggested:
            suggested.return_value = ["http://from-a-peer.test:9053"]

            asking = self._candidates({}, patch_peers=False)
            answering = self._candidates({}, patch_peers=False, ask_peers=False)

        self.assertEqual(asking, ["http://from-a-peer.test:9053"])
        self.assertEqual(answering, [])
        suggested.assert_called_once()

    def test_the_same_endpoint_named_by_two_sources_is_asked_once(self):
        settings = {
            "ledgers.ergo.NODE_URL": "http://shared.test:9053/",
            "service_networks.default_instances": {
                "proof-of-work": {"pow:ergo": ["http://shared.test:9053"]}
            },
        }

        self.assertEqual(self._candidates(settings), ["http://shared.test:9053"])

    def _candidates(self, settings, patch_peers=True, ask_peers=True):
        """`candidate_urls` with config stubbed and the peer-ask source controlled."""
        with ExitStack() as stack:
            env = stack.enter_context(patch.object(pow_networks, "env_manager"))
            if patch_peers:
                stack.enter_context(
                    patch.object(pow_networks, "_peer_suggested_endpoints", return_value=[])
                )
            env.get.side_effect = lambda key, default=None: settings.get(key, default)
            return pow_networks.candidate_urls(_network(), "pow:ergo", ask_peers=ask_peers)

    def test_a_hostname_is_pinned_to_an_address(self):
        """The firewall writes rules against addresses, so a name has to be resolved.

        Which re-imports every caveat of DNS resolution -- no DNSSEC, IPv4 only, frozen
        at launch -- and is why the crawl's already-numeric addresses are preferred.
        """
        with patch.object(
            pow_networks.socket,
            "getaddrinfo",
            return_value=[(2, 1, 6, "", ("203.0.113.9", 9030))],
        ):
            self.assertEqual(pow_networks._resolve_host("node.test", 9030), ("203.0.113.9", 9030))

    def test_a_name_that_does_not_resolve_is_dropped_rather_than_raising(self):
        with patch.object(
            pow_networks.socket, "getaddrinfo", side_effect=pow_networks.socket.gaierror("nx")
        ):
            self.assertIsNone(pow_networks._resolve_host("nowhere.test", 9030))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PeerSuggestedEndpointTests(unittest.TestCase):
    """A peer's `ResolveNetwork` answer for `pow:ergo` may have a slot with the formal of
    `ergo-rest` (see `ResolvePowNetworkTests` -- `resolve_pow_network` builds that slot in
    its own answers). That port is used directly when it is there; only an ip with no such
    slot falls back to Ergo mainnet's
    conventional REST port.
    """

    def test_a_rest_address_is_used_directly(self):
        with patch(
            "src.manager.network_discovery.ask_peers",
            return_value=[("203.0.113.5", 9099, (_hash("tcp"), _hash("ergo-rest")))],
        ):
            self.assertEqual(
                pow_networks._peer_suggested_endpoints(_network()),
                ["http://203.0.113.5:9099"],
            )

    def test_an_address_with_no_rest_slot_falls_back_to_the_default_rest_port(self):
        """A peer that never built a REST slot (an older nodo, or another celaut
        implementation) only ever offers the P2P port -- which is never reused for
        the REST guess, since it was never a REST port to begin with."""
        with patch(
            "src.manager.network_discovery.ask_peers",
            return_value=[("203.0.113.5", 9030, ())],
        ):
            self.assertEqual(
                pow_networks._peer_suggested_endpoints(_network()),
                [f"http://203.0.113.5:{pow_networks.MAINNET_REST_PORT}"],
            )

    def test_each_ip_is_guessed_or_confirmed_independently(self):
        """Two peers, two ips, one with a P2P slot and one with no slot: neither guess leaks into
        the other's candidate."""
        with patch(
            "src.manager.network_discovery.ask_peers",
            return_value=[
                ("203.0.113.5", 9030, (_hash("ergo-p2p"),)),
                ("203.0.113.6", 9031, ()),
            ],
        ):
            self.assertEqual(
                pow_networks._peer_suggested_endpoints(_network()),
                [
                    f"http://203.0.113.5:{pow_networks.MAINNET_REST_PORT}",
                    f"http://203.0.113.6:{pow_networks.MAINNET_REST_PORT}",
                ],
            )

    def test_the_rest_address_of_an_ip_wins_over_its_other_one(self):
        """The same peer answering with both its P2P and its REST slot -- two
        separate (ip, port, protocols) triples for one ip -- must not cost two guesses
        or, worse, guess over the one address that was already confirmed."""
        with patch(
            "src.manager.network_discovery.ask_peers",
            return_value=[
                ("203.0.113.5", 9030, (_hash("ergo-p2p"),)),
                ("203.0.113.5", 9099, (_hash("ergo-rest"),)),
            ],
        ):
            self.assertEqual(
                pow_networks._peer_suggested_endpoints(_network()),
                ["http://203.0.113.5:9099"],
            )

    def test_an_unavailable_peer_discovery_module_yields_nothing_rather_than_raising(self):
        with patch.dict(sys.modules, {"src.manager.network_discovery": None}):
            self.assertEqual(pow_networks._peer_suggested_endpoints(_network()), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class P2PEndpointTests(unittest.TestCase):
    """A `pow:ergo` peer is emitted at its **P2P** address, not its REST one.

    A service declaring `pow:ergo` wants something to sync a chain against. The REST
    API is what this node used to *verify* the peer; it is not where the chain
    protocol is spoken. Emitting the REST address opened a port the guest could not
    use for what it was opened for.

    The port is observed wherever anything observed it -- the crawl keeps
    `/peers/connected.address` -- and only defaulted when nothing did.
    """

    def _numeric(self):
        """getaddrinfo standing in for the kernel's parse of a numeric literal."""
        return patch.object(
            pow_networks.socket,
            "getaddrinfo",
            side_effect=lambda host, port, *a, **k: [(2, 1, 6, "", (host, port))],
        )

    def test_an_observed_p2p_address_is_used_verbatim(self):
        """Host and port both come from the crawl entry. Nothing is assumed."""
        with self._numeric():
            self.assertEqual(
                pow_networks._p2p_uri_for("https://node.test", "203.0.113.7:9030"),
                ("203.0.113.7", 9030),
            )

    def test_a_peer_on_an_unconventional_port_is_reached_on_that_port(self):
        """Why the observation is preferred over the default at all.

        Five of 58 peers on one live mainnet node were not on 9030. Assuming the
        conventional port would have opened the wrong one for each of them.
        """
        with self._numeric():
            self.assertEqual(
                pow_networks._p2p_uri_for("https://node.test", "203.0.113.7:9031"),
                ("203.0.113.7", 9031),
            )

    def test_a_rest_only_candidate_keeps_its_host_and_defaults_its_port(self):
        """The host is where the node that answered /info lives; only the port is a guess."""
        with self._numeric():
            self.assertEqual(
                pow_networks._p2p_uri_for("https://203.0.113.8:9053"),
                ("203.0.113.8", 9030),
            )
            # No port and no scheme on the REST url changes nothing: the REST port was
            # never what the P2P port was derived from.
            self.assertEqual(
                pow_networks._p2p_uri_for("203.0.113.8"), ("203.0.113.8", 9030)
            )

    def test_an_unusable_observed_address_falls_back_rather_than_dropping_the_peer(self):
        with self._numeric():
            self.assertEqual(
                pow_networks._p2p_uri_for("https://203.0.113.8:9053", "garbage"),
                ("203.0.113.8", 9030),
            )

    def test_a_name_that_does_not_resolve_drops_the_peer(self):
        with patch.object(
            pow_networks.socket, "getaddrinfo", side_effect=pow_networks.socket.gaierror("nx")
        ):
            self.assertIsNone(pow_networks._p2p_uri_for("http://nowhere.test:9053"))

    def test_the_crawl_file_yields_the_addresses_it_recorded(self):
        import tempfile, os

        entries = {
            "https://has-address.test": {"appVersion": "6.0.4", "p2pAddress": "203.0.113.7:9030"},
            # Written by a nodo from before this field existed.
            "https://older-entry.test": {"appVersion": "5.0.0"},
            "https://not-a-dict.test": "whatever",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "peers.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(entries, handle)

            with patch.object(pow_networks, "env_manager") as env:
                env.get.side_effect = lambda key, default=None: (
                    path if key == "ledgers.ergo.HTTP_PEERS_PATH" else default
                )
                self.assertEqual(
                    pow_networks.crawled_p2p_addresses(),
                    {"https://has-address.test": "203.0.113.7:9030"},
                )

    def test_a_missing_crawl_file_yields_nothing_rather_than_raising(self):
        with patch.object(pow_networks, "env_manager") as env:
            env.get.side_effect = lambda key, default=None: (
                "/nonexistent/peers.json" if key == "ledgers.ergo.HTTP_PEERS_PATH" else default
            )
            self.assertEqual(pow_networks.crawled_p2p_addresses(), {})

    def test_resolution_emits_the_observed_port_for_a_crawled_peer(self):
        """End to end: crawl entry with an address -> that port in the Instance.Uri.

        Verification still runs against the REST url; only what is *emitted* changed.
        """
        asked = []

        def satisfies(url, *a, **k):
            asked.append(url)
            return True

        with patch.object(
            pow_networks, "candidate_urls",
            return_value=["https://crawled.test", "https://configured.test:9053"],
        ), patch.object(
            pow_networks, "ergo_peer_satisfies", side_effect=satisfies
        ), patch.object(
            pow_networks, "crawled_p2p_addresses",
            return_value={"https://crawled.test": "203.0.113.7:9031"},
        ), self._numeric():
            peers = pow_networks.resolve_pow_network(_network(), tag="pow:ergo")

        # The crawled peer carries its observed port; the configured one is defaulted.
        self.assertEqual(
            [(u.ip, u.port) for peer in peers for u in peer.uri_slot[0].uri],
            [("203.0.113.7", 9031), ("configured.test", 9030)],
        )
        # Verification went to the REST urls, unchanged.
        self.assertEqual(asked, ["https://crawled.test", "https://configured.test:9053"])

    def test_the_rest_uri_is_also_emitted_as_its_own_tagged_slot(self):
        """Two uris per peer now, apart by more than which one comes first: each
        carries its own `Api.Slot`, tagged P2P or REST, never the other's tag and
        never the requester's own `protocol_stack` (see
        `test_the_p2p_slot_carries_its_own_tag_never_the_askers`). That a guest asking
        plain `pow:ergo` never gets to *use* the REST one is
        `narrow_instances_for_local_grant`'s job, exercised in
        `NarrowInstancesForLocalGrantTests` -- this only pins what
        `resolve_pow_network` itself builds.
        """
        with patch.object(
            pow_networks, "candidate_urls", return_value=["https://only.test:9053"]
        ), patch.object(
            pow_networks, "ergo_peer_satisfies", return_value=True
        ), patch.object(
            pow_networks, "crawled_p2p_addresses", return_value={}
        ), self._numeric():
            peers = pow_networks.resolve_pow_network(_network(), tag="pow:ergo")

        self.assertEqual(len(peers), 1)
        peer = peers[0]
        self.assertEqual(len(peer.api.slot), 2)
        self.assertEqual(len(peer.uri_slot), 2)

        by_tag = {
            descriptor_file.label(slot.protocol[0].above[0].protocol): slot for slot in peer.api.slot
        }
        self.assertEqual(set(by_tag), {pow_networks.P2P_SLOT_TAG, pow_networks.REST_SLOT_TAG})
        p2p_slot, rest_slot = by_tag[pow_networks.P2P_SLOT_TAG], by_tag[pow_networks.REST_SLOT_TAG]
        self.assertEqual(p2p_slot.port, 9030)
        self.assertEqual(rest_slot.port, 9053)

        uris_by_port = {
            uri_slot.internal_port: uri_slot.uri[0].port for uri_slot in peer.uri_slot
        }
        self.assertEqual(uris_by_port, {9030: 9030, 9053: 9053})

    def test_the_instance_is_otherwise_byte_identical(self):
        """Slot numbering follows the real port now, not an arbitrary index -- and
        the P2P slot's protocol_stack is this module's own tag, not whatever the
        requester's network declared."""
        network = _network()
        network.protocol.extend(network_fixtures.stack(["something-else"]))

        with patch.object(
            pow_networks, "candidate_urls", return_value=["https://only.test:9053"]
        ), patch.object(
            pow_networks, "ergo_peer_satisfies", return_value=True
        ), patch.object(
            pow_networks, "crawled_p2p_addresses", return_value={}
        ), self._numeric():
            peer = pow_networks.resolve_pow_network(network, tag="pow:ergo")[0]

        p2p_slot = next(
            slot for slot in peer.api.slot
            if descriptor_file.label(slot.protocol[0].above[0].protocol) == pow_networks.P2P_SLOT_TAG
        )
        self.assertEqual(p2p_slot.port, 9030)
        self.assertEqual(descriptor_file.label(p2p_slot.protocol[0].protocol), "tcp")
        self.assertEqual(list(peer.api.payment_contracts), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class NarrowInstancesForLocalGrantTests(unittest.TestCase):
    """What a local guest's own `NetworkResolution` -- and its firewall grant --
    gets to see, out of an Instance `resolve_pow_network` built with both slots.

    Called from `networks.resolve_network_for_peer` (the deferred `ResolveNetwork`
    path) and from `rootfs.build_network_resolution` (the eager, launch-time one) --
    both, or a `pow:ergo` guest resolved either way would end up with a REST hole
    opened next to its chain peer (#78, #404).
    """

    def _instance(self):
        return celaut.Instance(
            api=celaut.Service.Api(
                slot=[
                    network_fixtures.slot(
                        port=9030,
                        transport="tcp",
                        protocol_stack=[
                            layer_descriptor(pow_networks.P2P_SLOT_TAG)
                        ],
                    ),
                    network_fixtures.slot(
                        port=9053,
                        transport="tcp",
                        protocol_stack=[
                            layer_descriptor(pow_networks.REST_SLOT_TAG)
                        ],
                    ),
                ],
                payment_contracts=[],
            ),
            uri_slot=[
                celaut.Instance.Uri_Slot(
                    internal_port=9030,
                    uri=[celaut.Uri(ip="203.0.113.5", port=9030)],
                ),
                celaut.Instance.Uri_Slot(
                    internal_port=9053,
                    uri=[celaut.Uri(ip="203.0.113.5", port=9053)],
                ),
            ],
        )

    def test_a_bare_pow_ergo_ask_keeps_only_the_p2p_slot(self):
        """The overwhelming majority of real declarations: no protocol_stack at
        all. Must read exactly as it did before this feature existed."""
        narrowed = pow_networks.narrow_instances_for_local_grant(
            [self._instance()], _network()
        )

        self.assertEqual(len(narrowed), 1)
        self.assertEqual(len(narrowed[0].api.slot), 1)
        self.assertEqual(
            descriptor_file.label(narrowed[0].api.slot[0].protocol[0].above[0].protocol),
            pow_networks.P2P_SLOT_TAG,
        )
        self.assertEqual(len(narrowed[0].uri_slot), 1)
        self.assertEqual(narrowed[0].uri_slot[0].internal_port, 9030)

    def test_an_ask_with_the_rest_formal_keeps_both(self):
        network = _network()
        network.protocol.extend(network_fixtures.stack([layer_descriptor(pow_networks.REST_SLOT_TAG)]))

        narrowed = pow_networks.narrow_instances_for_local_grant(
            [self._instance()], network
        )

        self.assertEqual(len(narrowed[0].api.slot), 2)
        self.assertEqual(len(narrowed[0].uri_slot), 2)

    def test_an_unrelated_protocol_stack_still_keeps_only_p2p(self):
        """Naming some other protocol is not the same as asking for REST."""
        network = _network()
        network.protocol.extend(network_fixtures.stack(["something-else"]))

        narrowed = pow_networks.narrow_instances_for_local_grant(
            [self._instance()], network
        )

        self.assertEqual(len(narrowed[0].api.slot), 1)
        self.assertEqual(
            descriptor_file.label(narrowed[0].api.slot[0].protocol[0].above[0].protocol),
            pow_networks.P2P_SLOT_TAG,
        )

    def test_narrowing_never_touches_the_original_instances(self):
        """A caller narrowing for one requester must not mutate what a differently
        -scoped caller (a peer, or another guest) still holds a reference to."""
        instances = [self._instance()]

        pow_networks.narrow_instances_for_local_grant(instances, _network())

        self.assertEqual(len(instances[0].api.slot), 2)
        self.assertEqual(len(instances[0].uri_slot), 2)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CrawlP2PAddressTests(unittest.TestCase):
    """`src/manager/ergo.py` keeping what `/peers/connected` says about the P2P port.

    The field is Java's `InetSocketAddress.toString()`, which is why it arrives with a
    leading `/` and sometimes a resolved name in front of it. Shapes below are copied
    from a live mainnet node's answer.
    """

    def _module(self):
        from src.manager import ergo
        return ergo

    def test_the_shapes_a_live_node_actually_returns(self):
        ergo = self._module()
        for raw, expected in (
            ("/59.152.124.180:9030", "59.152.124.180:9030"),
            ("/172.245.236.70:9031", "172.245.236.70:9031"),
            # A name was resolved before connecting: the part after the last `/` is
            # what was actually dialled.
            ("ergo-node.eutxo.de/203.0.113.4:9030", "203.0.113.4:9030"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(ergo._p2p_address({"address": raw}), expected)

    def test_an_entry_without_a_usable_address_contributes_nothing(self):
        ergo = self._module()
        for peer in ({}, {"address": None}, {"address": "/no-port"}, {"address": "/1.2.3.4:x"},
                     {"address": "/1.2.3.4:0"}, {"address": ""}):
            with self.subTest(peer=peer):
                self.assertIsNone(ergo._p2p_address(peer))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ResolveNetworkDispatchTests(unittest.TestCase):
    """`resolve_network` routes a `pow:` tag here, and changes nothing else."""

    def setUp(self):
        networks = _load_networks_module()
        if networks is None:  # pragma: no cover - environment-dependent
            self.skipTest("src/manager/networks.py could not be loaded")
        self.networks = networks

    def test_a_pow_tag_reaches_the_pow_resolver(self):
        peer = celaut.Instance(uri_slot=[celaut.Instance.Uri_Slot(internal_port=1)])
        with patch.object(
            self.networks, "resolve_pow_network", return_value=[peer]
        ) as resolver, patch.object(self.networks, "resolve_domain") as dns:
            result = self.networks.resolve_network(_network())

        self.assertEqual(len(result), 1)
        resolver.assert_called_once()
        dns.assert_not_called()

    def test_a_pow_tag_never_reaches_the_dns_heuristic(self):
        """`pow:ergo` has no dot, so it could not have -- asserted so it stays true."""
        with patch.object(
            self.networks, "resolve_pow_network", return_value=[]
        ), patch.object(self.networks, "resolve_domain") as dns:
            self.assertEqual(self.networks.resolve_network(_network()), [])

        dns.assert_not_called()

    def test_a_dns_tag_alongside_a_pow_tag_still_resolves_when_the_pow_one_finds_nobody(self):
        """One network has one domain: the two tags of service.json are two networks.

        The host network resolves when the proof-of-work network finds nobody.
        """
        pow_network, host_network = network_fixtures.networks("pow:ergo", "example.test")
        with patch.object(
            self.networks, "resolve_pow_network", return_value=[]
        ), patch.object(
            self.networks,
            "resolve_domain",
            return_value=[celaut.Uri(ip="203.0.113.1", port=80)],
        ) as dns:
            self.assertEqual(self.networks.resolve_network(pow_network), [])
            result = self.networks.resolve_network(host_network)

        dns.assert_called_once_with("example.test", ports=[80, 443])
        self.assertEqual(
            [(u.ip, u.port) for u in result[0].uri_slot[0].uri], [("203.0.113.1", 80)]
        )

    def test_an_ordinary_dns_network_is_untouched_by_the_new_branch(self):
        with patch.object(
            self.networks,
            "resolve_domain",
            return_value=[celaut.Uri(ip="203.0.113.2", port=443)],
        ):
            result = self.networks.resolve_network(
                network_fixtures.network(tags=["example.test"])
            )

        self.assertEqual(
            [(u.ip, u.port) for u in result[0].uri_slot[0].uri], [("203.0.113.2", 443)]
        )


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class MatchNetworksTests(unittest.TestCase):
    """`match_networks(parent, child)` is the grant of the ancestor chain.

    The rule is the key `grant` of the formal of the kind of network: the same kind,
    and each line of the value of the parent in the value of the child.
    """

    def setUp(self):
        networks = _load_networks_module()
        if networks is None:  # pragma: no cover - environment-dependent
            self.skipTest("src/manager/networks.py could not be loaded")
        self.match = networks.match_networks

    def test_two_pow_networks_asking_for_different_work_do_not_match(self):
        """The case the tag intersection got wrong: same domain name, different ask."""
        a = _network(formal=_formal(min_cumulative_difficulty="1000"))
        b = _network(formal=_formal(min_cumulative_difficulty="9000"))

        self.assertFalse(self.match(a, b))

    def test_the_same_ask_written_in_a_different_order_still_matches(self):
        """Only if both sides canonicalise -- which is why `canonical_formal` sorts."""
        requirement = pow_networks.parse_pow_formal(_formal(), tag="pow:ergo")
        canonical = pow_networks.canonical_formal(requirement)

        self.assertTrue(
            self.match(_network(formal=canonical), _network(formal=canonical))
        )

    def test_a_parent_declaring_no_formal_still_grants_the_whole_tag(self):
        """How a parent says "any pow:ergo my children care to specify"."""
        parent = network_fixtures.network(tags=["pow:ergo"])
        child = _network(formal=_formal(min_cumulative_difficulty="9000"))

        self.assertTrue(self.match(parent, child))
        # The other way the child has fewer lines than its parent: it asks for more.
        self.assertFalse(self.match(child, parent))

    def test_a_shared_tag_still_decides_when_neither_side_declares_a_formal(self):
        """Two host names: the same host is the same domain, another host is not."""
        self.assertTrue(
            self.match(
                network_fixtures.network(tags=["b.example"]),
                network_fixtures.network(tags=["b.example"]),
            )
        )
        self.assertFalse(
            self.match(
                network_fixtures.network(tags=["a.example"]),
                network_fixtures.network(tags=["c.example"]),
            )
        )

    def test_a_network_that_names_nothing_matches_nothing_not_even_itself(self):
        """A network with no domain states nothing a comparison can act on."""
        empty = celaut.Service.Network()

        self.assertFalse(self.match(empty, empty))

    def test_the_protocol_stack_is_not_what_decides(self):
        """It says what the peers speak, not which domain this is."""
        a = network_fixtures.network(tags=["pow:ergo"])
        b = network_fixtures.network(tags=["pow:ergo"])
        b.protocol.extend(network_fixtures.stack(["http"]))

        self.assertTrue(self.match(a, b))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ResolveForPeerTests(unittest.TestCase):
    """What a node answers when another one asks it to resolve a domain (issue #78).

    The decisions behind `Gateway.ResolveNetwork`, which is why they live in
    `networks.resolve_network_for_peer` and not in the handler: a decision buried in
    gRPC plumbing is a decision nobody can test.
    """

    def setUp(self):
        networks = _load_networks_module()
        if networks is None:  # pragma: no cover - environment-dependent
            self.skipTest("src/manager/networks.py could not be loaded")
        self.networks = networks

    def test_the_question_is_never_relayed_to_our_own_peers(self):
        """Two nodes that know each other are a cycle; relaying makes one ask a flood."""
        with patch.object(self.networks, "enforce_network_policy"), \
             patch.object(self.networks, "resolve_pow_network", return_value=[]) as resolver:
            self.networks.resolve_network_for_peer(_network())

        self.assertIs(resolver.call_args.kwargs["ask_peers"], False)

    def test_the_answer_carries_the_tags_it_was_asked_about(self):
        peer = celaut.Instance(uri_slot=[celaut.Instance.Uri_Slot(internal_port=1)])
        with patch.object(self.networks, "enforce_network_policy"), \
             patch.object(self.networks, "resolve_pow_network", return_value=[peer]):
            resolution = self.networks.resolve_network_for_peer(_network())

        self.assertEqual(list(network_fixtures.names(
            resolution.network, descriptor_blocks.inline(resolution).bibliography)), ["pow:ergo"])
        self.assertEqual(len(resolution.peer_instances), 1)

    def test_a_domain_the_operator_refuses_to_reach_is_refused_to_a_peer_too(self):
        """Handing over the addresses this node would not use itself is reaching it
        by proxy -- the argument that puts the check before the balancer in
        `launch_service` rather than after it."""
        from src.utils.network_policy import NetworkPolicy, NetworkPolicyRejection

        rejection = NetworkPolicy(blacklist=("pow:*",)).check(
            networks=[_network()], subject="peer ipv4:203.0.113.5:1234"
        )

        def _refuse(networks, subject="", bibliography=None):
            raise NetworkPolicyRejection(rejection)

        with patch.object(self.networks, "enforce_network_policy", side_effect=_refuse), \
             patch.object(self.networks, "resolve_pow_network") as resolver:
            with self.assertRaises(NetworkPolicyRejection):
                self.networks.resolve_network_for_peer(_network())

        # Refused before anything was resolved: a rejection is not an empty answer.
        resolver.assert_not_called()

    def test_an_ordinary_dns_domain_is_answerable_too(self):
        """Nothing about this is proof of work; the RPC is generic on purpose."""
        with patch.object(self.networks, "enforce_network_policy"), \
             patch.object(
                 self.networks, "resolve_domain",
                 return_value=[celaut.Uri(ip="203.0.113.2", port=443)],
             ):
            resolution = self.networks.resolve_network_for_peer(
                network_fixtures.network(tags=["example.test"])
            )

        self.assertEqual(list(network_fixtures.names(
            resolution.network, descriptor_blocks.inline(resolution).bibliography)), ["example.test"])
        self.assertEqual(
            [(u.ip, u.port) for u in resolution.peer_instances[0].uri_slot[0].uri],
            [("203.0.113.2", 443)],
        )


if __name__ == "__main__":
    unittest.main()
