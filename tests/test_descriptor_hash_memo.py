"""The local hashes and the comparisons of the texts that are not in memory are calculated
one time: a second start of a service does not read its big texts again for them.
"""
import hashlib
from unittest.mock import patch

import pytest

from tests.config_bootstrap import load_example_config

load_example_config()  # Before ``src``: its modules keep the paths of the first config.

from protos import celaut_pb2 as celaut
from src.utils import descriptor_blocks, descriptor_file, formal_parts
from tests.own_process import in_own_process
from tests.test_service_outline import MB, SIZES, _peak
from tests.test_start_outline import _decisions, node, stored  # noqa: F401 (fixture)

pytestmark = pytest.mark.skipif(
    node.IMPORT_ERROR is not None, reason=f"Missing runtime dependencies: {node.IMPORT_ERROR}")

if node.IMPORT_ERROR is None:
    from src.utils import utils as nodo_utils


class _Text(formal_parts.Content):
    def __init__(self, data: bytes, key=None):
        self.data, self.size, self.key, self.reads = data, len(data), key, 0

    def chunks(self):
        self.reads += 1
        yield self.data


def _hash(value) -> str:
    return formal_parts.local_hash([("ref", 0)], [[("text", value)]])


def test_a_text_with_a_key_is_read_one_time():
    formal_parts.clear_memo()
    data = hashlib.shake_256(b"a").digest(1000)
    text = _Text(data, key="k")
    assert _hash(text) == _hash(text) == _hash(data)
    assert text.reads == 1
    other = _Text(data, key="other")
    assert formal_parts.equal([("text", text)], [], [("text", other)], [])
    assert formal_parts.equal([("text", text)], [], [("text", other)], [])
    assert (text.reads, other.reads) == (2, 1)
    different = _Text(data[:-1] + b"?", key="different")
    for _ in range(2):
        assert not formal_parts.equal([("text", text)], [], [("text", different)], [])
    assert different.reads == 1


def test_a_text_that_is_gone_raises_also_with_a_remembered_result():
    formal_parts.clear_memo()
    text = _Text(b"y" * 100, key="gone")
    _hash(text)

    def gone():
        raise OSError("gone")

    text.check = gone
    with pytest.raises(OSError):
        _hash(text)


def test_a_text_with_no_key_is_read_each_time():
    text = _Text(b"x" * 100)
    assert _hash(text) == _hash(text)
    assert text.reads == 2


def test_a_key_of_the_memo_does_not_grow_with_the_number_of_parts():
    formal_parts.clear_memo()
    parts = [("text", b"%d" % i) for i in range(200_001)] + [("text", _Text(b"big", key="k"))]
    formal_parts.local_hash(parts, [])
    (key,) = formal_parts._memo
    assert len(repr(key)) < 200


@in_own_process
def test_the_hash_of_a_descriptor_in_memory_holds_its_text_one_time():
    descriptor = celaut.Descriptor()
    descriptor.parts.add(text=hashlib.shake_256(b"m").digest(32 * MB))
    assert _peak(lambda: formal_parts.local_hash(descriptor, [])) < 40 * MB


def test_the_memo_has_a_limit():
    formal_parts.clear_memo()
    with patch.object(formal_parts, "_MEMO_SIZE", 4):
        for i in range(10):
            _hash(_Text(b"%d" % i, key=i))
        assert len(formal_parts._memo) == 4


def test_the_second_start_reads_less_and_decides_the_same(stored):
    service_id = stored(MB)
    formal_parts.clear_memo()
    content, file_text = descriptor_blocks._content, descriptor_file._FileText.chunks
    read = [0]

    def block(stored_, block_id):
        read[0] += stored_.sizes[block_id]
        return content(stored_, block_id)

    def of_file(text):
        read[0] += text.size
        return file_text(text)

    results, sizes = [], []
    with patch.object(descriptor_blocks, "_content", block), \
            patch.object(descriptor_file._FileText, "chunks", of_file):
        for _ in range(2):
            spec = nodo_utils.load_service_outline(service_id)
            read[0] = 0
            results.append(_decisions(spec))
            sizes.append(read[0])
    assert results[0] == results[1]
    assert sizes[0] > 10 * MB and sizes[1] < sizes[0] // 10, sizes


@in_own_process
def test_the_memory_of_the_memo_does_not_grow_with_the_size_of_a_text(stored):
    peaks = []
    for size in SIZES:
        service_id = stored(size)
        formal_parts.clear_memo()
        peaks.append(_peak(lambda: _decisions(nodo_utils.load_service_outline(service_id))))
    assert max(peaks) < 16 * MB and peaks[1] - peaks[0] < 2 * MB, peaks
