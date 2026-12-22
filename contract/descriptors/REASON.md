# How to write a descriptor

This file has the rules to write the descriptors that `celaut.proto` uses. It is for a
person or an agent that must add a descriptor for nodo. Read `WRITING.md` for the method
that makes a formal that a reader can build. Read `contract/REASON.md` first:
it has the rules of the contract. This file applies them to the files of this folder.

## 1. What a descriptor is

**Rule 1.1. A descriptor is one thing of the second level.** The contract
(`celaut.proto`) holds mechanisms. A descriptor defines one thing that the contract does
not define: a resource, a benchmark, a price, a setting, a ledger, an architecture, a
protocol, a schema (REASON 1.2). A new thing is a new descriptor, never a change to the
contract.

**Rule 1.2. A file is one `celaut.Descriptor`.** A descriptor has three parts:

- `tags`: names, for a reader;
- `prose`: the text, for an implementer;
- `formal`: the definition that nodes compare. In a file, it is bytes. On the wire, it
  is a list of parts (rule 3.15).

A file names other descriptors by their ids. This is the authoring form: the id is a
handle that the writer of a file uses (rule 6.1). On the wire, the formal of a
`Descriptor` is a list of parts: text, and references (`ref`) to entries of the
bibliography of the message that holds it (REASON 2.9). A reference holds no digest.
Nodo builds the full bibliography, so that its services are self-contained, from the
ids of the formals of the message, with the files of this folder (`bibliography` in
`src/utils/descriptor_file.py`). It then converts each id to a reference (rule 3.15).

Every entry of the contract holds a `Descriptor`: a `Policy`, a `Quantity`, a `Rate` and
a `Limit` are a `Descriptor` plus a value (REASON 2.1). The value (and the scope of a
rate or a limit) is of each use, so it is never in the file.

**Rule 1.3. Only the formal is the identity.** Nodes compare two descriptors by
structural equality of their formals (REASON 2.2, rule 3.15). A change to the tags or
to the prose does not change the identity. A change to one byte of the text of the
formal, or to a descriptor that it names, makes a new descriptor.

**Rule 1.4. A published formal never changes.** A formal is published when a service,
a signed message or a node uses it outside this repository. Before the freeze of
`celaut.proto` (REASON 7.4), no formal is published. Edit the file of a formal in place,
then run `python -m src.utils.descriptor_file --cascade`: it replaces the old id of each
formal that changed since `HEAD` with its new id, in all the files. After the freeze, a
new meaning, a new version or a fix is a new file with a new formal (REASON 2.5, 2.6).
Do not edit the formal of a published file. A fix that does not change the meaning is a
new file too: a claim of synonym (REASON 2.11) lets the nodes treat the two formals as
one thing.

## 2. The file

**Rule 2.1. The path.** A file is `contract/descriptors/<folder>/<name>.descriptor`. The
name is the value of the line `name=` of its formal (rule 3.3). The folders follow the
uses: one folder for one place of `celaut.proto`, or for a group of places that take
the same descriptors (section 4). The folder of a descriptor is its place: its formal
has no `place=` line, and a node that reads a place takes the descriptors from the folder of
that place. (The line `place` of a class descriptor gives the places of the descriptors of
its class, not a place of the class descriptor.) A descriptor that is valid in two places has one file in each folder, with the
same bytes: it has one authoring id, so it is one formal. Each folder has a `REASON.md` that says what the
group is for, the places, the position of the list for each reader, the form of the
value, and what nodo does with it. A folder that holds descriptors gives the name of its
class in a line `Class: `<class>`.`. A folder that only holds folders has no such line.
The class descriptor of the class is `classes/<class>.descriptor` (section 4).

**Rule 2.2. The format.** UTF-8, with LF line ends only. The parts, in this order:

1. The first line: `tags:` and the tags, separated by commas. The line can have no
   tags. The first tag is the name.
2. The prose: all the lines after the first line and before the marker line. The
   empty lines at its start and at its end are not a part of it.
3. The marker line: the first line `=== formal`, alone on its line.
4. The formal: all the bytes after the marker line, up to the end of the file,
   without the last newline. The file ends with a newline. The formal of a document
   (rule 3.13) can hold any byte, also newlines at its end and the marker line.

Example:

```
tags: memory, ram

The memory of one instance, in bytes. It is a total for the instance, not per core.
The node reserves it and enforces it.

=== formal
class=<the id of classes/resource.descriptor>
measure=the most memory that the processes of the instance can hold at one time
name=memory
unit=byte
```

In the file, the line `class` holds the id of `classes/resource.descriptor` (rule 3.3):
`<type>:<digest>`, 129 characters. `INDEX.md` gives it.

`src/utils/descriptor_file.py` reads this format. It is the reference: if this text and
the reader do not agree, report it.

**Rule 2.3. The prose goes on the wire.** A writer copies the tags and the prose of the
file into the `Descriptor` that it sends, at its place or as an entry of the
bibliography of the message. They are also in the bytes of a `Service` that holds the
descriptor, so a change to the prose changes the id of a service packed after the
change. Send the full prose: the reader of the future (REASON 2.10) has no
other text.

## 3. The formal

**Rule 3.1. The form.** The formal is lines of `key=value` (except the formal of a
document, rule 3.13):

- one line for each key, with no repeated key;
- the lines sorted by the bytes of the key, ascending;
- a key is ASCII letters, digits, `_`, `-`, `.` and `+`; keys are compared by their bytes,
  so `a` and `A` are two keys (a key can hold a name of the contract, such as
  `Service.network`);
- no space around `=`; the value is the rest of the line, and it can contain `=`;
- no empty line, and no newline at the end.

**Rule 3.2. A list in a value** is items separated by `,` with no space. Sort the items
by their bytes, unless the formal says that the order has a meaning.

**Rule 3.3. Two keys are always necessary** (except in a document, rule 3.13, and in a
class descriptor, `classes/REASON.md`, which has no `class=` line).

- `class=`: the id of the class descriptor of the class of the descriptor (section 4).
  It is the id of the formal of `classes/<class>.descriptor`, where `<class>` is the
  class of the folder (rule 2.1). It is not the name of the class: a name is a label.
  The class descriptor gives the places and the meaning of the lines of the class, so it
  goes in the bibliography with the formal. The class is a property of the thing
  (REASON 2.4): the memory as a resource and the price of the memory are two things.
- `name=`: a short name, unique in its class. Without it, two descriptors with the same
  keys (for example two settings with `values=off,on`) are one formal.

The key of each line of a formal must be defined: by a line `line.<key>` of its class
descriptor (or `line.<first>` for a key with points), or by an entry of a lexicon of the
bibliography. A key that nothing defines has no meaning that a reader can find, so
`probe-check` gives the alert `undefined-key` (`classes/REASON.md`).

**Rule 3.4. The formal is complete.** A second implementer that reads only the formal
must get the same behavior as nodo. Remove the tags, the name and the prose: the formal
must be specific enough to say all that it needs. Put in the formal each fact that two
nodes must agree on: the unit, the form of the value, the default, how a node
measures or checks it. The places where it is valid are in its folder (rule 2.1) and in
its class descriptor (line `place`). The
prose gives context and examples, for a person. It does not define anything: a fact that only the prose says is not a fact of the
descriptor (rule 3.15).

**Rule 3.5. A property goes in the formal; a behavior does not** (REASON 2.4). "Memory
is in bytes and is a total" is a property. "Release the memory when the instance
hibernates" is a behavior: it is a setting of its own, in another descriptor.

**Rule 3.6. Units.** The formal of a thing with a number gives its unit (REASON 2.3). The
values of the contract are integers: select a unit that makes the values integers (for
example `unit=core/1000` for the CPU, not a fraction of a core). No floating-point
values. A ratio is two integers (REASON 6.1).

**Rule 3.7. A reference to another formal is its id in the file.** A descriptor that is
about another descriptor (a price of a resource, a benchmark of a device) names it in
its file by its authoring id, `<type>:<digest>` (rule 6.1), never by its name. The id
is in `INDEX.md`. Example: `of=<id of the formal of memory>`. On the wire, each such id
is a reference to an entry of the bibliography (rule 3.15). If the formal that you name
changes, your formal changes too: it is a new descriptor.

**Rule 3.8. A replacement names the old formal.** A descriptor that replaces another has
`replaces=<id of the old formal>`, and its formal says that a list with both is not
valid (REASON 2.6). Give it a new name, for example with `-v2` at the end.

**Rule 3.9. A hash algorithm is always named by its type.** The type is the digest of
the empty input, in lowercase hexadecimal (REASON 6.3, 6.4), for example
`hash.type=e3b0c442...b855` for SHA-256. Never name a hash algorithm by a name such as
"SHA-256" or "BLAKE2b", in the formal or in an id. A variant with another digest size,
a key, a salt or a personalization has another empty digest, so the type also fixes the
variant. A digest in a formal is an id, `<type>:<digest>`, also when another format
writes it in another way (for example the digest of a container image). This applies to
the file. On the wire, the id of a descriptor is a reference (rule 3.15), and a digest
of another thing stays text.

**Rule 3.10. No implementation in a formal.** No path of nodo, no name of a module, no key
of the configuration of nodo, no name of this project. A formal is for all
implementations.

**Rule 3.11. Each term of a formal resolves to a base.** A formal is for the reader of
the future (REASON 2.10): the alien. It shares only the laws of the universe with us,
and it has no network. It does not know a natural language, ASD-STE100, UTF-8, the
encoding of protobuf or `celaut.proto`. The stone teaches these things (REASON 2.10),
and the schema of the service names the stone (`base` in `schemas/REASON.md`). Each
term of a formal is one of these three:

1. a word or a name that the bibliography of the formal defines. The stone teaches the
   words of ASD-STE100 with their approved meaning. A lexicon (`lexicons/REASON.md`)
   defines the other words. It defines all the names too: a message, a field or an RPC
   of `celaut.proto`, a symbol of a specification, a constant of an ABI. A name is defined
   only by a key of a lexicon. The lexicon is in the bibliography of the formal, or in
   the bibliography of its class descriptor. A document gives the exact source of a
   thing. It defines no name. The public name in a line `refs` is the one other token
   that a formal can use (rule 3.13). It is a label for one id. It defines nothing;
2. a number with a unit of the base: bit, byte (8 bits) or second. The stone teaches
   these units. Write a larger unit as a multiple (1073741824 bytes, 3600 seconds);
3. the id of another descriptor. A document is a descriptor (rule 3.13): its formal is
   the bytes of the document and a reference to the stone. Give the part of the document
   that applies (for example a section), and how to read it: which rows, which columns,
   which tables, which symbols. A position alone is not enough.

Keep two things apart: the token of a name, and the thing that it names. Take the
token `AT_HWCAP`. The token is a key of the lexicon `linux-abi`. The lexicon says
which token the formal uses. The thing that `AT_HWCAP` names is an entry of the
auxiliary vector of the kernel. A document of the ABI gives that thing, and the formal
names the document by its id (rule 3.14). The lexicon does not replace the document.
The document does not define the token.

A formal does not name a lexicon that its class descriptor names. It gets the words and
the names of that lexicon through the class (`classes/REASON.md`).

The test: **can that reader find the meaning of each term of the formal in the
bibliography, and build a machine that does what the formal says?** If not, the formal
is not complete (rule 3.4): two implementers can read the same bytes in two ways, and
nothing finds it. A test that a machine passes (for example bits of CPUID) identifies
the machine, but does not tell how to build it: the formal also names the document that
defines the thing.

**Rule 3.12. A concept or a document.** Make a descriptor of `concepts/` for a term only
when the term has variants (so the variant is one leaf, and a change of it is a change
of one id), or when more than one descriptor uses it. For any other term, name the
document directly. A document is named only by its formal: the exact bytes and the
reference to the stone (rule 3.13). Its public name (for example "RFC 768") and its
version go in its tags and its prose. Its license notice goes in its prose (rule 3.13).
The document gives the exact source. It does not define the names that its text uses:
those names are keys of a lexicon.

The descriptors make a graph. A formal names its parts by references. The parts can be
shared. The graph is not the tree of the layers of an address (REASON 2.7). In that
tree, the children of a layer are alternatives. In a formal, the parts are all true
together. Nodes compare the formal that is in the place of the contract, and the parts
that it names, by structural equality (rule 3.15). The bibliography of a message holds
the descriptors of this graph (REASON 2.9).

**Rule 3.13. A document is a descriptor whose formal is the document.** The formal is
the exact bytes of the document (a specification, a file of the source of a program, a
program), then a reference to the stone. The reference names the stone and nothing
else (the alien does not know what a stone is). So the branch of the graph ends at the
stone (rule 3.12).

On the wire, the formal of a document is two parts:
`[text(the exact bytes of the document), ref(the stone)]`. In the file (authoring
form), the formal is the bytes of the document, then the id of the stone
(`<type>:<digest>`), with no new line before it and no line `refs`: a reference is
written in the same way in each formal. The converter of rule 3.15 reads the reference
at the end of a document by its fixed length (129 bytes) and changes it to the `ref`
part.

The formal is not `key=value` lines. It has no `class=` and no `name=` line. The
reader knows that it is a document from the formal that names it ("the rows of the
document <id>"). The bytes of the text are not read as a formal. Nodo does not follow
an id in the text of a document when it builds a bibliography.
The id of the stone is written by hand, and `tests/test_descriptor_files.py` checks it.

A document is written in a natural language, except the stone (REASON 2.10). The alien
knows only the words that the stone teaches: the words of ASD-STE100 (rule 3.11). A
document in English outside ASD-STE100, or in another natural language, is readable for
the later civilization but not for the alien: it does not pass the test of the probe,
and the contract accepts it. The words that the document itself uses need no
descriptor. The document defines no name. A formal that uses a name of the document has
the lexicon that defines it in its bibliography (rule 3.11).

If a document cites another document by its public name (for example "IEEE 754"), the
formal that names the first one also gives the id of the second one, in a line `refs`:
`<public name> is <id>`, separated by `;` and sorted. The public name in a line `refs`
is the one other token that a formal can use (rule 3.11). It is a label for one id. It
defines nothing. A line `refs` that is only an id names a descriptor with no public
name (the stone, above). Give only the names that the part that applies uses.

Any document can be a document, with any license. The prose of a document gives its
license notice: who holds the copyright, and the license, as the document gives them.
The contract does not decide if a party can keep or send a document: each node and each
operator decides it from the notice.

**Rule 3.14. A formal does not define a thing by its own name.** A formal that says
`chain=bitcoin` in the descriptor `bitcoin-mainnet`, or `spec=RFC9113` with no document,
names the thing: it does not define it. A reader that does not know the name learns
nothing, and two things with two names but the same definition have two formals for
nothing. Each name in a formal must resolve to what the thing is (rule 3.11):

- a value that identifies it with no name (for example the hash of the first block of a
  chain, or a number with a unit);
- the id of a document or of a concept that defines it (for example the rules of
  consensus of a chain, written as a concept, or the specification of a protocol). The
  names that these use are keys of a lexicon (rule 3.11);
- the facts, written in the formal.

The name of the thing stays in the tags and in the prose, for a person. A name that is
the only content of a line (`name=`, `network=mainnet`) is not a definition. The test:
**remove every tag, the name and the prose. Does the formal still say what the thing
is?** If not, it is not complete.

A document that explains a thing (for example a paper) is not always its definition. The
definition is what an implementation must do to agree with the others: the rules that a
node checks, written as facts (for example the layout of a block, the rule of the work,
the rule of the adjustment of the difficulty). Write these rules as concepts, and name the
paper as a document only for the reasons.

**Rule 3.15. The formal on the wire is a list of parts.** In a message, the formal of a
`Descriptor` is a list of parts (`FormalPart`). A part is a text (bytes) or a reference
(`ref`). A `ref` is an index into the bibliography of the artifact that holds the
`Descriptor` (REASON 2.9). A `ref` holds no digest of any hash algorithm. The writer of
the artifact selects the order of the bibliography, and the order has no meaning.

- **Conversion.** A tool converts a file to parts. In a document, the text is the exact
  bytes of the document, and the reference is the stone (rule 3.13). In a class
  descriptor and in any other formal, each id (64 hexadecimal characters, `:`, 64
  hexadecimal characters) becomes a `ref` part. The text around it stays text.
- **Normal form.** No part is an empty text. No two text parts are in a row: merge them.
  A reader rejects a list that is not in normal form.
- **Structural equality.** Two descriptors, each one in its own bibliography, are equal
  if and only if their lists have the same length. Then, part by part, a text and a
  text have equal bytes, or a `ref` and a `ref` name two descriptors that are equal
  (apply this rule to them). Any other pair is not equal. Tags and prose do not count.
- **Memo.** An implementation keeps a memo of the pairs that it already compared. So a
  shared part is compared one time. The fully expanded formal of a descriptor can be
  hundreds of megabytes, and the documents are most of it. So nobody compares or
  hashes it as one text.
- **Validation of an artifact.** Each `ref` is an index in the range of the
  bibliography. The graph of the references has no cycle (a depth-first search
  finds it). Each list is in normal form. A reader rejects an artifact that fails one
  of these checks.
- **Local hash.** A node can compute a hash of a descriptor to index it: the parts, with
  each `ref` replaced by the local hash of the descriptor that it names. This hash is
  an implementation detail. It is not in the contract, and no message holds it.

**Rule 3.16. Each message that holds a `Descriptor` has one bibliography.** A reference
indexes the bibliography of the message that holds the `Descriptor`, never the files of
the reader. The table gives that bibliography for each message.

| Message that holds the `Descriptor` | Its bibliography |
|---|---|
| `Service` and its parts | `Service.bibliography` |
| The content of a `Signed` (`Peer`, `EstimatedCost`, `StartReceipt`, `BalanceStatement`, `ReputationProof`, and the others) | `Signed.Body.bibliography` |
| `Payment` (sent to `Payable`) | `Payment.bibliography`. The payer chooses the order. The payee validates it and refuses the payment if it is not valid. |
| `BalanceStatementRequest`, `TunnelRequest`, `RecursionGuard`, `Configuration`, `ModifyServiceSystemResourcesInput`, `InstanceState`, `ServiceInstance`, `ResourceAvailability` | The field `bibliography` of the message. |
| The `Service.Network` that `ResolveNetwork` takes, and the `Service.Container` that `GetResourceAvailability` takes | `NetworkResolutionRequest.bibliography` and `ResourceAvailabilityRequest.bibliography`. Known gap: the code does not send these two messages yet. |
| `PoWRequired` | `PoWRequired.bibliography`. The node chooses the order. |
| `NetworkResolution`, the answer of `ResolveNetwork` | `NetworkResolution.bibliography` |
| `ConfigurationFile` | `ConfigurationFile.bibliography`. The `Configuration` and each `NetworkResolution` in it have their own. The setting that gives the file says if they are there. With `policies/container_init/config-file`, each one is empty: each `Descriptor` in the file is only its id (rule 6.1), and it has no reference. |

A reader never guesses a bibliography. A message with no bibliography has references that
no reader can resolve against the files of another node.

## 4. The classes and the folders

The class says in which places of the contract the descriptor is valid. The contract
says, for each place, if the list is a requirement or an announcement (REASON 3.2). A
node refuses a descriptor in a place of another class.

The tables give the name of each class. Each class, except `document` and `class`, has a
class descriptor `classes/<name>.descriptor` (`classes/REASON.md`). Its line `place`
gives the places. Its lines `line.<key>` give what each line of a formal of the class
means. The line `class` of a formal is the id of that class descriptor (rule 3.3).

The folders, by use:

| Folder | Class | Places |
| --- | --- | --- |
| `architectures/` | architecture | `Container.architecture`, `Peer.resources` |
| `architectures/devices/` | architecture | `Device.architecture`, `Peer.devices` |
| `quantities/resources/` | resource | every list of resources |
| `quantities/benchmarks/` | benchmark | every list of benchmarks |
| `policies/container_init/` | setting | `Container.Init.policies` |
| `policies/filesystem_root/` | setting | `Container.Filesystem.policies` of the root filesystem |
| `policies/filesystem_entry/` | setting | `Container.Filesystem.ItemBranch.policies` |
| `policies/api_slot/` | setting | `Service.Api.Slot.policies` |
| `policies/network/` | setting | `Service.Network.policies` |
| `policies/device/` | setting | `Device.policies` |
| `policies/configuration/` | setting | `Configuration.policies` |
| `balance_movements/` | movement-kind | `BalanceMovement.kind` |
| `policies/tunnel_request/` | setting | `TunnelRequest.policies` |
| `policies/balance_statement_request/` | setting | `BalanceStatementRequest.policies` |
| `policies/recursion_guard/` | setting | `RecursionGuard.policies` |
| `facts/architecture_resources/` | fact | `ArchitectureResources.facts` |
| `facts/start_receipt/` | fact | `StartReceipt.facts` |
| `facts/uri/` | fact | `Uri.facts` |
| `terms/conditions/` | condition | `conditions` of `EstimatedCost` and `Peer` |
| `terms/promises/` | promise | `promises` of `EstimatedCost` and `Peer` |
| `prices/node/` | rate | `Peer.rates` |
| `prices/service/` | rate | `Service.Api.Slot.rates` |
| `limits/` | limit | `Peer.limits` |
| `networks/` | domain | `Service.Network.domain` |
| `dependency_sources/` | source | `Workload.Dependency.sources` |
| `protocols/address/` | layer | `Layer.protocol`, `Service.Network.protocol` |
| `protocols/node_gateway/` | layer | `Container.node_protocol` |
| `contracts/payment/` | payment-protocol | `Contract.protocol` of a payment contract |
| `contracts/reputation/` | reputation-protocol | no place: the nodes that write and read reputation proofs on one ledger use it |
| `ledgers/` | ledger | `Contract.ledger` |
| `signatures/schemes/` | signature-scheme | `Signed.Body.scheme` |
| `opinion_types/` | opinion-type | `ReputationOpinion.type` |
| `fault_reasons/` | fault-reason | `FaultEvidence.reason` |
| `schemas/` | schema | `Service.schema`, `Signed.Body.context` |
| `environment_formats/` | format | `DescriptorKeyValue.value` of `Container.environment_variables` |
| `proof_of_work/` | proof-of-work | `PoWRequired.descriptor` |
| `concepts/` | concept | no place: only in the formal of another descriptor, by its id |
| `lexicons/` | lexicon | no place: only in the formal of another descriptor, by its id |
| `documents/` | document | no place: only in the formal of another descriptor, by its id |
| `classes/` | class | no place: only in the line `class` of another formal, by its id |

To add a folder, add a row here and write its `REASON.md`. A folder is a use, not a
kind of thing: the memory as a resource and the price of the memory are in two
folders.

What the formal of each class must give:

| Class | Entry | Places in `celaut.proto` | The formal must give |
| --- | --- | --- | --- |
| `resource` | `Quantity` | `Resources.at_init`, `Resources.at_most`, `ArchitectureResources.resources`, `StartReceipt.reserved`, `InstanceState.resources`, the resources of a request | `unit`, and how the node counts and enforces it (`measure`) |
| `benchmark` | `Quantity` | `Resources.benchmarks`, `ArchitectureResources.benchmarks` | `unit`, the statistic (`stat`: a mean or a percentile, with its window), and how the node measures it (`method`) |
| `rate` | `Rate` | `Peer.rates`, `Api.Slot.rates` | what is charged (`of`: the id of a resource, or an action), the unit of the base, and the meaning of the scope (`scope`, or `scope=none`). In `Api.Slot.rates`, also the meaning of the target (`target`): it selects the layer, so a formal does not name a protocol |
| `limit` | `Limit` | `Peer.limits` | `unit`, for whom (`per`: one client, or all), and the meaning of the scope |
| `setting` | `Policy` | the `policies` of `Api.Slot`, `Filesystem`, `ItemBranch`, `Init`, `Network`, `Device`, `Configuration`, `TunnelRequest`, `BalanceStatementRequest`, `RecursionGuard` | the form of the value, and the default when the setting is absent |
| `condition` | `Policy` | `conditions` of `EstimatedCost` and `Peer` | the form of the value. A condition binds the caller |
| `promise` | `Policy` | `promises` of `EstimatedCost` and `Peer` | the form of the value. A promise binds the node |
| `fact` | `Policy` | `ArchitectureResources.facts`, `StartReceipt.facts`, `Uri.facts` | the form of the value |
| `source` | `Policy` | `Dependency.sources` | the form of the value (the location) |
| `domain` | `Policy` | `Network.domain` | the form of the value, and how a node finds the members |
| `architecture` | `Descriptor` | `Container.architecture`, `Device.architecture`, `ArchitectureResources.architecture` | what the software programs against |
| `layer` | `Descriptor` | `Layer.protocol`, `Container.node_protocol`, `Network.protocol` | the protocol, and the value that selects it in its parent layer (REASON 2.7) |
| `schema` | `Descriptor` | `Service.schema`, `Signed.Body.context` | the type, the fields of its messages, the schemas of the types that they cite, the documents of its own messages, and their language (REASON 1.8) |
| `signature-scheme` | `Descriptor` | `Signed.Body.scheme` | the algorithm, the key form and the signature form |
| `ledger` | `Descriptor` | `Contract.ledger` | the network and its units, and nothing about a use of it |
| `payment-protocol` | `Descriptor` | `Contract.protocol` of a payment contract | the keys of `Contract.xattrs`, and the way to pay |
| `reputation-protocol` | (none) | no place: the nodes that write and read proofs on its ledger | the ledger (its id), the layout of a proof, how a box marks its opinion type, and how a box tells if it holds the content or its digest |
| `opinion-type` | `Descriptor` | `ReputationOpinion.type` | what the object is (`object`), what the opinion says about it (`about`), and the form of the content (`content`), which does not depend on a ledger |
| `movement-kind` | `Policy` | `BalanceMovement.kind` | what the movement means (`means`), the form of its value (`value`: lines `key=value` sorted by key), and the amount that the kind allows when it is not free (`amount`) |
| `fault-reason` | `Descriptor` | `FaultEvidence.reason` | which signed messages show the fault (`messages`), how a reader checks them (`check`), and the account and the movement of the fault (`place`) |
| `format` | `Descriptor` | `DescriptorKeyValue.value` (environment variables) | the form of the bytes |
| `proof-of-work` | `Descriptor` | `PoWRequired.descriptor` | the rule of the work, and the unit of the difficulty |
| `concept` | (none) | no place: only in another formal | what the term is, in terms of the base (rule 3.11), and its variant |
| `lexicon` | (none) | no place: only in another formal | one line `key=text` for each word or name that it teaches (`lexicons/REASON.md`) |
| `document` | (none) | no place: only in another formal | the exact bytes of the document, then the id of the stone (rule 3.13) |
| `class` | (none) | no place: only in the line `class` of another formal | the places of a descriptor of the class (`place`), and what each line of a formal of the class means (`line.<key>`), as `classes/REASON.md` gives |

To add a class, add a row here first, then write its class descriptor in `classes/`. A
class is a kind of place, not a kind of thing. The test reads the classes from the first
column of this table. A change to a class descriptor changes the id of each formal of
its class: run the cascade (rule 1.4).

**Rule 4.1. A resource adds, a benchmark compares.** A resource is consumed: the node
adds the values of its instances and keeps the sum within its capacity. A benchmark is
a score: the node compares it with "greater than or equal" and never adds it. Both
compare with "more is better": write a thing that is better when it is less as its
inverse (REASON 3.3). A requirement that is not "greater than or equal" (an exact value,
a feature that is present or not) is a `setting`, not a `Quantity`.

**Rule 4.2. A condition or a promise: the test.** If the caller is better off when the
term is absent, it is a condition. If the caller is equal or worse off when it is
absent, it is a promise (REASON 3.2).

**Rule 4.3. A setting in a requirement fails closed.** A node that does not know a
setting refuses the service. So give each setting a default for its absence that is
safe on an old node, and do not make a service need a setting without a reason.

## 5. The value

**Rule 5.1. The formal defines the value.** For a `Policy`, the formal gives the form of
`value` and what an empty value means. For a `Quantity` or a `Limit`, the value is an
integer in the unit of the formal. For a `Rate`, it is an `Amount` in MU for one unit
of the formal.

**Rule 5.2. Text values.** Use UTF-8. Write an integer in base 10 with the ASCII digits
`0` to `9` only, with no sign and no leading zero. A reader refuses an integer that has a
different character: a digit of a different script (`١٢`), a superscript (`²`), a space
or `_`. Write a list as in rule 3.2. Write a group of keys as `key=value` lines,
sorted by key, as the setting `share` does. A binary value is valid only when the formal
says so, and gives its form.

**Rule 5.3. One thing with many members: a formal and a value, where the place has a
value.** For example one fact "PCI model" with the value `10de:2330`, not one descriptor
for each model. One network kind with the chain in the value, not one descriptor for each
chain. Only a place with no value (a `Descriptor`: an architecture, a layer) needs one
descriptor for each member. Then the members share their keys, and only the key that
names the member changes.

## 6. Ids, index and tests

**Rule 6.1. The id.** The id of a descriptor is the authoring handle of a `.descriptor`
file: `<type>:<digest>`, with the type as the digest of the empty input (REASON 6.3).
It is the digest of the text of the file formal. Nodo uses blake2b-256. Another
algorithm gives another id for the same bytes, and both are valid. The contract defines
no id of a descriptor on the wire (rule 3.15). One setting uses the id outside the wire:
in the file of `policies/container_init/config-file`, each `Descriptor` is only its id,
and the formal of the setting gives its algorithm. A node can compute a local hash to index
descriptors (rule 3.15). That hash is not part of the contract.

**Rule 6.2. The index.** `INDEX.md` has two parts. The first part lists each file with
its tags and its id: it is generated, between two marker lines, so do not edit it.
After a change, run:

```
python -m src.utils.descriptor_file
```

The second part is the list of the descriptors that nodo needs and that have no file
yet, by folder, with where nodo implements each one today. When you write one, remove
it from that list.

**Rule 6.3. The tests.** `tests/test_descriptor_files.py` checks that each file follows
sections 2 and 3, that it is in a folder with a `REASON.md` and a class, that its
`class=` line is the id of the class descriptor of the class of its folder, that each
class descriptor has the form of `classes/REASON.md`, that each formal has the lines that
its class descriptor marks with `must:`, that the generated part of `INDEX.md` is
current, and that each id in a formal of a file is the id of a file of
`contract/descriptors/`, so that a bibliography can hold it and a service that uses it
can be self-contained (REASON 2.9). It also checks that the bibliography that nodo
builds for a set of formals holds each descriptor one time, in the order of the bytes
of the formals, and is closed. The code of nodo does not hold the bytes of a descriptor: it reads the file (the
contract is the reference, and the code follows it).

**Rule 6.4. The files that a script writes.** A person writes each descriptor file,
except three kinds. A script in `contract/scripts/` writes each of these, and a test checks
that the file holds what the script writes:

- `documents/stone.descriptor`: `contract/scripts/stone.py` (`tests/test_stone.py`).
- `protocols/address/celaut-gateway.descriptor`: `contract/scripts/gateway.py`, from
  `celaut.proto` and `contract/scripts/celaut-gateway.head`
  (`tests/test_gateway_descriptor.py`).
- `schemas/*.descriptor` and the extracts of the `.proto` files in `documents/`
  (`*-proto-*`): `contract/scripts/schemas.py`, from `celaut.proto` and
  `contract/extensions/*.proto` (`tests/test_schema_files.py`).

Do not edit these files. Change the sources and run the script from the root of the
repository (`python -m contract.scripts.stone`, `python -m contract.scripts.gateway`,
`python -m contract.scripts.schemas`). After `schemas`, run
`python -m src.utils.descriptor_file --cascade`.

## 7. The process

Do these steps for each new descriptor:

1. Find the place in `celaut.proto` where the descriptor goes. If there is no place,
   stop: a new place is a change to the contract (`contract/REASON.md`, section 8).
2. Read the comment of that place. Find if the list is a requirement or an
   announcement for each reader, and what an absent entry means.
3. Select the folder and its class (section 4). Read the `REASON.md` of the folder.
   Check rule 4.1 or rule 4.2 if they apply.
4. Look in `INDEX.md` and in the folder for a descriptor of the same thing. Use it if
   it exists. Do not make a second formal for one thing.
5. Write the formal (section 3): `class` (the id of the class descriptor of the
   folder), `name`, the unit, the form of the value, the default, the references by id.
   Give each line that the class descriptor marks with `must:`. Ask: can a second
   implementer get the same behavior from it?
   Then do the check of rule 3.11. Make a list of each term of the formal. Mark each
   term as one of these: a word of ASD-STE100, a word or a name that a lexicon of the
   bibliography defines, a number with a unit of the base, or the id of a descriptor.
   A name comes from a lexicon only. Look for it in the lexicons of the bibliography,
   the class descriptor included. If no lexicon defines it, add it as a key of the
   lexicon of its domain (`lexicons/REASON.md`). Do not name a lexicon that the class
   descriptor already names.
   A thing that the formal needs is a different question. If it has no descriptor,
   make a descriptor or a document for it (rule 3.12). If no document gives it, record
   the gap in `TODO.md`. A document does not define the name of the thing.
   Do not leave an undefined term in the formal.
6. Write the tags and the prose. In the prose, give the context: what the thing is, an
   example of the value, what an absent entry means, and who is bound. Each fact that the
   behavior needs is already in the formal: the prose does not add one.
7. Save the file at `<folder>/<name>.descriptor`. Remove the item from the second part
   of `INDEX.md`.
8. Run `python -m src.utils.descriptor_file`, then the tests.

## 8. Signs that a descriptor is wrong

- Two descriptors for one thing, or one descriptor for two things.
- A number with no unit, or a unit that gives fractions.
- A behavior in the formal of a property.
- A name or a path of nodo in the formal.
- A reference to another descriptor by its name or its tags, not by its id.
- A hash algorithm named by a name, not by the digest of the empty input.
- A term that is not a word of ASD-STE100, a word or a name that a lexicon defines, a
  number with a unit of the base, or an id (rule 3.11).
- A formal that defines a thing by its own name (rule 3.14).
- A formal that only nodo can read: its meaning is in the code, not in the text.
- A fact that only the prose says: remove the tags, the name and the prose, and the
  formal is not enough to get the same behavior (rules 3.4 and 3.14).
- A term that names a thing of our world (a brand, a product, a program, "the
  behavior of Linux") with no descriptor or document in the bibliography that gives
  the thing, or with no lexicon key for its name (rule 3.11).
- An id of bytes that no file of this folder holds: a bibliography cannot hold them, so
  a service that names it cannot be self-contained.
- A descriptor for each member of a group, in a place that has a value.
