"""The boxes of the type celaut-node-locator (issue #732): the content, the locators of this
node, what a submission keeps, replaces and writes, and the split of the tokens."""
import hashlib
from unittest.mock import patch

import pytest

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2
from src.reputation_system.contracts.ergo import locator, opinion_types
from src.reputation_system.contracts.ergo.proof_box import object_key, parse_proof_box
from src.utils import descriptor_file
from tests.reputation_system import ergo_boxes as boxes

PATH = locator.path_for_host("8.8.8.8")
KEY = boxes.NODE_KEY
OTHER_KEY = bytes.fromhex("11" * 32)
OWNER = boxes.OWNER


def content(ip="8.8.8.8", port=40001, path=PATH) -> bytes:
    return locator.encode(locator.Locator(ip, tuple(path), port))


def locator_box(box_content, *, key=KEY, owner=OWNER, amount=1, box_id="b0", by_digest=False,
                locked=False, positive=True, by_id=False):
    r6 = {
        (False, False): boxes.R6_FALSE_FALSE, (True, False): boxes.R6_TRUE_FALSE,
        (False, True): boxes.R6_FALSE_TRUE,
    }[(locked, by_id)]
    if by_digest:
        r6 = boxes.R6_OBJECT_DIGEST
    return parse_proof_box(boxes.proof_box(
        r4=opinion_types.CELAUT_NODE_LOCATOR_R4,
        r5=object_key(key) if by_digest else key,
        r6=r6, r7=owner, r8=boxes.BOOLEAN_TRUE if positive else boxes.BOOLEAN_FALSE,
        r9=box_content, amount=amount, box_id=box_id,
    ))


# ----- the content -----------------------------------------------------------------------

def test_a_locator_is_three_sorted_lines_and_is_parsed_back():
    raw = content()
    lines = raw.decode().split("\n")
    assert [line.split("=")[0] for line in lines] == ["ip", "path", "port"]
    assert lines[0] == "ip=8.8.8.8" and lines[2] == "port=40001"
    assert not raw.endswith(b"\n")
    assert locator.parse(raw) == locator.Locator("8.8.8.8", PATH, 40001)


@pytest.mark.parametrize("ip", ["2001:4860:4860::8888", "node.example.com", "abcdefghijklmnop.onion"])
def test_the_host_forms_are_parsed_back(ip):
    found = locator.Locator(ip, locator.path_for_host(ip), 8090)
    assert locator.parse(locator.encode(found)) == found


@pytest.mark.parametrize("make", [
    lambda: content() + b"\n",                                  # a byte 10 at the end
    lambda: content().replace(b"port=40001", b"port=040001"),   # a leading zero
    lambda: content().replace(b"port=40001", b"port=0"),
    lambda: content().replace(b"port=40001", b"port=65536"),
    lambda: content().replace(b"port=40001", b"port=4e3"),
    lambda: content().replace(b"ip=8.8.8.8", b"ip=8.8.8.8 "),
    lambda: content().replace(b"ip=8.8.8.8", b"ip="),
    lambda: b"\n".join(reversed(content().split(b"\n"))),      # not sorted
    lambda: content().replace(b"path=", b"road="),
    lambda: content().replace(b"path=0e57", b"path=0E57"),     # not lowercase
    lambda: content().replace(b"path=", b"path=,"),
    lambda: content().replace(b"path=" + PATH[0].encode(), b"path="),
    lambda: content() + b"\nextra=1",
    lambda: b"\xff\xfe",
    lambda: b"",
])
def test_a_content_that_is_not_exactly_a_locator_is_not_one(make):
    assert locator.parse(make()) is None


def test_no_content_is_not_a_locator():
    assert locator.parse(None) is None


def test_the_path_has_a_limit_of_layers():
    too_long = tuple([PATH[0]] * 33)
    assert locator.parse(content(path=too_long)) is None
    assert locator.parse(content(path=too_long[:32])) is not None


# ----- the ids of the layers -------------------------------------------------------------

def test_the_path_of_this_node_is_the_ids_of_its_files_from_the_transport_to_the_gateway():
    expected = [descriptor_file.file_id(f"protocols/address/{name}.descriptor")
                for name in ("tcp", "tls", "http2", "grpc", "bee-rpc", "celaut-gateway")]
    assert list(PATH) == expected


def test_an_onion_address_has_the_onion_transport_and_the_same_layers_above():
    onion = locator.path_for_host("abcdefghijklmnop.onion")
    assert onion[0] == descriptor_file.file_id("protocols/address/tor-onion-v3.descriptor")
    assert onion[1:] == PATH[1:] and onion[0] != PATH[0]


def test_one_locator_fits_in_r9_and_in_the_box_with_a_key_that_goes_in_mode_digest():
    from src.reputation_system.contracts.ergo.transaction import MAX_INLINE_CONTENT_BYTES
    longest_host = "h" * 63 + "." + "h" * 63 + "." + "h" * 63 + "." + "h" * 60
    raw = content(ip=longest_host)
    assert len(raw) <= MAX_INLINE_CONTENT_BYTES
    # R4 (32) + R5 digest (32) + R6 + R7 (~36) + R8 + R9 + the token: far below 4096 bytes.
    assert 32 + 32 + 5 + 36 + 1 + len(raw) + 40 < 4096


# ----- the locators of this node ---------------------------------------------------------

def uri(ip, port=40001):
    return celaut_pb2.Uri(ip=ip, port=port)


def test_a_node_publishes_one_locator_for_each_global_address():
    uris = [uri("8.8.8.8"), uri("2001:4860:4860::8888", 40002), uri("abcdefghijklmnop.onion", 8090)]
    found = locator.locators_of_uris(uris)
    assert [(f.ip, f.port) for f in found] == [
        ("8.8.8.8", 40001), ("2001:4860:4860::8888", 40002), ("abcdefghijklmnop.onion", 8090)]
    assert found[2].path[0] != found[0].path[0]


@pytest.mark.parametrize("ip", [
    "10.0.0.1", "192.168.1.2", "127.0.0.1", "169.254.1.1", "100.64.0.1", "::1", "fc00::1",
    "node.local", "localhost", "127.1", "",
])
def test_an_address_that_is_not_global_is_not_published(ip):
    assert locator.locators_of_uris([uri(ip)]) == []


def test_a_bad_port_or_a_repeated_address_is_not_published():
    assert locator.locators_of_uris([uri("8.8.8.8", 0)]) == []
    assert len(locator.locators_of_uris([uri("8.8.8.8"), uri("8.8.8.8")])) == 1


def test_the_contents_are_those_of_the_global_addresses_of_the_gateway():
    with patch("src.gateway.utils._uris_for_all_interfaces",
               return_value=[uri("8.8.8.8"), uri("192.168.1.2")]):
        assert locator.own_contents() == [content()]


def test_a_locator_that_does_not_fit_in_r9_is_not_published():
    with patch("src.reputation_system.contracts.ergo.transaction.MAX_INLINE_CONTENT_BYTES", 100), \
            patch.object(locator, "logger") as log:
        assert locator.own_contents([uri("8.8.8.8")]) == []
    assert "not published" in log.call_args.args[0]


def test_a_reader_tries_only_the_stack_that_it_speaks():
    assert locator.transport_tag(locator.Locator("8.8.8.8", PATH, 1)) == "tcp"
    assert locator.transport_tag(locator.Locator("abcdefghijklmnop.onion",
                                                 locator.path_for_host("x.onion"), 1)) == "tor-onion-v3"
    assert locator.transport_tag(locator.Locator("8.8.8.8", PATH[:-1], 1)) is None
    assert locator.transport_tag(locator.Locator("8.8.8.8", PATH[::-1], 1)) is None
    # An onion name over plain tcp is not a stack that exists.
    assert locator.transport_tag(locator.Locator("abcdefghijklmnop.onion", PATH, 1)) is None


def test_the_target_of_the_channel_brackets_an_ipv6_address():
    assert locator.target(locator.Locator("8.8.8.8", PATH, 40001)) == "8.8.8.8:40001"
    assert locator.target(locator.Locator("2001:db8::1", PATH, 5)) == "[2001:db8::1]:5"


# ----- the object: both modes of R5 ------------------------------------------------------

def test_the_key_of_the_object_is_the_same_in_the_mode_raw_and_in_the_mode_digest():
    raw = locator_box(content(), key=KEY)
    digest = locator_box(content(), key=KEY, by_digest=True)
    assert raw.object_key == digest.object_key == object_key(KEY)
    assert not raw.object_by_digest and digest.object_by_digest


def test_a_key_of_2592_bytes_is_a_box_in_the_mode_digest_and_has_the_key_of_the_object():
    big = bytes(range(256)) * 10 + bytes(32)  # 2592 bytes, the key of ML-DSA-87
    assert len(big) == 2592
    parsed = locator_box(content(), key=big, by_digest=True)
    assert parsed.object == object_key(big) and parsed.object_key == object_key(big)


# ----- what a submission does with the locator boxes -------------------------------------

def make_plan(existing, wanted, publish=True):
    return locator.plan(existing, wanted, OWNER, object_key(KEY), publish)


def test_a_locator_that_did_not_change_is_not_spent():
    a = content()
    plan = make_plan([locator_box(a, box_id="a")], [a])
    assert plan.keep == ("a",) and plan.spend == () and plan.new == () and plan.kept_tokens == 1


def test_a_new_address_is_written_and_the_one_that_stays_is_kept():
    a, b = content(), content(port=40002)
    plan = make_plan([locator_box(a, box_id="a")], [a, b])
    assert plan.keep == ("a",) and plan.spend == () and plan.new == (b,)


def test_an_address_that_changed_replaces_its_box_and_only_its_box():
    a, b, c = content(), content(port=40002), content(port=40003)
    plan = make_plan([locator_box(a, box_id="a"), locator_box(b, box_id="b")], [a, c])
    assert plan.keep == ("a",) and plan.spend == ("b",) and plan.new == (c,)
    assert plan.kept_tokens == 1


def test_the_first_publication_writes_every_locator():
    a, b = content(), content(port=40002)
    plan = make_plan([], [a, b])
    assert plan == locator.Plan(keep=(), spend=(), new=(a, b), kept_tokens=0)


def test_a_second_box_with_the_same_address_is_spent():
    a = content()
    plan = make_plan([locator_box(a, box_id="a"), locator_box(a, box_id="copy")], [a])
    assert plan.keep == ("a",) and plan.spend == ("copy",)


def test_a_node_that_lost_its_address_spends_its_old_locators():
    a = content()
    plan = make_plan([locator_box(a, box_id="a")], [])
    assert plan.keep == () and plan.spend == ("a",) and plan.new == ()


def test_a_box_that_is_not_of_this_node_stays():
    a = content()
    other_object = locator_box(a, key=OTHER_KEY, box_id="object")
    other_owner = locator_box(a, owner=bytes.fromhex("0008cd" + "03" * 33), box_id="owner")
    locked = locator_box(content(port=9), locked=True, box_id="locked")
    negative = locator_box(content(port=8), positive=False, box_id="negative")
    plan = make_plan([other_object, other_owner, locked, negative], [])
    assert set(plan.keep) == {"object", "owner", "locked", "negative"} and plan.spend == ()
    assert plan.kept_tokens == 4


def test_a_box_of_another_type_is_not_a_locator():
    other = parse_proof_box(boxes.proof_box(box_id="node"))
    plan = make_plan([other], [content()])
    assert plan.keep == () and plan.spend == () and plan.new == (content(),)


def test_a_box_in_the_mode_digest_of_this_node_stays_when_its_address_did_not_change():
    a = content()
    plan = make_plan([locator_box(a, box_id="d", by_digest=True)], [a])
    assert plan.keep == ("d",) and plan.new == ()


def test_with_the_setting_off_nothing_is_written_and_nothing_is_taken_back():
    a = content()
    plan = make_plan([locator_box(a, box_id="a"), locator_box(content(port=2), box_id="b")],
                     [content(port=3)], publish=False)
    assert set(plan.keep) == {"a", "b"} and plan.spend == () and plan.new == ()
    assert plan.kept_tokens == 2


# ----- the split of the tokens -----------------------------------------------------------

TOTAL = 1_000_000


def test_the_tokens_of_the_locators_come_out_of_the_opinions_about_the_peers():
    objects = [("aa", 600_000.4, None), ("bb", 399_998.6, None), (None, 1, None)]
    fitted = locator.fit_amounts(objects, TOTAL - 2)
    assert sum(abs(o[1]) for o in fitted) == TOTAL - 2
    assert fitted[2] == (None, 1, None)
    assert [o[0] for o in fitted] == ["aa", "bb", None]


def test_the_split_keeps_the_sign_and_gives_each_peer_at_least_one_token():
    objects = [("aa", 999_990.0, None), ("bb", -0.4, None), ("cc", 0.4, None), (None, 1, None)]
    fitted = locator.fit_amounts(objects, 20)
    assert sum(abs(o[1]) for o in fitted) == 20
    assert fitted[1][1] < 0 < fitted[2][1]
    assert all(abs(o[1]) >= 1 for o in fitted)


def test_the_split_with_equal_weights_is_as_even_as_it_can_be():
    objects = [(f"p{i}", 100.0, None) for i in range(3)] + [(None, 1, None)]
    fitted = locator.fit_amounts(objects, 11)
    assert sorted(abs(o[1]) for o in fitted[:3]) == [3, 3, 4]


def test_a_node_with_no_peer_keeps_all_the_tokens_in_its_own_box():
    assert locator.fit_amounts([(None, TOTAL, None)], TOTAL - 3) == [(None, TOTAL - 3, None)]


def test_too_few_tokens_for_the_boxes_is_an_error():
    objects = [("aa", 5.0, None), ("bb", 5.0, None), (None, 1, None)]
    with pytest.raises(ValueError):
        locator.fit_amounts(objects, 2)


@pytest.mark.parametrize("available", [TOTAL - 1, TOTAL - 3, TOTAL - 7])
def test_the_sum_is_exact_for_any_number_of_locators(available):
    weights = [hashlib.sha256(bytes([i])).digest()[0] + 1 for i in range(37)]
    objects = [(f"p{i}", w * 1000.123, None) for i, w in enumerate(weights)] + [(None, 1, None)]
    fitted = locator.fit_amounts(objects, available)
    assert sum(abs(o[1]) for o in fitted) == available
