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

None: a schema is a `Descriptor`. A change to a byte of the definition of a message of the
schema, also of a comment, is a new schema. A change to a message that the schema does not
cite is not.

## What a schema holds

A schema holds the fields of its messages. For a field of a message type, it cites the
schema of that type by its id. So the schemas make a graph, and a reader follows the ids.

Messages that reach each other are in a loop. A loop cannot cite an id, because an id
covers the text that it cites. So all the messages of a loop are one schema, and they cite
each other by their full names. A message in no loop is a schema of one message.

The comments are not in the formal. They are in the documents.

## The formal must give

- `base`: the id of the stone (REASON 2.10, `../documents/stone.descriptor`): the
  document that teaches the reader, from the laws of the universe only, all that it needs
  to read the other bytes. A node
  follows this id as it follows the other ids: the bibliography of a self-contained
  message holds the stone, and the id of the schema covers it. The alien does not read
  this key to find the stone: it finds the stone by its structure. When it completes the
  stone, it calculates the id of the stone and finds the same id here. This check shows
  that it reads the bytes correctly.
- `type`: the full names of the messages of the schema, for example `celaut.Peer`. They are
  sorted and separated by `,`. A name is one that a lexicon defines (rule 3.11).
- `fields.<full name>`: one line for each message of `type`. The value is the fields in the
  order of their numbers, separated by `,`. A field is `<number>:<cardinality>:<type>`. The
  cardinality is `singular`, `optional` or `repeated`. A field of a `oneof` has
  `oneof.<name of the oneof>`. A map field is `<number>:map:<key type>:<value type>`.
  The type of a scalar field is a scalar type of protobuf. The type of a field of a message
  of the same schema is the full name of that message. The type of a field of a message of
  another schema is `<id of a schema>/<full name>`. The formal gives this line for each
  message. The class lists it as `can`, because its key is dynamic.
- `documents`: the ids of the documents that define the messages of the schema. A document
  is the text of the `.proto` source of those messages only, with the comments. It has the
  header of the file (`syntax` and `package`) and the definitions, in the order of the
  file. Items are separated by `,` and sorted (rule 3.2). A value of a formal has no
  newline, so the text is a document and the formal names it by its id. The document is a
  descriptor whose formal is the bytes of the text (rule 3.13). A reader that has it knows
  the messages of the schema. It does not need the other messages of the contract.
- `language`: the id of the document of the language of the files (for example the
  specification of the language of protobuf, version 3), and of the encoding of the
  messages on the wire.
- `prose-language`: the id of the document of the language of the comments of the
  files, and of the prose and the formals of the descriptors (the specification of
  ASD-STE100).

The formal has no line `refs`. The class descriptor `schema` names `technical-english-core`,
`celaut-core` and `protobuf-encoding`. They teach the words and the names of `celaut.proto`
and of its encoding (`../classes/REASON.md`). Each formal of the class gets them from its class.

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
- The script finds the loops with the protobuf compiler. It writes one schema for each loop
  that a place needs, and one for each message that a schema cites. It writes the schemas
  from the leaves to the root, so each id that a schema cites exists.
- A change to a byte of `celaut.proto` or of a file of `contract/extensions/` gives new
  documents. It gives new schemas for the messages that it changes and for the schemas that
  cite them. A comment is also a byte.
- The owner runs the script after each such change, then runs
  `python -m src.utils.descriptor_file --cascade`.
- `tests/test_schema_files.py` checks that the files hold what the script writes, and that
  the fields are the fields of the compiled `.proto`.
- The layer `celaut-gateway` (`../protocols/address/celaut-gateway.descriptor`) holds
  in its formal the schema of each message of `celaut.proto` and the comment of each
  element, so two nodes compare them before they talk (REASON 1.8). A message that
  reaches a reader by another way holds its schema, as this folder gives.
