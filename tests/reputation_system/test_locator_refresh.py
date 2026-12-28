"""The locators of this node are made again when its addresses change (issue #732)."""
from unittest.mock import patch

import pytest

from tests.config_bootstrap import load_example_config
load_example_config()

from src.reputation_system import interface, locator_refresh
from src.reputation_system.contracts.ergo import locator
from src.utils.config import ConfigManager


@pytest.fixture(autouse=True)
def fresh_tick(tmp_path):
    locator_refresh._last_check = None
    locator_refresh._last_try = None
    with patch.object(locator_refresh, "_path", return_value=str(tmp_path / "digest")):
        yield


def tick(recorded, current, submitted=True):
    with patch.object(locator_refresh, "recorded_digest", return_value=recorded), \
            patch.object(locator_refresh, "current_digest", return_value=current), \
            patch.object(interface, "submit_reputation", return_value=submitted) as submit:
        locator_refresh.locator_refresh_tick()
    return submit


def test_the_digest_does_not_depend_on_the_order_of_the_addresses():
    assert locator_refresh.digest_of([b"a", b"b"]) == locator_refresh.digest_of([b"b", b"a"])
    assert locator_refresh.digest_of([b"a"]) != locator_refresh.digest_of([b"a", b"b"])
    assert locator_refresh.digest_of([]) != locator_refresh.digest_of([b"a"])


def test_a_change_of_the_addresses_submits_the_proof():
    submit = tick("old", "new")
    submit.assert_called_once_with(force_submit=True)


def test_the_same_addresses_submit_nothing():
    assert not tick("same", "same").called


def test_with_no_submission_before_the_tick_does_nothing():
    # The first publication is the one at the start of the node, or the one that a person asks for.
    assert not tick(None, "new").called


def test_with_the_setting_off_the_tick_does_nothing():
    assert not tick("old", None).called


def test_the_tick_waits_for_its_interval():
    first = tick("old", "new")
    again = tick("old", "new")
    assert first.called and not again.called


def test_a_failed_submission_waits_before_the_next_try():
    assert tick("old", "new", submitted=False).called
    locator_refresh._last_check = None  # the interval is over, the wait after a try is not
    assert not tick("old", "new").called


def test_the_tick_never_raises():
    with patch.object(locator_refresh, "recorded_digest", side_effect=RuntimeError("x")):
        locator_refresh.locator_refresh_tick()


def test_the_digest_of_now_is_the_one_of_the_locators_of_the_gateway():
    with patch.object(locator, "own_contents", return_value=[b"x"]):
        assert locator_refresh.current_digest() == locator_refresh.digest_of([b"x"])


def test_the_setting_that_is_off_has_no_digest():
    real = ConfigManager.get

    def get(self, key, default=None):
        return False if key == locator.PUBLISH_KEY else real(self, key, default)

    with patch.object(ConfigManager, "get", get):
        assert locator_refresh.current_digest() is None


def test_a_submission_records_what_it_published_and_the_next_tick_finds_no_change():
    with patch.object(locator, "own_contents", return_value=[b"x"]):
        locator_refresh.record_published()
        assert locator_refresh.recorded_digest() == locator_refresh.digest_of([b"x"])
        with patch.object(interface, "submit_reputation") as submit:
            locator_refresh.locator_refresh_tick()
        assert not submit.called
    with patch.object(locator, "own_contents", return_value=[b"x", b"y"]), \
            patch.object(interface, "submit_reputation", return_value=True) as submit:
        locator_refresh._last_check = None
        locator_refresh.locator_refresh_tick()
    assert submit.called


def test_with_the_setting_off_the_record_is_removed():
    with patch.object(locator, "own_contents", return_value=[b"x"]):
        locator_refresh.record_published()
    assert locator_refresh.recorded_digest() is not None
    with patch.object(locator_refresh, "current_digest", return_value=None):
        locator_refresh.record_published()
    assert locator_refresh.recorded_digest() is None


def test_a_forced_submission_records_the_locators_and_a_plain_one_does_not():
    with patch.object(interface.sc, "submit_to_ledger", return_value=True), \
            patch.object(locator_refresh, "record_published") as record:
        assert interface.submit_reputation(force_submit=True)
        assert record.call_count == 1
        assert interface.submit_reputation(force_submit=False)
        assert record.call_count == 1


def test_a_failed_submission_records_nothing():
    with patch.object(interface.sc, "submit_to_ledger", return_value=False), \
            patch.object(locator_refresh, "record_published") as record:
        assert not interface.submit_reputation(force_submit=True)
    assert not record.called


def test_a_successful_submission_waits_before_the_next_one():
    """An address that changes back and forth does not send a transaction each minute (#788)."""
    with patch.object(locator_refresh.time, "monotonic", return_value=1000.0):
        assert tick("a", "b").called
    for later in (60, locator_refresh.RETRY_SECONDS - 1):
        with patch.object(locator_refresh.time, "monotonic", return_value=1000.0 + later):
            assert not tick("b", "a").called
    with patch.object(locator_refresh.time, "monotonic",
                      return_value=1000.0 + locator_refresh.RETRY_SECONDS + 60):
        assert tick("b", "a").called
