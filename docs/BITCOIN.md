# Bitcoin

`nodo` can be paid in BTC. This mirrors [`ERGO.md`](ERGO.md), and the first thing to
read is not how to configure it but what it is *for*.

## On-chain Bitcoin is for coarse, infrequent deposits

A transaction here costs real money, and that changes what the feature is. With an
illustrative market — **example arithmetic, not a quoted price** — of ERG at $0.50 and
BTC at $100,000, and a 184 vB transaction at 5 sat/vB:

| | Ergo | Bitcoin |
|---|---|---|
| transaction fee | 0.001 ERG ≈ $0.0005 | ~920 sat ≈ $0.92 |
| minimum output | 0.001 ERG ≈ $0.0005 | 294 sat ≈ $0.29 |
| smallest settleable deposit | ≈ $0.001 | ≈ **$1.21** |
| full deposit at 2 % fee overhead | 0.05 ERG ≈ $0.025 | 46,000 sat ≈ **$46** |

Two conclusions follow, and both are shipped as defaults rather than left to be
discovered:

- **This is node-to-node, not client-topping-up.** The prepaid-deposit model already
  fits — one large deposit spent down by many maintenance ticks — but
  `MAX_FEE_OVERHEAD` has to be far looser than Ergo's or the node demands years of
  runtime up front. Bitcoin's block ships at `0.25`, not `0.02`.
- **The free tier is unaffected.** A new client's credit is granted locally and settled
  by nobody.

Lightning is what would make BTC usable at this node's ordinary charge sizes. It is a
separate payment contract with its own rate, and it slots into the same registry — the
work in issue #340 is what makes it a small change instead of a rewrite. It is not
implemented.

## What you need, and what for

Three ways to reach Bitcoin, and all three can be paid and can pay.
`ledgers.bitcoin.BACKEND` chooses.

| | runs nothing | signs | where the key is |
|---|---|---|---|
| `explorer` | ✅ | nodo, locally | derived from a mnemonic in `config.yaml` |
| `core` | ❌ you run a bitcoind | Core | bitcoind's wallet, which you back up |
| `service` | ✅ the node runs it | Core | derived from the same mnemonic in `config.yaml` |

### `explorer` — Ergo's posture. Nothing to run, signs locally.

A public HTTP API: blockstream.info, mempool.space, or one you host — any of them, so
long as it speaks the Esplora HTTP API, which is what `EXPLORER_URL` points at. This is
what Ergo does with `NODE_URL`: a remote public node for everything that is a question
about the chain, and a key held here for everything that moves money.

- **The key** is derived from `WALLET_MNEMONIC`, which the node generates on first load
  if it is empty (generating one commits to nothing; the wallet holds no funds until
  someone sends some). BIP-84, P2WPKH, `m/84'/0'/0'/0/0` — `m/84'/1'/0'/0/0` off mainnet
  — so any standard wallet opens the same funds from the same words. An optional
  `WALLET_PASSPHRASE` is a different wallet for the same words.
- **To be paid**, that one address is advertised as a `scriptPubKey`, and incoming
  payments are read back off the explorer.
- **To pay**, `nodo` lists the wallet's confirmed outputs
  (`/address/:addr/utxo`), builds the transaction, signs each input (BIP-143) and posts
  the raw hex (`POST /tx`). It spends the largest outputs first and only as many as the
  amount and the fee need, never an unconfirmed one, and change comes back to the same
  address. Before anything is sent every signature is verified, and the txid the
  explorer answers with has to match the one computed locally.
- **The explorer is trusted for what it reports**, and for nothing else. BIP-143 commits
  each signature to the input's amount, so an output it misreports yields a transaction
  the network rejects, not one that moves more than the wallet holds. The worst a
  lying or failing explorer can do is make a payment fail or hide a balance — so pick
  one you trust, or host your own.

The trade is explicit: **the mnemonic is in `config.yaml`**. That is a real Bitcoin key
in a file on this machine, and the file is its only backup. This is the shipped
default, as it is for Ergo.

`payments.COLD_WALLET` is optional here, as on every backend: set it and the excess over
`HOT_WALLET_LIMITS` is swept there; leave it empty and nothing is. It may be any address
valid on the configured network, segwit or legacy. Payers are sent to the node's own
wallet either way — the cold wallet is never where payments land.

### `core` — A bitcoind you trust with your wallet.

Bitcoin Core over JSON-RPC. Core signs, broadcasts, counts confirmations and keeps the
wallet, so `nodo` holds no key — but the node has to be one you would hand your wallet
to. `RPC_URL` is a URL, so it may be **remote**: your own machine over a LAN or a VPN.
Not somebody else's public node.

Back up **bitcoind's wallet**, not `config.yaml`. This is the one backend for which
`nodo` neither generates nor stores a seed.

### `service` — Core's signing, without running a bitcoind yourself

The same Bitcoin Core, run by **this node** as a [core service](#running-your-own-node),
with its wallet derived from the mnemonic the node holds. It signs like `core` and asks
nothing of you: you back up one phrase, the way you already do for Ergo, and the node
brings the rest up at boot. It is also the answer for a node that wants a full node's
view of the chain instead of trusting an explorer's.

It uses the same `WALLET_MNEMONIC` and the same BIP-84 account as `explorer`, so the
words mean the same wallet to any standard tool.

### How this compares to Ergo

Ergo's posture is `ledgers.ergo.NODE_URL` defaulting to somebody else's public node with
the wallet mnemonic in `config.yaml`, so the node runs no Ergo infrastructure *and* can
both send and receive. `explorer` is the same arrangement: the signing is local, the
public server only answers questions and relays. `service` is the variant for an
operator who would rather not trust one.

No backend needs a JVM, so a node that will not run one can be paid in BTC even though
it cannot be paid in ERG.

## Running your own node

`BACKEND: service` launches the `bitcoin-node` core service — a bitcoind image whose
wallet is derived from the mnemonic below — and talks to it exactly as it talks to any
other Core. Its source is
[`celaut-basics/bitcoin-node`](https://github.com/celaut-basics/bitcoin-node), built for
**linux/arm64**, the kind of board a node lives on; another architecture needs a build
for it.

The id in `core_services` is a **content hash**, so it comes from packing that source
(`nodo pack .` prints it), not from the repository: what runs is the image, and the id is
what says which one. That is also what makes the service auditable — the words that hold
the money are turned into a key by 200 lines of standard library you can read, checked
against the published BIP-39 and BIP-32 vectors, and the service refuses to serve a
wallet whose master fingerprint is not the one those words derive.

```yaml
core_services:
  bitcoin-node: "<the published service id>"

ledgers:
  bitcoin:
    BACKEND: service
    WALLET_MNEMONIC: ""              # filled in on the next load; paste your own to reuse one
    WALLET_PASSPHRASE: ""            # optional BIP-39 passphrase
    RPC_USER: "nodo"                 # what nodo and the service authenticate with
    RPC_PASSWORD: "<something long>"
    WALLET_NAME: "nodo"
    PRUNE_MIB: 10000                 # 0 keeps the whole chain and builds a txindex
```

All of these are checked at startup, because each one missing gives a node that boots,
advertises Bitcoin, and then cannot settle a payment — a failure that would otherwise
surface as a payout that silently did not happen.

**The environment the service reads.** One table, and it is the contract between this
repo and the published image (`contracts/bitcoin/node_service.py:ENVIRONMENT`):

| env | from | |
|---|---|---|
| `BITCOIN_MNEMONIC` | `WALLET_MNEMONIC` | required |
| `BITCOIN_RPC_USER` / `BITCOIN_RPC_PASSWORD` | `RPC_USER` / `RPC_PASSWORD` | required |
| `BITCOIN_NETWORK` | `NETWORK` | |
| `BITCOIN_WALLET_NAME` | `WALLET_NAME` | |
| `BITCOIN_PRUNE` | `PRUNE_MIB` | |
| `BITCOIN_MNEMONIC_PASSPHRASE` | `WALLET_PASSPHRASE` | optional; unset ≠ empty |

**The derivation is the service's contract, and it is the ordinary one**: `m/84'/0'/0'`
on mainnet, `m/84'/1'/0'` on the test networks, P2WPKH — BIP-84. Any standard wallet
opens the same funds from the same words. nodo derives nothing itself: it hands over the
mnemonic and asks Core for an address, like every other `core` deployment.

**Pruning, and what it costs.** `PRUNE_MIB: 0` keeps the whole chain (~700 GB) and builds
a `txindex`; anything else prunes to about that size, which is what makes this runnable
on a small board. Core's own floor is 550 MiB. A pruned node imports the wallet as *new*,
so it sees only payments made from then on: **a mnemonic that already has history needs
a full node to rescan**, or a rescan done elsewhere. Generate a fresh one and there is
nothing to rescan.

**Where the secret is, said plainly.** The mnemonic lives in `config.yaml` and is handed
to the instance in its environment. The node records how each instance was launched, and
that record redacts it — the key's *name* is kept, its value is not — so the wallet does
not end up in the database as well. It is never sent to a peer, never logged, and never
leaves this machine.

**Attaching versus launching.** The payment path only ever *attaches* to a running
instance; a service download there would hold a payment for as long as it takes. The
launch happens at boot and on the periodic payment tick, which is also what brings the
service back if it died.

## Configuration

```yaml
ledgers:
  bitcoin:
    tags: [ bitcoin ]
    NETWORK: mainnet                 # mainnet | testnet | signet | regtest
    BACKEND: explorer                # explorer | core | service
    EXPLORER_URL: "https://blockstream.info/api"
    WALLET_MNEMONIC: ""              # explorer / service: generated on first load
    WALLET_PASSPHRASE: ""            # optional BIP-39 passphrase
    RPC_URL: "http://127.0.0.1:8332"        # BACKEND: core only
    RPC_COOKIE_PATH: "~/.bitcoin/.cookie"   # or RPC_USER / RPC_PASSWORD
    WALLET_NAME: "nodo"
    payments:
      MU_PER_SATOSHI: 1400000        # $0.50/ERG, $70,000/BTC -- set your own, see below
      MIN_CONFIRMATIONS: 1           # also declared to payers as payment.min_confirmations
      TARGET_CONF: 6
      MAX_FEE_RATE_SAT_VB: 100
      HOT_WALLET_LIMITS: "0.05"
      COLD_WALLET: ""                # the sweep target; optional
      COLD_WALLET_MIN_TRANSFER: "0.01"
      MAX_FEE_OVERHEAD: 0.25
```

`NETWORK` selects the ledger. The local name of the ledger is `bitcoin-` and the network:
`bitcoin-mainnet`, `bitcoin-testnet`, `bitcoin-signet` or `bitcoin-regtest`. Each network
is a different ledger. A node on regtest and a node on mainnet do not match, and do not
pay each other. The name is the name of the file of the ledger. The `formal` of the ledger
decides, never a tag: the database keys each payment contract by the hash of the `formal`,
and a ledger with no `formal` is not stored. When you change `NETWORK`, the node does not
announce or pay through a contract of the old network: it reads only the rows of the
network it is on now. The config block stays `ledgers.bitcoin`, and `nodo pay --ledger`
stays `bitcoin`.

There is no receiving-address setting. On `core` and `service` the address lives in
Core's wallet under the label `nodo`, and that label is how it is found again; on
`explorer` it is derived from the mnemonic and is the same on every call. Nothing about
it is written into `config.yaml`.

The cookie is preferred and is what Core writes on every start, so the ordinary setup
keeps no credential in `config.yaml` at all. `RPC_USER` / `RPC_PASSWORD` are the
fallback. The RPC password is never written to a log, a URL or an error message.

### `MU_PER_SATOSHI`: change it to your own market

The shipped value is `1400000`, and leaving it empty is a working state: **the node
simply does not offer Bitcoin.**

MU is `nodo`'s unit of account and has no intrinsic value; each payment contract says
what one MU is worth in its own money. A satoshi and a nanoERG are about **six orders of
magnitude apart**, so copying Ergo's `MU_PER_NANOERG: 1` by analogy would sell an hour
of compute for roughly a millionth of its price. That is the exact failure
[`PRICING.md`](PRICING.md) exists to prevent, and the one the old gas model shipped
with.

The shipped value is worked out like this:

```
MU_PER_SATOSHI = MU_PER_NANOERG × (value of one satoshi / value of one nanoERG)
```

At $0.50/ERG and $70,000/BTC with `MU_PER_NANOERG: 1`, one satoshi is $0.0007 and one
nanoERG is $0.0000000005, so `MU_PER_SATOSHI` is `1400000`. That is an example, not a
quoted price: change it to your own market, and keep it in step if you change
`MU_PER_NANOERG`. The node warns at startup if you set it to `1`, because 1 is
`MU_PER_NANOERG`'s value and copying it is the specific mistake worth naming.

While it is empty: the contract is not registered, nothing is advertised to peers, `btc`
is not offered as a display unit, and `nodo donations` shows no Bitcoin block. Nothing
half-works.

## How a payment is tied to its deposit

Ergo writes the deposit token into register `R4` of the box it pays. Bitcoin has no
register, so `nodo` uses the literal translation: **one static receiving address, plus an
`OP_RETURN` output carrying the token.**

- The advertised `script` xattr is one fixed `scriptPubKey` — the bytes, never a
  human-readable address, exactly as Ergo advertises propositionBytes.
- On `core` and `service` the receiving address is **asked of Core**, every time, under
  the label `nodo` — Core is the only thing that knows which addresses its wallet
  watches, and an address it does not watch is one whose payments it will not report and
  whose output it cannot spend. The answer is cached in
  `__cache__/bitcoind_receive_address`, so a node whose bitcoind is down still knows what
  it advertised and can still check an incoming payment against it. The cache is
  rewritten whenever Core's answer changes, and once every 20 reads otherwise. On
  `explorer` the address is **derived** from the mnemonic, so there is nothing to ask.
- Exactly one address is ever minted, by `init()`, and only for a wallet that has none
  under the label. No other caller may mint: an address minted on the receiving path
  would be one no payer was ever told about.
- It costs ~43 extra vB and reuses one address. That is the same privacy posture Ergo
  already has here.

The alternative — an xpub advertised, one derived address per deposit — is better for
privacy and cheaper, but it publishes that account's whole receiving history to every
peer that reads `GetPeerInfo`. Not in this version.

### Validation, and what "at least" means

A payment is accepted when a transaction with at least `MIN_CONFIRMATIONS`
confirmations carries the deposit token in an `OP_RETURN` and pays **at least** the
expected amount to this node's script. The number is in this node's ledger declaration
(see [The payer knows the number](#the-payer-knows-the-number)).

At least, not exactly: the payer converts our MU figure from its own scale and has to
round down to a whole MU of ours, so a correct payment routinely carries a little more
than the credit it asks for. Demanding equality would reject payments with the money
already on-chain. Anything extra is simply kept — the same rule Ergo applies to an
overpayment.

**No transaction index is needed, and none of these reads asks for one.** Every
transaction the validator looks at pays an address of this node's own wallet, so it is
read with `gettransaction` rather than `getrawtransaction` — which Core answers from the
mempool and otherwise only under `-txindex=1` or when given the block. Since the payer
waits for confirmations before saying anything, the transaction has always left the
mempool by the time it is validated, and the wrong RPC would answer "not found" for
precisely the payments that did arrive.

The two reads behind that answer are deliberately unwilling to conclude "no payment":
address history is walked to the end rather than one page deep, and a transaction that
carries the token but pays too little does not settle the question either, because the
same token can appear in more than one confirmed transaction. Whatever cannot be read
leaves the verdict open rather than closing it — the money is already in this node's
wallet, so answering "nothing arrived" would keep somebody else's BTC and credit them
nothing, and nothing revisits that answer later.

## Confirmations, and the two Ergo-shaped constants around them

The payer waits, exactly as it does on Ergo: `process_payment` polls until the
**payee's** number of confirmations and only then tells the peer. The receiver therefore
validates something already final and answers accepted-or-rejected in one call, with no
intermediate deposit-token state. That also disposes of RBF for free — a confirmed
transaction cannot be replaced — leaving only a shallow reorg, which is what
`MIN_CONFIRMATIONS` is the knob for. A transaction Core reports with *negative*
confirmations has been replaced or reorged out; that is not "not yet", and `nodo` stops
rather than polling until the deposit token expires.

### The payer knows the number

The Bitcoin part of the ledger declaration states
`payment.min_confirmations=<MIN_CONFIRMATIONS>` (#626). A payer waits for that number
before it calls `Payable`:

- **A wallet or an app** reads it from the node's `GetPeerInfo` (chatui does, and waits
  for 6, never more than 36, for a node that does not give it).
- **Another nodo** reads it from the payee's announcement it stored, and
  `process_payment` (and the resume of a payment after a restart) waits for it — not
  for its own `MIN_CONFIRMATIONS`. Before #626 a payer waited for its own number, so a
  payee that needs more refused the payment with the money already paid. A payee that
  does not state the number (a node from before #626) gets the payer's own number, as
  before.

`payment.min_confirmations` and `payment.too_early` are **payee parameters**: each payee
selects them for itself, so they are not part of what two nodes must agree on.
`payment.too_early` states the rule of the next section: a `Payable` that comes before
the number keeps the deposit token pending and answers "not confirmed yet". Two nodes that wait for different
numbers still declare the same ledger — the comparison
(`ledger_descriptors.same_payment_ledger`) leaves these two lines out and compares every
other line byte for byte, as before. A node whose declaration does not have the lines
(from before #626) matches too. A payee contract that states a number a payer cannot
wait for — not an integer, below 1, or above 36 (six hours of blocks, the deposit
token's lifetime) — is not stored, so this node never pays it.

### Too early is "not yet", not "no"

When `Payable` comes before the transaction has `MIN_CONFIRMATIONS`, the deposit token
is **not** rejected (#626). If a transaction carries the token and pays at least the
amount, but has fewer confirmations (the mempool included), the node:

- keeps the deposit token `pending`, records no payment and credits nothing;
- answers `Payable` with gRPC `FAILED_PRECONDITION` and a message that starts with
  `Payment not confirmed yet`, with the confirmations it has and the number it needs.

The payer calls `Payable` again, with the same deposit token, before the token expires
(six hours). A nodo payer does this itself: a "not confirmed yet" answer is not a failed
attempt and costs the peer no reputation; it asks again every 60 s, up to 20 times
(about two blocks), which covers a payee whose view of the chain is a block behind.

What is still "no", and rejects the token as before: no transaction carries the token,
or the transaction pays too little (more confirmations will not make it pay more), or it
was replaced. Before #626 a `Payable` that came too early was also "no": the token was
rejected for good and the BTC stayed with the node, with no credit for anybody.

What is genuinely different is only how *long* the wait is, and that broke two constants
sized for Ergo:

- **The deposit-token deadline.** One hour is generous on Ergo and short enough on
  Bitcoin to expire an honest payer's token before their transaction confirms. This
  contract declares six hours, and the node takes the **maximum** across the payment
  systems it offers. A token is issued before the payer has chosen a system — the row
  has no contract on it — so there is one deadline, and it has to be long enough for the
  slowest chain someone might pay on. Too short refuses money that is already on-chain;
  too long only delays this node's own sweep.
- **The sweep pause.** Ergo's validator needs the paid box still *unspent*, so no sweep
  may run while a deposit is in flight. Bitcoin proves payment from a confirmed
  transaction, so it needs no pause — and must not be given one, since its confirmations
  routinely take longer than that wait is bounded by. Contracts declare this
  (`needs_unspent_proof`), and the ones that do not need it run their tick regardless.

## Fees

Bitcoin's fee is a market price, not a constant, so this contract's floors move:
`settlement_floors_mu()` reports `estimatesmartfee(TARGET_CONF) × 184 vB` and the
network's dust threshold, read per call and never cached.

`MAX_FEE_RATE_SAT_VB` is a ceiling, and above it a payment is **refused rather than
clamped**. A transaction built below the market rate does not fail — it sits unconfirmed
until its deposit token expires, which is worse than not sending it. Raise the ceiling
or wait for fees to fall.

Because the floors move, reading them can fail — an unreachable node, or a rate above
that ceiling — and sizing a deposit is on the manager's path. A failure there costs that
peer its top-up for that tick and says so in the log; it never propagates, because the
manager thread also bills instances, sweeps and pays donations, and it has no supervisor
to restart it.

## Paying a peer

```
nodo pay <peer_id> <amount> --ledger bitcoin
```

The amount is in BTC, whatever `ui.DISPLAY_UNIT` says: what moves is an on-chain
transfer, and the ledger denominates it. `--ledger` is only required when this node
offers more than one payment system — and then it is required, because two systems are
two currencies and guessing would move money on a chain nobody named.

**A named ledger is where the payment settles, or it does not happen.** The amount was
read in that ledger's unit and checked against that ledger's floors and wallet, so
carrying it to another chain would move a figure typed in one currency over a different
one. A peer that does not share the named system is a clean refusal naming what it does
offer, never a quiet fall back to the other chain.

Where **no** ledger is named — the automatic refill, `nodo increase_peer_deposit` — the
choice is decided by **funding**: `nodo` walks the systems it shares with the peer and
uses the first one whose wallet can cover the amount. So a node holding ERG and no BTC
tops up a peer that accepts both in ERG, with no setting to that effect.

## Cold storage

Same shape as Ergo's, in integer satoshi:

```
excess = balance - HOT_WALLET_LIMITS - fee
```

swept only when it is at least `COLD_WALLET_MIN_TRANSFER` **and** above the dust
threshold, with the fee taken out of the swept amount so the hot limit is retained
whatever the transaction weighs. `COLD_WALLET` must be a valid address **for the
configured network** — an address valid on another one is refused, because sweeping
savings to it would send funds nobody on this chain can spend. The check is bech32/base58check arithmetic and needs no
node, so a node that cannot reach `bitcoind` still refuses a typo.

## Donations

**The lists are Ergo's lists.** `DONATION_WALLETS` and `DONATION_CREDIT_WALLETS` take
`{ address, weight }` entries here too, read by the same code and checked by the same
validator (against Bitcoin's addresses for the configured network). Both ship with the
project's Bitcoin address at weight 1.0, as Ergo's do.

**Half the circuit, and the half that costs money.** Bitcoin *pays* donations exactly as
[`DONATIONS.md`](DONATIONS.md) describes: it declares its own percentage, its own minimum
payout and its own wallet lists, accrues its debt in satoshi, and pays it on this
contract's tick against this contract's floors. A debt in BTC is not a debt in ERG and is
never paid out of it. Each funded wallet's share is a share of everything this node has
ever earned in BTC, and what has reached it is on `nodo donations`.

**It does not yet *count* them.** The other half of that circuit reads a chain for
donations other peers paid, and that needs a Bitcoin scanner --
`contracts/bitcoin/donation_scan.py`, answering the five calls the indexer makes, which
`contracts/ergo/donation_scan.py` answers for Ergo. There is none, so
`envs.donation_scanners()` has no Bitcoin entry, no peer's BTC donation is ever indexed,
and `DONATION_CREDIT_WALLETS` on this ledger credits nobody.

That asymmetry is worth knowing before setting a Bitcoin percentage above zero: what
makes donating worth anything is that *other* nodes weigh it when they route work. They
weigh what they can read, and a node whose peers only scan Ergo reads nothing on
Bitcoin. Donating in BTC today is a transfer, not a position in anybody's routing.

## What is not here

- **Reputation stays on Ergo.** A node's identity key is not an Ergo wallet key either;
  proofs are Ergo boxes. A node can accept BTC and publish reputation on Ergo, or accept
  BTC and publish none.
- **Counting donations paid on Bitcoin**, above: paying works, indexing what others
  paid needs a scanner that is not written.
- **Lightning**. It is a separate payment contract with its own rate and it slots into
  the same registry.
- **Anything but one P2WPKH key.** `explorer` builds and signs transactions for a single
  native-segwit address — no other script types, no multisig, no taproot spends, no
  coin control, no fee bumping. It spends confirmed outputs only, so a payment made
  right after another waits for the first to confirm. Those are Core's job, which is
  what `core` and `service` are for.
- **Per-deposit derived addresses**, above.

## See also

- [`ERGO.md`](ERGO.md) — the other payment system, and the single-wallet model.
- [`PRICING.md`](PRICING.md) — MU, what one is worth, and how a quote is built.
- [`CONFIG.md`](CONFIG.md) — every key.
- [`DONATIONS.md`](DONATIONS.md) — the donation circuit this contract ships.
