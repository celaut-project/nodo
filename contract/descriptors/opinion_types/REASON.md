# Opinion types

What the object of an opinion is: the kind of thing that an opinion of a reputation
proof is about, and the bytes that are the object. A type does not depend on a ledger:
the same type is valid in an opinion that a node signs (`ReputationProof`) and in an
opinion box on any ledger. The protocol of each ledger gives the mark of the type on
that ledger (`../contracts/reputation/`).

Class: `opinion-type`.

## Places

`ReputationOpinion.type`: an announcement. A reader uses the opinions of the types that
it knows, and keeps the others. For example, the types of a registry of objectives
(objective, coverage, benchmark, result) are for the clients: a node does not need to
know them.

## Value

None: a type is a `Descriptor`. Two types are one only if their formals are equal. The
bibliography of the `Signed` that holds the `ReputationProof` can hold the descriptors that
the formal of a type names (REASON 2.9). On a ledger, the protocol gives the mark of the
type, and the box holds no descriptor.

## The formal must give

- `object`: the bytes that `ReputationOpinion.object` holds for this type. The object
  is always bytes, so that one object has one form, on a ledger and off it. A text
  form of the object (for example base 16 digits) is only for a person.
- `about`: what the opinion says about the object.
