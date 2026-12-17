# Lexicons

A lexicon gives the words and the names of a domain to a reader that knows only the
stone. The stone teaches a small list of words. The formals use more words (for example
"the", "of", "is") and names (for example `ReputationOpinion`, `AT_HWCAP`). A lexicon
has one entry for each of these words and names. A formal that has the lexicon in its
bibliography can use them (rule 3.11 of `../REASON.md`).

A name is defined only by a lexicon. A document gives the exact source of a thing (a
specification, a manual, an ABI) and defines no name: the names that its text uses are
keys of a lexicon.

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
  value is not empty. The value of a name is a text only: it has no id of a concept. The class descriptor gives the
  form in its line `place`, because the keys of a lexicon are not a fixed list, and
  `line.<key>` lines cannot name them.

The value is not a sentence about the word. It must let a reader that does not know the
word see what it does in a text. Give parallel texts, or a set of examples, that make the
logic of the word clear: the word in use, and the same text with an equal meaning that
uses only words that the reader knows. Use only the words of the stone, the words of this
lexicon, and the words of the lexicons that it names (`probe-check` reads the whole
bibliography, and a word that no entry teaches is an alert).

## The lexicons

- `technical-english-core`: the general words of English that the formals use.
- `celaut-core`: the words and the names of the domain of Celaut (`node`, `instance`,
  `document`, the names of `celaut.proto` and of the contract, ...).
- The lexicons of a domain: `bitcoin-core`, `cpu-architecture`, `cryptography`,
  `ergo-sigma`, `linux-abi`, `rpc-serialization`, `text-notation` and `web-formats`. Each
  one has the names that the specifications of its domain define (an RFC, a manual, an
  ABI), as keys with a text. The document of the specification gives the exact source,
  and the lexicon defines the names. Each one names `technical-english-core` in its line
  `refs`, and the other lexicons that its texts need. It names `technical-english-core` in its
  line `refs`, so a formal that has `celaut-core` in its bibliography gets both. Each entry
  gives the word in use, and the id of its concept (`../concepts/`) when there is one (a name has a text only). A
  text of `celaut-core` uses only the words of the stone, of `technical-english-core`, and
  of the entries before it.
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
- A formal knows the words and the names of each lexicon in its bibliography (the class
  descriptor included), and the lexicon knows its own words and names. A line `key=value` of a formal of another class teaches nothing, and the
  bytes of a document teach nothing.

## Who names a lexicon

A formal does not name a lexicon that its class descriptor names (words and names): it
gets them through the class (`../classes/REASON.md`). A formal names a lexicon only when
the class does not, for example a lexicon of a domain that only some formals use.

## Order

Add a word or a name in the order of how many times the formals use it, the most used first (the
count is in `probe-check --json`). A change to a lexicon changes its id, and so the id of
each formal that names it: keep the lexicon stable (rule 1.4 of `../REASON.md`).
