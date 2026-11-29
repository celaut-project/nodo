# Reputation protocols

The kind of a reputation proof on a ledger: how the boxes of a proof are laid out, and
which mark each opinion type has on that ledger.

Class: `reputation-protocol`.

## Places

None in `celaut.proto`. No message points to a proof on a ledger. The nodes that write
and read reputation proofs on one ledger use the protocol of that ledger: they agree
on it through the ledger, not through a message.

## Rules

- A reputation protocol is for one ledger: it names the ledger by its id. The marks of
  the opinion types are values of that ledger (for example the id of a token on Ergo).
- The owner of a proof is a key of the ledger (on Ergo, R7). Nothing joins it to a
  node (`../../../REASON.md`, rule 6.8).
- A change of a mark is a new protocol, with `replaces=` (rule 3.8 of
  `../../REASON.md`). The opinion types do not change.
- The formal names each opinion type by its id. A reader maps a mark on the ledger to a
  type, and a type to its mark, with the protocol only.
- A proof on the ledger has no bibliography. A box holds ids only (for example the
  mark of a type, or the id of a fault reason), as the protocol gives them. A reader
  finds the descriptors of these ids in what it already knows, or in the bibliography
  of a message that holds them (for example a `ReputationProof`).
- An opinion on the ledger with a mark that the protocol does not give is of a type
  that the reader does not know. The reader does not use it.
- A node that does not know the protocol does not read the proof.
