# Signature schemes

A signature scheme: the algorithm, the form of the public key (the signer), and the
form of the signature. The formal gives each step with numbers and bytes, and it names the descriptors that teach the steps before. A scheme made of other schemes is one formal that names them in the line `algorithm`.

Class: `signature-scheme`.

## Places

`Signed.Body.scheme`, and the identity of a peer. A node that does not know the scheme
of a message cannot verify it, and it never accepts a signature that nobody verified.
It can look for a service that verifies the scheme (REASON 1.6).

## Value

None: a scheme is a `Descriptor`.
