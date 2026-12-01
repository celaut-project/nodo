# Reputation protocols

The kind of a reputation proof on a ledger: how the boxes of a proof are laid out. The
protocol also gives how a box marks its opinion type, and how a box tells if it holds
the content or its digest.

Class: `reputation-protocol`.

## Places

None in `celaut.proto`. No message points to a proof on a ledger. The nodes that write
and read reputation proofs on one ledger use the protocol of that ledger: they agree
on it through the ledger, not through a message.

## Rules

- A reputation protocol is for one ledger: it names the ledger by its id.
- The owner of a proof is a key of the ledger (on Ergo, R7). Nothing joins it to a
  node (`../../../REASON.md`, rule 6.8).
- The protocol gives how a box marks its opinion type. The mark is a value of that
  ledger. The mark can be, for example, the digest of the formal of the type. Another
  ledger can use another mark. A reader maps a mark to a type, and a type to its mark,
  with the protocol only.
- A mark that a reader calculates from the formal of a type needs no list of types in
  the protocol: any opinion type can go on the ledger with no deployment. A reader
  uses only the types whose formals it knows.
- The protocol gives how a box tells its mode. The mode says what a box holds of
  `ReputationOpinion.content`:
  - `inline`: the content, with no change.
  - `id`: the digest of the content, with a hash that the formal names by its type
    (`../../../REASON.md`, rules 6.3 and 6.4).
- A box tells its mode with a part of its own, and not with the bytes of the content:
  the bytes alone cannot tell a short content from a digest. An empty content has the
  mode `inline`.
- The publisher selects the mode of each box. A content that is too large for a box in
  mode `inline` goes in mode `id`. A ledger whose boxes cannot hold even a digest can
  leave out opinions. The opinion type never changes because of a ledger or of a mode.
- A reader of a box in mode `id` gets the bytes of the content by its id, from any
  source that gives a file by its hash. The id is the type of the hash and the digest.
  An example is a FILE_SOURCE box of the source application of reputation-systems: it
  gives a file by its hash. The reader accepts the bytes only if their digest is the id.
- The publisher of a box in mode `id` makes the bytes of the content available by its
  id. If a reader cannot get the content, the other parts of the opinion (the object,
  the amount, positive) still count, and the content is unknown.
- A proof on the ledger has no bibliography. A box holds no descriptor of a type: it
  holds its mark. A content can hold a descriptor whose formal names other descriptors
  by their ids (for example the reason of a fault). A reader finds these descriptors in
  what it already knows, or in the bibliography of a message that holds them (for
  example a `ReputationProof`).
- If a reader cannot map the mark of an opinion to a formal that it knows, the type is
  not known. The reader does not use the opinion. If the mark is the digest of a
  formal, the reader can try to find the formal by that digest.
- A node that does not know the protocol does not read the proof.
