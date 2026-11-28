# Ledgers

A ledger: the network, its consensus and its units. A use of the ledger (a payment, a
reputation proof) is not a part of it: it is the protocol of the contract
(`../contracts/`).

Class: `ledger`.

## Places

`Contract.ledger` of a payment contract or of a pointer to a reputation proof
(`ReputationProof.ledger_proofs`).

## Value

None: a ledger is a `Descriptor`. A node that does not know the ledger does not pay
on it and does not credit a proof on it.
