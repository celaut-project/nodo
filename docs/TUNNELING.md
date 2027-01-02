# Service Tunneling

How a service running on a node is reached from outside **without publishing a
port for that service**. Only the node's gateway port has to be reachable.

---

## The two ways to reach a service

| Strategy              | Exposed ports               | NAT configuration               |
| --------------------- | --------------------------- | ------------------------------- |
| **Direct exposure**   | One per service + node port | A forwarding rule per service   |
| **Service tunneling** | Node port only              | One rule, for the node          |

Direct exposure is what the node does by default: each declared slot gets a host
port out of `network.FREE_PORTS_RANGE` and is published in the instance's
`uri_slot`. Tunneling does not replace that — it is an additional way in, and the
only one available when `network.DISABLE_EXPOSE_OUTSIDE` is set.

For an instance you launch yourself with `nodo execute`, tunneling is the **only**
off-host path: the address `execute` prints is only meaningful on the machine that
ran it. (`nodo execute --remote`, which advertised a LAN address instead, has been
removed.) `network.EXPOSE_LOCAL_EXECUTIONS_ON_HOST_INTERFACE` does not change that: it
publishes the instance on a port of the node host's own interface, for when the
operator's tools sit just outside the node's network namespace (a node inside a VM, say),
and never advertises loopback. Anything beyond that host is still a tunnel.

### Option 1: Direct exposure (NAT traversal)

1. Forward the relevant ports on your router to the machine running the node.
2. Declare the usable range in `config.yaml` — one or more `START`/`END` pairs:

   ```yaml
   network:
     FREE_PORTS_RANGE:
       - START: 10000
         END: 20000
   ```

3. Get a static IP or set up dynamic DNS so peers can find the node.

> **Drawback:** every service needs its own reachable port, which means more
> router configuration and a larger attack surface.

### Option 2: Service tunneling through the node

The node exposes `Gateway.ServiceTunnel`. A caller holding an instance's token
opens one stream per connection and gets a raw byte pipe to one of that
instance's declared slots. Nothing else needs to be reachable.

Tunneling needs **no configuration**: the RPC is part of the gateway, so it is
available wherever the gateway is.

---

## `ServiceTunnel` wire protocol

Transport is **beeRPC** (`bee_rpc`, protobuf buffers over gRPC/HTTP2) — the same
transport as every other gateway RPC. The stream is bidirectional and typed
`TunnelRequest | bytes -> bytes`. A tunnel with no token starts with a `TunnelAddress`
instead (see *A tunnel with no token*, below):

| Step | Direction       | Message                                | Meaning                                     |
| ---- | --------------- | -------------------------------------- | ------------------------------------------- |
| 1    | caller → node   | `TunnelRequest(token, port, policies)` | Handshake. Exactly one, first.              |
| 2    | caller → node   | `bytes`                                | Payload, forwarded verbatim to the service. |
| 3    | node → caller   | `bytes`                                | Whatever the service replies, verbatim.     |

* `token` — the instance token, i.e. the `ServiceInstance.token` that
  `StartService` returned.
* `port` — the internal port of the slot, as a number (`uint32`) from 1 to 65535. It must
  be a slot the service declares (see *Slot validation*).
* `policies` — the settings of the tunnel, each one a descriptor and a value
  (`contract/descriptors/policies/tunnel_request/`). `receipts`, with an empty value, asks
  for the checkpoints of the stream: `Signed` `TunnelCheckpoint` messages at index 2.
  `remaining-hops` is the hop budget of a tunnel to a descendant. The node refuses a
  setting that it does not know, and a value that is not correct.
* `bibliography` — the descriptors that the settings refer to.

The first message has a limit of 4 MiB in memory, its bee-rpc blocks included. The node
checks it before it reads anything else, so a caller that is not authorized cannot send a
large message. After the check, the payload has the normal limit.

beeRPC delivers each message whole — one message in is one message out, never
merged or split. That property is what lets datagram slots work (below); on a TCP
slot the boundaries are meaningless anyway, because the service's own writes get
coalesced by its socket.

The tunnel closes when either side does. When the caller's payload stream ends,
the node half-closes its write side to the service, so a request/response
service sees EOF and can still answer before the socket goes away.

### Transports

The node-to-service leg follows the transport the slot declares: a root of the tree of
layers in `Service.Api.Slot.protocol`. The caller does not choose it.

**TCP** is a byte stream, as above.

**UDP** carries one datagram per beeRPC message in both directions, so datagram
framing survives the trip. Three differences are inherent to carrying datagrams
over a stream, and callers must expect them:

| | Bare UDP | Through the tunnel |
| --- | --- | --- |
| Loss / reordering | Possible | None on the beeRPC leg (it runs over TCP/HTTP2) |
| Latency | Direct | Head-of-line blocking can add some |
| End of exchange | No signal | Closes after `network.TUNNEL_UDP_IDLE_TIMEOUT_S` of silence once the caller stops sending |
| Unreachable service | ICMP | Not detectable at open time (no handshake) |
| Zero-length datagram | Legal | **Dropped** — beeRPC cannot represent an empty message; drops are counted and logged |

Code that depends on UDP being lossy will not see loss here.

### Failure reporting

A tunnel that cannot be established fails with a gRPC status and a message that says
why. Establishment is *eager*: the handshake, validation, charge and connect all happen
before the first byte is serialized, so a broken tunnel never looks like a service that
simply had nothing to say.

| Status | Cause |
|---|---|
| `INVALID_ARGUMENT` | Unknown token, undeclared slot, no host-supported transport, a request that is not correct. |
| `RESOURCE_EXHAUSTED` | Not enough balance to open it, or no daily traffic allowance left. |
| `UNAVAILABLE` | The TCP service does not accept the connection, the descendant is not alive, or a node below failed. |
| `PERMISSION_DENIED` | No chain below the token links the descendant (a request with `instance_ref` only). |

No message names a token, a peer or an internal address. These stay in the log of the
node: the caller can be a service, and a service does not know nodes. The log of the
node still shows the target of a direct tunnel as `label@ip:port` (`label` is the start of
the `instance_ref`, never the token): the log is for the operator.

---

## Descendants

An ancestor can open a tunnel to a descendant without its token (#631). It is the
witness that the descendant is alive after the parent died: see
[`REPUTATION.md`](REPUTATION.md#liveness-the-ancestor-tunnel).

The first message is a `TunnelRequest` with `instance_ref`:

| Field | Meaning |
|---|---|
| `token` | The token of an instance that the caller holds: the ancestor. It can be an instance that stopped, while the node keeps its row. |
| `instance_ref` | The descendant, as a `Hash`: `blake2b("celaut-ledger-instance:" + token)` of its token on the node that links it. The caller reads it in the `child_bound` rows of the statements. The `instance_ref` of the instance of `token` itself is also accepted. |
| `port` | The internal port of the descendant. |
| `policies` | `receipts`, as for a tunnel with the token of the instance, and `remaining-hops`: the hop budget, as for the read of a statement. |

The node finds the descendant through the `child_bound` rows, as `GetBalanceStatement`
with `instance_ref` does (`balance_statement.locate`):

1. A local descendant that is alive: the node opens the tunnel as for its own token.
   The descendant pays (the orphan pays its traffic). A stopped one: `UNAVAILABLE`.
2. A delegated descendant: the node relays to the peer with a `TunnelRequest` of its
   own: the token that the peer gave it, the `instance_ref` of that token, and one hop
   less. Its own leg is charged to the alias of the descendant.
3. A descendant below a delegated instance: the node relays to that peer with the same
   `instance_ref`. No account of the descendant is on this node, so only the ceilings of
   the operator apply to this leg. When more than one delegated instance can hold the
   descendant, the node first reads the head of the statement of the descendant from
   each peer (`from_seq` 0) and relays to the first that has it. The node pays these
   reads. The hop budget is shared between these peers, as for the read.

The token of a descendant never leaves its node. Each node uses only the token that it
holds. Each node meters its own leg and signs its own receipts. Those name the execution
by the `instance_ref` (`execution_receipt.execution_name_by_ref`). A node does not pass
on the receipts of the next node: they name a node that the caller does not know.

The next node can refuse only when the stream runs. The relay then stops the stream with
the status of the refusal and a text of this node. The node writes each hop that relays
a byte, and each hop that fails with the descendant unavailable, in `descendant_peers`.
When the caller asked for receipts, each node that pays for its leg also writes, after its
`close`, one `tunnel` row that moves nothing and holds the digest of that `close`
([`EXECUTION_RECEIPTS.md`](EXECUTION_RECEIPTS.md#receipts-and-the-balance-statement)).
A hop budget that is used up is `RESOURCE_EXHAUSTED`, not `UNAVAILABLE`. The caller
sets the budget, so a node above does not write it as a failure of the peer.

---

## Slot validation

The node connects to `<instance internal IP>:<slot>` only if `slot` is one of the
`internal_port` values published in the instance's `uri_slot` — which come from
the service's own `service.api.slot` declarations.

This is deliberately narrower than "any port of that microVM". Without the check,
a token would grant access to every port inside the VM, including internal ones
the service never meant to expose.

---

## A tunnel with no token: `tunnel_auth=address`

A third party that does not hold the instance token can open a tunnel to a slot that the
author of the service opened to it (#669). The author sets three policies on the slot. They
are described in [`contract/descriptors/policies/api_slot/REASON.md`](../contract/descriptors/policies/api_slot/REASON.md).

| Policy | Values (default first) | Meaning |
| ------ | ---------------------- | ------- |
| `access` | `any`, `tunnel`, `direct` | `direct` closes the tunnel to the slot, with a token or without. The other two values do not change the tunnel. A direct connection does not go through the node, so for it `access` is only a declaration for callers. |
| `tunnel_auth` | `token`, `address` | `address`: the tunnel finds the instance by the address that the node published, with no token. |
| `wake` | `never`, `on_tunnel` | `on_tunnel`: the tunnel wakes a hibernated instance. |

A slot with `access=direct` and `wake=on_tunnel` (or `tunnel_auth=address`) is not valid.
A node refuses the service.

### The handshake

The caller sends a `TunnelAddress` (the ip and the port of a `Uri` in the `uri_slot` of the
instance) at index 3 in place of the `TunnelRequest`. The node finds the instance and the slot in an
index of the addresses that it published. The rest of the stream is the same.

### What the node does

1. The node refuses if no live instance published the address, if the slot does not declare
   `tunnel_auth=address`, or if `access` is `direct`.
2. If the instance is hibernated and the slot does not declare `wake=on_tunnel`, the node
   refuses. It does not wake the instance.
3. If the instance is hibernated and the slot declares `wake=on_tunnel`, the node wakes it with
   the CPU and RAM that it had before it was hibernated (this is true when the parent
   hibernated it, too). Many callers at the same time share one wake.
4. The node waits at most `network.TUNNEL_WAKE_TIMEOUT_S` (60 s) for the wake and for the
   first connection to the service.

The instance pays for its own wake, its tunnel and its disk from its own balance. With no
balance, or if the node has no room for the instance, it stays hibernated. A row that was
hibernated before the node saved the resources has nothing to restore and stays hibernated.

Every failure of this mode is `UNAVAILABLE` with one text. The caller does not learn if the
address is unknown, if the slot is closed to this way, or if the instance sleeps. If the time
ends, the wake goes on in the background, and a new call can find the instance awake.

### No receipts

A tunnel by `TunnelAddress` gives no execution receipts. The node signs them with material that comes
from the instance token, or from the token of an ancestor for a request with `instance_ref`. A caller
with only an address has neither. A caller that needs receipts uses a token.

### Direct first, tunnel after

The node does not wake an instance for a direct connection. A direct connection to a
hibernated instance fails. A caller that knows a slot with `wake=on_tunnel` tries the
address directly. On a connection error it opens a tunnel with a `TunnelAddress` that has the
same ip and port. This is a convention of the caller. The node has no client for it.

### Cost and risk

The tunnel is slower than a direct connection, and the node charges for it. Anyone who knows
the address can wake the instance and spend its balance. The key `${VAR}` in the value of
`Network.domain` (see [`NETWORKS.md`](NETWORKS.md)) limits a network to the instances that share its value.

---

## Authorization

Possession of the instance token is the credential for the tunnel, the same rule
`GetMetrics` and `Observe` apply. Stopping the instance and moving its balance
(`StopService`, `ModifyDeposit`) ask for more when the instance was started by a client:
the request must also carry that client (#597). Note what this does and does not mean:

* The token identifies **one instance**, and validation limits the reach to that
  instance's **declared slots**.
* The token is the instance id, which appears in logs, `nodo instances` and the
  TUI. Treat it as a bearer credential and don't hand it out.

---

## Metering

Relaying costs this node CPU, memory and bandwidth, so it is metered — the same
way `maintain` meters a running instance, and charged to the same payer: **the
tunnelled instance**. That is the right payer because holding its token is what
authorises the tunnel in the first place.

| Key | Default | Meaning |
| --- | --- | --- |
| `pricing.TUNNEL_OPEN_MU` | `10000` | Charged once per tunnel stream — with `nodo tunnel`, each TCP connection or UDP flow through the local port. `nodo tunnel` prints it (`open_fee_mu` in `--json`) and the TUI asks y/N with the amount before opening one. An instance that cannot pay it is refused up front with `RESOURCE_EXHAUSTED`, before any socket is opened. |
| `pricing.NET_MU_PER_GIB` | `2000000` | Charged per GiB relayed, counting **both** directions. |
| `costs.TUNNEL_CHARGE_INTERVAL_KB` | `65536` | How much traffic accumulates before it is billed. Each charge is a ledger commit during which the relay reads nothing, so a small interval limits throughput on a slow disk (see below). |

Set a price to `0` to stop charging for it. Prices are in MU; see
[`PRICING.md`](PRICING.md).

Billing is incremental rather than at the end, since a tunnel has no fixed length
and a caller that never closes would otherwise relay for free. Running out of
funds closes the tunnel.

Two honest details:

* Traffic is accounted **after** it moves, never before, so data already written
  is never discarded for lack of funds. The cost is that an empty balance is
  noticed one block late — a tunnel can overrun by up to
  `costs.TUNNEL_CHARGE_INTERVAL_KB` (64 MiB by default) before closing. Shrink the
  interval to tighten that bound.
* The interval is also a throughput knob. Every charge is a transaction that waits
  for the disk, and the relay does not read the service while it waits. Moving
  64 MiB through a tunnel on a spinning disk (~93 ms per commit measured on a copy
  of the database) took 12.9 s (5.0 MiB/s) billed every 1 MiB, and 1.35 s
  (47.4 MiB/s) billed once; the direct transfer ran at ~410 MiB/s. Billed bytes
  and MU were identical in both runs.
* Whether an empty balance actually stops anything depends on `costs.ALLOW_DEBT`,
  which is `true` in the shipped config. With debt allowed, tunnels are metered
  and logged but not cut off.

### The operator's own ceilings

Prices decide what traffic *costs*; `host_limits` decides how much of it there may be at
all. Two ceilings apply here, and neither is a price:

| Key | Default | Meaning |
| --- | --- | --- |
| `host_limits.MAX_NET_GIB_PER_DAY` | `0` | The day's relayed volume, both directions. Spent, `service_tunnel` refuses to open one (before charging `TUNNEL_OPEN_MU`, so nobody pays to open a tunnel this node was never going to relay) and the open ones close on their next block. Resets at local midnight, and the running total is kept in the `tunnel_traffic` table so a restart does not hand out a fresh allowance. |
| `host_limits.MAX_NET_MIB_PER_SECOND` | `0` | Throughput across every tunnel at once, shaped by making the relay wait. A transfer over the ceiling gets slower and still finishes. One token bucket for the whole node, not one per tunnel. |

Both are inert until `host_limits.ENABLED` is `true`, and `0` means unlimited. They are
applied whatever the rates say: `pricing.NET_MU_PER_GIB` of `0` turns off the *charge*
and never the ceiling, so a node giving traffic away still has a daily allowance, and a
client with a full balance still gets shaped. See [`CONFIG.md`](CONFIG.md#host_limits--how-much-of-this-machine-nodo-may-take).

Only what crosses this relay is counted. An instance reachable on a port of its own
(`network.DISABLE_EXPOSE_OUTSIDE: false`) talks to the world without passing through
here, and nothing in nodo meters that.

### Peers can see these rates before using them

`tunnel_open_mu` and `net_mu_per_gib` are advertised to peers, together with the
per-resource rates and the scarcity ceiling, inside `mu_per_call` of the gateway
slot in this node's `Instance` — so a peer knows the prices before it negotiates
anything. They are in MU, and what an MU is worth travels with them as
`ContractRate.mu_per_unit`, which is what makes them comparable between nodes.
`nodo peers` shows them per peer under `[Rates]`.

They are **ceilings, not quotes**, and the price of a *specific service* still
comes from `GetServiceEstimatedCost`, which prices the actual resources requested.
There is deliberately no per-GiB or per-vCPU rate: the cost model weights resources
against current supply (`maintain_execution_cost`), so a fixed price per resource
does not exist to advertise. A rate of zero is omitted rather than published as
free.

The rates need no schema of their own: a receiving peer already stores that slot
verbatim in `peer.advertisement`, and `submit_to_ledger` rebuilds it for the
reputation JSON — so rates a peer advertised to us get republished on-chain by us.
The network therefore learns each node's rates *through its peers*, not from the
node itself.

---

## Using it

The `nodo tunnel` command turns a tunnel into a local port, so any ordinary
client can use it:

```bash
# Through the local node; prints the port it picked.
nodo tunnel my-instance 8080

# Fixed local port, then use it like any local service.
nodo tunnel my-instance 8080 --listen 9000
curl http://127.0.0.1:9000/

# A datagram slot.
nodo tunnel my-instance 5353 --udp --listen 5353

# Through a remote node. The token must be the one THAT node knows.
nodo tunnel abcdef1234567890 8080 --peer 192.168.1.10:4040
```

Without `--peer`, the tunnel goes through the local node, which relays only to
its local instances. For an instance that this node delegated to a peer,
`nodo tunnel` stops and prints the command with `--peer`.

`--udp` selects the *local* socket type; the node picks the node-to-service
transport from what the slot declares, so the two must match to be useful.

Each `nodo tunnel` registers itself while it runs, so it can be found and stopped
from elsewhere — another shell, a script, or the TUI's TUNNELS page (and `t` on
INSTANCES, which opens one):

```bash
nodo tunnel my-instance 8080 --listen 9000 --detach   # background; prints its id
nodo tunnels                                          # what is running here
nodo tunnels 3f9a0c12                                 # one, with its log
nodo tunnels --instance my-instance                   # the ones reaching it
nodo tunnel_close 3f9a0c12                            # stop it (or --all)
```

On the relaying node, `nodo tunnels --inbound` (and the INBOUND table on the TUI's
TUNNELS page) lists the `ServiceTunnel` streams it is carrying for others: the
caller's address, the instance token and slot, the protocol, the bytes relayed each
way so far, and the age. They are kept in the daemon's memory
(`src/tunneling/inbound.py`) and mirrored to `<main.STORAGE>/tunnels/inbound.snapshot`
on every open and close and every 2 s while one is open. They are listed, not
closed: the daemon has no control path for that, and the instance's balance and
`host_limits` are what end them.

A tunnel started with `--detach` comes back after a reboot or a daemon restart: its
spec (`<id>.spec` beside its record — instance, slot, flags, pinned to the port it
got) is kept, and the daemon re-runs the same detach path on start, under the same
id and port, the way delegated endpoints are restored. Closing it on purpose
(`nodo tunnel_close`, the TUI's `d`, `nodo kill` of its instance) removes the spec. A
tunnel whose instance no longer exists is dropped with a log line; one that fails to
start (its port taken, say) is retried on the next start, and dropped after three
failures in a row.

`nodo kill <instance>` closes the tunnels this host opened to that instance as well:
with the instance gone they would only hold their ports and fail every connection.

With TCP each accepted connection gets its own stream, so concurrent clients
work. UDP has no connections, so traffic is keyed by source address: the first
datagram from an `ip:port` opens a stream, later ones reuse it, and the flow is
dropped after `--idle` seconds of silence. The listener binds to `127.0.0.1`
unless `--host` says otherwise.

---

## Tunnels the node opens for itself (delegated execution)

The case above is a person running a command. The node does the same thing on its
own behalf when it delegates a service to a peer.

When our client asks for a service and the balancer picks a peer, the peer answers
with an `Instance` whose `uri_slot` holds *its* addresses. Our client then connects
straight to them — which only works while those addresses are reachable from here.
Two ordinary configurations where they are not:

* the peer runs with `network.DISABLE_EXPOSE_OUTSIDE`, so it advertises the
  internal IP of its own bridge, meaningless outside its host;
* the peer is behind NAT and advertises a LAN address we do not share.

In those cases the node stands in for the service itself: one local listener per
declared slot, each tunnelling to the peer, and the `uri_slot` handed to our
client is rewritten to point at those listeners. The client keeps speaking its own
protocol to what looks like a local service.

**The proxy has to be on the caller's side.** The client speaks its service's
protocol, not beeRPC, so the peer cannot hand it anything tunnelled — only the
caller's node can offer a plain socket and do the encapsulating.

### Policy: `network.DELEGATION_TUNNEL_POLICY`

| Value | Behaviour |
| --- | --- |
| `auto` (default) | Tunnel only when the peer's advertised addresses do not answer from here. A client on the same network as the peer keeps talking to it directly, with no extra hop. |
| `always` | Tunnel every delegated instance. No reachability guessing, one extra hop always. |
| `never` | Always hand over the peer's own addresses. A client on another network will fail to connect. |

Two honest limits on `auto`: reachability is probed from the *node*, which only
approximates what the client can reach, and a UDP slot cannot be probed at all
(no handshake), so UDP slots are tunnelled rather than assumed fine.

### Lifetime

Listeners live as long as the delegated instance and are closed when it stops. A stop
from outside the daemon (`nodo kill`) cannot reach them; the daemon's maintenance
tick then closes the listeners whose instance has no `delegated_instances` row. The
instance stored in `delegated_instances.serialized_instance` is the **rewritten**
one — what the client was told is what gets persisted — so the same listeners can
be rebound on the same ports when the node restarts, and firewall cleanup targets
the address the client was actually given. The row holds the instance with its
bibliography, and a reference in place of each document. A client holding an address
cannot be told about a new port, which is why the ports are pinned rather than
reassigned.

---

## Data flow

Both users of the tunnel share the same shape — a local listener, a beeRPC stream,
a socket to the service. They differ only in who runs the listener:

```text
        ┌─ nodo tunnel (a person wants a local port)
        │  or the node itself (a delegated instance our client cannot reach)
        │
┌───────▼──────┐  beeRPC  ┌───────────────┐  TCP/UDP  ┌───────────────┐
│   listener   │ ───────▶ │  Node running │ ────────▶ │    Service    │
│ TCP or UDP   │ ◀─────── │  the service  │ ◀──────── │ declared slot │
└──────▲───────┘          └───────────────┘           └───────────────┘
       │                   only this port              internal IP,
   the client              is exposed                  never exposed

1. The client connects (or sends a datagram) to the listener.
2. The listener opens a stream and sends TunnelRequest(token, port).
3. The node validates the slot and connects to the instance's internal address
   over the transport that slot declared.
4. Payload is relayed both ways until either side closes (or, on UDP, until the
   exchange goes idle).
```

---

## Comparison

| Feature                   | Direct exposure                 | Service tunneling                |
| ------------------------- | ------------------------------- | -------------------------------- |
| Exposed ports             | One per service + node port     | Node port only                   |
| Router configuration      | One rule per service            | One rule, for the node           |
| Attack surface            | Larger                          | Smaller                          |
| Reachable surface         | Whatever was forwarded          | Declared slots of one instance   |
| Latency                   | Direct                          | One extra hop + encapsulation    |
| Transport                 | TCP and UDP                     | TCP and UDP (datagrams become reliable) |
| Scales with               | Free ports available            | Concurrent streams               |

---

## Security notes

* **In transit, caller → node:** the gateway channel is TLS, pinned to the node's
  identity key (issue #257), so the tunnel is encrypted and the node on the other
  end is the one you meant to reach. The tunnel adds nothing of its own on top.
* **In transit, node → service:** plaintext. TLS terminates at the node: it
  decrypts, meters the bytes, checks the declared slot and relays to the service,
  which speaks its own protocol and knows nothing about TLS. The relay operator can
  therefore read the tunnelled traffic — already implied by per-byte metering.
* **End to end, if you need it: the caller's business, and possible today.** A slot is
  raw TCP or UDP, so whatever security the service and its client speak *above* that
  transport rides inside the tunnel untouched — TLS, Noise, DTLS, anything. The relay
  carries a faithful byte stream (TCP as a stream; UDP with datagram boundaries
  preserved), so it does not have to understand it, and then it only ever sees the
  volume, which is what it meters. Nothing in the node has to change for that, and no
  per-service key has to exist.
* **What that does *not* give you** is proof that the instance is running the binary
  its hash claims. That is attestation, not transport: no amount of encryption at
  either layer establishes it.
* **Validated target:** the node checks the instance exists and the slot is
  declared before connecting anywhere.
* **No direct routing:** callers never address the instance's internal IP; they
  address the node, which does the connecting.

---

## Not implemented

Stated plainly, because earlier versions of this document described these as if
they existed:

* **QUIC.** There is no QUIC front end. It is planned as a separate,
  caller-to-node transport in its own server and would not change the
  node→service side documented here.
* **`network.service_tunneling`, `network.tunnel_protocol`, `network.ddns`.**
  These specific keys never existed. The tunnelling settings that do exist are
  `network.DELEGATION_TUNNEL_POLICY`, `network.TUNNEL_UDP_IDLE_TIMEOUT_S`,
  `network.TUNNEL_WAKE_TIMEOUT_S`, and the
  prices under `pricing.TUNNEL_OPEN_MU` / `pricing.NET_MU_PER_GIB` (see
  *Metering*, above).
* **A persistent tunnel registry.** An early design kept one long-lived tunnel
  per service in a `tunnels` table. That approach was dropped: a tunnel lives
  exactly as long as its stream, and the table is gone. Delegated endpoints do
  survive restarts, but their state rides along in `delegated_instances` rather
  than in a registry of their own. What *does* exist is narrower: each running
  `nodo tunnel` process leaves `<main.STORAGE>/tunnels/<id>.json` for as long as it
  runs (`src/utils/tunnel_registry.py`), so `nodo tunnels` can list the client ends
  this host opened, and the relaying node lists the streams it carries in memory
  (`nodo tunnels --inbound`). Detached client tunnels are reopened after a restart
  from a spec kept beside their record; the relayed streams are not (they end with
  the daemon that carried them).
* **A reachability check from outside.** The router guide (`nodo nat-guide`)
  exists, but nothing confirms from *outside* that the gateway port is really
  forwarded: a connection from inside the node's own network succeeds either way.
  Bare `nodo` and `sudo nodo doctor` report what resolves and whether the port is
  listening locally, which is as far as this host can get. Confirming
  reachability needs a peer to try connecting back.
* **IPv6** on the delegated-endpoint path.
* **Latency-aware routing** based on `service.container.resources`.
