"""Keep the tests away from a node that is installed on this machine.

Three things, for the test process and for each Python process that it starts
(``tests/_site/sitecustomize.py``):

- The guard: an audit hook that refuses each access below ``NODE_PATHS``, a read too,
  and writes it in the record of the process. ``conftest.py`` fails the test. It also
  refuses to start a program whose arguments name a node path, and a child of
  ``sys.executable`` whose ``PYTHONPATH`` does not contain ``tests/_site``.
- The redirect: a ``ConfigManager`` that would read ``config.yaml`` of this checkout
  reads the config of the test instead. A checkout can have a ``config.yaml`` that
  points at the node.

``conftest.py`` says what the guard does not cover.
"""
import importlib.abc
import importlib.util
import os
import re
import sys
from urllib.parse import unquote, urlsplit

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
    "shutil.rmtree": (0,), "socket.sendto": (1,),
}
# These change the name itself: a last component that is a symlink is not followed.
_ON_THE_NAME = {"os.remove", "os.rmdir", "os.rename", "os.link", "os.symlink"}
# Each event that starts a program, and the positions of the program, the arguments,
# the directory and the environment.
_PROGRAMS = {
    "subprocess.Popen": (0, 1, 2, 3), "os.posix_spawn": (0, 1, None, 2),
    "os.exec": (0, 1, None, 2), "os.system": (None, 0, None, None),
}
# A node path in a text: a shell command, a `--flag=` value, a URI.
_IN_TEXT = re.compile(r"(?<![\w.~}/])/+(?:\./+)*(?:run/+)?nodo(?![\w.-])")


def _below_a_node(path, follow: bool = True) -> bool:
    """If ``path`` (a name, or a ``file:`` URI) is a node path or is below one."""
    if isinstance(path, os.PathLike):
        path = os.fspath(path)
    if isinstance(path, bytes):
        path = os.fsdecode(path)
    if not isinstance(path, str) or "\0" in path:
        return False  # A file descriptor, a network address or an abstract socket.
    if path.startswith("file:"):
        path = unquote(urlsplit(path).path)
    path = os.path.abspath(path)
    path = "/" + path.lstrip("/")  # `abspath` keeps two slashes at the start.
    if follow:
        resolved = os.path.realpath(path)
    else:
        parent, name = os.path.split(path)
        resolved = os.path.join(os.path.realpath(parent), name)
    return any(p == node or p.startswith(node + os.sep)
               for p in (path, resolved) for node in NODE_PATHS)


def _text(value) -> str:
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    return os.fsdecode(value) if isinstance(value, bytes) else str(value)


def _refused_program(program, argv, directory, env):
    """Why the guard refuses to start this program, or None."""
    argv = [argv] if isinstance(argv, (str, bytes, os.PathLike)) else list(argv or ())
    words = [_text(word) for word in ([program] if program else []) + argv]
    # The text first: only a word that is a path can be resolved.
    if any(_IN_TEXT.search(w) or (w.startswith(("/", "file:")) and _below_a_node(w))
           for w in words):
        return f"the arguments {words!r} name a node path"
    if directory is not None and _below_a_node(directory):
        return f"the directory {directory!r} is a node path"
    if program and _text(program) == sys.executable:
        env = os.environ if env is None else env
        paths = {_text(k): _text(v) for k, v in env.items()}.get("PYTHONPATH", "")
        if _SITE not in paths.split(os.pathsep):
            return f"the PYTHONPATH of the child {words!r} does not contain {_SITE}"
    return None


def _refuse(why):
    what = f"{why} in {os.environ.get('PYTEST_CURRENT_TEST', 'no test')}"
    record = os.environ.get(RECORD_VARIABLE)
    if record:
        with open(record, "a", encoding="utf-8") as f:
            f.write(what.replace("\n", "\\n") + "\n")
    raise PermissionError(f"test guard: the node of this machine is not for tests: {what}")


def _hook(event, args):
    positions = _EVENTS.get(event)
    if positions is not None:
        for position in positions:
            if position < len(args) and _below_a_node(args[position], event not in _ON_THE_NAME):
                _refuse(f"{event} of {args[position]!r}")
    elif event in _PROGRAMS:
        why = _refused_program(*(None if p is None or p >= len(args) else args[p]
                                 for p in _PROGRAMS[event]))
        if why:
            _refuse(f"{event}: {why}")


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


def python_path(*first: str) -> str:
    """A ``PYTHONPATH`` for a child that still runs the guard: ``first``, then the current one."""
    paths = [*first, _SITE, *os.environ.get("PYTHONPATH", "").split(os.pathsep)]
    return os.pathsep.join(dict.fromkeys(p for p in paths if p))


def pass_to_children() -> None:
    """Make each Python process that this one starts run the guard and the redirect."""
    os.environ["PYTHONPATH"] = python_path()
