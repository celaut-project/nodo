"""A node does not delegate to a peer that is stricter than itself (#979).

"Stricter" is a condition with which the peer can do to the instance something that the
client of this node did not accept. Real terms, quotes and launches; the peers and the
gRPC calls are simulated.
"""
import time
import unittest
from unittest.mock import patch

from protos import celaut_pb2 as celaut
from src.balancers.execution_balancer import execution_balancer as balancer
from src.gateway.iterables import estimated_cost_iterable as cost_mod
from src.gateway.launcher import launch_service as launcher
from src.utils import descriptor_file, quantities, terms
from src.utils.cost_functions import delegated_price, peer_quotes, signed_offer
from src.utils.tools.query_cache import QueryCache
from tests import test_offer_one_start as one_start
from tests.test_offer_conditions_kept import _Window
from tests.test_offer_one_start import IDLE, SERVICE_ID, _metadata, _service

RECLAIM = "terms/conditions/hibernated-reclaim.descriptor"
GROWTH = "terms/conditions/closed-growth.descriptor"
CURVE = "terms/conditions/scarcity-curve.descriptor"
NOTICE = "terms/promises/stop-notice.descriptor"
UNKNOWN = "terms/promises/share-cost.descriptor"  # A term that is not a known condition.


def raw(rel, value=b""):
    return terms.make(rel, value)


def hours(text):
    return raw(terms.SCHEDULE, text.encode())


def closing(name):
    return raw(terms.ON_CLOSE, name.encode())


def resources():
    service = _service()
    return quantities.local_resources(
        service.container.resources, descriptor_file.bibliography_of(service))


def offer(*conditions, notice=None):
    promises = [] if notice is None else [raw(NOTICE, str(notice).encode())]
    return celaut.EstimatedCost(conditions=conditions, promises=promises)


class TheTable(unittest.TestCase):
    def stricter(self, peer, client, words=""):
        reason = terms.stricter_than(peer, client)
        self.assertIsNotNone(reason)
        self.assertIn(words, reason)

    def allowed(self, peer, client):
        self.assertIsNone(terms.stricter_than(peer, client))

    def test_schedule(self):
        self.stricter(offer(hours("540-1020")), offer(), "closed at 00:00")
        self.stricter(offer(hours("600-1020")), offer(hours("540-1020")), "closed at 09:00")
        self.stricter(offer(hours("540-1019")), offer(hours("540-1020")), "closed at 16:59")
        self.allowed(offer(hours("480-1080")), offer(hours("540-1020")))
        self.allowed(offer(hours("540-1020")), offer(hours("540-1020")))
        self.allowed(offer(), offer(hours("540-1020")))

    def test_schedule_past_midnight(self):
        client = offer(hours("1320-120"))
        self.allowed(offer(hours("1260-180")), client)
        self.allowed(offer(hours("0-120,1320-0")), client)
        self.stricter(offer(hours("1320-60")), client, "closed at 01:00")
        self.stricter(offer(hours("0-120")), client, "closed at 22:00")
        self.allowed(offer(hours("1320-120")), offer(hours("0-60")))

    def test_two_spans_that_fill_the_day_are_always_open(self):
        self.allowed(offer(hours("0-720,720-0")), offer())

    def test_a_span_with_no_minute_is_always_closed(self):
        self.stricter(offer(hours("600-600")), offer(hours("540-1020")))

    def test_on_close(self):
        order = ("refuse", "hibernate", "stop")
        for i, peer in enumerate(order):
            for j, client in enumerate(order):
                with self.subTest(peer=peer, client=client):
                    check = self.stricter if i > j else self.allowed
                    check(offer(hours("540-1020"), closing(peer)),
                          offer(hours("540-1020"), closing(client)))

    def test_on_close_with_no_condition_is_refuse(self):
        self.stricter(offer(hours("540-1020"), closing("hibernate")), offer(hours("540-1020")))
        self.allowed(offer(hours("540-1020")), offer(hours("540-1020"), closing("refuse")))

    def test_on_close_does_nothing_with_no_schedule(self):
        self.allowed(offer(closing("stop")), offer())
        # The client has no schedule, so its node never stops the instance at a close.
        self.stricter(offer(hours("0-720,720-0"), closing("stop")), offer(closing("stop")),
                      "on-close is stop")

    def test_the_conditions_with_no_value(self):
        for rel, name in ((GROWTH, "closed-growth"), (RECLAIM, "hibernated-reclaim")):
            with self.subTest(name=name):
                self.stricter(offer(raw(rel)), offer(), name)
                self.allowed(offer(raw(rel)), offer(raw(rel)))
                self.allowed(offer(), offer(raw(rel)))

    def test_an_unknown_condition(self):
        self.stricter(offer(raw(UNKNOWN)), offer(), "does not know")
        self.stricter(offer(raw(UNKNOWN)), offer(raw(UNKNOWN)), "does not know")

    def test_a_value_that_the_node_cannot_read(self):
        everything = offer(hours("540-1020"), closing("stop"), raw(GROWTH), raw(RECLAIM))
        for policy in (hours("9-late"), hours(""), hours("540-1440"), closing("pause"),
                       closing(""), raw(terms.ON_CLOSE, b"\xff"), raw(GROWTH, b"1"),
                       raw(RECLAIM, b"1")):
            with self.subTest(value=policy.value):
                self.stricter(offer(policy), everything, "cannot read")

    def test_scarcity_curve_is_not_part_of_the_comparison(self):
        self.allowed(offer(raw(CURVE, b"den=1\nnum=2\n")), offer())

    def test_stop_notice(self):
        self.stricter(offer(), offer(notice=15), "promises none")
        self.stricter(offer(notice=14), offer(notice=15), "promises 14")
        self.allowed(offer(notice=15), offer(notice=15))
        self.allowed(offer(notice=60), offer(notice=15))
        self.allowed(offer(), offer())
        self.allowed(offer(notice=1), offer())
        for value in ("-20", "2_0", "", "\u0662\u0660"):
            with self.subTest(value=value):
                self.stricter(offer(notice=value), offer(notice=15), "promises none")

    def test_the_example_of_the_issue(self):
        def terms_of(spans, close):
            return offer(raw(RECLAIM), hours(spans), closing(close), raw(GROWTH))

        client = terms_of("480-1200", "hibernate")
        self.allowed(terms_of("420-1320", "hibernate"), client)
        self.stricter(terms_of("540-1020", "hibernate"), client)
        self.stricter(terms_of("480-1200", "stop"), client)
        self.allowed(offer(raw(RECLAIM)), client)

    def test_the_terms_of_a_signed_quote(self):
        """The formals of a quote are references into the bibliography of its body."""
        from src.identity import signed
        from src.identity.node_identity import _cached_keypair
        signer = one_start._Signer()
        key = _cached_keypair(signer.mnemonic)[1]

        def opened(content):
            return signed_offer.verify(signed.wrap_with(content, key), signer.peer_id)

        client = offer(raw(RECLAIM), notice=15)
        self.allowed(opened(offer(raw(RECLAIM), raw(CURVE, b"den=1\nnum=1\n"), notice=15)), client)
        self.stricter(opened(offer(raw(RECLAIM), notice=5)), client, "promises 5")
        self.stricter(opened(offer(raw(GROWTH), notice=15)), client, "closed-growth")
        self.stricter(opened(offer(raw(UNKNOWN), notice=15)), client, "does not know")


class _Peers(_Window, one_start.TheCallerSendsEachOfferOnce):
    """A node that only delegates, and two peers whose terms the test sets."""

    # The tests of the base classes run in their own modules.
    locals().update({name: None for name in dir(one_start.TheCallerSendsEachOfferOnce)
                     if name.startswith("test_")})
    CONFIG = one_start.TheCallerSendsEachOfferOnce.CONFIG

    def setUp(self):
        super().setUp()
        self.patch(launcher, "descends_from_dev_client", return_value=False)
        self.set_window()
        for peer in (self.peer, self.other):
            peer.terms = offer(raw(RECLAIM))
            peer.valid_for = 60
            peer.sign = self.signer_of(peer)

    def signer_of(self, peer):
        real = peer.sign

        def sign(price, valid_until=None):
            from src.identity import signed
            until = int(time.time()) + peer.valid_for if peer.valid_for else 0
            content = signed_offer.content(real(price, valid_until=until))
            content.conditions.extend(peer.terms.conditions)
            content.promises.extend(peer.terms.promises)
            return signed.wrap_with(content, peer.key())
        return sign

    def begin(self, **kwargs):
        return self.launch(initial_mu=10 ** 9, **kwargs)

    def forget(self):
        """The quotes that the node remembers are past."""
        QueryCache().invalidate("peer-quote")

    def starts(self):
        return len(self.peer.sent), len(self.other.sent)

    def refused(self, words="Unable to launch", **kwargs):
        funds, before = self.funds(), self.starts()
        with self.assertRaisesRegex(Exception, words):
            self.begin(**kwargs)
        self.assertEqual((self.funds(), self.starts()), (funds, before))


class TheBalancer(_Peers):
    def test_two_nodes_with_the_same_conditions_can_delegate(self):
        self.begin()
        self.assertEqual(self.starts(), (1, 0))
        self.assertNotEqual(self.peer.sent, [b""])  # Its valid offer goes with the start.

    def test_the_default_configuration_gives_conditions_that_a_twin_accepts(self):
        own = terms.client_terms()
        self.assertTrue(terms.find(own.conditions, RECLAIM))
        self.assertIsNone(terms.stricter_than(own, own))

    def test_a_stricter_peer_is_not_used_and_the_other_one_is(self):
        self.peer.terms = offer(raw(RECLAIM), hours("540-1020"), closing("stop"), raw(GROWTH))
        self.begin()
        self.assertEqual(self.starts(), (0, 1))

    def test_a_weaker_peer_is_used(self):
        self.peer.terms = offer()
        self.begin()
        self.assertEqual(self.starts(), (1, 0))

    def test_no_start_when_each_peer_is_stricter(self):
        self.peer.terms = self.other.terms = offer(raw(UNKNOWN))
        self.refused()

    def test_a_quote_that_does_not_commit_the_peer(self):
        self.peer.valid_for = self.other.valid_for = 0
        self.begin()
        self.assertEqual(self.peer.sent, [b""])  # A start with no offer.
        self.peer.terms = self.other.terms = offer(hours("540-1020"))
        self.forget()
        self.refused()

    def test_a_node_with_a_window_accepts_a_peer_that_is_open_in_it(self):
        self.set_window(("08:00", "20:00"), on_close="hibernate")
        node = [raw(RECLAIM), closing("hibernate"), raw(GROWTH)]
        self.peer.terms = offer(hours("540-1020"), *node)
        self.other.terms = offer(hours("420-1320"), *node)
        self.begin()
        self.assertEqual(self.starts(), (0, 1))

    def test_a_node_with_no_grace_period_gives_no_reclaim(self):
        self.grace = 0
        self.refused()

    def test_a_stricter_peer_does_not_change_the_price_of_the_node(self):
        self.peer.terms = offer(raw(UNKNOWN))
        self.peer.price, self.other.price = 10 ** 8, 10 ** 6
        own = celaut.EstimatedCost(maintenance_seconds_loop=10)
        found = list(balancer.execution_balancer(
            service_id=SERVICE_ID, resources=resources(),
            metadata=_metadata(), configuration=celaut.Configuration(), own=own))
        self.assertEqual([peer for peer, _ in found], [self.other.signer.peer_id])
        self.assertEqual(own.init_maintenance_cost.n, "1000000")

    def test_with_no_terms_of_the_client_the_balancer_uses_those_of_now(self):
        self.peer.terms = offer(hours("540-1020"))
        found = list(balancer.execution_balancer(
            service_id=SERVICE_ID, resources=resources(),
            metadata=_metadata(), configuration=celaut.Configuration()))
        self.assertEqual([peer for peer, _ in found], [self.other.signer.peer_id])


class TheOfferOfTheClient(_Peers):
    """A start with a valid offer has the conditions of that offer."""

    WINDOW = (hours("540-1020"), closing("stop"), raw(GROWTH), raw(RECLAIM))

    def setUp(self):
        super().setUp()
        self.set_window(("09:00", "17:00"), on_close="stop")
        self.with_window = self.offer(IDLE)
        self.set_window()
        self.with_none = self.offer(IDLE)
        self.peer.terms = self.other.terms = offer(*self.WINDOW)

    def test_its_conditions_count_and_not_the_ones_of_now(self):
        self.begin(offer=self.with_window)
        self.assertEqual(self.starts(), (1, 0))
        self.set_window(("09:00", "17:00"), on_close="stop")
        self.refused(offer=self.with_none)

    def test_with_no_offer_the_conditions_of_now_count(self):
        self.refused()
        self.set_window(("09:00", "17:00"), on_close="stop")
        self.begin()
        self.assertEqual(self.starts(), (1, 0))

    def test_the_forced_setting_takes_the_conditions_of_now(self):
        self.values["activity_window.FORCE_ACTUAL_ON_CLOSE_POLICY"] = True
        self.refused(offer=self.with_window)
        self.set_window(("09:00", "17:00"), on_close="stop")
        self.begin(offer=self.with_none)
        self.assertEqual(self.starts(), (1, 0))

    def test_its_stop_notice_counts(self):
        self.peer.terms = offer(raw(RECLAIM), notice=5)
        self.other.terms = offer(raw(RECLAIM), notice=20)
        real = terms.node_terms

        def with_notice(*args, **kwargs):
            found = real(*args, **kwargs)
            found["promises"].append(raw(NOTICE, b"15"))
            return found

        with patch.object(terms, "node_terms", side_effect=with_notice):
            promised = self.offer(IDLE)
        self.begin(offer=promised)
        self.assertEqual(self.starts(), (0, 1))
        self.begin()  # A client with no promise: the peer needs none.
        self.assertEqual(self.starts(), (1, 1))


class TheNewQuoteOfTheClaim(_Peers):
    """The offer of the remembered quote went with another start: the peer is asked again."""

    def setUp(self):
        super().setUp()
        self.other.quote = lambda *a, **k: None
        self.begin()
        self.assertEqual(self.starts(), (1, 0))

    def test_a_new_quote_that_is_not_stricter_is_used(self):
        self.begin()
        self.assertEqual((self.starts(), self.peer.quotes), ((2, 0), 2))

    def test_a_new_quote_that_is_stricter_is_refused(self):
        self.peer.terms = offer(raw(RECLAIM), hours("540-1020"))
        self.refused("stricter than this node: its schedule is closed")

    def test_a_stricter_quote_that_another_launch_took_is_refused_too(self):
        self.peer.terms = offer(raw(RECLAIM), hours("540-1020"))
        taken = self.peer.sign(self.peer.price)
        self.assertTrue(peer_quotes.claim(self.peer.signer.peer_id, taken))
        with patch.object(self.peer, "sign", return_value=taken):
            self.refused("stricter than this node")

    def test_a_stricter_quote_that_does_not_commit_the_peer_is_refused_too(self):
        self.peer.valid_for = 0
        self.peer.terms = offer(raw(UNKNOWN))
        self.refused("does not know")


class TheForcedPeer(_Peers):
    def setUp(self):
        super().setUp()
        self.patch(launcher.sc, "pop_forced_execution_peer",
                   return_value=self.peer.signer.peer_id)
        self.patch(launcher.sc, "peer_exists", return_value=True)

    def test_a_peer_that_is_not_stricter_runs_it(self):
        self.begin()
        self.assertEqual(self.starts(), (1, 0))

    def test_a_stricter_peer_is_refused_and_no_other_one_is_tried(self):
        self.peer.terms = offer(raw(RECLAIM), hours("540-1020"))
        self.refused("stricter than this node: its schedule is closed at 00:00")

    def test_a_new_quote_that_is_stricter_is_refused(self):
        self.begin()
        self.peer.terms = offer(raw(GROWTH))
        self.refused("stricter than this node: it has the condition closed-growth")

    def test_the_offer_of_the_client_counts(self):
        self.set_window(("09:00", "17:00"), on_close="stop")
        accepted = self.offer(IDLE)
        self.set_window()
        self.peer.terms = offer(raw(RECLAIM), hours("540-1020"), closing("stop"))
        self.begin(offer=accepted)
        self.assertEqual(self.starts(), (1, 0))


class TheDelegatedOffer(_Peers):
    """The offer of a node for a service that only a peer runs."""

    def ask(self):
        node = cost_mod.GetServiceEstimatedCostIterable.__new__(
            cost_mod.GetServiceEstimatedCostIterable)
        node.configuration, node.metadata = celaut.Configuration(), _metadata()
        node.service_hash, node.context = SERVICE_ID, None
        with patch.object(cost_mod, "get_arch_tag", return_value="linux/amd64"), \
                patch.object(cost_mod, "peer_round", side_effect=lambda *_, ask: ask()):
            return node._best_offer(_service(), None)

    def test_it_has_the_conditions_of_the_node(self):
        self.set_window(("08:00", "20:00"), on_close="stop")
        for price in (self.ask(), delegated_price.own_price(
                _metadata(), celaut.Configuration(), resources())):
            self.assertEqual(list(price.conditions), terms.node_terms(None)["conditions"])
            self.assertEqual(terms.read_schedule(price.conditions), [(480, 1200)])

    def test_only_a_peer_that_is_not_stricter_gives_an_offer(self):
        self.peer.terms = offer(raw(UNKNOWN))
        self.peer.price, self.other.price = 10 ** 8, 10 ** 6
        self.assertEqual(self.ask().init_maintenance_cost.n, "1000000")
        self.other.terms = offer(hours("540-1020"))
        self.forget()
        self.assertIsNone(self.ask())

    def test_a_chain_of_nodes(self):
        """The offer that this node makes for its peer is one that a node before it accepts,
        and so on. A window in the last node goes no further than its own peer."""
        for _ in range(3):
            made = self.ask()
            self.assertIsNotNone(made)
            self.assertEqual(int(made.valid_until), 0)
            self.assertIsNone(terms.stricter_than(made, terms.client_terms()))
            # The next node of the chain has this one as its peer, with no committed offer.
            self.peer.terms = offer(*made.conditions)
            self.peer.valid_for = 0
            self.forget()
        self.begin()
        self.assertEqual(self.peer.sent, [b""])
        self.peer.terms = self.other.terms = offer(raw(RECLAIM), hours("540-1020"))
        self.forget()
        self.assertIsNone(self.ask())


if __name__ == "__main__":
    unittest.main()
