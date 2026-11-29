# Contracts

A `Contract` is a contract on a ledger: a ledger (`../ledgers/`), a kind of contract
(`Contract.protocol`), and its attributes (`Contract.xattrs`). This folder only holds
one folder for each use of a contract:

- `payment/`: the kinds of payment contract.
- `reputation/`: the kinds of reputation proof. A reputation proof is not a `Contract`:
  no message of the contract points to one, and its protocol has no place in
  `celaut.proto`.
