# Schemas

A type of a message, with the source files that define it, so that a reader that did not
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

None: a schema is a `Descriptor`. A change to a byte of a source file, also of a
comment, is a new schema.

## The formal must give

- `base`: the id of the stone (REASON 2.10, `../documents/stone.descriptor`): the
  document that teaches the reader, from the laws of the universe only, all that it needs
  to read the other bytes. A node
  follows this id as it follows the other ids: the bibliography of a self-contained
  message holds the stone, and the id of the schema covers it. The alien does not read
  this key to find the stone: it finds the stone by its structure. When it completes the
  stone, it calculates the id of the stone and finds the same id here. This check shows
  that it reads the bytes correctly.
- `type`: the full name of the type, for example `celaut.Service`.
- `root`: the path of the file that defines the type, as an `import` writes it, for
  example `celaut.proto`.
- `files`: the documents of the source files: the file of `root`, and each file that
  it imports, at all depths. Each item is the path as an `import` writes it, a space,
  and the id of the document of the file. Items are separated by `,` and sorted
  (rule 3.2). So a reader that finds `import "buffer.proto"` knows which document it
  is.
- `language`: the id of the document of the language of the files (for example the
  specification of the language of protobuf, version 3), and of the encoding of the
  messages on the wire.
- `prose-language`: the id of the document of the language of the comments of the
  files, and of the prose and the formals of the descriptors (the specification of
  ASD-STE100).

The stone teaches; `language`, `prose-language` and `files` define. The stone must agree
with these documents, and if it does not, the documents are the reference. The order in
which the reader learns is in the stone and in the graph of the schema, not in a list
(rule 3.12 of `../REASON.md`).

The files are documents of `../documents/` (rule 3.13 of `../REASON.md`): their exact
bytes, with their comments. The comments give the meaning of each field, so they are a
part of the schema. The bibliography of the message (`Service.bibliography`,
`Signed.Body.bibliography`) can hold these documents (REASON 2.9).

## Notes

- Write one schema for each type that a place needs (`celaut.Service`, `celaut.Peer`,
  ...), for each version of the files. Write the first ones when `celaut.proto` is
  frozen: until then, each change makes new documents and new schemas.
- The layer `celaut-gateway` (`../protocols/address/celaut-gateway.descriptor`) holds
  in its formal the schema of each message of `celaut.proto` and the comment of each
  element, so two nodes compare them before they talk (REASON 1.8). A message that
  reaches a reader by another way holds its schema, as this folder gives.
