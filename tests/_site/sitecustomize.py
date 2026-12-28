"""Python imports this at the start of each process that a test starts.

See ``tests/node_isolation.py``.
"""
import importlib.util
import os

_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "node_isolation.py")
_spec = importlib.util.spec_from_file_location("_node_isolation_of_a_child", _path)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
_module.guard()
_module.redirect()
