# Fault reasons

A reason of a fault report: what an accused node did wrong, which messages that it
signed prove it, and how a reader checks them with the public key of the accused only.

Class: `fault-reason`.

## Places

`FaultEvidence.reason`, in the content of a fault report (the opinion type
`../opinion_types/celaut-node-fault`). The content is a serialized `FaultEvidence`, and
its reason is the full descriptor. The type does not depend on a ledger: on a ledger,
the box holds the content or its digest, as the protocol of the proof gives
(`../contracts/reputation/`).

The bibliography of the `Signed` that holds the `ReputationProof` can hold the
descriptors that the formal of the reason names (REASON 2.9). A proof on a ledger has no
bibliography: a reader finds these descriptors in what it already knows, or in the
bibliography of a message that holds them.

## Value

None: a reason is a `Descriptor`.

## The formal must give

- `messages`: which signed messages of the accused the proof holds (for example pages of
  balance statements in the order of their seqs, start receipts, an offer), and the
  most of each.
- `check`: how a reader decides from these messages alone that they show the fault,
  with no clock, no database and no trust in the publisher.
- `place`: how a reader finds, in these messages, the account
  (`BalanceStatement.account_ref`) and the movement (its seq) where the fault shows.

A fault report can come with no proof, for example when the publisher keeps the pages
of its own accounts private. The reason is the same: only the proof is absent, and a
reader then has only the word of the publisher.
