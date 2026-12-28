"""Run a test that measures memory with ``tracemalloc`` in a process of its own.

CPython 3.11 can stop with a segmentation fault when a thread that is not a thread of Python
calls into Python while ``tracemalloc`` traces. In the test suite, the JVM that JPype starts
has such a thread. A new process has only the threads of the test.
"""
import functools
import os
import subprocess
import sys

_CHILD = "NODO_TEST_OWN_PROCESS"


def in_own_process(test):
    """Run ``test`` (of pytest) with pytest in a new interpreter. It is run one time, and its
    failure is the failure of the child."""
    @functools.wraps(test)
    def run(*args, **kwargs):
        if os.environ.get(_CHILD):
            jpype = sys.modules.get("jpype")
            assert jpype is None or not jpype.isJVMStarted(), "the measure needs no JVM"
            return test(*args, **kwargs)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        node_id = os.environ["PYTEST_CURRENT_TEST"].rsplit(" ", 1)[0]
        # Without the captured logs, which would push the failure out of the tail kept below.
        child = subprocess.run(
            [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "--show-capture=no",
             node_id],
            cwd=root, env={**os.environ, _CHILD: "1"}, timeout=100,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        # Not an assert: ``python -O`` removes the asserts of this module.
        if child.returncode != 0 or " passed" not in child.stdout:
            # The end of the output is often a log: put the lines of the failure first.
            errors = [line for line in child.stdout.splitlines() if line.startswith("E ")]
            raise AssertionError("\n".join(errors[:20]) + "\n" + child.stdout[-5000:])

    return run
