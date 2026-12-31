# `Service.Network` — Logical Communication Domain

A `Network` defines **which peers a service wants to connect to** and **which protocols those peers must expose**.

## Message Specification

```proto
message Network {
    // The kind of domain (a Descriptor) and the value with its parameters
    Policy domain = 1;

    // Protocols that peers in this network must speak: the roots of a tree of layers
    repeated Layer protocol = 2;

    // Settings of the network
    repeated Policy policies = 3;
}
```

---

## What a `formal` says: identity keys and selection keys

A `formal` carries two kinds of key. The distinction is a **convention, not a schema
change** — nothing in `celaut.proto` marks a key as one or the other, and no reader
enforces the split. It is a way of deciding, per key, *who gets to write the value*.

| | **Identity keys** | **Selection keys** |
|---|---|---|
| Answer | *What is this protocol?* | *Which concrete instance of it?* |
| Written by | The packer, from the tag `pow:<chain>` that the service author writes once in `service.json` | Whoever instantiates the service |
| Example | `pow.rules` (the id of the concept with the rules of the chain), `pow.first_block` (the id of its first block) | `pow.block_id`, `pow.min_cumulative_difficulty`, `pow.min_height` |
| Changes between instantiations | Never | Routinely — mainnet vs. testnet vs. a local chain |

The motivating mistake (issue
[#385](https://github.com/celaut-project/nodo/issues/385)) was writing selection keys
as if they were identity keys. `celaut-basics/ergo-node` hardcoded a concrete
`pow.block_id` and `pow.min_cumulative_difficulty` in its own spec — values that say
nothing about what Ergo *is*, and everything about which Ergo chain state the author
happened to be looking at. Two things follow from getting this wrong, and they pull
in opposite directions: pin the values and the service is frozen to one chain state
forever; leave them out and the node resolves `pow:ergo` against any peer that calls
itself Ergo, including a low-difficulty parallel chain that is not the mainnet the
instantiator obviously meant.

`${VAR}` is the third option: say *that* a key is a selection key, without saying
what its value is.

---

## `${VAR}` templates in `formal`

A selection key may carry the placeholder `${VAR_NAME}` in place of a value:

```json
"formal": {
    "pow.block_id": "${ERGO_BLOCK_ID}",
    "pow.min_cumulative_difficulty": "${ERGO_MIN_CUMULATIVE_DIFFICULTY}"
}
```

The value is filled in at **launch** from the launcher-provided
`Configuration.environment_variables` — the same set most of a service's own Linux
environment is built from (see `envs` in [`PACKING.md`](PACKING.md)), so an
instantiator sets one variable and the guest, the node's resolver and (when the
name and value pass `src/utils/guest_env.py`'s validation) the entrypoint's own
process all see it.

* **Implementation:** `src/manager/network_templates.py` — one regex, one module,
  shared by the launch path, the packer and the gateway. Three copies of a grammar
  are three chances for them to disagree.

### Grammar

| Rule | |
|---|---|
| Syntax | `${NAME}` where NAME is `[A-Za-z_][A-Za-z0-9_]*` — the C identifier shape every environment variable already has. |
| Whole values only | **A value is either entirely a placeholder or contains none.** `"${MIN_DIFF}"` is a template; `"abc${X}"` is **refused at pack time**. |
| Surrounding whitespace | Ignored: `" ${X} "` is a placeholder. |
| Repetition | One variable may answer several keys. |
| `pow.rules`, `pow.first_block` | **Never templatable.** They are the identity keys: they say which chain it is. The operator's `service_networks` policy vetted that chain, and a chain chosen after that policy ran is a chain nobody vetted. |

**Why partial substitution is refused.** Not aesthetics. A `formal` value is compared
byte for byte by `match_networks`, and the `ResolveNetwork` subset check has to
classify each key as *fixed by the author* or *left to the instantiator*. A
half-fixed value is neither, and "may the caller change the `abc` part?" has no
defensible answer. Concatenation is also the classic shape of an injection, and this
field's structure — newline-separated pairs — is exactly the kind forgeable by
gluing. A value whose answer contains a newline is rejected for the same reason: an
instantiator answering `MIN_DIFF` with `0\npow.block_id=deadbeef` would otherwise be
*adding a key* to somebody else's declaration, and the firewall would open whatever
that key resolved to.

### Per-network resolution policy: eager or deferred

Decided **per network**, by whether its `formal` carries a template at all. There is
deliberately no global on/off switch and no config knob: most declared networks have
enough information to resolve eagerly, and there is no reason to make those pay the
cost of deferral.

| Case | What the node does |
|---|---|
| No `${VAR}` anywhere in the `formal` | **Eager.** Resolved at launch exactly as before this existed — the bytes are not even re-encoded. |
| Every `${VAR}` answered by `config.environment_variables` | **Eager.** Substituted, then resolved normally, and the result is written into `__config__`. The common case, and it needs no gateway client in the guest. |
| Any `${VAR}` unanswered | **Deferred.** That network alone is skipped: `resolve_network()` is not called for it and it is **omitted** from the `NetworkResolution` list. Other declared networks are unaffected. Not an error, and logged once naming the missing variables. |

**A missing variable never aborts a launch.** The only condition under which a
declared network can refuse a launch is an operator `service_networks` policy
violation — and that is judged on the **declared**, pre-substitution network, before
any of this runs. Judging it after would let a service evade a blacklist by leaving a
variable unset: the network would have been dropped before the policy ever saw it.

**What a deferred network means for the guest.** It boots with a `__config__` short
the entry it declared, and with no firewall rule toward those peers — default-deny,
which is the correct posture toward a domain nobody has decided on yet. It is the
same position a declared network in which no peer qualified is already in;
`configure_guest_firewall_policy` walks the resolutions it is given, so fewer entries
is a shape the launch path already handles. The guest resolves it later over
`Gateway.ResolveNetwork`, by which time it may know what it wants.

**Deferred resolution is opt-in by construction.** A service author who wants to
guarantee the instantiator gets to pin the chain must declare **at least one
templated key**. A `formal` with no template at all is resolved eagerly against
whatever superset of matching peers the node can find — which may be broader than
any given instantiator wanted. That is the pre-existing behaviour, kept, because
changing it would force every service declaring any network to embed a gateway client
just to start.

* **Implementation:** `build_network_resolution()` in
  `src/virtualizers/microvm/rootfs.py`
* **Tests:** `tests/test_network_templates.py`,
  `tests/test_network_resolution_templates.py`

---

## Partitioning by instance: a `${VAR}` selection key

A network may contain multiple instances of the same service, but a client
typically needs only those that share a particular property.

**Example:** many PostgreSQL instances may exist, but a client only needs those
belonging to its own cluster. A selection key such as `cluster=${PG_CLUSTER}` in
the network's `formal` (see "`${VAR}` templates in `formal`" above) partitions
the same way: the instantiator fills `PG_CLUSTER` in, `request_fits_declaration`
and `same_domain`/`match_networks` require an exact match on it, and only
peers declaring the same value are treated as the same domain. This replaced a
dedicated `Network.environment_variable` filter, which never had a path from
`service.json` and was bypassed for remote peers; `formal` + `${VAR}` is the one
mechanism, packer-validated and enforced end to end.

---

## Network shares

A network is also the scope of a **network share** (#268): a directory that
instances with no common parent share when they declare the same network
(`network=<position>`, the position of the network in `Service.network`). Two shares
are the same only if the formals of the domains are equal by structure, and the values
of the domains after `${VAR}` substitution, the names, and the `env` variables with
their values have the same bytes. The position and the tags do not count, so a
selection key such as `cluster=${PG_CLUSTER}` partitions shares the same way it
partitions peers. The node runs a member on the node that already holds the share,
which it finds with `Gateway.LocateShare`: the request holds the share, not an id of
it. See
[SHARED_FILESYSTEMS.md](SHARED_FILESYSTEMS.md#network-shares--no-common-parent).

---

## Network Instance Indexing

A node indexes an instance as a member of a network only if **both** of the following conditions are satisfied:

| Condition                                            | Meaning                                                                                                                              |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| **1. Declares the network in `Service.Network`**     | The service *wants* to connect to peers in that network.                                                                             |
| **2. Exposes the `protocol` of the network in `Service.Api`** | The service *can* be consumed by others: the tree of layers of the network is a subset of the tree of one of its slots. If not, it is treated as a consumer-only participant. |

* **Implementation:** `local_network_instances()` in `src/manager/networks.py`
* **Consumer:** `resolve_network()`, for every non-`pow:` domain, at launch and over
  `Gateway.ResolveNetwork`

The members found this way are offered as `peer_instances` in the
`NetworkResolution` **alongside** whatever the operator's `default_instances` or the
DNS lookup of a host name produced: a guest declaring `postgres` reaches both the
`postgres` this node runs and the one written in `config.yaml`. Condition 1 is
judged by `network_domain.same_domain`: the formals of the two kinds are equal by
structure, and the two values have the same bytes. Condition 2 is judged by
`transport_stack.layer_subset`: the layers of the network are a subset of the layers of
the slot, each one compared by its formal. A tag never decides. A network that states no
`protocol` is satisfied by any slot. For a peer that no service declares (an operator
seed, a host name, an address that another node gave), such a network gives a `tcp` slot:
the firewall opens TCP on the addresses and ports of the peer, and no UDP.

A `${VAR}` in the instance's declared `formal` is filled from the environment the instance
was launched with before condition 1 is judged (#621): a service launched with
`PG_CLUSTER=abc` that declares `cluster=${PG_CLUSTER}` is a member of the domain
`cluster=abc`, which is the domain a request carries once it is completed. A variable
the instance was not launched with leaves the declaration unfilled, and it matches no
completed request.

What is offered per member is only the slot(s) that satisfied condition 2, with
their published addresses -- the consumer writes a firewall rule per address it is
handed, and an unrelated admin port on the same instance is not opened for it. A
member with no published address (the launcher recorded none; the caller was
expected to tunnel) is not offered. Over `Gateway.ResolveNetwork` the calling
instance is never offered itself.

`pow:` domains do not take members this way: there, membership is verified chain
state, and a local instance that wants to be found enters through the same
candidate list as every other endpoint.

---

### Members offered by peers (non-`pow:` domains)

With `ask_peers` (launch, and `Gateway.ResolveNetwork` completing a `${VAR}` only for the *calling* node's own question), known peers are asked over `Gateway.ResolveNetwork` and their answers are pooled after local members and operator seeds, de-duplicated by `(ip, port)`. The RPC itself never relays. A peer's address is offered to a guest only if it is a public IP literal (no DNS names, loopback, link-local, or this node's guest subnet; private ranges only with `service_networks.ALLOW_PRIVATE_PEER_ADDRESSES`) **and** accepts a TCP connection, so a lying peer costs a failed connect, not a firewall rule. Operators bound it with `service_networks.ASK_PEERS` (default 4, `0` = off). A hidden node never asks. The `formal` sent is the filled one, so different `db.cluster` values stay in different domains. Implementation: `networks._peer_members`.

## What declaring a network means: the trust model

Declaring a `Network` is declaring that the data the service sends **through that
network is exposed to every member of it**. The guarantee nodo gives is about
*reach*, not about what happens afterwards:

* **Given:** the instance can open connections to the addresses its declared
  networks resolved to, and to nothing else (`block_all` plus one allow per
  address, see [`FIREWALL.md`](FIREWALL.md)).
* **Not given:** anything about what a member does with what it receives. Nodo
  does not follow data past the first hop.

Membership is self-declared. An instance is a member of a network when its service
declares it and exposes a slot speaking the network's `protocol`
(`networks.local_network_instances`). Nothing checks what else that member declares,
so a member may also hold `*` (open egress) or other networks, and may pass on
whatever it receives. A service that declares only one network is not thereby
guaranteed that its data stays inside it.

How to narrow who is "the network", from weakest to strongest:

| Mechanism | What it gives |
|---|---|
| A `${VAR}` selection key in `formal` (e.g. `db.cluster`) | Partitions the domain: only instances declaring the same filled `formal` are members. It limits the audience to whoever shares the value; it does not prove who they are. |
| A narrow `protocol` | The members are the ones speaking that protocol. If the protocol only carries a fixed structure, the service can only *send* that structure, so nothing else leaves **by that path**. Nodo does not inspect traffic to enforce it: it is the guest speaking the protocol that keeps to it, and a member may still re-expose what it was legitimately sent. |
| Operator `service_networks` whitelist | Refuses services whose tags are not all vetted, which also keeps a `*` service off the node. Both lists empty (the default) restricts nothing. |
| TLS or other authentication in the guest | Identity of the other end. Left to the guest by design. |

So: **treat the members of a network as trusted with the data you send into it.** If
that is not acceptable, narrow the network (a selection key, a stricter protocol)
rather than expecting the declaration to confine downstream use.

---

## Authorization: the Ancestor Chain

Declaring a `Network` is a request, not a grant. An instance launched by another
local instance may only use the networks that **every** generation above it also
declares: the requested set is intersected with the direct
father's spec (`match_networks`: equal formals, and each line of the value of the father), then with its father's, up to the topmost local ancestor.

One declaration of the ancestor has to grant the domain and the `protocol`. Each layer that
the ancestor asks for is in the `protocol` of the descendant (`layer_subset`). The
descendant can ask for more layers, which selects fewer peers. A `*` ancestor grants each
`protocol`.

**A variable with a value is fixed.** Only the value counts: a filled `${VAR}` is the
same network as that literal, whatever the name of the variable. This limits the instance
that was launched and each of its descendants:

| Who | What it has to give at the key of the `${VAR}` |
|---|---|
| A `ResolveNetwork` request of the instance, or of a descendant | The value of the launch. |
| The declaration of a descendant | The value of the launch: as a literal, or with a variable of any name that its start gives that value. |

The node refuses a request or a start that does not do this: another value, an open key,
or no key. A declaration with no `${VAR}` at that key limits no value there: to choose the
value freely, a service declares the network without the key, and it and its descendants
can then give each value. If several declarations grant the network, one of them is
sufficient.

**A `${VAR}` that the launch did not fill stays free** for the instance and its
descendants. A request can give it a value. A descendant declares the key with a literal,
or with a variable, filled or not. With a literal or a filled variable, the descendant is
then fixed to that value.

**A network variable is public.** A `${VAR}` of a network identifies the network, for
example a public key or the identifier of a database. A network specification and its
variables can be shared: the node records them in clear and sends them to peers. **A
network variable must never carry a password.** A password goes inside the protocol of the
network, after the connection.

* **Implementation:** `filter_networks_with_ancestors()` in `src/manager/networks.py`
* **Consumers:** the virtualizer while building `ConfigurationFile.NetworkResolution`,
  `ResolveNetwork` of a local instance, and the network shares. One function, so that
  they cannot give different answers.

**The launch and `ResolveNetwork` give an instance at most what each ancestor in its record
declares, or a part of it.** For them, an ancestor grants a network if it grants the
declared form, or the form that the instance gets (a filled `${VAR}`, or the request).
An ancestor with all the addresses (`*`) grants each network.

### The start of a child

A local instance cannot start a child whose service declares a network that the ancestors
do not grant. The node refuses the `StartService` with the name of the network, before any
charge, build or delegation (`refuse_wider_child()`). It does not remove the network.

This check reads each network of the child with the `${VAR}` that its start gives
filled: a filled value is the same network as that literal. Thus an ancestor with
`cluster=a` covers a child with `cluster=${C}` that starts with `C=a`. A key or a `port`
that stays open is not covered by a fixed one: the ancestor has to leave that key open, or
not have it. A host name with no `port` fixes the ports 80 and 443. The values of the
`${VAR}` of an ancestor are in
[the ancestor chain](#authorization-the-ancestor-chain).

The node of the parent holds this rule. It identifies the parent by the address of the
call: a `client_id` in the request does not remove the check. Thus a peer that runs the
child needs no knowledge of the parent. A request of a caller that is not a local instance
is not checked. A request with a `client_id` from the address of a `nodo ggconf` sandbox
is a request of a client of this host.

The node records a child that was started with a `client_id` under that client, not under
the parent. The same is true on a peer that runs the child. The later requests of such a
child are limited by its own declaration only.

The check compares the domains, the `protocol` and the values of the `${VAR}` that the
start gives. The declaration or the record of the child holds these values, so its own
requests are limited also on a peer, which does not know the parent.

A client at the top of the chain has no specification and limits nothing. An ancestor
that is stopped, or whose specification cannot be read, grants nothing. A hibernated
ancestor limits as a running one.

The rule is "only the direct father authorizes" applied by induction: a father can
only pass on the domain its own father passed to it, so "father yes, grandfather
no" is not a reachable state. The walk re-derives that grant at launch time from
each ancestor's *spec* — what it asked for — because the node does not persist
what each instance was effectively granted.

Because the grant is re-derived rather than stored, it depends on the ancestors'
specs being readable from the local registry. When one is not — missing, or not
loadable at that moment — nothing is granted and the launch is aborted; a spec
this node cannot read is never read as a spec that declared no restrictions. A
launch that requests no network needs no ancestor spec at all.

---

## Operator Policy: `service_networks`

The ancestor chain answers "did the instances above this one ask for the same
domain?". It never answers "does the person running this node want it reached at
all". That is a separate control, in `config.yaml`:

```yaml
service_networks:
  blacklist:
    - "*google.com"
  whitelist:
    - "dns:*"
    - "pow:bitcoin"
```

* **Implementation:** `src/utils/network_policy.py`
* **Consumers:** `launch_service()`, `GetServiceEstimatedCostIterable`,
  `rootfs.build_network_resolution()`

Both lists empty — the shipped default — restricts nothing.

### Rules

| Rule | Meaning |
|---|---|
| Blacklist first | It is evaluated over every tag before the whitelist is, so a tag on both lists is rejected and reported as blacklisted. |
| Glob, case-insensitive | `fnmatch` over the tag, lowercased on both sides. Glob over the *tag* and nothing else: `google.com` does not match `www.google.com` — write `*google.com`. |
| Every tag must pass | A non-empty whitelist has to cover each tag of each declared network. The packer writes one network for each tag of an entry of `service.json`, and each one is a destination of its own. A network that the whitelist does not cover refuses the service. |
| No network, no question | A service that declares none is always accepted; it asked for no domain. Same for a network with no tags, and for an empty tag: they name nothing, the resolver ignores them and the firewall opens nothing for them. |
| `blacklist: ["*"]` | Refuses every service that declares any tagged network — "nothing beyond this node". |

The block is `service_networks`, not `networks`: `network:` is this node's own
ports and addresses, and a typo between two names one letter apart would leave the
node with no policy while looking configured. A `networks:` block carrying
`blacklist`/`whitelist` keys is therefore reported as a config error rather than
ignored.

### Where it is enforced

| Point | Judges | Why there |
|---|---|---|
| `launch_service()`, before the balancer | What the service **declares** | Before the balancer, so it covers delegation: a node that refuses to reach a domain itself and then pays a peer to reach it has outsourced a policy, not applied one. Before the `force_execution` bypass too, which overrides peer *selection* and not what this node will have reached on its behalf. |
| `GetServiceEstimatedCostIterable` | What the service **declares** | A price is an offer. Quoting a service this node would refuse only gets the asking peer's balancer to select it and fail at launch. |
| `rootfs.build_network_resolution()` | What **survived** the ancestor chain, as **declared** | Defence in depth, on the narrower set that is actually about to be opened. It aborts the launch rather than dropping the network: reaching it means an earlier check did not run, and a guest silently started without the egress it asked for is exactly the unexplained rejection this policy replaces. Judged *before* `${VAR}` substitution, so whether a launch is refused never depends on which variables happened to be set. |

The declaration is what the first two judge, and it is what the client can see and
change; the launch is refused even when the ancestor chain would have dropped the
offending network anyway.

`nodo serve` reads the policy once at start and logs it, restrictions or none — a
control nobody can see in the log is one nobody can tell is in force. A policy the
node cannot parse stops it there, rather than failing every launch later; a list
this node failed to read is never read as a list that allowed everything.

### What the client is told

```
Network policy: this node refuses to run a service for service <hash> that reaches 'maps.google.com'.
  declared networks:
    #1: maps.google.com, dns:google
    #2: pow:bitcoin
  rejected tag:      maps.google.com (network #1)
  rule:              service_networks.blacklist
  pattern:           *google.com
```

A whitelist miss replaces the `pattern:` line with `matched none of:` and the
whitelist. Either way the report names every declared network and not just the
offending one, because the client sent a set and a verdict on one tag of it says
nothing about the rest.

### Scope

Every service, including the core services the node starts for itself (packer,
source-application, low-demand-fallback). Their egress is egress from this node
too, and exempting them would make `blacklist: ["*"]` a claim the node does not
keep. An operator who needs one of them whitelists what it needs.

This is a policy on what a service may **ask** to reach, not a guarantee about
what it can reach. The firewall is what confines a running guest
([`FIREWALL.md`](FIREWALL.md)); this decides whether the guest starts at all.

---

## Use Cases

### 1. Hostname tags

> "Give me access to `www.google.com`."

A tag that is lowercase and contains a `.` is resolved **on the node** to its IPv4
addresses (`resolve_domain`) and the guest is granted those addresses, one `Uri`
per address and port.

**A declaration does not choose a peer's port.** Every other peer this module
resolves is an instance running on some node, and *that* node assigned the port when
it published it — local members are offered on the ports their launcher recorded, the
operator's seeds on the ports the operator wrote down, a `pow:` peer on the P2P port
somebody observed it on. Which is why an `Instance.Uri` carries a port and a
`Service.Network` does not.

A hostname is the one exception, because there is no instance and no node that
published one — only a name this node looks up, so the port has nowhere else to come
from. What the entry may state is the **standard** port the service answering to that
name is expected to be on, written `port=<n>` in the entry's `formal` (#389), the same
`key=value` body every other parameter of an entry goes in — `${VAR}` selection keys
(#385) included, since the formal is substituted before the resolution runs.

Nothing is read out of the `protocol` of a network, and nothing out of a tag. The tree says
which protocols the peers speak; it is not where a port lives, and a tag is a
protocol's plain name and never a number — `https` does not mean 443 here, for the
reason `identity/transport_stack.py` gives: *"celaut has no conventions to fall back
on, the proto is where a thing is defined"*.

**An entry with no `port` means 80 and 443.** A request, a descendant or a peer cannot
give the host another port. A seed of the operator and a local instance that is a member
of the network keep their own ports.

- A `ResolveNetwork` request cannot add another port. `port=80` or `port=443` is
  narrower, and it is accepted.
- A descendant gets only 80 or 443 under an ancestor with no `port`: with a literal
  `port`, with a `${VAR}` that is filled at its launch, or with the port of its request.
- A `port=${VAR}` that the author left open stays open. The author said that the port is
  chosen later, so a service that declares it can get any port (if its own ancestors
  grant it).

A `port` that cannot be honoured is refused at pack time, and a node reading one from an
older pack grants **nothing** for that tag rather than falling back to 80 and 443:
that fallback would open two ports nobody asked for on the strength of a declaration
the node could not read — the same hole a `pow:` guest's grant is narrowed to avoid,
by not opening a peer's REST slot alongside its P2P one unless the guest's own
declaration explicitly asked for it.

**What is granted is addresses, not name resolution.** nodo serves no DNS and
opens no port 53 toward anything (see the note in
`src/virtualizers/microvm/network.py`); the guest's default-deny covers UDP as
well as TCP. So:

| Program inside the guest | Works with a hostname tag? |
|---|---|
| Reads `network_resolution` from `__config__` and connects to the addresses (the way `ergo-node` consumes its peers) | **Yes** — this is what the tag is for. |
| Takes a URL and calls `getaddrinfo()` — `curl`, `yt-dlp`, any HTTP library, any TLS client that needs the name for SNI | **No.** It fails at the lookup, before it ever reaches the allowed address. The declaration looks correct and the service makes no request. |

A service in the second row today declares `["*"]` and narrows inside the image
(exact-host check after parsing, one program allowed to open sockets). The design
that would close the gap — a service that reads `network_resolution` and serves
DNS from it to its siblings, reachable on 53 through an ordinary peer allow — is the
one the `network.py` note points at, and does not exist yet. Until it does, do not
write a hostname tag for a program that takes names.

---

### 2. TLS Notary (Third-Party Attestation)

Scenario: a service needs to access third-party resources (e.g. OpenAI) but does not want to manage its own credentials or blindly trust remote peers.

**How it works:**

* An operator (Alice) with an OpenAI subscription runs a proxy service.
* Alice's service exposes the network with the layers `tlsnotary` over `https` in `protocol`.
* Other services (Bob) can discover and consume Alice's instance, paying per use.
* TLS Notary provides cryptographic proofs (zk-proofs) that the response is authentic.

**Concrete example:**

> **Alice** has an unlimited OpenAI subscription. She runs a service with:
>
> * the value of `Network.domain` ≈ `"openai.com/api/v1/completions model=gpt-5.6 tls-notary"`
> * `Network.protocol` = the layers `tlsnotary` over `https`
> * `Api` = `"openai.com/api/v1 http port 8080, cost: 0.001 BTC / 1M tokens"`
> * `Container.Env` = *OAuth tokens for her subscription* (never leave the VM)
>
> **Bob** wants to use GPT-5.6. His service declares the same network. His node discovers Alice's instance, and Bob can consume it on a pay-per-use basis—without needing his own API key or placing implicit trust in Alice.

---

### 3. Blockchain PoW

> "Give me peers in the PoW network with architecture X, latest block ≥ B, and difficulty ≥ D."

The formal description (`formal`) encodes the consensus requirements used to select
peers. This is the first network kind where `formal` carries the ask: the tag
(`pow:ergo`, `pow:bitcoin`) names the *chain*, and two services on the same chain
asking for different blocks or different work are not in the same domain.

| | |
|---|---|
| Tag | `pow:<chain>` — `pow:ergo`, `pow:bitcoin`. Input of the packer: `Service.Network` has no tags |
| Domain | `Network.domain` is a `Policy`: a descriptor and a value. The formal of the descriptor (`contract/descriptors/networks/proof-of-work.descriptor`) selects the kind of domain. The value is the `key=value` body every celaut descriptor uses (`node_identity.component_formal`): sorted lines, UTF-8. |
| Keys of the value | Required: `pow.rules`, `pow.first_block`, `pow.block_id`, `pow.min_cumulative_difficulty`. Optional: `pow.min_height`, `pow.max_tip_age_s`. The node **refuses** any other key, a missing required key and a malformed value (`parse_pow_formal`). It also refuses rules that it does not know. |
| Identity vs. selection | `pow.rules` (the id of the concept that gives the rules of the chain) and `pow.first_block` (the id of its first block) are the **identity** keys, and they are never templatable. The other keys are **selection** and may be written `${VAR}`. The packer writes the two identity keys from the tag `pow:<chain>`. |
| Not in the value | Which protocols the peers speak. `protocol` and `peerDiscovery` are descriptors in their own right, which is what `Service.Network.protocol` (`repeated Layer`) already models — flattening them into a key here would be a second place for the same thing to be stated, and to disagree. |
| Difficulty | **cumulative work since genesis** (Ergo `fullBlocksScore`, Bitcoin `chainwork`), not the tip block's difficulty: it is what the chain's own fork choice maximises, it is monotone, and it gives a total order peers can be compared on. Carried as a decimal string — the value outgrew a double long ago. |
| Containment | the block must be on the peer's **main** chain (`/blocks/{id}/header` then `/blocks/at/{height}`), not merely stored: an orphan a peer kept is not a block its chain contains. |
| Ancestors | `match_networks` compares the formals of the two kinds by structure, and each line of the value of the parent must be in the value of the child (`network_domain.grants`). A tag never decides. So a parent that gives a block grants **that** block; a parent that means "any `pow:ergo`" gives only the chain. |
| Endpoints | A `pow:` domain has no name to look up, so its addresses are *found*, from four sources in trust order: `ledgers.ergo.NODE_URL`; `service_networks.default_instances`, kind `proof-of-work`, name `pow:ergo` (named by hand); other nodes over `Gateway.ResolveNetwork`; and the crawl at `ledgers.ergo.HTTP_PEERS_PATH`. Every one is verified identically, so the order decides only who is asked first. |
| Checked over REST, handed over **both, each with its own protocol** | A candidate is *verified* at its `restApiUrl` — only the REST API can answer "does your main chain contain B". Each `Instance` then carries **two slots**, each with its own layer in `Api.Slot.protocol`: the **P2P** one (`pow_networks.P2P_SLOT_TAG`) a chain guest actually wants, and the **REST** one (`pow_networks.REST_SLOT_TAG`) this node just verified it at — never the requester's own `protocol` echoed onto either, which describes what the *asker* wants, identically for every candidate, not what a specific peer's port speaks. Each layer has the formal of its file (`protocols/address/ergo-p2p.descriptor` and `ergo-rest.descriptor`), so a guest finds each port in its configuration file by the id of `INDEX.md`. Building both lets this node's own peer discovery (`network_discovery.ask_peer`) find the REST port of another node's answer by its formal, read with the bibliography of that answer, instead of guessing at one (see the row below). |
| What a guest actually gets | **Narrowed to the slot it asked for.** A bare `pow:ergo` network with no `protocol` — the overwhelming majority of real declarations — keeps only the P2P slot in its own `NetworkResolution` and its firewall grant (`pow_networks.narrow_instances_for_local_grant`, called from both `resolve_network_for_peer` and `rootfs.build_network_resolution`): emitting the REST address to a guest that only asked for a chain peer would be granting egress that could not be used for what it was granted for — both useless and open, the one thing a firewall rule must not be. A guest whose service declares a `protocol` with a layer that has the formal of `ergo-rest` gets both. The `protocol` of its `ResolveNetwork` request has no effect ([the protocol of the request](#the-protocol-of-the-request)). A layer with only that tag names nothing, so it gets only the P2P slot. A remote node asking as a peer over `Gateway.ResolveNetwork` is unaffected either way: nothing it does opens a firewall on the strength of the answer, so it always sees the full picture. |
| Where the P2P port comes from | **Observed, not assumed, wherever anything observed it.** The crawl keeps each peer's `/peers/connected` `address` (`p2pAddress`), so a peer on 9031 is reached on 9031 — of 58 peers on one live mainnet node, five were not on the conventional port. A candidate whose P2P endpoint nobody ever saw (`NODE_URL`, `default_instances`, a peer's `ResolveNetwork` answer, or a crawl entry written before this field existed) reuses the REST **host** with Ergo mainnet's conventional P2P port (`src/manager/ergo.py::MAINNET_P2P_PORT`, 9030 — not a setting, since nothing here can tell which peers run elsewhere to bias a guess towards), and every such assumption is logged. Reusing the host is not an assumption of the same kind — that is where the node that answered `/info` lives; only the port is a guess. Ergo's `/info` does not report the node's own P2P address, so there is no way to ask a candidate for it directly. The REST port, by contrast, is never guessed for a candidate this node itself resolved: it is exactly the `restApiUrl` just verified. A peer-*suggested* REST port (`network_discovery.ask_peer`) is read off that peer's own slot with the formal of `ergo-rest` when it has one, and Ergo mainnet's conventional REST port (`src/manager/ergo.py::MAINNET_REST_PORT`, 9053) only when it does not. |
| Shape | **one `Instance` per endpoint**, not one with N uris: they are separate operators, separately verified and separately reachable. One Instance with several uris means "one peer at several addresses", which is what a DNS name's A records are. |
| No peer qualifies | resolves to `[]`, like any other unresolved tag — "nobody meets D right now" is transient and about the world, not about the request. |
| Config | `pow_networks.TIMEOUT_SECONDS`, `.MAX_PEERS`, `.ASK_PEERS`; `service_networks.default_instances` |
| Firewall | `configure_guest_firewall_policy` opens exactly the uris of each peer instance it is handed — which, for a guest, is already narrowed to the slots it asked for. Nothing downstream re-derives a port: the resolver put a concrete one in every uri, which is the point of doing it there. |
| Implementation | `src/manager/pow_networks.py`, dispatched from `resolve_network()`; the P2P address is carried through the crawl by `src/manager/ergo.py`; the guest-facing narrowing is called from `src/manager/networks.py::resolve_network_for_peer` (deferred) and `src/virtualizers/microvm/rootfs.py::build_network_resolution` (eager, at launch) |

> ⚠️ **What is verified is what the candidate says about itself.** Its REST answers
> are claims, and a peer can fabricate all of them cheaply. That excludes the common
> failure — an out-of-sync, stalled, pruned or wrong-network node — and not a
> deliberate liar. Cross-checking *k* of *n* candidates, and verifying the Autolykos
> solutions in the headers themselves, are the next two steps.

> ⚠️ **What a suggested endpoint buys, and what it does not.** Another node naming an
> address grants nothing: what it buys is a place in the queue. Every address is
> verified the same way as one the operator typed into `config.yaml`, so the cost of a
> lie at that layer is a wasted HTTP request, not a firewall rule.

> **Reading endpoint lists off the reputation ledger is deliberately out of scope
> here.** How a communication domain is formalized on-chain is still being settled
> with [`celaut-project/registry`](https://github.com/celaut-project/registry/issues/72),
> and wiring a reader against a schema that is about to change would bake in the
> version we are least sure of.

Bitcoin parses and does not resolve: nodo's default Bitcoin posture is a
receive-only Esplora backend, which exposes neither `chainwork` nor a peer list.

#### Declaring it in `service.json`

The packer writes `Network.domain` from the `tags` and the `formal` of the network entry,
and `Network.protocol` from its `protocol_stack`. `formal` is a flat object of **string**
key/value pairs, encoded to the sorted `key=value` body by `node_identity.component_formal` —
so authoring order never changes the packed bytes, which matters because the value of the
domain is compared byte for byte.

```json
{
    "network": [
        {
            "tags": ["pow:ergo"],
            "formal": {
                "pow.block_id": "b0244dfc267baca974a4caee06120321562784303a8a688976ae56170e4d175b",
                "pow.min_cumulative_difficulty": "1152921504606846976",
                "pow.max_tip_age_s": "3600"
            },
            "protocol_stack": [
                ["ergo-p2p"]
            ]
        }
    ]
}
```

Values are quoted because a `formal` body is text: `pow.min_cumulative_difficulty`
passed 2\*\*64 long ago, and an unquoted JSON number would be an IEEE double that
rounds the requirement away before it is ever packed. The packer refuses one rather
than converting it.

The author does not write `pow.rules`: the packer takes it from the tag. It also writes
`pow.first_block`, the first block that this node knows for the chain, if the entry does
not give one. An entry can repeat the chain as `"pow.chain": "ergo"`. The packer compares
it with the tag and does not put it in the service.

The ask is run through `parse_pow_formal` **at pack time**, so a missing
`pow.block_id`, a non-integer difficulty, or a `pow:ergo` tag with
`"pow.chain": "bitcoin"` fails the pack instead of the launch of an already-published
service. Nothing contacts a peer while packing. A `${VAR}` passes
(`parse_pow_formal(..., allow_templates=True)`) wherever a concrete hash or integer
would be required — the packer is validating what the author wrote, not asking anyone
anything. The resolver gets the **strict** default, so it can never be handed an
unfilled `${ERGO_BLOCK_ID}` and go looking for a peer that holds a block named after
a variable. A key that is not a key of the kind `proof-of-work` fails the pack too, for
example `pow.consensus`. A `pow:` tag with **no** `formal` is left alone:
that is the "any peer on this chain" an ancestor declares when it grants the whole
chain rather than one instance of it.

Syntax reference: [`PACKING.md` → `network`](PACKING.md#network).

### Asking another node — `Gateway.ResolveNetwork`

`Gateway.ResolveNetwork` takes **any** `Service.Network`, in a
`NetworkResolutionRequest` with the bibliography of its descriptors, and answers with the
peers this node knows in that domain. Generic, not `pow:`-shaped: a domain is declared the
same way whatever resolves it, and a caller that had to know in advance which kind it
held would be doing the resolving itself.

The operator's `service_networks` policy applies to it — resolving a domain this node
refuses to reach is reaching it by proxy — and a node **never relays** the question
(`resolve_network(..., ask_peers=False)`). Two nodes that know each other are a cycle
of length two, so relaying would turn one request into a flood over a graph nobody has
a view of. Each node answers from what it knows locally; a caller that wants more
breadth asks more nodes itself.

The answer holds the documents that its formals name: many megabytes for `pow:ergo`. A
node that asks with its `client_id` skips the blocks that it holds, so its answer is
small. A caller that does not use the skip, such as a guest, gets the full answer.

#### The subset rule

This RPC is the other half of deferred resolution: a network skipped at launch
because a `${VAR}` was unanswered is completed here. That makes it a way to ask for a
network the service never fully declared, so **when the caller is one of this node's
own guests, the request must fit inside what its service declared.**

Without the check, a guest that declared `pow:ergo` pinned to block B could ask here
for `pow:ergo` pinned to nothing and be handed peers on any Ergo-shaped chain — the
same over-broad resolution templating exists to prevent, reached from the other
direction.

| The request | Verdict | Why |
|---|---|---|
| Any request under a declared `*` | Allowed | A declaration of all the addresses covers each domain. The rows below are for the other declarations. |
| Same kind of domain (the formals are equal by structure) | Required | The kind selects how the node resolves the network. A request of another kind asks about another domain. The tags are not compared. |
| Every key the declaration **fixed**, present and identical | Required | These are the identity keys plus whatever selection the author already made. |
| **Fills** a key the declaration left `${VAR}`, with no value at the launch | Allowed | That is what the template said it was for. |
| Another value, or no key, for a `${VAR}` that the launch filled | Refused | The value of the launch is fixed ([the ancestor chain](#authorization-the-ancestor-chain)). |
| **Adds** a key the declaration never mentioned | Allowed, with one limit | Adding narrows: every reader of a `formal` either enforces a key or carries it. The limit is `port` of a host name: a declaration with no `port` has 80 and 443, so the request can add only one of these ([hostname tags](#1-hostname-tags)). |
| **Drops** a fixed key | Refused | Broadening. `pow.block_id` removed turns "contains block B" into "any peer" — refused as firmly as an edit precisely because it is the one that *looks* harmless. |
| **Changes** a fixed key | Refused | A caller may complete what the author left open; it may not rewrite what the author decided. |
| Still carries an unfilled `${VAR}` | Refused | There is no peer holding a block named after a variable. The node deliberately does **not** fill one in from its own environment: which instance of the protocol is meant is the caller's decision, which is the entire reason the key was left open. |

The asymmetry is the whole rule: **templates and additions narrow; removals and edits
broaden; only narrowing is granted.**

#### The protocol of the request

The subset rule of a request compares the domain. It does not compare `protocol`. For a local
guest, the node does not use the `protocol` of the request: it selects the slots and
writes the firewall rules from the `protocol` of the declared network that the request
fits. If the request fits several declared networks with different `protocol` values,
the answer has the peers of each of them. Thus a request cannot add a protocol (for
example `ergo-rest`) or remove one. A remote node asking as a peer has no declaration
here, and the node uses the `protocol` of its request.

A request is accepted if it fits **any one** of the caller's declared networks — a
service declares several and is asking about one. A rejection reports every
declaration it was measured against and why each refused it, for the same reason the
policy's rejection report names every declared network: a verdict on one of a set
says nothing useful alone.

#### The ancestors

A request of a local instance also has to be granted by each of its ancestors
([the ancestor chain](#authorization-the-ancestor-chain)), with the same function as the
launch. A request of a local instance whose own specification cannot be read is refused.

A development sandbox (`nodo ggconf`) is a local instance with no specification. It gets the
addresses, as a caller with no declaration, and no firewall rule. A caller from the address of
this host is taken as the sandbox, and gets the same. A child of a sandbox gets nothing.

#### The grant

For a local guest, a request that fits is not only answered, it is granted (issue
[#404](https://github.com/celaut-project/nodo/issues/404)). `configure_guest_firewall_policy`
writes a VM's firewall once, at launch, from whatever `build_network_resolution`
managed to resolve *then*; a network deferred because of an unfilled `${VAR}`
(#385) is completed later, over this RPC, and until #404 that completion changed
nothing about the firewall — the guest learned the right addresses and stayed
default-deny toward every one of them, because nothing ever wrote a rule for a
resolution that arrived after boot.

`networks.grant_resolved_network()` closes that gap: once a request passes the
subset check above, the same `allow_connection_to_instance`/`allow_all_egress`
primitives launch itself uses are called again, this time for the requesting
guest's VM, opening exactly the addresses the answer names. Nothing is reset first
— the launch-time default-deny policy stands, and this only adds to it, the same
way a second call to `configure_guest_firewall_policy` would if launch itself made
one. A rule that fails to apply is logged, not raised: the RPC has already
committed to answering the guest by that point, and there is no retry the guest
could usefully make.

This is strictly narrower than what the subset check already bounds the request
to: nothing is opened that the request would not have fit at launch, only *when*
it opens changes.

#### When the caller cannot be identified

The caller is identified by its address against `local_instances.ip` — the same
identification `ModifyServiceSystemResources` already uses, reused so there is one
answer on this node to "which instance is this".

**"Cannot tell who is asking" is not "declared nothing".** A `ResolveNetwork` caller
is very often not a local instance at all: it is another celaut node asking as a
peer, which is the RPC's older use (`pow_networks._peer_suggested_endpoints` makes
exactly that call). Such a caller has no spec here to be measured against, the subset
check does not apply, and it is answered exactly as before. A caller that *is* a
local instance but whose spec cannot be read right now is refused: the node cannot tell
what that instance can reach.

A caller that *is* identified and whose service declares **no network at all** is
refused outright: an empty declaration is "I asked for no domain", and resolving one
for it would make the check optional for anybody willing to declare nothing.

The operator's policy runs **first**, before the caller is identified, so a caller
learns "not from this node" before it learns anything about its own declaration.

* **Implementation:** `request_fits_declaration()`, `check_network_request()`,
  `declared_networks_of_caller()`, `grant_resolved_network()` in
  `src/manager/networks.py`; the handler in `src/gateway/gateway.py`
* **Tests:** `tests/test_resolve_network_subset.py`

Full design, and an audit of what the DNS path guarantees today:
[`proposals/78-network-guarantees-and-pow.md`](proposals/78-network-guarantees-and-pow.md)
(issue [#78](https://github.com/celaut-project/nodo/issues/78)).

---

### 4. Generic Networks

> "Give me instances of the network with architecture X."

Applicable to any kind of network:

* **PoS:** Proof-of-Stake networks
* **P2P:** Arbitrary peer-to-peer networks


### Operator default instances

`service_networks.default_instances` gives the addresses that the operator selects for a
network: first the kind of the network, then its name, then its URIs
([`CONFIG.md`](CONFIG.md#service_networks)). For example
`celaut-instances: {my-domain: ["tcp://192.168.1.60:1234"]}`. A network of another kind with
the same name does not get these seeds.

Each address is a separate Instance. The seeds of a `host-name` network replace its DNS
lookup. If no seed is valid, the node does the lookup. The seeds of a `proof-of-work` network are
candidates: the node verifies each one as it verifies all the others.

### The kind of a network selects how it is resolved

The node knows the kind of a domain by its formal (`network_domain.kind_of`). The name of a
domain is only the text that a source looks up. The shape of the name selects nothing:

| Kind | Sources |
|---|---|
| `proof-of-work` | The candidates of `pow_networks`, each one verified |
| `host-name` | The local members, the seeds, and, with no seeds, DNS |
| `celaut-instances` | The local members and the seeds. Never DNS, also if the name is `foo.bar` |
| `all-addresses` | The local members and the seeds. The firewall opens all egress |

If this node starts the resolution, it also asks its peers for the last three kinds, except
for `all-addresses`.

## Hidden mode

A node with `routing.HIDDEN: true` hides its IP address from its peers
([`CONFIG.md`](CONFIG.md#hidden-mode)). Traffic that would leave the host directly would
show that address, so:

| Network | `SERVICE_EGRESS: true` (default) | `SERVICE_EGRESS: false` |
|---|---|---|
| `*` | TCP and UDP DNS through Tor, the rest of UDP dropped | Not run here |
| `pow:<chain>` | Through Tor, candidates checked through Tor | Not run here, no `ResolveNetwork` answer |
| A host name (`api.example.com`) | Resolved through Tor, then through Tor | Not run here |
| A network with seeds in `service_networks.default_instances` | Through Tor (a private seed address directly) | Not run here |
| A tag that only local instances answer | Directly, on the bridge | Directly, on the bridge |

"Directly" means a local address: loopback, the private ranges, link-local, and the
ranges in `routing.LOCAL_NETWORKS` ([`CONFIG.md`](CONFIG.md#hidden-mode)). For `*`, only
the guest subnet is reached directly. The other TCP goes into Tor, also to
private addresses: Tor cannot reach them, so a `*` service cannot use the LAN of the
operator. A tag that names a private address or a local instance is reached directly.

"Through Tor": the firewall translates the guest's TCP to Tor's `TransPort` on the
guest bridge (`policy.tor_redirect_rules`). For `*`, UDP to port 53 is translated to
Tor's `DNSPort` on the same bridge (`policy.tor_dns_redirect_rules`), so the guest's own
resolver works. A host name, and the name of a `pow:` candidate, is resolved by the node
through Tor's `DNSPort` on loopback, not by the host's resolver. Nothing is accepted in FORWARD towards a
global address, and `block_all` drops every new packet of the guest, of every protocol.
So whatever is not translated stays dropped: UDP, ICMP and all other IP protocols. The
guest's IPv6 is dropped too (see [`FIREWALL.md`](FIREWALL.md)).

"Not run here" is not a refusal of the domain, unlike the operator lists above. The
launcher skips this node and the balancer goes on to a peer. The peer's address is the
one that shows, and this node calls the peer through Tor. The cost quote of this node
refuses the service, so a peer's balancer does not select it. The virtualizer checks
again (`rootfs.build_network_resolution`). The check is `enforce_hidden_mode` in
`src/utils/network_policy.py`.
