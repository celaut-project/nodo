# Documents

A document that a formal needs: a specification (an RFC, a manual of an
instruction set, an ABI), a file of the source of a program, a program. The document
gives the exact source of a thing that the formal needs. It defines no name: a name is
defined only by a key of a lexicon (`../lexicons/REASON.md`, rule 3.11 of
`../REASON.md`). The names that the text of a document uses are in a lexicon of its
domain.

Class: `document`.

A document has no `class=` line: the class is of the folder.

## Places

None in `celaut.proto`. A document is only in the formal of another descriptor, by its
id. The formal that names it also says which part of the document applies (for
example a section).

## Value

None.

## The formal must give

The exact bytes of the document, then the id of the stone (`<type>:<digest>`), with no
new line before it (rule 3.13 of `../REASON.md`). The id makes each branch of the graph
end at the stone. The formal has no `class=` and no `name=` line. The id of the document
is the digest of the bytes and the id of the stone, so it is not the digest of the
original file: the public name and version of the original go in the tags and the prose.
The file name is the first tag. A person writes the id of the stone by hand, and
`tests/test_descriptor_files.py` checks it.
The exception is an extract of a `.proto` file that a schema names (`celaut-proto-*`
and the other `*-proto-*` files). It holds the text of the messages of one schema, with
the comments. The comments of the messages are only in these documents. The script
`contract/scripts/schemas.py` writes these
documents with the id of the stone, and `tests/test_schema_files.py` checks them. A person does
not edit them (`../schemas/REASON.md`).

The public name of the document (for example "RFC 768"), its version and where it
comes from go in the tags and the prose. A document can have any license. The prose
ends with its license notice: a paragraph that starts with `License notice:` and gives
who holds the copyright and the license, as the document gives them. The document goes
on the wire, in the bibliography of a message: each node and each operator decides from
the notice if it can keep or send it. A node that cannot send the document does not
send the message: it cannot remove the entry (REASON 2.9). If the document changes (a
new version, a correction), it is a new file. Copy the bytes of the original with no
change, then add the id of the stone: a document that ends with a newline keeps it, and
the id comes after it.

A document gives the exact source of a thing. It defines no name: a name is defined
only by a key of a lexicon (`../lexicons/REASON.md`). The public name in a line `refs`
is the one other token that a formal can use (below). It is a label for one id. It
defines nothing.

The public names of other documents. A document can cite other documents (for example
RFC 8259 cites IEEE 754). The formal that names the first one gives, in its line
`refs`, only the public names that the part that applies uses (rule 3.13 of
`../REASON.md`). If the part that applies does not use a name, or the document of the
name has no public copy, the formal does not give the name. The prose of that formal
says which names it leaves out and why. See `protocols/address/ergo-rest.descriptor`.
