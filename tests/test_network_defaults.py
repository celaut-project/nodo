import pytest
import yaml

from unittest.mock import MagicMock, patch
from tests.config_bootstrap import load_example_config
load_example_config()
from src.manager import network_defaults as defaults
from tests import network_fixtures
from tests.test_pow_networks import _load_networks_module, _network


def config(entries):
    obj = MagicMock()
    obj.get.side_effect = lambda key, default=None: entries if key == defaults.DEFAULT_INSTANCES_KEY else default
    return obj


def test_a_host_name_resolves_separate_instances_before_dns():
    module = _load_networks_module()
    assert module is not None
    with patch.object(module, "env_manager", config({"host-name": {"custom.test": ["tcp://10.0.0.1:9000", "tcp://10.0.0.2:9000"]}})), \
         patch.object(defaults.socket, "getaddrinfo", side_effect=lambda host, port, *args: [(None, None, None, None, (host, port))]), \
         patch.object(module, "resolve_domain") as dns:
        peers = module.resolve_network(network_fixtures.network("custom.test"))
    assert len(peers) == 2
    assert [p.uri_slot[0].uri[0].ip for p in peers] == ["10.0.0.1", "10.0.0.2"]
    dns.assert_not_called()


def test_bad_entries_do_not_hide_good_seeds():
    entries = defaults.configured_endpoints("celaut-instances", "custom", config(
        {"celaut-instances": {"custom": [None, 42, "tcp://host:999999", "http://host", "http://host"]}}))
    with patch.object(defaults.socket, "getaddrinfo", return_value=[(None, None, None, None, ("10.0.0.3", 80))]):
        assert defaults.endpoint_addresses(entries) == [("10.0.0.3", 80)]


def test_bad_defaults_fall_back_to_existing_dns_resolution():
    module = _load_networks_module()
    assert module is not None
    from protos import celaut_pb2 as celaut
    with patch.object(module, "env_manager", config({"host-name": {"custom.test": ["tcp://host:999999"]}})), \
         patch.object(module, "resolve_domain", return_value=[celaut.Uri(ip="10.0.0.4", port=443)]) as dns:
        peers = module.resolve_network(network_fixtures.network("custom.test"))
    dns.assert_called_once_with("custom.test", ports=[80, 443])
    assert peers[0].uri_slot[0].uri[0].port == 443


def test_old_pow_scoped_config_is_not_read():
    old = MagicMock()
    old.get.side_effect = lambda key, default=None: {"pow:ergo": ["http://old"]} if key == "pow_networks.ENDPOINTS" else default
    assert defaults.configured_endpoints("proof-of-work", "pow:ergo", old) == []


def test_a_seed_is_read_only_for_a_network_of_its_kind():
    """A domain of celaut instances and a host can have one name: the formal tells them apart."""
    module = _load_networks_module()
    assert module is not None
    from src.utils import network_domain
    from protos import celaut_pb2 as celaut
    host = network_fixtures.network("custom.test")
    instances = celaut.Service.Network(
        domain=network_domain.domain(network_domain.CELAUT_INSTANCES, {"name": "custom.test"}))
    seeds = {"celaut-instances": {"custom.test": "tcp://10.0.0.1:9000"},
             "host-name": {"custom.test": "tcp://10.0.0.2:9000"}}
    with patch.object(module, "env_manager", config(seeds)), \
         patch.object(defaults.socket, "getaddrinfo", side_effect=lambda host, port, *args: [(None, None, None, None, (host, port))]):
        found = [module.resolve_network(network)[0].uri_slot[0].uri[0].ip for network in (instances, host)]
    assert found == ["10.0.0.1", "10.0.0.2"]


def test_the_kinds_of_the_config_are_the_kinds_of_the_networks():
    from src.utils import config_validation, network_domain
    assert config_validation.NETWORK_KINDS == network_domain.KINDS


@pytest.mark.parametrize("value", [
    {"my-domain": ["tcp://10.0.0.1:9000"]},          # the form with no kind
    {"pow:ergo": "http://10.0.0.1:9053"},
    {"host-name": ["tcp://10.0.0.1:9000"]},
    ["tcp://10.0.0.1:9000"],
    "tcp://10.0.0.1:9000",
])
def test_another_form_is_an_error_that_names_the_key(value):
    from src.utils.config_validation import ConfigValidationError, validate_service_networks_config
    for check in (lambda: validate_service_networks_config({"service_networks": {"default_instances": value}}),
                  lambda: defaults.configured_endpoints("host-name", "a.b", config(value))):
        with pytest.raises(ConfigValidationError, match="service_networks.default_instances"):
            check()


@pytest.mark.parametrize("section", [
    None, {}, {"default_instances": None}, {"default_instances": {}},
    {"default_instances": {"host-name": None}},
    {"default_instances": {"proof-of-work": {"pow:ergo": ["http://10.0.0.1:9053"]}}},
])
def test_the_correct_form_is_accepted(section):
    from src.utils.config_validation import validate_service_networks_config
    validate_service_networks_config({"service_networks": section})


def test_the_load_of_the_config_checks_the_seeds(tmp_path):
    from src.utils.config import ConfigManager
    from src.utils.config_validation import ConfigValidationError
    from src.utils.singleton import Singleton
    previous = Singleton._instances.pop(ConfigManager)
    try:
        with open(previous.config_path, encoding="utf-8") as example:
            document = yaml.safe_load(example)
        document["service_networks"]["default_instances"] = {"my-domain": ["tcp://10.0.0.1:9000"]}
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(document), encoding="utf-8")
        with pytest.raises(ConfigValidationError, match="service_networks.default_instances"):
            ConfigManager(config_path=str(path)).load_config(force_reload=True)
    finally:
        Singleton._instances[ConfigManager] = previous
