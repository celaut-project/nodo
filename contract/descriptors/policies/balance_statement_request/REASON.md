# Settings of a balance statement request

What the caller asks of the read of a balance statement: how many nodes the read can go into, to find the account of a descendant.

Class: `setting`.

## Places

`BalanceStatementRequest.policies`: a requirement. A node that does not know a setting, or does not understand its value, refuses the request. The answer gives the descriptor of the setting (REASON 3.7).

## Value

The formal of each setting gives the form of its value and its default when it is absent. See `../REASON.md` for the rules of all the settings.
