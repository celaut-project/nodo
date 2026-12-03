# Pending: the redesign of celaut.proto

This file records what is still to do for the redesign of `celaut.proto`. The proto is
the reference for what is decided: its comments give each rule, and `contract/REASON.md`
gives the reasons. The history of each decision is in git. The modules of `protos/` are
generated from the proto (`bash/generate_protos.sh`), and the descriptor of the layer
`celaut-gateway` is generated from it too (`contract/scripts/gateway.py`): both are
current. The code (Python, Rust TUI), the tests and `compat.json` do not follow the proto
yet. The items of part 3 are work in `src/`. Remove this file when the code follows the
proto.

## 1. Decisions that are still open

The stone (REASON 2.10, `base` in `descriptors/schemas/REASON.md`). The first version is
`descriptors/documents/stone.descriptor`, written by `contract/scripts/stone.py`: raw bytes, then
facts in protobuf, a stack machine, and programs for protobuf, UTF-8 and BLAKE2b. It is in
`dev`, and no schema names it yet. The work is in issue #703. The open items:

- A test of the alien: a reader with no context gets only the bytes of the stone, and
  must write a decoder and the hash from them.
- The physical constant that defines the second.
- The words of ASD-STE100 that have no meaning in mathematics or in the machine. The
  stone gives a meaning only to the numbers and to a short list of words.
- The license of the stone. The repository has no license.
- The documents in a natural language. The alien knows only the words that the stone
  teaches (ASD-STE100). A document in English outside ASD-STE100, or in another
  language, does not pass the test of the probe for the alien (rule 3.13 of
  `descriptors/REASON.md`). Many documents of `descriptors/documents/` are of this kind.
- If `prose-language` stays a key of the schema when the stone teaches ASD-STE100.

The synonyms and the subsets of descriptors are settled
(REASON 2.5 and 2.11, `opinion_types/descriptor-synonym` and `opinion_types/descriptor-subset`):

- A document has no type of claim of its own. A new version of a document is a synonym
  only for the parts that a formal uses, and a publisher gives a negative opinion against
  a claim that is too wide.
- A subset is a claim of the opinion type `descriptor-subset`, with a direction.
- The contract has no service for a pair of formals. The claims by opinion cover the case.
- A claim that many publishers reject is a decision of each party. The contract fixes no
  threshold.
- A claim on Ergo goes in mode `inline` if it fits (about 28 pairs of a derivation) and
  in mode `id` if not (`contracts/reputation/REASON.md`).

## 2. The descriptors to write

The rules are in `contract/descriptors/REASON.md` and in the `REASON.md` of each folder.
The list of the descriptors that nodo needs, with where nodo implements each one
today, is the second part of `contract/descriptors/INDEX.md`. It is the work for the
agents that write the descriptors.

These descriptors do not pass the test of the probe yet (REASON 2.10, rule 3.11 of
`contract/descriptors/REASON.md`), or name a document that names a document that is not
in the bibliography (rule 3.13):

- **How to read the configuration space of PCI** (`concepts/pci-function-id`). The
  document `linux-6.12-pci-regs` gives the offsets and the sizes of the registers (for
  example `PCI_VENDOR_ID` at 0x00, 16 bits), but not how a processor reads the
  configuration space of a function. The PCI Local Bus Specification and the PCI Express
  Base Specification of PCI-SIG define it, and PCI-SIG gives them only to its members.
- **The benchmarks on other instruction sets** (`quantities/benchmarks/`). The static
  BusyBox of the formals exists for the instruction sets of `concepts/x86-64-v1` (amd64)
  and `concepts/armv8.0-a` (arm64) only. For another instruction set the benchmark is not
  defined.
- **The rest of the names in the formals of the ledgers** (`ledgers/`). The key
  `consensus` now names the concepts `bitcoin-proof-of-work` and `ergo-proof-of-work`.
  The keys `chain` (`ergo`, `bitcoin`), `network` (`mainnet`), `model`, `script` and
  `asset.token` still name a thing and do not define it (rule 3.14): `chain` must be the
  id of the first block, and the others need a document or a concept.
- **The names that a document gives with no document in the bibliography** (rule 3.13):
  - `rfc-9112`, sections 1.2 to 6, names [RFC2045] and [RFC5322] (one time each, for
    the forms of a message that a node does not use).
  - `rfc-8259`, section 6, names [IEEE754]. IEEE sells it: there is no public copy.
  - `openapi-3.0.2` names JSON Schema, CommonMark and RFC 3986, and `yaml-1.2.2` names
    Unicode and other documents. They are documents of the second level: the formal of
    `ergo-rest` names only the documents of the first level.
  - `linux-6.12-psci-binding` names the PSCI specification of Arm (DEN 0022).
  - `linux-6.12-x86-zero-page` names `asm/bootparam.h` (the struct boot_params). The
    formal of `linux-kernel-image-x86-64` uses only the table of offsets of
    `zero-page.rst`.
  - Linux on AArch64 reads the address of the initial RAM disk from the properties
    `linux,initrd-start` and `linux,initrd-end` of the node /chosen. The Devicetree
    Specification v0.4 does not define them, and no document of the bibliography does.
- **The format of the file of a document.** The reader of the future knows the natural
  language of a document (rule 3.11), but the documents are also files of a format: PDF
  (the manuals, the man pages, USB, ITU, the Devicetree Specification), HTML (POSIX,
  virtio, YAML), a tar archive with bzip2 (the source of BusyBox), ELF programs
  (BusyBox), YAML, Markdown, reStructuredText and C headers.
- **The reputation protocol on Ergo** (`contracts/reputation/ergo-reputation-proof`).
  Its formal uses terms of Ergo (ErgoTree, `Coll[Byte]`, propositionBytes, register,
  nanoERG) and of secp256k1 (SEC compressed form), with no document in the
  bibliography. The ledger `ergo-mainnet` and the payment protocol `ergo-p2pk` have the
  same gap of terms.

## 3. Facts of nodo today that the implementation must change

The inventory of the code (November 2026) found these. Each one is a change of the
code, not of the contract.

- **Formal bytes.** Outside the layers of an address, the ledgers, the signature
  scheme and the proof of work, the code has formal bytes only for the six settings of
  `src/utils/policies.py`. The architectures, the resources, the benchmarks, the
  rates, the terms, the networks and the facts are tags, keys of `service.json` or
  keys of the configuration.
- **The code holds the bytes of descriptors.** `src/utils/policies.py`,
  `src/utils/ledger_descriptors.py`, `src/identity/transport_stack.py` (the layers,
  but not `celaut-gateway`, which it reads from its file), `src/identity/node_identity.py`
  (the signature scheme) and
  `src/utils/shared_filesystems.py` build the formals, the tags and the prose of the
  settings, the payment protocols, the ledgers, the layers and the signature scheme
  from constants. The files of `contract/descriptors/` are the contract: the code must
  read them (for example `policies.make`) and hold no copy. The files differ from the
  old bytes: each has `class=` and `name=`, and only the layer `celaut-gateway` holds
  `schema.*` lines.
- **`scarcity_max_multiplier` is sent in `Peer.rates`.** It is a promise, not a
  price.
- **The announced rates are truncated.** The configuration is in MU for each hour,
  the announcement is in MU for each second (`hour // 3600`), and the charge uses the
  price for each hour. Select units for the rate formals that give exact integers.
- **`Peer.limits` is never written.** nodo enforces its limits with keys of its
  configuration only. A caller cannot know them.
- **The facts `kernel` and `devices` of the start receipt are always empty**
  (`src/gateway/launcher/local_execution/local_execution.py:614`).
- **`node_protocol`.** The node checks only the tag `celaut-gateway`
  (`src/virtualizers/microvm/rootfs.py:445-459`). The subset check is a TODO there. It
  can use the claims of the type `descriptor-subset` that the node accepts. The packer
  writes the full gateway stack when `service.json` has `uses_gateway`.
- **The expiry of an address is now a fact.** `Uri.expiry_unix_timestamp` does not exist
  any more. The expiry is the fact `facts/uri/address-expiry` in `Uri.facts` (a `Policy`
  with the value as decimal text), and absence means no estimate (no more 0). The code in
  `src/` must write and read the fact: `src/gateway/utils.py` (the writer of the
  address), the gossip and the refresh of the addresses of a peer, the column
  `expiry_unix_timestamp` of the database (`src/database/migrate.py`), and the digest of
  a `Peer`. `Uri.protocol` is now field 3 and `Uri.facts` is field 4.
- **The folder of a descriptor is its place.** The formals have no `place=` line any more
  (`descriptors/REASON.md`, rule 2.1), and `facts/` has one folder for each place. The code
  in `src/` must get the descriptors of a place from the folder of that place (for example
  `policies.make(place, name)`), and must not hold its own `PLACE_*` constants and `places`
  sets (`src/utils/policies.py`). The ids of the formals changed: the code that holds an
  old id, and the tests, must read the files.
- **The tunnel request, the balance statement request and the recursion guard hold
  settings.** `TunnelRequest.slot` (a decimal text) is now `TunnelRequest.port`
  (`uint32`), and `TunnelCheckpoint.slot` is now `TunnelCheckpoint.port` (a new name,
  same number 4 and same type). `TunnelRequest.receipts` and `remaining_hops` of `TunnelRequest`,
  `BalanceStatementRequest` and `RecursionGuard` do not exist any more. They are the
  settings `receipts` and `remaining-hops` in the new `policies` list of each message
  (`policies/tunnel_request/`, `policies/balance_statement_request/`,
  `policies/recursion_guard/`). `TunnelRequest.policies` is field 4,
  `BalanceStatementRequest.policies` is field 5 and `RecursionGuard.policies` is field 2.
  The code in `src/` (and `docs/TUNNELING.md`) must write and read the settings. A node
  that does not know a setting refuses and gives its descriptor (REASON 3.7). The value of
  `remaining-hops` is a decimal text. An absent setting is the maximum of the node (the
  limit `recursion-hops`), and the value 0 is a refusal.
- **A service with two slots with the same port.** `Service.Api.slot` now says that no two
  slots have the same `port`. A node must refuse such a service (the `Service` is a
  requirement). Check that the code that reads a service, and the packer, apply this rule.
- **`BalanceMovement.kind` is a formal, and `detail` does not exist.** `kind` is now a
  `Policy` (field 5): its descriptor is the kind of the movement, and its value is lines
  `key=value` sorted by key (the old keys of `detail`). `instance_ref` is field 6 and
  `prev_hash` is field 7. The 17 kinds are in `descriptors/balance_movements/` (class
  `movement-kind`). `action` of the old `detail` is now two kinds: `hibernate` and
  `wake`. The code in `src/` must follow this:
  - `src/database/ledger.py`, `src/manager/statement_check.py` and
    `src/manager/balance_statement.py` write and read the kinds from the files, not from
    the constants `KINDS`, and the keys of the value (the code writes `receipt_digest`,
    the formal gives `receipt`, and the formals of `tunnel` and `maintenance` are to be
    checked against what the code writes). The database keeps the kind as the id of its
    formal and the value as text.
  - The hash of a movement is over the canonical encoding of the movement, with its
    `prev_hash` (no more text with `hex(kind)`, `hex(detail)`). The celaut-gateway layer
    and `docs/CANONICAL_ENCODING.md` (`src/utils/canonical_proto.py`) must define it for
    `BalanceMovement`.
  - A reader that finds a kind that it does not know keeps the movement, and does not
    penalize the peer: a negative amount is a charge that it cannot verify, not a proof
    of a fault. Today `statement_check` penalizes it.
  - The search of a descendant uses the kind `child-bound` inside the node that answers.
    The contract does not name it: no layer needs to give its id.
  - The fault reason `maintenance-overcharged` needs the key `quote` in the formal of
    `start` (`descriptors/INDEX.md`, part 2).
- **The order of the lists of the `Service`.** The comments of `Service.Api.slot`,
  `Api.payment_contracts`, `Dependency.hash`, `Group.workloads`, `Clause.any_of`,
  `Filesystem.branch` and the two lists of clauses now say that the order has no meaning
  and that a reader does not refuse a list for its order. A sender sorts `slot` by port,
  `hash` by the type of the hash and `branch` by name. The packer (`src/`) must sort them
  as the comments say, and the canonical encoding (`docs/CANONICAL_ENCODING.md`,
  `src/utils/canonical_proto.py`) and its tests must not refuse another order. A node and
  the packer must refuse a directory with two entries with the same name
  (`Filesystem.branch`). `Api.payment_contracts` and `Peer.payment_contracts` have one
  entry for each contract, and a reader uses the last one. The same
  holds for the lists of formals (`Policy`, `Quantity`, `Rate`, `Limit`, `Layer`): a
  reader refuses a repeated formal and never an order (REASON 3.1). The check of
  `src/identity/execution_receipt.py` (`devices is not sorted and without repeats`) must
  refuse only the repeats.
- **Fields that the proto renamed or typed again.** The code in `src/` (and `protos/`,
  `pack.proto`, the tests, `docs/`) must follow each change:
  - `Service.Api.Slot.layers` is now `Service.Api.Slot.protocol` (a new name).
  - `Uri.layers` is now `Uri.protocol` (a new name, and field 3). The type is the same
    (`repeated Layer`). The code must read and write the new name in the addresses of a
    `Peer` and of an `Instance`.
  - `Service.Network.protocol_stack` is now `Service.Network.protocol`: a new name, and
    the type changes from `repeated Descriptor` to `repeated Layer`. The path from the
    bottom to the top becomes a tree. The match with the port of a member is the rule of
    a subset that the comment of the field gives.
  - `Service.Container.node_protocol_stack` is now `Service.Container.node_protocol`: a
    new name, and the type changes from `repeated Descriptor` to `repeated Layer`. The
    subset check of the previous item applies to the tree.
  - `Rate` has the new field `target` (`repeated Descriptor`, number 2). `scope` is now
    number 3 and `value` is now number 4.
- **Claims of synonym and of subset.** Nodo has no store of claims and no classes. It
  must read the opinions of the types `descriptor-synonym` and `descriptor-subset`, keep
  the claims, build the classes of synonyms, and use them where it compares formals by
  their bytes: the match of the architectures and of the requirements (REASON 2.5), with
  the risk of each place (REASON 2.11). A claim in mode `id` on Ergo needs the reader of
  the content by its digest (see the item on mode `id` below).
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
- **Schemas.** The code writes no `Service.schema` and no `Signed.Body.context`. They are
  descriptors of `descriptors/schemas/` (REASON 1.8): the packer and each writer of a
  signed message must write them. The layer `celaut-gateway` already holds the schema of
  each message and the comment of each element.
- **The configuration file.** The node always writes the ConfigurationFile to
  `/__config__` (`src/virtualizers/microvm/rootfs.py:41-44`). It must write it only when
  the service has the setting `policies/container_init/config-file`, at the path of its
  value, and encode it in the schema of the service. The packer must write the setting
  `config-file` with the value `/__config__` for each service that reads the
  configuration (for example each service with `uses_gateway`).
- **Reputation proofs.** The Ergo layer of the code follows the protocol
  `contracts/reputation/ergo-reputation-proof` (done):
  - `src/reputation_system/envs.py` reads the ErgoTree from the descriptor when it loads
    and derives the address of the tree (`src/utils/ergo_address.py`). The code holds no
    copy. The test `tests/reputation_system/test_contract_identity.py` reads the descriptor
    again and compares.
  - R4 is the digest of the formal of the opinion type. The four types that nodo uses are
    read from their descriptors when the module loads
    (`src/reputation_system/contracts/ergo/opinion_types.py`). A box with another R4 is
    skipped.
  - R6 is a pair of Booleans, R9 holds the content or its digest. The reader skips an old
    box (a type NFT in R4, R6 as one Boolean, another ErgoTree).
  - The two configuration keys `*_TYPE_NFT_ID` and the code that used them are removed.
  - The ledger text of `src/utils/ledger_descriptors.py` declares the layout of the contract.
  Not done: `ReputationOpinion.type` is a `Descriptor` in the new proto, and the code
  still builds the old message, where `type` is a text. When the proto is generated, the
  off-chain proof must map each type to its `Descriptor`, and the Ergo layer must map
  that `Descriptor` to R4 with the digest of its formal (it now maps the name of the type).
- **No owner attestation and no `ledger_proofs`** (REASON 6.8). Remove the owner
  attestation and the pointers to proofs on ledgers: `ReputationProof.ledger_proofs`
  (`src/reputation_system/offchain_proof.py`), `src/reputation_system/proof_attestation.py`,
  `attestation_payload` (`src/identity/node_identity.py`), the xattrs `owner_public_key`
  and `owner_signature` (`src/utils/contract_xattrs.py`), `manager.validate_reputation_proof`,
  `proof_validation.explain_contract_ledger`, the command `verify_reputation`, and the
  text of `docs/CONCEPTS.md` and `docs/ERGO.md` about them.
- **R5 and the object of an opinion.** On Ergo, R5 now holds the bytes of the object, as
  the type gives them (done): `_looks_like_hex` and `_id_bytes` are removed. For the types
  of a node, the bytes are the bytes of the public key (the `peer_id` is their lowercase
  base 16 text), and for `plain-text` they are the UTF-8 bytes. The reader and the filters
  of the explorer use the same bytes. A `plain-text` box whose text looked like base 16
  digits reads as other text. Not done: `ReputationOpinion.object` is still a text in the
  old generated proto. It must be bytes, and `opinions.py` and `offchain_proof.py` must
  compare bytes. The web application of reputation-systems uses the same rule
  (`hexOrUtf8ToBytes`): see section 7.
- **Fault reports.** Nodo writes no fault box on Ergo now (the faults stay in the
  off-chain proof), and it logs that one time. The type `celaut-node-fault` needs an
  opinion with amount 1 and a serialized `FaultEvidence` of the new schema: the full
  descriptor of the reason (`fault_reasons/`) and the signed messages of the proof, or
  none. `protos/celaut_pb2.py` still has the old `FaultEvidence`, so the code cannot build
  the content. The signed messages make the content large, so the box must be in mode `id`
  (R6 is (true, true), R9 is the digest of the content), and nodo cannot publish a file by
  its digest yet (see the item about mode `id`). Before the code writes a fault, it must
  also: build the opinion with the type `celaut-node-fault` and amount 1; replace the
  reasons by descriptors (`src/reputation_system/reasons.py`, `fault_proofs.py`); and add
  again the selection of the faults for the ledger (`ledger_fault_reports` and
  `add_fault_boxes` are removed; they wrote the old JSON in R9). The off-chain proof
  (`offchain_proof.py:295-330`) still writes a fault as an opinion of the type `celaut-node`
  with amount 0, a JSON content and, only when it has a proof, an old `FaultEvidence`.
- **A setting of the node to publish faults on a ledger.** The setting
  `reputation.MAX_FAULT_REPORTS_ON_LEDGER` stays in the configuration, and it has no effect
  now. When the code writes fault boxes again, it must read a setting to publish them (for
  example `reputation.PUBLISH_FAULTS_ON_LEDGER`, true by default). When it is false, the
  node puts its fault reports only in its `ReputationProof`.
- **The content of a box in mode `id`** (`contracts/reputation/REASON.md`). Done: the
  publisher chooses the mode of each box (`transaction.MAX_INLINE_CONTENT_BYTES`, 2048
  bytes): inline when the content fits, and an error (`ContentNeedsModeId`) when it does
  not, with no box written. The reader counts a box in mode `id` as an opinion with no
  content (`Opinion.content` is None). Not done: (a) a node that publishes a box in mode
  `id` must make the content available by its id, for example with a FILE_SOURCE box of
  the source application of reputation-systems; (b) a reader must get the content by the id
  in R9, from any source that gives a file by its hash, and use it only if its digest is the
  id. Nodo has no file source reader yet.
- **The box about the node itself, and the discovery of peers on a ledger.** Done: the box
  about the node itself has an empty content, and nodo writes no `Peer` in R9
  (`_self_network_data` is removed). The setting
  `general_flags.SUBMIT_NETWORK_ADDRESS_TO_REPUTATION_PROOF` stays in the configuration, and
  it has no effect now (the node will use it for its locators). `well_reputed_peers` returns no peer
  from the chain, and logs that one time, so the other sources of peers do not change. Not
  done: the node must publish a locator (`opinion_types/celaut-node-locator`) for each
  address of its gateway, and find peers from the locators of any publisher: it connects,
  asks `GetPeerInfo`, and accepts the `Peer` only if its signer is the object of the
  locator. The content of a locator holds the path of layers of the new `Uri`, and
  `protos/celaut_pb2.py` does not have it. The filter of ERG
  (`ledgers.ergo.reputation.DISCOVERY_MIN_LOCKED_ERG`) stays for that reader.
- **The explorer search of boxes of the contract.** The template hash of the ErgoTree
  (`8fdacbc1...`, in `tests/test_node_reputation.py`) comes from the bytes of the tree. The
  contract is not on the chain, so nobody has checked it, or the filter of R4 and R5 by
  rendered value, against the explorer. Check both when the first box exists.
- **Networks are selected by their domain, not by a tag.** `src/manager/networks.py`
  resolves a network by tag, and `LEDGERS_WITHOUT_URIS = ("bitcoin",)` (line 149) skips
  the tag `bitcoin`. A ledger is not a network of the service: no domain descriptor
  `bitcoin` exists, so a node that does not know the domain of a network refuses the
  service (REASON 1.6). Remove `LEDGERS_WITHOUT_URIS` and select the network by the
  formal of its domain (`networks/`).
- **The value of a proof-of-work network has no `pow.chain`.** It has `pow.first_block`
  (the id of the first block) and `pow.rules` (the id of the concept of the chain, for
  example `concepts/ergo-proof-of-work`). The formal names no chain. Update
  `src/manager/pow_networks.py`, `src/packers/zip_with_dockerfile.py` and the tests that
  use `pow.chain`. A node that does not know the concept `pow.rules` refuses the service.
- **A packer can keep only the formal at the place of a descriptor** (REASON 2.9). With
  one policy on each of 60,000 entries, the full descriptor at each place costs
  approximately 72 MB; only the formal at each place and the full descriptor one time in
  the bibliography costs approximately 2 MB (#697). The packer should do this for a
  descriptor that repeats at many places (for example the policies of the entries of a
  filesystem).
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
- **The height of a block in a proof-of-work network** is the one that the concept of the
  chain gives: the first block of Bitcoin has height 0, and the first block of Ergo has
  height 1 (the field `height` of its header). `src/manager/pow_networks.py` must compare
  `pow.min_height` with that number, and the id of a block with the form of the concept
  (for Bitcoin, the bytes of the digest in the reverse order).
- **A proof-of-work network keeps the `pow.*` keys that it does not know**, and does
  not enforce them (`src/manager/pow_networks.py`). It must refuse them, as the formal
  `networks/proof-of-work` says.
- **The Rust TUI** compiles `celaut.proto` in `src/commands/tui/build.rs`, and its code
  (`src/commands/tui/src/`) still uses the old messages (for example `node_protocol_stack`).
  Build it and follow the new generated types.
- **`node_protocol_stack` is now `node_protocol`, with the type `Layer`** (`protos/pack.proto`
  has the new field 5). The code must change each use. The old name is in:
  `src/packers/zip_with_dockerfile.py:647` (writes it on `pack_pb2.Service`),
  `src/virtualizers/microvm/rootfs.py:448` and `:459`, `src/utils/service_report.py:300` and
  `:302`, `src/virtualizers/microvm/network.py:699` (comment),
  `tests/test_node_protocol_stack_gateway.py:22` and `:27`, and `docs/PACKING.md:1068`.
  `transport_stack.gateway_protocol_stack()` returns objects of the old
  `celaut_pb2.Service.Api.Protocol`. It must return a tree of `Layer`
  (`Layer(protocol=Descriptor, above=[...])`). A rename alone does not work.
- **The server and the client of the gateway follow the layer `celaut-gateway`.**
  `transport_stack.gateway_component()` reads the file of the layer, and `protos/gateway_bee.py`
  (`GATEWAY_RPCS`) gives the same lines as the file (`tests/test_gateway_rpcs_match_descriptor.py`).
  The code in `src/gateway/` and `src/utils/bee_client.py` must send and read the messages
  of the table:
  - The answers `GetPeerInfo`, `ListPeers`, `GetReputationProofs`, `GetServiceEstimatedCost`,
    `GetBalanceStatement` and the checkpoints of `ServiceTunnel` (index 2) are `Signed`.
    The inputs of `IntroducePeer`, `PushReputationProof` and `AssociateClient` (index 1) are
    `Signed`, and `GenerateClient` can send a `Signed` Client at index 2.
  - `ModifyDeposit`, `IntroducePeer`, `PushReputationProof` and `AssociateClient` answer
    `Ack`. `GetMetrics` and `ModifyServiceSystemResources` answer `InstanceState`.
    `GetClientMetrics` answers `Amount`. `GetResourceAvailability` takes a
    `Service.Container`.
  - `celaut.Hash` replaces `Metadata.HashTag.Hash`, and there is no index 5 (`Metadata`) in
    `StartService`, `GetServiceEstimatedCost` and `GetService`. `Metadata` does not exist
    now: the code uses it in `src/gateway/`, `src/virtualizers/`, `src/database/`,
    `src/manager/`, `src/commands/`, `src/core_services/` and `src/utils/filesystem_xattrs.py`.
    The packer output (`PackOutput_indices`) has no index 2 now.
  - `ServiceTunnel` takes a `TunnelRequest` at index 1 (it replaces `TokenMessage` and
    `DescendantTunnel`) and a `Uri` at index 3.
  - `Observe`, `Chat` and `GetChatThread` are not RPCs of the `Gateway`. They are in the
    services `celaut.observe.Observe` (`Watch`) and `celaut.chat.Chat` (`Send`, `GetThread`),
    with typed messages and no bee-rpc: `src/gateway/iterables/observe_iterable.py`,
    `src/manager/chat.py`, `src/commands/chat.py`, `src/commands/observe.py` and
    `tests/test_chat_conversations.py` (it reads `GATEWAY_RPCS["Chat"]`).
  - The rules that the layer gives (keys of the formal of `celaut-gateway.descriptor`)
    differ from the code today:
    - `envs_digest`: the digest has the algorithm of the type of the `Hash`, and the text
      is the one of `canonical_envs` (`src/identity/execution_receipt.py`), with a `Hash`
      in place of a hex text.
    - `event_chain`: `chain_link` (`src/identity/execution_receipt.py`) writes a hex text
      and always uses BLAKE2b-256. The head is a `Hash` and the algorithm is its type.
    - `movement.hash`: `movement_hash` (`src/database/ledger.py`) hashes a text of the
      fields. It must hash "celaut-balance-movement:" and the canonical encoding of the
      `BalanceMovement` with its `prev_hash` (`canonical_encoding`). `src/utils/canonical_proto.py`
      and `docs/CANONICAL_ENCODING.md` must cover `BalanceMovement`.
    - `reputation_proof.pow`: the work is the leading zero bits of BLAKE2b-256 of the
      `Signed.body` (`src/reputation_system/offchain_proof.py` hashes "base|nonce").
    - `error.unknown_formal`: a node that refuses a service or a network for an unknown
      formal sends the status details `grpc-status-details-bin` with one `Any` of
      `celaut.Descriptor` for each formal. The code sends none.
- **The references follow the block `NAMES`.** Check that the code calculates the
  references as the block says, each with the algorithm of the type of its `Hash`:
  `account_ref` ("celaut-ledger-account:" and the client_id or the instance token),
  `instance_ref` ("celaut-ledger-instance:" and the token), `execution_name` (the token
  and the signer, and for a descendant "celaut-execution-ref:" and the lowercase base 16
  text of the value of the `instance_ref`, then the signer) and the genesis hash and the hash
  of a movement ("celaut-balance-genesis:", "celaut-balance-movement:"). The code that
  has these prefixes is in `src/database/ledger.py`, `src/identity/execution_receipt.py` and
  `src/identity/transport_stack.py`.
- **The retention of an account.** The comment of `BalanceStatement.retention_days` now
  says: the value 0 is for ever, and it is the default. The node never deletes the
  movements of the account of an instance that has not stopped, and not those of an
  instance that stopped while an instance below it has not stopped. Check that the code
  that deletes movements applies this (`src/commands/prune.py`, `src/manager/maintain.py`,
  `src/utils/dead_instances.py`, `src/database/ledger.py`), and that
  `src/manager/balance_statement.py` writes `oldest_seq` and `retention_days` as the
  comment says.
- **`Container.filesystem` holds the serialized `Filesystem`.** The comment no longer names
  `buffer.Block`: a block is a form of transport of the layer bee-rpc. A reader that reads
  the files parses the bytes as a `Filesystem`. A node that stores, hashes or forwards the
  `Service` keeps the bytes with no change. The same holds for `ItemBranch.file`. Check
  that no code in `src/` reads the field as a `Block` outside the layer of transport.

## 4. Known state of the branch

- The modules of `protos/` are generated from the current proto (`celaut_pb2`,
  `celaut_pb2_grpc`, `pack_pb2`, and the modules of the extensions). `src/` still builds
  the old messages (for example `celaut_pb2.Metadata`, which does not exist now), so
  most of the tests that import it are skipped or fail at the import. The full suite
  (`python -m pytest tests --continue-on-collection-errors`) has 321 failures, 57 errors of
  collection and 3236 skipped tests. Before the generation of `protos/` from the current
  proto it had 271 failures: the 50 new ones are tests that use fields that the proto
  removed (`RecursionGuard.remaining_hops`, `Peer.Uri`, `Metadata`, `Network.protocol_stack`).
  Fourteen of the failures were there before the redesign.
- The code uses `ChatMessage`, `ObserveEvent` and the other messages of the extensions
  from `celaut_pb2`. They are now in the modules of the extensions, in the packages
  `celaut.chat` and `celaut.observe`.
- `tests/test_execution_receipts_wire.py` is skipped: the module needs
  `celaut_pb2.ExecutionReceipt`, which does not exist now. Its class `DeclarationTests`
  checks the new layer (the schema of `StartReceipt` and `TunnelCheckpoint`).
- `tests/identity/test_transport_stack.py` (41 failures) builds a `Peer.Uri` of the old proto
  and checks the old formal of the layer `celaut-gateway` (keys `peer.digest.*`, the schema of
  `ObserveEvent`, the signed payloads, `auth.*`). Write it again for the file of the layer
  when the code follows the proto. The same holds for the tests of the digest of a `Peer`
  (`tests/test_peer_content_digest_covers_every_field.py`,
  `tests/identity/test_node_identity.py`), which a `Signed` replaces.
- The tests that failed before the generation, for reasons outside this work (install,
  help, pricing, observe, update manifest, and others), are not listed here.

## 5. Implementation stages

The contract is complete before nodo implements all of it (REASON 1.7).

1. Proto (draft done), and the core descriptors in `contract/descriptors/`.
2. The `Signed` envelope in nodo, the TUI and the Peer on the ledger. Remove the
   digest keys from the layer formal.
3. The tree of layers: announce it, find a path in it by exact bytes, and the subset
   check of `node_protocol`. Move Chat and Observe to their own gRPC services.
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
  change. Without `--include_imports`, the set does not hold `buffer.proto`. The commit
  that grouped the messages by topic changed the order of the messages in the file, so the
  set differs from the older ones: compare from that commit on, and not with an older one.
- Review the comments of the `Gateway` service again. They are long, and each one holds
  rules, but some may be shorter.
- The comments that are detached (`NAMES` and "The life of an instance") are a part of
  the schema, and the prose of `celaut-gateway` holds them. The banners of the sections
  are in the schema too, but in no descriptor. Decide if each one can be the comment of
  a message.

## 7. Work in other repositories

Each item must be done before the code of nodo follows the contract.

- **The tool of the benchmark service** (celaut-basics, the service honesty-verifier, before
  demo-service). It measures with the busybox of a container image. It must use the static
  BusyBox that the benchmarks name (the release `guest-kernel`, pinned in
  `bash/guest-kernel/SHA256SUMS.pinned`), so that the formal and the service measure with
  the same program. This is a separate pull request.
- **The contract `reputation_proof.es`** in
  `github.com/reputation-systems/reputation-system`. It replaces the old contract: the
  protocol `contracts/reputation/ergo-reputation-proof` describes only the
  contract of the script. The script has no check of the opinion type and no data input. R4 is the
  digest of the formal of the opinion type. R6 is a pair (locked, id). R9 is the
  content or its digest. A locked box keeps R8 too. The script and its ErgoTree are in
  the protocol (compiled with `@fleet-sdk/compiler` 0.12.0, option `version: 1`; the
  same setup gives back the ErgoTree of the old contract, byte for byte). A test with
  `@fleet-sdk/mock-chain` passes 26 cases: the owner path, the locked box (R4, R5, R6,
  R8, R9 and the amount of tokens), the public top-up, and a box with R6 as a Boolean.
  The script is not reviewed by the authors of reputation-systems and it is not
  deployed. Put the script and the test in that repository, and have them review it.
  A node does not write boxes of the protocol until the authors accept the script.
- **The web application and the source application of reputation-systems** must follow
  the layout of the contract: R4 as the digest of the formal of the opinion type, and R6 as a pair
  of Booleans. Each type of these applications that goes on the ledger (for example
  FILE_SOURCE) needs a descriptor, because R4 is the digest of its formal.
- **The encoding of R5 in reputation-systems.** The web application encodes the object
  of an opinion with `hexOrUtf8ToBytes`: the bytes of base 16 digits if the text looks
  like them, else UTF-8. So two objects can have the same R5. The protocol
  `contracts/reputation/ergo-reputation-proof` says that R5 holds the bytes of the
  object with no change. Issue: reputation-systems/reputation-system#19
  (https://github.com/reputation-systems/reputation-system/issues/19).

