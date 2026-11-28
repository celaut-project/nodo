# Reputation protocols

The kind of a reputation proof on a ledger: how the boxes of a proof are laid out, what
the attributes of the contract mean, how the owner of the proof attests a peer, and
which mark each opinion type has on that ledger.

Class: `reputation-protocol`.

## Places

`Contract.protocol` of each pointer to a reputation proof
(`ReputationProof.ledger_proofs`).

## Rules

- The formal defines the keys of `Contract.xattrs` of the pointer, as a payment
  protocol does for a payment contract. The ledger (`Contract.ledger`) is only the
  network (`../../ledgers/`).
- A reputation protocol is for one ledger: it names the ledger by its id. The marks of
  the opinion types are values of that ledger (for example the id of a token on Ergo).
  A reader does not credit a pointer whose `Contract.ledger` is not the ledger that its
  protocol names.
- A change of a mark is a new protocol, with `replaces=` (rule 3.8 of
  `../../REASON.md`). The opinion types do not change.
- The formal names each opinion type by its id, so the bibliography of the message
  that holds the pointer can hold the opinion types: for a `ReputationProof`, the
  bibliography of the `Signed` that holds it. A reader maps a mark on the ledger to a
  type, and a type to its mark, with the protocol only.
- A proof on the ledger has no bibliography. A box holds ids only (for example the
  mark of a type, or the id of a fault reason), as the protocol gives them. A reader
  finds the descriptors of these ids in the bibliography of the `Signed` that holds a
  `ReputationProof`, or in what it already knows.
- An opinion on the ledger with a mark that the protocol does not give is of a type
  that the reader does not know. The reader does not use it.
- A node that does not know the protocol does not credit the proof.
