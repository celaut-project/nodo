# The celaut contract

This folder is the specification of celaut: what all the nodes agree on. It does not
depend on nodo. Another implementation needs only this folder.

| File | What it is |
| --- | --- |
| `celaut.proto` | The contract: the messages and the services that two nodes need to work together. |
| `extensions/` | Optional protocols of a node (`chat.proto`, `observe.proto`, `succession.proto`), each a branch of the address of the node with its own formal. |
| `buffer.proto` | The `Buffer` of bee-rpc, which `celaut.proto` imports. It is a copy of the file of `bee-rpc-over-grpc-py`: keep the two equal. |
| `descriptors/` | The second level: the descriptor files that the contract uses, one folder for each use, with the rules to write them. A name is defined only by a key of a lexicon (`descriptors/lexicons/`), not by a document. A formal does not name a lexicon that its class descriptor names. |
| `REASON.md` | The rules to reason about the contract. Read it before a change. |
| `scripts/` | The scripts that write a descriptor file: `stone.py` (the stone), `gateway.py` (the layer `celaut-gateway`) and `schemas.py` (the schemas and their documents, which are extracts of the `.proto` files). Only for the generation of these files. |
| `scripts/utils/` | The tools in Rust: `probe-check` (the test of the probe on a descriptor) and `descriptor-browser` (a terminal browser). They do not depend on nodo. |
| `TODO.md` | The open work on the contract itself, and in other repositories. |
| `PENDING.md` | The work in `src/` to follow the contract. |

Nodo compiles these files, and the extensions, into its Python package `protos/` with
`bash/generate_protos.sh`, and the Rust TUI compiles `celaut.proto` from here
(`src/commands/tui/build.rs`). The formats of nodo only (`pack.proto`, `invite.proto`)
are in `protos/`, not here.

## How to change a `.proto` file

1. Read `REASON.md` first. Each comment is a part of the schema (rule 1.8 of
   `REASON.md`), so a comment gives the rule, not the reason (rule 5.4). The reasons,
   the history and the notes for developers go in `REASON.md`.
2. Write the comments in ASD-STE100 Simplified Technical English. The comment of an
   element says what the element is, and what a sender and a receiver do with it. It
   does not refer to the files of an implementation.
3. The descriptor of the layer `celaut-gateway`
   (`descriptors/protocols/address/celaut-gateway.descriptor`) holds all of
   `celaut.proto`. Its formal holds the schema of each message and the leading comment
   of each message, field and RPC (the comment immediately above it, with no blank line
   between). Its prose holds each detached comment (a blank line between it and the
   element) that is not a banner of dashes. That prose does not go on the wire.
4. After a change, also a change to a comment only, run `bash/generate_protos.sh`. It
   runs `scripts/gateway.py`, which writes that descriptor again.
5. Then run `python -m contract.scripts.schemas` from the root of the repository. It
   writes the schemas and the documents of the extracts again. A schema holds the fields of
   the messages of one loop and cites the schemas of the other types. A change to a byte of a
   `.proto` file, also a comment, gives new documents and new schemas. Then run
   `python -m src.utils.descriptor_file --cascade`.
