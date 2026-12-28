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

#699 closes after #722, #723 and #720 (Josemi, 2026-12-09 (chat)). Each other item that
is still open moves to a new issue, and is not part of #699. The items that moved to their
own issue have one line here that points to it.

Moved to a new issue, with no number yet. Until the issue exists, the item stays here in
full; then it becomes one line with its number:

- "The folder of a descriptor is its place".
- "A service with two slots with the same port".
- "`BalanceMovement.kind` is a formal" (the parts that are still to do).
- "Limits of the fault reports that a node receives (#704)".
- "The order of the lists of the `Service`".
- "The bibliography as a source of descriptors".
- "Fault reports on a ledger" and "A setting of the node to publish faults on a ledger".
- "Known limits of the fault evidence (#704)".
- "The content of a box in mode `id`".
- "The box about the node itself, and the discovery of peers on a ledger" (done in #732; the check against a live explorer is not).
- "The explorer search of boxes of the contract".
- "Rules of the layer `celaut-gateway` that the code does not follow yet".
- "The celaut-chat layer has no descriptor".
- "The references follow the block `NAMES`".
- "The retention of an account".
- "`Container.filesystem` holds the serialized `Filesystem`".
- "Open question: the wake of a hibernated instance".
- The open items of `TODO.md`, sections 2, 3 and 4 (the formal of `config-file` in
  section 2 is task 4 of #712).

- **Formal bytes.** The resources, the terms, the rates of the slots, the facts of an
  address and the domains of the networks are formals now. The match of the
  architectures (#714) still use tags.
- **`node_protocol`** and its subset check: #716.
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
- **Claims of synonym and of subset** (store, classes, and their use where formals are
  compared): #716.
- **Benchmarks** (no fallback to the next larger working set): #715.
- **The bibliographies of #784.** Done in the code. Still to do: the lexicon `celaut-core`
  has no entry for `NetworkResolutionRequest`, `ResourceAvailabilityRequest` and
  `TunnelAddress`. A change to that lexicon changes the id of most formals.
- **The bibliography as a source of descriptors.** The packer writes
  `Service.bibliography` and each writer of a signed message writes
  `Signed.Body.bibliography` (done). A reader does not use the bibliography as a source of
  descriptors yet; it uses only the files of `contract/descriptors/`.
- **`Service.schema` and the configuration file** (#712). Done: the packer writes
  `Service.schema`, the schema of the `Service` message itself. Its formal gives `base`
  (the stone), `class`, `documents` (the text of the messages of its own schema only, with the comments), `language` and `type`, and `Service.bibliography` holds the documents. The
  setting `config-file` gives the path of the configuration file: the packer writes it
  only with `"config_file": true` in `service.json`, and the node writes the file only
  with the setting. Still to do: the check of two schemas by their lines of structure
  (#716), and the key `prose-language`, which needs a document of ASD-STE100.
- **Fault reports on a ledger.** Done in the off-chain proof (#704): a fault is an opinion
  of the type `celaut-node-fault` with amount 1 and a serialized `FaultEvidence` (the
  full descriptor of the reason and the signed messages that the node kept, or none).
  A receiver reads it and checks the messages with the public key of the accused only
  (`offchain_proof.apply_fault_report`). Still to do: nodo writes no fault box on Ergo
  (the faults stay in the off-chain proof), and it logs that one time. The signed messages
  make the content large, so the box must be in mode `id` (R6 is (true, (false, true)), R9 is the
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
- **The box about the node itself, and the discovery of peers on a ledger.** Done (#732):
  the box about the node itself has an empty content, and nodo writes no `Peer` in R9. The
  node publishes one locator (`opinion_types/celaut-node-locator`) for each global address
  of its gateway, if `general_flags.SUBMIT_NETWORK_ADDRESS_TO_REPUTATION_PROOF` is true, and
  `well_reputed_peers` finds peers from the locators of any publisher: it connects, asks
  `GetPeerInfo`, and accepts the `Peer` only if its signer is the object of the locator. A
  locator that did not change is not spent again, a changed address replaces its box
  (`locator_refresh_tick`), and the filter of ERG
  (`ledgers.ergo.reputation.DISCOVERY_MIN_LOCKED_ERG`) stays for that reader. Not done: a
  locator is checked only against boxes written by hand in the tests. Nobody has run the
  transaction that writes the boxes, or the reader, on a live chain (see the next item).
- **The explorer search of boxes of the contract.** The template hash of the ErgoTree
  (`e94a322a...`, in `tests/test_node_reputation.py`) comes from the bytes of the tree. The
  contract is not on the chain, so nobody has checked it, or the filter of R4 and R5 by
  rendered value, against the explorer. Check both when the first box exists.
- **Rules of the layer `celaut-gateway` that the code does not follow yet** (keys of the
  formal of `celaut-gateway.descriptor`):
  - `envs_digest`: the digest has the algorithm of the type of the `Hash`, and the text
    is the one of `canonical_envs` (`src/identity/execution_receipt.py`), with a `Hash`
    in place of a hex text.
  - `event_chain`: `chain_link` (`src/identity/execution_receipt.py`) writes a hex text
    and always uses BLAKE2b-256. The head is a `Hash` and the algorithm is its type.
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
  - Decided (Josemi, 2026-12-09 (chat)), implemented by PR #721 (open): in the grant of an ancestor
    (`match_networks`) the parent with fewer keys grants more, and the rule is written in
    the formal of the network kind; a reader ignores a layer whose protocol has no formal,
    and does not refuse the message.
- **Open question: the wake of a hibernated instance** (question 4 of PR comment
  7425214458, with no answer yet). A request without `hibernated = false` on a
  hibernated instance does not wake it. The contract says that its resources are the ones
  that it gets when it wakes. The node does not keep them yet.
- **The 31 tests that skip because they import removed code**: PR #720.
- **The docs of stage 7** (networks, tunneling, packing and usage): #718.

### Deferred

These wait for a decision or for other work. They are not part of #699.

- **Claims of synonym and of subset on a ledger** (#791, #849). Done: `nodo claims publish`
  writes the box and keeps the `Signed`, the RPC `GetObject` gives it by its digest, and a
  reader gets the `Signed` of a box that it does not hold from its peers. Limits of this
  version, which the contract does not say:
  - `GetObject` gives the `Signed` of the claims that the node published, and nothing else.
    A node does not give a `Signed` that it got from another node, so a claim is available
    only while its publisher is reachable, or a node holds it already.
  - A reader asks only its peers. A box does not say which node published it.
  - A reader asks only for a box whose proof has credibility, and it has limits on the
    digests, the peers and the time of one refresh, and on what it keeps
    (`src/reputation_system/claim_fetch.py`). It takes only a `Signed` with one opinion.
    A box of a proof with no credibility has no derivation verified.
  - `GetObject` does not give the other objects that a box names by digest: for example the
    content of a box in mode `id` (see "The content of a box in mode `id`").
- **`Peer.rates` and `Peer.limits`** (deferred): #717.
- **The facts `guest-kernel` and `device-models` of the start receipt** (blocked): #719.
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

Of the 47 skipped tests, 31 are the tests that import removed code (PR #720). The others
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
