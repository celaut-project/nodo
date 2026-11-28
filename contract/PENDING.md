# Pending: the redesign of celaut.proto

This file records what is still to do for the redesign of `celaut.proto`. The proto is
the reference for what is decided: its comments give each rule, and `contract/REASON.md`
gives the reasons. The history of each decision is in git. The code (Python, Rust TUI),
the generated `*_pb2.py` files, the tests and `compat.json` do not follow the proto
yet. Remove this file when the code follows the proto.

## 1. Decisions that are still open

- **The ledger tag `bitcoin` as a network with no addresses**
  (`src/manager/networks.py:149`). Decide if it is still necessary.
- **What R9 of the box about the publisher itself holds.** The code writes the old
  `Peer` as protobuf JSON, with its signature in it, an unsigned `Peer` if it cannot
  sign, or the text "No IP available." (`_self_network_data`,
  `src/reputation_system/contracts/ergo/transaction.py:234`). The new contract has only the
  `Signed` form of a `Peer`. Decide what this box holds. A new input: a `Signed` `Peer`
  now holds in `Signed.Body.bibliography` the descriptors that the formals of its schema,
  of its scheme and of each descriptor of the `Peer` name, at all depths (REASON 2.9).
  The signature covers the bibliography, so a box cannot hold the signed `Peer` without
  it. An Ergo box holds at most 4096 bytes. So the size of a `Signed` `Peer` with its
  bibliography is a part of this decision.
- **The owner attestation signs a text that the node makes by hand**
  ("celaut-ledger-attestation:" and the peer_id; REASON 6.2). The new contract has no
  type for it. See "ledger attestation" in part 2 of `contract/descriptors/INDEX.md`.

- **How the reader of the test of the probe reads a document** (REASON 2.9, rule 3.13 of
  `contract/descriptors/REASON.md`). The reader finds the document in the bibliography
  of the message by its id. But a document names other documents by their public names
  (for example "IEEE 754"), and uses terms that it does not define. Two proposals: (a)
  the formal that names a document also gives a glossary, which joins each name and term
  of the part that it uses to an id; (b) the base of the reader of a document is the
  language of the document (for example English), not only ASD-STE100. Also, the formal
  must say how to read the part that applies, not only where it is. Also, a reader knows
  that an entry of the bibliography is a document only from the formal that names it
  (rule 3.13 of `contract/descriptors/REASON.md`). A reader that does not know that
  formal cannot tell if the bytes of the entry hold ids of the closure, so it cannot
  check that the bibliography is exactly the closure. Decide how a reader knows a
  document from its entry.
- **Only the formal or the id at the place of a descriptor** (the second step of
  celaut-project/nodo#697). Today the place of a descriptor (`Policy.descriptor`,
  `Service.schema`, ...) holds the full descriptor, and the bibliography holds the
  descriptors that its formal names. The proposal: the place holds only the formal (or
  only the id), and the tags and the prose are only in the bibliography. With one
  policy on each of 60,000 entries of a filesystem, the issue measures approximately
  +72 MB today and approximately +2 MB with this change. Decide if the contract does it
  (REASON 7.5).

## 2. The descriptors to write

The rules are in `contract/descriptors/REASON.md` and in the `REASON.md` of each folder.
The list of the descriptors that nodo needs, with where nodo implements each one
today, is the second part of `contract/descriptors/INDEX.md`. It is the work for the
agents that write the descriptors.

These descriptors do not pass the test of the probe yet (REASON 2.9, rule 3.11 of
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
- **The legacy descriptor files** (the `LEGACY` set of
  `tests/test_descriptor_files.py`: settings, payment protocols, layers of an address,
  ledgers, the signature scheme) need the lines `class=` and `name=`. Their bytes are
  on the wire today, so this change goes with the code. The code must then read the
  tags and the prose from the files (for example `policies.make`), not make them.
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
  `Signed.Body.bibliography`, and does not check them. A writer must build each one
  from the ids of the formals of the message (`bibliography` of
  `src/utils/descriptor_file.py` gives the files, sorted by id), and a reader must
  refuse a message whose bibliography is not exactly the closure of its formals, sorted
  by id (REASON 2.9). The bibliography is a part of the id of a service, so the id of
  each service changes when the packer adds it.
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
  The pointer of a proof must carry the ledger `ergo-mainnet` (the network only) and the
  protocol `contracts/reputation/ergo-reputation-proof`, which gives the token id of each
  opinion type. `ReputationOpinion.type` is a `Descriptor` of `opinion_types/`, not a
  token id: the code maps it to R4 with the protocol, and back. The two configuration
  keys go away. The reader of a pointer (`proof_validation.explain_contract_ledger`)
  compares the ledger with the old formal: it must compare the ledger with
  `ergo-mainnet` and the protocol with the file.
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
- **The reader of the owner attestation** (`attested_proof_owner`,
  `src/reputation_system/proof_attestation.py`) accepts a public key in upper case and
  with spaces at its ends (`.strip().lower()`). It must accept only the lowercase base 16
  text that the protocol gives.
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
- **`TunnelRequest.slot`** is still a decimal text: it is not signed.
- **The proof of work of `GenerateClient`** sends a line of pseudo-code as its formal
  (`src/gateway/client_pow.py:52`). It must send the formal of
  `proof_of_work/blake2b-trailing-zeros.descriptor`.
- **A network share** names its network by its tag, and its id is sha256 over the tag
  (`src/utils/shared_filesystems.py:397-433`). The code follows `share-v2` (second part
  of `INDEX.md`): the position of the network in `Service.network`, and an id over
  the bytes of the domain, with the hash that the formal names by its type.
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
7. CLI, TUI, docs, `compat.json`, and the `class=` and `name=` lines of the legacy
   descriptor files.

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

  Then the copies are equal again (the copy here ends with a newline), and nodo can
  require the new version of bee-rpc-over-grpc-py (`bash/requirements.txt`).
- **The token of the type `celaut-node-fault` on Ergo.** A fault report on Ergo needs a
  type token of its own, as `celaut-node` and `plain-text` have. Mint it (a type box,
  as `contract.type_box` of `contracts/reputation/ergo-reputation-proof` says), then add
  the type to the line `types` of that protocol. Until then, a node does not put fault
  reports on Ergo.
- **The encoding of R5 in reputation-systems.** The web application encodes the object
  of an opinion with `hexOrUtf8ToBytes`: the bytes of base 16 digits if the text looks
  like them, else UTF-8. So two objects can have the same R5. The protocol
  `contracts/reputation/ergo-reputation-proof` says that R5 holds the bytes of the
  object with no change. Issue: reputation-systems/reputation-system#19
  (https://github.com/reputation-systems/reputation-system/issues/19).

