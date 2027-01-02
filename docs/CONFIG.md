# Configuration Reference (`config.yaml`)

Nodo reads a single `config.yaml`, created from
[`config.example.yaml`](../config.example.yaml) at install time. It lives in the
installation root (`TARGET_DIR`, default `/nodo`), i.e. `/nodo/config.yaml`. The
`main.MAIN_DIR` value inside it is the same root.

## Edit it with `nodo tui`

The All page is the supported way to change a value, because it is the only one
that does all four things a change needs:

1. **Validates** the value against the key's type before it lands.
2. **Backs up** the previous file to `config-<YYYYMMDDHHMMSS>-<nnnn>.yaml` beside it.
3. **Writes** in place with `yq -i`, preserving comments.
4. **Restarts nodo** — and puts the backup straight back if the node does not come
   up on the new file.

The four are one transaction, so the file always describes the node that is running,
and a change that cannot be started into is undone rather than left on disk. The Policies
page is the same mechanism at a coarser grain: it groups these keys into the decisions
an operator actually makes, and one of its levers or profiles writes several keys as a
single change. See [the TUI reference](../src/commands/tui/README.md#applying-a-change).

> **No root:** a restart needs root and stops all instances. If the node is serving and
> you do not run as root, the change goes to `config.pending.yaml` and the node does not
> restart. The node applies the file at its next start. See
> [Staged changes](USAGE.md#staged-changes-no-root).

> ⚠️ **`config.yaml` is read once, when the node starts.** Nothing watches the file.
> A running node keeps serving the configuration it booted with, however many times
> the file changes underneath it. That is deliberate: everything derived from a config
> value — the identity keypair, the TLS certificate peers pin against this node's
> `peer_id`, the interpolated paths — is then fixed for the life of the process
> instead of drifting out of step with it mid-run.
>
> So if you edit the file by hand, **restart the node yourself**:
>
> ```bash
> sudo nodo daemon restart
> ```
>
> Until you do, the edit is invisible to the running node — and worse, it is not
> safe: nodo rewrites the whole file from the configuration it loaded whenever it
> persists a value of its own (`ledgers.ergo.NODE_URL`, a reputation proof id), which
> silently reverts a hand edit that has not been restarted into. There is no
> validation and no backup on that path either. Hand-editing is for a node that is
> stopped.

## What writes `config.yaml`

Four paths, and every one of them snapshots the file to
`config-<YYYYMMDDHHMMSS>-<nnnn>.yaml` before overwriting it (the ten most recent are
kept). The stamp is UTC and the four trailing digits are random, so two writes inside
the same second get a snapshot each instead of the second overwriting the first's:

| Writer | What it writes | Restart |
|---|---|---|
| `nodo tui` | whatever you edit, in one `yq` invocation | Restarts the node, and reverts the file if it does not come back. |
| A CLI command — `nodo sync_reputation_proof`, `nodo submit_reputation` | `ledgers.ergo.reputation.REPUTATION_PROOF_ID` | Restarts a serving node once it sees the file changed. Needs root; if the restart cannot happen the command says so and names the fix. |
| The daemon itself | `ledgers.ergo.NODE_URL` when the configured Ergo node stops answering, the proof id when it submits one, and the `-1`s of `benchmark.BY_ARCH` once the benchmark core service has measured them | None needed — the process that wrote the value is the one running on it, and the value is live in memory the moment it is set. |
| First load, on any process | resolves `auto` values (`network.GATEWAY_PORT`, `identity.MNEMONIC`, `ledgers.ergo.WALLET_MNEMONIC`) and interpolated paths | None — this happens before the node serves. |

A hand edit is the one write with none of that: no validation, no backup, no restart.

> ⚠️ nodo **rewrites** `config.yaml` on its first load: `auto` values such as
> `network.GATEWAY_PORT`, `identity.MNEMONIC` and `ledgers.ergo.WALLET_MNEMONIC` are resolved to
> concrete values, and the file is re-dumped with `yaml.safe_dump`. This **strips
> all comments**, alphabetizes keys, and persists already-interpolated paths. So a
> live `config.yaml` is uncommented and reordered; `config.example.yaml` remains
> the commented reference.

This page documents the load-bearing keys. `config.example.yaml` is the most
complete reference — when in doubt, read it (though at least one live key,
`packer.PACKER_HEALTH_TIMEOUT`, is read by code but absent from the example).
Values below are the shipped defaults.

> Paths in `config.yaml` may reference other fully-qualified keys such as
> `${main.STORAGE}`; nodo expands them (see the `main` note below). After moving any
> runtime/binary, update the matching `dependencies.*` key and restart
> `nodo.service`.

## `main` — paths

| Key | Default | Meaning |
|---|---|---|
| `main.MAIN_DIR` | `/nodo` | Installation root. |
| `main.STORAGE` | `/nodo/storage` | Node storage root. |
| `main.CACHE` | `${main.STORAGE}/__cache__/` | Build/scratch cache. |
| `main.REGISTRY` | `${main.STORAGE}/__registry__/` | Service specification registry. |
| `main.METADATA_REGISTRY` | `${main.STORAGE}/__metadata__/` | Service metadata. |
| `main.BLOCKDIR` | `${main.STORAGE}/__block__/` | Content-addressed blocks (large files). |
| `main.DATABASE_FILE` | `${main.STORAGE}/database.sqlite` | SQLite database. |
| `main.MAX_SERVICE_RECEIVE_SIZE` | `17179869184` | The most bytes that the node writes to disk for one service that a remote sends. See [the limits of a receive](#the-limits-of-a-receive). |

> Interpolation only expands the **fully-qualified**, dot-flattened form
> `${main.STORAGE}` — a bare `${STORAGE}` is left literal. `install.sh`
> (`sync_config_main_paths`, re-run by `nodo update`) always sets `main.MAIN_DIR`
> to the install directory. It rewrites the other `main.*` keys to absolute paths
> only while they are empty, still the example's `/nodo...`, or a `${main.*}`
> placeholder (resolved against the effective `STORAGE`). Any other value is a
> relocation by the operator and is kept, with a one-line `Keeping main.<KEY>`
> notice when it differs from the install-dir default, so `nodo update` never
> points the node at a new, empty database.

The KyA acceptance marker is `${main.MAIN_DIR}/storage/.acceptedkya` — it derives
from `MAIN_DIR`, **not** from `main.STORAGE`, so relocating `STORAGE` does not move
it (see
[`USAGE.md`](USAGE.md#non-interactive-use-automation--agents-️)).

### The limits of a receive

A node writes some messages of a remote to disk. Each one has a limit:

| Message | Limit |
| --- | --- |
| A service in a `StartService` or `GetServiceEstimatedCost` request, or in the `GetService` answer of a peer | `main.MAX_SERVICE_RECEIVE_SIZE` (16 GiB) |
| The information of a peer (`GetPeerInfo`, `ListPeers`) and a succession (`Get`, `Push`) | 256 MiB, not configurable |

The count is the bytes that the receive writes, so a block that the node holds does not count.
The node refuses a larger message and removes what it wrote of it. The complete blocks that it
stored stay, and `nodo storage:prune_blocks --remove` removes them.

The limit is for one message. A stream with many messages has no limit to its total.
`nodo import` and a local pack have no limit. A value that is not a whole number of 1 or more
stops the node at start. Empty: the default.

A node holds the other messages in memory. None of these limits is configurable:

The `Client` is the first message of each request that has one. The node checks it before it
reads the rest of the request. A local instance is identified by its address and needs no
`Client`. The node saves nothing for a caller that is not identified.

| Message | Limit |
| --- | --- |
| The request of `StopService`, `ModifyDeposit`, `GetPeerInfo`, `ListPeers`, `GetReputationProofs`, `GetObject`, `GenerateDepositToken`, `GetService`, `GetMetrics`, `GetClientMetrics` and of a succession `Get` | 64 KiB |
| The answer of `StopService`, `ModifyDeposit`, `PushReputationProof`, `LocateShare`, `IntroducePeer`, `AssociateClient`, `GenerateDepositToken`, `Payable`, `GetClientMetrics` and of a succession `Push`, and the hash of a `GetService` answer | 64 KiB |
| The `Client` of a request, and the request of a `StopService`, `ModifyDeposit` or `ModifyServiceSystemResources` caller that is not identified | 64 KiB |
| The `Client` of `GenerateClient` | 64 KiB |
| The binding of `GenerateClient`, which the node reads after it made the client | 1 MiB |
| The first message of `ServiceTunnel` (`TunnelRequest` or `TunnelAddress`) | 4 MiB |
| All other messages, which can carry documents | 256 MiB |

## `dependencies` — local runtimes

Portable runtimes installed under `MAIN_DIR` (not system-wide): `python`, `java`,
`rust`, `yq`, `buildkit` and `tor`. Override only to relocate the toolchain.

| Key | Default | Meaning |
|---|---|---|
| `dependencies.rust.RUNTIME_ROOT` | `${main.MAIN_DIR}/runtime/rust` | This node's Rust toolchain. `RUSTUP_HOME` and `CARGO_HOME` are placed inside it, and `cargo`/`rustc` are resolved at fixed paths under it. |
| `dependencies.rust.INSTALL_TOOLCHAIN` | `false` | Install Rust even when this host needs no compiler. |

`rust` is self-contained for the same reason `python` is, and it was not always.
rustup's stock defaults install into `$HOME/.cargo` and announce themselves by
editing a shell profile, so the toolchain the installer put in was invisible to
every process that ran afterwards — `nodo tui` reported Rust missing and
reinstalled it on **every** launch, into whichever `$HOME` the invocation
happened to have (issue #375). The node now resolves its own `cargo` at a path it
computes from `RUNTIME_ROOT`, and asks no `$PATH` and no `$HOME` about it. An
existing `~/.cargo` is never read, moved or removed: it is the operator's.

`INSTALL_TOOLCHAIN: false` does **not** mean the TUI is unavailable. Rust is
needed for exactly one thing here — building `nodo tui` — and CI publishes that
binary per target with its `rustc -vV` host triple beside it
(`.github/workflows/tui-release.yml`). The installer fetches the one matching
this host, verifies the marker names this host, and skips the toolchain
entirely; only a host with no usable prebuilt installs a compiler. Set it `true`
on a machine you develop on, where you want the toolchain regardless.

`dependencies.buildkit.*` (`BIN`, `DAEMON_BIN`, `BUILDKIT_SOCKET`) is an
**optional, node-local** toolchain used **only** by the local packer
(`packer.local: true`). It is **not** installed at node-install time — nodo runs
`bash/install_buildkit.sh` on demand and drives its own **rootless** builder under
`MAIN_DIR`, never a system-wide daemon. Because the builder runs as the invoking
user, `nodo pack` needs no privileges at all.

`dependencies.tor.RUNTIME_ROOT` (`${main.MAIN_DIR}/runtime/tor`) is the same kind of
optional, node-local dependency. It holds nodo's own copy of Tor. See
[`routing`](#routing--peers-that-are-not-on-the-clearnet).

## `virtualizers` — execution runtime

Cloud Hypervisor (`ch`) runs everything of the host's own architecture, under
KVM; QEMU (`qemu`) runs the rest, under TCG software emulation. The Docker
virtualizer was removed, so the node needs no local Docker install to *run*
services. Which backend a given service takes is decided per service by
`src/virtualizers/selection.py` — never configured.

| Key | Default | Meaning |
|---|---|---|
| `virtualizers.DEFAULT_VIRTUALIZER` | `ch` | Native backend. The per-service choice is derived, not read from here. |
| `virtualizers.qemu.ENABLE` | `true` | Execute FOREIGN-arch services under emulation. Off = serve only the host's arch. See *Which architectures the node can execute* below. |
| `virtualizers.qemu.BINARY_PATHS` | (from `PATH`) | Per-arch `qemu-system-<arch>`. Empty resolves the well-known name on `PATH`. |
| `virtualizers.qemu.CPU_MODEL` | `max` | QEMU `-cpu` model under TCG. |
| `virtualizers.qemu.GUEST_NETWORK_READY_TIMEOUT_S` | `120` | Emulated boots reach the console far slower than KVM ones; this is the CH timeout's looser twin. |
| `virtualizers.ch.BINARY_PATH` | (set at install) | Cloud Hypervisor binary. |
| `virtualizers.ch.KERNEL_PATHS` / `INITRAMFS_PATHS` | per-arch | Guest kernel/initramfs per `linux/amd64` \| `linux/arm64`. Both are downloaded at install time from the `guest-kernel-vN` release (pinned as `GUEST_KERNEL_VERSION` in `install.sh`): the kernel is not taken from the host's `/boot`, and the initramfs is not built on the host — CI builds it from `bash/build_ch_initramfs.sh`, which is byte-reproducible, so the same commit and busybox reproduce the published image. |
| `virtualizers.ch.NETWORK_MODE` | `tap_bridge` | Guest networking mode. |
| `virtualizers.ch.MIN_MEM_MIB` / `DEFAULT_MEM_MIB` | `128` / `256` | Boot memory floor / default. |
| `virtualizers.ch.SECURITY.*` | — | rootfs path confinement, device-node policy, trusted-service allowlists. |

## Which architectures the node can *execute*

**There is no config key for this.** `SUPPORTED_ARCHITECTURES`
(`src/utils/architectures.py`) is *derived*, from two things the node can check:

1. the **host's own architecture**, which Cloud Hypervisor boots under KVM;
2. plus every **foreign architecture QEMU can emulate here** — which needs
   `virtualizers.qemu.ENABLE` (on by default), the `qemu-system-<arch>` binary,
   and that arch's guest kernel/initramfs on disk. The installer provisions the
   guest assets for *both* architectures and installs the foreign emulator, so a
   default install executes both.

So a node advertises exactly what it can boot, and the way to change that is to
change what is installed — or set `virtualizers.qemu.ENABLE: false` to serve only
the host's own arch. An arch whose emulator or guest assets are missing is
silently not advertised, which is why a node never fails a launch on an arch it
claimed.

This replaces the old `builder.ARM_SUPPORT` / `builder.X86_SUPPORT` pair, which
could disagree with reality in both directions — set to `true` on a host that
could not run that arch, a service was accepted and then died deep inside the CH
build looking for a guest kernel that was never installed. Both keys are now
**rejected**: a config that still carries either one stops the node with a
`ConfigValidationError` (`src/utils/config_validation.py`), so delete them.

Do not confuse any of this with the packer-side pair below
(`packer.ARM_PACKER_SUPPORT` / `X86_PACKER_SUPPORT`), which only affect what
`nodo pack` builds/announces. Those stay explicit flags, and the installer *does*
pin them to the host arch: a local build runs the target's own toolchain and nodo
installs no binfmt handler, so cross-arch *packing* genuinely cannot work.

## `instances` — dead instances

When an instance dies, the node keeps its row (`killed_at`, `death_reason`) and, for
a local instance, its logs under `${main.STORAGE}/instances_dead/<id>/`. A dead
instance never starts again.

| Key | Default | Meaning |
|---|---|---|
| `instances.DEAD_RETENTION_DAYS` | `14` | Delete a dead instance after this many days. `0` turns the limit off. |
| `instances.DEAD_MAX_ROWS` | `200` | Keep at most this many dead instances. The oldest are deleted first. Local and delegated instances count separately. `0` turns the limit off. |
| `instances.DEAD_LOG_MAX_BYTES` | `1048576` | Keep the last bytes of each guest log, up to this size. |
| `instances.SUSPENDED_GRACE_SECONDS` | `604800` | An instance whose balance reaches 0 is suspended, not killed: its VM stops and its disk and address stay. This is how long it waits for a top-up before it is deleted. `0` deletes it at once. `nodo burnall` deletes these disks whatever this says. |
| `instances.REVIVE_FAILURE_GRACE_SECONDS` | `86400` | A suspended instance that has MU is started again on its own disk. One that cannot be started (its service is gone from the registry, the host has no room for it) is stopped with a refund once its revives have failed for this long in a row, counted from the first failure and kept in the database. It dies with the cause it was suspended for. A revive that works resets the count. `0` stops it at the first failure. A revive that the node refuses because of [firewalld](FIREWALL.md#firewalld-with-the-iptables-backend) does not count, and resets the count. The same applies to an instance with a shared directory whose [state the node cannot read](SHARED_FILESYSTEMS.md#a-share-state-that-the-node-cannot-read): the node keeps its disk and starts it again when the state can be read. One failure does not wait: a suspended guest whose share ended with its exporter is stopped at once (see [Shared filesystems](SHARED_FILESYSTEMS.md)). |
| `instances.MAX_SUSPENDED_PER_FATHER` | `10` | How many instances out of balance one father may keep suspended. They hold a disk and an address and pay nothing for them; over the cap, the father's oldest are deleted (with a refund) when the next one is suspended. `0` is no cap. |
| `instances.MAX_SUSPENDED_DISK_GIB_PER_FATHER` | `20` | The same, for the disk those instances hold, in GiB. `0` is no cap. Independently of both caps, a launch (or a revive) refused for disk alone, or one that finds no free address in the guest subnet, first deletes the oldest suspended instances out of balance, from any father, and tries again. A suspended instance that has MU (an internal failure, or one that was topped up) is never deleted this way. |
| `instances.STOP_GRACE_SECONDS` | `15` | A service can declare a notice (`"notice": true` in `service.json`, the policy `container_init/notice`, see `docs/PACKING.md`). Before the node stops it, or hibernates it, for a father (`nodo kill`, `StopService`, a father that hibernates it) or for the close of the activity window, the node writes `STOP <t>` or `HIBERNATE <t>` to `/dev/hvc0` of its VM, where `<t>` is the unix time at which the node stops the VM whatever happens. The node stops or hibernates it at `<t>`, or when the VM ends if that is earlier, as before; `StopService` and `nodo kill` wait for the stop before they answer; a hibernation that a father asks for does not wait, and the maintenance tick ends it. Each `StopService` call that waits holds one worker of the gateway server (30 workers; 10 for the onion service), so a long wait lets a few stops delay the other calls. A node that delegated an instance waits for the notice of its peer. This setting is that time, in seconds. A service that declares the notice but never reads the device makes the node wait all of it at each stop; its author should remove `"notice": true`, or set `"notice": false`. A service with no declaration is stopped at once. `0` turns the notice off for every service. Must be a whole number, 0 or more. The wait is not a charge-free window: the instance is alive and is charged as always. |

## `ledger` — balance movements

Every change of the balance of a client or an instance is one row of the ledger, written
in the same transaction as the balance. The rows of an account are a chain of hashes, and
the owner of the account reads them with `GetBalanceStatement`, signed by this node. A
node that delegates work reads the statements of its own account on its peers. See
[`REPUTATION.md`](REPUTATION.md#what-a-peer-charges-from-its-statements).

Every write waits up to 30 seconds for the database file, which the commands of the CLI
write to from their own process.

| Key | Default | Meaning |
|---|---|---|
| `ledger.RETENTION_DAYS` | `0` | The days that the movements of a dead account are kept after its last movement. `0` keeps them for ever. The movements of an account that lives, and of an account with a live descendant at any depth, are never deleted. A dead account is deleted whole. The row of a dead instance stays while its account has movements. Records that are not statements (start attempts, top-up reservations, failed reads) use 30 days when this is `0`. |
| `ledger.MAX_STATEMENT_ROWS` | `1000` | The most movements that one statement returns. The statement holds the first ones of the range, and the caller asks again from the last seq that it got. |
| `ledger.MAX_DESCENDANT_DEPTH` | `8` | How many levels below an account a read of a descendant looks. It applies to the chains of this node: the hops to other nodes are limited by `network.RECURSION_MAX_HOPS`. |
| `ledger.MAX_DESCENDANT_ACCOUNTS` | `200` | How many accounts one read of a descendant looks at. Each account is looked at once, so a loop in the data ends. |
| `ledger.MIN_PEER_RETENTION_DAYS` | `7` | The shortest retention that a peer is held to. A gap in its statement after the last movement that this node checked is excused by the retention that the peer announces, and never by less than this. Where there is no child, our account is read again when its mark is older than a tenth of this. |
| `ledger.MAX_STATEMENT_PAGES_PER_TICK` | `4` | The most pages that one read of our account on a peer takes. A reader that is behind goes on at the next read. |
| `ledger.STATEMENT_READ_EVERY_TICKS` | `30` | The ticks between two reads of our account on a peer, and between two reads of the statement of a delegated child. A read costs MU, and the rows are kept for the retention, so reading less often only delays a detection. It is held to a tenth of `MIN_PEER_RETENTION_DAYS`. |

## `receipts` — execution receipts

A caller of `ServiceTunnel` (with the setting `receipts` in `TunnelRequest.policies`) or of `Observe` (with
`include_receipts`) gets signed checkpoints of the execution receipt of the instance. See
[`EXECUTION_RECEIPTS.md`](EXECUTION_RECEIPTS.md#implementation-status). A caller that
does not ask gets none, and nothing is hashed for it.

| Key | Default | Meaning |
|---|---|---|
| `receipts.CHECKPOINT_BYTES` | `1048576` | Sign a checkpoint when this many bytes passed in the stream since the last one. |
| `receipts.CHECKPOINT_SECONDS` | `5` | Sign a checkpoint when this many seconds passed since the last one, if there was new traffic. An idle stream gets none. |

## `reputation` — off-chain reputation

The node signs its opinions about its peers with its identity key, in a
`ReputationProof`, and other nodes get it with `GetReputationProofs` (#652). A proof has a
score for each peer and a report for each fault that the node found in the statements of
a peer. A report holds the signed statements and receipts that prove the fault, when they
prove it alone. See [`REPUTATION.md`](REPUTATION.md#off-chain-reputation).

| Key | Default | Meaning |
|---|---|---|
| `reputation.SHARE_OFFCHAIN_PROOFS` | `true` | Answer `GetReputationProofs`: the proof of this node, then the proofs of other nodes that it keeps. When false, the answer is empty. |
| `reputation.PULL_OFFCHAIN_PROOFS` | `true` | Ask one random peer for its proofs at each interval. |
| `reputation.OFFCHAIN_PULL_INTERVAL_SECONDS` | `300` | The time between two pulls. |
| `reputation.MAX_OFFCHAIN_PROOFS_PER_RESPONSE` | `25` | The most proofs in one answer, and in one pull. A proof that is refused counts too. |
| `reputation.MAX_OFFCHAIN_PROOF_BYTES` | `16777216` | A received proof above this size is refused. |
| `reputation.MAX_OFFCHAIN_BYTES_PER_RESPONSE` | `4194304` | The most bytes in one answer of `GetReputationProofs`. The proof of this node goes first and always; a kept proof that does not fit is skipped. |
| `reputation.PULL_CALLS_PER_CLIENT_PER_HOUR` | `24` | The calls of `GetReputationProofs` that one client may make in an hour. The pull of another node is 12 an hour by default. Over it, the call is refused. `0` refuses all. |
| `reputation.PULL_BYTES_PER_CLIENT_PER_HOUR` | `16777216` | The bytes of proofs that one client may take in an hour. |
| `reputation.PULL_GLOBAL_CALLS_PER_MINUTE` | `60` | The calls of `GetReputationProofs` of all clients together in a minute. A client costs little to make at first, so this bounds an operator with many. |
| `reputation.ACCEPT_OFFCHAIN_PUSH` | `true` | Take the proofs that other nodes give with `PushReputationProof`. When false, every call is refused. |
| `reputation.PUSH_ONLY_FROM_PEERS` | `true` | Take a pushed proof only from a client that a peer of this node bound to its key. |
| `reputation.PUSH_CALLS_PER_CLIENT_PER_HOUR` | `12` | The pushes that one client may make in an hour. |
| `reputation.PUSH_BYTES_PER_CLIENT_PER_DAY` | `2097152` | The bytes that one client may push in a day, refused proofs included. |
| `reputation.PUSH_GLOBAL_CALLS_PER_MINUTE` | `60` | The pushes of all clients together in a minute. |
| `reputation.OBJECT_CALLS_PER_CLIENT_PER_HOUR` | `64` | The calls of `GetObject` that one client may make in an hour. The bytes that it gets count in `PULL_BYTES_PER_CLIENT_PER_HOUR`. `0` refuses all. |
| `reputation.OBJECT_GLOBAL_CALLS_PER_MINUTE` | `60` | The calls of `GetObject` of all clients together in a minute. |
| `reputation.PUSH_OFFCHAIN_PROOFS` | `true` | Give the proof of this node to a few random peers when its fault reports change. |
| `reputation.PUSH_OFFCHAIN_FANOUT` | `3` | The most peers that get a push. |
| `reputation.PUSH_OFFCHAIN_MIN_INTERVAL_SECONDS` | `300` | The least time between two pushes. |
| `reputation.MAX_FAULT_REPORTS` | `64` | The most fault reports in the proof of this node. Reports with evidence come first. |
| `reputation.MAX_FAULT_REPORTS_ON_LEDGER` | `0` | No effect now. The node writes no fault box on Ergo: a content with signed messages needs mode id, which needs a file by its digest (`contract/PENDING.md`). The faults stay in the off-chain proof. |
| `reputation.PUBLISH_FAULT_EVIDENCE` | `true` | Put the evidence of the faults that this node found itself in its off-chain proof. The evidence is pages that the accused peer signed about the accounts of this node: amounts, `instance_ref`, `execution_name` and receipt digests, so every node that gets the proof can read them. `false` reports those faults with no evidence: other nodes cannot check them and do not score the accused peer for them, and no box for them goes on Ergo. Evidence that this node received from other nodes is not covered: it is already public (#658). |
| `reputation.MAX_OFFCHAIN_PROOF_AGE_DAYS` | `30` | The days that a kept off-chain proof of another node counts, from the date that its publisher signed. A proof that is older is refused when received, and dropped from the kept ones at the next scoring, so an old opinion does not keep its weight while its publisher is a peer (#659). `0` is no limit. |
| `reputation.MIN_OFFCHAIN_POW_BITS` | `0` | The fewest bits of proof of work that an off-chain proof needs. The work is the number of leading zero bits of the digest of the proof, so each bit doubles the tries. A proof with fewer is refused when received and dropped from the kept ones. `0` keeps every proof. At most `32` (#677). |
| `reputation.TARGET_OFFCHAIN_POW_BITS` | `0` | The bits that give a proof its whole voice. The voice is multiplied by `min(1, 2^(bits − TARGET))`: linear in the work, so a publisher that splits its work between identities has no more voice. Above `0`, this node also looks for the nonce of its own proof (at least `MIN_OFFCHAIN_POW_BITS` bits), in a thread. `0` switches the weight by work off. At most `32` (#677). |
| `reputation.FAULT_EVIDENCE_RETENTION_DAYS` | `90` | The days that the evidence of a fault is kept. `0` keeps it for ever. |
| `reputation.FAULT_TOMBSTONE_RETENTION_DAYS` | `365` | The days that the key of a fault scored from evidence is kept. It stops the same fault from being scored again after its evidence is deleted. Keep it above `FAULT_EVIDENCE_RETENTION_DAYS`. `0` keeps it for ever. |
| `reputation.SHARE_SUCCESSIONS` | `true` | Answer `Get` of `celaut.succession.Successions` with the successions of an identity that this node holds (#730). When false, the answer is empty. |
| `reputation.PULL_SUCCESSIONS` | `true` | Ask one random peer for its successions at each interval. |
| `reputation.SUCCESSION_PULL_INTERVAL_SECONDS` | `300` | The time between two pulls of successions. |
| `reputation.ACCEPT_SUCCESSION_PUSH` | `true` | Take the successions that other nodes give with `Push`. Any client may push, not only a peer: a node that has just changed its key is not a peer of the nodes that it tells, and a succession verifies by itself. When false, every call is refused. |
| `reputation.SUCCESSION_ONLY_KNOWN` | `true` | Keep only a succession of which one identity (the old one or the new one) is a peer of this node. A succession costs two keys, so a node that kept all of them would be a free store for anybody. |
| `reputation.MAX_SUCCESSION_BYTES` | `16777216` | A succession above this size is refused before any signature is checked. The bibliography of a `Signed` has no bound in the contract (REASON 2.9): the documents of a scheme are in it, and a succession between two ML-DSA-87 keys holds FIPS 204 and FIPS 202 twice, about 10 MB. |
| `reputation.MAX_SUCCESSIONS_PER_RESPONSE` | `25` | The most successions in one answer, and in one pull. A succession that is refused counts too. |
| `reputation.MAX_STORED_SUCCESSIONS` | `10000` | The most successions that this node keeps. Over it, a new one is refused. |
| `reputation.SUCCESSION_PULL_BYTES_PER_CLIENT_PER_HOUR` | `268435456` | The bytes of successions that one client may take in an hour. |
| `reputation.SUCCESSION_WEIGHT_FACTOR` | `0.5` | A number in `[0, 1]`. The off-chain opinions of and about an old key (a succession that this node holds) are read under its last key, and their weight is multiplied by this. This applies to peer scores only: the claim opinions of an old key do not count. The verdict and `r_local` are not changed. `0` ignores the opinions that a succession moved, `1` counts them in full. See [`REPUTATION.md`](REPUTATION.md#succession-of-an-identity). |
| `reputation.SUCCESSION_CUTOFF` | `{}` | A map of signature scheme to unix seconds, for example `ed25519: 1893456000`. A succession whose **old** key is of that scheme, and that this node first saw at or after that time, is kept and served, but it is not applied to reputation. The time is `seen_at`, the clock of this node, never a time that the signers wrote. Set it when a scheme is no longer safe: after that time anybody can sign as an old key of it, so a succession that came late proves nothing. A scheme that is not in the map has no cut-off. An entry with an unknown scheme or a bad time is ignored, and the node logs it. The same time also decides the evidence of faults: evidence of a fault of a key of that scheme that arrives at or after it is ignored, as if it did not exist. |
| `reputation.SUCCESSION_PUSH_BYTES_PER_CLIENT_PER_DAY` | `134217728` | The bytes that one client may push in a day, refused successions included. |

The calls of `Get` and `Push` are counted with the limits `reputation.PULL_CALLS_PER_CLIENT_PER_HOUR`,
`reputation.PULL_GLOBAL_CALLS_PER_MINUTE`, `reputation.PUSH_CALLS_PER_CLIENT_PER_HOUR` and
`reputation.PUSH_GLOBAL_CALLS_PER_MINUTE` above, in counters apart from those of the proofs.

## `builder` — build tuning

| Key | Default | Meaning |
|---|---|---|
| `builder.WAIT_FOR_UNLOCK_MEMORY` | `60` | Seconds to wait for a memory lock to release during a build (`src/utils/utils.py`). |

## `communication` — peer messaging policy

`communication.*` tunes peer-to-peer messaging behaviour —
`SELF_ANNOUNCE_TO_CONNECTING_PEERS`, `SEND_ONLY_HASHES_ASKING_COST`, and
`DENEGATE_COST_REQUEST_IF_DONT_VE_THE_HASH` (read by `src/commands/connect.py` and
the execution balancer), plus `MAX_SIGNATURE_SCHEME_COMPONENTS`.

### Transitive peer discovery (gossip)

| Key | Default | Meaning |
|---|---|---|
| `communication.SHARE_KNOWN_PEERS` | `true` | Answer `Gateway.ListPeers` with known peers and periodically push their announcements with `IntroducePeer`. Off returns an empty list and disables push. |
| `communication.DISCOVER_PEERS_VIA_GOSSIP` | `true` | Periodically pull advertisements from one randomly selected known peer. Each is registered through normal signature verification and anti-replay checks. |
| `communication.MAX_PEERS_PER_GOSSIP_RESPONSE` | `100` | Maximum advertisements served per list request; also the local cap on messages consumed from a remote list, including rejected ones. Zero disables list/pull work. |
| `communication.DISCOVER_PEERS_ON_LEDGERS` | `true` | At the start, read the reputation ledgers for nodes that announced themselves and register them as known peers (#494). See [`ERGO.md`](ERGO.md#finding-peers-on-the-ledger). |
| `communication.MAX_PEERS_FROM_LEDGERS` | `10` | The most new peers that one run adds. Zero switches the search off. |
| `communication.LEDGER_DISCOVERY_TIMEOUT_SECONDS` | `60` | Time for all the reads of one run. Each request to the explorer has its own deadline of 30 s. |
| `communication.MAX_PEERS_PER_GOSSIP_PUSH` | `20` | Maximum other peers introduced to one random target per tick. Zero disables push work. |
| `communication.GOSSIP_INTERVAL_SECONDS` | `300` | Independent pull/push intervals, measured with a monotonic clock. Invalid or nonpositive values use 300 seconds. |

The two switches are independent of self-announcement and are read live. The POLICIES
page (in the SETTINGS group) shows each switch as a lever. Profiles mirror
self-announcement: `just-me`, `remote-only`, `cautious` and `workbench` disable both;
`open-renter` and `lan-lab` enable both. A first peer still needs `nodo connect`;
there is no bootstrap list or DHT.

**Relay the claim as the peer signed it.** A peer's signature covers every address and
its expiry. A relay that removes an address makes the signature invalid. A relay that
signs the claim again attributes the addresses of the peer to the relay. Thus push and
list send the original `Peer` message without changes. Private, loopback and DNS
addresses travel as the peer declared them. The peer decides what it discloses, with
`network.ANNOUNCE_PRIVATE_ADDRESSES` on its own node.

A relay does not send an advertisement with no addresses, or with all addresses
expired. Expiry zero means no declared expiry. Receivers verify the original signature
and apply normal registration rules. Gossip uses the same client-id/rate-limit gate
as other gateway calls, and does not relay queries recursively. See
[the peer gossip proposal](proposals/427-peer-gossip.md) for bounds and tradeoffs.

**Learned is not funded.** A peer that reached this node over the network — pulled
through `ListPeers`, or sent in any `IntroducePeer` (by the peer itself or by another) —
is marked as learned via gossip, and `deposits.AUTOMATIC_REFILL` does not top it up
unless `deposits.AUTOMATIC_REFILL_GOSSIP_PEERS` is `true` (default `false`).
Keypairs and payment contracts are free to mint, so without this an `open-renter` node
would send a full deposit to every reachable identity the network relayed to it.
`nodo connect` to it, or paying it by hand (`nodo pay` / `nodo increase_peer_deposit`),
marks it chosen, after which the automatic refill treats it like any other peer.
Setting `deposits.AUTOMATIC_REFILL_GOSSIP_PEERS: true` funds learned peers too; it
reopens that Sybil drain and never turns the automatic refill on by itself. A
node also refuses its own identity when a relay hands its advertisement back.

## `packer` — how `nodo pack` builds

The most important choice for anyone packing services. Full authoring format:
[`PACKING.md`](PACKING.md).

| Key | Default | Meaning |
|---|---|---|
| `packer.local` | `false` | `false` → delegate the build to a **packer-service** microVM (no builder on this host). `true` → build **locally** with nodo's rootless BuildKit toolchain (provisioned on demand, no sudo). |
| `packer.PACKER_SOURCE_URL` | `""` | Manifest URL nodo downloads the packer service from directly when it needs to acquire it. Empty → resolve via the `source-application` core service. |
| `packer.PACKER_SERVICE_URL` | `""` | Override: `ip:port` base URL of an out-of-band packer-service. Used only when no packer id is set / no running instance is found. |
| `packer.ARM_PACKER_SUPPORT` / `X86_PACKER_SUPPORT` | `true` | Architectures `nodo pack` accepts/announces (**packer-side** — to limit what the node can *execute*, use `builder.*` instead). |
| `packer.MIN_BUFFER_BLOCK_SIZE` | `32768` (32 kB) | Local-packer only: inline/block threshold. A file at or above this size is stored as a content-addressed block (`main.BLOCKDIR`); a smaller one is inlined into the service's filesystem message. The main lever on what a service costs in memory — a build streams a pointer straight to its place in the rootfs, so only the inlined part is ever held. Raising it trades memory for fewer, larger block files and faster packs; it never changes a service id. |
| `packer.PACKER_MEMORY_SIZE_FACTOR` | `6.0` | Local-packer only: RAM to lock as a factor of the *inlined* bytes (files under `packer.MIN_BUFFER_BLOCK_SIZE`). Larger files are streamed into blocks and cost no memory. |
| `packer.PACKER_MEMORY_PER_BLOCK` | `10000` | Local-packer only: bytes added per block. With a low `packer.MIN_BUFFER_BLOCK_SIZE` almost every file is a block and nothing is inlined, so this term decides the reservation. |
| `packer.PACKER_MEMORY_OVERHEAD` | `40000000` | Local-packer only: fixed bytes on top — the worker interpreter itself. |
| `packer.WAIT_FOR_UNLOCK_MEMORY` | `300` | Local-packer only: seconds a pack waits for memory before failing instead of waiting indefinitely. |
| `packer.buildkit.DOCKERFILE_NAME` | `Dockerfile` | Local-packer only: name of the Dockerfile inside the project directory. |

The **default-mode** packer is *not* configured here by URL — it is referenced by
its published content hash (service id) in the `core_services` mapping (below), which
is the single source of truth. nodo resolves a running instance of that id and
packs against its `ip:port`.

## `core_services` — bootstrap services (by id)

A mapping of well-known role → published service hash. The node will only
auto-resolve/run a missing service if it is reachable through one of these
configured core services; an empty mapping or a `"<SET_ME>"` placeholder fails
closed ("Service not allowed.").

| Role (key) | Meaning |
|---|---|
| `source-application` | Maps a service id → its downloadable sources (manifest URLs). |
| `packer` | The packer-service used by `nodo pack` (default mode). |
| `low-demand-fallback` | Opportunistic service run only when the node is idle (WIP). |
| `bitcoin-node` | A bitcoind this node runs itself (see [BITCOIN.md](BITCOIN.md)). |
| `benchmark` | **Optional.** Measures this node's per-core scores at startup (see [`benchmark`](#benchmark--this-nodes-per-core-scores) below). One id, or a list of ids — one per architecture. |

## `benchmark` — this node's per-core scores

`cpu_quota`/`cpu_period` say how many cores a service gets, not how fast one is: the same
"1.0 core" is native silicon under Cloud Hypervisor and software emulation under
QEMU+TCG. A service states the second half as `resources.at_init.benchmark` in its
`service.json` (see [PACKING.md](PACKING.md#benchmark)); this block is what it is held
against, per architecture this node serves:

```yaml
benchmark:
  BY_ARCH:
    linux/amd64:
      int_ops_per_sec: -1
      flt_ops_per_sec: -1
      mem_bandwidth_64mib_bytes_per_sec: -1
      mem_bandwidth_256mib_bytes_per_sec: -1
      mem_bandwidth_1gib_bytes_per_sec: -1
      sha256_hashes_per_sec: -1
```

- Every value is **per core, per second**, a non-negative integer, or **`-1` for "not
  measured"**. A malformed value, an unknown key or a non-canonical architecture
  (`amd64` for `linux/amd64`) stops the node at load.
- **Admission enforces** a measured score: a service requiring more of a primitive than
  this node scored for the service's architecture is refused, with the reason. A
  requirement on a `-1` score is refused too (#743). A service with no requirement is
  admitted before the first measure.
- **Memory bandwidth has one key per working set** it is measured over
  (`mem_bandwidth_64mib_…`, `…_256mib_…`, `…_1gib_bytes_per_sec`), because a bandwidth is
  only comparable over the same amount of memory. A requirement is held against the score
  under the same key only. For a size the node did not measure, the node has no score, and
  it refuses the service like any requirement on a `-1` score (#715). The former `mem_bandwidth_bytes_per_sec` and
  `mem_bandwidth_working_set_bytes` are refused at load, naming the new keys.
- The measured scores are **announced to peers** (`Peer.resources`), so a peer whose
  service needs more does not even ask this node.
- Foreign architectures served under QEMU+TCG have their own block: scoring an emulated
  guest with the host's numbers would admit exactly the "1.0 core" this exists to tell
  apart.

**Filling it in.** Either by hand — write the numbers; the node never touches a value
that is not `-1` — or with the optional `benchmark` core service:

1. Pack `celaut-basics/demo-service`'s `benchmark/` (`cd benchmark && nodo pack .`)
   once per architecture this node serves, changing `"architecture"` in its
   `service.json` for each (it ships as `linux/arm64`, like the other variants).
2. Put the printed id(s) under `core_services.benchmark` — one string, or a list.
3. Leave the scores you want measured at `-1` and restart the node.

At startup, while a served architecture has a `-1` primitive, the node launches the
service **on itself** (never on a peer), asks it for its scores (once over 1 GiB, and once
more per other working set still at `-1`), files the answer under the architecture the
service reports having run under, and stops it. Only the `-1`s are written. It runs on a background thread after the gateway
is up, so it never holds up startup or billing; a failure is logged (`[BENCHMARK]`) and
the `-1`s stay for the next start. With `core_services.benchmark` unset, nothing is
measured and nothing changes.

## `hashing`

| Key | Default | Meaning |
|---|---|---|
| `hashing.HASH` | `sha3_256` | Service/file identification hash. Accepts `sha2_256`, `sha3_256`, `shake_256`, `blake2b_256` (each also its older/shorter alias: `sha256`, `sha3`, `shake`, `blake2b`, `blake2`), or a hex hash-id. |
| `hashing.CHECK_INTEGRITY_ON_SERVE` | `false` | Run integrity/migration automatically on `nodo serve`. |

## `network`

Controls exposure and remote execution. Key entries: `GATEWAY_PORT` (`auto`, TLS —
authenticated against this node's identity key, and the only port announced to peers),
`GATEWAY_PLAINTEXT_PORT` (`auto` = `GATEWAY_PORT + 1`; the same gateway in plain gRPC,
for the services this node runs and for external callers that do not want TLS — `0`
disables it, and then a service must speak TLS too; see [The plaintext
gateway](#the-plaintext-gateway) below),
`PUBLIC_IP` / `EXTERNAL_INTERFACE` (the address this node advertises),
`PUBLIC_TCP_PORT` / `PUBLIC_UDP_PORT` (the external port a router forwards, when it
differs from the internal one — empty means "same as internal"; only
`PUBLIC_TCP_PORT` is used today, since the gateway is TCP-only),
`FREE_PORTS_RANGE` (ports used to expose services — match your router forwarding),
`DISABLE_EXPOSE_OUTSIDE` and `ISOLATE_INTERNAL_CHILDREN`. See also
[`NETWORKS.md`](NETWORKS.md).

`EXPOSE_LOCAL_EXECUTIONS_ON_HOST_INTERFACE` (default `false`) also publishes the
instances this node's own local clients start — the ones `nodo execute` launches, which
are otherwise internal — on a port of this host's interface, and `execute` prints that
address. It is for a host whose operator's tools run outside the network namespace the
node runs in, e.g. a node inside a VM driven from the machine that hosts it. The address
comes from `PUBLIC_IP`, else `EXTERNAL_INTERFACE`, else the default-route interface, and
is never loopback or link-local: when none of those resolves, the instance still starts,
internally, and the gateway log and `execute` say why. Ports come from
`FREE_PORTS_RANGE`; `DISABLE_EXPOSE_OUTSIDE` overrides it. It is read at every launch.
It only publishes on the host's own interface — reaching an instance from anywhere else
is still [`nodo tunnel`](TUNNELING.md).

Service tunneling adds `DELEGATION_TUNNEL_POLICY` (`auto` / `always` / `never`) and
`TUNNEL_UDP_IDLE_TIMEOUT_S` and `TUNNEL_WAKE_TIMEOUT_S` (60 s: the wait of a tunnel by `TunnelAddress` for a hibernated instance) — see [`TUNNELING.md`](TUNNELING.md).

| Key | Default | Meaning |
|---|---|---|
| `network.EXECUTE_LOCALLY` | `true` | Set `false` and this node never runs a service itself: the balancer stops pricing local execution and only selects a peer, so a service no peer will take fails instead of being run here. The mirror image of `DELEGATE_EXECUTION`, for a node that orchestrates rather than computes. The node then announces no resources, and the changed announcement is sent to every known peer. A peer that asks anyway gets a refusal with the reason: `GetResourceAvailability` answers that it cannot run the service, and `GetServiceEstimatedCost` fails, unless `DELEGATE_EXECUTION` is on and a peer offers the service. The price of this node then comes from its peers (#684), because its own `pricing.*` rates have no link to what a peer charges it. For each figure (`cost`, `init_maintenance_cost` and `max_maintenance_cost`), the client pays the higher of the price of this node and the median of the quotes of the peers that can run the service (the maintenance of a peer is first put in the period of this node). The price is also raised to cover the quote of at least one peer: the one that needs the smallest raise. So a launch does not fail for the price when a peer can run the service, and no figure is lower than that of the cheapest peer. A peer above that price is not selected. The price is fixed for the life of the instance (volatility 0): if the peer raises its price later, this node pays the difference. The operator sets nothing for this. With `EXECUTE_LOCALLY: true`, the rule does not apply. Workload admission does not count this machine either. A service that inherits a directory from its parent (`guest=true`) cannot run anywhere else, so it fails. With `DELEGATE_EXECUTION` also `false`, no launch can succeed. The `remote-only` profile sets this key to `false`, and turns delegation on. |
| `network.DELEGATE_EXECUTION` | `true` | Set `false` and this node never asks a peer to run a service for it: the balancer stops polling peers for prices and only ever selects `local`, so a service it cannot run itself fails rather than being delegated. The automatic peer-deposit refill stops too — a deposit buys execution on that peer and nothing else. `nodo pay`, `nodo increase_peer_deposit` and `nodo force_execution` still work, since an operator typing the command overrides the default on purpose. With `true`, the quote (`GetServiceEstimatedCost`) also asks the peers, and offers a service that only a peer can run at the price of this node, if the peer costs it no more than it charges (#551, #577) and has no condition that is stricter than those of this node (#979, see [PRICING.md](PRICING.md)). The peers are asked at the same time, within the deadline of the caller: this node keeps 20 % of it (at least 0.2 s) and gives the rest to its peers, so each hop has less time and the questions stop by themselves. With less than 0.5 s for the peers, or while this node already asks them the same question (the deposit is not compared, because each hop converts it to other MU), it offers its local price only. The answers of a round are kept for `network.QUERY_CACHE_PEER_TTL_SECONDS`. The client gets the total, not the parts. A delegated instance is charged what this node advertises, never the price of a peer, and the balancer delegates only to a peer that this price covers (with `EXECUTE_LOCALLY: false`, this price comes from the median of the peers, see above): the start, and the maintenance per second at the start and at the most that the service may grow to. The instance is charged for the changes of resources that the statement of the child on the peer shows, never free, and at the scarcity of its launch. The delegated row keeps the maintenance quote of the peer, in its MU, and a peer whose statements charge the child more than that quote allows loses reputation (`maintenance_overcharged`, #567). The instance and its charge do not change. |
| `network.RECURSION_MAX_HOPS` | `16` | How many nodes one StartService tree (a StartService and everything it is delegated to) may span when it starts here or arrives without a hop count. Each node that passes the request on sends one hop less; a node given none left refuses it, and a node with one left runs it itself or fails rather than delegating. A count sent by a peer is clamped to this, never raised by it. Quotes and availability probes do not carry it: they use the query cache below. See [`RECURSION_GUARD.md`](RECURSION_GUARD.md). |
| `network.QUERY_CACHE_TTL_SECONDS` | `30` | Seconds the price of a quote (`GetServiceEstimatedCost`) is remembered, keyed by the content of the question: the same service, configuration and metadata is priced once. Whether this node has room for it is not remembered: it is checked on every answer, so a full node never serves a remembered offer and a node that freed room never serves a remembered "no". `0` turns it off. Because the price is remembered, a change of price or network policy can show up up to this late. |
| `network.QUERY_CACHE_PEER_TTL_SECONDS` | `10` | Seconds a quote this node got from a peer is reused, so a peer is not asked the same thing again. A peer keeps the price of an offer for one start, so each launch after the first one that selects the same peer asks that peer for a new offer (#821). Shorter than the above, since the peer may already have served it from its own cache. `0` turns it off. |
| `network.OFFER_VALIDITY_SECONDS` | `60` | Seconds that this node keeps the price of its offer for a start (#657). The offer (`GetServiceEstimatedCost`) leaves with `valid_until`, its service, a random `nonce`, the load that its price comes from (the promise `launch-load`) and the signature of the node. A caller that sends the offer back in `Configuration.offer` before that time gets the instance at the price of the offer, even if the load moved: the node prices the start, its ticks and the quote of its `start` movement at the load of the offer. The node checks its own signature, the time, the service, and that the figures of the offer are those that it computes for these resources at that load. If one of these is false, it prices the start at the price of now. An offer is for one start (#821): the node remembers a used offer until its `valid_until`, and gives it back if the start fails before the instance exists. A second start has the price of now. The caller checks the quote of the start with no room (`price_volatility` is only the bound of the price after the launch). The price comes from the cache of `network.QUERY_CACHE_TTL_SECONDS`, so it can be that old when it is offered. An offer of a service that this node delegates to a peer promises no price. `0` makes no promise, and the caller keeps the room of `1 + price_volatility` between the offer and the launch. |
| `network.QUERY_CACHE_AVAILABILITY_TTL_SECONDS` | `5` | The same for `GetResourceAvailability` answers, much shorter since free capacity moves fast; a local instance starting, stopping or being resized forgets them at once. `activity_window` is always applied on top, so closed hours are never served from memory. `0` turns it off. |
| `network.QUERY_CACHE_WAIT_SECONDS` | `5` | A question that arrives while the same one is being computed waits up to this long for that answer instead of computing it again. Past it, or when the question came back to the node computing it (a loop), it is refused with "retry". |
| `network.QUERY_CACHE_MAX_ENTRIES` | `4096` | How many questions the cache holds at once, for both queries. Past it, expired entries go first and then the least recently used; one being computed is never dropped. |

The two directions are separate settings, and neither implies the other:

| Want | Set |
|---|---|
| Don't run services **for** other peers (client-only) | `client.ACCEPT_NEW_DEPOSITS: false` |
| Don't ask other peers to run services **for you** (local-only) | `network.DELEGATE_EXECUTION: false` |
| Don't run services **here** at all (remote-only) | `network.EXECUTE_LOCALLY: false`, with `network.DELEGATE_EXECUTION: true` |
| Keep delegating, but approve every outgoing payment yourself | `deposits.AUTOMATIC_REFILL: false` |

### The plaintext gateway

`GATEWAY_PORT` is TLS and is the only port announced to peers; peers and the CLI always
use TLS, with no exception, and this node's own client code has no way to open a
plaintext channel (see [Transport security](CONCEPTS.md#transport-security)).
`GATEWAY_PLAINTEXT_PORT` serves the **same** `Gateway` in plain gRPC for the two callers
that are not peers:

* **The services this node executes.** A service speaks plain gRPC and reaches the node
  over a hop that never leaves the host; it is handed this address as data, in
  `__config__.gateway`, so there is nothing for it to guess. Requiring TLS here would
  mean shipping certificate pinning into every service SDK for a local hop.
* **External callers that do not want TLS.** TLS is what the node *offers*; a caller
  that declines it is that caller's own risk.

It is deliberately hard to reach from elsewhere: it is not announced to peers, no
firewall rule is opened for it, and it listens on one address only — the gateway address
the config file already names (`virtualizers.ch.NETWORK_BRIDGE_NAME`, the same one
written into `__config__.gateway`; loopback if that bridge is not up), never `[::]`.
Serving the unauthenticated `Gateway` on every interface would give away exactly what
the TLS port protects, so reaching it from another host takes a port-forward set up on
purpose.

## `service_networks`

Which communication domains this node is willing to run a service for. A service
declares them as `Service.Network` tags; these two glob lists are the operator's
verdict on that declaration, checked at launch, when quoting a peer, and once more
in the virtualizer.

| Key | Default | Meaning |
|---|---|---|
| `service_networks.blacklist` | `[]` | Tags this node refuses. Checked first, and it wins over the whitelist. `["*"]` refuses every service that declares any tagged network. |
| `service_networks.whitelist` | `[]` | When non-empty, every tag of every declared network must match one of these. |
| `service_networks.default_instances` | `{}` | The addresses that the operator gives for a network: first the kind of the network, then its name, then its URIs. See below. |

`default_instances` gives the kind first, because two networks of different kinds can have
the same name. The node reads a seed only for a network of its kind:

```yaml
service_networks:
  default_instances:
    proof-of-work:
      "pow:ergo": ["http://192.168.1.50:9053"]
    celaut-instances:
      "my-domain": ["tcp://192.168.1.60:1234"]
    host-name:
      "db.example.com": ["tcp://192.168.1.61:5432"]
```

The kinds are the files of `contract/descriptors/networks/`: `all-addresses`, `host-name`,
`celaut-instances` and `proof-of-work`. The name is the name of the network in the two lists
above and in the logs. The node does not start with another form, and the error names the
key. For example, a map of names to URIs with no kind is an error.

Both empty — the default — restricts nothing. Patterns are globs matched
case-insensitively against each tag, and glob over the tag only: `google.com` does
not match `www.google.com`, so write `*google.com` for the subdomains too. A
service declaring no network is always accepted. A rejected client is told which
tag, which list and which pattern refused it.

The name is `service_networks`, not `networks`: `network:` above is this node's own
ports and addresses, and a `networks:` block carrying `blacklist`/`whitelist` is
rejected as a config error rather than silently ignored. Full semantics and the
enforcement points: [`NETWORKS.md`](NETWORKS.md).

On the `nodo tui` All page, `a` appends a pattern to the selected list and `d`
removes the selected one.

## `routing` — peers that are not on the clearnet

A peer address names the network it is reached over in its transport. `tcp` is the
clearnet. `tor-onion-v3` is a Tor v3 onion service, and its host is a `.onion` name.
The plan is in
[`proposals/onion-routing-tor-backend.md`](proposals/onion-routing-tor-backend.md).

| Key | Default | Meaning |
|---|---|---|
| `routing.HIDDEN` | `false` | Hide this node's IP address from its peers. See "Hidden mode" below. |
| `routing.tor.ENABLED` | `auto` | `auto`: use Tor if nodo's own copy is installed, and never install it. `true`: use Tor, and install it at the next start if it is missing. `false`: never use Tor. |
| `routing.tor.BINARY` | `""` | Path of a `tor` program (0.4.8 or later) to use in place of the installed copy. Empty uses the copy under `dependencies.tor.RUNTIME_ROOT`. |
| `routing.tor.ANNOUNCE` | `auto` | Announce an onion address for the gateway. `auto`: announce if `ENABLED` is `true`, and in hidden mode. `true`: announce. `false`: never. |
| `routing.tor.CLEARNET_VIA_EXIT` | `false` | Hidden mode only. Call peers that have a clearnet address through a Tor exit. |
| `routing.tor.SERVICE_EGRESS` | `true` | Hidden mode only. Send the outside TCP of the services this node runs through Tor. `false`: do not run those services here. |
| `routing.tor.LEDGER_VIA_TOR` | `auto` | Send the node's own requests to its ledger services (Ergo explorer and node, Bitcoin explorer and backend, reputation reads, energy meter) through Tor. `auto`: Tor in hidden mode, direct otherwise. `false` in hidden mode shows the IP address to those services. An address of your own networks is always direct. If Tor is wanted and not running, the request fails and is never sent direct. |

### Calling `.onion` peers

Tor is not installed with the node. To install it, run `nodo tor install`, or set
`routing.tor.ENABLED` to `true` (`nodo config set routing.tor.ENABLED=true`, or the
CONFIG page of `nodo tui`). The installer puts Tor under `dependencies.tor.RUNTIME_ROOT`
and nowhere else. It never reads `/etc/tor` and never uses the Tor of the system. It
checks each download against a digest fixed in `bash/install_tor.sh`.

- x86_64: the installer downloads the prebuilt Tor Expert Bundle.
- aarch64: no prebuilt Linux bundle exists, so the installer builds Tor from the
  official source. It needs a C compiler, `make`, and the libevent, OpenSSL and zlib
  development headers. It prints the package names if one is missing.

The node runs Tor with a `HTTPTunnelPort` on `127.0.0.1` only. It has no SOCKS port and
no control port. A call to a `.onion` host is sent to that port with the host *name*, so
the local resolver never sees it. If Tor is not running, the call fails. It never falls
back to a direct connection. `nodo tor status` shows the state.

### Announcing an onion address

With `routing.tor.ANNOUNCE` on, the node hosts its gateway as an onion service and
announces the `.onion` name next to its other addresses.
Peers that call Tor use it.

- The name comes from `identity.MNEMONIC`. A node restored from its mnemonic has the
  same name, and no key file needs a backup. The key is not the identity key: the seed
  is hashed with its own personalisation string, so neither key gives the other.
- Tor forwards the onion service to a second gRPC server on `127.0.0.1` and a free port.
  No port of the host is opened to the Internet. TLS runs end to end inside the circuit,
  so a peer still checks the node by its certificate.
- A call through the onion server comes from `127.0.0.1`. The gateway identifies a local
  instance by the address of the caller, so the onion server marks its calls and the
  gateway does not read an address from them. A remote peer is never taken for a local
  instance, and needs a `client_id` like any other peer.
- The address is announced when Tor is up, not before.

### Hidden mode

`routing.HIDDEN: true` hides the IP address of the node from its peers. The node:

- announces only its onion address, in `GetPeerInfo`. The node writes no address on the
  Ergo ledger now, so no IP goes there;
- listens on `127.0.0.1` only, and opens no firewall port for the gateway;
- calls every peer through Tor. A peer with only a clearnet address is not called,
  unless `routing.tor.CLEARNET_VIA_EXIT` is `true`. Then it is called through a Tor
  exit. Many exits block non-standard ports;
- never gives an instance a public address. The caller uses the service tunnel
  (`network.DELEGATION_TUNNEL_POLICY` is `always`);
- announces no address expiry, and rounds its benchmark scores to two digits;
- does not check that the gateway port is reachable from a guest. The plaintext port
  is still checked.
- sends the outside traffic of its services through Tor (`routing.tor.SERVICE_EGRESS`,
  on by default). The firewall translates a guest's TCP towards a global address to a
  Tor `TransPort` on the guest bridge, so the other end sees a Tor exit. This covers
  `*`, `pow:<chain>`, host names and seeded tags. Traffic to the gateway and to the
  instances of this node (the guest subnet) is not sent into Tor. A tag that names one
  private address (for example a seed `192.168.1.20:5432`) is reached directly. A `*`
  service is different: it reaches only the guest subnet directly, and all its other TCP
  goes into Tor, private addresses of the LAN of the operator included. A `*` service
  cannot reach the LAN. A tag that names the address of the LAN can.

  "Local" is a fixed list: loopback, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`,
  link-local, and the IPv6 equivalents. The shared address space `100.64.0.0/10` is
  not local: an ISP with CGNAT puts its customers in it, so an address there is on the
  network of the ISP, not of the operator. `routing.LOCAL_NETWORKS` adds ranges that
  are the operator's own, for example a Tailscale network (`100.64.0.0/10`, or a part
  of it). Only ranges that are not on the public Internet are accepted. Do not declare
  the CGNAT range of your ISP.

  A `*` service's DNS over UDP (port 53, to any resolver) is translated to a Tor `DNSPort` on
  the guest bridge. The rest of UDP to the outside is dropped: Tor has no path for it.
  The node checks `pow:` candidates through Tor too. Exits block many ports and add
  latency, so some destinations fail. While Tor is not ready, the launcher gives such a
  service to a peer, and the cost quote refuses it with the same reason, so no peer pays
  this node for it. The `TransPort` and the guest `DNSPort` listen on
  `virtualizers.ch.NETWORK_GATEWAY_IP`. If that address is not on the host when Tor
  starts (the guest bridge could not be created), Tor starts without them: the onion
  service still works, and services that leave the host go to a peer until the daemon
  restarts with the bridge up.

  With `SERVICE_EGRESS: false`, the node does not run a service whose traffic would
  leave the host directly. A peer that is not hidden can run it: the launcher skips
  this node, the cost quote says this node does not run it, and the virtualizer checks
  again. This node then does not answer `ResolveNetwork` for a `pow:` network. See
  [`NETWORKS.md`](NETWORKS.md).

A host name from a service spec (a network tag) or from a peer (a `pow:` candidate) is
resolved through Tor, at an exit, never by the host's own resolver. Tor opens a `DNSPort`
on `127.0.0.1` for this. The service author selects the name, and so also controls its
authoritative DNS server: that server would see the resolver that asks, which can be the
node's own address or its /24 (EDNS Client Subnet). While Tor is not ready, such a name
does not resolve and the tag gets no peers. Names from the operator's own config
(seeds, `ledgers.ergo.NODE_URL`) stay on the host's resolver.

The node refuses to start if `routing.tor.ENABLED` or `routing.tor.ANNOUNCE` is `false`,
if `network.PUBLIC_IP` is set, or if `network.ANNOUNCE_PRIVATE_ADDRESSES` is on. It also
stops if it cannot host the onion service: it does not fall back to an IP.

An identity that was ever announced with an IP is not hidden: peers and the ledger
keep that address. Use a new `identity.MNEMONIC` for a hidden node.

What hidden mode does not hide:

- The own outbound traffic of the node to its ledger services goes through Tor with
  `routing.tor.LEDGER_VIA_TOR: auto`. With `false` it still shows the IP to the operator
  of that service. The Ergo node library of the payment system (ErgoAppKit, on the
  JVM) makes its own connections, and these are not routed through Tor.
- The Ergo crawl (`src/manager/ergo.py`) asks the nodes that other Ergo nodes announce.
  In hidden mode it goes through Tor (the same `HTTPTunnelPort` as the `pow:` checks),
  so an attacker's server that is announced as a node does not see the IP address. With
  `routing.tor.SERVICE_EGRESS: false` the crawl does not ask at all, and the file that
  it writes keeps its last content. An address of your own networks stays direct. The
  clients of `ledgers.*` and the energy meter follow `routing.tor.LEDGER_VIA_TOR`.
- Payments and reputation on the ledger are public. If the identity is funded from an
  account that is linked to a person, the identity is linked too.
- Tor does not protect against an observer that sees both ends of a circuit.

## `energy`

What this machine costs in electricity, and how much of that is each guest. The
manager samples on its own cadence inside the maintenance loop. **Informational
only**: it never touches what the node charges in MU, and it feeds no admission
or `low_demand` decision.

| Key | Default | Meaning |
|---|---|---|
| `energy.ENABLED` | `true` | Whether to sample at all. |
| `energy.SAMPLE_INTERVAL_SECONDS` | `60` | Sampling cadence. Floored at 5. |
| `energy.PRICE_PER_KWH` | `0.0` | Flat tariff. `0` shows watts and no currency cost. Stored with every sample, so a later change does not rewrite history. |
| `energy.CURRENCY` | `"EUR"` | Label only; nothing converts between currencies. |
| `energy.PRICE_SOURCE` | `"fixed"` | Only `fixed` is implemented, and it is the one that works offline. An unknown value falls back to it and says so once. |
| `energy.IDLE_WATTS` | `0` | Watts at 0% CPU, for the model fallback. `0` means uncalibrated and the model then reports nothing. |
| `energy.LOAD_WATTS` | `0` | Extra watts at 100% CPU. `0` falls back to the CPU packages' declared long-term limit where sysfs exposes it. |
| `energy.SMART_PLUG_URL` | `""` | A metering plug's own HTTP endpoint. Empty means no plug and no request. |
| `energy.SMART_PLUG_POWER_PATH` | `"power"` | Dotted path to the watts inside the plug's JSON. |
| `energy.IPMI_ENABLED` | `false` | Ask the BMC through `ipmitool dcmi power reading`. |
| `energy.HWMON_CHIP` | `""` | A `/sys/class/hwmon/hwmonN/name` to read a rail from. |
| `energy.HWMON_SENSOR` | `""` | Sensor prefix in that chip: `power1` (microwatts) or `energy1` (a microjoule counter). |
| `energy.NVML_ENABLED` | `false` | Add the GPUs' draw, through `nvidia-smi`. |
| `energy.EXTERNAL_TIMEOUT_SECONDS` | `2` | Ceiling for each subprocess or HTTP source, per sample. |

Edited from the TUI's Energy page, which shows the reasoning above beside the key it
applies to — notably that `IDLE_WATTS`/`LOAD_WATTS` have to be **measured** with a
plug-in meter rather than estimated, and that `NVML_ENABLED` adds to a partial reading
where every other source replaces one.

### Where the number comes from

Sources are tried in order of how much of the machine each one sees, and the
first that answers wins. The TUI names the one it used, and marks it a `floor`
when the figure is short of the whole machine.

| Source | Sees | Needs |
|---|---|---|
| `smart_plug` | the socket, losses and all | a metering plug and its address |
| `ipmi` | what the power supply pulls in | a BMC, so server hardware |
| `hwmon` | one rail of the board | knowing which rail, from config |
| `rapl` | the CPU packages | nothing, but `energy_uj` is root-only on current kernels |
| `model` | nothing; it estimates | two measured coefficients |

`rapl` is the one most nodes have: `/sys/class/powercap/intel-rapl/`, which the
same driver serves on Intel and on AMD Zen. It is the **CPU package only** — no
GPU, no disks, no power-supply losses — hence the `floor`.

`hwmon` is the reading for machines with no RAPL: Apple Silicon under Asahi
publishes the SMC's rails there (chip `macsmc`), and so do ARM boards with a
shunt. What a rail covers is a property of the board and cannot be guessed, which
is why both the chip and the sensor come from config. Do not point it at the
battery — that measures discharge and reads zero on mains.

`nvml` is not in the order, because a GPU's draw is not an alternative to the
CPU's: it **adds**. It is added only to a figure that is already partial. A plug
and a power supply both see the GPU, and adding it to those would count it twice.

Zero is never a reading. A running machine draws power, so a source answering
`0` is not measuring this machine — a battery on mains, a plug whose socket is
off — and the next source gets its turn instead.

The `model` is the last resort: a straight line, `IDLE_WATTS` at rest plus
`LOAD_WATTS` scaled by CPU use. Those two numbers are **calibration inputs, not
tunables**. Measure them with a plug-in meter, once with the machine quiet and
once with every core busy. Left at `0`, the node reports `—` rather than a figure
nobody measured; that is deliberate, because an invented number is
indistinguishable from a measured one once it is on screen.

`smart_plug`, `ipmi` and `nvml` cost wall time in the maintenance loop — an HTTP
request and two subprocesses — so each takes `EXTERNAL_TIMEOUT_SECONDS`, and one
that is not configured is never asked.

Per-instance watts are the guest's share of the *host's* CPU over the interval,
read from its cgroup, so they do not move when another guest starts. Whatever no
instance accounts for — the host's own work, nodo itself, idle draw — is not
attributed to anybody. Delegated instances get nothing: their power is burnt on
the peer that runs them.

## `pricing`, `free_tier`, `ui`, `deposits`

What this node charges, in **MU** — its own unit of account. What an MU is worth is set
per payment system (`ledgers.ergo.payments.MU_PER_NANOERG`, below) and what you read is
set by `ui.DISPLAY_UNIT`. Full model and worked examples: [`PRICING.md`](PRICING.md).

| Key | Default | Meaning |
|---|---|---|
| `pricing.RAM_MU_PER_GIB_HOUR` | `1000000` | Memory held, per GiB-hour. |
| `pricing.CPU_MU_PER_VCPU_HOUR` | `4000000` | Compute held, per vCPU-hour. |
| `pricing.DISK_MU_PER_GIB_HOUR` | `100000` | Disk held, per GiB-hour. |
| `pricing.KEPT_STATE_MU_PER_GIB_HOUR` | the disk price | The disk of a hibernated instance, per GiB-hour (the rate `kept-state`). |
| `pricing.NET_MU_PER_GIB` | `2000000` | Tunnelled traffic, both directions (see [`TUNNELING.md`](TUNNELING.md)). |
| `pricing.BUILD_MU` | `10000000` | Building a service container, charged once. |
| `pricing.TUNNEL_OPEN_MU` | `10000` | Opening a tunnel, charged once. |
| `pricing.MODIFY_RESOURCES_MU` | `10000` | Changing a running instance's resources. |
| `pricing.STATEMENT_QUERY_MU` | `100` | A balance statement (`GetBalanceStatement`), charged to the account that asks. |
| `pricing.STATEMENT_ROW_MU` | `1` | Each movement that a balance statement returns, on top of `STATEMENT_QUERY_MU`. |
| `pricing.SCARCITY_MAX_MULTIPLIER` | `10` | Ceiling of the surcharge when a resource runs out. `1` prices purely by consumption. |
| `pricing.SCARCITY_CURVE` | `1.0` | How fast the surcharge arrives. `1.0` is linear; higher stays near 1x until the resource is genuinely scarce. |
| `pricing.PRICE_BOUNDED` | `true` | Whether the quotes of this node promise a price bound (`EstimatedCost.price_bounded`, #636): a running instance pays at most its launch price (the base prices and the multipliers of its launch) times `(1 + PRICE_VOLATILITY)^k`, where `k` is the period since its launch, and never more than `SCARCITY_MAX_MULTIPLIER`. A ceiling only: a fall of the load always reaches the instance. `false`: no promise, and peers rank the node after the bounded ones. See [`PRICING.md`](PRICING.md#bounding-the-price-of-a-running-instance). |
| `pricing.PRICE_VOLATILITY` | `0.10` | `v`, the largest rise of the price per period (0.10 is 10 %). Absent or `null`: the node computes it from its own price history (the p95 of the rises over one period in the window, at least `PRICE_VOLATILITY_MIN`). Finite, at least 0. `0` fixes the price for the life of the instance. |
| `pricing.PRICE_VOLATILITY_PERIOD_HOURS` | `24` | `T`, the length of a volatility period, counted from the launch of each instance. `0`: one period for the whole life (`PRICE_VOLATILITY: 1.0` with `0` is the old `MAX_PRICE_VOLATILITY: 2.0`). Finite, at least 0. |
| `pricing.PRICE_VOLATILITY_WINDOW_HOURS` | `168` | The window of the computed volatility. Default: 7 times the period. Finite, more than 0. |
| `pricing.PRICE_VOLATILITY_MIN` | `0.05` | The floor of the computed volatility, and its value with no history, with a history shorter than one period, or with a period of 0. Finite, at least 0. |
| `free_tier.CREDIT_MU_PER_NEW_CLIENT` | `4950000` | Starting balance given to every new client: one hour of 0.5 GiB of RAM plus one vCPU at the shipped prices, at the ceiling of the price bound for that hour (4500000 times `1 + pricing.PRICE_VOLATILITY` = 1.10; use `4500000` with `pricing.PRICE_BOUNDED` false). `0` gives nothing away, which with `costs.ALLOW_DEBT` off refuses every new client at its first launch. |
| `free_tier.FREE_WHILE_SCARCITY_BELOW` | `0.0` | Charge nothing while *every* resource is below this share of capacity. `0.0` disables it. |
| `communication.POW_CHALLENGE_VALID_SECONDS` | `600` | How long a proof-of-work challenge of `GenerateClient` is valid, in seconds. The challenge holds its expiry under its MAC, and the `PoWRequired` carries it as `expires_at`. After it the node refuses the solution and the caller asks for a new challenge with the same `client_seed`. It stops a caller from keeping challenges that it asked for while the difficulty was low. Must be positive: a value that is not a positive number gives the default. Give it time for the work, because each step of difficulty is 16x the work. See [`CONCEPTS.md`](CONCEPTS.md#creating-a-client). |
| `free_tier.WORK_FREE_CLIENTS` | `500` | A client needs no proof of work until the node made this many clients. The dev clients of the node count, and a deleted client counts too: the number never goes down. A database from before this counter starts at the number of clients that it has. A whole number, 0 or more. `0`: each client needs a proof of work. See [`CONCEPTS.md`](CONCEPTS.md#creating-a-client). |
| `free_tier.CLIENTS_PER_DIFFICULTY_STEP` | `500` | How many new clients there are between two increases of the difficulty. A whole number, 1 or more. After the free clients the difficulty is 1 (one Blake2b zero), and each step adds 1. Each level is 16x the work. |
| `ui.DISPLAY_UNIT` | `mu` | What you read and type. `mu` (the default: the node's own accounting unit, not money held anywhere; large figures take an exact `K`/`M`/`G` suffix, `5100000` shown as `5.1M`, and the suffixed form can be typed back), `erg`, `btc` once `ledgers.bitcoin.payments.MU_PER_SATOSHI` is set, or a name declared under `ui.UNITS`. Purely presentational. Edited from the TUI's All page (or the POLICIES page's `display unit` lever) as a picker over exactly these; picking `custom…` there asks for a new name and its `ui.UNITS.<name>.MU_PER_UNIT` rate together, since one without the other is a display unit the node refuses to start against. |
| `ui.THEME` | `dark` | Colour scheme for `nodo tui`. `dark` (the palette before themes existed, and the default — `default` is an accepted spelling), `ubuntu` (the Ubuntu terminal palette), `light` (for a pale terminal), `mono` (no hue at all). Edited from the TUI's All page as a picker. An unrecognised name falls back to the default rather than refusing to start. `nodo tui --theme <name>` and `NODO_TUI_THEME` override it for one run, so two themes can be compared without a config write and the restart that carries. |
| `deposits.AUTOMATIC_REFILL` | `true` | Whether the manager may pay a peer on its own. It does not pay one only learned via gossip unless `deposits.AUTOMATIC_REFILL_GOSSIP_PEERS` is on ([see above](#transitive-peer-discovery-gossip)). Set `false` and no tick ever broadcasts a refill: a peer's deposit runs down and stays down until you run `nodo pay` or `nodo increase_peer_deposit`. While it is on, a tick that cannot read our balance on a peer does not top it up: an unknown balance is not a balance of zero (see [`TROUBLESHOOTING.md`](TROUBLESHOOTING.md)). Delegation, peer refreshes and the cold-wallet sweep are unaffected — the sweep moves this node's funds between its own wallets and pays nobody. |
| `deposits.AUTOMATIC_REFILL_GOSSIP_PEERS` | `false` | Whether the automatic refill also funds a peer learned only via gossip and never connected to or paid by hand. Off by default because identities are free to mint, so a relayed Sybil peer would draw a full deposit from every refill-enabled node that learns it. Only matters when `deposits.AUTOMATIC_REFILL` and `network.DELEGATE_EXECUTION` are on; it never enables refills by itself. Any value other than `true` counts as `false`. |
| `deposits.MAX_FEE_OVERHEAD` | `0.02` | Largest share of a peer deposit that may go to the transaction fee. Sizes the deposit. |
| `deposits.REFILL_BELOW` | `0.2` | Refill a peer once its balance drops below this share of a full deposit. |
| `deposits.DEFAULT_INITIAL_PERIODS` | `360` | How many maintenance periods (`MANAGER_ITERATION_TIME`) a new instance is funded for when the client sends no `initial_mu`: the node funds the start with `EstimatedCost.cost` (the builds) plus the funding sum of this many periods, `init_maintenance_cost × (1 + v)^k(i)` for the period `i` (#636). 360 periods of 10 s is one hour. A whole number, at least 1. Each child of a service gets this default in its own `StartService`, paid by its parent. `deposits.INITIAL_RUNTIME_HOURS` was removed: a config that still sets it is refused at load. See [`PRICING.md`](PRICING.md#starting-an-instance). |

Prices are whole MU: there is nothing smaller to express, so a fractional one is refused
rather than rounded. Set any price to `0` to give that resource away.

A display unit other than `erg`/`mu` is declared explicitly — the hook for showing a
fiat figure later. Its rate is static and nothing refreshes it, so it goes stale; it
never affects what is charged:

```yaml
ui:
  DISPLAY_UNIT: usd
  UNITS:
    usd: { MU_PER_UNIT: 500000000, SYMBOL: "USD", DECIMALS: 2 }
```

## `balancers`

Every parameter of the peer-selection formula, and nothing else. `SOCIALIZATION_FACTOR`
and `COST_AVERAGE_VARIATION` moved here from `costs:`, unchanged — they were always peer
selection rather than pricing — and the rest of the formula now lives beside them.
[`REPUTATION.md`](REPUTATION.md) walks the whole formula through at these defaults, with
worked numbers.

The order of the candidates has three keys, in this sequence: the price bound (a bounded
candidate first), then the **interruption class** (a smaller class first), then the score
below. The class is a rank and never a term of the score, and it removes no candidate. It
compares the `on_close` and `closes_at` of the quote with the **funded life** of the
instance: the periods that `initial_mu`, less the builds, pays at the quote
(`deposits.DEFAULT_INITIAL_PERIODS` if the request has no `initial_mu`), times
`maintenance_seconds_loop`. The funded life is a lower bound of what the client may need,
because the client can add balance later.

| Class | `on_close` | The close |
|---|---|---|
| 0 | `REFUSE`, or `closes_at` is 0 | any |
| 1 | `HIBERNATE` | at or after the end of the funded life |
| 2 | `STOP` | at or after the end of the funded life |
| 3 | `HIBERNATE` | before the end of the funded life |
| 4 | `STOP` | before the end of the funded life |

A stop is always worse than a hibernation in the same position, and a close inside the funded
life is worse than one outside it. Class 2 comes before class 3: a stop that may never come,
against a pause that will come. The distance of `closes_at` is not used inside a class. Before
it asks for a quote, a node skips a peer whose stored `Peer.activity_window` says that the peer
is closed now. With no schedule, or one that it cannot read, it does not skip: the quote is the
authority.

A candidate is ranked by an effective cost in log space:

```
score(peer)  = −ln(cost_mu) + SOCIALIZATION_FACTOR · r̂ + ONCHAIN_REPUTATION_WEIGHT · ô
                            + OFFCHAIN_REPUTATION_WEIGHT · ŝ + DONATION_WEIGHT · d̂
score(local) = −ln(cost_mu) + LOCAL_BIAS              + DONATION_WEIGHT · d̂

r̂ = r / (|r| + REPUTATION_HALF_CREDIT)   ∈ (−1, 1)   sign-preserving: a peer that
                                                     failed us is still penalised
ô = S / (|S| + ONCHAIN_REPUTATION_HALF_CREDIT)  ∈ (−1, 1)
    S = Σ_p cred(p) · sign(v_p) · min(|v_p| · burned_erg(p), ONCHAIN_PUBLISHER_CAP)
    v_p     = the share of its own proof p stakes on this peer, netted
    cred(p) = max(0, cos(v_p, r̂))  — how far p's opinions about peers agree
                                      with ours, over the peers we both rate
ŝ = Σ_p w(p) · v(p) / (Σ_p w(p) + OFFCHAIN_REPUTATION_PRIOR)  ∈ (−1, 1)
    v(p) = the score that the off-chain proof of p gives this peer, as r̂
    w(p) = cred(p) · max(0, r̂(p))  — p agrees with us, and p did good work for us
d̂ = C / (C + DONATION_HALF_CREDIT)       ∈ [ 0, 1)   bonus only, never a penalty
```

`local` gets neither reputation term: this node holds no evidence about itself, and what
the chain says about it is what it published.

`ô` is the *on-chain* reputation — a different quantity that shares the name and, unlike
`r̂`, one that can be bought (an opinion is worth `share × burned ERG`). The burn **is**
counted, and `cred(p)` is what keeps counting it from being a way to buy a routing
decision: a reputation proof is not a peer, so instead of asking who owns it, this node
asks what it has said. Each proof's opinions about peers are compared with our own local
scores for those same peers — the cosine over the peers both of us rate — and its burn is
scaled by the result.

That is worth reading twice, because it is the whole design. A proof that praises a peer
that failed us is discredited **by that praise**, not by a rule about its owner. A proof
we share no ground with scores `0` and its burn buys nothing, which is the default and
the common case: a freshly minted proof that has only ever spoken about its own node
overlaps with us nowhere. And a newcomer can still earn a voice by agreeing with us about
peers we both know, which an owner test could never allow. Local reputation stays on
**peers only** — nothing is stored about proofs. `cred` is computed on the hourly tick,
against every peer we know, and stored beside the row it scores.

`cred` is clamped at zero rather than sign-preserving: disagreement silences a proof, it
does not invert it. Were it to invert, paying a proof to denounce a rival would promote
that rival. It is also mirrorable — this node publishes its own scores
(`submit_to_ledger`), so agreement can be bought by copying them. What that costs the
attacker is the **burn**: real ERG, per subject, and `ONCHAIN_PUBLISHER_CAP` does not
change it, because minting proofs is free and a burn split across several proofs never
meets the cap. Against a mirror the term is just `burned / (burned + 5)` bought with real
money and ceilinged at `ONCHAIN_REPUTATION_WEIGHT` — and a mirror only earns credibility
with the peers whose published opinions it copied, so the same burn reaches fewer victims.
The cap shapes the curve for a single honest publisher, and nothing more. One limitation
is accepted rather than solved: `cred` is earned on the subjects we and the proof both
rate, then spent on subjects we hold no opinion about.

The chain is read on an hourly tick into SQLite; a routing decision does no network I/O
and computes no agreement, and an index that has never filled scores **every** candidate
zero, never some. The cost of moving `cred` off the routing path is stated plainly: a peer
that failed us ten minutes ago drags its vouchers down at the next tick, not at the next
launch.

Because price enters as a logarithm, **each weight is the maximum equivalent price
discount**: a weight of `W` lets the best possible candidate on that term beat a price up
to `e^W` higher, and never more. That is the whole reason for this shape — the previous
one divided reputation by the network's total, which made it worth ~0.2 against a
`log(cost)` of ~14, so price decided every comparison and reputation broke only near-exact
ties.

| Key | Default | Meaning |
|---|---|---|
| `balancers.SOCIALIZATION_FACTOR` | `2` | Weight of a peer's reputation, i.e. the largest price premium reliability can beat (`e²` ≈ 7.4×). |
| `balancers.REPUTATION_HALF_CREDIT` | `50` | Reputation at which half that weight is earned. A peer's standing no longer depends on how many peers exist. Also what bounds our own opinion vector when `cred(p)` is computed. |
| `balancers.ONCHAIN_REPUTATION_WEIGHT` | `0.3` | Weight of what the **ledgers** say about a peer (`e^0.3` ≈ 35 % premium at most). Equal to `DONATION_WEIGHT`, with a matching half-credit, so **a burned ERG is worth a donated ERG** at every point on the curve. An operator may weight either system higher; the node **warns** (it does not refuse) when the first ERG burned is worth more than the first ERG donated, comparing `W_o / H_o` against `W_d / H_d`. See [`REPUTATION.md`](REPUTATION.md), [`DONATIONS.md`](DONATIONS.md) and issue #353. |
| `balancers.ONCHAIN_REPUTATION_HALF_CREDIT` | `5.0` | Agreed, burn-weighted ERG (`S`) at which half that weight is earned. `5` ERG is `DONATION_HALF_CREDIT` in the same units (`5000000000` nanoERG at `MU_PER_NANOERG: 1`): the two curves share a scale, not only a ceiling. |
| `balancers.ONCHAIN_PUBLISHER_CAP` | `5.0` | The most any one proof may contribute to `S`, in ERG. It binds a single honest publisher and nothing else — minting a proof is free, so a burn split across several never meets it. Above 5 ERG behind one proof, burning earns less than donating the same; at or below, the two are identical. |
| `balancers.OFFCHAIN_REPUTATION_WEIGHT` | `1.0` | Weight of what the signed **off-chain** proofs of other nodes say about a peer (`e^1` ≈ 2.7× premium at most). Below `SOCIALIZATION_FACTOR`: what this node saw itself comes first. A proof costs nothing, so a publisher has a voice only when it agrees with us and did good work for us (#652). See [`REPUTATION.md`](REPUTATION.md#off-chain-reputation). |
| `balancers.OFFCHAIN_REPUTATION_PRIOR` | `1.0` | The voice that `ŝ` starts from. One weak voice does not move a peer far. |
| `balancers.OFFCHAIN_SUBJECT_VOICE_CAP` | `5.0` | The most that the voices of all publishers add up to on one subject. Above it each voice is scaled by the same factor: the weighted mean stays and only the confidence is bounded. Stops one operator with many identities from getting many voices (#659). `0` is no cap. |
| `balancers.DESCRIPTOR_CLAIM_ENTER_SCORE` | `0.5` | The score at which a claim of synonym or of subset about a descriptor enters the table of claims (#758). It is a score from `0` to below `1`, made from the same voices as `ŝ`. Keep it high: a claim that enters lets this node treat two formals as one. |
| `balancers.DESCRIPTOR_CLAIM_LEAVE_SCORE` | `0.25` | The score below which a claim that is in the table leaves it. It must not be above the score to enter. The gap between the two stops a claim from entering and leaving on each tick. |
| `balancers.COST_AVERAGE_VARIATION` | `1` | How much the `price_volatility` of a bounded quote inflates its cost when candidates are compared (`cost * (1 + v * k)`). Bounded candidates are always ranked ahead of unbounded ones (#636). |
| `balancers.DONATION_WEIGHT` | `0.3` | Weight of a peer's donation credit (`e^0.3` ≈ 35 % premium at most). **The safety parameter** — a high value closes the network to newcomers; see [`DONATIONS.md`](DONATIONS.md). |
| `balancers.DONATION_HALF_CREDIT` | `"5000000000"` | Donation credit, in MU, at which half that weight is earned. |
| `balancers.DONATION_AGE_SCALE` | `31536000` | One year, in seconds. An old donation weighs more: `1 + ln(1 + age / this)`. |
| `balancers.LOCAL_BIAS` | `1.0` | How much this node prefers running work itself. `1.0` reproduces the existing policy exactly (local tolerates a price up to `e¹` ≈ 2.7× higher than a peer's); it used to be a flat reputation of 1 hidden inside a branch. |

Weights must not be negative, and the half-credits must be positive — the node refuses
the config otherwise. A negative donation weight would turn the count list into a
punishment mechanism, which is what would make patching donations out rational. The
burn-versus-donate exchange rate is the one thing here that decides an incentive rather
than a ranking, and it is a **warning** rather than a refusal: which system an operator
weighs higher is theirs to choose, and the log line says what the config actually prices.

## `costs`, `timing`, `client`

What is left after pricing and peer selection moved out: `TUNNEL_CHARGE_INTERVAL_KB`
(how much traffic accumulates before it is billed) and `ALLOW_DEBT`; plus
maintenance-loop timing and client slot/expiration policy.

| Key | Default | Meaning |
|---|---|---|
| `timing.GET_SERVICE_IDLE_TIMEOUT` | `30` | Seconds a peer's `GetService` may send nothing before this node gives up on it and asks the next peer. A silence, not a deadline: a large service still arriving is not cut. `0` disables. |
| `timing.GET_SERVICE_TIMEOUT` | `1800` | Ceiling, in seconds, on a whole `GetService` transfer from one peer, so a peer that trickles bytes cannot hold `nodo execute` forever. `0` disables. Either timeout costs the peer 100 reputation (`get_service_timed_out`); a service that does not hash to the id asked for is dropped and costs it 1000 (`get_service_wrong_hash`). Each is scored once per peer and service, not per retry. A peer that did not send a service is not asked for that service again for 1 minute, then 5 minutes, then 30 minutes, then 1 hour after each new failure. The node keeps this in memory only: a restart forgets it. |
| `client.UNLIMITED_TARGET_BALANCE_MU` | `100000000000` | The balance, in MU, that the maintenance thread keeps an unlimited client at (`nodo clients unlimited <id> on`; the node's own `dev-*` clients are unlimited by default). The top-up is an ordinary `credit` in the ledger: nobody has infinite MU. Turning the flag off stops the top-ups and takes nothing back. The default is 100 ERG at one MU per nanoERG. `0` turns the top-up off. |
| `client.ACCEPT_NEW_DEPOSITS` | `true` | Set `false` to stop `GenerateDepositToken` for every client (local or peer): no one can open a new deposit, so no one can acquire MU beyond what they already hold. Existing balances keep spending normally -- this only closes the door on new top-ups. Use to stop onboarding new demand, or to cap growth even while demand exists. |

## `service_sources` — a service that nobody holds, from its published sources

A service is asked for by its id: a service that starts it as a dependency (`StartService`
by hash), a delegated execution, `nodo get`. When no known peer has it, the node only asks
its peers again later. With `service_sources.AUTO_ACQUIRE` on (the default) and a
`source-application` core service configured, it also asks the `source-application` core
service (`core_services`) for the sources of that id, downloads the first one that works and
imports it. The sources are the ones that `nodo publish` registers: the id is the key, and the
value is a plain URL, either a `.celaut.bee` file or a UTF-8 manifest with one part URL for
each line. It does not matter which host serves it.

`nodo execute`, `nodo service_envs` and the other commands of the operator already do this,
with no limit, as `nodo download` does. The automatic path is the same for a request that
somebody else makes, so it has these limits:

- **Who.** Only a caller that the node knows starts it: the operator (`nodo get`), a local
  instance, or a caller with a `client_id` that this node minted (`require_caller`). Each
  caller may make `WANTS_PER_CALLER_PER_HOUR` such wants. For any other request the node only
  asks its peers. The id must be 64 hex characters.
- **Where.** Only `http` and `https`. The URL, and each redirect (five at most), is read
  with one parser (urllib3's), and a URL that another parser could read in another way is
  refused: a `\`, a space or a control character, a user or a password before the host.
  The host is resolved once, every address must be public (not loopback, private,
  link-local, multicast, or such an IPv4 address inside an IPv6 one, NAT64 included), and the
  connection goes to that address. So a name that changes its answer after the check (DNS
  rebinding) does not move the request. No credentials are sent, and no proxy or `.netrc`
  of the environment is used.
- **How much.** The download is streamed to a file, and stops at `MAX_DOWNLOAD_MB` in all
  (the `Content-Length` of each response is read first, then the bytes that arrive, over all
  parts). A body in a `Content-Encoding` other than identity is refused. The disk must have
  twice that room. At most `MAX_SOURCES` sources, `MAX_PARTS` parts in a manifest,
  `MAX_HOSTS` hosts and `MAX_REQUESTS_PER_HOST` requests to each host, for one service.
- **How long.** All the downloads of one service take `DEADLINE_SECONDS` at most (a request
  that is still open then is cut), and a body slower than `MIN_KIB_PER_SECOND` is given up.
  The automatic path runs on a thread of its own, one service at a time, so the manager
  thread (billing, deposits, instances) never waits for it. `nodo get --now` waits for it in
  its own process.
- **What is kept.** It needs `misc.VALIDATE_ON_IMPORT` on, and the import is given the id that
  was asked for: a file that hashes to another id is not written to the registry, and the
  blocks that it added are removed. The tags of a service that the node holds are not
  changed by a source.
- A service that no source gave is not looked up again for `RETRY_AFTER_SECONDS`.

The node needs a `source-application` core service in `core_services`, and starts it as it does
for any command that uses it (on the thread of the automatic path).

| Key | Default | Meaning |
|---|---|---|
| `service_sources.AUTO_ACQUIRE` | `true` | Try the sources of a service that no peer holds, for a request that is not the operator's. It does nothing if the node has no `source-application` core service. `false` turns it off. |
| `service_sources.WANTS_PER_CALLER_PER_HOUR` | `10` | The wants for the sources that one caller (a `client_id`, or a local instance) may make in one hour. `0` is no limit. |
| `service_sources.MAX_DOWNLOAD_MB` | `2048` | The most that one download may take, all its parts together. `0` is no limit. |
| `service_sources.RETRY_AFTER_SECONDS` | `3600` | Seconds before the sources of the same service are tried again. Kept in memory: a restart forgets it. |
| `service_sources.TIMEOUT_SECONDS` | `60` | Seconds that a request to a source may wait to connect and for each read. |
| `service_sources.DEADLINE_SECONDS` | `1800` | The most time for all the downloads of one service together. `0` is no limit. |
| `service_sources.MIN_KIB_PER_SECOND` | `16` | A body that arrives more slowly than this (on average, after its first `TIMEOUT_SECONDS`) is given up. `0` is no minimum. |
| `service_sources.MAX_PARTS` | `64` | The most parts of one manifest (`nodo publish` makes parts of 1000 MB). `0` is no limit. |
| `service_sources.MAX_SOURCES` | `3` | The most sources of one service that are tried. `0` is no limit. |
| `service_sources.MAX_HOSTS` | `8` | The most hosts that are asked for one service. `0` is no limit. |
| `service_sources.MAX_REQUESTS_PER_HOST` | `80` | The most requests to one host for one service, redirects included. `0` is no limit. |

## `host_limits` — how much of this machine nodo may take

For a node sharing a PC with the person using it. Nothing else in the config refuses a
paid workload: `pricing.SCARCITY_*` makes a loaded machine expensive and `low_demand`
gates only the opportunistic fallback, so without these a client may rent every core and
every byte the host has.

CPU, RAM and disk are **admission ceilings**. They are checked at launch and on every
resize, against the sum of what every instance has been *granted* (the `local_instances`
row the maintenance tick prices it by) plus what the newcomer asks for. That sum bounds
real usage rather than estimating it: the hypervisor holds each guest to the memory size,
CFS quota and image size it was created with. Nothing here samples live load.

Network has no grant to add up, so it is metered as it flows: the day's volume is counted
and the throughput shaped, both from the tunnel relay. Only **tunnelled** traffic
(see [`TUNNELING.md`](TUNNELING.md)) passes through there — an instance reachable on a
port of its own talks to the world without touching this node's relay.

The ceilings apply to every instance this node starts, its own included. A cap on what
nodo occupies that the operator's own instances could step over would not be a cap.

| Key | Default | Meaning |
|---|---|---|
| `host_limits.ENABLED` | `false` | Master switch. Off, none of the ceilings below apply. |
| `host_limits.MAX_CPU_SHARE` | `0.5` | Share of the host's **physical** cores that every instance's CFS quota may add up to. `0` lifts this ceiling. |
| `host_limits.MAX_RAM_SHARE` | `0.5` | Share of total memory that every instance's memory limit may add up to. |
| `host_limits.MAX_DISK_SHARE` | `0.5` | Share of the filesystem holding `main.STORAGE` that every instance's image may add up to. Measured against its **total** size, not its free space, so a disk something else filled does not quietly raise this node's allowance. |
| `host_limits.MAX_NET_GIB_PER_DAY` | `0` | Tunnelled traffic, both directions, per local calendar day. Spent, no tunnel opens and the open ones close; it resets at midnight and the running total survives a restart (table `tunnel_traffic`). `0` is unlimited. |
| `host_limits.MAX_NET_MIB_PER_SECOND` | `0` | Ceiling on tunnelled throughput across every tunnel at once. Shapes the relay by making it wait rather than closing anything, so a transfer over the ceiling gets slower and still finishes. `0` is unlimited. |

A refusal names the key that would change it, and every ceiling the instance breaches
rather than the first — an operator told only about memory would raise the memory share,
retry, and be told about disk. A capacity psutil cannot report lifts its own ceiling: an
unknown total is not evidence of a small one, and the memory pool and free-disk checks
still apply either way.

Edited from the TUI's Policies page, under `RESOURCES · footprint & hours`.

## `activity_window` — the hours work is taken in

The other half of `host_limits`: that one bounds how much of the machine may be rented,
this one bounds when. Rent the PC out overnight; keep it to yourself while you are
working.

Outside the window the node refuses **new** work: a client's `StartService`, a peer's
`GetServiceEstimatedCost`, a peer's `GetResourceAvailability`, and a running instance
asking for a child. Work descended from a dev client is exempt, which is what keeps
`nodo execute`, the core services and `nodo pack` working at any hour — the window is
about renting this machine out after hours, not about locking its owner out of it.

| Key | Default | Meaning |
|---|---|---|
| `activity_window.ENABLED` | `false` | Master switch. |
| `activity_window.WINDOWS` | `[]` | A list of `{START, END}` entries, one per open stretch of the day — a night shift and a lunch break are two entries, not one. Each `START`/`END` is local time, `HH:MM`; `START` is inclusive, `END` exclusive. An entry earlier `END` than `START` wraps around midnight: `22:00`–`06:00` is one window, open all night. An empty list, or an entry with `END` equal to `START`, means always open, so enabling the section before choosing the hours refuses nothing. The node is open whenever the clock falls inside *any* entry. |
| `activity_window.ON_CLOSE` | `refuse` | It goes into the offers that the node makes now; an instance keeps what its offer said, so a change is only for new offers (`FORCE_ACTUAL_ON_CLOSE_POLICY` overrides this). `refuse` stops taking new work and leaves instances running — they keep being charged, and an empty balance still reaps them. `stop` **also stops each instance not descended from a dev client** the moment its window closes, refunding what its balance still holds; its work is destroyed mid-flight, so only ask for it on a machine whose hours are genuinely not negotiable. `hibernate` **hibernates** each instance not descended from a dev client when its window closes: the VM stops, the disk, row, address and account stay, and the node saves the instance's CPU and RAM. On the first tick after the window opens the node wakes it with those resources, under the normal admission (service pool, host limits); if there is no room it stays hibernated and is tried again on the next tick. An instance that a client hibernated is never woken by the node, and one that cannot be hibernated (no revivable disk) is stopped as `stop` would. A hibernated instance pays only for its disk. **Hibernation stops the VM, it does not freeze it**: memory and processes are lost, so work that cannot restart from its disk is lost. In all three modes, an instance with a schedule gets no resource increase and no wake by hand while that schedule is closed (dev work is exempt). One policy is shared by every window. A stored schedule is in UTC, so daylight saving moves its local hours. The node announces its schedule in `Peer.activity_window`: the spans in minutes from 00:00 UTC and the `on_close` policy. **This tells a reader the hours in which the machine is not used by its operator.** It is a hint and not a promise; the quote is the authority. With no window configured the node announces an empty list of spans ("always open"). |
| `activity_window.FORCE_ACTUAL_ON_CLOSE_POLICY` | `false` | With `false`, an instance keeps the conditions of the offer that it started with (see below). With `true`, the node ignores the stored conditions and applies the current configuration to every instance, and to a start that brings an offer: the current windows, the current `ON_CLOSE`, the refusal of growth while closed, and the current `instances.SUSPENDED_GRACE_SECONDS` to decide if it can stop hibernated instances to make room. The node writes a line in the log. **This costs reputation**: the node is still bound by what it offered, and a delegating node that stored the quote can score a peer that does not do what the quote said. Must be `true` or `false`. |

**An instance keeps the conditions of its offer.** A start with a valid offer
(`Configuration.offer`) takes its conditions from that offer, also the hours in which the
node takes the start. A start with no offer takes the current ones, as its start quote
says. The instance keeps them for all its life: the hours, `ON_CLOSE`, the refusal of
growth while closed and the stop of hibernated instances to make room. A change of this
section is only for new offers. For example, an instance that started with no window is
not affected by a window that you add later. To stop an instance, use `nodo stop`. What
an offer does not state, such as the grace periods, follows the current configuration.

```yaml
activity_window:
  ENABLED: true
  WINDOWS:
    - START: "22:00"
      END: "06:00"
    - START: "12:00"
      END: "13:00"
  ON_CLOSE: refuse
```

A malformed entry is rejected at load, and so is the old single `START`/`END` pair —
there is no migration; replace it with a one-entry `WINDOWS` list. A schedule that
somehow reaches the runtime with an entry it cannot parse leaves the node open and logs
once: taking the node off the network over a typo would be a silent outage where a log
line is enough.

Edited from the TUI's Schedule page (linked from the Policies page, under
`RESOURCES · footprint & hours`), which draws every window on the day and supports the
mouse as well as the keyboard.

## `identity` — the node's name

| Key | Default | Meaning |
|---|---|---|
| `identity.MNEMONIC` | `""` | The one mnemonic behind this node's `peer_id`. The key derived from it (in the scheme of `identity.SCHEME`) signs `GetPeerInfo` and backs the TLS certificate. Empty or `"auto"` generates a fresh one of 24 words (256 bits of entropy) on first load — a node always needs a name. A key of `ml-dsa-87` (category 5) can be no stronger than the words, so 12 words (128 bits) are not sufficient for it. A mnemonic that exists does not change. **Secret.** |
| `identity.SCHEME` | `ed25519` | The signature scheme of the identity: `ed25519` or `ml-dsa-87` (FIPS 204, level 5). One identity, one scheme, no hybrid. The `peer_id` is the public key of that scheme: 32 bytes (64 hex characters) for `ed25519`, 2592 bytes (5184 hex characters) for `ml-dsa-87`. The same mnemonic gives an unrelated key in each scheme, so **changing it makes a new node**. The node checks the name at load: an unknown name stops the node, and so does `ml-dsa-87` when the installed `cryptography` has no ML-DSA. |
| `identity.ACCEPT_SCHEMES` | `[ed25519, ml-dsa-87]` | The schemes that this node verifies. A message in another scheme reads as not signed. The scheme of the node is always accepted. An unknown name stops the node at load. A known name that this node cannot run (`ml-dsa-87` without ML-DSA in `cryptography`) is left out, with one warning in the log. |

### Schemes and sizes

- An `ml-dsa-87` node announces its scheme in `Signed.Body.scheme`, like any node. A peer
  that knows only Ed25519 (an older node, or one with `ACCEPT_SCHEMES: [ed25519]`) sees it
  as an **unknown scheme**: it reads its messages as not signed and does not verify the peer.
  This is the expected result. Use `nodo protocol` to compare the scheme of a peer with
  yours.
- The signed bibliography of an `ml-dsa-87` message holds FIPS 204 and FIPS 202 (about 5 MB).
  The messages go through bee-rpc in blocks, so the gRPC limit stays at its default of 4 MiB.
- A key of `ml-dsa-87` does not fit in a QR invitation. Connect with `nodo connect <ip:port>`.
- On Ergo, the object of an opinion goes in R5 as its blake2b-256 digest when it is larger
  than 1024 bytes, so an `ml-dsa-87` peer is addressed by the digest of its key.
- The key of the Tor service is Ed25519 because Tor needs it. It does not depend on `identity.SCHEME`.

On no ledger, and deliberately separate from the wallets below: each wallet signs this
identity on each reputation proof it publishes, and that pair travels with it, so a wallet can
be added, dropped or rotated without every peer seeing a different node. Changing
`identity.MNEMONIC` *does* make a new node, orphaning the deposits and reputation
recorded against the old one. See [Node identity](CONCEPTS.md#node-identity).

## `ledgers.ergo` — payments & reputation

There is a **single** Ergo wallet. Clients pay its derived P2PK address; excess is
swept to a cold wallet once thresholds are met. Payments/reputation require Java
(see [`INSTALL.md`](INSTALL.md)).

| Key | Default | Meaning |
|---|---|---|
| `ledgers.ergo.WALLET_MNEMONIC` | `""` | The one wallet the node controls: what it is paid into, what publishes its reputation proofs, and what attests its identity on Ergo. Not the node's identity. Empty disables payments/reputation; `"auto"` generates a fresh mnemonic on first load. **Secret.** |
| `ledgers.ergo.NODE_URL` | `https://node.sigmaspace.io` | Ergo node used for chain access. |
| `ledgers.ergo.payments.MU_PER_NANOERG` | `1` | What one nanoERG buys in MU — the one place the node's unit of account meets real money, and what peers are told as `ContractRate.mu_per_unit` (MU per base unit). A whole number. ERG↔nanoERG is fixed in code, not here. |
| `ledgers.ergo.reputation.REPUTATION_PROOF_ID` | `""` | This node's reputation proof id (reconciled by `nodo sync_reputation_proof`). |
| `ledgers.ergo.reputation.DISCOVERY_MIN_LOCKED_ERG` | `"0.1"` | ERG (decimal string) that a proof must have locked for the ledger peer search (`communication.DISCOVER_PEERS_ON_LEDGERS`) to take the node that a locator of the proof gives: all the ERG of the proof's boxes at the contract, also the reserve box. A value that is not a number gives the default. |
| `ledgers.ergo.reputation.LOCKED_ERG` | `"0"` | ERG (decimal string) that this node keeps locked in its own proof, in the box that declares it. `nodo reputation lock <ERG>` sets it and publishes the proof. The ERG cannot be taken out of the proof, so a lower value takes nothing back. |
| `ledgers.ergo.payments.HOT_WALLET_LIMITS` | `100` | Max ERG kept in the operational wallet before sweeping. |
| `ledgers.ergo.payments.COLD_WALLET` | `""` | Public address to sweep excess to. Empty disables sweeping. Never a mnemonic. |
| `ledgers.ergo.payments.DONATION_PERCENTAGE` | `"0.02"` | Share of **incoming payments** donated to the people who write this software. Applies to earnings, not to the sweep below, and works with no cold wallet. The transaction fee comes out of this share, never on top of it. Set it to `0` to opt out. |
| `ledgers.ergo.payments.DONATION_WALLETS` | one address | Who this node funds: `{ address, weight }` entries. Weights are normalised and split what has accrued. A share below Ergo's minimum output stays accrued rather than being handed to the other wallets. |
| `ledgers.ergo.payments.DONATION_MIN_TRANSFER` | `"0.1"` | Smallest donation payout (ERG, decimal string). Below it the debt keeps accruing. |
| `ledgers.ergo.payments.DONATION_CREDIT_WALLETS` | one address | Whose contributions this node recognises when it routes work: `{ address, weight }` entries, normalised within the ledger. **A trust decision** — a bad pay list costs you, a bad count list is paid for by every peer you route to. |
| `ledgers.ergo.payments.DONATION_MIN_CONFIRMATIONS` | `10` | Confirmations a donation needs before it counts. The mempool is never read. |

Donations are read off the chain by every node independently and never announced over
the protocol; what a donor gets is a bounded bonus in *other* nodes' peer selection. The
full mechanism, the two lists and why they are separate: [`DONATIONS.md`](DONATIONS.md).
`nodo donations` prints what this node pays, what it counts, and what is accrued.

### `ledgers.bitcoin`

A second payment system, priced by `payments.MU_PER_SATOSHI` (shipped as `1400000`, worked
out at $0.50/ERG and $70,000/BTC with `MU_PER_NANOERG: 1`; change it to your own market).
A satoshi is worth about a million nanoERG, so borrowing `MU_PER_NANOERG`'s `1` would sell
an hour of compute for a millionth of its price, and the node warns if you do. Set it empty
and the node does not offer Bitcoin at all.

`BACKEND` decides how this node reaches Bitcoin and where the key is. All three can be
paid and can pay. With `explorer` (a public Esplora HTTP API) — the default, and Ergo's
posture — the node derives its wallet from `WALLET_MNEMONIC` here, builds and signs
every transaction itself, and asks the explorer only which outputs it owns and to relay
the result. With `core` the key is in the wallet of a bitcoind you run and back up, so no
mnemonic is generated for it.

With `service` the node runs the bitcoind itself, as the `bitcoin-node` core service,
and derives its wallet from the same `WALLET_MNEMONIC` — Core doing the signing. That
needs `RPC_USER`/`RPC_PASSWORD` (Core's cookie lives inside the service and cannot be
read from here) and `core_services.bitcoin-node`. `PRUNE_MIB` sizes the chain it keeps:
`0` is the whole ~700 GB with a `txindex`, anything else prunes to about that many MiB.
All of it is checked at startup.

`payments.MIN_CONFIRMATIONS` (`1`) is how many confirmations a payment needs before it
counts. The node states it to payers as `payment.min_confirmations` in its ledger
declaration, and a node that pays waits for the payee's number, not this one. A
`Payable` that comes before the number keeps its deposit token pending and answers
"not confirmed yet", so the payer can call again (#626).

Payers are sent to the node's own wallet; `payments.COLD_WALLET` is only where the
excess is swept. `WALLET_KEYS_EXTERNAL`, which used to switch the mnemonic off, is gone:
the backend decides, and a config that still has it is refused at load.

Every key, what it does, the BIP-84 path the service derives at, and why on-chain BTC is
for coarse node-to-node deposits rather than for a client topping up an instance:
[`BITCOIN.md`](BITCOIN.md).

> ⚠️ `WALLET_MNEMONIC` is a secret — on either ledger. With Bitcoin's `explorer` and
> `service` backends this file is the *only* backup of that wallet: nothing else
> stores the keys. The `nodo tui` All editor masks secret values; keep backups
> off-repo. Ergo and Bitcoin transactions are both **final and irreversible**
> (see [`KyA.md`](KyA.md)).

## Partial services (`misc.OMIT_FS`)

A service can need hundreds of gigabytes, nearly all of it in its filesystem. With
`misc.OMIT_FS: true`, the node keeps the specification and the other blocks of a service, and
not its filesystem. The empty file `.nofs` next to `_.json` in the registry entry marks the
service as partial. A service without it is complete.

| Operation | On a partial service |
|---|---|
| Price it, delegate it to a peer | Works. A delegation sends hashes only. |
| Run it on this node | Refused. The launch error says that the service is partial. |
| `GetService` from a peer | Not sent. The peer gets the answer for a service that is not held. |
| `nodo export`, `nodo publish` | Refused. |
| `nodo integrity` | Shown as partial, not as damaged. |
| `nodo download` (with `misc.OMIT_FS: false`) | Gets the filesystem and removes `.nofs`. |

How the node gets a service with `misc.OMIT_FS: true`:

- **`misc.VALIDATE_ON_IMPORT: true`.** The node reads the complete service, hashes it, checks the
  id, and does not store the filesystem. The transfer costs the full bandwidth and no disk.
- **`misc.VALIDATE_ON_IMPORT: false`.** The node asks the peer to skip the filesystem. The
  bytes do not cross the network. The id cannot be checked over what the node does not
  receive, and the node says so.

A download from a source (`nodo download`) writes the artifact to disk before it imports it, so it
needs the disk for that file for a short time.

Turning the option on does not remove anything. `nodo storage:prune_blocks --remove` drops
the filesystem of each complete service and writes `.nofs`. Without `--remove`, the command
only reports these services. A service with a live local instance
stays complete, because the node builds the instance again from the filesystem when it
revives it.

## Descriptor store

The database never holds the bytes of a descriptor bibliography. Before the node writes a
signed message (`Signed`), it replaces each entry of `Signed.Body.bibliography`, at any
depth, with a stub that holds the key of the descriptor. When it reads the message, it puts
the entries back and gets the exact bytes that the signer signed. A message with a
bibliography that has a cycle or a reference with no entry is not stored by reference.

The key is the local hash of the descriptor, the one that the node compares descriptors
with: the blake2b-256 hash of its parts, with each reference replaced by the key of the
entry that it names. The row holds the indexes of the references.

The node reads a descriptor from `contract/descriptors/`, then from
`${main.STORAGE}/descriptors/`. It writes there each descriptor that the contract does not
have, and names the file by its key. The content of the file is the bytes that the key is
the hash of. The node refuses a file with another hash. The one setting of the store is its
limit, below.

**Stop all instances before you upgrade from a version before issue #803.** An instance
that runs during the upgrade keeps no stored definition: its tunnels fail, and the node
cannot remove all its rules when it stops.

That version used another key. There is no conversion. When the
node opens its database, it deletes the stored proofs, fault evidence and successions of
that form, and empties each such value of the rows of peers, instances, starts and chat
messages. At start it deletes the files of that form.

- **A missing descriptor.** The node does not use the message as valid and does not give it
  to a peer. It keeps the row. A later message from the source writes the file again. This
  can occur after an upgrade changes a file of `contract/descriptors/`.
- **Garbage.** `nodo storage:prune_blocks` reports each file of the store that is older than
  one hour and that nothing needs. With `--remove`, it deletes these files. A file is needed if
  a row names it, if it has a text that a service of the registry points to, or if such a file
  names it. If something cannot be read, the command removes nothing.
- **The index.** The texts of the files of the store are in the index of the blocks, as the
  texts of the contract are. The node thus asks a peer to skip a text that the store has, and
  writes no second copy of it in `main.BLOCKDIR`. A node that runs sees at its next start a file
  that another process wrote.
- **Big texts.** The texts of `contract/descriptors/` are blocks for bee-rpc. The node reads
  them from these files, with an index in the database. A stored service that points to a text
  of the project (for example the stone) has its own copy in `main.BLOCKDIR`, because these
  texts change. It has no copy of a published document of `contract/descriptors/documents/`. If
  an update removes or changes that document, the node writes the id of the service and of the block in the log at
  start. Import the service again, or put the file back. A service in a workload of a stored
  service has its own bibliography. A big text that is in the two is one block.

### The limit of the disk space

`main.MAX_DESCRIPTOR_STORE_SIZE` is the most disk space, in bytes, for the descriptors that
the node stores. It is empty by default: there is no limit. A value that is not a whole
number of 0 or more stops the node at start.

- **What counts.** The files of `${main.STORAGE}/descriptors/`, and each entry of
  `main.BLOCKDIR` that is not a block of the filesystem of a service of the registry. A text
  that is in the two places counts one time. The files of `contract/descriptors/` do not
  count. The limit counts the sizes of the files, not the blocks of the disk.
- **Removal.** When a new descriptor does not fit, the node removes what nothing needs, the
  oldest first, until it fits. It does not remove what a row of the database or a stored
  service needs, what changed in the last hour, or what such an entry names. It removes
  nothing if a service, a row, the database or a file of the store cannot be read. It does
  not remove anything during the store of a service.
- **No room.** A message goes with its texts inline, and the request gets its answer. A
  stored service keeps its texts inline in the registry. A request that must write a
  descriptor in the store ends with `RESOURCE_EXHAUSTED`. A pack that needs a new block
  fails. The command `nodo storage:prune_blocks --remove` also removes what is recent.
- **The charge of a start.** A local start checks the size of the descriptors of its
  instance before the build. If they do not fit, the node builds nothing and gives the
  charge back. It writes them before the guest runs, with a second check: if the store
  became full during the build, nothing runs and the node gives the charge back. A
  write that fails after the guest ran stops the instance, and the charge stays.
- **What is not checked.** The limit is checked before the node writes a file of the store,
  a block of a text or the block of a message. These writes do not pass the limit together.
  The blocks that bee-rpc receives (a `StartService` with a service, the answer of a peer),
  the copies that a store of a service makes of the texts of the project, and the filesystem
  blocks of an import or a pack are written with no check. The next check counts them, so
  the disk space can be above the limit.

## `general_flags`, `misc`, `logs`, `low_demand`, `publisher`

- `general_flags.SIMULATE_PAYMENTS` (`false`) — a development flag. With it, the node announces
  the simulated payment contract. Two nodes can pay each other with it only if each one has the
  flag. A node without the flag does not use the contract of a peer and refuses a payment on it.
  No money moves: a node with the flag credits each caller that asks, so do not set it on a node
  that serves other people.
  The flag also blocks each real payment of the node. It signs no transaction on a chain: no
  payment to a peer (`nodo pay` included), no sweep to a cold wallet, no donation and no
  reputation proof or locator. `nodo pay` stops with a message.

  The node also uses no payment contract on a chain:
  - It announces only the simulated contract, in its peer information, in `nodo offer` and in
    the configuration that it gives to a service.
  - It does not store a contract of a peer on a chain. It does not use the ones that it has
    stored: it shares no payment method with a peer that does not simulate. So it cannot
    delegate to that peer or add to its deposit there.
  - It refuses a `Payable` on a chain.

  A payment can be in progress when you set the flag:
  - A payment that this node sent: the node waits for the confirmation and calls `Payable`,
    as usual. It signs no new transaction.
  - A payment that a client or a peer sent to this node: the node does not credit it. The
    money stays in the wallet of this node. The payer gets an error, and `nodo tx_history`
    shows a `rejected` row with the deposit token. The token stays pending: if the flag is
    off again and the payer calls `Payable` before the token expires, the node credits it.
    A `nodo` payer does not call again, so give its money back, or credit it, by hand.

  To prevent this, set the flag when no payment is in progress.

  A peer removes the contracts that this node does not announce when it gets the new
  announcement. Until then, the peer can send a real payment, which this node refuses.

  When you remove the flag, the node announces its contracts on a chain again. It gets the
  contracts of each peer at the next announcement of that peer.
- `general_flags.SUBMIT_NETWORK_ADDRESS_TO_REPUTATION_PROOF` (`true`) — if the node publishes one
  locator (opinion type `celaut-node-locator`) on its reputation proof for each global address of
  its gateway, so that a node with no peer can find it on the Ergo chain (`docs/ERGO.md`). A
  locator that did not change is not spent again, and a changed address replaces its box. With
  `false` the node writes no locator and spends none; the boxes that it wrote stay.
- `misc.VALIDATE_ON_IMPORT` (`true`), `misc.CONFIGURATION_REQUIRED`.
- `misc.CANONICAL_SERVICE` (`refuse`) — what the node does with a service whose bytes are not the canonical encoding ([`CANONICAL_ENCODING.md`](CANONICAL_ENCODING.md)). `refuse`: the packer does not pack it, `StartService`, `GetService` and `nodo import` do not store it. `warn`: log it and go on, for a node that holds services packed before the rules. `off`: do not check. A value that is not one of the three is `refuse`. The packer checks the specification and the filesystem that it made. A node that gets a service checks the specification as stored. `StartService` also checks that the content hashes to the id that came with the request, whatever this setting says.
- `misc.OMIT_FS` (`false`) — keep services without their filesystem. See [Partial services](#partial-services-miscomit_fs).
- `logs.DEBUG_MODE`, `logs.MEMORY_LOGS`.
- `logs.TUNNEL_LOGS` — log every tunnel handshake, relay close and billing tick
  under `[TUNNEL]`. Off by default: one line per connection and per billed MiB
  buries the rest of the node log on a busy tunnel. See [`TUNNELING.md`](TUNNELING.md).
- `low_demand.*` — opportunistic idle scheduler (off by default; WIP).
- `publisher.*` — how `nodo publish` uploads a service and how a freshly-published
  source gets registered (GitHub repo, split and part sizes, auto-publish-tx settings).
  The service goes to a GitHub Release of `publisher.REPOSITORY`, tagged
  `celaut-<service id>`; nothing is committed to the repository.
  - `publisher.REPOSITORY` — `owner/repo`. It must be public, so that the
    `releases/download` URLs work without a token, and have at least one commit for the
    release tag to point at.
  - `publisher.BRANCH` — the branch the release tag is created on. Empty (default): the
    repository's default branch. It does not hold any file data.
  - `publisher.SPLIT_SIZE_MB` (`2000`) — a file above this size is uploaded as parts.
    At or below it, the file is one asset, `<service id>.celaut.bee`, and its URL is the
    source URL.
  - `publisher.PART_SIZE_MB` (`1000`) — size of each part. The parts go with a `manifest`
    asset that lists their URLs, one per line; the manifest URL is the source URL. Both
    sizes are at most `2047`: GitHub refuses an asset of 2 GiB or more.
  - `publisher.TOKEN` / `TOKEN_ENV_VAR` / `FALLBACK_TOKEN` / `FALLBACK_TOKEN_ENV_VAR` —
    the token. It must be allowed to create releases: *Contents: Read and write* for a
    fine-grained token, the `repo` (or `public_repo`) scope for a classic one.
  - `publisher.TIMEOUT_SECONDS`, `MAX_RETRY`, `BACKOFF_SECONDS` — applied to every
    release API call and asset upload.
  - Publishing the same service again reuses its release when the assets are already
    there, and replaces them when they differ (for example, other part sizes). The
    release stays a draft until every asset is uploaded, and is deleted if an upload
    fails, so a published release never points to a missing part.
  - `publisher.CHUNK_SIZE_MB` and `publisher.UPLOADS_PREFIX` are not read any more. They
    set the old upload through commits to the branch. Sources registered with those
    `raw.githubusercontent.com` URLs keep working while the commits stay in the
    repository; there is no migration.
