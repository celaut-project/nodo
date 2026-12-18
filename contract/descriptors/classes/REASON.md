# Classes

A class descriptor: the descriptor of one class of `../REASON.md`, section 4. The line
`class` of each formal of key=value lines is the id of a class descriptor. The class
descriptor says where a descriptor of its class is valid in `celaut.proto`, and what each
line of a formal of its class means. So the meaning of the keys travels in the
bibliography with the formals that use them, and a reader does not need a `REASON.md`.

Class: `class`.

A class descriptor has no `class=` line, as a document: the class is of the folder.

## Places

None in `celaut.proto`. A class descriptor is only in the line `class` of another
formal, by its id. The comment of `Descriptor` in `celaut.proto` defines the line
`class` and the form of a class descriptor.

## Value

None.

## The formal must give

- `name`: the name of the class, as the tables of section 4 of `../REASON.md` give it.
  The file name is `<name>.descriptor`.
- `place`: the fields of `celaut.proto` that hold a descriptor of the class, with the
  entry that holds it (for example `Quantity.descriptor`). If no field holds one: `none`,
  and what uses a descriptor of the class (for example only another formal, by its id).
- `line.<key>`: one line for each line `<key>` of the class. The value starts with
  `must:` if each formal of the class has the line, or with `can:` if a formal can have
  no such line. Then it says what the value of the line `<key>` means. Give the lines of
  the column "The formal must give" of section 4 of `../REASON.md`, and of the
  `REASON.md` of each folder of the class. Give also the lines that many formals of the
  class have (for example a line whose value is only an id).

The comment of `Descriptor` in `celaut.proto` lets a formal have a line that its class
descriptor does not give. The descriptors of this folder are stricter (rule 3.3 of
`../REASON.md`): a formal has only the lines that its class descriptor gives with
`line.<key>`, and `probe-check` gives the alert `undefined-key` for any other. A class
descriptor can have the line `other_lines=can: <why>` when each formal of the class has
lines of its own (for example each layer of an address, or each concept). Use it for a
reason, never to skip the work. A class that is not finished says so in its line
(`can: for now. ...`), so the debt is easy to find.

A formal of the class `schema` has no
line `name` (rule 3.3 of `../REASON.md`), so its class descriptor has no `line.name`.
Its class descriptor names `protobuf-encoding`, because a schema formal has no line `refs`.
It gives the lines `fields.<full name>` as `line.fields`, one line for each message.

- `refs`: `<id of the stone>`, `technical-english-core`, and `celaut-core`. Name
  `celaut-core` only if the class descriptor needs its words or names. Each id has no
  name. A class descriptor names `technical-english-core` itself. It does not leave it
  to `celaut-core`, which also names it. Each branch of the graph ends at the stone
  (rule 3.12 of `../REASON.md`). `tests/test_descriptor_files.py` checks that the id of
  the stone is in the line.

The `refs` line of a class descriptor has no public names. A name is defined only by a
key of a lexicon. The public name in a line `refs` is the one other token that a formal
can use (rule 3.13 of `../REASON.md`). It is a label for one id. It defines nothing.

A class descriptor names only documents, other class descriptors and lexicons. It never
names a formal of another class that has a line `class`. For example, `opinion-type` names
the class descriptor `concept` in `line.id`. The ids make a graph with no loop: a formal
cannot name a formal that names it. Each formal with a line `class` names its class
descriptor, so it gets the words of the lexicons that its class descriptor names
(`../lexicons/REASON.md`). A formal does not name a lexicon that its class descriptor
names, and the generators (`contract/scripts/schemas.py`, `contract/scripts/gateway.py`)
do not write it. A formal gets the lexicons through its class descriptor. So it gets the words
and the names too. A document defines no name.

Exception: the class descriptor `lexicon` names only the stone. Each lexicon names this
class descriptor in its line `class`, so a lexicon in its line `refs` would make a loop.
Its formal uses only the words of the stone. Also a class descriptor whose formals a lexicon
names (for example `concept`: the entries of `celaut-core` name concepts) cannot name that
lexicon.

The classes `document` and `class` have no class descriptor. Their descriptors have no
line `class`, and the formal that names one of them says what it is.

## The ids

A change to a class descriptor changes its id, and so the id of each formal of the
class. Run `python -m src.utils.descriptor_file --cascade` after the change (rule 1.4
of `../REASON.md`). The code of nodo does not hold the id of a class: it reads the file
`classes/<name>.descriptor` (`class_id` in `src/utils/descriptor_file.py`).
