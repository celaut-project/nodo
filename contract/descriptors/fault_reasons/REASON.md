# Fault reasons

A reason of a fault report: what an accused node did wrong, which messages that it
signed prove it, and how a reader checks them with the public key of the accused only.

Class: `fault-reason`.

## Places

`FaultEvidence.reason` of a fault report (the opinion type
`../opinion_types/celaut-node-fault`). The content of the opinion holds the id of the
reason. On a ledger, the box holds only that id: an Ergo box holds at most 4096 bytes,
so the full descriptor goes only off the ledger. Off the ledger, `FaultEvidence.reason`
holds the full descriptor, and the bibliography of the `Signed` that holds the
`ReputationProof` can hold the descriptors that its formal names (REASON 2.9).

## Value

None: a reason is a `Descriptor`.

## The formal must give

- `messages`: which signed messages of the accused the proof holds (for example pages of
  balance statements in the order of their seqs, start receipts, an offer), and the
  most of each.
- `check`: how a reader decides from these messages alone that they show the fault,
  with no clock, no database and no trust in the publisher.
- `place`: how the reason gives `account_ref` and `seq` of the content (the account and
  the movement where the fault shows).

A fault report can come with no proof, for example when the publisher keeps the pages
of its own accounts private. The reason is the same: only the proof is absent, and a
reader then has only the word of the publisher.
