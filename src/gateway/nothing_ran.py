"""The signal "this call started no instance" of a StartService error (#852).

The layer ``celaut-gateway`` gives the rule (key ``error.nothing_ran``). A caller that gets
it gives back what its own caller paid for the start. So a node sends it only when it
knows that no instance ran, on it or on a peer that it asked, and that it gave back each
charge of the call.
"""
from typing import Callable, List

TRAILER = "celaut-nothing-ran"
VALUE = "1"


class StartOutcome:
    """What one StartService call did, to say whether its error can carry the signal."""

    def __init__(self):
        self._ran = False
        self._kept = 0  # The charges of this call that were not given back.

    def may_have_run(self) -> None:
        """An instance of this call exists, or can have existed."""
        self._ran = True

    def charged(self, refund_container: List[Callable]) -> None:
        """Count the charge that ``spend_mu`` took. It counts until the function that
        gives it back, the last one of ``refund_container``, succeeds."""
        self._kept += 1
        if not refund_container:
            return
        give_back = refund_container.pop()

        def counted() -> bool:
            given = give_back()
            if given:
                self._kept -= 1
            return given

        refund_container.append(counted)

    def gave_back(self) -> None:
        """A charge that ``charged`` counted went back, not through its function."""
        self._kept -= 1

    def nothing_ran(self) -> bool:
        return not self._ran and not self._kept


def mark(context) -> None:
    """Add the signal to the error status of the call. It keeps the other trailers."""
    context.set_trailing_metadata(
        tuple(context.trailing_metadata() or ()) + ((TRAILER, VALUE),))


def said(error: BaseException) -> bool:
    """Whether ``error``, from a call on a peer, carries the signal."""
    trailers = getattr(error, "trailing_metadata", None)
    if not callable(trailers):
        return False
    return any(key == TRAILER and value == VALUE for key, value in trailers() or ())
