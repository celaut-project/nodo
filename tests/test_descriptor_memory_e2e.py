"""The memory of each operation on a descriptor of several hundred MB, with references
(PLAN P16b): receive, validate, compare, identify, store, send and start.

Each operation runs in a process of its own (``descriptor_memory_child``). This process reads
the memory of that one while it runs, at two sizes, one the double of the other. An operation
passes if its new private memory is under ``LIMIT`` at the two sizes, and does not grow by
more than ``GROWTH``.

The measure is the anonymous memory (``RssAnon``). The pages of a file that a process maps
are also in its RSS, but the system can remove them, so the peak of the RSS is only in the
table. The table of the run is in the output (``pytest -s``), and in the file of
``NODO_TEST_MEMORY_TABLE``.

The normal suite uses small sizes. A load of a whole text still makes the peak grow by more
than ``GROWTH`` at these sizes. ``NODO_TEST_HUGE=1`` uses the sizes of several hundred MB,
and also runs the operations on a service with more than 2 GiB of texts, which protobuf
cannot hold in one message. It needs 8 GB of disk and some minutes.
"""
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import pytest

from tests.descriptor_memory_child import ANNOUNCEMENT_OPS, INLINE_OPS, MB, SERVICE_OPS

GIB = 1024 * MB
BIG = os.environ.get("NODO_TEST_HUGE") == "1"
#: A process takes some MB for a contract document (27 MB at the most) and its buffers.
LIMIT = 96 * MB
GROWTH = (24 if BIG else 12) * MB

# The announcement has the limit of a received message (256 MiB). ``inline`` is a service
# that comes with its texts inline.
SIZES = ({"announcement": (100 * MB, 200 * MB), "service": (192 * MB, 384 * MB),
          "inline": (192 * MB, 384 * MB)} if BIG else
         {"announcement": (32 * MB, 64 * MB), "service": (48 * MB, 96 * MB),
          "inline": (48 * MB, 96 * MB)})
HUGE = 2 * GIB + 256 * MB
OPERATIONS = {"announcement": ANNOUNCEMENT_OPS, "service": SERVICE_OPS, "inline": INLINE_OPS}
BUILDS = ("announcement_build", "service_build", "inline_build")

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The first test of each kind runs each operation, which takes some minutes on a busy machine.
pytestmark = pytest.mark.timeout(1800)


def _anonymous(pid):
    try:
        with open(f"/proc/{pid}/status") as f:
            return next((int(line.split()[1]) * 1024 for line in f
                         if line.startswith("RssAnon:")), 0)
    except OSError:
        return 0


def _measure(name, root, size):
    """Run ``name`` in a new process: its error, and the peaks of its new memory."""
    log = os.path.join(root, f"{name}.log")
    with open(log, "w") as stderr:
        child = subprocess.Popen(
            [sys.executable, "-c", "from tests.descriptor_memory_child import main; main()",
             name, root, str(size)],
            cwd=_ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr, text=True,
            errors="replace")
        watchdog = threading.Timer(900, child.kill)
        watchdog.start()
        try:
            def mark(prefix):
                for line in child.stdout:
                    if line.startswith(prefix):
                        return line[len(prefix):]
                with open(log) as f:
                    raise AssertionError(f"{name} stopped before {prefix}:\n{f.read()[-4000:]}")

            def tell():
                child.stdin.write("\n")
                child.stdin.flush()

            mark("@@ready")
            base = peak = _anonymous(child.pid)
            with open(f"/proc/{child.pid}/status") as f:
                resident = next(int(line.split()[1]) * 1024 for line in f
                                if line.startswith("VmRSS:"))
            running = True

            def sample():
                nonlocal peak
                while running:
                    peak = max(peak, _anonymous(child.pid))
                    time.sleep(0.001)

            sampler = threading.Thread(target=sample)
            sampler.start()
            try:
                tell()
                result = json.loads(mark("@@done"))
                tell()
                child.communicate(timeout=60)
            except (AssertionError, BrokenPipeError) as e:
                # The process stopped in the operation: that is its result.
                result = {"error": f"the process stopped: {str(e)[-500:]}", "hwm": resident}
            finally:
                running = False
                sampler.join()
        finally:
            watchdog.cancel()
            if child.poll() is None:
                child.kill()
                child.wait()
    return {"error": result["error"], "private": peak - base,
            "rss": result["hwm"] - resident}


def _run(kind, size, root):
    """Each operation of ``kind`` at ``size``, in order: one uses what the one before made.
    After an error, the next ones have no result."""
    results, failed = {}, None
    for name in OPERATIONS[kind]:
        if failed:
            results[name] = {"error": f"not run: {failed} failed", "private": None,
                             "rss": None}
            continue
        results[name] = _measure(name, root, size)
        # An operation that only reads does not stop the next ones.
        if results[name]["error"] and name in (
                "announcement_build", "announcement_store", "service_build", "service_send",
                "service_receive", "service_store", "inline_build", "inline_validate"):
            failed = name
    return results


def _table(rows):
    def number(value):
        return "-" if value is None else f"{value / MB:.0f}"

    lines = ["operation | size MB | private peak MB | RSS peak MB | result"]
    for size, results in rows:
        for name, r in results.items():
            if name in BUILDS:
                continue
            ok = not r["error"] and r["private"] < LIMIT
            lines.append(f"{name} | {size // MB} | {number(r['private'])} | "
                         f"{number(r['rss'])} | {'ok' if ok else r['error'] or 'over the limit'}")
    text = "\n".join(lines)
    print("\n" + text)
    path = os.environ.get("NODO_TEST_MEMORY_TABLE")
    if path:
        with open(path, "a") as f:
            f.write(text + "\n")


def _runs(kind, sizes):
    rows = []
    for size in sizes:
        root = tempfile.mkdtemp(prefix=f"nodo-memory-{kind}-")
        try:
            rows.append((size, _run(kind, size, root)))
        finally:
            shutil.rmtree(root, ignore_errors=True)
    _table(rows)
    return rows


def _shared(tmp_path_factory, kind, sizes):
    """``_runs``, one time for all the workers of xdist: the first one makes the results, and
    the others read them. Only one worker measures at a time, so the memory and the disk that
    the runs use are not multiplied."""
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return _runs(kind, sizes)
    shared = tmp_path_factory.getbasetemp().parent  # The directory of this run of pytest.
    with open(shared / "descriptor-memory.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        saved = shared / f"descriptor-memory-{kind}-{sizes[0]}.json"
        if not saved.exists():
            saved.write_text(json.dumps(_runs(kind, sizes)))
        return json.loads(saved.read_text())


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """``runs(kind)``: the results of the two sizes of ``kind``, made one time."""
    made = {}

    def get(kind):
        if kind not in made:
            made[kind] = _shared(tmp_path_factory, kind, SIZES[kind])
        return made[kind]

    return get


def _cases(kind):
    return [name for name in OPERATIONS[kind] if name not in BUILDS]


def _check(rows, name):
    for size, results in rows:
        for build in BUILDS:
            if build in results:
                assert not results[build]["error"], results[build]
        result = results[name]
        assert not result["error"], f"{size // MB} MB: {result['error']}"
        assert result["private"] < LIMIT, f"{size // MB} MB: {result['private'] // MB} MB"
    if len(rows) > 1:
        small, big = (results[name]["private"] for _, results in rows)
        assert big - small < GROWTH, f"the peak grows: {small // MB} MB, {big // MB} MB"


@pytest.mark.parametrize("name", _cases("announcement"))
def test_an_announcement_with_big_texts_does_not_grow_the_memory(runs, name):
    _check(runs("announcement"), name)


@pytest.mark.parametrize("name", _cases("service"))
def test_a_service_with_big_texts_does_not_grow_the_memory(runs, name):
    _check(runs("service"), name)


@pytest.mark.parametrize("name", _cases("inline"))
def test_a_service_that_comes_inline_does_not_grow_the_memory(runs, name):
    _check(runs("inline"), name)


@pytest.fixture(scope="module")
def huge_run(tmp_path_factory):
    return _shared(tmp_path_factory, "service", (HUGE,))


@pytest.mark.skipif(not BIG,
                    reason="more than 2 GiB: set NODO_TEST_HUGE=1")
@pytest.mark.parametrize("name", _cases("service"))
def test_a_service_of_more_than_2_gib_does_not_grow_the_memory(huge_run, name):
    _check(huge_run, name)
