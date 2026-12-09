# Pending: the work in src/ for the redesign of celaut.proto

This file records what the code of nodo (Python, Rust TUI), its tests and `compat.json`
must still change to follow the contract (`celaut.proto` and `descriptors/`). The proto is
the reference for what is decided: its comments give each rule, and `contract/REASON.md`
gives the reasons. The history of each decision is in git. The modules of `protos/` are
generated from the proto (`bash/generate_protos.sh`), and the descriptor of the layer
`celaut-gateway` is generated from it too (`contract/scripts/gateway.py`): both are
current. The open work on the contract itself is in `TODO.md`. Remove this file when the
code follows the proto.

## 1. Facts of nodo today that the implementation must change

The inventory of the code (November 2026) found these. Each one is a change of the
code, not of the contract.

- **Formal bytes.** Outside the layers of an address, the ledgers, the signature
  scheme and the proof of work, the code has formal bytes only for the six settings of
  `src/utils/policies.py`. The architectures, the resources, the benchmarks, the
  rates, the terms, the networks and the facts are tags, keys of `service.json` or
  keys of the configuration.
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
  a `Peer`. `Uri.protocol` is now field 3 and `Uri.facts` is field 4. Done:
  `src/utils/uri_facts.py` writes and reads the fact by its formal. The column of the
  database keeps its name: it is local.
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
- **`BalanceMovement.kind` is a formal, and `detail` does not exist.** Done in the code
  (PR #702, stage 1 of round g): `src/database/ledger.py` gives `kind_policy` and `kind_of`
  (the descriptors of `descriptors/balance_movements/`, the value as lines `key=value`
  sorted by key), `to_hash`/`hex_of`, `movement_message` and `message_hash` (the hash of
  `celaut-balance-movement:` and the canonical encoding of the movement, with its
  `prev_hash`). The database keeps the kind of the node (`child_bound`) and the cause as
  JSON; the statement converts them. A `resource_change` with `action` `hibernate` or `wake`
  goes out as the kind `hibernate` or `wake`. A reader that finds a kind that it does not
  know keeps the movement and does not penalize the charge (`statement_check`).
  `BalanceStatement` goes out in a `Signed` (`balance_statement.answer`), `fetch` opens it
  and keeps the `Signed` for evidence (`statement_signature.remember`), and the kept pages
  in the database are the `Signed` bytes. `FaultEvidence` holds the reason as a descriptor
  and the pages and receipts as `Signed`; the accused is their signer.
  Open questions:
  - **Chains already in a database.** The node cannot compute the new hash of a row that
    it signed before with the old text hash, and a changed hash would look like a new
    history. The node keeps the old rows (column `hash_rule` 0) for the operator and for
    `nodo statement verify`, and does not show them in a statement. The first movement
    after the change hangs from the genesis hash of the account again, and `oldest_seq` is
    its seq. A reader that kept a mark on an old row sees a gap, which the retention of the
    peer can excuse or not. Is this the correct reading, or must a node start a new account?
    The descriptors of the kinds `refund` and `stop` changed in #704 (the keys `lost` and
    `tick`). The hash of a row covers the descriptor of its kind, so a refund or a stop that
    an older build wrote no longer gives its stored hash. The node is in alpha and gives no
    support to rows of an older build: it has no migration for them, and a node with such
    rows starts a new database.
  - **The descriptors of `fault_reasons/`.** Done: one file for each reason that
    `fault_proofs` can prove (`statement-inconsistent`, `killed-with-mu`,
    `statement-contradicts-receipt`, `maintenance-overcharged`,
    `instance-hibernated-unannounced`, `instance-stopped-unannounced`) and one file for
    each of the two reasons that it cannot prove (see below).
    `fault_proofs.reason_descriptor` already reads them. Still to do:
    - The formal of a reason names the keys that its check reads in the value of a
      movement. The formals of `maintenance` (the keys `mem_limit`, `disk_space`,
      `cpu_period` and `cpu_quota`, which the code writes, and the formal gives one key for
      each resource by its id) and `tunnel` (the key `close`) do not name these keys yet.
      Make the formals and the code agree.
    - `statement-contradicts-receipt` judges the amount of a start and the total of a
      tunnel session. `receipt_statement.check` also compares the digest of a receipt with
      the key `receipt_digest` of a row (the formal of `start` names the key `receipt`) and
      the closing row of a session (`receipt_digest`, `mu_charged`). The formal does not
      cover these checks, and `fault_proofs` does not use them as proof (it uses only the start
      amount and the session total, and judges a session only when the pages are complete
      for it). Add them to the formal and to the proof when the keys
      agree.
    - `statement-overcharged` and `maintenance-while-unreachable` have a file, but no
      third party can decide them from signed messages of the accused: the node decides
      them from its own records, which are not signed. Their formal says that a reader
      has only the word of the publisher. `fault_proofs` does not prove them (they are not
      in `PROVABLE`). Add a proof only if the signed messages can show them.
  - **The key `quote` of `start`.** The value of `start` holds the quote as one line
    `quote=<JSON with sorted keys>`. The formal of `start` does not name the key `quote`
    yet (see `descriptors/INDEX.md`, part 2).
  - **A value with a list or a map.** `kind_value` writes it as JSON with sorted keys, and a
    boolean as `1` or `0`. The formals do not say this yet.
  - Still to do: the search of a descendant by the kind `child-bound` is in the code; the
    keys `receipt_digest` (code) and `receipt` (formal) still differ; the formals of
    `tunnel` and `maintenance` are not checked against the keys that the code writes.
- **Limits of the fault reports that a node receives (#704).** These are decisions of the
  alpha, and the contract does not say them:
  - A node checks the evidence of at most `MAX_EVIDENCES_CHECKED` (64) opinions of one
    proof (`offchain_proof.receive`). It ignores the others, so a proof with more fault
    reports than that has reports that no receiver scores. The contract gives no limit on
    the number of opinions that a reader must check.
  - A node keeps the evidence of a received fault for
    `reputation.FAULT_EVIDENCE_RETENTION_DAYS` (90) and then a tombstone of its key for
    `reputation.FAULT_TOMBSTONE_RETENTION_DAYS` (365). The evidence has no clock in its
    check, and any key can wrap an old page of the accused in a new proof. The tombstone is
    what stops a second score. After the tombstone is deleted, the same old fault can be
    scored again. This is the only protection, and it is as long as the setting. The
    contract has no rule for how long a fault stays valid. A reader that wants one needs a
    rule in the reason, for example the age of the newest page.
  - What "the same fault" is for a received fault depends on the reason (see
    `docs/REPUTATION.md`). The contract does not define it. The reason files give only the
    seq of the fault, which depends on the cut of the pages.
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
  - `Service.Api.Slot.layers` is now `Service.Api.Slot.protocol` (a new name). Done.
  - `Uri.layers` is now `Uri.protocol` (a new name, and field 3). The type is the same
    (`repeated Layer`). Done: the code reads and writes the new name in the addresses of
    a `Peer` and of an `Instance`.
  - `Service.Network.protocol_stack` is now `Service.Network.protocol`: a new name, and
    the type changes from `repeated Descriptor` to `repeated Layer`. The path from the
    bottom to the top becomes a tree. The match with the port of a member is the rule of
    a subset that the comment of the field gives. Done: `transport_stack.layer_subset`, and
    the tree starts at the transport, as the tree of a slot does.
  - `Service.Container.node_protocol_stack` is now `Service.Container.node_protocol`: a
    new name, and the type changes from `repeated Descriptor` to `repeated Layer`. The
    subset check of the previous item applies to the tree. Done (the packer writes the
    path of the gateway; `rootfs` reads the tree).
  - `Rate` has the new field `target` (`repeated Descriptor`, number 2). `scope` is now
    number 3 and `value` is now number 4. Done for the slots (`src/utils/rates.py`): the
    price of a call is a `Rate` of the formal `call`, its scope is the name of the method,
    and its target is the first path of the tree of the slot. Not done: the node does not
    write `Peer.rates` and `Peer.limits` yet (stage 4); a reader reads only the rates and
    limits of a formal that it knows, with no scope and no target (`rates_by_name`).
- **Claims of synonym and of subset.** Nodo has no store of claims and no classes. It
  must read the opinions of the types `descriptor-synonym` and `descriptor-subset`, keep
  the claims, build the classes of synonyms, and use them where it compares formals by
  their bytes: the match of the architectures and of the requirements (REASON 2.5), with
  the risk of each place (REASON 2.11). A claim in mode `id` on Ergo needs the reader of
  the content by its digest (see the item on mode `id` below).
- **Architectures**: the announcement now writes the formals (`ANNOUNCED_FORMALS` in
  `src/utils/cost_functions/architecture_resources.py`: `linux-amd64`; `linux-arm64` and
  `linux-arm64-any-page`). Not done: the match still uses tags
  (`src/virtualizers/architecture.py:45-65`),
  and the configuration flag `TRUST_METADATA_ARCHITECTURE` reads tags from `Metadata`,
  which the proto removed. The packer must write the most general one that the binaries meet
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
- **The bibliography.** The packer writes `Service.bibliography`, and each writer of a
  signed message writes `Signed.Body.bibliography` (`src/identity/signed.py`): the
  descriptors of the closure, each one time, in the order of the bytes of the formals.
  The bibliography of a service is the full closure, with the documents (REASON 2.10 and
  7.5). A signed message holds each descriptor of the closure and names each document
  by its id only: a Peer goes to each peer at each hop, and a document with a
  restrictive license must not stop a node from sending its own Peer (REASON 2.9, the
  writer selects the entries). At a descriptor that repeats, the packer keeps only the formal and
  puts the full descriptor one time in the bibliography (#697). No reader refuses a
  message because of it. The receipts (`StartReceipt`, `TunnelCheckpoint`,
  `ObserveCheckpoint`), the pages of a balance statement and the messages of a
  `FaultEvidence` follow the rule of the Peer: the writer can leave out entries, and a
  reader accepts a body with the complete bibliography or with no bibliography. The
  bibliography is in the signed bytes, so the signature, `receipt_digest` and the digest
  of a `FaultEvidence` are over it: a reader must have all of it to calculate them. A copy
  whose bibliography was removed after the signature does not verify, and the reader
  refuses it as each body that does not verify
  (`tests/test_signed_bibliography_scope.py`). Not done: a reader does not use the bibliography as a source
  of descriptors yet; it uses only the files of `contract/descriptors/`.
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
  `ReputationOpinion.type` is a `Descriptor`: the off-chain proof writes the descriptor
  of the type, and the Ergo layer maps a `Descriptor` to R4 with the digest of its
  formal (`opinion_types.type_of_descriptor`).
- **No owner attestation and no `ledger_proofs`** (REASON 6.8). The code of the owner
  attestation and of `ledger_proofs` is removed from `src/`. Not done: the TUI still
  reads `ledger_proofs` (`src/commands/tui/src/peers.rs`, stage 7), and the tests that
  use the old message must change (stage 7).
- **R5 and the object of an opinion.** On Ergo, R5 now holds the bytes of the object, as
  the type gives them (done): `_looks_like_hex` and `_id_bytes` are removed. For the types
  of a node, the bytes are the bytes of the public key (the `peer_id` is their lowercase
  base 16 text), and for `plain-text` they are the UTF-8 bytes. The reader and the filters
  of the explorer use the same bytes. A `plain-text` box whose text looked like base 16
  digits reads as other text. `ReputationOpinion.object` is bytes, and the off-chain
  proof compares bytes (`offchain_proof.scores`). The web application of
  reputation-systems uses the same rule (`hexOrUtf8ToBytes`): see `TODO.md`, section 4.
- **Fault reports on a ledger.** Done in the off-chain proof (#704): a fault is an opinion
  of the type `celaut-node-fault` with amount 1 and a serialized `FaultEvidence` (the
  full descriptor of the reason and the signed messages that the node kept, or none).
  A receiver reads it and checks the messages with the public key of the accused only
  (`offchain_proof.apply_fault_report`). Still to do: nodo writes no fault box on Ergo
  (the faults stay in the off-chain proof), and it logs that one time. The signed messages
  make the content large, so the box must be in mode `id` (R6 is (true, true), R9 is the
  digest of the content), and nodo cannot publish a file by its digest yet (see the item
  about mode `id`). Before the code writes a fault box, it must add again the selection of
  the faults for the ledger (`ledger_fault_reports` and `add_fault_boxes` are removed; they
  wrote the old JSON in R9).
- **Known limits of the fault evidence (#704).** Found in review and not fixed in the
  first version:
  - *CPU of a long integer.* `integer_text` reads a text of any length, and the cost grows
    with the square of the length (1 000 000 digits take about 2 seconds). A page is read
    more than once, and `apply_evidence` and `receive` run `fault_proofs.check` before they
    look at who sent the proof. A key made for the purpose can make a node spend seconds on
    one proof. Needed: a read that does not grow with the square of the length, one read of
    each page, and the check of the sender before the check of the evidence.
  - *Integers in the JSON of a quote.* `json.loads` refuses an integer of more than 4300
    digits, so a `closes_at` of that size gives no fault, and a reader that follows the
    formal finds one. A number such as `1e400` reads as infinity, and `Infinity` and `NaN`
    are accepted. The formals do not say what a reader does with them.
  - *Record and score.* `apply_evidence` writes the record before it scores. If the node
    stops between the two steps, the fault is recorded and not scored. If the own path runs
    in that gap and the score then fails, neither path scores the fault. The own path
    (`penalise_once`) keeps its own record when the score returns `None`.
  - *Duplicate keys.* In the value of a movement the last of two equal keys wins
    (`ledger.parse_kind_value`). The formals do not say this.
  - *Other readers of an `Amount`.* `statement_check.advertised_rates`, `utils.from_amount`,
    `delegated_price`, `delegate_execution`, `offer_honor`, `peer_quotes` and
    `launch_service` still read the text of a peer with `int()`. They do not follow the
    rule of `integer_text`.
  - *Unused code.* `integer_text.is_integer_text` and `SQLConnection.fault_evidence_exists`
    have no caller in the code.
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
    `Service.Container`. Done for `GetMetrics`, `GetClientMetrics` and
    `ModifyServiceSystemResources`. Open: `InstanceState` has no field for an instance
    that the node suspended for lack of balance; the node sends `hibernated = true`.
  - `celaut.Hash` replaces `Metadata.HashTag.Hash`, and there is no index 5 (`Metadata`) in
    `StartService`, `GetServiceEstimatedCost` and `GetService`. `Metadata` does not exist
    now: the code uses it in `src/gateway/`, `src/virtualizers/`, `src/database/`,
    `src/manager/`, `src/commands/`, `src/core_services/` and `src/utils/filesystem_xattrs.py`.
    The packer output (`PackOutput_indices`) has no index 2 now. Done: the node keeps
    the ids and the local tags of a service in a local record, `registry.Metadata`
    (`protos/registry.proto`, never on the wire), with the field numbers of the old
    `Metadata`. The packer output has this record at index 2 again (a local protocol).
- **Resources as `Quantity`.** Done: `src/utils/quantities.py` reads and writes
  `Container.Resources`, `ArchitectureResources`, `ModifyServiceSystemResourcesInput` and
  `ConfigurationFile.initial_resources`. Inside the node the shape is the local
  `registry.Sysresources` and `registry.Resources`. `blkio_weight` has no formal and is
  not written. Open: `Device.resources`, `StartReceipt.reserved`, the TUI.
  - `ServiceTunnel` takes a `TunnelRequest` at index 1 (it replaces `TokenMessage` and
    `DescendantTunnel`) and a `Uri` at index 3.
  - Done (PR #702, stage 3 of round g): `Observe`, `Chat` and `GetChatThread` are not
    RPCs of the `Gateway`. `src/gateway/extension_services.py` serves `celaut.chat.Chat`
    (`Send`, `GetThread`) and `celaut.observe.Observe` (`Watch`) with typed messages, on
    the same servers (`src/serve.py`), and `BeeClient.chat` and `get_chat_thread` call
    them with `ChatStub`. A `ChatEntry` goes out in a `Signed` (`ChatAck.entry`,
    `ChatThread.entries`), with `prev_hash` and `client_ref` as `Hash`, and
    `ChatMessage.service` is the content hashes (the tags do not travel). The column
    `signature` of `chat_messages` keeps the `Signed` bytes in hexadecimal.
    Open questions:
    - The celaut-chat layer has no descriptor. The node hashes an entry as blake2b-256 of
      `celaut-chat-entry:` and the canonical encoding of the `ChatEntry` (with
      `client_ref`), and the start of a conversation as blake2b-256 of
      `celaut-chat-genesis:<client_ref hex>#<number>`. The layer must give these rules.
    - A message that the node stored before this change has a signature of the old text
      hash. The node gives it with no signature (a reader refuses it), and
      `nodo chat_export` refuses the conversation. Must the node sign the old rows again?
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


- **The domain of a network** (`Service.Network.domain`, done in `src/utils/network_domain.py`).
  The node knows a kind by the exact bytes of the formal of the files of
  `descriptors/networks/`, and refuses a network of another kind (`network_policy`, rule
  `unknown-kind`). It gives each domain one local name for its configuration, its policy
  lists and its logs: `*`, the host, `pow:<chain>`, or the value of the key `name` of a
  domain of celaut instances. The name is never sent. Local members are found by equal
  domains (formal and value). The packer reads the old form of `service.json` (a list of
  tags and a formal): each tag is one network, `pow.chain` becomes `pow.rules` and
  `pow.first_block` (the first block that the node knows for the chain), a host name
  gives `host`, and another tag gives a domain of celaut instances with the key `name`.
  A value `${NAME}` gives the setting `template`. The keys of a proof-of-work value that
  the formal does not name are refused ("Another key is not valid").
  - Open question: the grant of an ancestor (`match_networks`) keeps the rule of the old
    tags: two domains of one kind match if the keys of one are in the other with the same
    values. A parent with fewer keys grants more. Is a stricter rule necessary (equal
    domains only, or only the parent with fewer keys)?
  - Open question: a layer whose protocol has no formal is compared by its tags
    (`same_layer_protocol`). The contract compares formals only. Must a reader refuse such
    a layer?
- **Open questions of the stages 3 to 7 (PR comment 7425214458).** The maintainer did not
  answer yet. The code keeps the safest reading:
  1. A suspended instance: `InstanceState` says `hibernated = true`, as for a hibernated
     one. No new field or fact.
  2. `nodo pack` puts its local record at the index 2 of the packer output again (a local
     protocol, not the wire).
  3. `blkio_weight` has no formal: the packer does not write it.
  4. A request without `hibernated = false` does not wake a hibernated instance. The node
     does not keep the resources for the wake yet.
  5. `service.json` `on_filesystem = true`: the packer refuses it. It does not write a
     source `dependency_sources/service-file`.

- **Receipts are Signed messages.** Done: `src/identity/execution_receipt.py` signs a
  `StartReceipt`, a `TunnelCheckpoint` and an `ObserveCheckpoint` (extension) in a
  `Signed`. The salt of `envs_digest` is `ServiceInstance.envs_salt`. Every hash of a
  receipt is Blake2b-256 (`Hash.type` is the digest of the empty input). The digest of a
  receipt in the ledger is the hash of `Signed.body`. `StartReceipt.reserved` holds the
  resources as `Quantity` by formal. Not done: the facts
  `guest-kernel` and `device-models` (no virtualizer gives them in the form of the
  formals).
- **The binding of a client is a Signed Client.** Done: `GenerateClient` takes a `Client`
  and a `Signed` `Client`, `AssociateClient` takes a `Signed` `Client` and the `Client`
  and answers an `Ack` (`manager.associate_client_with_peer`). The signer is the peer.
- **The scheme of a signature is one Descriptor.** Done: the components of
  `Peer.SignatureScheme` and their comparison by tags are removed from
  `src/identity/node_identity.py`. A node compares `Signed.Body.scheme` by its formal.
- **The offer is a Signed EstimatedCost with terms.** Done: `src/utils/terms.py` writes
  and reads the promises `price-bound` and `launch-load` and the conditions `schedule` and
  `on-close`. `GetServiceEstimatedCost` answers a `Signed` offer, and
  `Configuration.offer` is that `Signed`. Not done: the tests of the closing class, of the
  delegated price and quote, and of the price bound still build the old fields; the
  `Peer` announcement of the activity window (`ActivityWindow`).
- **Open question: the offer of a price of a peer.** The node answers with its own
  `Signed` offer also when a peer runs the service. It signs it with `valid_until` 0 and
  no `launch-load`: it keeps no price of the peer. A node with no identity key refuses
  the call. Is this correct?
- **Open question: the value of `price-bound`.** The node writes the volatility `v` as
  `num/den` with `den` at most 1000000 (`Fraction.limit_denominator`). Is a fixed
  denominator necessary?
- **Open question: the hash of a movement.** The contract hashes the canonical encoding
  of the `BalanceMovement`. The database of a node holds hashes of the old text form.
  Must the node hash its chains again (a migration), or start a new chain?

## 2. Known state of the branch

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

## 3. Implementation stages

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
