# Pending: the redesign of celaut.proto

This file records what is still to do for the redesign of `celaut.proto`. The proto is
the reference for what is decided: its comments give each rule, and `contract/REASON.md`
gives the reasons. The history of each decision is in git. The code (Python, Rust TUI),
the generated `*_pb2.py` files, the tests and `compat.json` do not follow the proto
yet. Remove this file when the code follows the proto.

## 1. Decisions that are still open

**Descriptor synonyms** (REASON 2.11, `opinion_types/descriptor-synonym`). The rule and the
opinion type are written. These points are open:

- **A document.** A new version of a document is a synonym only for the parts that a
  formal uses. A claim has no way to say which part. Decide if a document needs a type of
  claim of its own, or if a publisher only gives a negative opinion against a claim that
  is too wide.
- **A subset.** A node also needs "the formal A is a subset of the formal B" (REASON 2.5),
  for example a gateway layer that is a subset of the layer of the node. It is a second
  type of opinion, with its own direction. Write it when a use needs it.
- **The service of a pair.** REASON 2.11 allows a service that answers "equal" or "not
  equal" for two formals. Its formal (the input and the output) is not written. It needs
  the binding of rule 1.6.
- **A class that grows by mistake.** One false claim joins two classes. A node keeps the
  claims, so that it can remove one. Decide if the contract gives a rule for a claim that
  many publishers reject (a negative opinion with weight), or if it stays a decision of
  each node.
- **A box on Ergo.** A box holds 4096 bytes at most. A claim has two ids (about 260
  bytes), and a derivation adds about 130 bytes for each pair. A derivation of more than
  about 28 pairs does not fit. The protocol `ergo-reputation-proof` must give the mark of
  the type `descriptor-synonym`, and say what a box does with a longer derivation (for
  example: only the claim without the derivation, which a reader can build again).
- **The code of nodo.** Nodo has no store of claims and no classes. It must read the
  opinions of this type, keep the claims, build the classes, and use them where it
  compares formals by their bytes: the match of the architectures and of the requirements
  (REASON 2.5), with the risk of each place (REASON 2.11).

## 2. The descriptors to write

The rules are in `contract/descriptors/REASON.md` and in the `REASON.md` of each folder.
The list of the descriptors that nodo needs, with where nodo implements each one
today, is the second part of `contract/descriptors/INDEX.md`. It is the work for the
agents that write the descriptors.

These descriptors do not pass the test of the probe yet (REASON 2.10, rule 3.11 of
`contract/descriptors/REASON.md`). Each one needs a document, with its license notice
(rule 3.13):

- **The instruction sets** (`concepts/x86-64-v1`, `concepts/armv8.0-a`). The bits of
  CPUID and of AT_HWCAP identify a processor, but do not define its instructions. The
  manuals of the makers define them.
- **The behavior of the system calls** (`concepts/linux-syscalls-x86-64`,
  `concepts/linux-syscalls-aarch64`). The line `behavior=` names "the behavior of Linux
  6.12". The source of Linux (GPL-2.0) can be a document, but it is large: find the
  smallest document that defines the behavior.
- **The tool of the benchmarks** (the six files of `quantities/benchmarks/`, the set
  `NOT_IN_BIBLIOGRAPHY` of `tests/test_descriptor_files.py`). They name a container
  image of busybox by the digest of its image index, and no file holds those bytes.
  Name a static binary of busybox (GPL-2.0) as a document.
- **The identity of a PCI or a USB model** (`concepts/pci-function-id`,
  `concepts/usb-device-id`). "Configuration space" and "device descriptor" are terms of
  the specifications of PCI-SIG and USB-IF.
- **The reputation protocol on Ergo** (`contracts/reputation/ergo-reputation-proof`).
  Its formal uses terms of Ergo (ErgoTree, `Coll[Byte]`, propositionBytes, data input,
  creation height) and of secp256k1 (SEC compressed form), with no document in the
  bibliography. It names the script of a type box by its id, and no file holds the
  bytes of that script (the set `NOT_IN_BIBLIOGRAPHY` of
  `tests/test_descriptor_files.py`). The ledger `ergo-mainnet` and the payment
  protocol `ergo-p2pk` have the same gap of terms.

## 3. Facts of nodo today that the implementation must change

The inventory of the code (November 2026) found these. Each one is a change of the
code, not of the contract.

- **Formal bytes.** Outside the layers of an address, the ledgers, the signature
  scheme and the proof of work, the code has formal bytes only for the six settings of
  `src/utils/policies.py`. The architectures, the resources, the benchmarks, the
  rates, the terms, the networks and the facts are tags, keys of `service.json` or
  keys of the configuration.
- **The code holds the bytes of descriptors.** `src/utils/policies.py`,
  `src/utils/ledger_descriptors.py`, `src/identity/transport_stack.py` (the layers and
  the gateway), `src/identity/node_identity.py` (the signature scheme) and
  `src/utils/shared_filesystems.py` build the formals, the tags and the prose of the
  settings, the payment protocols, the ledgers, the layers and the signature scheme
  from constants. The files of `contract/descriptors/` are the contract: the code must
  read them (for example `policies.make`) and hold no copy. The files differ from the
  old bytes: each has `class=` and `name=`, the layers hold no `schema.*` lines, and
  the layer `celaut-gateway` has no file yet (part 2 of `INDEX.md`).
- **`scarcity_max_multiplier` is sent in `Peer.rates`.** It is a promise, not a
  price.
- **The announced rates are truncated.** The configuration is in MU for each hour,
  the announcement is in MU for each second (`hour // 3600`), and the charge uses the
  price for each hour. Select units for the rate formals that give exact integers.
- **`Peer.limits` is never written.** nodo enforces its limits with keys of its
  configuration only. A caller cannot know them.
- **The facts `kernel` and `devices` of the start receipt are always empty**
  (`src/gateway/launcher/local_execution/local_execution.py:614`).
- **`node_protocol_stack`.** The node checks only the tag `celaut-gateway`
  (`src/virtualizers/microvm/rootfs.py:445-459`). The subset check is a TODO there.
  The packer writes the full gateway stack when `service.json` has `uses_gateway`.
- **Architectures** are matched by tag (`src/virtualizers/architecture.py:45-65`),
  and the configuration flag `TRUST_METADATA_ARCHITECTURE` reads tags from `Metadata`,
  which the proto removed. The node must announce each architecture that it can run,
  also the more general ones (for example `linux-arm64` and `linux-arm64-any-page`),
  and the packer must write the most general one that the binaries meet
  (`contract/descriptors/architectures/REASON.md`).
- **Benchmarks** are one run at the start of the node, with no statistic. The rule
  "use the score of the next larger working set" is removed: a node that did not
  measure a working set refuses, or measures it. A node measures again at a period
  that the operator sets, and announces a percentile only with enough measures (low
  priority, REASON 1.7).
- **CPU** is two numbers today (`cpu_quota`, `cpu_period`). The formal is one
  integer: thousandths of a core.
- **PR #649** (devices with VFIO, attach at the start only). Its tags
  `pci:<vendor>:<device>+<alg>:<hash>` become an architecture formal (the family that
  the software needs), a model fact, and the setting of the guest kernel. The price
  and the receipt read the model fact. A device benchmark that the node did not
  measure refuses. The receipt fields of its proto diff become `facts`. The PR writes
  the formals of `architectures/devices/` for the families that it can attach and
  test: one for each member (for example one for each CUDA compute capability).
- **The bibliography.** The code sends no `Service.bibliography` and no
  `Signed.Body.bibliography`, and does not read them. The packer and each writer of a
  signed message must build the full bibliography, so that the message is
  self-contained (REASON 2.9): `bibliography` of `src/utils/descriptor_file.py` gives
  the files of the closure, each one time, in the order of the bytes of the formals.
  That fixed order is a choice of nodo, for reproducible builds: the same source gives
  the same id. A reader uses the bibliography as a source of descriptors, with what it
  already knows, and never refuses a message because of it. The bibliography is a part
  of the id of a service, so the id of each service changes when the packer adds it.
- **Schemas.** `src/identity/protocol_schema.py` writes a schema as lines of
  structure (`schema.<name>=<num>:<cardinality>:<type>,...`), and the formal of
  `celaut-gateway` holds them. A schema names the `.proto` files as documents
  (REASON 1.8). The lines of structure can stay only as the check of a reader that
  decides that two schemas agree (REASON 2.5).
- **The configuration file.** The node always writes the ConfigurationFile to
  `/__config__` (`src/virtualizers/microvm/rootfs.py:41-44`). It must write it only when
  the service has the setting `policies/container_init/config-file`, at the path of its
  value, and encode it in the schema of the service. The packer must write the setting
  `config-file` with the value `/__config__` for each service that reads the
  configuration (for example each service with `uses_gateway`).
- **Reputation proofs.** The code builds the Ergo reputation ledger as the network plus
  the layout of a proof plus the two type token ids of its configuration
  (`src/utils/ledger_descriptors.py:184-249`, keys `ledgers.ergo.reputation.*_TYPE_NFT_ID`).
  It must use the protocol `contracts/reputation/ergo-reputation-proof`, which gives the
  layout and the token id of each opinion type. `ReputationOpinion.type` is a
  `Descriptor` of `opinion_types/`, not a token id: the code maps it to R4 with the
  protocol, and back. The two configuration keys go away.
- **No owner attestation and no `ledger_proofs`** (REASON 6.8). Remove the owner
  attestation and the pointers to proofs on ledgers: `ReputationProof.ledger_proofs`
  (`src/reputation_system/offchain_proof.py`), `src/reputation_system/proof_attestation.py`,
  `attestation_payload` (`src/identity/node_identity.py`), the xattrs `owner_public_key`
  and `owner_signature` (`src/utils/contract_xattrs.py`), `manager.validate_reputation_proof`,
  `proof_validation.explain_contract_ledger`, the command `verify_reputation`, and the
  text of `docs/CONCEPTS.md` and `docs/ERGO.md` about them.
- **R5 and the object of an opinion.** The code writes R5 with `_id_bytes`
  (`src/reputation_system/contracts/ergo/transaction.py:50-70`): the bytes of base 16
  digits if the object looks like them, else UTF-8. Two objects can then give the same
  R5 ("ab" and "6162"). R5 must hold the bytes of the object, as the opinion type gives
  them, with no change: remove `_looks_like_hex` and `_id_bytes`, make
  `ReputationOpinion.object` bytes, and compare bytes when the code reads R5
  (`opinions.py`, `peers.py`, `proof_validation.py`, `utils.py`). The boxes of
  `celaut-node` on the chain already hold the raw bytes, so they do not change. A
  `plain-text` box whose text looked like base 16 digits reads as other text. The web
  application of reputation-systems uses the same rule (`hexOrUtf8ToBytes`): see
  section 7.
- **Fault reports.** The code writes a fault as an opinion of the type `celaut-node`
  with amount 0, a JSON content (`{"reason", "account_ref", "seq"}`) and, only when it
  has a proof, a `FaultEvidence` with a text reason and the `accused`
  (`src/reputation_system/offchain_proof.py:295-330`). On Ergo it writes a box of 1
  token with the reason and the digest of the evidence in R9
  (`add_fault_boxes`, `src/reputation_system/contracts/ergo/transaction.py:169-191`). It
  must follow `opinion_types/celaut-node-fault`: the type `celaut-node-fault`, amount
  1, the content as four lines of key=value, a `FaultEvidence` in each fault with the
  full descriptor of the reason (`fault_reasons/`), and R9 equal to the content. The
  reasons become descriptors (`src/reputation_system/reasons.py`, `fault_proofs.py`).
- **A setting of the node to publish faults on a ledger.** Add a key of the
  configuration (for example `reputation.PUBLISH_FAULTS_ON_LEDGER`, true by default).
  When it is false, the node puts its fault reports only in its `ReputationProof`, and
  `add_fault_boxes` adds no box.
- **The box about the node itself, and the discovery of peers on a ledger.** The code
  publishes an opinion about the node itself with its `Peer` as JSON in R9, or the text
  "No IP available." (`_self_network_data`,
  `src/reputation_system/contracts/ergo/transaction.py:234`), and finds peers from these
  boxes (`src/reputation_system/contracts/ergo/peers.py`). R9 is now the content of the
  opinion only. The node must publish a locator (`opinion_types/celaut-node-locator`)
  for each address of its gateway, and find peers from the locators of any publisher:
  it connects, asks `GetPeerInfo`, and accepts the `Peer` only if its signer is the
  object of the locator.
- **Networks are selected by their domain, not by a tag.** `src/manager/networks.py`
  resolves a network by tag, and `LEDGERS_WITHOUT_URIS = ("bitcoin",)` (line 149) skips
  the tag `bitcoin`. A ledger is not a network of the service: no domain descriptor
  `bitcoin` exists, so a node that does not know the domain of a network refuses the
  service (REASON 1.6). Remove `LEDGERS_WITHOUT_URIS` and select the network by the
  formal of its domain (`networks/`).
- **A packer can keep only the formal at the place of a descriptor** (REASON 2.9). With
  one policy on each of 60,000 entries, the full descriptor at each place costs
  approximately 72 MB; only the formal at each place and the full descriptor one time in
  the bibliography costs approximately 2 MB (#697). The packer should do this for a
  descriptor that repeats at many places (for example the policies of the entries of a
  filesystem).
- **`TunnelRequest.slot`** is still a decimal text: it is not signed.
- **The proof of work of `GenerateClient`** sends a line of pseudo-code as its formal
  (`src/gateway/client_pow.py:52`). It must send the formal of
  `proof_of_work/blake2b-trailing-zeros.descriptor`.
- **A network share** names its network by its tag, and its id is sha256 over the tag
  (`src/utils/shared_filesystems.py:397-433`). The code must follow
  `policies/filesystem_entry/share`: the key `network` is the position of the network
  in `Service.network`, and the id is a SHA-256 over the bytes of the domain, as the
  formal says (key `share_id.network`).
- **The packer writes the setting `notice` by default** (`src/utils/notice.py:120`).
  It must write it only when the author asks for it: a setting fails closed, and a
  service works with no notice.
- **A proof-of-work network keeps the `pow.*` keys that it does not know**, and does
  not enforce them (`src/manager/pow_networks.py`). It must refuse them, as the formal
  `networks/proof-of-work` says.

## 4. Known state of the branch

- `celaut_pb2.py` is not generated from the new proto, so the code builds the old
  messages.
- `tests/identity/test_protocol_doc.py` fails: `celaut_doc.binpb` is not generated
  from the new proto.
- Ten other tests fail on this branch for reasons outside this work (install, help,
  pricing, observe, update manifest).

## 5. Implementation stages

The contract is complete before nodo implements all of it (REASON 1.7).

1. Proto (draft done), and the core descriptors in `contract/descriptors/`.
2. The `Signed` envelope in nodo, the TUI and the Peer on the ledger. Remove the
   digest keys from the layer formal.
3. The tree of layers: announce it, find a path in it by exact bytes, and the subset
   check of `node_protocol_stack`. Move Chat and Observe to their own gRPC services.
4. Terms: pricing, schedule, receipts, balance movements.
5. Resources: cgroups and the virtual machine from the formals.
6. Placement: availability, benchmarks, devices.
7. CLI, TUI, docs and `compat.json`.

## 6. Work on the `.proto` files before the freeze

- Before the freeze, check again that each comment added to the `.proto` files after
  the move of the reasons to `contract/REASON.md` follows REASON 5.4. Use the same test
  ("if this sentence changes, can two parties act in two ways?"), and the same check:
  the descriptor set compiled with `--include_imports` and without
  `--include_source_info` (`celaut.proto`, `extensions/observe.proto`,
  `extensions/chat.proto`) must be equal byte for byte (`cmp`) before and after the
  change. Without `--include_imports`, the set does not hold `buffer.proto`.

## 7. Work in other repositories

Each item must be done before the code of nodo follows the contract.

- **The comments of `buffer.proto` in bee-rpc.** `contract/buffer.proto` is a copy of the
  file of bee-rpc. Its comments changed here (REASON 5.4), and the same change is in two
  pull requests. Merge them in this order:
  1. bee-rpc-protocol/bee-rpc-over-grpc-py#14
     (https://github.com/bee-rpc-protocol/bee-rpc-over-grpc-py/pull/14);
  2. bee-rpc-protocol/bee-rpc-over-grpc-rs#22
     (https://github.com/bee-rpc-protocol/bee-rpc-over-grpc-rs/pull/22). Its
     `crates/bee-rpc/protos/SOURCE` names the commit of the first pull request.

  Then the copies are equal again (the copy here has no newline at its end, as the
  files of bee-rpc), and nodo can require the new version of bee-rpc-over-grpc-py (`bash/requirements.txt`).
- **The token of the type `celaut-node-fault` on Ergo.** A fault report on Ergo needs a
  type token of its own, as `celaut-node` and `plain-text` have. Mint it (a type box,
  as `contract.type_box` of `contracts/reputation/ergo-reputation-proof` says), then add
  the type to the line `types` of that protocol. Until then, a node does not put fault
  reports on Ergo.
- **The token of the type `celaut-node-locator` on Ergo.** As for `celaut-node-fault`:
  mint its type token, then add the type to the line `types` of
  `contracts/reputation/ergo-reputation-proof`. Until then, a node does not publish
  locators on Ergo.
- **The encoding of R5 in reputation-systems.** The web application encodes the object
  of an opinion with `hexOrUtf8ToBytes`: the bytes of base 16 digits if the text looks
  like them, else UTF-8. So two objects can have the same R5. The protocol
  `contracts/reputation/ergo-reputation-proof` says that R5 holds the bytes of the
  object with no change. Issue: reputation-systems/reputation-system#19
  (https://github.com/reputation-systems/reputation-system/issues/19).

