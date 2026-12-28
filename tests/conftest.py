"""Test bootstrap.

No test reads or writes a node that is installed on this machine (``node_isolation``):
the process, and each Python process that it starts, has a temporary config and a guard.

The guard is a check of the Python audit events, not a sandbox. It does not cover:

- What a program that is not Python does (a shell script, ``sqlite3``, ``rm``). Only
  its arguments and its directory are examined: a path that it builds, or reads from a
  file, from its standard input or from its environment, is not seen.
- A Python child that does not import ``tests/_site/sitecustomize.py``: ``-I``, ``-E``,
  ``-S``, or an interpreter other than ``sys.executable`` with a new environment.
- Calls that have no audit event: ``os.stat``, ``os.path.exists``, ``os.access``,
  ``os.readlink``, ``os.statvfs``, and native code other than ``sqlite3``.
- A name that is relative to a directory descriptor (``dir_fd``).

Most test modules construct a ``ConfigManager`` at import time, which raises
``FileNotFoundError`` when ``config.yaml`` is absent. The modules catch that and
``skipIf`` themselves, so a bare checkout runs green while skipping the bulk of
the suite. When the checkout has no ``config.yaml``, the config of the test is copied
there, and removed on exit. A ``config.yaml`` that exists is left untouched and unread.
"""
import atexit
import os
import shutil
import tempfile

from tests import node_isolation

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CONFIG = os.path.join(_ROOT, "config.yaml")

# A record for this process: a worker of xdist must not see the accesses of another.
_GUARD_DIR = tempfile.TemporaryDirectory(prefix="nodo-test-guard-")
_GUARD_RECORD = os.path.join(_GUARD_DIR.name, "record")
os.environ[node_isolation.RECORD_VARIABLE] = _GUARD_RECORD
node_isolation.guard()
node_isolation.pass_to_children()
node_isolation.redirect()

from tests.config_bootstrap import load_example_config  # noqa: E402

os.environ[node_isolation.CONFIG_VARIABLE] = _TEST_CONFIG = load_example_config()

if not os.path.exists(_CONFIG):
    shutil.copyfile(_TEST_CONFIG, _CONFIG)

    @atexit.register
    def _remove_generated_config():
        try:
            os.remove(_CONFIG)
        except OSError:
            pass


import pytest  # noqa: E402


# Scripts that drive a running node (`tests/main.py` reads its services file and dials
# its gateway). They are not tests of this code, so a bare `pytest tests` must not try
# to import them; run them by hand against a node.
collect_ignore = ["test_build.py", "test_start_service.py"]


@pytest.fixture(autouse=True)
def _fresh_query_cache():
    """The query cache (#456) is process-wide; a test must not inherit another's answers."""
    from src.utils.singleton import Singleton
    from src.utils.tools.query_cache import QueryCache
    Singleton._instances.pop(QueryCache, None)
    yield
    Singleton._instances.pop(QueryCache, None)


def _refused_accesses():
    try:
        with open(_GUARD_RECORD, encoding="utf-8") as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


@pytest.fixture(autouse=True)
def _no_access_to_the_node():
    """Fail a test that reached for the node, also when its code caught the refusal."""
    before = len(_refused_accesses())
    yield
    new = _refused_accesses()[before:]
    if new:
        pytest.fail("Access to the node of this machine:\n" + "\n".join(new))


def pytest_sessionfinish(session):
    """An access outside a test (at import) fails the run too."""
    refused = _refused_accesses()
    if refused:
        print("\nAccesses to the node of this machine:\n" + "\n".join(refused))
        session.exitstatus = session.exitstatus or 1
