# How to reason about celaut.proto

This file gives the rules for reasoning about a change to `celaut.proto`. The goal is
the simplest contract that never needs an update. Use these rules before you add,
change or remove a field, a message or an enum value. Use them also to judge a design
that someone else proposes, and to judge your own.

The two goals pull in different directions. A contract with fewer fields is simpler.
A contract with more extension points needs fewer updates. The rules below tell where
each goal wins.

## 1. The two levels

The protocol has two levels:

1. **The contract** (`celaut.proto`). It is static. All nodes must agree on it
   exactly, and a change to it is expensive.
2. **The formal definitions** above the contract: policies, resources, benchmarks,
   rates, limits, architectures, APIs, protocols. A formal is a set of bytes that a
   document defines. Nodes can share, negotiate or ignore formals. Formals can grow
   with no change to the contract.

**Rule 1.1. Name the level first.** For each question, first decide which level it
belongs to. Most bad designs come from a question that is answered at the wrong
level.

**Rule 1.2. The contract holds mechanisms, not content.** The contract says how to
name, compare, sort, refuse, sign, hash and transport things. It does not say which
things exist. A list of the things that exist is a catalog, and a catalog grows.

**Rule 1.3. The interoperability test.** A rule belongs to the contract only if two
nodes cannot work together when they disagree on it: the wire format, the identity
of a formal, the comparison rule, the refusal rule, the signature. If two honest
nodes can want different behavior, the rule is a formal.

**Rule 1.4. The future test.** Ask: "Can a new case of this appear in the future?" If
yes, it is a formal, not a field and not an enum value. Memory, CPU, a benchmark, a
price, a signature scheme: each one is one case of an open set. A kind of network domain
is one more. So `ResolveNetwork` takes any `Service.Network`, not one kind of it: the
formal of the domain gives the kind. A caller that must know the kind first does the
resolution itself.

Some things pass both tests: two nodes cannot work together if they disagree on them,
and a new case can appear (a signature scheme, a hash algorithm, a transport, a
payment protocol). So there are three classes, not two:

1. A constant of the contract.
2. A formal on which two nodes must agree to do one thing together.
3. A formal that a node can ignore (for example a benchmark that it did not measure).

For the second class, the contract holds a place for the formal, never the thing. Two
nodes then agree by that formal. They work together for that thing
only when the formals are equal (rule 2.2), or when one of them finds an implementation (rule 1.6).

**Rule 1.5. The elemental test.** Some concepts are not cases of an open set. They
are part of what the contract describes, and the contract cannot describe its basic
objects without them. A concept is elemental only if you can write it as one
statement about the basic objects of the contract, and its negation, with no third
case. An instance is a process that runs on a defined container, so "the instance has
a process" and "the instance has no process" (hibernated) are elemental.

Keep an elemental concept in the contract, once. A value of the contract for an
elemental concept says only that statement. If the value also says what the node
does, when, or at what cost, that part is a formal. For example, the three outcomes
of a running instance when the window of a node closes (keep the process, lose it,
end) are elemental, but "refuse new children until the window opens" or "wake it when
the window opens" are behaviors, so they are formals. Ask: "Is this a new kind of
thing, or a new way to do a thing that the contract already has?" Only the first can
be a candidate for the contract.

**Rule 1.6. An unknown formal is a question, not an end.** A node does not need to
know every formal. The `tags`, the `prose` and the `formal` bytes of an unknown entry
are enough to look for a celaut service that knows it. Then the node can run that
service and use it. So the network adapts by itself: a node learns a new formal when
it meets it, with no change to the contract and no new release of the node.

Example: a node speaks only one signature scheme. It meets a peer with another scheme
(the scheme of the signature of its `Peer`). It cannot verify the peer by itself. But the scheme is a
formal, so the node can look for a celaut service that verifies signatures of that
scheme, run it, and verify the peer. If the scheme were a field or an enum value, the
node could do nothing: the contract would have to change first.

Consequences:

- Every formal must carry enough to find an implementation: tags and prose for a
  person, and the formal as the search key for a node.
- A thing that a service can do for a node (verify, convert, measure, transport) is
  a good candidate for a formal: the network can supply it.
- The trust moves to the binding "this service implements this formal". A party
  (a client or a node) uses a service for a formal that it does not know only when
  it trusts a binding of the formal to the content hash of the
  service. Without a trusted binding, the old answer stays: a node never accepts a
  signature that nobody verified.
- The binding is not in the contract: two nodes work together with no agreement on
  how each one finds a service (rule 1.3). Each party selects its sources. For
  example: the list of its operator, or a registry of objectives, where a coverage
  binds a service to an objective and benchmarks and results measure it. The usual
  flow is on the client: it reads the registry, selects one service, and asks a node
  to run it by its hash. A node needs a source of its own only when it must use a
  service itself (for example, to verify a peer with an unknown signature scheme).
- The contract gives only what the search needs: the formal as
  the key, a refusal that names the formal (rule 3.7), and a service id that also
  covers the schema of the service (rule 1.8), so that nobody can read a binding with
  another meaning.
- The contract does not know the author of a service: a service is a hash, and
  nobody signs it. So the defence is not a rule about who publishes. It is the
  reputation that each publisher puts at risk, and the results that others measure.
  A party that gains from the answer can publish with another identity.
- The node that runs the service is also in the chain of trust: it can lie about the
  answer. A party runs the service on itself, or on a node that it trusts.
- The rule has a limit. A service can verify, convert or measure, because these are
  functions with an input and an output. A service cannot enforce a policy inside
  the hypervisor of the node.

**Rule 1.7. The contract is complete; an implementation is a subset.** The contract
can define more than one node implements. A node that does not implement a part of
the contract does not announce it, or refuses with the cause (rule 3.7). What the
contract defines and a node does not implement is not a defect of that node. So a
design can close the contract now and leave the work of the node for later. Do not
make the node do more work only because the contract allows it.

**Rule 1.8. Variants, not versions.** Nobody owns the numbering of the contract.
Independent variants of it can exist, and they cannot agree in advance to never
reuse a field number. So the defence against a wrong reading is not a discipline of
field numbers. It is this:

- Between two nodes, each address announces its layers, and the layer
  `celaut-gateway` includes the schema of its messages. Two nodes compare the layers
  before they talk (rule 2.5).
- A node that reads a message checks that it makes sense, and refuses a field number
  that it does not know in a requirement (rule 3.6).
- A message that can reach a reader by another way (by its id, in a file, from a third
  node, as evidence) holds its schema, as a `Descriptor`. A reader compares the
  formal of that schema with its own schema before it reads the message.

Only two places hold a schema. A `Service` holds it in its field 1: it is the only
message whose id is a hash of its bytes, so its id covers what the bytes mean. Every
other message that a third party reads is signed, so `Signed.Body.context` holds the
schema of the content, and the signature covers it. So the signature covers what the
content means, and the context also keeps a signature for one use from another use. A
message that goes directly between two parties needs no schema: the layers of the
address give it.

The schema is a formal like any other (rule 2.2). It names the type, and the source
files that define it: the `.proto` files, with their comments, as documents that it
names by their ids (the bibliography of the message can hold them, rule 2.9), and the
document of the language of those files. So the schema
gives the structure of each message, the name of each field, and what each field
means. A comment is a part of the schema. Nobody can know if two different comments
are a correction of one meaning or two meanings: only structural equality (rule 2.5)
shows that two schemas speak of the same thing. A reader can decide that two schemas
that are not equal agree (rule 2.5), for example because their messages have the same fields with the
same names. Then that reader takes the risk of a wrong meaning. A published
schema never changes its meaning: a new meaning is a new schema. The place of the
schema is the one thing that all variants keep, as all of them keep the place of the
formal of a `Policy`. A message is not read in a schema of its own choice: the reader
first finds the schema in that fixed place.

**Test.** A message needs a schema only if its bytes can reach a reader that did not
get them from its writer through an announced layer, and that reader decides from
what they mean. Do not add a schema to other messages.

## 2. The shape of a formal

**Rule 2.1. One shape.** A thing that a formal defines is a `Descriptor`: `tags` (for
a reader), `prose` (for an implementer) and `formal` (the bytes that nodes compare). An
entry that also needs a value holds a `Descriptor` and the value, never a copy of its
three fields: `Policy`, `Quantity`, `Rate` and `Limit` have this shape. The value (and a
scope) is of each use, so it is never in the descriptor. Use this shape again before
you make a new one. The descriptor files and their rules are in `contract/descriptors/`
(`contract/descriptors/REASON.md`).

**Rule 2.2. Identity is the structure of the formal.** Nodes identify an entry only by
its `formal`. On the wire, a formal is a list of parts: text, and references (`ref`) to
entries of the bibliography of the message (rule 2.9). Two formals are equal if and
only if they have the same parts, and each pair of references names two equal
descriptors (rule 2.5). Tags and prose never identify an entry. The contract defines no
id of a descriptor on the wire. A published formal never changes. A new meaning is a
new formal.

**Rule 2.3. The formal fixes the unit.** The value of an entry is in the unit that
its formal defines. Do not use the formal of one thing for a value in another unit.
(A scarcity in parts per million with the formal of memory, whose unit is bytes, is
an error.) The contract gives no units and no scales.

**Rule 2.4. A property of a thing is in its formal. A behavior applied to a thing is
not.** "Memory is in bytes and is a total, not per core" is a property: it goes in
the formal. "Release this memory when the instance hibernates" is a behavior: it goes
in a policy attached to the entry, never in the formal. If a behavior goes in the
formal, one thing gets two formals, and two nodes no longer find that the formals are
equal (rule 2.5).

**Rule 2.5. Structural equality by default; reading is a decision of each party.** By
default, a party compares two formals by structural equality. It does not look inside
their text.

Two formals are equal if and only if their lists of parts have the same length. Then,
part by part, one of these must be true:

- A text and a text have equal bytes.
- A reference and a reference name two descriptors that are equal. Each descriptor is
  in the bibliography of its own artifact.

Any other pair is not equal. A party keeps a memo of the pairs that it already
compared. The details are in `contract/descriptors/REASON.md`, rule 3.15.

A party can also read two formals and decide that they are compatible (for example
when one is a subset of the other). That is a decision of that party. It is never an
obligation of the contract, and that party carries its risk.

Nodo compares the layers of a peer by structural equality. It reads them only where it
judges a requirement of a service. For example: is the gateway layer that a service
declares a subset of its own? A party can share this decision with the opinion type
`descriptor-subset`. A service declares in `Container.node_protocol` only the RPCs of
the gateway that it uses, as a small formal, and not the full layer of the node. So the
formal of a service does not change with each release of a node.

A formal does not grow by an edit. A new version or a variant of a formal is a new
formal. Where two parties must keep to talk during a change (the layers of an
address), the new formal is a sibling of the old one, and both are announced while the
old one has users (rule 2.7).

**Rule 2.6. A formal that replaces another names it.** The new formal names the old
one by its id, and says that a list with both is not valid. This is necessary because
some formals hold their values (for example `values=never,on_tunnel`): a new value is
a new formal, and without this rule one list could hold the old and the new one.

**Rule 2.7. An address is a tree.** One address is one point of the network: an ip and
a port. What it speaks is a tree of layers. The roots are the transports of the port.
A layer has more than one child only if the layers up to it can tell the children
apart (for example TLS by ALPN, gRPC by the path of the service), and the formal of
each child includes the value that selects it. An address never repeats itself to
announce more protocols. A requirement (what a party needs) is a path, and a party
looks for its path in the tree of the other party.

**Rule 2.8. An optional protocol has its own file and its own branch.** `celaut.proto`
holds only what two nodes need to work together (rule 1.3). A protocol that a node can
leave out goes in its own `.proto` file (`contract/extensions/`), with its own service,
as one more branch of the tree of the same address, with its own formal. A conflict in
it then does not touch the other branches. A protocol that a celaut service implements
(and not the node) goes through `ServiceTunnel`. `chat.proto`, `observe.proto` and
`succession.proto` are such protocols: two nodes work together without them, so they are
not in `celaut.proto`.

**Rule 2.9. A message can hold what its formals name.** On the wire, a formal names
other formals by references: a `ref` part is an index into the bibliography of the
artifact that holds the `Descriptor`. A `ref` holds no digest. The artifact is the nearest
message that has the field `bibliography`. The comment of `Descriptor` in `celaut.proto`
gives the three rules of this field. The writer selects the entries and their order.

- A descriptor has no id on the wire (rule 2.2). The bibliography is a part of the
  bytes of a `Service`, so the id of the service covers it, as it covers each other
  field. In a signed message it is in the `Body`, so the signature covers it. A node
  that stores or forwards the message keeps it with no change.
- The order has no meaning for a reader. Two writers that put the same entries in two
  orders make two services, as two writers that write two proses do. A packer that
  wants the same id from the same source (a reproducible build) selects a fixed order
  for itself. Do not sort by an id of a hash algorithm: each implementation selects
  its algorithm (rule 6.4).
- A reader validates the artifact. Each `ref` must be an index in the range of the
  bibliography. The graph of the references must have no cycle (a depth-first search
  finds it). Each list of parts must be in normal form: no empty text part, and no two
  text parts in a row. A reader rejects an artifact that fails one of these checks. An
  entry that no formal names, or a repeated entry, has no effect.
- A reader can compute a local hash to index the descriptors: the parts, with each `ref`
  replaced by the local hash of the descriptor that it names. This hash is an
  implementation detail. It is not in the contract.
- A reference cannot name a descriptor that the bibliography does not hold, so a
  validated artifact is closed. A document is a descriptor whose formal is
  `[text(the bytes), ref(the stone)]`. So the reader does not need to know which
  entries are documents to validate the artifact. Whether a service carries what it
  needs to be understood is a quality of the service, that its users and the
  reputation of its publishers judge. A node compares formals by structural equality
  (rule 2.5): if it knows them, it runs the service; if not, rule 1.6 applies.
- A `Service` that a `Dependency` holds, and a `Signed` in the content of a signed
  message, hold their own bibliographies. The rule is the same for each message with the
  field `bibliography` that is in another one.
- A place can hold a descriptor with only its formal: empty tags and prose. A reader
  that needs the tags or the prose finds the entry of the bibliography with the same
  formal. A formal is never left out of the place, because nodes compare it there
  (rule 2.2). This is a choice of the writer, not a rule of the contract: it saves bytes
  only where one descriptor repeats at many places, for example the policies of the
  entries of a filesystem. It does not change the equality of descriptors.
- A request or an answer between two parties that holds a descriptor has a bibliography
  too. If a reader used its own list of descriptors, a reference would name different
  descriptors in two versions of an implementation.
- The bibliography has the highest field number of its message. The large texts are then
  at the end of the bytes, and a transport can send them as blocks.
- Many formals can name one descriptor. One entry is enough (rule 7.5).

**A self-contained service.** A service whose bibliography holds each descriptor that
its formals name, at any depth, also the documents, is self-contained: a reader with no
other knowledge can read it. The descriptors of `contract/descriptors/` are written so
that each service that uses them can be self-contained.

**Rule 2.10. The reader of the future.** A service must not depend on what only the
world of its writer knows. If it does, it dies with that world: the name of a company,
a format that nobody writes, a program that nobody builds. The service carries what it
needs to be read, in its bibliography (rule 2.9). Two imagined readers set the limit:

- **The alien.** A probe with the bytes of a service goes into deep space. A reader
  finds it. That reader shares only the laws of the universe with us: it can count, it
  can reason and it can build machines. It does not know a natural language,
  ASD-STE100, UTF-8, the encoding of protobuf or `celaut.proto`, and it has no network.
  This reader is the base of the contract. A name that only our world knows (for
  example "NVIDIA", "x86-64", "the behavior of Linux") teaches it nothing.
- **The later civilization.** The people of the Earth, after a long middle age, find the
  bytes. They know how to read, to count and to build, and they know a natural language,
  but not our names, our companies or our machines. This reader can read a document in
  its natural language directly. It is not the base: what this reader needs, the alien
  also needs.

**The stone.** The base of the reader is one document: the stone. The schema of each
service names it by its id (`base` in `contract/descriptors/schemas/REASON.md`), so the
bibliography of a self-contained service holds it. The stone teaches, from the laws of
the universe only, all that a reader needs to read the other bytes of the service: to
count, the encoding of protobuf, a machine, the hash functions of the ids, the encoding
of text, the form of a formal, the words of ASD-STE100 and the units of the base. It
teaches by examples and by parallel texts, as the Rosetta Stone did, and never by a text
that the reader must already know. The bytes of the stone are a document (rule 3.13 of
`contract/descriptors/REASON.md`), so they do not depend on protobuf or on UTF-8. Their
form is the most primitive form that the reader can find. The stone teaches; the
documents that the schema names define. The stone must agree with them, and if it does
not, the documents are the reference.

**The entry is the structure.** The alien does not read a name to find the stone. It
finds the stone by its structure: the stone is the part of the bytes with the most
regular patterns. The encoding of protobuf also shows its structure without a schema
(tags, lengths, varints), so no text goes before the bytes of a service. The key `base`
is for a machine: a node follows its id and puts the stone in the bibliography, and the
id of the schema covers the stone. When the alien completes the stone, it reads the
formal of the schema, calculates the id of the stone and finds the same id in `base`.
This check shows that it reads the encoding, the text, the formal and the hash correctly.

**The test of the probe.** Can the alien read each formal of the service, and build a
machine that runs it, from the bytes of the service only? A term fails the test if its
meaning is not in the stone, in a descriptor or in a document of the bibliography of
the service. To identify a thing is not enough: a test that a machine passes does not
tell how to build that machine. A service that passes the test is self-contained. A
document in a natural language passes the test only in the words that the stone
teaches (rule 3.13 of `contract/descriptors/REASON.md`). The base of the reader is in
rule 3.11 of `contract/descriptors/REASON.md`.

**Rule 2.11. A synonym is a decision of a party that it can share.** Two formals with
different bytes can have one meaning: a fix of a typo, a new version of a document, a
formal that names a part with a new id. They are two descriptors (rule 2.2), and
nobody edits one into the other. A *synonym claim* says that the two have one meaning:
a party that implements one implements the other, and a value of one is a value of the
other, with no loss. A claim that one formal is a subset of the other is not a synonym
claim: it has its own opinion type, `descriptor-subset` (rule 2.5). A synonym is a
subset in the two directions.

- **Nothing changes in the bytes.** The id of a `Service` and of a `Signed` is of the
  bytes. A synonym changes what a party does with two formals, not the formals. So a message that holds the old formal and a message that holds the new formal
  work together, and the network does not split. A formal does not need to name the
  formal that it replaces (rule 2.6): a third party can make the claim, also after the
  fact.
- **A party keeps claims and classes.** A class is a set of descriptors that the party
  treats as one thing. A party builds its classes only from the claims that it accepts,
  and it keeps the claims, so that it can remove one and build the classes again. The
  relation is symmetric and transitive inside a party. One false claim joins two classes.
  The contract gives no rule for a claim that many publishers reject: each party decides,
  with the weight of the opinions, and it removes the claim if it decides so. A class
  needs no id on the wire. A claim holds the two descriptors in its own bibliography,
  and a party names each one by a `ref` (rule 2.9). The party compares them by
  structural equality (rule 2.5). The party MAY index its classes with a local hash. That
  hash is an implementation detail and not a part of the contract. The formals are in
  the bibliography, so a party can check a claim.
- **A derived claim needs no trust.** The formal B is the formal A with some references
  replaced, and each replaced reference is a synonym pair that the party accepts. The meaning
  of a formal is its text and the meaning of the ids that it names (rules 3.11 and 3.14
  of `contract/descriptors/REASON.md`), so the replacement cannot change it. A party
  checks it with the two formals. This is what stops the cascade: a fix of one formal
  makes a new formal of each formal that names it, and one claim for the fix gives the
  derived claims for all of them.
- **A declared claim needs trust.** It is the claim of a publisher with no derivation:
  a fix in the bytes of a leaf, or of a document. The reader weighs it by the
  reputation of the publisher and by the opinions against it. A new version of a
  document is a synonym only for the parts that a formal uses, and a claim cannot say
  which parts. So a publisher that sees a claim that is too wide gives a negative
  opinion against it. The contract has no other type of claim for a document.
- **A party shares claims with reputation.** The opinion type `descriptor-synonym` has
  the claim as an opinion: positive says that the two formals have one meaning,
  negative says that they do not. Any publisher can publish one, and a node learns the
  claims of its peers with the proofs that it already shares.
- **The risk is in the place.** Where an unknown formal can hurt the caller (rule 3.2),
  a party accepts a derived claim, or a declared claim that it checked itself. Where a
  wrong answer costs only a refusal, a claim with enough reputation can be enough.
  A party that accepts a wrong claim carries the risk (rule 2.5).

## 3. Lists

**Rule 3.1. Lists of formals have the same rules.** Every list of entries that a
formal identifies (`Policy`, `Quantity`, `Rate`, `Limit`: the formal of their
descriptor) has these rules: no two entries with the same formal (with the same scope, where the entry has one); the
sender sorts by formal bytes; the order has no meaning; an entry with an empty formal
is not valid. Any other list states its own rules: if its order has a meaning, and if
it can repeat an entry. In a message that has an id or a signature, a reader refuses
a list of formals that has a repeated formal. A reader does not refuse a list for its
order: two orders of one list are two ids, as with the bibliography (rule 2.9), and the
sender sorts so that a packer gets the same id from the same source. An order that has
a meaning is invalid only where a descriptor says so.

**Rule 3.2. The position decides what an unknown formal does, not the type.** The
position depends on who is bound:

- An entry is in a **requirement** for a reader when the entry binds that reader: the
  reader must do what it says, or the reader accepts what it says. A reader refuses
  an entry that it does not know. An old node never opens what an author closed (fail
  closed).
- An entry is in an **announcement** for a reader when the entry only informs that
  reader. A reader keeps an entry that it does not know, and does not use it. A node
  never refuses a peer because the peer knows more (fail open). A report and an
  answer are announcements.
- In both positions, a node can first look for a service that knows the formal
  (rule 1.6). It refuses or ignores only if it finds none, or does not want to look.

The contract states the position of each list for each reader. No type states it.

The rule applies to every party, not only to the node that runs a service. An offer
shows this. Its terms are in two lists, because the caller acts in two ways with no
need to read the formal (rule 3.4):

- A **condition** binds the caller (for example what the node does with the instance
  when its window closes). A caller that does not know a condition does not accept
  the offer.
- A **promise** binds the node (for example a bound on the growth of the price). A
  caller that does not know a promise ignores it. A promise never reduces what the
  caller gets.

The test: if the caller is better off when the term is absent, it is a condition. If
the caller is equal or worse off when it is absent, it is a promise.

The four amounts of `EstimatedCost` let a caller compare the offers of two nodes with
no knowledge of their terms. The node writes the conditions and the promises that it
keeps in the start movement of the instance, so that a caller can show them against
the node.

**Rule 3.3. One comparison rule.** For quantities: more is better. A thing that is
better when it is less is written as its inverse (a latency becomes a rate). Do not
add a direction flag per entry. A `Quantity` is only for a thing that a node compares
with "greater than or equal". A resource is also a thing that adds: the sum of the
values of the instances stays within the capacity. Any other requirement (an exact
value, a relative weight, a feature that is present or not) is a `Policy`, or it is
not in the contract.

**Rule 3.4. Two lists only when the node acts differently.** Make two lists (or two
messages) only if a node must treat the entries differently with no need to read the
formal: it adds one kind and only compares the other, or it charges one and not the
other. Resources and benchmarks are two lists for this reason. If the difference is
only a property, keep one list and put the property in the formal.

**Rule 3.5. Group by role in the place, not by thing.** One thing can have several
facts: an amount, a measured speed, a price. Do not put them in one object. Each place
of the contract needs only some roles: a requirement has an amount and a minimum
score, but no price; a request has only an amount (`ModifyServiceSystemResourcesInput`
has no benchmarks: a score is not a thing that an instance asks for); an announcement
has all three. An
object with all the roles has fields with no meaning in most places (rule 4.2). Also,
facts do not map one to one to things: a score can be about two resources, and a price
can be about an action and not a resource. So each role is its own list, each fact is
in one place, and a formal that is about another formal names it by a reference in
the bibliography (rule 2.9). In a `.descriptor` file, it names it by the authoring id
(rule 6.3). A reader that wants "everything about one thing" joins the lists by that
reference. That view is for the reader, not for the contract.

**Rule 3.6. An unknown field number follows rule 3.2.** Protobuf has its own unknown
thing: a field number. In a requirement, the reader refuses: a node does not run a
service that has a field that it does not know. In an announcement, the reader keeps
the field, and the signature covers it (rule 6.2). A node that only stores or
forwards a message keeps all its bytes. For a `Service`, this also keeps its id: the id
is a hash of all its bytes.

A writer can help a reader that does not know a field. For example, the body of a
`ChatMessage` also names the service of `ChatMessage.service`, for a reader that does
not know that field.

**Rule 3.7. A refusal names its cause.** When a node refuses because it does not know
a formal, the answer gives the descriptor of that formal, as the request gave it: in
a field of the answer, or in the details of the error status. Its tags and its prose
help the caller to look. Without this, the caller cannot try another node or
use rule 1.6. Apply it to every refusal where the cause is a formal.

**Rule 3.8. A list of key-value entries is a repeated message, not a map.**
`celaut.proto` has no protobuf `map` field. It has one message for each type of value
(`BytesKeyValue`, `DescriptorKeyValue`), in a `repeated` field. Protobuf does not fix
the order of the entries of a map on the wire: each implementation selects it. The id
of a service is a hash of the serialized `Service`, so two implementations, or two
runs, could write one service as two different sets of bytes, with two ids. A repeated
field keeps the order that it got, and the rules of the list give one order.

History: on the wire, a proto3 map is the same as `repeated Entry { key = 1; value =
2; }` at the same field number. So each field that changed from a map to a list kept
its number and its name. It still reads the bytes that a map wrote, and a node that
still declares the map reads it.

**Rule 3.9. A node announces its capacity for each architecture.** `Peer.resources`
has one `ArchitectureResources` for each architecture that the node runs, because the
resources are different for each architecture. The benchmarks show it most: the same
"1.0 core" is native silicon under one virtualizer and software emulation under
another. A peer uses these entries to judge a `Service.Workload` of a service: the
workload of a descendant can declare only resources, with no hash and no complete
service, so a peer cannot ask `GetServiceEstimatedCost` about it.

## 4. Fields

**Rule 4.1. The field name gives the meaning, not the place.** A comment like "the
location of this message tells if a value is a minimum or a maximum" shows a shape
that is wrong. Give each meaning its own named field.

**Rule 4.2. "Has no meaning here" is a defect.** If a comment says that a field has
no meaning in some place, or is not valid there, change the shape so that the field
cannot be written there.

**Rule 4.3. No magic values.** A value must not trigger an action that it does not
name ("CPU at 0 hibernates the instance"). An action is explicit. Absence and zero
are different: use explicit presence, and say what absence means.

**Rule 4.4. No closed enums for open sets.** An enum is correct only for a set that
is complete by logic (for example yes/no, or the two ends of a stream). If someone
can add a value later, the set is a formal.

**Rule 4.5. Delete, do not deprecate, while in alpha.** A field with no use is
removed. In alpha there is no compatibility to keep, so do not keep debt for it: a
removed field leaves no `reserved` line, and the field numbers of each message stay
compact (1 to n). After the contract is frozen, the contract does not change (rule
7.4).

**Rule 4.6. A field does not fix what a formal defines.** If a formal defines a
thing, no field and no comment of the contract can fix a property of that thing: its
size, its encoding, its unit. For example, a public key "as 64 hexadecimal
characters" fixes a size that only the signature scheme can define. A scheme with
larger keys then breaks the contract. The contract says only "the bytes that the
scheme defines". If the keys of a scheme are too large, the scheme (not the contract)
can define its public key as a digest of the full key.

**Rule 4.7. One message, one meaning.** Two RPCs do not share a message if a field has
a meaning in only one of them. A refusal is a status code or an explicit field, never
a special value of a field with another meaning (for example a token "REFUSED").

**Rule 4.8. A question about a thing sends the thing, if the two nodes would have to
agree how to make an id of it.** `LocateShare`
asks a node if it holds a network share. `ShareLocationRequest` holds the share: the
descriptor and the value of its domain, its name, and its variable with the value. The
node compares it by structure with its own shares. An id is a digest of those fields, so
two nodes must first agree on the fields, their order and encoding, the text of a formal
with references, and the hash algorithm. The contract does not need any of this: it
already says when two formals are equal (`FormalPart`). The request is larger, but the
documents of the domain are in its bibliography, so they can go as bee-rpc blocks that a
node that holds them does not receive again. The request does not hold all of
`Service.Network`: the protocol and the settings are not part of the identity of a share.
The privacy is the same, because a caller must know all these fields to calculate an id.

## 5. Text in the contract

**Rule 5.1. The contract does not name a member of an open set.** A comment and a
field name of the contract do not name a member of an open set (a resource, a
benchmark, a price, a policy value, a behavior, an algorithm). A comment can give a
member only after the words "for example", and the sentence must stay true when the
example is removed. A catalog of formals (their names and their bytes) is in the
descriptor files (`contract/descriptors/`), never in the comments of the contract. Search the
comments and the field names for such names when you review a change.

**Rule 5.2. One word, one meaning.** Do not use one word for two things (for example
"volatility" of a price and "volatility" of a score). Do not use two words for one
thing.

**Rule 5.3. Promise only what a node can check.** A node cannot guarantee a score
"for all the life" of an instance. It can say what it measured (a percentile) and
when it compares (at each placement). The contract states the honest form.

**Rule 5.4. A comment gives the rule, not the reason.** The comments of the `.proto`
files are a part of the schema (rule 1.8): each byte of a comment is in the identity
of every service and of every signed message. A change to a comment makes a new
schema, and a new id for every service. So a comment gives only what two parties must
agree on:

- what the field or the message holds, and its form;
- what a reader or a node does with it, and when;
- what an absent value or an empty list means;
- if the place is a requirement or an announcement (rule 3.2).

The reason for a design, the alternatives that were refused, the history, and the
consequences for later designs go in this file, not in a comment. A short example can
stay in a comment if the definition is less exact without it (rule 5.1). Do not put in
a comment a path or a module of an implementation, or the number of a rule of this
file: they can change, and a change of a comment changes the schema. A detached comment
(a comment with a blank line between it and the element) is also a part of the schema:
a note for developers goes in this file, not in a detached comment.

The test: **if a sentence of a comment changes, can two parties act in two ways?** If
yes, it is a rule and it stays. If no, it is a reason, and it goes in this file.

Decisions on the detached comments and the banners of `celaut.proto`:

- "The life of an instance" is the comment of the message `InstanceState`, which it
  describes alone.
- The NAMES block stays detached: it covers eight messages (`Hash`, `ServiceInstance`,
  `TokenMessage`, `Payment`, `StartReceipt`, `BalanceMovement`, `BalanceStatement`,
  `TunnelCheckpoint`) and no one of them owns it. The prose of `celaut-gateway` holds it.
- The section banners stay detached: each names a group of messages. They are in no
  descriptor.
- A cut of a sentence that tells a party what to do is a mistake. `GenerateDepositToken`
  keeps "the payer writes the token in its ledger transaction". The cut in `GetService`
  ("so the caller can send them to StartService") stays: the indices are the rule, the
  use is a consequence.

## 6. Numbers, signatures and hashes

**Rule 6.1. Exact numbers only.** Signed or hashed data has no floating-point
values. A ratio is two integers, or a quotient that the reader calculates, not a
fixed-point scale that the contract chooses. A signed or hashed message has no
`float`, `double` or signed integer field. A time, a period or a port is an unsigned
integer.

**Rule 6.2. A signature covers bytes, not a message.** A node signs the exact bytes
of a serialized message, in one envelope (`Signed`) for every signed message. A reader
verifies the bytes as they came, and never serializes a message again to verify it.
So a field that the reader does not know is covered by the signature, and a reader
can verify and forward it. A signature never covers a text that a node builds from
the fields by hand: each such text is one more format that two nodes must share. Only
a message that has an id (a `Service`, a `Filesystem`) needs a canonical encoding
(`docs/CANONICAL_ENCODING.md`).

**Rule 6.3. Text names a formal by its id.** Where a formal must appear in text
(JSON, logs, a CLI, a key in a configuration, a `.descriptor` file), use its id, never
its tags. The id is the authoring handle of the file (`contract/descriptors/REASON.md`,
rule 6.1), not an id on the wire. It is `<type>:<digest>`, both in lowercase
hexadecimal. The type is the
digest of the empty input, as in `Hash`. A short form is only for a
display.

**Rule 6.4. The contract never fixes a hash algorithm.** A field that holds a hash
says its type (`Hash`: the type and the value). A comment that tells
how a hash is calculated says "with the algorithm of its type", and never names an
algorithm except as an example. An implementation selects its algorithm (nodo uses
blake2b-256); that is a choice of the implementation, not of the contract.

**Rule 6.5. A signed message holds a hash of a credential, never the credential.** A
token and a client_id are credentials. A party can show a balance statement, a receipt
or a conversation to others, for example as evidence of a fault (`FaultEvidence`). So
where such a message names an account or an instance, it holds a hash with its own
prefix: `BalanceStatement.account_ref`, `BalanceMovement.instance_ref`,
`ChatEntry.client_ref`. The party that holds the credential can calculate the hash.

- The name of an execution in a receipt follows the same rule. The client has the
  token, so it can calculate the name. In a tunnel to a descendant, the caller has the
  instance_ref and not the token, so the name comes from the instance_ref.
- No signature covers `ServiceInstance.envs_salt`. So the holder of a start receipt can
  show `StartReceipt.envs_digest` to others and keep the values of the environment
  variables secret. Each wake has a receipt with the same salt as the first one, so
  that a party can compare the digests of all the processes of an instance.

**Rule 6.6. A history that a node signs is a hash chain.** The movements of an account
(`BalanceMovement.prev_hash`) and the entries of a conversation (`ChatEntry.prev_hash`)
make a chain: the hash of each one covers the one before it. So a movement that a
statement showed cannot change later, and a node cannot remove or add an entry in the
middle of a conversation without a break in the chain that a reader can see.

**Rule 6.7. An amount is a decimal text in MU.** `Amount.n` is a decimal integer in a
string, not an integer field, because a balance has no limit. MU has no value of its
own: `ContractRate` gives the value of MU for each payment contract. So a node can get
payments in an asset that is not ERG and keep one common scale. ERG is only the
contract whose rate is the peg, and another ledger declares its own rate. Nodo, on
Ergo, uses 1 MU for 1 nanoERG by default, but the operator can change that default. It
is not a definition of MU.

**Rule 6.8. The identity of a node is a key of its own, on no ledger.** The identity
is not a wallet. A wallet key is bound to what its ledger can verify and spend, so an
identity that is a wallet key can never be another thing. The node can change, add or
remove a wallet with no change to its name.

- One signature scheme for each `Peer`, so one public key. A second key is a second
  identity: it divides the reputation of the node, its deposits and the attribution of
  its payments in two. Signatures across the two keys cannot join them again, because
  a party that needs the link speaks only one of the two schemes. A key in a different
  role (the owner of a proof, the TLS key of each process) is not a second identity: it
  is a hierarchy with one root. A scheme that needs two keypairs (for example a hybrid
  of a classical and a post-quantum scheme) is one scheme, with one descriptor whose
  encoding holds both keys.
- `Peer.payment_contracts` is a list on purpose: it is a menu, and the payer selects
  one item from it.
- Nothing joins a node to a reputation proof on a ledger. On a ledger, the owner of a
  proof is a key of that ledger: on Ergo, R7 is the spending clause of the reputation
  contract (`INPUTS.exists { b.propositionBytes == SELF.R7[Coll[Byte]].get }`), so it
  can hold only an Ergo proposition. A join of the two (a signature of the wallet on
  the id of the node) was not necessary: an opinion about a node names the key of the
  node as its object, and each opinion has the weight of the proof that publishes it,
  as the ledger shows. A node that wants weight for its opinions publishes them on the
  ledger with its own proof. Its opinions off the ledger (a `ReputationProof`) have only
  the reputation of its key. Also, the join was a signature on a text that the node
  built by hand (rule 6.2).
- A fault report is an opinion of its own type (`celaut-node-fault`), not a negative
  opinion with a special amount: its type tells it from an opinion about how the node
  works, so a reader never reads a value to know what the opinion is.
- The signature of a `ReputationProof` covers `pow_nonce`, so a node that passes the
  proof on cannot change it.

**Rule 6.9. A change of identity is a statement of the two keys, in an optional
protocol.** A node that changes its key has a new `peer_id` and no reputation, because
the reputation of a node is held by the other nodes and not by the node itself (rule
6.8). The old key and the new key can state that one replaces the other:
`SuccessionStatement` (`extensions/succession.proto`), signed by each key in its own
`Signed` (rule 6.2), each one with its own scheme.

- **It is an extension (rule 2.8).** Two nodes work together with no succession, so it
  has its own file and its own branch, `celaut-succession`. It travels as bee-rpc, as the
  gateway does, because a `Signed` holds the documents of its scheme in its bibliography
  and the contract gives that no bound (rule 2.9): a succession between two ML-DSA-87 keys
  holds FIPS 204 and FIPS 202 twice. A reader sets its own bound on the size. A succession is
  one object, with the body of each `Signed` as a bee-rpc block and the documents of its
  scheme as blocks inside it, so that a node that holds them does not receive them again.
- **It moves nothing.** A succession is a fact that two keys state. The reputation of the
  old identity is held by each reader, so only each reader can decide to follow the
  succession, and what it moves. A reader that does not know a succession reads the new
  identity as a new node, with no error.
- **It has no time of signing.** `Signed` has no time, and a holder of the old key can
  write any value in a field of the statement. `not_before` is chosen by the signers. A
  reader uses the time at which it saw the succession, by its own clock, for each decision
  that needs a time.
- **One successor for each identity.** The statement has a `sequence`: a reader keeps the
  statement of the same two keys with the higher number. A statement with another new key
  is not a newer statement of the same succession, and a reader that holds one refuses it.
- **Its limit.** Two signatures prove that the two keys agree. They do not prove that the
  old key is in the hands of its owner: after a scheme is broken, anybody can sign as the
  old key. A node that changes its key after that is not protected by this rule.

## 7. Extension points

**Rule 7.1. An extension point is a list of formals in the correct place.** The
contract grows at the second level through lists such as `repeated Policy policies`
or `repeated Quantity`. A new extension point costs one field one time, and can save
many changes to the contract later.

**Rule 7.2. Add an extension point only for a known kind of change.** Add it when a
real case shows that the place will need behavior that the contract cannot know.
Do not add it "in case". A list that nobody uses is a cost: it needs rules, tests and
an answer for unknown entries.

**Rule 7.3. Extension points must agree with each other.** If a behavior is a
policy in one place, it must not be an enum value or a magic value in another place.
One concept has one form in the whole contract.

**Rule 7.4. Check the extension points before the freeze.** Rules 4.5 and 7.2 together
make a trap: a place that has no way to grow at the freeze can never get one. So,
before the freeze, check each message that holds a requirement: it must have a list of
`Policy`, or it must be a message that the node refuses when it has an unknown field
(rule 3.6). Check also each kind of change that is known to come (for example new
transports and new protocols on one port: rule 2.7). Here a known kind of change is
enough reason for an extension point; rule 7.2 forbids only an extension point for a
change that nobody expects. After the freeze, `celaut.proto` does not change: a change
is a new formal, or a new branch of a tree.

**Rule 7.5. The contract does not save bytes.** The contract does not use
dictionaries, references or other tricks to make a message smaller (for example a
layer by the id of a descriptor in place of the descriptor). The same bytes can repeat.
To compress or to remove repeated bytes in storage or on the wire is the work of a
layer above (for example the blocks of bee-rpc, which are not part of the protobuf).

The bibliography (rule 2.9) is not such a trick. It is the form of the graph of the
formals. A formal holds references to its parts, so the formals are a DAG. A flat list
of the nodes of a DAG, each one time, is the normal form of a graph. A tree of the same DAG (each descriptor with its
parts inside it) repeats each shared part at each path to it, so the tree grows
exponentially with the depth of the closure. Issue #697 measured it: to resolve each
term to ASD-STE100, the closure has approximately 20,000 descriptors (approximately
45 MB), a formal names approximately 5 ids, and a chain to the base has a depth of 14 to
18. Then the tree of one service is approximately 1 TB to 55 TB, much more than the
limit of one protobuf message (2 GiB), and its hash takes from 18 minutes to 4 months at
1 GB/s. The bibliography of the same service is approximately 45 MB. So the tree is not
a larger form of the same message: nobody can send it, hash it or check it. The place of
a descriptor still holds the full descriptor (not only its id), and a descriptor still
repeats in two places and in two messages. A writer can also repeat an entry in the
bibliography: it has no effect.

`Buffer.skip` in `buffer.proto` is a part of that layer: the receiver of a block tells
the sender that it holds the block already. It is a field of its own so that a reader
never confuses it with `block`, whose meaning on an inbound stream is already taken
(the start and the end of a block). A peer built before `skip` existed reads it as an
unknown field and ignores it. So a sender adds an empty `chunk` to the `Buffer` that
carries `skip`: such a peer then sees a chunk of zero bytes, and not a `Buffer` with no
field that it knows.

## 8. The process

Follow these steps for each change:

1. **Say the need** in one sentence, with no solution in it.
2. **Name the level** (rule 1.1). Apply the interoperability test, the future test
   and the elemental test (1.3, 1.4, 1.5). For a formal, ask how a node that does
   not know it can find an implementation (1.6).
3. **Look for a shape that exists** (`Policy`, `Quantity`, a list with the same
   rules). Use it again before you make a new one.
4. **Apply the tests** of sections 2 to 6 to the proposal.
5. **Write the best argument against the proposal.** If the argument is good, change
   the proposal. A proposal that has no counter-argument is not examined enough.
6. **Count.** Compare the contract before and after: fields, messages, enum values,
   the names of specific things in comments, and the keys of the layer formals that
   must be equal on both sides (they are part of the contract in practice: if one
   changes, old and new nodes stop to talk). A good change removes at least as much
   as it adds, or it moves content from the contract to the formals.
7. **Record what is open** in `contract/TODO.md`. A question that is not closed does
   not go into the proto as a decision.

## 9. Signs that a design is wrong

- A comment that says "has no meaning here", "not valid here" or "not used now".
- A comment that names a specific resource, price or behavior.
- A value that triggers an action (a magic zero).
- An enum that someone will want to extend.
- A formal that changes because of a behavior and not because of a meaning.
- The same concept in two forms (a policy in one place, an enum in another).
- A unit or a scale written in the contract.
- A property that all nodes need in all places to treat a whole list in one way, but
  that is only in the formal of each entry. (Then it is a structural difference: make
  two lists, rule 3.4.) A property that only matters for one behavior, which a node
  applies after it knows all the formals, can stay in the formal.
- A field or a comment that fixes a size, an encoding or a unit of a thing that a
  formal defines (rule 4.6).
- An unknown formal with no way to look for its implementation: no tags, no prose,
  or bytes that depend on the node that wrote them (rule 1.6).
- One object that holds every fact about a thing, with fields that most places do
  not use (rule 3.5).
- A variation of an elemental concept made into a second concept: two states for one
  "no process" (rule 1.5).
- An enum value or a field of an elemental concept that also says what the node
  does, when, or at what cost (rule 1.5).
- A signature over a text that a node builds from the fields by hand (rule 6.2).
- A hash algorithm named in a comment or a field name (rule 6.4).
- A `float` or a signed integer in a signed or hashed message (rule 6.1).
- A comment of a `.proto` file that explains why, gives the history, or names a path
  of an implementation or a rule of this file (rule 5.4).
- A refusal that gives only a text for a person, when its cause is a formal (rule
  3.7).
- A requirement with no list of `Policy` and no refusal of unknown fields (rule 7.4).
- A term of an offer that can hurt the caller in the list that the caller can ignore
  (rule 3.2).
- One address announced more than one time to give more protocols (rule 2.7).
- An optional protocol in `celaut.proto` (rule 2.8).
- A field or a reference whose only purpose is to make a message smaller (rule 7.5).
- A term whose meaning is only in the world of the writer: a name of a brand, of a
  product, of a program (rule 2.9). A service that names it is not self-contained.
- A formal that makes two formals with different bytes equal for all nodes: the identity
  is the bytes (rule 2.2), and a synonym is the decision of each party (rule 2.11).
- A descriptor that holds the descriptors that its formal names (a tree), a
  bibliography that a node changes when it stores or passes on the message, or a reader
  that refuses a message because of its bibliography (rule 2.9).
- A message that a third party reads, or that has an id, with no schema (rule 1.8). A
  schema in a message that goes only between two parties.
