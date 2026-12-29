"""A failure that is known to be the node's own (#923).

A failed start keeps its charge. The node gives the charge back only for this type of
failure. Raise it only where a service or a client cannot cause the failure on purpose.
"""


class NodeFailure(RuntimeError):
    """A failure that is known to be the node's own."""


def node_failure_in(error: BaseException) -> bool:
    """Whether ``error``, or a cause of it, is a ``NodeFailure``."""
    while error is not None:
        if isinstance(error, NodeFailure):
            return True
        error = error.__cause__
    return False
