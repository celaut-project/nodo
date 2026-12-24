# descriptor-browser

`descriptor-browser` is a Rust library (`descriptor_browser`) and a terminal program of the
same name. The library reads the descriptor files of `contract/descriptors/` and the
comments of `contract/celaut.proto`. The program browses the descriptor files. Both need
no node, no config and no database.

The data model is a copy of the TUI: `src/commands/tui/src/contract_model.rs`. The crate
does not use nodo code, the TUI crate or Python. It is in the workspace of `contract/scripts/utils/`, for the folder `target/` only.

```sh
cd contract/scripts/utils/descriptor-browser
cargo build --release      # target/release/descriptor-browser
cargo test
cargo clippy --all-targets
```

## The program

```sh
descriptor-browser [PATH]      # PATH: the contract folder
descriptor-browser --help
```

`PATH` is the `contract/` folder (a `descriptors/` folder is also accepted). Without
`PATH`, the program uses `NODO_CONTRACT_DIR`, then looks for `contract/descriptors/INDEX.md`
upward from the program and from the working folder. It needs a terminal. It never writes
a file.

The screen has a tree of folders and files on the left (with the class of each folder) and
a detail pane on the right. One line of key help is at the bottom.

The detail pane shows, for a descriptor: the path, the id, the class, the tags, the prose,
the references (the ids named in the formal, each with the file that has it) and the formal
with line numbers. The heading of the formal also counts its parts: on the wire the formal is a
list of text parts and references (`Descriptor.Part`), and the program rebuilds the text from them. For a document it shows the size, the first 2048 bytes as text (or a
hex dump if the bytes are not text) and the id of the stone at its end. For a folder it shows
the `REASON.md` of the folder.

### Keys

| Key | Action |
| --- | --- |
| Up, Down, `k`, `j` | In the list: move. In the detail pane: while the selected reference is on the screen, move the selection to the previous or the next reference; at the first or the last reference, or when the selection is off the screen, scroll the page by one line (so the page moves when the selection has no more to do). In the bibliography: select a file. |
| PageUp, PageDown, Home, End | Move by a page, or to the first or last row. |
| Tab | Change the pane that has the keys. |
| Enter, Right | In the list: open or close a folder, or go to the detail pane. In the detail pane: follow the selected reference. |
| Left | Close a folder, or go to the parent folder. In the detail pane: go to the list. |
| `n`, `N` | Select the next or the previous reference. |
| `f` | Follow the selected reference. The program selects the file and clears a filter that hides it. |
| Backspace | Go back to the file before the last follow. |
| `b` | Show or hide the bibliography: all files that the selected file names, directly or not, in post-order (a file comes after each file that it names). `n`, `N` and `f` work on it. |
| `/` | Filter. Words are separated by spaces and all must match, in the path, id, tags, prose or text of the formal. Enter keeps the filter. Esc clears it. |
| `e` | Show or hide the files that do not follow the format. |
| `r` | Read the folder again. |
| Esc | Leave the bibliography or errors view, then the detail pane, then clear the filter. |
| `q`, Ctrl-C | Quit. |

### Mouse

| Action | Result |
| --- | --- |
| Click on a reference (or on a file of the bibliography) in the detail pane | Select it, and give the keys to the detail pane. Press Enter (or `f`) to follow it. `n` and `N` still move the selection. |
| Wheel over the detail pane | Scroll the detail pane by 3 lines. |

When the detail pane has the keys, it takes 90% of the width (the tree takes 10%), so that a
formal is easier to read. When the list has the keys, the tree takes 40% and the detail 60%.

A document has no formal of descriptors. Its references and its bibliography come from the
id of the stone at its end only (rule 3.13).

## Copied from the TUI, and not

The program does not use nodo code or the TUI crate. Each copied item has a comment in the
source that says where it comes from.

| File | Origin |
| --- | --- |
| `src/lib.rs` | `contract_model.rs`: the loader, the id, the references, the bibliography, `ProtoDoc` (copied, without the node part). |
| `src/theme.rs` | The `dark` theme of `theme.rs`, and `section_block`, `selected_style` and `truncate` (with `cell_width`) of `ui.rs` and `docs.rs`. The theme is a constant. |
| `src/app.rs`, `src/view.rs` | New code. They follow the layout and the state shape of the OFFER page (`offer.rs`): a tree, a detail pane, a focus, a history for back. They do not copy its code, because it is tied to `App` and to `nodo offer --json`. |

Not copied: the ANNOUNCEMENT and ACCEPTED tabs, the use of the files in the code of the
node, the search popup, the mouse in the list, the Messages tab (`ProtoDoc` is in the library, but the
program does not show it) and the warning about `celaut.proto`.

Versions of `ratatui` (0.26), `crossterm` (0.27) and `unicode-width` (0.1) are the same as
in the TUI crate.

## Tests

The tests of the screen use a tiny temporary folder and the ratatui `TestBackend`. They draw
the list, a descriptor, a text document, a binary document, the bibliography, the filter, a
folder, the errors, an empty folder and very small terminals. Other tests check the keys
(filter, follow, back, bibliography, folders, reload) and that the program changes no
file. One test draws every third file of the real `contract/descriptors`. No test starts a
real terminal: the raw mode and the event loop in `src/main.rs` have no automatic test.

## What it has

| Item | Use |
| --- | --- |
| `locate_contract_dir`, `discover_contract_dir` | Find the `contract/` folder (`NODO_CONTRACT_DIR`, or an explicit path, or upward from the binary and the working folder). |
| `parse_descriptor` | Split the bytes of a descriptor file into tags, prose and formal. |
| `formal_id`, `hash_type` | The id `<type>:<digest>` of a formal (BLAKE2b-256). |
| `references` | The ids named in a formal. |
| `formal_parts`, `authoring_text` | The parts of a formal (text, or id that the wire holds as a reference), and the text that the parts make. |
| `is_document` | True for a file in `documents/`. |
| `folder_class` | The class that the `REASON.md` of a folder gives. |
| `Descriptors::load` | Read all files. Then `find`, `by_rel` and `bibliography` (the closure of references, in post-order, with the documents). |
| `ProtoDoc::embedded` | The messages, fields and enums of `celaut.proto`, with their comments. |

## What it does not have

* `nodo offer --json` and the join of files with the use in the code (`Offer`, `State`,
  `ContractModel`). They need a node.
* The warning that `celaut.proto` on disk differs from the compiled one.
* The screen of the library is the program above. The TUI page `OFFER` is not copied.

## ProtoDoc

`build.rs` compiles `../../../celaut.proto` with a vendored `protoc` and keeps the source
info. The library embeds the result. A change to `celaut.proto` needs a new build.

## Tests

The tests use `contract/descriptors` through `CARGO_MANIFEST_DIR/../../..`. One test checks that
the id of each file equals its id in `descriptors/INDEX.md`. One test checks that each id
named by a descriptor that is not a document has a file. The Python parity test of the
bibliography is not copied.
