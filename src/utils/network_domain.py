"""The domain of a ``Service.Network``: a ``Policy`` whose descriptor is a kind of network.

The kinds are the files of ``contract/descriptors/networks/``: ``all-addresses``,
``host-name``, ``celaut-instances`` and ``proof-of-work``. A node knows a kind only by the
exact bytes of its formal (REASON 2.5): the tags and the prose never decide. A node that
does not know the kind does not run the service.

The value of the domain is ``key=value`` lines, sorted by key (``all-addresses`` has an
empty value). Two networks are the same domain only if their formals and their values
have the same bytes, after the settings of the network.

The node gives one **name** to a domain for its configuration, its policy lists and its
logs (``name_of``): ``*`` for all the addresses, the host for a host name,
``pow:<chain>`` for a proof-of-work network, and for a domain of celaut instances the
value of its key ``name`` (the text of the value if it has no key ``name``). The name is local
to this node: it is never sent, and two domains are compared by their bytes, not by it
(``same_domain``).

``from_service_json`` reads the form of ``service.json`` (a tag and an optional formal of
``key=value`` lines) and gives the domain of the contract.
"""
from functools import lru_cache
from typing import Dict, Iterable, List, Optional

from protos import celaut_pb2
from src.utils import descriptor_file

ALL_ADDRESSES = "all-addresses"
HOST_NAME = "host-name"
CELAUT_INSTANCES = "celaut-instances"
PROOF_OF_WORK = "proof-of-work"
KINDS = (ALL_ADDRESSES, HOST_NAME, CELAUT_INSTANCES, PROOF_OF_WORK)

TEMPLATE = "template"

ALL_ADDRESSES_NAME = "*"
POW_NAME_PREFIX = "pow:"

# The concepts that give the rules of a proof-of-work chain (the key pow.rules), and the
# chain name that the node uses for each one in its configuration.
_POW_RULES = {"ergo": "concepts/ergo-proof-of-work.descriptor",
              "bitcoin": "concepts/bitcoin-proof-of-work.descriptor"}


@lru_cache(maxsize=None)
def kind_descriptor(kind: str) -> celaut_pb2.Descriptor:
    """The descriptor of the kind ``kind``, with no prose (the prose does not decide)."""
    message = descriptor_file.load_message(f"networks/{kind}.descriptor")
    return celaut_pb2.Descriptor(tags=list(message.tags), formal=message.formal)


@lru_cache(maxsize=None)
def template_descriptor() -> celaut_pb2.Descriptor:
    message = descriptor_file.load_message(f"policies/network/{TEMPLATE}.descriptor")
    return celaut_pb2.Descriptor(tags=list(message.tags), formal=message.formal)


@lru_cache(maxsize=None)
def _kind_by_formal() -> Dict[bytes, str]:
    return {kind_descriptor(kind).formal: kind for kind in KINDS}


def kind_of(network) -> Optional[str]:
    """The kind of the domain of ``network``, or None if the node does not know it."""
    if not network.HasField("domain"):
        return None
    return _kind_by_formal().get(bytes(network.domain.descriptor.formal))


def parse_value(value: bytes) -> Dict[str, str]:
    """The ``key=value`` lines of a value. Raises ValueError on a value that is not
    UTF-8 text, a bad line or a repeated key. A reader that gets the error grants
    nothing for the domain."""
    pairs: Dict[str, str] = {}
    if not value:
        return pairs
    try:
        text = bytes(value).decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("the value of the domain is not UTF-8 text") from None
    for line in text.split("\n"):
        key, sep, item = line.partition("=")
        if not sep or not key:
            raise ValueError(f"the line {line!r} of the value of the domain is not key=value")
        if key in pairs:
            raise ValueError(f"the key {key!r} is repeated in the value of the domain")
        pairs[key] = item
    return pairs


def encode_value(pairs: Dict[str, str]) -> bytes:
    """``key=value`` lines sorted by key, separated by a newline."""
    return "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs)).encode("utf-8")


def values(network) -> Dict[str, str]:
    """The ``key=value`` pairs of the domain of ``network`` (empty for a bad value)."""
    try:
        return parse_value(network.domain.value)
    except (ValueError, UnicodeDecodeError):
        return {}


def domain(kind: str, pairs: Optional[Dict[str, str]] = None) -> celaut_pb2.Policy:
    return celaut_pb2.Policy(descriptor=kind_descriptor(kind),
                             value=encode_value(pairs or {}))


def template_keys(network) -> List[str]:
    """The keys of the value that the setting ``template`` names (empty with no setting)."""
    formal = template_descriptor().formal
    for policy in network.policies:
        if bytes(policy.descriptor.formal) == formal:
            return [k for k in policy.value.decode("utf-8").split(",") if k]
    return []


def template_setting(keys: Iterable[str]) -> celaut_pb2.Policy:
    return celaut_pb2.Policy(descriptor=template_descriptor(),
                             value=",".join(sorted(set(keys))).encode("utf-8"))


@lru_cache(maxsize=None)
def _rules_ids() -> Dict[str, str]:
    return {descriptor_file.formal_id(descriptor_file.load_message(rel).formal): chain
            for chain, rel in _POW_RULES.items()}


def rules_id(chain: str) -> str:
    """The id of the concept that gives the rules of ``chain`` (the key pow.rules)."""
    return descriptor_file.formal_id(descriptor_file.load_message(_POW_RULES[chain]).formal)


def chain_of_rules(rules: str) -> Optional[str]:
    """The chain name of the concept id ``rules``, or None if the node does not know it."""
    return _rules_ids().get((rules or "").strip().lower())


def name_of(network) -> Optional[str]:
    """The local name of the domain of ``network``, or None if the node cannot name it."""
    kind = kind_of(network)
    if kind == ALL_ADDRESSES:
        return ALL_ADDRESSES_NAME
    pairs = values(network)
    if kind == HOST_NAME:
        return pairs.get("host") or None
    if kind == PROOF_OF_WORK:
        chain = chain_of_rules(pairs.get("pow.rules", ""))
        return f"{POW_NAME_PREFIX}{chain}" if chain else None
    if kind == CELAUT_INSTANCES:
        if pairs.get("name"):
            return pairs["name"]
        return bytes(network.domain.value).decode("utf-8", "replace") or None
    return None


def same_domain(a, b) -> bool:
    """True if the domains of the networks ``a`` and ``b`` have equal formals and values."""
    return (bytes(a.domain.descriptor.formal) == bytes(b.domain.descriptor.formal)
            and bytes(a.domain.value) == bytes(b.domain.value))


def names_of(network) -> List[str]:
    """``[name_of(network)]``, or an empty list for a domain that the node cannot name."""
    name = name_of(network)
    return [name] if name else []


def is_all_addresses(network) -> bool:
    return kind_of(network) == ALL_ADDRESSES


def is_pow(network) -> bool:
    return kind_of(network) == PROOF_OF_WORK


def from_service_json(tag: str, formal: bytes = b"", *, first_block: str = "") -> celaut_pb2.Policy:
    """The domain for one tag of ``service.json`` and its optional ``key=value`` formal.

    ``*`` is all the addresses. ``pow:<chain>`` is a proof-of-work network: the key
    ``pow.chain`` gives way to ``pow.rules`` (the concept of the chain) and
    ``pow.first_block`` (``first_block``, the first block that the node knows for the
    chain). A lowercase name with a ``.`` is a host name, with the keys of the formal
    (``port``). Any other tag is a domain of celaut instances with the key ``name``.
    """
    pairs = parse_value(formal) if formal else {}
    if tag == ALL_ADDRESSES_NAME:
        if pairs:
            raise ValueError("the domain all-addresses has an empty value")
        return domain(ALL_ADDRESSES)
    if tag.startswith(POW_NAME_PREFIX):
        chain = tag[len(POW_NAME_PREFIX):]
        if chain not in _POW_RULES:
            raise ValueError(f"the node knows no rules for the chain {chain!r}")
        given = pairs.pop("pow.chain", chain)
        if given != chain:
            raise ValueError(f"pow.chain {given!r} is not the chain of the tag {tag!r}")
        pairs["pow.rules"] = rules_id(chain)
        if first_block:
            pairs.setdefault("pow.first_block", first_block)
        return domain(PROOF_OF_WORK, pairs)
    if tag.islower() and "." in tag:
        pairs["host"] = tag
        return domain(HOST_NAME, pairs)
    pairs.setdefault("name", tag)
    return domain(CELAUT_INSTANCES, pairs)


def grants(parent, child) -> bool:
    """True if the network ``parent`` of an ancestor grants the network ``child``.

    The rule is the key ``grant`` of the formal of each kind of network: the kinds
    have the same formal, and each line of the value of the parent is in the value of
    the child, with the same value. A parent that fixes fewer keys grants more domains
    of its kind (for example a proof-of-work network with only its chain). A child
    that fixes fewer keys than its parent asks for more, and is not granted. A value
    that is not ``key=value`` lines is granted only by the same bytes.
    """
    if not parent.HasField("domain") or not child.HasField("domain"):
        return False
    if bytes(parent.domain.descriptor.formal) != bytes(child.domain.descriptor.formal):
        return False
    try:
        granted = parse_value(parent.domain.value)
        asked = parse_value(child.domain.value)
    except (ValueError, UnicodeDecodeError):
        return bytes(parent.domain.value) == bytes(child.domain.value)
    return all(asked.get(k) == v for k, v in granted.items())


_FIRST_BLOCKS = {
    # The first block of each main chain, when the configuration names no other.
    "ergo": "b0244dfc267baca974a4caee06120321562784303a8a688976ae56170e4d175b",
    "bitcoin": "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f",
}


def first_block_of(tag: str) -> str:
    """The first block that this node knows for the chain of a ``pow:<chain>`` tag.

    It is ``ledgers.<chain>.GENESIS_BLOCK_ID`` of the configuration, or the first block
    of the main chain. Empty for another tag.
    """
    if not tag.startswith(POW_NAME_PREFIX):
        return ""
    chain = tag[len(POW_NAME_PREFIX):]
    try:
        from src.utils.config import ConfigManager
        configured = str(ConfigManager().get(f"ledgers.{chain}.GENESIS_BLOCK_ID") or "")
    except Exception:
        configured = ""
    return configured.strip().lower() or _FIRST_BLOCKS.get(chain, "")


def template_keys_of_value(value: bytes) -> List[str]:
    """The keys of a value of ``key=value`` lines whose value is exactly ``${NAME}``."""
    import re
    pattern = re.compile(r"^\$\{[A-Za-z_][A-Za-z0-9_]*\}$")
    try:
        pairs = parse_value(value)
    except (ValueError, UnicodeDecodeError):
        return []
    return sorted(k for k, v in pairs.items() if pattern.match(v))
