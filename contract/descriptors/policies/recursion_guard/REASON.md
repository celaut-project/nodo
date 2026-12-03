# Settings of a recursion guard

What limits a request to start a service that a node forwards to its peers: how many nodes the tree of requests can go into.

Class: `setting`.

## Places

`RecursionGuard.policies`: a requirement. A node that does not know a setting, or does not understand its value, refuses the request. The answer gives the descriptor of the setting (REASON 3.7).

## Value

The formal of each setting gives the form of its value and its default when it is absent. See `../REASON.md` for the rules of all the settings.
