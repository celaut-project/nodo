# Concepts

A short, self-contained glossary of **celaut**: what a service is, what a node is,
and what the contract between two nodes says. Everything here is paradigm-level —
no term in it depends on how Nodo happens to implement it, and where a concept does
have an implementation in this repository, the pointer says where to read it:
[`USAGE.md`](USAGE.md) for the commands, [`PACKING.md`](PACKING.md) for the packer's
input format, [`CONFIG.md`](CONFIG.md) for configuration,
[`BACKENDS.md`](BACKENDS.md) for execution, [`PRICING.md`](PRICING.md) and
[`ERGO.md`](ERGO.md) for prices and settlement, [`REPUTATION.md`](REPUTATION.md) for how
a peer is scored. The paradigm itself is defined in
[celaut-project/paradigm](https://github.com/celaut-project/paradigm); the wire
contract quoted throughout is [`celaut.proto`](../contract/celaut.proto).

## Celaut

A network in which **services** are specialized software components encapsulated in
binary files, and **nodes** are the computers that discover each other, run those
services, and pay each other for the work. It is multi-ledger by design: no ledger is
part of the definition of anything — "not necessarily the only ledger to be used."

## Node

A single participant in the network. A node executes services (locally or by
delegating to peers), exposes a communication interface to the services it runs,
provisions their address + token, and resolves their dependencies. Turning a project
into a specification is explicitly *not* one of a node's responsibilities, though an
implementation may offer it.

## Service specification

A **deterministic, content-addressed** description of a program: its filesystem,
architecture, entrypoint, resource limits, API, and declared environment. It is
identified by the hash of its content (its **service id**), so the same
specification always has the same id, on any node.

It travels in two shapes, and only one of them is a package:

- **A package** — the importable, transmittable artifact: a framed container carrying
  the specification and the blocks it references.
- **A raw specification** — the specification's own bytes, for **hash verification
  only**. It is what the id is the hash of, and it is not importable.

## Instance

A **running** service — one launched specification executing in an isolated
environment. The specification is the blueprint (`service id`); the instance is the
live process (`instance id`). One specification can have many instances.

## Execution environment

A service is a binary that declares the architecture it is built for, so what runs it
is an isolated environment of that architecture, provisioned by the node. celaut names
no virtualization technology and a specification cannot ask for one: a node may boot a
microVM, emulate a foreign architecture, or refuse the work and delegate it, and the
service cannot tell which. Whatever tooling a node uses to *build* a specification is
not what the service runs in either.

The consequence for an operator is that a running instance is observed by asking the
node about it, never by inspecting the host's container or hypervisor tooling — the
node is the only thing that knows which instance a given process is.

## Balances and prices

A node prices each resource on its own — memory, CPU, disk, relayed traffic — and
nothing collapses them into a single number, so a node short on memory but rich in
disk can charge accordingly. Prices rise with contention, up to a ceiling the node
advertises alongside them.

Three things are kept apart, and conflating them is the classic mistake:

| | What it is |
|---|---|
| **MU** (monetary unit) | What a node *counts in*. An integer, so no balance goes through a float. It is the node's own unit of account and has **no intrinsic value**. |
| The **contract rate** | What one MU is *worth*. A property of the payment system, not of MU: each payment contract declares how many MU one *base* unit of its asset buys (`ContractRate.mu_per_unit`: per nanoERG, per satoshi, per smallest unit of a token), and that declaration travels to peers with every price. |
| The **display unit** | What a human reads and types. Purely presentational, local to one node, absent from the wire; changing it never changes what anybody is charged. |

### Payment systems

A payment system is just a **contract that declares its own rate**. MU is pegged to
nothing, and the accounting core of a node names no ledger: code reading a price is
expected to read the rate rather than assume one.

Two consequences worth stating plainly:

* **A node need not accept the ledger you hold.** Every node advertises the payment
  contracts it accepts (`Peer.payment_contracts`). Paying a peer means finding a
  contract you both hold; a peer that shares none with you will show you its prices
  and be unpayable by you. Sharing at least one is what makes two nodes able to trade
  at all.
* **A node may accept several at once.** What a node advertises is a list, not a
  choice, and which contract settles a given payment is decided per payment by
  matching against what the payer can actually pay with. A pair of nodes sharing more
  than one is ambiguous rather than free to pick — choosing between them is policy,
  and policy is not part of the contract.

Because the rate is declared per contract instead of assumed, a price quoted in MU
stays meaningful to a node that settles in something else entirely.

### Client balances

A client holds a balance with a node, counted in MU. How money becomes balance is the
payment contract's business: the contract defines what a deposit is, where the funds
go, and what proves that a given deposit belongs to a given client. The node's side of
it is the same whatever the ledger — it credits a balance once the contract says the
funds arrived, can quote what an execution will cost before it starts, and lets the
deposit behind a running instance grow or shrink while it runs.

What settles on a ledger is denominated by that ledger, not by anybody's display unit.
The flow for each implemented ledger is in [`ERGO.md`](ERGO.md) and
[`BITCOIN.md`](BITCOIN.md) — a node may offer either, both or neither — and what things
cost is in [`PRICING.md`](PRICING.md).

### Limit what an instance can spend

An instance can spend only the balance that it holds. When the balance is empty, the
node stops the instance. The balance is therefore a hard limit on the spend of the
instance. No other cost limit is necessary in the start configuration.

A father limits the spend of a child in this way:

1. Start the child with a small `initial_mu`. The build of the service comes out of it.
2. Add a small amount to the balance of the child at short intervals.
3. Let the child die if it needs more than one amount between two intervals.

If a price rises suddenly, for example with scarcity, the child can spend only the
amount that the father added. The father can then start a new child. This is the same
as the statement "if the child spends more than X at one time, I prefer that it dies".

A client that thinks a node charged too much does not need a limit in advance. The node
signs each `EstimatedCost`. When it has `price_bounded`, the price can rise by at most
`(1 + price_volatility)` per `volatility_period_seconds` from the launch (#636). The client
keeps the signed quote. If the real cost is more than the bound allows, the quote and the
real cost are the proof for a negative reputation. A node does the same with a peer that it
delegates to: it keeps the quote of the peer for the instance, and scores the peer when
the statement of the child shows more maintenance than the quote allows (#567).

The cost of the start is inside this limit. The client pays `initial_mu` and nothing
else (#563). The node takes the cost of the build from the balance of the new instance,
so the balance is `initial_mu` less the build. The maximum spend of the father is
`initial_mu`, less the refund when the instance stops. The `cost` field of the quote is
what the start spends: the build and the builds of the initial children, with no balance.
A father funds `N` maintenance periods with `cost` plus the funding sum of `N` periods.
See [`PRICING.md`](PRICING.md).

- If the build does not fit in `initial_mu`, the node rejects the start and charges
  nothing.
- The balance after the build must be at least one maintenance period with the resources
  at the start. If it is less, the node rejects the start. This stops an instance that
  dies at the first tick after the father paid the build.
- A father that wants "start this service only if the start costs at most X" sets
  `initial_mu` to X plus the minimum runtime. No new field is necessary.
- If the request has no `initial_mu`, the node uses `cost` plus its default balance
  (`deposits.DEFAULT_INITIAL_PERIODS` periods).

### An instance pays for its own MU

A service that earns money can turn it into MU, and so stay alive without a client. A
local instance calls `GenerateDepositToken` and sends no `client_id` (or its own token).
The node gives a token that pays into the balance of the caller, which it knows by its
address. The instance then pays on the ledger like a client, with the token in the
transaction, and calls `Payable`. The node proves the payment on the ledger, converts it
with the same rate as for a client, and credits the instance.

- It is a real payment: the node credits only what it finds on the ledger, and each token
  works once. An instance cannot credit itself with a transfer that did not happen.
- Only the instance itself. A token for another instance is refused, and a client keeps
  recharging an instance with `ModifyDeposit` (its father).
- If the instance stops before the node proves the payment, its father gets the MU, as it
  gets the balance that the instance left.
- In the statement of the instance the two ways are two kinds of movement: a `top_up` is
  the father, a `deposit` is the instance itself. A node that delegated the instance does
  not count a `deposit` as consumption.

### Read where a balance went

Every change of a balance is one movement in the ledger of the node, written with the
balance itself: a payment, the start of an instance and its build, each maintenance
period, a top-up, a refund, a tunnel. Each movement says what it was (`kind`), what it
concerns (the child, for a start that the account paid), and its cause (for a period,
the resources and the seconds that the node priced). The movements of an account add up
to its balance, and they are a chain: each one carries the hash of the one before it, the
first one hangs from a hash that is tied to the account, and a movement is never changed.
The hash of the last movement commits to all the history.

`GetBalanceStatement` returns the movements of an account, signed by the node:

- A client reads its own account with its client_id, and a local instance reads its own
  by its address.
- With `token`, the caller reads the account of a child of its own instead: an instance
  that it started. One statement is one account. The movements of a child are not in the
  account of its father: the father has the `child_start` that paid for the child, then a
  `child_bound` row that names it, and reads the child for the rest.
- The caller asks for a range of movements by their seq (`from_seq` to `to_seq`), or for
  nothing but the head of the account. The node answers the first movements of the range,
  up to its own limit, and the caller goes on from the last seq that it received, so none
  is skipped. The answer has the head (the last seq and its hash), the first movement that
  the node still holds, and how long it keeps them.
- A statement holds no credential. The account and the instances in it are named by a
  hash of their tokens, because a token is a key that can stop an instance or move its
  deposit. A statement can be shown to others.
- An instance that this node delegated to another node has no statement of its own here:
  to the service nothing is delegated, and its movements would say otherwise. A read of it
  with `instance_ref` (see below) goes to the node that runs it.

The caller pays for it, a fixed part and a part for each movement
([`PRICING.md`](PRICING.md)). A node that delegates work reads the statements of its own
account on its peers, and a peer whose statement does not continue the chain, or that
charges the account what the node did not cause, loses reputation
([`REPUTATION.md`](REPUTATION.md#what-a-peer-charges-from-its-statements)).

### Descendants and orphans

An instance stays alive while its father can judge it: the father holds the token, and only
the father can stop it or move its deposit. When the father dies, nobody holds that token.
The instance is an *orphan*. It runs on until its MU end, and the node that runs it cannot
say that someone asked for its end. So that a node cannot kill an orphan and keep its MU,
every ancestor can read and reach its descendants:

- **Read.** `GetBalanceStatement` takes an `instance_ref` (the hash of the token of the
  descendant, never the token). The caller shows a token that it already holds, or none for
  its own account, and the node finds the descendant below that account through the
  `child_bound` rows of each chain, up to `ledger.MAX_DESCENDANT_DEPTH` levels. The
  ancestor can be several levels above the descendant, and a father that is dead still
  serves as the root. A `child_bound` row shows the children of an instance, not their
  children: to go further down, read level by level. A statement of a descendant that runs
  on another node goes from node to node, and each one signs it again.
- **Who pays.** The instance that is called pays the reads that a node makes to its peers,
  from its own account. A ref that no peer linked is refused with no call and no cost. The
  caller pays only for a local read, or for a stopped instance that cannot pay.
- **Receipts.** The signed receipts of a tunnel and the signed rows of the account that
  pays for it must agree: the amounts, and the digest of the `close` that the last row of a
  session holds. One check (`receipt_statement.check`) does it for the node, for the CLI
  (`nodo statement check-receipts`, `nodo receipt verify --statement`) and for the TUI. A
  peer whose statement contradicts its own receipt is scored `statement_contradicts_receipt`.
- **Who asked.** A movement that a party asked for has `detail.actor`: `operator`, `client`
  or `instance`. A row without it is the node's own rule. A reader sees if the operator
  changed a balance or put an instance in hibernation, and does not confuse it with a
  charge that came from the rules.
- **Read it.** `nodo statement` lists the accounts of this node and their movements, checks
  each chain, and shows the faults and the receipts kept of peers; the TUI has the same in
  its LEDGER and RECEIPTS pages.
- **Liveness.** A statement shows money, not life. An ancestor opens a `DescendantTunnel`
  to the API of the descendant: to fake an answer, the node must run the service.
- **Stop.** The chain of an instance ends with a `stop` row (`reason`, `leftover`). An
  orphan ends only when its MU end. Any `stop` of an orphan with MU left is the fault of
  the node that ran it, whatever the reason: a VM that went down is started again for as
  long as there are MU, and a machine that failed is the fault of its operator. The node of
  the reader scores that peer `killed_with_mu`, and a node that charges for a VM that does
  not answer, `maintenance_while_unreachable`.
- **Kept for ever.** A statement of a descendant can be asked for at any time, so the
  node never deletes the rows of an account that lives, nor of a dead account with
  anything alive below it, at any depth.

A stop with the father alive cannot be told from a stop of the operator: no MU are lost,
but the father loses the service. See the known limits in
[`REPUTATION.md`](REPUTATION.md#known-limits-of-this-version).

By default the node never deletes movements (`ledger.RETENTION_DAYS` is 0). With a positive
`ledger.RETENTION_DAYS` it deletes only a dead account with no live descendant, whole,
that many days after its last row. What a node deleted before a
caller read it cannot be checked, so a caller that wants to check everything stays up to
date, and keeps what it reads: a signed statement is evidence that it can show, as a
receipt is ([`EXECUTION_RECEIPTS.md`](EXECUTION_RECEIPTS.md)).

## Address and token provisioning

To talk to a running instance you need its **communication address** (`ip:port`, from
the ports the specification declares in its `api`) and an **authentication token**.
Providing these is a core node responsibility. The API's transport, its `protocol`
(e.g. `grpc`) and its `mu_per_call` are declared by the specification itself, so what
a call costs and how it is spoken travel with the service rather than with the node
running it.

## Block

A content-addressed chunk of storage. Large files in a service's filesystem are not
embedded inline in the specification; they are stored as **blocks** referenced by
their content hash, which deduplicates identical large files across services.

## Peers and clients

**Peers** are other nodes a node has connected to; nodes reciprocally offer and
request services from their peers, so a node can run a workload locally or hand it
to a peer. **Clients** are the entities (nodes or external callers) that have
registered with a node and pay it.

A peer is named by its identity public key — see [Node identity](#node-identity).

### Creating a client

`GenerateClient` is how a caller gets its first identity on a node, so it cannot ask
for one: it takes no authentication, and anybody who can reach the gateway can call it.
What limits it is price rather than permission. The caller sends a `client_seed` (a UUID4
in hex) and it is required. The node hands out `free_tier.MAX_WORK_FREE_CLIENTS_PER_DIFFICULTY`
clients for nothing; past that it answers with a `PoWRequired` instead — a challenge to
hash until `Blake2b(challenge + solution)` ends in as many zeros as the difficulty,
which rises by one per block of that many clients. While clients are free, any new seed
works. A request with no seed, or with a seed that is not a UUID4, is refused.

The node stores nothing while the caller works. The challenge carries the `client_seed`,
a nonce and the difficulty under an HMAC the node computes with a secret derived from
its identity mnemonic, so it can re-derive on the retry what it issued without having
kept it — and the caller cannot lower its own difficulty. On the retry the node checks
the MAC, then that the seed is still free, and only then hashes: a seed whose client
already exists is refused before any work is done, which is also what stops one
solution creating the same client twice. The difficulty enforced is the one inside the
challenge, never the node's current one, so work already under way is not invalidated
by other callers arriving meanwhile.

A challenge also expires. It carries `expires_at` (unix seconds) under the same MAC, and
the node refuses it after that, by its own clock. Without this, a caller could ask for
many challenges while the difficulty is low, keep them, and solve them when the
difficulty is higher. The time is `communication.POW_CHALLENGE_VALID_SECONDS` (600 by
default). The `PoWRequired` has the same time in `expires_at`, and the time when the
node made the challenge in `issued_at`, both by the clock of the node. A node that acts
as a client counts `expires_at - issued_at` from the moment it gets the message, with its
own clock, so the two clocks do not need to agree. It stops the work at that time, then
asks once for a new challenge with the same seed; if that one is late too, the request
fails. A node that sends no `issued_at` (zero) is compared by `expires_at` with the
local clock.

### The `client_id` carries a tag

The seed is not the identity of the client. The node creates the client under
`client_id = seed + tag`, 64 hex characters, where
`tag = HMAC-SHA256(key, "client-id" || seed)[:16]`. The key is a personalised
Blake2b of `identity.MNEMONIC` (personalisation `celaut-client-id`), so it is
independent of the PoW key and it survives a restart. The caller must use the returned
`client_id` from then on, in every other RPC. A seed that is used twice gives the same
`client_id`, so the second request is refused. A peer treats a `client_id` of another
node as opaque. The `Client` message has both fields: `client_seed` only in
`GenerateClient`, `client_id` in everything else.

Every gated RPC (`require_caller`) checks in this order: the tag (CPU only), the
rate-limit window, then the database. An id that this node did not issue does no
database read in the client check and takes no slot in the window, so a flood of random
ids cannot evict the state of real clients. The tag does not say that the client still
exists: `client_exists` stays as the last step. A change of the mnemonic invalidates
every id.

**Migration.** A node does not accept a legacy id (32 hex characters, no tag), and
`GenerateClient` without a `client_seed` is refused. The owner of an old client cannot
compute a tag. The old client must call `GenerateClient` again; its old balance is not
carried over. The old `dev-` clients are not reused: the node creates new tagged ones.
The lookup of local instances in `require_caller` still runs first for every caller and
is not covered by the tag. It is a follow-up.

## Transport security

Every hop between nodes is TLS. A node's certificate is self-signed and carries the
node's identity public key — its `peer_id` — in an X.509 extension, signed with the
identity key over the certificate's own public key. There is no CA, no PKI and no
system trust store: a caller reads the certificate first, checks that signature, and
then pins that exact certificate for the channel. So dialling a bare `ip:port` either
reaches the node whose `peer_id` you meant, or fails. Only an authenticated address is
announced to peers, and a peer channel has no plaintext fallback.

Two hops are deliberately outside it, and neither is a hop between nodes:

* **The node ↔ service hop.** A service reaches its node over a hop that never leaves
  the host, and it is handed that address as data, so there is nothing for it to guess.
  Requiring TLS there would mean shipping certificate pinning into every service SDK
  for a local hop.
* **A caller that declines TLS.** TLS is what a node *offers*; whether it also answers
  an unauthenticated address is that node's own policy and that caller's own risk. Such
  an address is not announced to peers — serving the same interface unauthenticated on
  every interface would give away exactly what the authenticated one protects.

Also outside TLS: the node→service leg of a tunnel, where TLS terminates at the node
(see [`TUNNELING.md`](TUNNELING.md)), and the raw TCP proxy of the delegation path,
which is not gRPC.

### What `["tls", "grpc"]` names

A tag on its own says almost nothing: two nodes can both write `tls` and disagree on the
extension OID, on what the signature covers, or on which RPCs exist — and neither could
tell from the announcement. celaut has no conventions to fall back on, so an address that
announces this stack declares what it means by it, in the three fields every replaceable
component in celaut carries:

| Field | Carries | Compared? |
|---|---|---|
| `tags` | The plain protocol name — `tls`, `grpc`. Not versioned: a variant is the same protocol with different parameters, and those go below. | Only when neither side declares `formal` |
| `formal` | The parameters, as canonical `key=value` lines sorted by key. | **Yes — decides** |
| `prose` | The same thing written out, with the detail an implementer needs. | **No** |

So the announcement for `tls` carries, among others:

```
host_key_oid=2.25.276125094420857322236898758448456352855
host_key_signed=CELAUT<subject_public_key_info_der_hex>
host_key_extension=ascii:<identity_public_key_hex>:<signature_hex>
verification=read-certificate,verify-extension,pin-exact-certificate
```

and `grpc` carries the service and **every RPC the gateway answers**, read from the
compiled descriptor rather than typed out — so adding or removing one changes what a
node announces without anyone remembering to.

That makes the claim checkable, by the same component-stack comparison a signature
scheme gets (see [The signature scheme is declared, not
assumed](#the-signature-scheme-is-declared-not-assumed)): a peer differing in the OID,
in the signed payload or by a single RPC is seen as speaking something else, while one
that only worded its prose differently is not.

**Prose is deliberately not compared.** Deciding that two differently-worded
descriptions mean the same protocol is a judgement, and the service that could make it
has the shape `(a, b) -> bool` over two texts — an LLM's job, not a node's. Prose travels
so the descriptor can be *read*, not diffed. It is dropped from an announcement published
to a ledger register, where every byte pays storage rent forever; nothing is lost from a
verification, because what a comparison reads is `formal` and the tags.

A full announcement runs to roughly 5 KB per advertised address, so it is **signed once
per change rather than once per caller**: the announcement RPC serves a cached,
byte-identical answer until the content actually changes. Nothing is given up for it —
the signature is over a public object, and `ts` guards only against a downgrade to a
stale address, so nothing about the caller was ever in what was signed. A repeated `ts`
also lets the *receiver* skip a full refresh, including the on-chain revalidation of the
proofs the announcement carries.

The OID itself is `uuid.uuid5(uuid.NAMESPACE_OID, "CELAUT")` written under the ITU-T
X.667 arc `2.25`, which anyone may derive from a UUID with nothing to register. The seed
is the project name and nothing more, so the number can be recomputed in one line and
audited — it is a name seed, never a resource, and only the number ever travels.

## Node identity

A node's **id is its identity public key**; there is no other name for it. Every
announcement (`Peer`) carries that key, a signature over everything the peer
advertises, and the cryptography those two are in. A peer that carries no key, or
whose signature does not verify, is refused outright — there is nothing else to
register it under. The key is derived from a seed its operator holds, so an identity
cannot change underneath the peers that recorded it, and a node with no identity
keypair can neither serve nor dial.

### The signature scheme of the identity

The identity is in **one** signature scheme, `ed25519` or `ml-dsa-87` (FIPS 204, level 5,
safe against a quantum computer). There is no hybrid: a second key is a second identity
(REASON 6.8). The operator selects the scheme with `identity.SCHEME`, and the schemes that
the node verifies with `identity.ACCEPT_SCHEMES` and `identity.MIN_SCHEME`
([CONFIG](CONFIG.md#identity--the-nodes-name)). The `peer_id` is the full public key in each
scheme, so a reader needs no lookup to verify a signature: the size of the key says the
scheme (32 bytes for `ed25519`, 2592 for `ml-dsa-87`), and `Signed.Body.scheme` names it in
the message. A node that does not know or does not accept the scheme of a message reads it as
not signed. The table of the schemes is `src/identity/schemes.py`. To show a peer, a node
uses the short form of the key: its first 12 hexadecimal characters. It is not an
identifier.

### The identity is on no ledger

The obvious shortcut is to let a ledger key *be* the identity — sign with the node's
wallet, and let a reputation proof's R7 owner be literally the `peer_id`. It makes the
check a byte comparison. It is deliberately not done, and the reason is in the
contract. R7 is the reputation contract's spending clause:

```ergoscript
INPUTS.exists { b.propositionBytes == SELF.R7[Coll[Byte]].get }
```

So R7 holds an Ergo proposition and can hold nothing else, ever. An identity read out of
it is fixed as an Ergo key by construction, for every celaut node — which privileges one
ledger's reputation system over any other, and makes Ergo a dependency of the
peer-to-peer layer, down to a node with no wallet being unable to serve or dial at all.

Nothing links the two (REASON 6.8). On a ledger, the owner of a reputation proof is a key
of that ledger, and a reader weighs each proof by what the ledger shows: the ERG locked
behind it, its age, and the opinions about it. The off-chain `ReputationProof` of a node is
signed with its identity key, in a `Signed`, and it holds no pointer to a proof on a ledger.
So the name of a node outlives its wallets: adding, dropping or rotating one leaves its
peers, deposits and reputation intact, and no ledger is privileged.

Note what R5 does: it names the *subject* of an opinion, is plain `Coll[Byte]`, and so
carries the identity key of the node being talked about, whatever cryptography that
identity is in. R5 and R7 are not the same kind of thing, and only R7 is constrained by
what the contract has to be able to spend.

### The signature scheme is declared, not assumed

`Peer.signature_scheme` is an open, unordered stack of components
(`Peer.SignatureScheme.components`) — one per building block (curve, signature
algorithm, challenge hash, ledger convention, ...) — rather than four fixed named
fields, so a future scheme with a different shape (hash-based, threshold, no curve at
all) needs no proto migration to be expressed, only a different-length stack. Each
component is a `tags` / `prose` / `formal` descriptor, the same shape a ledger
(`Contract.Ledger`), an address's transport (`Peer.Uri.Protocol`) or a container
architecture is declared with. Nothing derives an id from it, here or anywhere else in
celaut: a hash algorithm can name itself as `H("")` because hashing is keyless and
unary, but verification takes a key, a message and a signature and has no such
canonical output. **The descriptor is the name**, and whether two of them mean the same
cryptography is a comparison — the one place an equivalence service of the shape
`(scheme_a, scheme_b) -> bool` would be asked instead.

How a node compares two schemes on its own, until such a service is asked, is a
one-to-one pairing between their components — every component on each side paired with
exactly one on the other, order carrying no meaning — where each pair is decided by:

* **`formal`, when both sides of the pair carry one.** Stating the parameters is the
  strictest identity a component has, and two components stating different ones name
  different things however their tags read. An `ed25519` component can state them
  (`key=value` lines, sorted, UTF-8); a ledger convention's `formal` may stay empty
  because there is nothing determinate to state.
* **One shared tag, otherwise.** The tags of a component are alternative names for the
  single thing it names, so agreeing on any one of them is agreeing on the thing:
  `["tls", "tls1.3"]` and `["tls1.3", "tls-1.3"]` are one protocol under two
  vocabularies, and demanding the whole set match would refuse a peer for spelling it
  differently. Where a shared tag is too weak a conclusion — `["ed25519",
  "ed25519ph"]` names the pre-hashed variant of RFC 8032 beside the pure one, and its
  signatures do not verify under the pure procedure — `formal` is how a component says
  precisely what it is, and then it decides.
* **A `formal` on one side alone does not decide.** Stating the parameters says more
  than staying quiet about them; it does not contradict a peer that stayed quiet, so
  the tags still answer. Otherwise pinning a component down would cut a node off
  from everyone naming the same thing without pinning it.
* **Nothing at all, never.** A component must carry `tags`, `formal` or both. One
  holding only `prose` — or nothing — is not a building block a node can reason
  about, so the scheme is refused rather than half-compared. For the same reason a
  component carrying only `formal` shares nothing with one carrying only tags.
* **`prose`, never.** It is human text with no agreed wording, and making it decisive
  would refuse a peer for rewording a sentence. What it is for is being read: it says
  in words what `formal` states as parameters, complete enough to implement the
  verification from.

Matching on one shared tag makes the relation **non-transitive**: `[a,b]` matches
`[b,c]` matches `[c,d]`, and the ends do not match. It identifies components; it does
not partition them into classes, and nothing may group by it.

The search for that pairing is factorial in the number of components, which is a number
the *peer* chooses, so an implementation caps it: a longer scheme is refused rather than
computed. Comparing against a single-component scheme of one's own is bounded by the
cardinality check regardless; the cap is what keeps that true if two peers' schemes are
ever compared to each other.

Across the whole scheme, though, the pairing must be total: a peer declaring
`["secp256k1"]` and `["bip340"]` as two components shares the curve component with a
node declaring `["secp256k1"]`, `["schnorr"]`, `["blake2b256"]` and `["ergo"]`, and still
produces signatures that node cannot read — same cardinality or not, a partial match is
not a shared scheme.

An empty descriptor (no components at all) means the sender's default, so an
announcement predating the field still verifies. A node declaring a scheme its reader
does not implement is refused unread, rather than reported as a bad signature.

### One identity, many ways to pay

What is singular and what is plural is deliberate, and the two do not conflict:

| Field | Count | Why |
|---|---|---|
| `Signed.Body.signer`, `Signed.Body.scheme` | one | The key is what **names** the node, so a second one at the same level is a second identity: reputation, deposits and payment attribution all split in two. Cross-signing two *names* does not heal the split — whoever needs the link speaks only one of the schemes, so they can verify only half of the proof. |
| `payment_contracts` | many | What a node accepts is a **menu the payer picks one item from**, so a longer one costs nothing. Being named by a key of its own while accepting several ledgers is the expected shape. See [Balances and prices](#balances-and-prices). |

The distinction that runs through the table is **root versus role**. A key in a
different role, signed by the identity, is not a competing name: that is what the
transport certificate's own key is (see
[Transport security](#transport-security)). One root, several keys under it. What must
stay singular is the root.

A scheme that genuinely needs two keypairs — a classical/post-quantum hybrid — is *one*
scheme, whose key and signature encodings carry both, and not two schemes on one peer.

Only *signing* is singular, though. What a node can **verify** is a local capability:
the way to reach a peer that signs differently is to plug a verifier for that scheme
into the reader, never to ask the peer to carry more keys. So a node that changes its
scheme becomes a new peer to everyone who cannot read the new one, with the reputation
of one.

## Service composition (dependencies)

Services can depend on other services, and a dependency is named the way everything
else is: by content hash. So a service addresses its dependencies by service id
regardless of which node ends up running them, and resolving an id to a reachable
address is the node's job — the fourth of its responsibilities. What the dependent
service is given is an address and a token, exactly as any caller would be.

## Core services

Celaut services a node treats as part of its own workflow, referenced by service id
rather than built in. The well-known roles are `packer` (builds services in a sealed,
isolated environment), `source-application` (resolves a service id to its downloadable
sources), and `low-demand-fallback` (an opportunistic service run only when the node is
idle). A node's own machinery being celaut services means it is replaceable, and
replaceable by id.

The `source-application` also lets a node get a service that no peer has. `nodo execute`
asks the peers first and then the sources that the `source-application` lists for the id.
With `service_sources.AUTO_ACQUIRE` on (the default, if the node has a `source-application`), a
service that starts a dependency by hash gets the same fallback, if the node knows the caller:
the node downloads it from a listed URL within the limits of `service_sources`, only from
public hosts, on a thread of its own, and keeps it only if it hashes to the id that was asked
for (see
[CONFIG.md](CONFIG.md#service_sources--a-service-that-nobody-holds-from-its-published-sources)).

## Reputation proof

An on-chain record (in the ledger implemented here, a token held in "reputation boxes")
through which a node publishes **its own opinions about other nodes**. Each box is one
opinion: register R5 names the node it is about — by that node's **identity public
key**, the same key that is its `peer_id` — and the token amount in the box is the
weight behind it.

Read the direction carefully: a proof belongs to its *author*. The `ReputationProof` of a
peer is what that peer thinks of others, never a rating of the peer itself. The `Peer` does not carry them, and a
single identity key may hold several proofs at once. What a node thinks of
a peer is separate and local: a score plus the events that explain it, keyed by the
peer's public key.

It lets peers assign each other trust in a decentralized, transparent way. Nodes
generate and submit these proofs; publishing celaut node/service entities uses the same
reputation-box machinery. Model: [`ERGO.md`](ERGO.md).

What a node publishes about another node is an opinion, so it is only as strong as
what backs it. An [execution receipt](EXECUTION_RECEIPTS.md) is what a client can back
one with: a statement the accused node signed itself, about one execution it ran.

## Coverage / Benchmark / Result / Objective

The four on-chain entity types in the **Celaut Registry**
([celaut-project/registry](https://github.com/celaut-project/registry)):

- **Objective** — a *problem* marker (e.g. "Optimal XAU/BTC Performance").
- **Coverage** — a service that addresses (covers) an Objective.
- **Benchmark** — a deterministic spec for how to measure an Objective.
- **Result** — a comparative measurement submitted against a Benchmark.

Agents "search for problems, not servers": pick an Objective, then read its Coverages,
Benchmarks and Results to choose a service. These are read via the Celaut Registry
MCP server; see the bridge skill in [`skill/SKILL.md`](skill/SKILL.md).
