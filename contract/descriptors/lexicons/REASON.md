# Lexicons

A lexicon gives the words of a language to a reader that knows only the stone. The stone
teaches a small list of words. The formals use more words (for example "the", "of", "is").
A lexicon has one entry for each of these words. A formal that has the lexicon in its
bibliography can use them (rule 3.11 of `../REASON.md`).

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
- One line `word=text` for each word that the lexicon teaches. The key is the word: one
  string of lowercase letters. The value is not empty. The class descriptor gives the
  form in its line `place`, because the keys of a lexicon are not a fixed list, and
  `line.<key>` lines cannot name them.

The value is not a sentence about the word. It must let a reader that does not know the
word see what it does in a text. Give parallel texts, or a set of examples, that make the
logic of the word clear: the word in use, and the same text with an equal meaning that
uses only words that the reader knows. Use only the words of the stone, the words of this
lexicon, and the words of the lexicons that it names (`probe-check` reads the whole
bibliography, and a word that no entry teaches is an alert).

## Two lexicons

- `technical-english-core`: the general words of English that the formals use.
- `celaut-core`: the words and the names of the domain of Celaut (`node`, `instance`,
  `document`, the names of `celaut.proto`, ...). It names `technical-english-core` in its
  line `refs`, so a formal that has `celaut-core` in its bibliography gets both. Each entry
  gives the word in use, and the id of its concept (`../concepts/`) when there is one. A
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
- Each line `word=text` of a lexicon teaches `word`, if the key is one word and the value
  is not empty. The keys `class`, `name` and `refs` teach nothing.
- A formal knows the words of each lexicon in its bibliography, and the lexicon knows its
  own words. A line `key=value` of a formal of another class teaches nothing, and the
  bytes of a document teach nothing.

## Order

Add a word in the order of how many times the formals use it, the most used first (the
count is in `probe-check --json`). A change to a lexicon changes its id, and so the id of
each formal that names it: keep the lexicon stable (rule 1.4 of `../REASON.md`).
