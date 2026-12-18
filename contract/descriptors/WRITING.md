# How to write a formal that a reader can build

This file is for an agent or a person that writes or reviews a descriptor. `REASON.md`
gives the rules. This file gives the method, and the faults that the method finds.

`probe-check` is not the test of a formal. It only checks that each word is known. A
formal can pass it and still say nothing. The real test is rule 3.11 of `REASON.md`:

> Can the alien find the meaning of each term in the bibliography, and build a machine
> that does what the formal says?

The alien has the stone, the lexicons and the descriptors that the formal names. It has
no network and no other knowledge. Think of a child of five years: it knows words and
counts, and it does what a step says. It does not know what a name means.

## The method

Do these steps in order. Do not skip a step.

1. **Strip the formal.** Remove the tags, the prose, the line `name` and each label.
   Read what is left. Does it still say what the thing is (rule 3.14)? If it does not,
   the formal is not complete.
2. **Read each line as the alien.** Take each line, one at a time. Ask: what must I do
   or know to use this line? If the answer is "look at an RFC", "know a name" or "guess",
   the line is a label. Replace it with the facts.
3. **Sort each term.** A term is one of these:
   - a word that a lexicon defines (a general word, with no thing behind it);
   - a number with a unit;
   - a thing that the reader must build or know: it needs a descriptor.
4. **Give each thing its own descriptor.** If the child must know a thing before it can
   follow a step, that thing is a concept (`concepts/`), or a document (rule 3.12). The
   formal names it by its id. Do not explain the thing inside the formal that uses it.
   Keep each concept small: one idea. Put the idea that two descriptors share in one
   concept.
5. **Write each step as a fact with numbers.** Say what to take, what to compute and
   what the result is. Use the operations that the stone and the lexicons teach: sum,
   product, remainder, bits, bytes, positions. Give the form of each number (how many
   bytes, which byte first).
6. **Give examples.** Add one example with real numbers, or a value that the reader can
   check (for example the digest of an empty message). An example catches a wrong step.
7. **Test with a reference.** Write a small program that follows your text, step by
   step, and compare its output with a known vector (an RFC, a test file). Fix the text,
   not only the program. Do it before you run `probe-check`.
8. **Run `probe-check` last.** Fix each alert in the way that the alert asks (see
   below). Then run the tests of the folder.
9. **Optional: a blind test.** Give one agent only the closure of the bibliography, with
   no other knowledge. Ask it to build the thing and pass the vectors. A fault that it
   finds is a fault of the text.

## Faults that pass `probe-check`

These faults were in `ed25519` before it was rewritten. Look for them.

| Fault | Example | Fix |
| --- | --- | --- |
| A line that is a label | `variant=pure`, `message=as-given`, `context=none` | Say the fact in the step that uses it ("the message is any sequence of bytes, and nothing changes it"). Remove the line. |
| A name used as a definition | `spec=RFC8032` | A name is not a definition (rule 3.14). Write the steps, or name a document by its id and say which part applies. |
| A name in a lexicon with no document behind it | `RFC8032` is a key of a lexicon, but no document holds the RFC | A lexicon gives a token, not the thing. The thing is a document or a concept. |
| A line that the class does not define | a key with no `line.<key>` | Define the key in the class descriptor. `probe-check` gives `undefined-key`. |
| An unexplained choice | "pure", "version 2", "default" | Say what it means with facts, or remove it. |
| A step that needs an earlier idea | "hash", "point", "modulo a prime" | Give the idea its own descriptor and name it by id. |

## How `probe-check` helps, and where it stops

- `unknown-word` and `unknown-name`: a word or a name that no lexicon defines. Add the
  word to the right lexicon. Do not use a word of another meaning to make the alert go.
- You cannot define a new name inside a formal. A name such as `big0` is unknown. Use
  words and numbers: "function 3 of x". Use a letter only if `text-notation` defines it.
- `undefined-key`: nothing defines the key of the line. Give the class a `line.<key>` that
  says what the value means. Or, if many descriptors of other classes use the idea, add the
  key to a lexicon.
- `probe-check` does not check that the text is true, that the steps are enough, or that
  the examples are right. Step 7 does.

## The lexicons

- A lexicon gives a word or a name, as text only. It never gives a thing that must be
  built. If a thing needs steps, it is a concept.
- A key is in one lexicon only (`tests/test_schema_files.py` checks it). Search before
  you add a word. The word `a` is an article in `technical-english-core`, so it is not a
  letter in `text-notation`.
- A word goes in the lexicon of its domain (`lexicons/REASON.md`). A general word goes in
  `technical-english-core`. A word of numbers goes in `arithmetic`. Check that a lexicon
  does not name another one that names it: that is a loop, and the cascade does not end.
- A concept may name a lexicon in its line `refs`, with only the id.

## Work with the ids

An id is the hash of the formal. A change to a formal changes its id and the ids of each
formal that names it.

- Edit the files, then run `python -m src.utils.descriptor_file --cascade`. It replaces
  the old id of each file that changed since `HEAD` with the new id.
- Run the cascade one time for each state of `HEAD`. If you run it twice with no commit
  between, the ids of the first run are no longer in `HEAD`, and some references stay old.
  Commit the result, run it again, and stop when it changes nothing.
- A new file has no old id. Write it after the files that it names, with their current
  ids, then run the cascade for the files that changed.
- At the end, run `python -m src.utils.descriptor_file` to write `INDEX.md`, and the
  tests of the folder.

## Before you finish

- [ ] Each line of the formal is a fact, not a label.
- [ ] Each thing that a step needs is a descriptor, named by its id.
- [ ] There is an example, or a value that the reader can check.
- [ ] A reference program that follows the text gives the vectors.
- [ ] `probe-check` gives no alert.
- [ ] The prose is short, in ASD-STE100, and it does not define anything.
