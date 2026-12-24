# probe-check

`probe-check` checks the test of the probe (`contract/REASON.md` rule 2.10, and rule 3.11 of
`contract/descriptors/REASON.md`) on a descriptor: can the alien read each term of the
formal, from the bytes of the service only?

The crate is independent of nodo. It has no dependency (no other crate):
it has its own BLAKE2b and its own decoder of the stone. It does not use
`contract/scripts/stone.py`. Build and run it alone:

```sh
cd contract/scripts/utils/probe-check
cargo build --release      # target/release/probe-check
cargo test
```

## Use

```sh
probe-check <path> [--dir <folder>] [--stone <id>] [--lexicon <id>] [--json]
```

`<path>` is a folder or one file:

```sh
probe-check contract/descriptors                                  # all the descriptors
probe-check contract/descriptors/classes                          # a folder, with all its sub-folders
probe-check contract/descriptors/concepts/utf-8.descriptor        # one descriptor
```

For a folder, the check starts from each file `*.descriptor` in it, and goes down the graph of
each one. A descriptor that many of them reach is checked one time. The other files of the
folder (`*.md`, `*.txt`, and so on) are not read. A file that is not `*.descriptor` and that
the user names is an error.

| Option | Meaning |
| --- | --- |
| `<path>` | A folder, or one file `*.descriptor`. |
| `--dir <folder>` | The folder of all the descriptors, where the ids are looked for (all files `*.descriptor`, with all sub-folders). The id of a file is the BLAKE2b-256 of its formal, so the bytes always match the id. Default: the nearest folder at or above `<path>` that has a file `INDEX.md` (for `contract/descriptors/classes`, it is `contract/descriptors`); if none has it, `<path>` (a folder) or the folder of the file. |
| `--stone <id>` | A stone. It can repeat. The check stops a branch at a stone, and does not read it as a formal. Default: `documents/stone.descriptor` of `--dir`. |
| `--lexicon <id>` | The id of the class descriptor of a lexicon. It can repeat. Default: `classes/lexicon.descriptor` of `--dir`. If the file is not there, the check gives a warning and no lexicon defines a word. An id that no file has, or an id of a descriptor with a line `class=`, is an error. |
| `--json` | The output as JSON. |

The output names the stones and the lexicon classes that the check used (in JSON:
`vocabulary.stones` and `vocabulary.lexicon_classes`), so that a result can be repeated.

Exit code: `0` no alert, `1` at least one alert, `2` an error (the path, a stone or a lexicon
class is not there, the stone cannot be decoded, a wrong argument).

## What it checks

1. **The vocabulary.** It decodes the bytes of each stone and takes the words
   from the facts `means(word, x)`. The decoder finds the start of the facts in the bytes:
   it takes the first offset from which all the bytes to the end are facts (field 1 of
   protobuf, each one a `Term`). The number of the symbol `means` comes from the fact
   `means(base, id(stone()))`. There is no other source of words in the command line.

   **The lexicons.** The stone is fixed, and it says that `<term>=<definition>` is the form
   of a definition. A descriptor is a *lexicon* when its line `class=` names the class
   descriptor of `--lexicon`. In a lexicon, each line `word=definition` defines the word
   `word`, when the key is one word (letters only) and the value is not empty. The keys
   `class`, `name` and `refs` define no word. A key that is one name (`CMainParams`,
   `PCI_VENDOR_ID`, `starts_seq`, or a chain `a.B2`) defines that name. The value must not
   be empty. The key is not an alert in its own lexicon. A word or a name that a lexicon
   defines is known for the formal that has the lexicon in its bibliography. The
   bibliography is the graph from the formal to the leaves, which are stones. The class is
   included. The word or the name is known for the lexicon itself too. So the definitions
   can use the words of the lexicon. A formal does not name a lexicon that its class
   descriptor names. It gets the lexicon through the class. Nothing else teaches a word.
   A line `key=value` of another formal does not. It gives a value to a key and does not
   define the key. The bytes of a document do not teach a word either.
2. **The terms of the formal.** Each line `key=value` is cut into terms (`src/formal.rs`):
   - an id `<type>:<digest>`: it is a reference to a descriptor;
   - a number: digits, `0x...`, or 16 digits of base 16 or more (a digest). The unit of a
     number is **not** checked;
   - a word (letters only, in lowercase or with a capital first letter): it must be in the
     vocabulary, in its base form (`bits` is `bit`, `ordered` is `order`);
   - a name (`CMainParams`, `PCI_VENDOR_ID`, `x86`, `Quantity.descriptor`): each part must
     be one of these three:
     - a name that a lexicon of the bibliography defines (a key of the lexicon);
     - a word of the vocabulary;
     - the public name in the `refs` line of the formal.

     The public name in a line `refs` is the one other token that a formal can use (rule
     3.13). It is a label for one id. It defines nothing. A document does not define a
     name.

   The key is cut too. The value of the line `name` is not checked: it is a label (rule 3.3).

   The words of a key are not checked when the key is defined (rule 3.3):
   - the whole key is `X`, and the class descriptor that the line `class=` of the formal names
     has the line `line.X` (the referenced descriptor defines the key). The key `unit` is
     covered by `line.unit`; the key `line.unit` of a formal of a class is not;
   - the key is `class`;
   - the formal is a class descriptor (no `class=` line, and all its lines are `name`, `place`,
     `refs` or `line.*`), and the key is `name`, `place`, `refs` or `line.<key>`.

   The other keys are checked word by word. The words of a value are always checked.
3. **The graph.** The check goes from each descriptor of `<path>` to each descriptor that a formal
   names, one visit for each descriptor. A document (a file of the folder `documents/`) ends
   its branch: its bytes are not read as a formal (rule 3.13), but they must hold the id of a
   stone (`document-without-stone`). A stone ends a branch.

## Check of an artifact from the wire

The option `--artifact <file>` checks an artifact as a node sends it. It does not need a
folder of descriptors, and it does not test the probe. It checks the rules of
`Descriptor.Part` in `contract/celaut.proto`:

- Each descriptor is in normal form: no empty text part, no two text parts in a row, and no
  part that has neither text nor reference.
- Each reference is an index in range of the bibliography.
- The graph of the references has no cycle (a depth-first search).

```
probe-check --artifact service.bin
probe-check --artifact signed.bin --type signed --json
probe-check --artifact bibliography.json
```

The file is protobuf bytes, or a JSON file of this shape:
`{"bibliography":[{"parts":[{"text":"..."},{"ref":1}]}]}`. The program reads JSON if the
first byte that is not a space is `{`. For protobuf, `--type` gives the message:
`service` (default, field 8), `signed` (the bibliography of the `Body` in the field 1),
`body` (field 5) or `payment` (field 5). The decoder is small and has no dependency.

The alerts have the same report format. The descriptor is `bibliography[<index>]`.

| Alert | Meaning |
| --- | --- |
| `empty-text` | A text part has no bytes. |
| `text-after-text` | Two text parts are in a row. The writer must merge them. |
| `empty-part` | A part has neither text nor reference. |
| `ref-out-of-range` | A reference is not an index of the bibliography. |
| `cycle` | The references go back to a descriptor on their own path. The message gives the path. |

Exit code: 0 no alert, 1 at least one alert, 2 error (the file cannot be read or decoded).

## Alerts

An alert has the descriptor (id and file), the term, and the first line of the formal with
it. A term that is many times in a formal makes one alert, with its number of times.

| Alert | Meaning |
| --- | --- |
| `unknown-word` | The word is not in the stone, and no lexicon of the bibliography defines it. This is the expected result for a word that the stone cannot teach (`contract/TODO.md`) until a lexicon defines it: it shows the work that is left. |
| `unknown-name` | No lexicon of the bibliography defines the name, and it is not a public name of the `refs` line of the formal. |
| `bad-line` | A line of the formal is not `key=value`. |
| `undefined-key` | The formal has a class, and its key is not defined (rule 3.3). A key is defined if the class descriptor has a line `line.<key>`, or a line `line.<first>` for the first part of a key with points, or if a lexicon of the bibliography has the key as an entry. A key with points is also defined if each part is a word or a name that a lexicon defines. A lexicon is not checked: each of its keys is an entry. |
| `missing-descriptor` | The formal names an id that no file of the folder has. |
| `unknown-hash-type` | The type of the id is not the hash of nodo (BLAKE2b-256). |
| `cycle` | A descriptor is on its own path. The message gives the path. |
| `document-without-stone` | A document reached by the graph has no id of a stone in its bytes. |
| `leaf-not-stone` | A branch ends in a descriptor that is not a document and not a stone: its formal names nothing. |

## Limits of the first version

- The base form of a word is found by removing the endings of a regular grammar
  (`s`, `es`, `ies`, `ed`, `ing`, `er`, `est`, `ly`). Irregular forms are not found.
- A document gives no name. The check does not read the bytes of a document for names; a
  name must be a key of a lexicon.
- A class descriptor (folder `classes/`) holds the line `refs` with the stone (rule 3.13), so
  it ends its branch at the stone.
- The `unknown-word` alerts of the real descriptors are many: the stone teaches only some
  words (`contract/TODO.md`, task 3).
