# Settings of a tunnel request

What the caller asks of a tunnel: the checkpoints of the stream, and how many nodes the tunnel can go into.

Class: `setting`.

## Places

`TunnelRequest.policies`: a requirement. A node that does not know a setting, or does not understand its value, refuses the request. The answer gives the descriptor of the setting (REASON 3.7).

## Value

The formal of each setting gives the form of its value and its default when it is absent. See `../REASON.md` for the rules of all the settings.
