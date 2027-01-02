"""GenerateClient costs work once a node has given away its free clients (issue #361).

The properties under test are the ones that make the mechanism a defence rather than a
formality: the node stores nothing between issuing a challenge and validating it, the
caller cannot lower the difficulty it was set, an already-taken `client_id` is refused
before a single hash is computed, and a challenge stays valid while the node's global
difficulty moves underneath it.

Difficulties here are kept at 1 or 2. A test is not a benchmark: each extra zero is 16x
the hashing, and the rule being checked is identical at every level.
"""
import itertools
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

IMPORT_ERROR = None
try:
    from src.gateway import client_pow
    from src.utils import descriptor_blocks
    from src.gateway.client_pow import (
        POW_FORMAL,
        PoWError,
        current_difficulty,
        is_uuid4_hex,
        make_client_id,
        verify_client_id,
        make_challenge,
        parse_and_verify_challenge,
        pow_digest,
        solve_pow,
        verify_solution,
    )
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

# A challenge that has not expired, for the tests that are not about the expiry.
FAR_FUTURE = 4_000_000_000

SECRET = b"a server secret, known only here"
OTHER_SECRET = b"some other node's server secret."


def _client_id() -> str:
    return uuid4().hex


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DifficultyTests(unittest.TestCase):
    """The free clients, then one difficulty level for each step of clients."""

    def test_the_free_clients_cost_no_work(self):
        self.assertEqual(current_difficulty(0, 500, 500), 0)
        self.assertEqual(current_difficulty(499, 500, 500), 0)

    def test_difficulty_steps_up_at_each_step(self):
        self.assertEqual(current_difficulty(500, 500, 500), 1)
        self.assertEqual(current_difficulty(999, 500, 500), 1)
        self.assertEqual(current_difficulty(1000, 500, 500), 2)
        self.assertEqual(current_difficulty(1500, 500, 500), 3)

    def test_the_free_clients_and_the_step_are_independent(self):
        self.assertEqual(current_difficulty(9, 10, 3), 0)
        self.assertEqual(current_difficulty(10, 10, 3), 1)
        self.assertEqual(current_difficulty(12, 10, 3), 1)
        self.assertEqual(current_difficulty(13, 10, 3), 2)

    def test_no_free_clients_costs_work_from_the_first_one(self):
        self.assertEqual(current_difficulty(0, 0, 500), 1)
        self.assertEqual(current_difficulty(499, 0, 500), 1)
        self.assertEqual(current_difficulty(500, 0, 500), 2)

    def test_a_step_of_zero_is_refused(self):
        # It is a divisor.
        with self.assertRaises(ValueError):
            current_difficulty(1000, 500, 0)

    def test_a_negative_number_of_free_clients_is_refused(self):
        with self.assertRaises(ValueError):
            current_difficulty(0, -1, 500)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class StaticFieldsTests(unittest.TestCase):
    """`tags` and `formal` of the file are fixed strings the issue spells out exactly."""

    def test_tags(self):
        self.assertEqual(client_pow._POW.tags, ["blake2b-trailing-zeros", "blake2b"])

    def test_formal(self):
        self.assertIn(b"name=blake2b-trailing-zeros", POW_FORMAL)
        from src.utils import descriptor_file
        self.assertIn(b"class=" + descriptor_file.class_id("proof-of-work").encode(), POW_FORMAL)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ChallengeHmacTests(unittest.TestCase):
    """Nothing in a challenge may be changed by the caller holding it."""

    def setUp(self):
        self.client_id = _client_id()
        self.challenge = make_challenge(
            client_seed=self.client_id, difficulty=2, secret=SECRET, expires_at=FAR_FUTURE,
            nonce="00" * 16
        )

    def test_a_challenge_this_node_issued_is_accepted_and_gives_its_fields_back(self):
        client_id, nonce, difficulty = parse_and_verify_challenge(self.challenge, SECRET)
        self.assertEqual(client_id, self.client_id)
        self.assertEqual(nonce, "00" * 16)
        self.assertEqual(difficulty, 2)

    def test_a_modified_client_id_invalidates_the_mac(self):
        _, nonce, difficulty, expires_at, mac = self.challenge.split(":")
        forged = ":".join((_client_id(), nonce, difficulty, expires_at, mac))
        with self.assertRaises(PoWError):
            parse_and_verify_challenge(forged, SECRET)

    def test_a_modified_nonce_invalidates_the_mac(self):
        client_id, _, difficulty, expires_at, mac = self.challenge.split(":")
        forged = ":".join((client_id, "11" * 16, difficulty, expires_at, mac))
        with self.assertRaises(PoWError):
            parse_and_verify_challenge(forged, SECRET)

    def test_a_lowered_difficulty_invalidates_the_mac(self):
        # The attack the HMAC exists for: solve difficulty 1 and claim it was asked for.
        client_id, nonce, _, expires_at, mac = self.challenge.split(":")
        forged = ":".join((client_id, nonce, "1", expires_at, mac))
        with self.assertRaises(PoWError):
            parse_and_verify_challenge(forged, SECRET)

    def test_a_modified_mac_is_rejected(self):
        client_id, nonce, difficulty, expires_at, mac = self.challenge.split(":")
        flipped = ("0" if mac[0] != "0" else "1") + mac[1:]
        with self.assertRaises(PoWError):
            parse_and_verify_challenge(":".join((client_id, nonce, difficulty, expires_at, flipped)), SECRET)

    def test_a_modified_expiry_invalidates_the_mac(self):
        # The attack the expiry exists against: keep a challenge, then move its time.
        client_id, nonce, difficulty, _, mac = self.challenge.split(":")
        forged = ":".join((client_id, nonce, difficulty, str(FAR_FUTURE + 1), mac))
        with self.assertRaises(PoWError):
            parse_and_verify_challenge(forged, SECRET)

    def test_an_expired_challenge_is_refused_and_one_at_its_time_is_accepted(self):
        challenge = make_challenge(
            client_seed=_client_id(), difficulty=1, secret=SECRET, expires_at=1_000)
        parse_and_verify_challenge(challenge, SECRET, now=1_000)
        with self.assertRaises(PoWError):
            parse_and_verify_challenge(challenge, SECRET, now=1_001)

    def test_the_node_uses_its_own_clock_by_default(self):
        past = make_challenge(
            client_seed=_client_id(), difficulty=1, secret=SECRET,
            expires_at=int(time.time()) - 1)
        with self.assertRaises(PoWError):
            parse_and_verify_challenge(past, SECRET)

    def test_the_work_stops_when_the_deadline_passes(self):
        with self.assertRaises(PoWError):
            solve_pow(self.challenge, 8, deadline=time.time() - 1)

    def test_another_nodes_challenge_is_rejected(self):
        with self.assertRaises(PoWError):
            parse_and_verify_challenge(self.challenge, OTHER_SECRET)

    def test_a_malformed_challenge_is_rejected_rather_than_crashing(self):
        for bad in ("", "not-a-challenge", "a:b:c", "a:b:c:d:e:f", f"{self.client_id}:n:x:y:mac", "a:b:c:d"):
            with self.subTest(bad=bad), self.assertRaises(PoWError):
                parse_and_verify_challenge(bad, SECRET)

    def test_two_challenges_for_the_same_client_differ(self):
        # The nonce is what makes them differ; a fixed one would make the work reusable.
        a = make_challenge(client_seed=self.client_id, difficulty=1, secret=SECRET, expires_at=FAR_FUTURE)
        b = make_challenge(client_seed=self.client_id, difficulty=1, secret=SECRET, expires_at=FAR_FUTURE)
        self.assertNotEqual(a, b)

    def test_a_challenge_cannot_be_issued_for_a_client_id_that_is_not_a_uuid4(self):
        with self.assertRaises(PoWError):
            make_challenge(client_seed="not-a-uuid", difficulty=1, secret=SECRET, expires_at=FAR_FUTURE)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SolutionTests(unittest.TestCase):
    """The rule is exactly the one `POW_FORMAL` states."""

    def setUp(self):
        self.challenge = make_challenge(
            client_seed=_client_id(), difficulty=2, secret=SECRET, expires_at=FAR_FUTURE
        )

    def test_a_valid_solution_is_accepted(self):
        solution = solve_pow(self.challenge, 2)
        self.assertTrue(verify_solution(self.challenge, solution, 2))
        self.assertTrue(pow_digest(self.challenge, solution).endswith("00"))

    def test_an_invalid_solution_is_rejected(self):
        solution = solve_pow(self.challenge, 2)
        # One changed text in 256 is also a solution, so take one that is not.
        invalid = next(
            text for text in (f"{solution}x{n}" for n in itertools.count())
            if not pow_digest(self.challenge, text).endswith("00")
        )
        self.assertFalse(verify_solution(self.challenge, invalid, 2))

    def test_a_solution_for_a_lower_difficulty_is_rejected(self):
        easy = solve_pow(self.challenge, 1)
        self.assertTrue(verify_solution(self.challenge, easy, 1))
        # Only counts as difficulty 2 if it happened to earn a second zero.
        if not pow_digest(self.challenge, easy).endswith("00"):
            self.assertFalse(verify_solution(self.challenge, easy, 2))

    def test_a_solution_to_another_challenge_is_rejected(self):
        other = make_challenge(client_seed=_client_id(), difficulty=2, secret=SECRET, expires_at=FAR_FUTURE)
        self.assertFalse(verify_solution(self.challenge, solve_pow(other, 2), 2))

    def test_difficulty_zero_needs_no_solution(self):
        self.assertEqual(solve_pow(self.challenge, 0), "")
        self.assertTrue(verify_solution(self.challenge, "", 0))

    def test_a_very_long_challenge_is_refused_before_any_hashing(self):
        # The time of one hash grows with the challenge, so it overruns the deadline (#915).
        long = "a" * (client_pow.MAX_CHALLENGE_LENGTH + 1)
        with patch.object(client_pow, "pow_digest") as digest:
            with self.assertRaises(PoWError):
                solve_pow(long, 1)
        digest.assert_not_called()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ClientIdShapeTests(unittest.TestCase):
    def test_a_uuid4_hex_is_accepted(self):
        self.assertTrue(is_uuid4_hex(uuid4().hex))

    def test_anything_else_is_not(self):
        for bad in ("", "x" * 32, uuid4().hex[:31], uuid4().hex + "0", str(uuid4()),
                    uuid4().hex.upper(), None):
            with self.subTest(bad=bad):
                self.assertFalse(is_uuid4_hex(bad))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ServerSecretTests(unittest.TestCase):
    def test_the_secret_is_derived_from_the_node_identity_so_it_survives_a_restart(self):
        with patch.object(client_pow, "get_identity_mnemonic", return_value="a mnemonic"):
            first = client_pow.server_secret()
            second = client_pow.server_secret()
        self.assertEqual(first, second)
        self.assertEqual(len(first), 32)

    def test_a_different_identity_gives_a_different_secret(self):
        with patch.object(client_pow, "get_identity_mnemonic", return_value="a mnemonic"):
            first = client_pow.server_secret()
        with patch.object(client_pow, "get_identity_mnemonic", return_value="another one"):
            second = client_pow.server_secret()
        self.assertNotEqual(first, second)

    def test_a_node_with_no_identity_still_gets_a_secret(self):
        with patch.object(client_pow, "get_identity_mnemonic", return_value=None):
            secret = client_pow.server_secret()
        self.assertEqual(len(secret), 32)


# ----------------------------------------------------------------------------------
# The RPC itself, with the database and the client count stubbed. No row is ever
# inserted: 1500 clients is a number the difficulty is asked about, not a fixture.
# ----------------------------------------------------------------------------------

MANAGER_IMPORT_ERROR = None
try:
    # Before importing the manager: it builds a SQLConnection at import time, against
    # whatever `main.MAIN_DIR` says, which on a developer machine is not writable.
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.manager import manager
except Exception as import_exc:  # pragma: no cover - environment-dependent
    MANAGER_IMPORT_ERROR = import_exc


@unittest.skipIf(MANAGER_IMPORT_ERROR is not None,
                 f"Missing runtime dependencies: {MANAGER_IMPORT_ERROR}")
class GenerateClientTests(unittest.TestCase):
    def setUp(self):
        self.existing = set()
        self.client_count = 0
        self.created = []

        def add_client(client_id, balance_mu, last_usage, unlimited=False):
            # The real table has `id` as its primary key, so a duplicate raises rather
            # than overwriting a balance. Two racing requests for one id is what that
            # protects, and the stub has to behave the same way or the test is a lie.
            if client_id in self.existing:
                raise AssertionError(f"duplicate client id {client_id}")
            self.existing.add(client_id)
            self.created.append(client_id)

        patcher = patch.multiple(
            manager.sc,
            add_client=add_client,
            client_exists=lambda client_id: client_id in self.existing,
            count_clients_created=lambda: self.client_count,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        secret_patcher = patch.object(manager, "server_secret", return_value=SECRET)
        secret_patcher.start()
        self.addCleanup(secret_patcher.stop)

        for name in ("work_free_clients", "clients_per_difficulty_step"):
            limit_patcher = patch.object(manager, name, return_value=500)
            limit_patcher.start()
            self.addCleanup(limit_patcher.stop)

    # -- below the free limit ------------------------------------------------------

    def test_a_node_below_the_limit_creates_the_client_directly(self):
        self.client_count = 499
        client_id = _client_id()

        response = manager.generate_client_or_pow_required(client_seed=client_id)

        self.assertIsInstance(response, celaut_pb2.Client)
        self.assertEqual(response.client_id, make_client_id(client_id))
        self.assertEqual(self.created, [make_client_id(client_id)])

    def test_a_request_without_a_client_seed_is_refused_even_while_it_is_free(self):
        # The seed is required (issue #727): there is no support for a caller that sends none.
        self.client_count = 0

        with self.assertRaises(PoWError):
            manager.generate_client_or_pow_required()
        self.assertEqual(self.created, [])

    def test_the_returned_id_has_a_tag_that_the_node_verifies(self):
        self.client_count = 0
        response = manager.generate_client_or_pow_required(client_seed=_client_id())
        self.assertTrue(verify_client_id(response.client_id))
        self.assertEqual(self.created, [response.client_id])

    def test_a_seed_that_a_client_already_uses_is_refused_while_it_is_free(self):
        self.client_count = 0
        seed = _client_id()
        manager.generate_client_or_pow_required(client_seed=seed)
        with self.assertRaises(PoWError):
            manager.generate_client_or_pow_required(client_seed=seed)
        self.assertEqual(self.created, [make_client_id(seed)])

    def test_a_client_seed_that_is_not_a_uuid4_is_refused_even_while_it_is_free(self):
        self.client_count = 0
        with self.assertRaises(PoWError):
            manager.generate_client_or_pow_required(client_seed="../../etc/passwd")
        self.assertEqual(self.created, [])

    # -- at and above the limit ----------------------------------------------------

    def test_at_the_limit_the_node_asks_for_work_instead(self):
        self.client_count = 500
        client_id = _client_id()

        response = manager.generate_client_or_pow_required(client_seed=client_id)

        response = descriptor_blocks.inline(response)
        self.assertIsInstance(response, celaut_pb2.PoWRequired)
        self.assertEqual(response.difficulty, 1)
        from src.utils import descriptor_file
        self.assertEqual(
            descriptor_file.label(response.descriptor, response.bibliography),
            "blake2b-trailing-zeros")
        self.assertTrue(descriptor_file.equal(
            response.descriptor, response.bibliography,
            descriptor_file.as_message(client_pow._POW), None))
        # Nothing was created, and nothing was written down to remember the request.
        self.assertEqual(self.created, [])
        self.assertEqual(self.existing, set())

    def test_with_no_free_clients_the_first_client_costs_work(self):
        self.client_count = 0

        with patch.object(manager, "work_free_clients", return_value=0):
            response = manager.generate_client_or_pow_required(client_seed=_client_id())

        response = descriptor_blocks.inline(response)
        self.assertIsInstance(response, celaut_pb2.PoWRequired)
        self.assertEqual(response.difficulty, 1)
        self.assertEqual(self.created, [])

    def test_the_challenge_is_bound_to_the_client_id_that_was_asked_for(self):
        self.client_count = 500
        client_id = _client_id()

        response = manager.generate_client_or_pow_required(client_seed=client_id)

        self.assertEqual(parse_and_verify_challenge(response.challenge, SECRET)[0], client_id)

    def test_the_difficulty_follows_the_client_count(self):
        for count, expected in ((500, 1), (1000, 2), (1500, 3)):
            with self.subTest(clients=count):
                self.client_count = count
                response = manager.generate_client_or_pow_required(client_seed=_client_id())
                self.assertEqual(response.difficulty, expected)
                # And the same number is what the challenge will be checked against.
                self.assertEqual(
                    parse_and_verify_challenge(response.challenge, SECRET)[2], expected
                )

    def test_a_request_without_a_client_seed_is_refused_once_work_is_required(self):
        # There is nothing to bind a challenge to, and the node will not mint an id it
        # would then have to remember.
        self.client_count = 500
        with self.assertRaises(PoWError):
            manager.generate_client_or_pow_required()

    # -- the retry -----------------------------------------------------------------

    def _challenge_for(self, client_id, difficulty=1, expires_at=FAR_FUTURE):
        return make_challenge(client_seed=client_id, difficulty=difficulty, secret=SECRET,
                              expires_at=expires_at)

    def test_a_solved_challenge_creates_the_client_from_the_challenge(self):
        self.client_count = 500
        client_id = _client_id()
        challenge = self._challenge_for(client_id)

        response = manager.generate_client_or_pow_required(
            client_seed=client_id,
            challenge=challenge,
            solution=solve_pow(challenge, 1),
        )

        self.assertIsInstance(response, celaut_pb2.Client)
        self.assertEqual(response.client_id, make_client_id(client_id))
        self.assertEqual(self.created, [make_client_id(client_id)])

    def test_the_client_id_created_comes_from_the_challenge_not_from_the_request(self):
        # A caller that solves a challenge for A and asks for B gets A: the id outside
        # the challenge is never consulted.
        self.client_count = 500
        authenticated_id, decoy = _client_id(), _client_id()
        challenge = self._challenge_for(authenticated_id)

        response = manager.generate_client_or_pow_required(
            client_seed=decoy, challenge=challenge, solution=solve_pow(challenge, 1)
        )

        self.assertEqual(response.client_id, make_client_id(authenticated_id))
        self.assertEqual(self.created, [make_client_id(authenticated_id)])

    def test_a_wrong_solution_is_refused(self):
        self.client_count = 500
        client_id = _client_id()
        challenge = self._challenge_for(client_id)
        # A fixed string answers a difficulty-1 challenge by luck about one time in
        # sixteen, so take the first candidate that really does not.
        wrong = next(
            candidate for candidate in (f"definitely not it {n}" for n in range(1000))
            if not verify_solution(challenge, candidate, 1)
        )

        with self.assertRaises(PoWError):
            manager.generate_client_or_pow_required(
                client_seed=client_id, challenge=challenge, solution=wrong
            )
        self.assertEqual(self.created, [])

    def test_a_forged_challenge_is_refused_before_any_hashing(self):
        self.client_count = 500
        client_id = _client_id()
        challenge = self._challenge_for(client_id, difficulty=3)
        # Claim it was only ever difficulty 1, keeping the MAC.
        cid, nonce, _, expires_at, mac = challenge.split(":")
        forged = ":".join((cid, nonce, "1", expires_at, mac))

        with patch.object(manager, "verify_solution") as verify:
            with self.assertRaises(PoWError):
                manager.generate_client_or_pow_required(
                    client_seed=client_id, challenge=forged, solution=solve_pow(forged, 1)
                )
        verify.assert_not_called()
        self.assertEqual(self.created, [])

    def test_an_existing_client_id_is_refused_before_the_pow_is_validated(self):
        # The ordering the issue calls out (§8): the expensive check never runs for an
        # id that was never going to be created.
        self.client_count = 500
        client_id = _client_id()
        self.existing.add(make_client_id(client_id))
        challenge = self._challenge_for(client_id)
        solution = solve_pow(challenge, 1)

        with patch.object(manager, "verify_solution") as verify:
            with self.assertRaises(PoWError):
                manager.generate_client_or_pow_required(
                    client_seed=client_id, challenge=challenge, solution=solution
                )

        verify.assert_not_called()
        self.assertEqual(self.created, [])

    def test_a_solution_cannot_be_spent_twice(self):
        # The replay defence, which falls out of the check above rather than out of
        # stored state: the first attempt creates the id, the second finds it taken.
        self.client_count = 500
        client_id = _client_id()
        challenge = self._challenge_for(client_id)
        solution = solve_pow(challenge, 1)

        manager.generate_client_or_pow_required(
            client_seed=client_id, challenge=challenge, solution=solution
        )
        with self.assertRaises(PoWError):
            manager.generate_client_or_pow_required(
                client_seed=client_id, challenge=challenge, solution=solution
            )
        self.assertEqual(self.created, [make_client_id(client_id)])

    def test_nothing_is_written_between_the_challenge_and_the_retry(self):
        # §15: no temporary record of a pending client_id. The only write in the whole
        # exchange is the client itself, at the end.
        self.client_count = 500
        client_id = _client_id()

        challenge = manager.generate_client_or_pow_required(client_seed=client_id).challenge
        self.assertEqual(self.created, [])
        self.assertEqual(self.existing, set())

        difficulty = parse_and_verify_challenge(challenge, SECRET)[2]
        manager.generate_client_or_pow_required(
            client_seed=client_id,
            challenge=challenge,
            solution=solve_pow(challenge, difficulty),
        )
        self.assertEqual(self.created, [make_client_id(client_id)])

    # -- concurrency ---------------------------------------------------------------

    def test_a_challenge_survives_the_global_difficulty_rising_under_it(self):
        # §16: the node asked for 1, other clients arrived, and the node now asks
        # newcomers for 2. The work already done is still the work that was asked for.
        self.client_count = 500
        client_id = _client_id()
        challenge = self._challenge_for(client_id, difficulty=1)
        solution = solve_pow(challenge, 1)

        self.client_count = 1000  # global difficulty is now 2

        response = manager.generate_client_or_pow_required(
            client_seed=client_id, challenge=challenge, solution=solution
        )

        self.assertIsInstance(response, celaut_pb2.Client)
        self.assertEqual(response.client_id, make_client_id(client_id))

    def test_a_challenge_is_not_made_easier_by_the_global_difficulty_falling(self):
        # The other direction, which is the one that would be an exploit: a challenge
        # issued at 2 is still checked at 2 even if the node is currently giving
        # clients away for free.
        self.client_count = 1000
        client_id = _client_id()
        challenge = self._challenge_for(client_id, difficulty=2)
        too_easy = solve_pow(challenge, 1)

        self.client_count = 0  # global difficulty is now 0

        if not pow_digest(challenge, too_easy).endswith("00"):
            with self.assertRaises(PoWError):
                manager.generate_client_or_pow_required(
                    client_seed=client_id, challenge=challenge, solution=too_easy
                )
            self.assertEqual(self.created, [])

    # -- the whole exchange --------------------------------------------------------

    def test_the_full_two_step_exchange(self):
        self.client_count = 1000
        client_id = uuid4().hex

        first = manager.generate_client_or_pow_required(client_seed=client_id)
        first = descriptor_blocks.inline(first)
        self.assertIsInstance(first, celaut_pb2.PoWRequired)
        self.assertEqual(first.difficulty, 2)

        second = manager.generate_client_or_pow_required(
            client_seed=client_id,
            challenge=first.challenge,
            solution=solve_pow(first.challenge, first.difficulty),
        )
        self.assertIsInstance(second, celaut_pb2.Client)
        self.assertEqual(second.client_id, make_client_id(client_id))
        self.assertEqual(self.created, [make_client_id(client_id)])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LocalDeadlineTests(unittest.TestCase):
    def test_the_time_to_live_is_counted_from_the_moment_the_message_came(self):
        self.assertEqual(client_pow.local_deadline(1_060, 1_000, received_at=5_000.0), 5_060.0)

    def test_an_expiry_before_the_issue_time_is_already_dead(self):
        self.assertEqual(client_pow.local_deadline(900, 1_000, received_at=5_000.0), 5_000.0)

    def test_no_issued_at_leaves_the_absolute_time(self):
        self.assertEqual(client_pow.local_deadline(1_060, 0, received_at=5_000.0), 1_060.0)

    def test_no_expiry_is_no_deadline(self):
        self.assertIsNone(client_pow.local_deadline(0, 1_000, received_at=5_000.0))
        self.assertIsNone(client_pow.local_deadline(0, 0, received_at=5_000.0))


@unittest.skipIf(MANAGER_IMPORT_ERROR is not None,
                 f"Missing runtime dependencies: {MANAGER_IMPORT_ERROR}")
class ChallengeExpiryTests(unittest.TestCase):
    """The challenge has an expiry (issue #727). The node and the node as a client both use it.

    ``required_message`` is replaced by a plain ``PoWRequired``: it reads the PoW descriptor
    file, and this class is about the time, not about that file.
    """

    def setUp(self):
        self.created = []
        patcher = patch.multiple(
            manager.sc,
            add_client=lambda client_id, balance_mu, last_usage, unlimited=False:
                self.created.append(client_id),
            client_exists=lambda client_id: False,
            count_clients_created=lambda: 500,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        for name, value in (
            ("server_secret", SECRET),
        ):
            p = patch.object(manager, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        for name in ("work_free_clients", "clients_per_difficulty_step"):
            p = patch.object(manager, name, return_value=500)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(
            manager, "required_message",
            side_effect=lambda challenge, difficulty, expires_at=0, issued_at=0:
                celaut_pb2.PoWRequired(challenge=challenge, difficulty=difficulty,
                                       expires_at=expires_at, issued_at=issued_at),
        )
        p.start()
        self.addCleanup(p.stop)

    # -- the node as a server ------------------------------------------------------

    def test_the_challenge_and_the_message_carry_the_configured_time(self):
        with patch.object(manager, "pow_challenge_valid_seconds", return_value=90), \
             patch("time.time", return_value=1_000_000.0):
            response = manager.generate_client_or_pow_required(client_seed=_client_id())
        self.assertEqual(response.expires_at, 1_000_090)
        self.assertEqual(response.issued_at, 1_000_000)
        self.assertEqual(response.challenge.split(":")[3], "1000090")

    def test_the_time_comes_from_config_and_a_bad_value_falls_back_to_the_default(self):
        for raw, expected in ((30, 30), ("45", 45), (0, 600), (-5, 600), ("x", 600), (None, 600)):
            with self.subTest(raw=raw), \
                 patch.object(manager.env_manager, "get", return_value=raw):
                self.assertEqual(manager.pow_challenge_valid_seconds(), expected)

    def test_a_solution_to_an_expired_challenge_is_refused_before_any_hashing(self):
        seed = _client_id()
        challenge = make_challenge(
            client_seed=seed, difficulty=1, secret=SECRET, expires_at=int(time.time()) - 1)
        with patch.object(manager, "verify_solution") as verify:
            with self.assertRaises(PoWError):
                manager.generate_client_or_pow_required(
                    client_seed=seed, challenge=challenge, solution=solve_pow(challenge, 1))
        verify.assert_not_called()
        self.assertEqual(self.created, [])

    def test_a_new_challenge_for_the_same_seed_works_after_the_first_expired(self):
        seed = _client_id()
        old = make_challenge(
            client_seed=seed, difficulty=1, secret=SECRET, expires_at=int(time.time()) - 1)
        with self.assertRaises(PoWError):
            manager.generate_client_or_pow_required(client_seed=seed, challenge=old, solution="0")
        fresh = manager.generate_client_or_pow_required(client_seed=seed)
        answer = manager.generate_client_or_pow_required(
            client_seed=seed, challenge=fresh.challenge, solution=solve_pow(fresh.challenge, 1))
        self.assertEqual(answer.client_id, make_client_id(seed))

    # -- the node as a client ------------------------------------------------------

    def _required(self, expires_at, challenge="c", issued_at=0):
        return celaut_pb2.PoWRequired(
            challenge=challenge, difficulty=0, expires_at=expires_at, issued_at=issued_at)

    def _mint(self, answers):
        calls = []

        def generate_client(channel, **kwargs):
            calls.append(kwargs)
            return answers.pop(0)

        with patch.object(manager.BeeClient, "generate_client", side_effect=generate_client):
            return manager._mint_client_over_channel(object(), client_seed=_client_id()), calls

    def test_a_challenge_in_time_is_solved_and_sent_back(self):
        client = celaut_pb2.Client(client_id="the id")
        result, calls = self._mint([self._required(int(time.time()) + 60), client])
        self.assertEqual(result, "the id")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1]["challenge"], "c")

    def test_the_validity_does_not_depend_on_the_clock_of_the_peer(self):
        # The clock of the peer is one year behind. Both times are from that clock, so the
        # challenge lives 60 seconds and is solved. Compared with the local clock it would
        # look expired.
        client = celaut_pb2.Client(client_id="the id")
        behind = int(time.time()) - 365 * 24 * 3600
        result, calls = self._mint([self._required(behind + 60, issued_at=behind), client])
        self.assertEqual(result, "the id")
        self.assertEqual(len(calls), 2)

    def test_a_peer_clock_far_ahead_does_not_make_a_dead_challenge_live(self):
        # expires_at == issued_at: no time to live, whatever the clocks say.
        client = celaut_pb2.Client(client_id="the id")
        ahead = int(time.time()) + 365 * 24 * 3600
        result, calls = self._mint([
            self._required(ahead, "old", issued_at=ahead),
            self._required(ahead + 60, "new", issued_at=ahead), client])
        self.assertEqual(result, "the id")
        self.assertEqual(calls[2]["challenge"], "new")

    def test_a_peer_that_sends_no_issued_at_is_compared_with_the_local_clock(self):
        late = lambda: self._required(int(time.time()) - 5)
        result, calls = self._mint([late(), late()])
        self.assertIsNone(result)

    def test_a_peer_that_sends_no_time_is_not_checked(self):
        client = celaut_pb2.Client(client_id="the id")
        result, calls = self._mint([self._required(0), client])
        self.assertEqual(result, "the id")
        self.assertEqual(len(calls), 2)

    def test_a_challenge_that_is_already_late_is_replaced_once(self):
        client = celaut_pb2.Client(client_id="the id")
        late = self._required(int(time.time()) - 5, "old")
        result, calls = self._mint([late, self._required(int(time.time()) + 60, "new"), client])
        self.assertEqual(result, "the id")
        # The first call, the new challenge, and the answer: the late one was never sent.
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[2]["challenge"], "new")

    def test_a_challenge_that_expires_during_the_work_is_replaced_once(self):
        client = celaut_pb2.Client(client_id="the id")
        answers = [self._required(int(time.time()) + 60, "old"),
                   self._required(int(time.time()) + 60, "new"), client]
        with patch.object(manager, "solve_pow",
                          side_effect=[PoWError("The challenge expired before the work ended."), ""]):
            result, calls = self._mint(answers)
        self.assertEqual(result, "the id")
        self.assertEqual(calls[2]["challenge"], "new")

    def test_two_late_challenges_in_a_row_are_a_failure_with_no_endless_loop(self):
        late = lambda: self._required(int(time.time()) - 5)
        result, calls = self._mint([late(), late()])
        self.assertIsNone(result)
        self.assertEqual(len(calls), 2)


@unittest.skipIf(MANAGER_IMPORT_ERROR is not None,
                 f"Missing runtime dependencies: {MANAGER_IMPORT_ERROR}")
class AssociateClientIdOnChannelTests(unittest.TestCase):
    """associate_client_id_on_channel (issue #428): the outbound half of
    AssociateClient. Cheap enough to call defensively, so the one thing worth
    pinning here is that it never reaches the network with nothing to sign."""

    def test_no_identity_configured_short_circuits_before_touching_the_channel(self):
        from src.identity import node_identity as ni

        channel_touched = []

        class _ChannelThatMustNotBeUsed:
            def __getattr__(self, name):
                channel_touched.append(name)
                raise AssertionError("channel should not have been touched")

        with patch.object(ni, "get_node_public_key_hex", return_value=None):
            result = manager.associate_client_id_on_channel(
                _ChannelThatMustNotBeUsed(), uuid4().hex
            )

        self.assertFalse(result)
        self.assertEqual(channel_touched, [])


@unittest.skipIf(MANAGER_IMPORT_ERROR is not None,
                 f"Missing runtime dependencies: {MANAGER_IMPORT_ERROR}")
class ConfiguredLimitTests(unittest.TestCase):
    def test_the_defaults(self):
        with patch.object(manager.env_manager, "get", side_effect=lambda key, default=None: default):
            self.assertEqual(manager.work_free_clients(), 500)
            self.assertEqual(manager.clients_per_difficulty_step(), 500)

    def test_each_limit_reads_its_key(self):
        values = {
            "free_tier.WORK_FREE_CLIENTS": 0,
            "free_tier.CLIENTS_PER_DIFFICULTY_STEP": 7,
        }
        with patch.object(manager.env_manager, "get", side_effect=lambda key, default=None: values[key]):
            self.assertEqual(manager.work_free_clients(), 0)
            self.assertEqual(manager.clients_per_difficulty_step(), 7)

    def test_a_nonsense_configured_value_gives_the_default(self):
        # config_validation refuses these at load. An RPC with no authentication
        # must not fail on them.
        for name, bad_values in (
            ("work_free_clients", (-1, "", "many")),
            ("clients_per_difficulty_step", (0, -1, "", "many")),
        ):
            for bad in bad_values:
                with self.subTest(name=name, bad=bad):
                    with patch.object(manager.env_manager, "get", return_value=bad):
                        self.assertEqual(getattr(manager, name)(), 500)


VALIDATION_IMPORT_ERROR = None
try:
    import yaml

    from src.utils.config_validation import ConfigValidationError, validate_pricing_config
except Exception as import_exc:  # pragma: no cover - environment-dependent
    VALIDATION_IMPORT_ERROR = import_exc


@unittest.skipIf(VALIDATION_IMPORT_ERROR is not None,
                 f"Missing runtime dependencies: {VALIDATION_IMPORT_ERROR}")
class ConfigValidationTests(unittest.TestCase):
    @staticmethod
    def _example_config():
        import os
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "config.example.yaml"), encoding="utf-8") as handle:
            return yaml.safe_load(handle)

    def test_the_shipped_example_config_declares_the_keys_and_validates(self):
        config = self._example_config()
        self.assertEqual(config["free_tier"]["WORK_FREE_CLIENTS"], 500)
        self.assertEqual(config["free_tier"]["CLIENTS_PER_DIFFICULTY_STEP"], 500)
        validate_pricing_config(config, warn=lambda message: None)

    def test_the_smallest_values_are_accepted(self):
        config = self._example_config()
        config["free_tier"]["WORK_FREE_CLIENTS"] = 0
        config["free_tier"]["CLIENTS_PER_DIFFICULTY_STEP"] = 1
        validate_pricing_config(config, warn=lambda message: None)

    def test_a_bad_value_is_refused_at_load(self):
        for key, bad_values in (
            ("WORK_FREE_CLIENTS", (-1, 1.5, True, "many", None)),
            ("CLIENTS_PER_DIFFICULTY_STEP", (0, -1, 1.5, True, "many", None)),
        ):
            for bad in bad_values:
                with self.subTest(key=key, bad=bad):
                    config = self._example_config()
                    config["free_tier"][key] = bad
                    with self.assertRaises(ConfigValidationError):
                        validate_pricing_config(config, warn=lambda message: None)


# ----------------------------------------------------------------------------------
# The wire. GenerateClient can now answer with either of two messages, which only
# works if both ends agree on an index for each -- bee-rpc numbers a lone message 1 by
# itself, so a Client and a PoWRequired would collide there and the caller could not
# tell them apart.
# ----------------------------------------------------------------------------------

WIRE_IMPORT_ERROR = None
try:
    from bee_rpc import buffer_pb2 as bee_buffer_pb2
    from bee_rpc import client as bee
    from protos.gateway_bee import GenerateClient_output_indices
except Exception as import_exc:  # pragma: no cover - environment-dependent
    WIRE_IMPORT_ERROR = import_exc


@unittest.skipIf(WIRE_IMPORT_ERROR is not None or MANAGER_IMPORT_ERROR is not None,
                 f"Missing runtime dependencies: {WIRE_IMPORT_ERROR or MANAGER_IMPORT_ERROR}")
class GenerateClientWireTests(unittest.TestCase):
    @staticmethod
    def _round_trip(message, indices):
        buffers = list(bee.serialize_to_buffer(message_iterator=message, indices=dict(indices)))
        return next(bee.parse_from_buffer(
            request_iterator=iter(buffers),
            indices=dict(indices),
            partitions_message_mode=True,
        ), None)

    def test_the_two_responses_stay_distinguishable(self):
        client = celaut_pb2.Client(client_id=uuid4().hex)
        pow_required = celaut_pb2.PoWRequired(
            descriptor=celaut_pb2.Descriptor(
                parts=[celaut_pb2.Descriptor.Part(text=POW_FORMAL)]),
            challenge="a:b:1:c", difficulty=1,
        )

        for sent in (client, pow_required):
            with self.subTest(message=type(sent).__name__):
                received = self._round_trip(sent, GenerateClient_output_indices)
                self.assertIsInstance(received, type(sent))
                self.assertEqual(received, sent)

    def test_a_request_carrying_a_challenge_survives_the_round_trip(self):
        sent = celaut_pb2.Client(
            client_id=uuid4().hex, challenge="a:b:1:c", pow_solution="7"
        )
        received = self._round_trip(sent, {1: celaut_pb2.Client})
        self.assertEqual(received, sent)

    def test_a_caller_that_sends_nothing_is_read_as_no_request(self):
        # Protocol compatibility: bee.client_grpc with no input sends an Empty, which
        # parses to nothing here. The handler treats that as the first attempt with no
        # proposed id -- which on a node below its free limit is the whole exchange.
        buffers = list(bee.serialize_to_buffer(
            message_iterator=bee_buffer_pb2.Empty(), indices={}
        ))
        received = next(bee.parse_from_buffer(
            request_iterator=iter(buffers),
            indices=celaut_pb2.Client,
            partitions_message_mode=True,
        ), None)
        self.assertIsNone(received)


if __name__ == "__main__":
    unittest.main()
