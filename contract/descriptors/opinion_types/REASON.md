# Opinion types

What the object of an opinion is: the kind of thing that an opinion of a reputation
proof is about, and the bytes that are the object. A type does not depend on a ledger:
the same type is valid in an opinion that a node signs (`ReputationProof`) and in an
opinion box on any ledger. The protocol of each ledger gives how a box marks the type.
It also gives how a box tells if it holds the content or its digest
(`../contracts/reputation/`).

Class: `opinion-type`.

## Places

`ReputationOpinion.type`: an announcement. A reader uses the opinions of the types that
it knows, and keeps the others. For example, the types of a registry of objectives
(objective, coverage, benchmark, result) are for the clients: a node does not need to
know them.

## Value

None: a type is a `Descriptor`. Two types are one only if their formals are equal. The
bibliography of the `Signed` that holds the `ReputationProof` can hold the descriptors that
the formal of a type names (REASON 2.9). On a ledger, the protocol gives how a box marks
the type (on Ergo, with the digest of the formal). The box holds no descriptor of the
type.

## The formal must give

- `object`: the bytes that `ReputationOpinion.object` holds for this type. The object
  is always bytes, so that one object has one form, on a ledger and off it. A text
  form of the object (for example base 16 digits) is only for a person.
- `about`: what the opinion says about the object.
- `content`: the full form of `ReputationOpinion.content` for this type. The form does
  not depend on a ledger. The protocol of each ledger gives how a box tells if it
  holds the content or its digest, and the publisher selects one for each box. The
  type never changes because of a ledger. A type with no line `content` has an empty
  content.
