

from src.utils.node_failure import NodeFailure


class MicroVMError(RuntimeError):
    """A microVM could not be prepared, booted or torn down.

    One type for the whole family, including the backends. There used to be a
    ``CHExecuteError`` and a ``QEMUExecuteError``, but nothing outside a backend
    ever needed to tell the two apart -- their only effect was that a helper
    shared between the backends had to pick one of them to raise, which is how
    a QEMU launch came to fail with a Cloud Hypervisor error.
    """


class HostFailure(MicroVMError, NodeFailure):
    """This host cannot start a guest, whatever the service is (#923)."""


class ShareStateUnreadable(MicroVMError, NodeFailure):
    """The state file of a share is there, and the node cannot read it (#966).

    Only the node writes that file, so this is the node's own failure. "Cannot read" is
    never "nobody uses the share": do not remove or write anything because of it.
    """
