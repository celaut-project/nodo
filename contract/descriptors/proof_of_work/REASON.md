# Proofs of work

The rule of a proof of work: the one that a node asks for before it gives a new client,
and the work of a signed message (a `ReputationProof`).

Class: `proof-of-work`.

## Places

`PoWRequired.descriptor`, in the answer of `GenerateClient`.

The work of a `ReputationProof` (`pow_nonce`): the key `reputation_proof.pow` of the
formal of the layer `celaut-gateway` names the descriptor by its id.

## Value

None: the rule is a `Descriptor`. The challenge and the difficulty are fields of
`PoWRequired`.
