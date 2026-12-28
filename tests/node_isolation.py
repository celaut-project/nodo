"""Keep the tests away from a node that is installed on this machine.

Two things, for the test process and for each Python process that it starts
(``tests/_site/sitecustomize.py``):

- The guard: an audit hook that refuses each access below ``NODE_PATHS``, a read too,
  and writes it in the record of the process. ``conftest.py`` fails the test.
- The redirect: a ``ConfigManager`` that would read ``config.yaml`` of this checkout
  reads the config of the test instead. A checkout can have a ``config.yaml`` that
  points at the node.
"""
import importlib.abc
import importlib.util
import os
import sys

NODE_PATHS = ("/nodo", "/run/nodo")
CONFIG_VARIABLE = "NODO_TEST_CONFIG"
RECORD_VARIABLE = "NODO_TEST_GUARD_RECORD"

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SITE = os.path.join(_ROOT, "tests", "_site")
_CONFIG_MODULE = "src.utils.config"

# Each event of an access to the file system, and the positions of its paths.
_EVENTS = {
    "open": (0,), "sqlite3.connect": (0,), "socket.connect": (1,), "socket.bind": (1,),
    "os.listdir": (0,), "os.scandir": (0,), "os.mkdir": (0,), "os.rmdir": (0,),
    "os.remove": (0,), "os.rename": (0, 1), "os.link": (0, 1), "os.symlink": (1,),
    "os.chmod": (0,), "os.chown": (0,), "os.truncate": (0,), "os.utime": (0,),
    "shutil.rmtree": (0,),
}


def _below_a_node(path) -> bool:
    if isinstance(path, bytes):
        path = os.fsdecode(path)
    if not isinstance(path, (str, os.PathLike)):
        return False  # A file descriptor, or the address of a network socket.
    path = os.path.abspath(os.fspath(path))
    return any(path == node or path.startswith(node + os.sep) for node in NODE_PATHS)


def _hook(event, args):
    positions = _EVENTS.get(event)
    if positions is None:
        return
    for position in positions:
        if position < len(args) and _below_a_node(args[position]):
            what = f"{event} of {args[position]!r} in {os.environ.get('PYTEST_CURRENT_TEST', 'no test')}"
            record = os.environ.get(RECORD_VARIABLE)
            if record:
                with open(record, "a", encoding="utf-8") as f:
                    f.write(what + "\n")
            raise PermissionError(f"test guard: the node of this machine is not for tests: {what}")


def guard() -> None:
    """Install the guard, one time for the process."""
    if not getattr(sys, "_nodo_test_guard", False):
        sys._nodo_test_guard = True
        sys.addaudithook(_hook)


def _redirect_class(module) -> None:
    original = module.ConfigManager.__init__
    checkout = os.path.realpath(os.path.join(_ROOT, "config.yaml"))

    def __init__(self, config_path="config.yaml", log=None):
        replacement = os.environ.get(CONFIG_VARIABLE)
        if replacement and os.path.realpath(config_path) == checkout:
            config_path = replacement
        original(self, config_path=config_path, log=log)

    module.ConfigManager.__init__ = __init__


class _Finder(importlib.abc.MetaPathFinder):
    """Changes ``ConfigManager`` when the process imports it, not before."""

    def find_spec(self, name, path=None, target=None):
        if name != _CONFIG_MODULE:
            return None
        sys.meta_path.remove(self)
        spec = importlib.util.find_spec(name)
        if spec is None:
            return None
        execute = spec.loader.exec_module

        def exec_module(module):
            execute(module)
            _redirect_class(module)

        spec.loader.exec_module = exec_module
        return spec


def redirect() -> None:
    """Apply ``CONFIG_VARIABLE`` to ``ConfigManager`` of this process."""
    if getattr(sys, "_nodo_test_redirect", False):
        return
    sys._nodo_test_redirect = True
    if _CONFIG_MODULE in sys.modules:
        _redirect_class(sys.modules[_CONFIG_MODULE])
    else:
        sys.meta_path.insert(0, _Finder())


def pass_to_children() -> None:
    """Make each Python process that this one starts run the guard and the redirect."""
    paths = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p and p != _SITE]
    os.environ["PYTHONPATH"] = os.pathsep.join([_SITE, *paths])
