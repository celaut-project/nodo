# Schemas

A type of a message, with the text that defines it, so that a reader that did not
get the bytes from their writer reads them with the meaning that the writer gave
(REASON 1.8).

Class: `schema`.

## Places

- `Service.schema` (field 1 of `Service`): the schema of the message `Service` itself. Its
  bibliography explains all, from protobuf down to the stone, so that a reader understands
  exactly the rest of a `Service` message. It is not the ConfigurationFile: the service
  declares the format of its configuration file in a Policy, the setting
  `policies/container_init/config-file` (Josemi, 2026-12-09 (chat)). Its id covers it.
- `Signed.Body.context`: the schema of the signed content. The signature covers it.

## Value

None: a schema is a `Descriptor`. A change to a byte of the definition of the type or of a
type that it reaches, also of a comment, is a new schema. A change to a type that it does
not reach is not.

## The formal must give

- `base`: the id of the stone (REASON 2.10, `../documents/stone.descriptor`): the
  document that teaches the reader, from the laws of the universe only, all that it needs
  to read the other bytes. A node
  follows this id as it follows the other ids: the bibliography of a self-contained
  message holds the stone, and the id of the schema covers it. The alien does not read
  this key to find the stone: it finds the stone by its structure. When it completes the
  stone, it calculates the id of the stone and finds the same id here. This check shows
  that it reads the bytes correctly.
- `type`: the full name of the type, for example `celaut.Service`. The text of
  `documents` has the package and the definitions of many messages, and `type` says which
  one is the root. It is a name that a lexicon defines (rule 3.11).
- `documents`: the ids of the documents that define the type: the text of the `.proto`
  source of the type and of each type that it reaches, at all depths, with the comments,
  and nothing else of the files. A type that the root does not reach is not in the text,
  and a file with no type of the closure gives no document. The text has the header of
  the file (`syntax` and `package`) and the definitions, as the file has them, in the
  order of the file. Items are separated by `,` and sorted (rule 3.2). A value of a
  formal has no newline, so the text is a document and the formal names it by its id. The
  document is a descriptor whose formal is the bytes of the text (rule 3.13). A reader
  that has it knows the type, and the type that it reaches, without the other
  messages of the contract.
- `language`: the id of the document of the language of the files (for example the
  specification of the language of protobuf, version 3), and of the encoding of the
  messages on the wire.
- `prose-language`: the id of the document of the language of the comments of the
  files, and of the prose and the formals of the descriptors (the specification of
  ASD-STE100).

The formal has no line `refs`. The class descriptor `schema` names `technical-english-core`
and `celaut-core`. They teach the words and the names of `celaut.proto`
(`../classes/REASON.md`). Each formal of the class gets them from its class.

The formal has no `root` and no `name`. The ids of `documents` tell two schemas apart, so
`name` has no work to do here: this is an exception to rule 3.3.

The stone teaches; `language`, `prose-language` and `documents` define. The stone must agree
with these documents, and if it does not, the documents are the reference. The order in
which the reader learns is in the stone and in the graph of the schema, not in a list
(rule 3.12 of `../REASON.md`).

The documents of `documents` are the exact bytes of the text, with the comments. The
comments give the meaning of each field, so they are a part of the schema. The
bibliography of the message (`Service.bibliography`, `Signed.Body.bibliography`) can hold
these documents (REASON 2.9). `Service.bibliography` holds them.

## Notes

- The script `contract/scripts/schemas.py` writes the schema files and the documents of
  the extracts. A person does not edit them. The node reads the files and does not read
  `celaut.proto`.
- The script writes one schema for each type that a place needs (`celaut.Service`,
  `celaut.Peer`, ...).
- A change to a byte of `celaut.proto` or of a file of `contract/extensions/` gives new
  documents. It gives new schemas for each type that it reaches. A comment is also a byte.
- The owner runs the script after each such change, then runs
  `python -m src.utils.descriptor_file --cascade`.
- `tests/test_schema_files.py` checks that the files hold what the script writes.
- The layer `celaut-gateway` (`../protocols/address/celaut-gateway.descriptor`) holds
  in its formal the schema of each message of `celaut.proto` and the comment of each
  element, so two nodes compare them before they talk (REASON 1.8). A message that
  reaches a reader by another way holds its schema, as this folder gives.
