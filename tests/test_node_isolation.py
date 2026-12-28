"""The tests cannot reach a node of this machine (``node_isolation``).

The child processes here keep their own record, so that what they are refused does not
fail these tests.
"""
import os
import subprocess
import sys

import pytest

from tests import node_isolation

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _child(code: str, record) -> subprocess.CompletedProcess:
    env = {**os.environ, node_isolation.RECORD_VARIABLE: str(record)}
    return subprocess.run([sys.executable, "-c", code], cwd=_ROOT, env=env,
                          capture_output=True, text=True, timeout=60)


def _refused(tmp_path, *accesses):
    """Run each access in a child, and require that the guard refuses each one.

    No access here can write, also with no guard: a read, or a program that does nothing.
    """
    record = tmp_path / "record"
    code = ("import os, sqlite3, subprocess, sys\n"
            "node = os.sep + 'nodo'\n"  # The argument of this child must not name the path.
            "for access in (" + "".join(f"lambda: {a}, " for a in accesses) + "):\n"
            "    try:\n"
            "        access()\n"
            "    except PermissionError as e:\n"
            "        assert 'test guard' in str(e), e\n"
            "    else:\n"
            "        raise SystemExit('not refused')\n")
    code = code.replace("/nodo", "' + node + '")

    child = _child(code, record)

    assert child.returncode == 0, child.stderr
    assert len(record.read_text().splitlines()) == len(accesses)


def test_a_child_process_is_refused_the_node_and_it_is_recorded(tmp_path):
    _refused(tmp_path,
             "open('/nodo/config.yaml')",
             "open('//nodo/config.yaml')",
             "os.listdir('/nodo')",
             "sqlite3.connect('file:/nodo/storage/database.sqlite?mode=ro', uri=True)",
             "sqlite3.connect('file:///nodo/storage/database.sqlite?mode=ro', uri=True)")


def test_a_program_that_names_the_node_is_not_started(tmp_path):
    _refused(tmp_path,
             "subprocess.run(['true', '/nodo/x'])",
             "subprocess.run(['true', '--dir=/nodo'])",
             "subprocess.run(['true', '${X:-/nodo}'])",
             "subprocess.run(': /run/nodo/x', shell=True)",
             "os.system(': //nodo')",
             "os.execv('/bin/true', ['true', '/nodo'])",
             "os.posix_spawn('/bin/true', ['true', '/nodo'], {})")


def test_a_python_child_cannot_lose_the_guard(tmp_path):
    _refused(tmp_path,
             "subprocess.run([sys.executable, '-c', ''], env={**os.environ, 'PYTHONPATH': '.'})",
             "subprocess.run([sys.executable, '-c', ''], env={})")


@pytest.mark.parametrize("path", [
    "/nodo", "/nodo/x", "//nodo/x", "///run//nodo", "/tmp/../nodo/x", b"/nodo/x",
    "file:/nodo/x?mode=ro", "file://localhost/nodo/x", "file:///nodo/x?mode=ro",
    "file:///%6Eodo/x",
])
def test_each_form_of_a_node_path_is_known(path):
    assert node_isolation._below_a_node(path)


@pytest.mark.parametrize("path", [
    "/nodox", "/home/a/nodo/x", "file::memory:", "\0/nodo", 3, ("127.0.0.1", 80),
])
def test_another_path_is_not_a_node_path(path):
    assert not node_isolation._below_a_node(path)


def test_a_symlink_to_the_node_is_the_node_but_its_name_is_not(tmp_path):
    link = tmp_path / "link"
    link.symlink_to("/nodo")

    assert node_isolation._below_a_node(link / "x")
    assert node_isolation._below_a_node(f"file://{link}/x?mode=ro")
    assert node_isolation._below_a_node(link)
    assert not node_isolation._below_a_node(link, follow=False)
    link.unlink()


def test_the_default_config_of_a_child_process_is_the_one_of_the_test(tmp_path):
    code = ("from src.utils.config import ConfigManager\n"
            "config = ConfigManager()\n"
            "for key in ('MAIN_DIR', 'STORAGE', 'DATABASE_FILE', 'BLOCKDIR', 'CACHE', 'REGISTRY'):\n"
            "    print(config.get(key))\n")

    child = _child(code, tmp_path / "record")

    assert child.returncode == 0, child.stderr
    paths = child.stdout.split()[-6:]
    assert len(paths) == 6 and not any(path.startswith("/nodo/") or path == "/nodo" for path in paths), paths
