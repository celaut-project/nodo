"""The tests cannot reach a node of this machine (``node_isolation``).

The child processes here keep their own record, so that what they are refused does not
fail these tests.
"""
import os
import subprocess
import sys

from tests import node_isolation

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _child(code: str, record) -> subprocess.CompletedProcess:
    env = {**os.environ, node_isolation.RECORD_VARIABLE: str(record)}
    return subprocess.run([sys.executable, "-c", code], cwd=_ROOT, env=env,
                          capture_output=True, text=True, timeout=60)


def test_a_child_process_is_refused_the_node_and_it_is_recorded(tmp_path):
    record = tmp_path / "record"
    code = ("import os, sqlite3\n"
            "for access in (lambda: open('/nodo/x', 'w'), lambda: open('/nodo/config.yaml'),\n"
            "               lambda: os.listdir('/nodo'), lambda: os.remove('/nodo/x'),\n"
            "               lambda: sqlite3.connect('/nodo/storage/database.sqlite')):\n"
            "    try:\n"
            "        access()\n"
            "    except PermissionError as e:\n"
            "        assert 'test guard' in str(e), e\n"
            "    else:\n"
            "        raise SystemExit('not refused')\n")

    child = _child(code, record)

    assert child.returncode == 0, child.stderr
    assert len(record.read_text().splitlines()) == 5


def test_the_default_config_of_a_child_process_is_the_one_of_the_test(tmp_path):
    code = ("from src.utils.config import ConfigManager\n"
            "config = ConfigManager()\n"
            "for key in ('MAIN_DIR', 'STORAGE', 'DATABASE_FILE', 'BLOCKDIR', 'CACHE', 'REGISTRY'):\n"
            "    print(config.get(key))\n")

    child = _child(code, tmp_path / "record")

    assert child.returncode == 0, child.stderr
    paths = child.stdout.split()[-6:]
    assert len(paths) == 6 and not any(path.startswith("/nodo/") or path == "/nodo" for path in paths), paths
