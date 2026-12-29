# Protocols

What an address speaks, as a tree of layers (REASON 2.7). The roots are the transports
of the port. A layer has more than one child only if it can tell the children apart,
and the formal of each child includes the value that selects it. This folder only
holds two folders:

- `address/`: the layers of an address of a node or of an instance, and what the
  members of a network speak.
- `node_gateway/`: the small formals of the RPCs of the gateway of a node that a
  service uses.

## No compression

Each layer of celaut says in its own formal that no message is compressed. `address/grpc.descriptor`
says it too, but those layers do not cite it. The rule is necessary: gRPC decompresses a whole
message before it examines its size, so 0.4 MB of gzip made a server hold 400 MiB (grpcio 1.56.0).
