from __future__ import annotations

from typing import Optional

from protos import celaut_pb2
from src.utils import keyvalue

SCRIPT_KEY = "script"
ADDRESS_KEY = "address"
TOKEN_ID_KEY = "token_id"
# The number of confirmations that the payee needs (#626). The formal of a payment
# protocol that has this key names it (payment.xattr.min_confirmations). Not required.
MIN_CONFIRMATIONS_KEY = "min_confirmations"
# The kind of payment contract is not an xattr. It is ``Contract.protocol``, and its
# ``formal`` defines these keys (#671). See ``src/utils/payment_protocol.py``.

def set_xattr_text(contract: celaut_pb2.Contract, key: str, value: str) -> None:
    keyvalue.set_value(contract.xattrs, key, value.encode("utf-8"))


def get_xattr_text(contract: celaut_pb2.Contract, key: str) -> str:
    value = keyvalue.get(contract.xattrs, key, b"")
    if not value:
        return ""
    return value.decode("utf-8")


def set_script(contract: celaut_pb2.Contract, script: bytes) -> None:
    keyvalue.set_value(contract.xattrs, SCRIPT_KEY, script)


def get_script(contract: celaut_pb2.Contract) -> bytes:
    return keyvalue.get(contract.xattrs, SCRIPT_KEY, b"")


def set_address(contract: celaut_pb2.Contract, address: str) -> None:
    set_xattr_text(contract, ADDRESS_KEY, address)


def get_address(contract: celaut_pb2.Contract) -> str:
    return get_xattr_text(contract, ADDRESS_KEY)


def set_token_id(contract: celaut_pb2.Contract, token_id: str) -> None:
    set_xattr_text(contract, TOKEN_ID_KEY, token_id)


def get_token_id(contract: celaut_pb2.Contract) -> str:
    return get_xattr_text(contract, TOKEN_ID_KEY)


def set_min_confirmations(contract: celaut_pb2.Contract, number: int) -> None:
    set_xattr_text(contract, MIN_CONFIRMATIONS_KEY, str(int(number)))


def get_min_confirmations(contract: celaut_pb2.Contract) -> str:
    """The text of the min_confirmations attribute, or an empty text if it is absent."""
    return get_xattr_text(contract, MIN_CONFIRMATIONS_KEY)


def first_non_empty(*values: Optional[str]) -> str:
    for value in values:
        if value:
            return value
    return ""
