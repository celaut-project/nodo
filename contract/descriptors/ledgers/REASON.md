# Ledgers

A ledger: the network, its consensus and its units. A use of the ledger (a payment, a
reputation proof) is not a part of it: it is the protocol of the contract
(`../contracts/`).

Class: `ledger`.

## Places

`Contract.ledger` of a payment contract. A reputation protocol also names its ledger by
its id (`../contracts/reputation/`).

## Value

None: a ledger is a `Descriptor`. A node that does not know the ledger does not pay
on it and does not credit a proof on it.
