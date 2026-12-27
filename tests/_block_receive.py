"""Whether a call holds its ``Receive`` of src/utils/block_receive.py."""
import fcntl
import os

from bee_rpc.utils import Enviroment


def removal_can_run() -> bool:
    fd = os.open(os.path.normpath(Enviroment.block_dir) + ".receiving", os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)
