"""Write the stone: the document that teaches a reader with no other knowledge to read the
bytes of a service (``contract/REASON.md`` rule 2.10, ``base`` in
``contract/descriptors/schemas/REASON.md``).

The stone is the file ``contract/descriptors/documents/stone.descriptor``. This module
makes all of the file: the bytes of the stone (the formal) and the prose for a person.
``tests/test_stone.py`` checks that the file holds the same bytes, that each fact of the
stone is true, and that the programs of the stone agree with the documents that define
the same things (BLAKE2b, protobuf, UTF-8).

The stone has two parts:

1. Raw bytes, with no frame: a staircase of bits, the count of a byte, and numbers in the
   varint encoding.
2. Facts, in the encoding of protobuf: a sequence of field 1 (``Stone.fact``), each one a
   ``Term``. A term is a number (field 3), a sequence of bytes (field 4), or a symbol
   (field 1) with its arguments (field 2, terms). Each fact is true.

Run ``python -m contract.scripts.stone`` from the root of the repository to write the file.
This module is only for the generation of that file: the node does not use it.
"""
import hashlib
import os
from typing import Dict, Iterable, List, NamedTuple, Sequence, Tuple, Union

from src.utils import descriptor_file as df

PATH = os.path.join(df.ROOT, df.DOCUMENTS, "stone" + df.SUFFIX)
MASK = (1 << 64) - 1


# ---------------------------------------------------------------------------
# Terms and symbols

class App(NamedTuple):
    """A symbol with its arguments."""
    op: str
    args: tuple


Term = Union[int, bytes, App]

# The symbols, in the order in which the stone teaches them. The number of a symbol is its
# position plus 1. The text is for a person: it goes into the prose, never into the formal.
SYMBOLS: List[Tuple[str, str]] = [
    ("eq", "the two arguments are the same value"),
    ("not", "the argument is false"),
    ("add", "a + b, with no limit"),
    ("lt", "a < b"),
    ("gt", "a > b"),
    ("sub", "a - b, only where a >= b"),
    ("mul", "a * b"),
    ("div", "the quotient of a / b, with no remainder"),
    ("mod", "the remainder of a / b"),
    ("pow", "a to the power b"),
    ("and", "the bits that are 1 in a and in b"),
    ("or", "the bits that are 1 in a or in b"),
    ("xor", "the bits that are 1 in only one of a and b"),
    ("shl", "a * 2^b"),
    ("shr", "the quotient of a / 2^b"),
    ("len", "the number of items of a sequence of bytes or of a list"),
    ("at", "the item at a position (from 0) of a sequence of bytes or of a list"),
    ("cat", "the sequences or the lists, one after the other"),
    ("part", "the bytes of a sequence, from a position, with a length"),
    ("list", "a list of its arguments, in their order"),
    ("max", "the largest item of a list or of a sequence of bytes"),
    ("min", "the smallest item of a list or of a sequence of bytes"),
    ("sort", "the items of a list or of a sequence of bytes, from the smallest to the largest"),
    ("all", "each item of the list is true (true for an empty list)"),
    ("none", "no item of the list is true (true for an empty list)"),
    ("varint", "the varint encoding of a number"),
    ("fixed32", "a number as 4 bytes, the least significant byte first"),
    ("fixed64", "a number as 8 bytes, the least significant byte first"),
    ("tag", "the key of a field of protobuf: field * 8 + wire type"),
    ("step", "one step of the machine: step(program, input, state) is the next state"),
    ("program", "a program of the machine: a list of instructions, from position 0"),
    ("state", "a state of the machine: state(position, stack, calls, memory, output)"),
    ("halt", "instruction: stop. The state does not change"),
    ("push", "instruction: put the number on the stack"),
    ("pop", "instruction: remove the top of the stack"),
    ("dup", "instruction: put a copy of the item k under the top (0: the top) on the stack"),
    ("swap", "instruction: exchange the top with the item k + 1 under it"),
    ("jump", "instruction: go to the position"),
    ("jumpz", "instruction: remove the top; if it is 0, go to the position"),
    ("load", "instruction: replace the address on the top with the memory at it (0 if none)"),
    ("store", "instruction: remove a value and an address; put the value in the memory"),
    ("out", "instruction: move the top of the stack to the end of the output"),
    ("call", "instruction: put the next position on the calls, and go to the position"),
    ("ret", "instruction: go to the last position of the calls, and remove it"),
    ("trace", "the list of the states of a run, from the first state to the state of halt"),
    ("run", "the output of the machine when it stops, from the first state"),
    ("means", "the first argument has the meaning of the second argument"),
    ("decode", "the fields of a message of protobuf, at its top level only"),
    ("utf8", "the numbers of the characters of a text in UTF-8"),
    ("hex", "the bytes as text: two lowercase hexadecimal digits for each byte"),
    ("hash", "BLAKE2b with a digest of 32 bytes"),
    ("id", "the id of a formal: the type of the hash, ':', and the digest, as text"),
    ("formal", "the key=value lines of a formal, as a list of pairs"),
    ("bits", "the 8 bits of a byte, the most significant bit first"),
    ("second", "the second, the unit of time: 9 192 631 770 periods of the radiation of the "
               "transition between the two hyperfine levels of the ground state of the "
               "caesium 133 atom"),
    ("stone", "the bytes of the formal of this document"),
]
NUMBER: Dict[str, int] = {name: i + 1 for i, (name, _) in enumerate(SYMBOLS)}


class _Sym:
    def __getattr__(self, name: str):
        name = name.rstrip("_")
        if name not in NUMBER:
            raise AttributeError(name)
        return lambda *args: App(name, tuple(args))


S = _Sym()


def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b, n = n & 0x7F, n >> 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _field(number: int, wire: int, payload: Union[int, bytes]) -> bytes:
    key = varint(number << 3 | wire)
    if wire == 0:
        return key + varint(payload)
    return key + varint(len(payload)) + payload


def encode(t: Term) -> bytes:
    """The bytes of a term (a message ``Term``)."""
    if isinstance(t, bool):
        raise TypeError("a fact holds no boolean")
    if isinstance(t, int):
        return _field(3, 0, t)
    if isinstance(t, bytes):
        return _field(4, 2, t)
    out = _field(1, 0, NUMBER[t.op])
    for a in t.args:
        out += _field(2, 2, encode(a))
    return out


def encode_fact(t: Term) -> bytes:
    """The bytes of a fact: field 1 of the message ``Stone``."""
    return _field(1, 2, encode(t))


# ---------------------------------------------------------------------------
# The machine

class State(NamedTuple):
    pc: int
    stack: tuple
    calls: tuple
    memory: tuple
    output: tuple


START = State(0, (), (), (), ())

BINARY = {
    "add": lambda a, b: (a + b) & MASK,
    "sub": lambda a, b: (a - b) & MASK,
    "mul": lambda a, b: (a * b) & MASK,
    "div": lambda a, b: a // b if b else 0,
    "mod": lambda a, b: a % b if b else 0,
    "and": lambda a, b: a & b,
    "or": lambda a, b: a | b,
    "xor": lambda a, b: a ^ b,
    "shl": lambda a, b: (a << (b & 63)) & MASK,
    "shr": lambda a, b: a >> (b & 63),
    "eq": lambda a, b: int(a == b),
    "lt": lambda a, b: int(a < b),
}


def step(code: Sequence[App], data: bytes, s: State) -> State:
    """One step of the machine. ``code`` is the list of the instructions of a program."""
    if s.pc >= len(code) or code[s.pc].op == "halt":
        return s
    ins = code[s.pc]
    op, arg = ins.op, (ins.args[0] if ins.args else None)
    st, pc, calls, mem, out = list(s.stack), s.pc + 1, s.calls, s.memory, s.output
    if op == "push":
        st.append(arg)
    elif op == "pop":
        st.pop()
    elif op == "dup":
        st.append(st[-1 - arg])
    elif op == "swap":
        st[-1], st[-2 - arg] = st[-2 - arg], st[-1]
    elif op in BINARY:
        b, a = st.pop(), st.pop()
        st.append(BINARY[op](a, b))
    elif op == "len":
        st.append(len(data))
    elif op == "at":
        i = st.pop()
        st.append(data[i] if i < len(data) else 0)
    elif op == "jump":
        pc = arg
    elif op == "jumpz":
        if st.pop() == 0:
            pc = arg
    elif op == "load":
        a = st.pop()
        st.append(mem[a] if a < len(mem) else 0)
    elif op == "store":
        v, a = st.pop(), st.pop()
        m = list(mem) + [0] * max(0, a + 1 - len(mem))
        m[a] = v
        mem = tuple(m)
    elif op == "out":
        out = out + (st.pop(),)
    elif op == "call":
        calls, pc = calls + (pc,), arg
    elif op == "ret":
        pc, calls = calls[-1], calls[:-1]
    else:
        raise ValueError(f"not an instruction: {op}")
    return State(pc, tuple(st), calls, mem, out)


def trace(code: Sequence[App], data: bytes, limit: int = 100_000) -> List[State]:
    states = [START]
    while True:
        nxt = step(code, data, states[-1])
        if nxt == states[-1]:
            return states
        states.append(nxt)
        if len(states) > limit:
            raise RuntimeError("the program does not stop")


def run(code: Sequence[App], data: bytes, limit: int = 10_000_000) -> tuple:
    """The output of the machine. The same result as ``trace``, with no list of states."""
    pc, st, calls, mem, out = 0, [], [], [], []
    for _ in range(limit):
        if pc >= len(code) or code[pc].op == "halt":
            return tuple(out)
        ins = code[pc]
        op, arg = ins.op, (ins.args[0] if ins.args else None)
        pc += 1
        if op == "push":
            st.append(arg)
        elif op == "pop":
            st.pop()
        elif op == "dup":
            st.append(st[-1 - arg])
        elif op == "swap":
            st[-1], st[-2 - arg] = st[-2 - arg], st[-1]
        elif op in BINARY:
            b, a = st.pop(), st.pop()
            st.append(BINARY[op](a, b))
        elif op == "len":
            st.append(len(data))
        elif op == "at":
            i = st.pop()
            st.append(data[i] if i < len(data) else 0)
        elif op == "jump":
            pc = arg
        elif op == "jumpz":
            if st.pop() == 0:
                pc = arg
        elif op == "load":
            a = st.pop()
            st.append(mem[a] if a < len(mem) else 0)
        elif op == "store":
            v, a = st.pop(), st.pop()
            if a >= len(mem):
                mem.extend([0] * (a + 1 - len(mem)))
            mem[a] = v
        elif op == "out":
            out.append(st.pop())
        elif op == "call":
            calls.append(pc)
            pc = arg
        elif op == "ret":
            pc = calls.pop()
        else:
            raise ValueError(f"not an instruction: {op}")
    raise RuntimeError("the program does not stop")


class Asm:
    """A list of instructions with labels. A label is a string in place of a position."""

    def __init__(self):
        self.code: List[Tuple[str, tuple]] = []
        self.labels: Dict[str, int] = {}

    def label(self, name: str) -> None:
        assert name not in self.labels, name
        self.labels[name] = len(self.code)

    def __call__(self, op: str, *args) -> "Asm":
        assert op in NUMBER, op
        self.code.append((op, args))
        return self

    def build(self) -> Tuple[App, ...]:
        return tuple(
            App(op, tuple(self.labels[a] if isinstance(a, str) else a for a in args))
            for op, args in self.code
        )


def program(code: Sequence[App]) -> App:
    return App("program", tuple(code))


def state(s: State) -> App:
    return S.state(s.pc, S.list(*s.stack), S.list(*s.calls), S.list(*s.memory),
                   S.list(*s.output))


# ---------------------------------------------------------------------------
# The programs of the stone

def protobuf_program() -> Tuple[App, ...]:
    """Decode the top level of a message of protobuf. For each field, the output is the
    field number, the wire type, and: the value (wire types 0, 1, 5), or the position and
    the length of the bytes (wire type 2). Memory: 0 position, 1 result, 2 shift."""
    a = Asm()
    a("push", 0)("push", 0)("store")
    a.label("loop")
    a("push", 0)("load")("len")("lt")("jumpz", "end")
    a("call", "varint")
    a("dup", 0)("push", 3)("shr")("out")
    a("push", 7)("and")
    a("dup", 0)("out")
    a("dup", 0)("push", 0)("eq")("jumpz", "not0")
    a("pop")("call", "varint")("out")("jump", "loop")
    a.label("not0")
    a("dup", 0)("push", 2)("eq")("jumpz", "not2")
    a("pop")("call", "varint")
    a("push", 0)("load")("out")
    a("dup", 0)("out")
    a("push", 0)("load")("add")
    a("push", 0)("swap", 0)("store")
    a("jump", "loop")
    a.label("not2")
    a("dup", 0)("push", 1)("eq")("jumpz", "not1")
    a("pop")("push", 8)("call", "fixed")("out")("jump", "loop")
    a.label("not1")
    a("pop")("push", 4)("call", "fixed")("out")("jump", "loop")
    a.label("end")
    a("halt")
    # varint: read a varint at the position; put it on the stack.
    a.label("varint")
    a("push", 1)("push", 0)("store")
    a("push", 2)("push", 0)("store")
    a.label("varint-loop")
    a("push", 0)("load")("at")
    a("push", 0)("push", 0)("load")("push", 1)("add")("store")
    a("dup", 0)("push", 127)("and")
    a("push", 2)("load")("shl")
    a("push", 1)("load")("or")
    a("push", 1)("swap", 0)("store")
    a("push", 2)("push", 2)("load")("push", 7)("add")("store")
    a("push", 128)("and")("jumpz", "varint-end")
    a("jump", "varint-loop")
    a.label("varint-end")
    a("push", 1)("load")("ret")
    # fixed: read n bytes (n on the stack), the least significant byte first.
    a.label("fixed")
    a("push", 1)("push", 0)("store")
    a("push", 2)("push", 0)("store")
    a.label("fixed-loop")
    a("dup", 0)("jumpz", "fixed-end")
    a("push", 0)("load")("at")
    a("push", 2)("load")("shl")
    a("push", 1)("load")("or")
    a("push", 1)("swap", 0)("store")
    a("push", 0)("push", 0)("load")("push", 1)("add")("store")
    a("push", 2)("push", 2)("load")("push", 8)("add")("store")
    a("push", 1)("sub")
    a("jump", "fixed-loop")
    a.label("fixed-end")
    a("pop")("push", 1)("load")("ret")
    return a.build()


def utf8_program() -> Tuple[App, ...]:
    """Decode a text in UTF-8: the output is the number of each character.
    Memory: 0 position."""
    a = Asm()
    a("push", 0)("push", 0)("store")
    a.label("loop")
    a("push", 0)("load")("len")("lt")("jumpz", "end")
    a("call", "byte")
    a("dup", 0)("push", 128)("lt")("jumpz", "multi")
    a("out")("jump", "loop")
    a.label("multi")
    a("dup", 0)("push", 224)("lt")("jumpz", "three")
    a("push", 31)("and")("push", 1)("jump", "more")
    a.label("three")
    a("dup", 0)("push", 240)("lt")("jumpz", "four")
    a("push", 15)("and")("push", 2)("jump", "more")
    a.label("four")
    a("push", 7)("and")("push", 3)
    a.label("more")
    a("dup", 0)("jumpz", "done")
    a("push", 1)("sub")
    a("swap", 0)
    a("push", 6)("shl")
    a("call", "byte")("push", 63)("and")("or")
    a("swap", 0)
    a("jump", "more")
    a.label("done")
    a("pop")("out")("jump", "loop")
    a.label("end")
    a("halt")
    a.label("byte")
    a("push", 0)("load")("at")
    a("push", 0)("push", 0)("load")("push", 1)("add")("store")
    a("ret")
    return a.build()


BLAKE2B_IV = (
    0x6A09E667F3BCC908, 0xBB67AE8584CAA73B, 0x3C6EF372FE94F82B, 0xA54FF53A5F1D36F1,
    0x510E527FADE682D1, 0x9B05688C2B3E6C1F, 0x1F83D9ABFB41BD6B, 0x5BE0CD19137E2179,
)
BLAKE2B_SIGMA = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15),
    (14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3),
    (11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4),
    (7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8),
    (9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13),
    (2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9),
    (12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11),
    (13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10),
    (6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5),
    (10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0),
)


def blake2b_program() -> Tuple[App, ...]:
    """BLAKE2b with a digest of 32 bytes and no key (RFC 7693). The output is the 32 bytes
    of the digest. Memory: 0-7 h, 8-23 v, 24-39 m, 40 offset, 41 last, 42 t."""
    H, V, M, OFF, LAST, T = 0, 8, 24, 40, 41, 42
    a = Asm()

    def rotr(n):
        a("dup", 0)("push", n)("shr")("swap", 0)("push", 64 - n)("shl")("or")

    def g(i, j, k, l, x, y):
        va, vb, vc, vd = V + i, V + j, V + k, V + l
        for mx, r1, r2 in ((x, 32, 24), (y, 16, 63)):
            a("push", va)("push", va)("load")("push", vb)("load")("add")
            a("push", M + mx)("load")("add")("store")
            a("push", vd)("push", vd)("load")("push", va)("load")("xor")
            rotr(r1)
            a("store")
            a("push", vc)("push", vc)("load")("push", vd)("load")("add")("store")
            a("push", vb)("push", vb)("load")("push", vc)("load")("xor")
            rotr(r2)
            a("store")

    for i, iv in enumerate(BLAKE2B_IV):
        a("push", H + i)("push", iv ^ (0x01010020 if i == 0 else 0))("store")
    a("push", OFF)("push", 0)("store")
    a.label("block")
    for w in range(16):
        a("push", M + w)("push", 0)
        for j in range(8):
            a("push", OFF)("load")("push", 8 * w + j)("add")("at")
            a("push", 8 * j)("shl")("or")
        a("store")
    a("len")("push", OFF)("load")("sub")("push", 128)("swap", 0)("lt")
    a("jumpz", "last")
    a("push", LAST)("push", 0)("store")
    a("push", T)("push", OFF)("load")("push", 128)("add")("store")
    a("jump", "compress")
    a.label("last")
    a("push", LAST)("push", 1)("store")
    a("push", T)("len")("store")
    a.label("compress")
    for i in range(8):
        a("push", V + i)("push", H + i)("load")("store")
    for i, iv in enumerate(BLAKE2B_IV):
        a("push", V + 8 + i)("push", iv)("store")
    a("push", V + 12)("push", V + 12)("load")("push", T)("load")("xor")("store")
    a("push", V + 14)("push", V + 14)("load")("push", 0)("push", LAST)("load")("sub")
    a("xor")("store")
    for r in range(12):
        s = BLAKE2B_SIGMA[r % 10]
        g(0, 4, 8, 12, s[0], s[1])
        g(1, 5, 9, 13, s[2], s[3])
        g(2, 6, 10, 14, s[4], s[5])
        g(3, 7, 11, 15, s[6], s[7])
        g(0, 5, 10, 15, s[8], s[9])
        g(1, 6, 11, 12, s[10], s[11])
        g(2, 7, 8, 13, s[12], s[13])
        g(3, 4, 9, 14, s[14], s[15])
    for i in range(8):
        a("push", H + i)("push", H + i)("load")("push", V + i)("load")("xor")
        a("push", V + 8 + i)("load")("xor")("store")
    a("push", LAST)("load")("jumpz", "next")
    a("jump", "output")
    a.label("next")
    a("push", OFF)("push", OFF)("load")("push", 128)("add")("store")
    a("jump", "block")
    a.label("output")
    for i in range(4):
        for j in range(8):
            a("push", H + i)("load")("push", 8 * j)("shr")("push", 255)("and")("out")
    a("halt")
    return a.build()


# ---------------------------------------------------------------------------
# The meaning of each symbol, for the tests: a fact is true if it evaluates to True.

def _decode(data: bytes) -> tuple:
    out, pos = [], 0

    def read_varint():
        nonlocal pos
        result = shift = 0
        while True:
            b = data[pos]
            pos += 1
            result |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                return result

    while pos < len(data):
        key = read_varint()
        field, wire = key >> 3, key & 7
        out += [field, wire]
        if wire == 0:
            out.append(read_varint())
        elif wire == 2:
            n = read_varint()
            out += [pos, n]
            pos += n
        elif wire in (1, 5):
            n = 8 if wire == 1 else 4
            out.append(int.from_bytes(data[pos:pos + n], "little"))
            pos += n
        else:
            raise ValueError(f"wire type {wire}")
    return tuple(out)


def _hash(data: bytes) -> tuple:
    return tuple(hashlib.blake2b(data, digest_size=32).digest())


def _id(data: bytes) -> bytes:
    return (bytes(_hash(b"")).hex() + ":" + bytes(_hash(data)).hex()).encode()


def _formal(data: bytes) -> tuple:
    return tuple(tuple(line.split(b"=", 1)) for line in data.split(b"\n"))


def evaluate(t: Term, this: bytes = None):
    """The value of a term. ``this`` is the value of ``stone()``: the bytes of the formal."""
    if isinstance(t, (int, bytes)):
        return t
    op, args = t.op, t.args
    if op == "program":
        return t
    if op == "stone":
        if this is None:
            raise ValueError("no value for stone: give the bytes of the formal")
        return this
    if op == "list":
        return tuple(evaluate(x, this) for x in args)
    if op == "state":
        return State(*(evaluate(x, this) for x in args))
    v = [evaluate(x, this) for x in args]
    if op == "eq":
        return v[0] == v[1]
    if op == "not":
        return v[0] is False
    if op == "lt":
        return v[0] < v[1]
    if op == "gt":
        return v[0] > v[1]
    if op == "max":
        return max(v[0])
    if op == "min":
        return min(v[0])
    if op == "sort":
        return bytes(sorted(v[0])) if isinstance(v[0], bytes) else tuple(sorted(v[0]))
    if op == "all":
        return all(x is True for x in v[0])
    if op == "none":
        return all(x is False for x in v[0])
    if op == "add":
        return v[0] + v[1]
    if op == "sub":
        assert v[0] >= v[1]
        return v[0] - v[1]
    if op == "mul":
        return v[0] * v[1]
    if op == "div":
        return v[0] // v[1]
    if op == "mod":
        return v[0] % v[1]
    if op == "pow":
        return v[0] ** v[1]
    if op == "and":
        return v[0] & v[1]
    if op == "or":
        return v[0] | v[1]
    if op == "xor":
        return v[0] ^ v[1]
    if op == "shl":
        return v[0] << v[1]
    if op == "shr":
        return v[0] >> v[1]
    if op == "len":
        return len(v[0])
    if op == "at":
        return v[0][v[1]]
    if op == "cat":
        return type(v[0])().join(v) if isinstance(v[0], bytes) else sum(v, ())
    if op == "part":
        return v[0][v[1]:v[1] + v[2]]
    if op == "varint":
        return varint(v[0])
    if op == "fixed32":
        return v[0].to_bytes(4, "little")
    if op == "fixed64":
        return v[0].to_bytes(8, "little")
    if op == "tag":
        return v[0] * 8 + v[1]
    if op == "step":
        return step(args[0].args, v[1], v[2])
    if op == "trace":
        return tuple(trace(args[0].args, v[1]))
    if op == "run":
        return run(args[0].args, v[1])
    if op == "decode":
        return _decode(v[0])
    if op == "utf8":
        return tuple(ord(c) for c in v[0].decode("utf-8"))
    if op == "hex":
        return v[0].hex().encode()
    if op == "hash":
        return _hash(v[0])
    if op == "id":
        return _id(v[0])
    if op == "formal":
        return _formal(v[0])
    if op == "bits":
        return tuple((v[0] >> (7 - i)) & 1 for i in range(8))
    raise ValueError(f"no value for {op}")


# The symbols that a program defines (means(symbol(), program(...)) in the stone).
DEFINED_BY_PROGRAM = {
    "decode": protobuf_program,
    "utf8": utf8_program,
    "hash": blake2b_program,
}


# ---------------------------------------------------------------------------
# The two parts

def raw_part() -> bytes:
    out = bytearray(bytes((1 << k) - 1 for k in range(1, 9)))
    out += bytes(range(256))
    for n in range(301):
        out += varint(n)
    for k in range(64):
        out += varint(1 << k)
    out += varint(MASK)
    return bytes(out)


def _step_fact(code: Sequence[App], data: bytes, s: State) -> Term:
    return S.eq(S.step(program(code), data, state(s)), state(step(code, data, s)))


def facts() -> List[Term]:
    F: List[Term] = []
    big = [127, 128, 255, 256, 300, 1 << 32, 1 << 63, MASK]

    # Equal and not equal.
    F += [S.eq(k, k) for k in list(range(21)) + big]
    F += [S.not_(S.eq(a, b)) for a, b in
          [(0, 1), (1, 0), (1, 2), (2, 1), (2, 5), (7, 3), (127, 128), (255, 256)]]
    # Add, less than, subtract.
    F += [S.eq(S.add(a, b), a + b) for a in range(7) for b in range(7)]
    F += [S.eq(S.add(a, b), a + b) for a, b in [(127, 1), (255, 1), (MASK, 1), (1000, 24)]]
    F += [S.not_(S.eq(S.add(2, 2), 5)), S.not_(S.eq(S.add(3, 1), 3))]
    F += [S.lt(a, b) for a in range(6) for b in range(6) if a < b]
    F += [S.not_(S.lt(a, b)) for a in range(6) for b in range(6) if a >= b]
    F += [S.lt(MASK, 1 << 64), S.not_(S.lt(1 << 64, MASK))]
    # Greater than: lt with the arguments in the other order.
    F += [S.eq(S.gt(a, b), S.lt(b, a)) for a, b in
          [(1, 0), (3, 2), (5, 1), (256, 255), (1 << 64, MASK), (0, 1), (2, 3), (2, 2)]]
    F += [S.not_(S.gt(a, b)) for a, b in [(0, 1), (2, 3), (2, 2), (4, 4)]]
    F += [S.eq(S.sub(a, b), a - b) for a in range(7) for b in range(7) if b <= a]
    # Multiply, divide, remainder, power.
    F += [S.eq(S.mul(a, b), a * b) for a in range(7) for b in range(7)]
    F += [S.eq(S.div(a, b), a // b) for a in range(13) for b in range(1, 5)]
    F += [S.eq(S.mod(a, b), a % b) for a in range(13) for b in range(1, 5)]
    F += [S.eq(S.pow(2, k), 2 ** k) for k in range(65)]
    F += [S.eq(S.pow(b, k), b ** k) for b in (3, 10) for k in range(7)]
    F += [S.eq(S.mod(S.add(MASK, 1), S.pow(2, 64)), 0),
          S.eq(S.mod(S.add(MASK, 5), S.pow(2, 64)), 4)]
    # Bits.
    vals_a = [0, 3, 5, 6, 10, 12, 15, 255]
    vals_b = [0, 1, 3, 5, 9, 10, 15]
    for name, f in (("and", lambda x, y: x & y), ("or", lambda x, y: x | y),
                    ("xor", lambda x, y: x ^ y)):
        F += [S.eq(App(name, (x, y)), f(x, y)) for x in vals_a for y in vals_b]
        F += [S.eq(App(name, (MASK, 1 << 63)), f(MASK, 1 << 63))]
    F += [S.eq(S.shl(1, k), 1 << k) for k in range(11)]
    F += [S.eq(S.shl(5, 3), 40), S.eq(S.shl(1, 64), 1 << 64), S.eq(S.shl(3, 8), 768)]
    F += [S.eq(S.shr(40, 3), 5), S.eq(S.shr(255, 4), 15), S.eq(S.shr(7, 1), 3),
          S.eq(S.shr(1, 1), 0), S.eq(S.shr(1 << 64, 64), 1)]
    F += [S.eq(S.bits(k), S.list(*[(k >> (7 - i)) & 1 for i in range(8)]))
          for k in (0, 1, 2, 3, 5, 128, 170, 255)]

    # Sequences of bytes and lists.
    seqs = [b"", b"\x05", b"\x05\x06", bytes(range(10)), bytes([255, 0, 255])]
    F += [S.eq(S.len(d), len(d)) for d in seqs]
    F += [S.eq(S.at(d, i), d[i]) for d in seqs[1:] for i in range(len(d))]
    F += [S.eq(S.cat(b"\x01\x02", b"\x03"), b"\x01\x02\x03"), S.eq(S.cat(b"", b"\x07"), b"\x07"),
          S.not_(S.eq(b"\x01\x02", b"\x02\x01"))]
    F += [S.eq(S.part(bytes(range(10)), 2, 3), bytes([2, 3, 4])),
          S.eq(S.part(bytes(range(10)), 0, 0), b""), S.eq(S.part(b"\x07\x08", 1, 1), b"\x08")]
    F += [S.eq(S.list(1, 2), S.list(1, 2)), S.not_(S.eq(S.list(1, 2), S.list(2, 1))),
          S.eq(S.len(S.list()), 0), S.eq(S.len(S.list(9, 8, 7)), 3),
          S.eq(S.at(S.list(9, 8, 7), 0), 9), S.eq(S.at(S.list(9, 8, 7), 2), 7),
          S.eq(S.cat(S.list(1), S.list(2, 3)), S.list(1, 2, 3)),
          S.eq(S.at(S.list(S.list(4, 5), 6), 0), S.list(4, 5))]
    # The largest item, the smallest item, the items in order.
    groups = [(3, 9, 4), (5,), (2, 2, 1), (0, MASK, 7), (10, 20, 30)]
    F += [S.eq(S.max(S.list(*g)), max(g)) for g in groups]
    F += [S.eq(S.min(S.list(*g)), min(g)) for g in groups]
    F += [S.eq(S.max(b"\x03\x09\x04"), 9), S.eq(S.min(b"\x03\x09\x04"), 3)]
    F += [S.eq(S.sort(S.list(*g)), S.list(*sorted(g))) for g in groups + [()]]
    F += [S.eq(S.sort(b"\x03\x01\x02"), b"\x01\x02\x03"), S.eq(S.sort(b""), b"")]
    F += [S.eq(S.at(S.sort(S.list(3, 9, 4)), 0), S.min(S.list(3, 9, 4))),
          S.eq(S.at(S.sort(S.list(3, 9, 4)), 2), S.max(S.list(3, 9, 4)))]
    # All and none: each item of a list of facts is true, or no item is true.
    yes, no = S.lt(0, 1), S.eq(2, 3)
    F += [S.eq(S.all(S.list(yes, S.eq(2, 2))), yes), S.not_(S.all(S.list(yes, no))),
          S.not_(S.all(S.list(no))), S.eq(S.all(S.list()), yes),
          S.eq(S.none(S.list(no, S.lt(1, 0))), yes), S.not_(S.none(S.list(no, yes))),
          S.not_(S.none(S.list(yes))), S.eq(S.none(S.list()), yes),
          S.eq(S.none(S.list(no, S.lt(1, 0))), S.all(S.list(S.not_(no), S.not_(S.lt(1, 0)))))]

    # The encoding of protobuf.
    nums = list(range(11)) + [127, 128, 129, 255, 256, 300, 16383, 16384] + big
    F += [S.eq(S.varint(n), varint(n)) for n in nums]
    F += [S.eq(S.fixed32(n), n.to_bytes(4, "little")) for n in (0, 1, 256, 1 << 31, (1 << 32) - 1)]
    F += [S.eq(S.fixed64(n), n.to_bytes(8, "little")) for n in (0, 1, 256, 1 << 63, MASK)]
    F += [S.eq(S.tag(f, t), f * 8 + t) for f in range(1, 6) for t in (0, 1, 2, 5)]
    F += [S.eq(S.varint(S.tag(f, t)), varint(f * 8 + t)) for f, t in [(1, 0), (1, 2), (2, 2),
                                                                         (3, 0), (4, 2), (16, 0)]]
    examples = [
        b"\x08\x05",
        b"\x08\x96\x01",
        b"\x08\x01\x10\x02\x18\x03",
        b"\x12\x02\x08\x01",
        b"\x22\x03\x07\x08\x09",
        b"\x09" + (300).to_bytes(8, "little"),
        b"\x15" + (300).to_bytes(4, "little"),
        b"\x80\x01\x2a",
    ]
    F += [S.eq(S.decode(d), S.list(*_decode(d))) for d in examples]
    F += [S.eq(S.part(b"\x12\x02\x08\x01", 2, 2), b"\x08\x01"),
          S.eq(S.decode(S.part(b"\x12\x02\x08\x01", 2, 2)), S.list(1, 0, 1))]
    # The encoding of the facts of this stone, from the two first facts.
    first = encode_fact(S.eq(0, 0)) + encode_fact(S.eq(1, 1))
    inner = encode(S.eq(0, 0))
    F += [S.eq(S.decode(first), S.list(*_decode(first))),
          S.eq(S.decode(inner), S.list(*_decode(inner))),
          S.eq(S.decode(encode(0)), S.list(3, 0, 0)),
          S.eq(S.decode(encode(7)), S.list(3, 0, 7)),
          S.eq(S.decode(encode(b"\x07\x08")), S.list(4, 2, 2, 2))]

    # The machine: one step of each instruction.
    D = b"\x0a\x14\x1e"
    a, b = 6, 4
    for op in ("add", "sub", "mul", "div", "mod", "and", "or", "xor", "shl", "shr", "eq", "lt"):
        code = (App(op, ()), App("halt", ()))
        for x, y in [(a, b), (b, a), (3, 3), (MASK, 1), (0, 1), (1, 64), (7, 0)]:
            F.append(_step_fact(code, b"", State(0, (x, y), (), (), ())))
    one = lambda op, *arg: (App(op, arg), App("halt", ()))
    F += [_step_fact(one("push", k), b"", State(0, st, (), (), ())) for k, st in
          [(7, ()), (0, (5,)), (MASK, (1, 2))]]
    F += [_step_fact(one("pop"), b"", State(0, st, (), (), ())) for st in [(5,), (1, 2)]]
    F += [_step_fact(one("dup", k), b"", State(0, (1, 2, 3), (), (), ())) for k in (0, 1, 2)]
    F += [_step_fact(one("swap", k), b"", State(0, (1, 2, 3), (), (), ())) for k in (0, 1)]
    F += [_step_fact(one("len"), d, State(0, (), (), (), ())) for d in (b"", D)]
    F += [_step_fact(one("at"), D, State(0, (i,), (), (), ())) for i in range(5)]
    code = (App("jump", (2,)), App("halt", ()), App("push", (9,)), App("halt", ()))
    F += [_step_fact(code, b"", State(0, (), (), (), ()))]
    code = (App("jumpz", (2,)), App("halt", ()), App("halt", ()))
    F += [_step_fact(code, b"", State(0, (v,), (), (), ())) for v in (0, 1, 5)]
    F += [_step_fact(one("load"), b"", State(0, (i,), (), (7, 8), ())) for i in (0, 1, 2, 5)]
    F += [_step_fact(one("store"), b"", State(0, st, (), mem, ())) for st, mem in
          [((0, 9), (7, 8)), ((1, 9), (7, 8)), ((3, 9), (7, 8)), ((0, 4), ())]]
    F += [_step_fact(one("out"), b"", State(0, (5,), (), (), out)) for out in [(), (1, 2)]]
    code = (App("call", (3,)), App("halt", ()), App("halt", ()), App("ret", ()))
    F += [_step_fact(code, b"", State(0, (), (), (), ())),
          _step_fact(code, b"", State(3, (), (1,), (), ()))]
    F += [_step_fact(one("halt"), b"", State(0, (1,), (), (2,), (3,)))]
    F += [_step_fact(one("push", 1), b"", State(1, (1,), (), (), ()))]

    # The machine: runs.
    add_out = Asm()
    add_out("push", 3)("push", 4)("add")("out")("halt")
    count = Asm()
    count("push", 3)
    count.label("loop")
    count("dup", 0)("out")("push", 1)("sub")("dup", 0)("jumpz", "end")("jump", "loop")
    count.label("end")
    count("halt")
    echo = Asm()
    echo("push", 0)("push", 0)("store")
    echo.label("loop")
    echo("push", 0)("load")("len")("lt")("jumpz", "end")
    echo("push", 0)("load")("at")("out")
    echo("push", 0)("push", 0)("load")("push", 1)("add")("store")
    echo("jump", "loop")
    echo.label("end")
    echo("halt")
    for asm, inputs in ((add_out, [b""]), (count, [b""]), (echo, [b"", b"\x05", D])):
        code = asm.build()
        for d in inputs:
            F.append(S.eq(S.trace(program(code), d), S.list(*[state(s) for s in trace(code, d)])))
            F.append(S.eq(S.run(program(code), d), S.list(*run(code, d))))

    # Symbols that a program defines.
    pb = protobuf_program()
    F.append(S.means(S.decode(), program(pb)))
    for d in examples[:4] + [first]:
        F.append(S.eq(S.run(program(pb), d), S.decode(d)))
    texts = ["", "a", "A", "z", "~", "0123456789", "key=value", "é", "€",
             "\U0001F600", "aé€\U0001F600"]
    F += [S.eq(S.utf8(bytes([c])), S.list(c)) for c in range(32, 127)]
    F += [S.eq(S.utf8(t.encode()), S.list(*[ord(c) for c in t])) for t in texts]
    u8 = utf8_program()
    F.append(S.means(S.utf8(), program(u8)))
    F += [S.eq(S.run(program(u8), t.encode()), S.utf8(t.encode())) for t in texts[1:6]]
    F += [S.eq(S.hex(bytes([k])), ("%02x" % k).encode()) for k in range(256)]
    F += [S.eq(S.hex(b"\x01\xab\xff"), b"01abff"), S.eq(S.hex(b""), b"")]
    F.append(S.means(S.hash(), program(blake2b_program())))
    for d in (b"", b"\x00", b"abc", bytes(range(200))):
        digest = _hash(d)
        F.append(S.eq(S.hash(d), S.list(*digest)))
        F.append(S.eq(S.hex(bytes(digest)), bytes(digest).hex().encode()))
    for d in (b"", b"abc"):
        F.append(S.eq(S.id(d), _id(d)))
        F.append(S.eq(S.id(d), S.cat(S.hex(bytes(_hash(b""))), b":", S.hex(bytes(_hash(d))))))

    # The form of a formal.
    for d in (b"a=1", b"a=1\nb=2", b"class=resource\nname=memory\nunit=byte", b"k=x=y"):
        F.append(S.eq(S.formal(d), S.list(*[S.list(k, v) for k, v in _formal(d)])))

    # The second: the number of periods of the radiation of caesium 133 in a second. The
    # stone gives only the number. It cannot teach what an atom or a hyperfine level is.
    F.append(S.means(S.second(), 9_192_631_770))

    # Words. A word has the meaning of a symbol, a number or a value that the stone
    # teaches. Only the words with a meaning in mathematics or in the machine are here.
    words = [
        (b"zero", 0), (b"one", 1), (b"two", 2), (b"three", 3), (b"four", 4), (b"five", 5),
        (b"six", 6), (b"seven", 7), (b"eight", 8), (b"nine", 9), (b"ten", 10),
        (b"equal", S.eq()), (b"not", S.not_()), (b"add", S.add()), (b"subtract", S.sub()),
        (b"multiply", S.mul()), (b"divide", S.div()), (b"less", S.lt()),
        (b"length", S.len()), (b"list", S.list()), (b"program", S.program()),
        (b"instruction", S.list(*[App(op, ()) for op, _ in SYMBOLS
                                  if op in BINARY or op in (
                                      "halt", "push", "pop", "dup", "swap", "jump", "jumpz",
                                      "load", "store", "out", "call", "ret", "len", "at")])),
        (b"stop", S.halt()), (b"memory", S.list(S.load(), S.store())), (b"output", S.out()),
        (b"input", S.list(S.len(), S.at())), (b"step", S.step()), (b"hash", S.hash()),
        (b"digest", S.hash()), (b"id", S.id()), (b"text", S.utf8()), (b"formal", S.formal()),
        (b"key", S.at(S.at(S.formal(b"k=v"), 0), 0)),
        (b"value", S.at(S.at(S.formal(b"k=v"), 0), 1)),
        (b"bit", S.list(0, 1)), (b"byte", S.list(*range(256))), (b"stone", S.stone()),
        (b"second", S.second()),
    ]
    # The words of the formals of contract/descriptors/ (not the documents) that numbers,
    # bits, sequences or the machine define. contract/TODO.md lists the other words.
    L = S.list(9, 8, 7)
    numbers = S.list(*range(11))
    words += [
        (b"greater", S.gt()), (b"large", S.gt()), (b"high", S.gt()), (b"more", S.gt()),
        (b"small", S.lt()), (b"low", S.lt()), (b"few", S.lt()),
        (b"maximum", S.max()), (b"max", S.max()), (b"most", S.max()),
        (b"minimum", S.min()), (b"least", S.min()),
        (b"same", S.eq()), (b"identical", S.eq()),
        (b"different", S.not_(S.eq())), (b"differ", S.not_(S.eq())),
        (b"sum", S.add()), (b"total", S.add()), (b"plus", S.add()),
        (b"difference", S.sub()), (b"minus", S.sub()),
        (b"product", S.mul()), (b"multiplier", S.mul()),
        (b"division", S.div()), (b"floor", S.div()), (b"per", S.div()),
        (b"ceil", S.div(S.add(7, S.sub(2, 1)), 2)),
        (b"remainder", S.mod()), (b"multiple", S.eq(S.mod(12, 4), 0)),
        (b"power", S.pow()), (b"exponent", S.pow()),
        (b"first", S.at(L, 0)), (b"leading", S.at(L, 0)), (b"third", S.at(L, 2)),
        (b"next", S.at(L, S.add(0, 1))),
        (b"last", S.at(L, S.sub(S.len(L), 1))), (b"trailing", S.at(L, S.sub(S.len(L), 1))),
        (b"all", S.all()), (b"each", S.all()), (b"every", S.all()), (b"both", S.all()),
        (b"none", S.none()), (b"no", S.none()), (b"nothing", S.none()),
        (b"any", S.not_(S.none())),
        (b"and", S.and_()), (b"or", S.or_()),
        (b"true", S.eq(0, 0)), (b"false", S.eq(0, 1)),
        (b"boolean", S.list(S.eq(0, 0), S.eq(0, 1))),
        (b"number", numbers), (b"integer", numbers), (b"unsigned", numbers),
        (b"positive", S.list(*range(1, 11))),
        (b"digit", S.list(*range(10))), (b"decimal", 10),
        (b"hexadecimal", S.hex()), (b"hex", S.hex()),
        (b"lowercase", S.utf8(b"abcdefghijklmnopqrstuvwxyz")),
        (b"letter", S.utf8(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")),
        (b"ascii", S.list(*range(128))),
        (b"character", S.utf8()), (b"string", S.utf8()),
        (b"comma", S.utf8(b",")), (b"newline", S.utf8(b"\n")), (b"underscore", S.utf8(b"_")),
        (b"line", S.at(S.formal(b"a=1\nb=2"), 0)),
        (b"sequence", S.list(b"", b"\x05", b"\x05\x06")), (b"array", S.list()),
        (b"vector", S.list()), (b"pair", S.list(1, 2)), (b"empty", S.list(b"", S.list())),
        (b"concat", S.cat()), (b"part", S.part()),
        (b"item", S.at()), (b"entry", S.at()), (b"index", S.at()), (b"position", S.at()),
        (b"offset", S.at()),
        (b"count", S.len()), (b"size", S.len()),
        (b"sort", S.sort()), (b"order", S.sort()), (b"ascending", S.sort()),
        (b"machine", S.step()), (b"state", S.state()),
        (b"stack", S.list(S.push(), S.pop())), (b"push", S.push()), (b"swap", S.swap()),
        (b"load", S.load()), (b"store", S.store()),
        (b"run", S.run()), (b"execute", S.run()), (b"execution", S.run()),
        (b"compare", S.list(S.eq(), S.lt(), S.gt())), (b"exact", S.eq()), (b"exactly", S.eq()),
        (b"calculate", S.run()), (b"compute", S.run()),
        (b"encode", S.list(S.varint(), S.fixed32(), S.fixed64())),
        (b"encoding", S.list(S.varint(), S.fixed32(), S.fixed64())),
        (b"overflow", S.mod(S.add(MASK, 1), S.pow(2, 64))),
        (b"varint", S.varint()), (b"message", S.decode()),
        (b"field", S.at(S.decode(b"\x08\x05"), 0)), (b"identifier", S.id()),
        (b"millisecond", S.div(S.second(), 1000)), (b"minute", S.mul(60, S.second())),
        (b"hour", S.mul(3600, S.second())), (b"day", S.mul(86400, S.second())),
        # The keys that a formal and a lexicon reserve (the first key of a line), and the
        # words of a rule: "each is true" (must) and "some can be true" (can).
        (b"name", S.at(S.at(S.formal(b"name=v"), 0), 0)),
        (b"class", S.at(S.at(S.formal(b"class=v"), 0), 0)),
        (b"must", S.all()), (b"can", S.not_(S.none())),
    ]
    F += [S.means(w, m) for w, m in words]
    F += [S.eq(S.len(S.bits(255)), 8), S.eq(S.pow(2, 8), 256)]
    # Which bytes are the stone: its first bytes and its length. A reader that finds the
    # stone inside other bytes (a service with the stone in its bibliography) gets from
    # these facts the start and the end of the stone.
    F.append(S.eq(S.part(S.stone(), 0, 8), bytes((1 << k) - 1 for k in range(1, 9))))
    F.append(S.eq(S.part(S.stone(), 8, 256), bytes(range(256))))
    # The key of the schema that names this stone.
    base = S.means(b"base", S.id(S.stone()))
    # The length is in a fact of the stone, so it changes the length: find the length n
    # that the stone has with the fact eq(len(stone()), n).
    rest = len(raw_part()) + sum(len(encode_fact(f)) for f in F + [base])
    n = rest
    while rest + len(encode_fact(S.eq(S.len(S.stone()), n))) != n:
        n = rest + len(encode_fact(S.eq(S.len(S.stone()), n)))
    F.append(S.eq(S.len(S.stone()), n))
    F.append(base)
    return F


def build() -> bytes:
    return raw_part() + b"".join(encode_fact(f) for f in facts())


# ---------------------------------------------------------------------------
# The file

def prose(formal: bytes) -> str:
    table = "\n".join(f"- {i + 1} `{name}`: {text}." for i, (name, text) in enumerate(SYMBOLS))
    return f"""\
The stone: the document that teaches a reader with no other knowledge to read the bytes
of a service (REASON 2.10 of the contract). The schema of a message names it with the
key base. The stone uses no natural language. It teaches by examples and by parallel
texts, as the Rosetta Stone did. A person does not need it: this prose gives the same
information. The formal is the reference, and the programs of the stone are the
reference for the reader that has no other text.

The bytes of the stone ({len(formal)} bytes) have two parts.

Part 1 is raw bytes, with no frame: the bytes 1, 3, 7, 15, 31, 63, 127 and 255 (a
staircase of bits, so that a reader finds the byte of 8 bits and the order of its bits),
the bytes 0 to 255 in their order, the varint encoding of the numbers 0 to 300, the
varint encoding of 2^k for k from 0 to 63, and the varint encoding of 2^64 - 1.

Part 2 is a message of protobuf with one field: field 1, repeated, a fact. Each fact is
a Term. A Term has one of these forms:

- a number: field 3, a varint;
- a sequence of bytes: field 4;
- a symbol: field 1, a varint (the number of the symbol), with its arguments: field 2,
  repeated, each argument a Term, in their order.

Each fact is true. A fact is eq(x, y), not(x), lt(x, y) or means(x, y). A symbol with no
arguments names the symbol itself, for example in means(hash(), program(...)) or as an
instruction in a program. The numbers have no limit. Only the machine computes modulo
2^64.

The symbols, by their numbers:

{table}

The machine. A value is a number from 0 to 2^64 - 1. A state has a position in the
program, a stack, a list of return positions (the calls), a memory (a list of values, from
address 0) and an output (a list of values). The first state has position 0 and empty
lists. The top of the stack is the last item of its list. add, sub and mul give the
result modulo 2^64. div and mod give 0 if b is 0. shl and shr use b modulo 64. eq and
lt give 1 if true and 0 if false. For these instructions, b is the top of the stack and
a is the item under it. len gives the length of the input. at removes i and gives the
byte i of the input, or 0 if i is not less than the length. load gives 0 for an address
that the memory does not have. store removes the value (the top) and then the address,
and adds 0 values to the memory until it has the address. A position that is not in the
program has the effect of halt. The run stops at halt, and its result is the output.

Three symbols get their meaning from a program of the machine, in a fact means(symbol(),
program(...)): decode (the top level of a message of protobuf: for each field the field
number, the wire type and the value, or for wire type 2 the position and the length of
the bytes), utf8 (the numbers of the characters of a text) and hash (BLAKE2b with a
digest of 32 bytes, with no key, RFC 7693). The type of an id is the hexadecimal text of
the hash of the empty input (REASON 6.3). The symbol stone has the value of the bytes of
the formal. Three facts before the last fact give which bytes these are: its first 8
bytes are the staircase, its bytes 8 to 263 are the bytes 0 to 255, and its length is
{len(formal)} bytes. A reader that finds the stone inside other bytes (for example in the
bibliography of a service) gets the start and the end of the stone from them. The last
fact gives the meaning of the key base: the id of the stone. A reader that completes the
stone calculates the id of the stone, and finds it in the formal of the schema of the
message.

The second. The fact means(second(), 9192631770) gives the second, the unit of time of
the formals: the time of 9 192 631 770 periods of the radiation of the transition between
the two hyperfine levels of the ground state of the caesium 133 atom. The stone gives
only the number of periods. It cannot teach what an atom or a hyperfine level is.

The words. A fact means(word, x) gives a meaning to a word, in its base form. The
stone gives a meaning to a word only if numbers, bits, sequences or the machine can
define it: the numbers from zero to ten, and the words of the formals of the contract
with a meaning in mathematics or in the machine. The meaning is a symbol, a value, or an
example (for example first: at(list(9, 8, 7), 0)). The stone does not teach the other
words of ASD-STE100, or a natural language. contract/TODO.md lists the words of the
formals that the stone cannot teach.

License notice: the stone has no license."""


def file_bytes() -> bytes:
    formal = build()
    return b"tags: stone\n\n" + prose(formal).encode() + b"\n\n=== formal\n" + formal + b"\n"


def main() -> None:
    data = file_bytes()
    with open(PATH, "wb") as f:
        f.write(data)
    d = df.read(PATH)
    print(f"{os.path.relpath(PATH)}: {len(d.formal)} bytes, id {df.formal_id(d.formal)}")


if __name__ == "__main__":
    main()
