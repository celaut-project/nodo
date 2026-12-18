# Lexicons

A lexicon gives the words and the names of a domain to a reader that knows only the
stone. The stone teaches a small list of words. The formals use more words (for example
"the", "of", "is") and names (for example `ReputationOpinion`, `AT_HWCAP`). A lexicon
has one entry for each of these words and names. A formal that has the lexicon in its
bibliography can use them (rule 3.11 of `../REASON.md`).

A name is defined only by a key of a lexicon. A document gives the exact source of a thing
(a specification, a manual, an ABI). It defines no name. The names that its text uses
are keys of a lexicon. The public name in a line `refs` is the one other token that a
formal can use (rule 3.13 of `../REASON.md`). It is a label for one id. It defines
nothing.

Class: `lexicon`.

## Places

None in `celaut.proto`. A lexicon is only in the formal of another descriptor, by its id.
The formals of a class name it with the line `refs` of the class descriptor, so each
formal of the class has it in its bibliography.

## Value

None.

## The formal must give

- `class`: the id of `../classes/lexicon.descriptor` (rule 3.3 of `../REASON.md`).
- `name`: the name of the lexicon. The file name is `<name>.descriptor`.
- One line `key=text` for each word or name that the lexicon teaches. The key is a word
  (one string of lowercase letters) or a name (CamelCase, UPPER, with `_` or `.`). The
  value is not empty. The value of a name is a text only. It has no id of a concept.
  The class descriptor gives the form in its line `place`. The keys of a lexicon are
  not a fixed list, and `line.<key>` lines cannot name them.

The value is not a sentence about the word. It must let a reader that does not know the
word see what it does in a text. Give parallel texts, or a set of examples, that make the
logic of the word clear: the word in use, and the same text with an equal meaning that
uses only words that the reader knows. Use only the words of the stone, the words of this
lexicon, and the words of the lexicons that it names (`probe-check` reads the whole
bibliography, and a word that no entry teaches is an alert).

## The lexicons

- `technical-english-core`: the general words of English that the formals use.
- `celaut-core`: the words and the names of the domain of Celaut (`node`, `instance`,
  `document`, the names of `celaut.proto` and of the contract, ...). It names
  `technical-english-core` and `protobuf-encoding` in its line `refs`. Each entry gives the word in use, and the
  id of its concept (`../concepts/`) when there is one. A name has a text only. A text
  uses only the words of the stone, of `technical-english-core`, and of the entries
  before it.
- The lexicons of a domain: `arithmetic`, `bitcoin-core`, `cpu-architecture`, `cryptography`,
  `ergo-sigma`, `ledger-terms`, `linux-abi`, `protobuf-encoding`, `rpc-serialization`, `text-notation` and
  `web-formats`.
  Each one has the names that the specifications of its domain define (an RFC, a
  manual, an ABI). The document of the specification gives the exact source. The
  lexicon defines the names. Each entry is a name with a text only, with no id of a
  concept. Each lexicon names `technical-english-core` in its line `refs`, and the
  other lexicons that its texts need. `protobuf-encoding` has the names of the encoding
  of protobuf (`protobuf`, `proto`, `oneof` and the types of the numbers of a field). It
  names only `technical-english-core`, so it does not depend on the domain of Celaut.
  `arithmetic` has the words of numbers (the prime, the remainder, the parity, the inverse, the
  square, the operations on bits). It names `technical-english-core` and `text-notation`.
  `ledger-terms` has the words that any ledger shares (the header of a block, the tip of a
  chain, the proof of work, the script and the box of an output, the mempool). It names
  `celaut-core`, which teaches `ledger`, `block`, `chain` and `transaction`. `rpc-serialization` has RPC and the
  codes of the status, and it names `protobuf-encoding`. The class descriptor `schema` and
  `protocols/address/grpc` name `protobuf-encoding` too.
- A concept cannot use a word of `celaut-core`: the lexicon names the concept, so a concept
  that named the lexicon would make a loop. The class descriptor `concept` names only
  `technical-english-core`.
- The line `refs` of a lexicon names the lexicons that it uses (`line.refs` of the class
  descriptor `lexicon`).

## How `probe-check` reads a lexicon

- A descriptor is a lexicon when its line `class` names the class descriptor of the
  lexicon (`probe-check --lexicon <id>`, default `classes/lexicon.descriptor`).
- Each line `key=text` of a lexicon teaches `key`, if the key is one word or one name and
  the value is not empty. The keys `class`, `name` and `refs` teach nothing. A key that is
  a name is not an alert in its own lexicon.
- A formal knows the words and the names of each lexicon in its bibliography. The
  class descriptor is in the bibliography. The lexicon knows its own words and names.
- A line `key=value` of a formal of another class teaches nothing. The bytes of a
  document teach nothing.

## Who names a lexicon

A formal does not name a lexicon that its class descriptor names. This is true for
words and for names. The formal gets them through the class (`../classes/REASON.md`).
A formal names a lexicon only when the class does not, for example a lexicon of a
domain that only some formals use.

## Order

Add a word or a name in the order of how many times the formals use it. The most used
goes first (the count is in `probe-check --json`). A change to a lexicon changes its
id, and so the id of each formal that names it: keep the lexicon stable (rule 1.4 of
`../REASON.md`).
