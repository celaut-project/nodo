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

The inventory of the code (November 2026) found these, and the review of #699 on dev
`3549c9de` (December 2026) removed the ones that are done. Each one is a change of the
code, not of the contract.

- **Formal bytes.** The resources, the terms, the rates of the slots, the facts of an
  address and the domains of the networks are formals now. The match of the
  architectures and the network of a share still use tags (see their items below).
- **`node_protocol`.** The node checks only the tag `celaut-gateway`
  (`declares_gateway_layer` in `src/identity/transport_stack.py:188-190`, and
  `src/virtualizers/microvm/rootfs.py:458`). The subset check is a TODO there. It
  can use the claims of the type `descriptor-subset` that the node accepts (see the item on
  claims). The packer writes the full gateway stack when `service.json` has
  `uses_gateway`.
- **The folder of a descriptor is its place.** The formals have no `place=` line any more
  (`descriptors/REASON.md`, rule 2.1), and `facts/` has one folder for each place. The code
  in `src/` must get the descriptors of a place from the folder of that place (for example
  `policies.make(place, name)`), and must not hold its own `PLACE_*` constants and `places`
  sets (`src/utils/policies.py:40-48`). The ids of the formals changed: the code that holds an
  old id, and the tests, must read the files.
- **A service with two slots with the same port.** `Service.Api.slot` now says that no two
  slots have the same `port`. A node must refuse such a service (the `Service` is a
  requirement). Check that the code that reads a service, and the packer, apply this rule.
- **`BalanceMovement.kind` is a formal, and `detail` does not exist.** Done in the code
  (PR #702): the kinds are the descriptors of `descriptors/balance_movements/`,
  `BalanceStatement` goes out in a `Signed`, and `FaultEvidence` holds the reason as a
  descriptor and the pages and receipts as `Signed`. Still to do:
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
  - **A value with a list or a map.** `kind_value` writes it as JSON with sorted keys, and a
    boolean as `1` or `0`. The formals do not say this yet.
  - Other points: the search of a descendant by the kind `child-bound` is in the code; the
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
  priority, REASON 1.7). The fallback is still in `_score_for`
  (`src/utils/benchmark.py:200-215`) and in `src/packers/README.md`.
- **The bibliography as a source of descriptors.** The packer writes
  `Service.bibliography` and each writer of a signed message writes
  `Signed.Body.bibliography` (done). A reader does not use the bibliography as a source of
  descriptors yet; it uses only the files of `contract/descriptors/`.
- **Schemas.** `Signed.Body.context` is done: it is the schema built from the bytes of the
  `.proto` files (`src/identity/schemas.py`). Not done: (a) the packer writes no
  `Service.schema` (field 1); (b) a reader does not decide that two schemas agree by their
  lines of structure (stage 3). `src/utils/protocol_schema.py` is used only by
  `transport_stack` (`formal_conflicts`).
- **The configuration file.** The node always writes the ConfigurationFile to
  `/__config__` (`GUEST_CONFIG_TARGETS` in `src/virtualizers/microvm/rootfs.py:47`). It
  must write it only when the service has the setting
  `policies/container_init/config-file`, at the path of its value, and encode it in the
  schema of the service. The packer must write the setting `config-file` with the value
  `/__config__` for each service that reads the configuration (for example each service
  with `uses_gateway`). This needs `Service.schema` (item above).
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
- **A network share** names its network by its tag, and its id is a hash over the tag
  (`src/utils/shared_filesystems.py`: `network=<tag>` and
  `share_id = H("network", tag, formal, ...)`). The code must follow
  `policies/filesystem_entry/share`: the key `network` is the position of the network
  in `Service.network`, and the id is a SHA-256 over the bytes of the domain, as the
  formal says (key `share_id.network`).
- **Rules of the layer `celaut-gateway` that the code does not follow yet** (keys of the
  formal of `celaut-gateway.descriptor`):
  - `envs_digest`: the digest has the algorithm of the type of the `Hash`, and the text
    is the one of `canonical_envs` (`src/identity/execution_receipt.py`), with a `Hash`
    in place of a hex text.
  - `event_chain`: `chain_link` (`src/identity/execution_receipt.py`) writes a hex text
    and always uses BLAKE2b-256. The head is a `Hash` and the algorithm is its type.
  - `error.unknown_formal`: a node that refuses a service or a network for an unknown
    formal sends the status details `grpc-status-details-bin` with one `Any` of
    `celaut.Descriptor` for each formal. The code sends none.
- **The celaut-chat layer has no descriptor.** The node hashes an entry as blake2b-256 of
  `celaut-chat-entry:` and the canonical encoding of the `ChatEntry` (with `client_ref`),
  and the start of a conversation as blake2b-256 of
  `celaut-chat-genesis:<client_ref hex>#<number>`. The node keeps these hashes until the
  layer has a descriptor that gives the rules (answer Q4 of 7428309068 in comment
  7443029719).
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
- **Open question: the wake of a hibernated instance** (question 4 of PR comment
  7425214458, with no answer yet). A request without `hibernated = false` on a
  hibernated instance does not wake it. The contract says that its resources are the ones
  that it gets when it wakes. The node does not keep them yet.
- **Tests that skip because they import removed code.** The owner attestation and
  `ledger_proofs` are removed from `src/`, the docs and the TUI, but 31 tests skip with no
  failure because their module imports the removed code:
  `tests/test_low_priority_bug_sweep.py` (17 tests; it imports `set_owner_attestation`
  from `src.utils.contract_xattrs`, and the same guard hides tests that are not about the
  attestation) and `tests/test_signed_announcement_cache.py` (14 tests; it imports
  `src.reputation_system.fetch` and `proof_attestation`).
- **The docs of stage 7.** `docs/NETWORKS.md` (`protocol_stack`, `pow.chain`, and the text
  that says that unknown `pow.*` keys are kept), `docs/TUNNELING.md` (`TokenMessage`,
  `DescendantTunnel`, `slot`), `docs/PACKING.md` and `docs/USAGE.md` (`protocol_stack`,
  `pow.chain`) still describe the old messages. `docs/proposals/` is history.

### Decided, and not in the code yet

- **Chains already in a database.** No compatibility with old rows: a node does not keep
  the rows of the old text hash and does not use `hash_rule` 0. A node with an old
  database starts new chains and new accounts (comment 7436361051). The code still has the
  column `hash_rule`: `src/database/migrate.py`, `src/database/sql_connection.py` and
  `src/commands/statement.py`.
- **Chat messages stored before the `Signed` entry.** The node does not sign them again
  and does not give them with no signature: it drops them (comment 7436361051). The code
  still gives them with no signature (`_to_entry` in `src/manager/chat.py`).
- **Networks are selected by their domain, not by a tag** (#699, stage 3). The selection
  by the formal of the domain is done (`src/utils/network_domain.py`), but
  `LEDGERS_WITHOUT_URIS = ("bitcoin",)` is still in `src/manager/networks.py` and skips the
  tag `bitcoin`. Remove it. The docstrings of `src/manager/pow_networks.py` still say that
  a `pow.*` key that the node does not know is kept; the code refuses it.

### Deferred

These wait for a decision or for other work. They are not part of #699.

- **`Peer.rates` and `Peer.limits`.** The node writes neither (`ANNOUNCED_BY` in
  `src/gateway/utils.py`). When it writes them: the rates are exact integers in the unit of
  the formal (the configuration is in MU for each hour, so a rate for each second needs a
  unit that gives an integer), `scarcity_max_multiplier` is not a rate (it is a promise),
  and the limits are the ones that nodo enforces. Comment 7446058330, point 5:
  "`Peer.rates` in `src` stays for later." `node_advertised_rates()`
  (`src/utils/cost_functions/general_cost_functions.py`) still gives the old rates, with
  the multiplier and the truncation (`// HOUR_SECONDS`). No code of `src/` calls it, but
  `tests/test_node_advertised_rates.py`, the mocks of `tests/test_peer_activity_window.py`
  and `tests/test_announcement_change.py`, and `docs/PRICING.md` name it.
- **The facts `guest-kernel` and `device-models` of the start receipt** are always empty
  (`src/gateway/launcher/local_execution/local_execution.py`). Leave them out until a
  virtualizer gives them as formals (answer Q4 of 7427012294 in comment 7443029719).
- **PR #649** (devices with VFIO, attach at the start only) is a draft. Its tags
  `pci:<vendor>:<device>+<alg>:<hash>` become an architecture formal (the family that
  the software needs), a model fact, and the setting of the guest kernel. The price
  and the receipt read the model fact. A device benchmark that the node did not
  measure refuses. The receipt fields of its proto diff become `facts`. The PR writes
  the formals of `architectures/devices/` for the families that it can attach and
  test: one for each member (for example one for each CUDA compute capability). This
  work belongs in that PR, with `Device.resources` as `Quantity`.

## 2. Known state of dev

On dev `3549c9de`, the full suite (`python -m pytest tests --continue-on-collection-errors`,
as a user that is not root, with `TMPDIR` on a tmpfs) has 8 failures, 6945 passed tests,
47 skipped tests and no error of collection. No failure comes from the redesign:

- `test_commands_observe`, `test_peer_verify_and_pay_commands` and `test_pricing_model`:
  the unit of display (the tests expect ERG, the code shows MU).
- `test_commands_agent_views`: the status report of a node that is down.
- `test_install_unprivileged` and `test_nosudo_root_paths`: the text of the update of an
  install in `nodo.py`.
- `test_nosudo_p2`: the access to KVM with the groups of the unit.
- `test_prune_cache`: a mock of the stop of a registered instance.

Of the 47 skipped tests, 31 are the tests that import removed code (section 1). The others
need root and `yq` (8), `grpc_tools` (6) or `rootlesskit` (2).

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
