# Layers of an address

A transport (tcp, udp), and each protocol that it carries (tls, http2, grpc, bee-rpc,
the gateway of a node, an optional protocol such as celaut-observe).

Class: `layer`.

## Places

- `Uri.protocol` and `Layer.protocol` in the tree of an address (`Instance.Uri`, the
  addresses of a `Peer`): an announcement of what the address speaks.
- `Service.Network.protocol`: a requirement, a tree of layers that must be a subset of the layers of the port, of what the members
  of a network speak.

## Value

None: a layer is a `Descriptor`. A new version of a layer is a sibling with its own
formal, announced with the old one while the old one has users.

## Notes

The gateway layer of a node (`celaut-gateway`) is a wire schema (REASON 2.5): each rule
that two nodes must agree on is a formal of its own. It is the first item of part 2 of
`../../INDEX.md`.
