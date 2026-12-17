# Tools of the contract

Rust programs for the files of `contract/`. They do not depend on nodo, on Python, or on each
other. Each one builds and runs alone: `cd <crate> && cargo build --release`. From this folder,
`cargo build --release` builds both, and `cargo test` tests both.

| Crate | What it is |
| --- | --- |
| `probe-check/` | Checks the test of the probe (REASON 2.10, rule 3.11 of `../../descriptors/REASON.md`) on a descriptor and on the graph under it. |
| `descriptor-browser/` | A terminal browser for `contract/descriptors`: folders, formals, references, documents, bibliography. |

The Python scripts of the folder above (`stone.py`, `gateway.py`, `schemas.py`) write
files of the contract. Run them from the root of the repository, for example
`python -m contract.scripts.schemas`. These crates only read them.

The tools find a reference in a file by its id (`<type>:<digest>`). The id is a name for the
files of this folder only. On the wire, a `ref` is an index into the bibliography of the
artifact, and that bibliography holds the whole closure, documents included.

## Build

```sh
cd contract/scripts/utils
cargo build --release      # target/release/probe-check and target/release/descriptor-browser
cargo test --release       # the tests of both crates
```

## Commands

Run them from the root of the repository. `U` is the folder of the binaries.

```sh
U=contract/scripts/utils/target/release
```

**`probe-check`** checks the descriptors at a path (a folder, or one file `*.descriptor`) and
the graph under each one. The other files are not read. The stone is
`documents/stone.descriptor` of the folder that has `INDEX.md`:

```sh
$U/probe-check contract/descriptors                              # all the descriptors
$U/probe-check contract/descriptors/classes                      # one folder
$U/probe-check contract/descriptors/concepts/utf-8.descriptor    # one file
$U/probe-check contract/descriptors --json                       # as JSON
$U/probe-check contract/descriptors --lexicon <id>               # the class descriptor of a lexicon (default: classes/lexicon.descriptor)
$U/probe-check --help
```

Exit code: `0` no alert, `1` at least one alert, `2` error.

**`descriptor-browser`** opens a terminal browser. It needs a terminal, and it does not need nodo:

```sh
$U/descriptor-browser contract          # the folder contract/
$U/descriptor-browser                   # NODO_CONTRACT_DIR, or the nearest contract/ above
$U/descriptor-browser --help
```

Keys in the browser: arrows or `j`/`k` to move, Enter to open a folder or follow a reference,
Backspace to go back, `n`/`N` or a click to select a reference (then Enter), `b` for the bibliography, `/` to filter,
`q` to quit. The README of the crate has the full list.

The other way, with `cargo run` and no `U`:

```sh
cargo run --release -p probe-check -- ../../descriptors
cargo run --release -p descriptor-browser -- ../..
```
