# Nodo operations console

`nodo tui` opens a terminal operations console for a running nodo installation. It reads the
same `config.yaml`, SQLite database, registries, Cloud Hypervisor cgroups, logs, and wallet
status used by the node. Paths are resolved from `config.yaml`; they are not hard-coded to a
particular installation directory.

## Know Your Assumptions, once

The first time `nodo tui` runs on an installation that has never accepted the KyA, it
opens on [`docs/KyA.md`](../../../docs/KyA.md) and nothing else: no page shortcut, no
mouse event and no `Tab` reaches the interface behind it. `y` accepts, `n` (or `Esc`,
or `q`) declines and **exits** — the KyA is what running the node is conditional on,
so there is no dismissing it (issue #395).

It is the same question, the same criterion and the same marker the CLI uses
(`src/commands/onboarding.py`): acceptance is recorded in `storage/.acceptedkya`, so an
operator who accepted at a shell prompt is never asked again here, and accepting here
means `nodo` does not ask either. Before this, an operator whose first command was
`nodo tui` was never asked at all.

Two deliberate non-refusals, both matching the CLI. A **missing `docs/KyA.md`** is a
broken install rather than a reason to refuse: the overlay says which file it could not
read, restates the substance, and still takes an answer. A **marker that cannot be
written** is not fatal either: the operator is told, and the question is asked again
next start. Refusing to start over a dotfile would turn a full `storage/` into a node
nobody can look at.

## Choose a profile, once

After the KyA, the first start of `nodo tui` shows the profile deck. The deck is a
full-modal picker in a retro cyberpunk style. It shows one card for each profile, and
the cards are in the order of the dial, from the most closed to the most open.

Each card has a character on the left and the data of the profile on the right:

- The name, the class and a short line of the character.
- What the profile is for (the `blurb` of the profile).
- Five bars: EXPOSURE, INCOME, OPENNESS, ISOLATION and RISK, from 0 to 5.
- Three or four key traits, for example "Tunnel only: no direct exposure".
- How many keys of `config.yaml` would change.

The bars are not typed in. `src/profile_deck.rs` computes them from the `writes` of the
profile, and a test pins the values of the profiles. If a profile changes and a
bar moves, the test fails and the change is made on purpose.

| Input | Action |
|---|---|
| `←` `→`, `↑` `↓`, `h` `l`, `Tab`, `Shift+Tab` | Previous or next card. The cards wrap. |
| `1`…`9`, `Home`, `End` | Go to a card |
| `Enter` | Choose the profile. The deck shows the list of changes in a panel over the card (see below). |
| `Esc`, `q`, `s` | Skip. The skip button is always on screen. |
| Click on an arrow or a dot | Previous card, next card, or go to that card |
| Click on the card or on `JACK IN` | Choose the profile, and show the list of changes |
| Click on `SKIP` | Skip |
| Mouse wheel | Previous or next card |

The cards slide to the left or to the right in 200 ms. During a slide the screen
redraws about 30 times each second. At rest the loop waits as long as before.

The deck needs a terminal of at least 80 columns and 26 rows. On a smaller terminal
the TUI shows the plain list of profiles, with the same keys. On a terminal of 34 rows
or more, the character is drawn at double size.

Colours: the deck uses 24-bit colour when `COLORTERM` says `truecolor` or `24bit`. If
not, it uses the nearest colour of the 256-colour palette. If `NO_COLOR` is set, it uses
greys only. The text is the same in all three modes.

The deck does not write the configuration itself. `Enter` or a click shows the same
list of changes as the `p` key on Policies, and the same transaction applies them (see
[Applying a change](#applying-a-change)).

The list of changes stays in the style of the deck. It is a panel over the card, in the
colour of the character, with the buttons `Y · APPLY AND RESTART` and `N · BACK`. `y`,
`n`, `Esc`, a click on a button and the mouse wheel work there. `n` and `Esc` go back to
the deck with the same card open, so you can try another profile. On a terminal too
small for the deck, the list of changes is the plain text popup.

The answer is recorded in `storage/.profilepicked`, an empty file like `.acceptedkya`.
The marker is written when you choose a profile, before the list of changes, and when
you skip. If you close the TUI before you answer, the deck shows again at the next
start. A marker that cannot be written is not fatal: the TUI tells you, and the deck
shows again at the next start. An installation that accepted the KyA before this
feature sees the deck once.

`p` on Policies opens the same deck. So does a click on the `CHANGE PROFILE · p` button, at the right end of the first row of that page. The button is filled in the accent colour. On a narrow terminal it shortens to `PROFILE · p`, and the summary on the left is clipped before the button is. In the deck from Policies, `Esc` closes it and writes no marker.

The design and the plan are in
[`docs/proposals/profile-deck.md`](../../../docs/proposals/profile-deck.md).

## Pages

The tab bar is **two rows**. The top row is the eight groups — where the node stands,
what is running here, what it can run, who it deals with, what it earned, what it logged, everything that
*writes*, and the node's own documentation. The second row is the pages of whichever
group is open, and only those:

```
┌ NODO   operations console  running ────────────────────────────────┐
│ OVERVIEW │ WORKLOAD │ CATALOG │ NETWORK │ EARNINGS │ LOGS │ SETTINGS │ DOCS │
└────────────────────────────────────────────────────────┘
 POLICIES │ PRICING │ SCHEDULE │ ENERGY │ ALL
```

The bands existed before this as a heavier `┃` rule inside a single row of twelve
tabs. That marked where each band began without reducing what had to be read: twelve
titles were still twelve titles on screen at once, and at 80 columns the last of them
was cut off — which is a page that cannot be clicked. Five labels, and a second row
never longer than five titles, is the same information at a third of the width.

A group is labelled by what it *is*, not by its first page. `INSTANCES` is not what
`WORKLOAD` means, and a group named after its first member would send somebody looking
for PACKS past a label that appears to be about instances. A group holding one page
(OVERVIEW, LOGS, DOCS) draws no second row at all (EARNINGS holds Earnings, Ledger, Receipts and Claims) — a row containing a single
already-selected title says nothing and costs the page below it a line.

| Page | Purpose |
|---|---|
| **Overview** | A status bar (state, version, peer/client/instance counts, power) when the terminal has a spare row; the cards are weighted — NODE, WALLETS and HOST CAPACITY rounded and accented, EARNINGS/SCHEDULE/ENERGY unboxed summaries — with meters for disk and instance memory, and a sparkline of hourly peak power. Node status/version/address, host CPU and RAM, current and reserved instance resources, disk usage, nodo storage size, peer/client counts, service count, reputation proof, and wallet balances — plus compact summaries of what this node has earned, the hours it works, and what it costs to run. The ENERGY summary adds what today has drawn and cost so far, and the worst hour of the last two days, once a sample has landed. An `ACTION REQUIRED` banner appears above everything when the gateway port needs opening or Java is missing, and takes no space at all when there is nothing to say. |
| **Instances** | Running instances with service, endpoint, virtualizer, balance, and what each one is *using* rather than only what it was allocated: live CPU%, memory used against its limit, and network rates. The detail card adds the vCPU allowance the CPU% is measured against, cumulative disk and network totals, the disk allocation, and how many tunnels reach the instance; a table under the card lists them (listen, slot, id, via, age), the relationship `nodo tunnels --instance <id>` prints. `t` opens a new tunnel to the selected instance: type the slot (and optionally `--listen <port>`, `--udp`, `--host`, `--peer`, `--idle`), confirm the y/N that states the fee (each connection spends `pricing.TUNNEL_OPEN_MU` of the instance's balance), and it runs `nodo tunnel <instance> <slot> … --detach`. |
| **Tunnels** | The `nodo tunnel` processes running on this host — opened here, from INSTANCES, or in any shell — read from the registry each one keeps under `<main.STORAGE>/tunnels/` while it runs: where it listens, the slot and instance token it reaches, through which node, its pid and age; the card adds the gateway, its log file, the fee each connection spends, and whether the node reopens it after a restart (detached tunnels are, until closed on purpose). `n` opens one (`<instance> <slot> [flags]`, then the same fee y/N), `d` closes the selected one after a confirmation (`nodo tunnel_close`), and `i` shows it with the tail of its log. Under the card, the INBOUND table lists the `ServiceTunnel` streams this node is relaying for others (caller, instance, slot, protocol, bytes in/out, age) from the daemon's `inbound.snapshot` — `nodo tunnels --inbound`; it is list-only. |
| **Packs** | The `nodo pack` runs on this host, current and recent — started here, from SERVICES, or in any shell — read from the records each pack keeps under `<main.STORAGE>/packs/`: source (a folder or an https git URL), status (`queued`, `running`, `done`, `failed`, `cancelled`), the stage a running one is at or the service id / error it ended with, age and duration. The card adds the packer (this host's rootless builder or a packer service), the pid, the last line of its log and the log file. `n` (or `p` on SERVICES) opens a prompt for a folder or an `https://…git[#subdir]` URL: it says under the line what will be packed or why it can't be (missing folder, `http://`, ssh URLs), Tab completes folder names (relative ones from the shell `nodo tui` was started in), and Enter runs `nodo pack <source> --detach --json` and switches to PACKS. `c` cancels the selected running pack after a y/N (`nodo pack_cancel`), `i` shows the record with the tail of its log (`nodo packs <id>`). A pack whose process vanished without finishing is shown as failed. |
| **Services** | Locally available services, metadata tag, content ID, stored size, and execution action. The detail card carries the service's reputation — accumulated over every instance of it that has run here, since an instance is gone minutes after it misbehaves — and the events behind it. |
| **Peers** | Who we talk to: endpoints, our balance with each, reputation, and the payment contracts and rates a peer declares. The detail card adds every payment we have made to the selected peer — including one broadcast that the peer never acknowledged — and the reputation events behind its score, each with the reason that produced it. Peers can be connected (`c`), forgotten (`d`) and all re-fetched from the network (`r` or the ⟳ button, after a confirmation) from here. |
| **Clients** | Who pays us: balance, last usage, and whether the client is metered at all. The detail card lists what it has paid, the deposit tokens it holds and what became of them, and the instances it started here. A client cannot be resolved to a peer and the page does not pretend otherwise (see issue #178). Balance can be credited/debited with `+`/`-`. |
| **Chat** | Free-text conversations (issue #431), for coordinating when something is wrong outside any service execution. There is one kind of conversation, named `client_id#number` (the ref). A client always opens it against a node, and it lives on that node. The sidebar lists both kinds in one list, grouped by peer: `→` is a conversation this node opened as a client of the peer (a local mirror), `←` is one that a client of this node opened with it. A client with no peer goes in the last group, shown as `@client`. `◆` marks a conversation that waits for an answer from this node. `◇` marks one that waits for the other node. The right pane is the selected conversation's messages. `o` opens a new conversation: pick the peer, type the topic (always required), write the first message. Each run opens a new conversation. Enter replies in the selected one (`nodo chat_reply <ref>`, for both kinds); `c`/`R` close and reopen it by ref — closing is local bookkeeping only, and reversible, so neither asks for confirmation. Reading is direct from the view `chat_threads` and the table `chat_messages`; writing goes through `nodo chat_open`/`chat_reply`/`chat_close`/`chat_reopen`, the same commands the CLI uses. |
| **Earnings** | What this node earned by being up, in both currencies it earns in, each drawn as the kind of quantity it is: money per payment network over the last day/week/month/year, because money is a flow; and what the network stakes on this node as a standing, with the ERG sunk behind it, because a chain that re-dates an opinion whenever its proof republishes cannot say when reputation was earned. Underneath, every proof that has staked something on this node. |
| **Ledger** | The balance statement of every account this node keeps (clients, its own instances, instances delegated to peers), from `nodo statement --json`: kind, label, live or dead, balance in MU, head seq, rows and the service id. `Enter` opens an account's movements, 100 rows a page (`m` loads the next page). The line above them is the verdict on the signed hash chain: `chain OK`, `OK from the first row held`, or `chain BROKEN at seq N: <problem>` in the error colour — a broken chain is serious. `f` cycles the kind of movement (all, tunnel, maintenance, refund, stop, …), `d` expands the selected row's detail field by field. A `tunnel` row that closes a stream moves 0 MU and anchors a signed execution receipt: it is drawn bold in the accent colour with the short digest of that receipt. Hashes are shown as their first 12 hex characters. If the command fails, the page says why. |
| **Receipts** | Two blocks. HOPS (`nodo receipt hops --json`): each instance delegated to a peer, with the last execution receipt that peer signed for it — kind, session, MU charged, `valid` or `NOT VALID` (error colour, the first problem on the detail card) — and when its tunnel last worked and last failed. FAULTS (`nodo statement faults --json`): faults found in peers' statements; `statement_contradicts_receipt`, `killed_with_mu`, `statement_inconsistent` and `maintenance_while_unreachable` are highlighted. `↑`/`↓` select a hop, `r` re-reads both. |
| **Claims** | The claims of synonym and of subset between descriptors, from `nodo claims list --json`: the three tables with the same columns as the CLI. CLAIMS (remote id, kind, local id, trust, reputation, date; a `root` claim is highlighted), the BASIS that each proof of a derived claim needs, and the SOURCES of each claim (`operator`, `opinion`, `derivation`, `service`). The card shows the full ids and the sources of the selected claim. `a` marks a claim as `root`: type `<remote_id> <local_id> <kind> [note]` and Enter runs `nodo claims accept`. `d` removes the `operator` source of the selected claim after a y/N, with `nodo claims remove`. The page never writes the tables: the cascade of the basis is in Python. `↑`/`↓` select a claim, `r` re-reads. |
| **Policies** | The node's policies as a set of named decisions, laid out as a cell: what it lets in, what work it takes, what it says to the network, what it distrusts, how it charges, and what it keeps. One row is one decision, and moving it writes every key that decision spans. Postures ("just me", "cautious renter", …) apply a whole set at once, and the page says which one this node is closest to. |
| **Pricing** | What this node charges, per resource, as vertical bars you can nudge. Recurring and one-off prices are charted apart because their magnitudes are unrelated. Beside them: the display unit, what one MU is worth on the ledger, the scarcity ceiling, and a worked hourly example. |
| **Energy** | The `energy:` block — whether the node measures its own electricity, what a kWh costs, the idle/load coefficients of the fallback model, and the five places a real reading can come from (metering plug, IPMI, hwmon, NVML, RAPL). Every one of these keys is editable on All too; what this page adds is the paragraph beside each one, which is the part a YAML tree cannot show. `IDLE_WATTS` has to be *measured with a plug-in meter* rather than guessed, and NVML *adds* to a partial reading where every other source replaces it — neither is guessable from the key name, and both change what the number on Overview means. Below the three config sections, a HISTORY chart folds `energy_consumption` into local hours over the last month: peak watts per hour and cost per hour (once a tariff is set) for as much of that as the terminal is wide, the peak and total of exactly that window underneath, and — at three horizons, today/7d/30d — the median hour's cost, so a handful of spike hours cannot stand in for what a typical hour actually costs. Informational throughout: energy never feeds MU pricing (issue #258). |
| **Schedule** | The hours this node takes work in (`activity_window`), drawn as the day it is: every configured window's open stretch as its own run of blocks, a marker at the current hour, and what closing time does to work already running. Underneath, on the same axis, a month of demand folded onto the 24 hours of a clock — peak instances held, and the work refused because the schedule was shut. A night shift and a weekday lunch break are two windows, added and removed with `a`/`d` (or a click), each edited by moving an edge rather than by typing a time, so an unusable hour cannot be expressed. Every element answers the mouse as well as the keyboard: click an edge to select it, `[x]` to remove a window, `+ add window`, or the on/off and closing-time lines to toggle them. |
| **All** | Every scalar or empty collection in `config.yaml`, including values inside lists. Values retain their YAML type when edited, and list elements can be added and removed. |
| **Logs** | Tail of `storage/app.log` beside commands/actions launched from the TUI. `/` filters the node log lines by text (ignores case); `x` clears the filter. |
| **Docs** | This installation's `docs/` folder, read in place: an index of every Markdown page (subfolders included) beside the selected page rendered to the pane's width, with search, and links between pages that can be followed and walked back. See [Docs](#docs). |
| **Offer** | What this node tells other peers about itself, what it agrees to run, and the contract that gives both their meaning. It joins the output of `nodo offer --json` with the files of `contract/`. See [Offer](#offer). |

## Money

Amounts are stored in **MU**, the node's unit of account, and rendered in whatever
`ui.DISPLAY_UNIT` says (ERG by default). The TUI reads the catalogue database directly, so it
resolves the display unit, the ledger rate (`ledgers.ergo.payments.MU_PER_NANOERG`) and the
price vector from `config.yaml` itself — the same three settings the node uses, documented in
[`docs/PRICING.md`](../../../docs/PRICING.md). Formatting happens at draw time rather than at
read time, so changing the unit takes effect on the next frame.

The Ergo wallet card on Overview is the exception: it shows on-chain ERG from bare `nodo`, not
a node balance, and is never converted.

Prices written from the Pricing page go through the same transaction as every other
configuration change — see [Applying a change](#applying-a-change).

Ergo information is refreshed asynchronously through bare `nodo` every 60 seconds so JVM or
explorer latency cannot freeze the interface. Local database/system data refreshes every two
seconds; the recursive storage scan is limited to every 30 seconds.

## Earnings

Two halves, read from different places, refreshed at different speeds, and drawn as
different kinds of quantity — which is the point of the page.

**Money is a flow**, so it is windowed: what came in over the last day, week, month,
year and all time, per payment network. It comes from the `payments` table on the
ordinary two-second sweep. Only `direction = 'in'` and `status = 'accepted'` counts as
earned — a `rejected` row is a deposit this node could not validate, so no balance was
credited for it and nothing arrived. Refused deposits are named in the block title
instead of being folded into a total, and money paid *out* is not earnings at all. One
row per ledger tag rather than one total: a node paid over two networks holds two
balances in two places, and summing them would name a figure the operator cannot spend.
A payment whose row carries no ledger tag is still money, and appears as `unknown`. `0`
is a window the catalogue was read for and nothing arrived in — a measurement, not a gap.

**Reputation is a stock**, so it is not windowed at all, and the card says so rather
than leaving a gap where the money's windows are. The chain cannot date what it holds:
revising an opinion spends its box and writes a new one, and a nodo proof re-splits its
whole supply across its peers on **every** submission — one peer reaching
`LEDGER_REPUTATION_SUBMISSION_THRESHOLD` events is enough — so every date on that proof
resets together. A "reputation earned this week" column would therefore report how often
the other node republishes, sitting next to real money flows and reading like one. Each
opinion still shows the age of its own box in the table below, which is all that date
honestly supports.

What is reported instead is the standing and what backs it, from `nodo reputation
--json`, re-read every five minutes (and on `r`). It is a subprocess rather than a query
because the lookup goes to the Ergo explorer and a frame must never wait on the network;
it is *that* command rather than a second implementation because the arithmetic has to
agree with what every other reader of the same chain computes. See
[Reading the reputation held on a node](../../../docs/ERGO.md#reading-the-reputation-held-on-a-node).

A reputation figure is a **share of what the staking proof has assigned to opinions**,
not a token count and not a share of everything it minted. A proof parks the supply it
has not assigned in a box pointing at itself, and on mainnet that reserve is nearly all
of it — every live profile holds ~99,999,9xx of its 99,999,999 tokens there and spends
one token per opinion. Against the minted supply every real opinion in the system reads
0.000001%, the same figure for all of them; against the assigned supply, one token out
of the ninety-five a proof has deployed reads 1.05%. Raw token counts are not shown at
all: what "1 token" is worth depends entirely on how many that proof has assigned, so
the share is the only figure that means anything on its own (`nodo reputation` prints
the counts for anyone who wants to check the arithmetic).

Beside it, `Backed by` says what that share cost: the ERG burned into the publishing
proof, which the reputation contract makes unrecoverable even by its owner, apportioned
by the share committed here. Read together, because minting a proof is free — 100 % of a
proof sitting at the min-box value it needs to exist is backed by 0.001 ERG, and the
page has to be able to tell that from a proof somebody sacrificed 10 ERG into. It is
shown in ERG and never through `ui.DISPLAY_UNIT`: MU is what *this* node charges in, and
somebody else's sunk cost is not a balance of ours to denominate (the same line the
Overview wallet card draws).

What is staked for and what is staked against are separate rows, because a stake against
is not a smaller stake for. `—` means the chain has not been read; a failed read leaves
the previous figures in place with the reason beside them, rather than blanking the page.

This node's own proof is shown but excluded from the totals. A node vouching for itself
is not reputation, and an operator holding a proof that stakes everything on itself
would otherwise wonder where that stake went.

## Live instance usage

The Instances page reads each instance's usage from the same places `nodo observe` does, on
every two-second sweep: `cpu.stat`, `memory.current`/`memory.stat` and `io.stat` inside the instance's
cgroup (`<virtualizers.ch.CGROUPS_BASE_DIR>/nodo-ch/<id>`), and the byte counters of its tap
interface under `/sys/class/net`. The tap name is re-derived from the instance id rather than
stored, so it cannot drift from the one the virtualizer programmed. CPU% and the network rates
are deltas between consecutive sweeps, which is why they read `—` for one tick after an
instance appears.

Memory is the cgroup's raw `memory.current`, page cache included, like `nodo instances` and
`nodo observe`: an instance's figure is everything the VM takes from the host. Only the OVERVIEW
daemon figure (`nodo.service`'s own cgroup) is the **working set** -- `memory.current` minus the
`inactive_file` it reports in `memory.stat` (what `docker stats` and cAdvisor show) -- because the
daemon reads gigabytes of microVM rootfs images that would otherwise show up as reclaimable cache.

CPU% follows `nodo observe`'s convention: **cumulative core time, not normalised by the vCPU
count**, so an instance saturating two vCPUs reads `200%`. The detail card states the
allowance it is measured against — taken from the cgroup's `cpu.max`, the ceiling actually
being enforced, because the `cpu_period`/`cpu_quota` columns on `local_instances` are stored
as `0` — and the CPU cell turns amber once the instance is within a tenth of that allowance.

A figure reads `—` when it cannot be measured, never `0`: an idle instance and one we cannot
see into are different claims. Expect `—` for every live figure on a delegated instance (it
runs on another peer, so there is no local cgroup or tap), and for the disk read/write totals
whenever the `io` controller is not delegated to the instance's leaf cgroup, which is the
common case.

## Themes

`ui.THEME` in `config.yaml`, editable from the All page (it is a picker, not a
text field) or overridden for one run with `nodo tui --theme <name>` / `NODO_TUI_THEME`.
The flag exists so two themes can be compared without a config write and the node
restart that carries — a heavy price for looking at a colour.

| Theme | For |
|---|---|
| `dark` (default) | The palette this console had before themes existed: cyan accent on a black ground, in the colours the terminal names itself. `default` is an accepted spelling. |
| `ubuntu` | The Ubuntu terminal palette: aubergine `#300A24`, orange `#E95420`, and the standard Ubuntu ANSI set. `nodo` is installed by a bash script onto a Linux server, and the terminal that script ran in is overwhelmingly GNOME Terminal on Ubuntu — so this theme makes the console look like part of the machine it is administering rather than like an application dropped on top of it. |
| `light` | A pale terminal, where `DarkGray` on white is unreadable and white text is simply not there. The roles keep their hues — red still has to mean trouble — and only the two chosen against a dark background change. |
| `mono` | No hue at all. For a genuinely monochrome terminal, for an operator who cannot distinguish these hues, and for a screenshot that has to survive being printed. It is a constraint rather than an aesthetic: anything it cannot express is something the interface was saying with colour *alone*, which it should not be doing. |

Every colour drawn goes through `theme.rs`. The fields are named for the **role** a
colour plays (`good`, `warn`, `bad`, `muted`, `accent`) rather than for what it looks
like, so a theme is a set of answers rather than a lookup table — one that had to name
"the colour of the donations card" would need a new field for every widget ever added.
A test renders every page under every theme and fails if any cell paints a colour the
theme did not choose, which is what keeps that true as pages are added.

An unrecognised name falls back to the default rather than refusing to start: a
console that will not open because of a misspelt colour scheme is a console that
cannot be used to fix the misspelling.

## Controls

Navigation is two axes on two sets of keys, matching the two rows:

| Key | Action |
|---|---|
| `[` / `]` | Previous/next **group**, landing on its first page (both wrap) |
| `1`…`6` | Jump straight to a group, counted as the labels read on screen |
| `Tab` / `Shift+Tab` | Next/previous **page within the open group** (wraps inside it) |
| click | A group label opens that group; a page title on the second row opens that page |

`[`/`]` are the group keys everywhere **except Schedule**, which uses them to switch
which of its windows the arrows act on; `1`…`6` work there as they do everywhere. Tab
no longer walks all twelve pages: with the groups on their own row, a Tab that crossed
a boundary would silently re-highlight the top row while you were cycling the bottom
one. The group keys always land on a group's *first* page rather than the one last
visited there, so `]` twice then `[` twice returns you to where you started.

| Key | Action |
|---|---|
| `↑` / `↓` | Select table row, move through the All tree, or pick which edge of the working day the arrows move on Schedule |
| `→` / `←` | Enter/leave a All branch (see below), move between Policies sections, move the selected edge of the working day by 30 min on Schedule; ignored by the other pages |
| `r` | Force a refresh (on Earnings, re-reads the chain as well). On Peers, ask every peer again for its announcement and for our balance there (`nodo refresh_peers`) after a confirmation; the ⟳ button does the same |
| `c` | Connect a peer, from Peers; on Schedule, what closing time does (refuse / stop); on Packs, cancel the selected pack (`nodo pack_cancel`) |
| `R` | Chat: reopen the selected conversation |
| `a` | All: append an element to the selected list |
| `d` | Delete the selected service, forget the selected peer on Peers, close the selected tunnel on Tunnels, remove the selected All list element, or show how this node deviates from its closest profile on Policies |
| `k` | Kill the selected instance (`nodo kill`, which also closes the tunnels to it; the confirmation says how many) |
| `h` | Instances: hibernate the selected instance (`nodo hibernate`; asks first, VM stops and disk is kept) |
| `+` / `-` | Instances: increase / decrease the balance of the selected instance (amount modal, `nodo increase_deposit` / `decrease_deposit`); Clients: credit / debit |
| `t` | Instances: open a tunnel to the selected instance (`nodo tunnel … --detach`) |
| `g` | Instances: dependency tree / flat list |
| `i` | Service details, the selected tunnel with its log on Tunnels, or the selected pack with its log on Packs |
| `e` | Execute the selected service, or edit the selected All, Pricing, Policies or Energy value |
| `m` | Services: open the message of the selected service (see "Service message") |
| `p` | Policies: open the profile deck (the `CHANGE PROFILE` button does the same); Services: pack a folder or an https git URL (`nodo pack … --detach`) |
| `+` / `-` | Adjust peer reputation on Peers, the selected price by 10 % on Pricing, or open a credit/debit amount modal on Clients |
| `n` | Policies: the router steps (`nodo nat-guide`); Tunnels: open a new tunnel; Packs: pack a folder or an https git URL |
| `Tab` | In the pack prompt: complete the folder name being typed (elsewhere: next page) |
| `w` | Schedule: enforce the hours, or stop enforcing them |
| `/` | Filter All paths/values |
| `x` | Clear the All filter |
| `Enter` / `Space` | Expand/collapse the selected All section, move the selected Policies lever to its next position, apply the edited working day on Schedule, or edit the selected Energy key |
| `Enter` / `Esc` / `←` / `f` / `d` / `m` | Ledger: open the selected account, go back to the list (`Esc` first, then it quits), filter by kind of movement, expand the row's detail, load the next 100 movements |
| `Enter` / `Esc` | Save/cancel a modal. On Schedule, `Esc` gives up an unapplied edit before it gives up the interface: a second `Esc` still quits |
| `Ctrl+U` | Clear modal input |
| `q` or `Ctrl+C` | Exit |
| `y` / `n` | Answer the KyA gate on first run: accept, or decline and exit |
| `←` `→` / `Enter` / `Esc` | In the profile deck: previous or next card, choose, skip (see [Choose a profile, once](#choose-a-profile-once)) |

`d` on Peers runs `nodo disconnect <peer id>`, which drops the peer row together with
its addresses and contract instances. The peer is **forgotten, not banned**: it can
re-introduce itself, or be reconnected with `c`. Use it on a peer whose addresses went
stale — notably one that reinstalled and came back under a new identity key, since
`nodo connect` moves the address to the new peer_id and leaves the old row behind.

`+`/`-` on Clients opens an amount modal (typed in `ui.DISPLAY_UNIT`, same as the balance
column) and, on `Enter`, runs `nodo credit_client <client id> <amount>` or
`nodo debit_client <client id> <amount>` in the background.

`u` on Clients flips the `unlimited` flag of the selected client and runs
`nodo clients unlimited <client id> on|off` in the background. While it is on, the node tops the
client up to `client.UNLIMITED_TARGET_BALANCE_MU` whenever it holds less (the Metering column
says `kept funded`); off, the top-ups stop and the balance stays. No confirmation: it is reversible.

`+`/`-` on Instances open the same modal for the selected instance and run
`nodo increase_deposit <instance> <amount>` or `nodo decrease_deposit <instance> <amount>`.
`h` asks first, then runs `nodo hibernate <instance>`.

Every movement in a statement says who asked for it: the LEDGER page has a `By` column
(`operator`, `client`, `instance`, or `node` for a row that the node wrote by its own rule).
What the TUI does is `operator`, because it runs the `nodo` command of the operator.

## Terminal size

The console lays itself out for whatever size the terminal is, and lays itself out
again on every resize — there is nothing to restart.

- **Minimum: 40 × 11.** That is the bordered group row (3), the page row (1), one
  table showing one row — its borders, header and the line under it (5) — and the
  two-line footer (2), at the width the short tab titles need. Below it the console
  shows a *Terminal too small* notice with the current and the needed size instead
  of a page; the keys keep working (`q` quits) and the mouse is ignored.
- **Tab rows** switch to short titles (`OVER WORK CAT NET EARN LOGS SET DOCS`, `PEERS
  CLNT CHAT`, …) when the full ones do not fit; a click lands on whichever form
  was drawn.
- **Tables** drop columns by importance when they are short of width, and cut what
  is left with `…` instead of mid-word (CJK and emoji measured at their real
  width). The order, most important first:
  - Instances: Name, Instance, Service, CPU%, Left, RAM, Location, Client, Balance,
    Up, Net, Burn/h, VM
  - Peers: Peer ID, Our balance, Rep, Endpoints, Reputation proofs
  - Services: Tag, Content ID, With blocks, Runs (the verdict of this node), Stored here
  - Clients: Client ID, Balance, Last usage, Metering
  - Chat: Chat, Topic
  - Money taken in: Network, All time, Last day, week, month, year
  - Who stakes: Stake, Proof, Backed by, Published
  - Prices: Price, the display unit, MU

  The selected row always stays on screen; the selected-row cards below the
  Instances/Services/Peers/Clients tables give way to the table first.
- **Pages** give way in the same spirit: the Overview flows its cards into fewer
  columns and counts the ones that did not fit; Chat stacks the conversation under the
  list below 64 columns; DOCS shows only the focused pane below 60; OFFER shows one pane at a time below 80; Energy becomes one
  scrolled list when its three blocks do not fit; Pricing, Schedule and Earnings drop
  their least important blocks first rather than squeezing every block to its border.
- **Footer and popup hints** drop whole hints from the end (marked `…`) rather than
  cutting a key name in half; the status message outlasts the navigation hints.

## Docs

The DOCS page (`6`, or a click on its label) reads the installation's `docs/` folder
without leaving the console — the same files as on GitHub, from the checkout this node
runs, so they describe the version that is installed.

The index on the left lists every Markdown file under `docs/`, a folder's own pages
first (`README`/`INDEX` ahead of the rest, then alphabetically) and each subfolder
under a heading of its own. A page is listed by its first `#` heading, with its file
name beside it where there is room. Moving the selection opens the page; `Enter` (or
`→`) moves the keyboard to it, `←` back to the index.

The page on the right is rendered, not dumped: headings, emphasis, inline and fenced
code, lists, block quotes and tables, all wrapped to the pane's width — a table too
wide for it narrows its widest column and wraps the cells rather than running off the
edge. The bottom border says where you are (`41–63/1388 • 4%`).

| Key | Action |
|---|---|
| `↑` / `↓` | Move through the index, or scroll the page a line |
| `PgUp` / `PgDn`, `Home` / `End` | A screenful at a time, or to either end |
| `←` / `→` | Keyboard to the index / to the page |
| `Enter` | Index: read the selected page. Page: follow the selected link |
| `l` / `L` | Select the next/previous link on the page |
| `/`, then `n` / `N` | Search the page (case-insensitive), then step through the matches |
| `Backspace` | Back to the page a link was followed from, where it was left |
| `Esc` | Clear the search, then go back; quits only when there is neither |
| `r` | Re-read the folder and the open page |
| wheel / click | The wheel scrolls whichever pane is under the pointer; a click opens a page or follows a link; right-click lists the page's actions |

A link to another page (`[CONFIG](CONFIG.md#applying-a-change)`) opens it at that
heading, including pages outside `docs/` such as this one. An external address is
shown beside its text and, when followed, copied to the terminal clipboard (OSC 52)
instead — nothing here opens a browser or touches the network. Files are read when
selected, never while drawing; the open page is re-read when it changes on disk.

The folder is found at the installation root the rest of the console uses, then by
walking up from the `tui` binary and from the working directory to a `docs/` holding
`KyA.md` — which is what finds it for a prebuilt binary, whose compiled-in root is
the machine it was built on. `NODO_DOCS_DIR` names it explicitly. A node without one
gets a page that says where it looked, not a crash.

## Offer

The OFFER page is in the group of DOCS, after DOCS. Open the group, then press `Tab` or click `OFFER` in the second row. The page shows what this
node exposes and what it accepts. It is read-only. It changes no file and not
`config.yaml`.

The principle: the Python code says what it uses, and the page shows it. The page does
not guess. It reads two things and joins them by descriptor id:

- the output of `nodo offer --json`: each descriptor that the code announces or accepts,
  with the place of the code that uses it, and each file of `contract/descriptors/` that
  no code uses;
- the files of `contract/`: the descriptors (tags, prose, formal text) and the comments
  of `celaut.proto`, which this binary has compiled in.

An entry has one of three states. `●` means that the node uses it. `○` means that the
file exists and the node does not use it. `!` means that the node uses an id and no file
has it. A descriptor is never shown as used when the JSON does not list it. When `src/`
changes and the command lists new entries, the page shows them. The page needs no change
in Rust.

The page has three tabs. `1`, `2` and `3` select them.

| Tab | Content |
|---|---|
| `ANNOUNCEMENT` | The `Peer` message field by field, as the node signs it: the value, the id, the formal text, the place in the code, and the bibliography of the announcement (`b`). Below the tree is the block "in the contract, not used". |
| `ACCEPTED` | What the node agrees to run, by place: settings, architectures, devices, payment protocols and ledgers. Each place has a used-of-existing count. The detail shows the values, the default and the rule of refusal. |
| `CONTRACT` | The whole contract. `d` shows the tree of the folders of `contract/descriptors/`, and `m` shows the messages and fields of `celaut.proto` with their comments. Every id in a formal text is a link. A file of `documents/` shows its size and its first lines. |

| Key | Action |
|---|---|
| `↑` `↓`, `PgUp` `PgDn`, `Home` `End` | Move, as on DOCS |
| `→` or `Enter` | Open a folder. On a row, `Enter` shows the detail. In the detail, `Enter` opens the file in the CONTRACT tab, or follows the link that is marked |
| `←` | Close a folder, or go back from the detail to the tree |
| `Backspace` | Go back in the history. The history spans the three tabs |
| `Tab` | Next pane |
| `1` `2` `3` | Tab ANNOUNCEMENT, ACCEPTED, CONTRACT |
| `/` | Search the contract (see below) |
| `n` `N` | Next and previous match of the last search |
| `g` | Go to an id |
| `b` | The descriptors that this one names (bibliography) |
| `u` | Used by |
| `l` `L` | Next and previous link of the detail |
| `o` | Only what the node does not use |
| `i` | The full id, or the short id |
| `c` | Copy the full id (OSC 52, as on the other pages) |
| `r` | Run `nodo offer --json` again and read the files again |
| `Esc` | Drop the last search. It quits only when there is no search |
| wheel / click | The wheel acts on the pane under the pointer. A click picks a tab, a row or a pane. Right-click lists the actions of the page |

**Search.** `/` opens a popup. It searches the tags, the names, the ids and the prose of
the descriptors, and the names and comments of the messages and fields. The search
ignores case. `Tab` changes the filter: `all`, `descr`, `proto` or `ids`. A hex string of
8 characters or more is the start of an id, and it finds the file with that id. `g`
opens the same popup in the mode "go to id". In the popup, `↑` `↓` pick a match, `Enter`
opens it in the CONTRACT tab, and `Esc` closes the popup. The place that you leave stays
in the history, so `Backspace` brings you back. After `Enter`, `n` and `N` step through
the matches of that search. The search works on the model that the page already holds.
It reads no file and runs no command.

**Narrow terminal.** Below 80 columns the page shows one pane at a time. The tabs have
the short names `ANN`, `ACC` and `CON`, and the sub-views of CONTRACT are `DESC` and
`MSG`. `Enter` on a row shows the detail, and a breadcrumb (`terms › promises ›
stop-notice`) replaces the tree. `←` or `Backspace` goes back to the tree. The next
`Backspace` goes back in the history. The footer drops whole hints from the end, so the
most important keys come first.

**Where the files are.** The page finds `contract/` in this order: `NODO_CONTRACT_DIR`;
the installation root; then upward from the `tui` binary and from the working directory,
to a `contract/` that has `descriptors/INDEX.md`. The last step finds it for a prebuilt
binary. If `contract/` is missing, if the command fails or if its output is not JSON, the
page shows the cause and the places that it searched. It does not panic.

**The proto of the binary.** The comments of the messages come from the proto that this
binary compiled. At load time the page computes the sha256 of `contract/celaut.proto`
and compares it with the hash that `build.rs` took of the proto that it compiled. If they
differ, a line `! contract/celaut.proto is not the proto that this binary compiled`
appears under the tabs. The page then shows the compiled messages, and the folder says
something else. Build the binary again, or point `NODO_CONTRACT_DIR` at the contract
that matches.

**Nothing in a frame.** No frame reads a file or runs a command. The page loads when it
opens and when you press `r`. A background task runs the command and reads the files. A
frame only draws the result.

## Service message

On SERVICES, `m` opens a full-screen view of the selected service. `i` still opens the
report for a person. The view shows one `Service` message, its bibliography and the
verdict of this node. It is read-only. It changes no file and not `config.yaml`.

The principle is the same as on OFFER: the Python code is the authority, and the view
shows. The view runs `nodo inspect <service> --message --json` in the background and
shows a wait message. The JSON has the message, the state of each descriptor for this
node, the bibliography and the verdict. The view repeats none of the rules of Python. It
never shows a descriptor as used, or a verdict `✓`, that the JSON does not state. The
content of the filesystem is never in the JSON and never on the screen. If the command
fails, the view shows the cause and does not panic.

The view has three tabs. `1`, `2` and `3` select them.

| Tab | Content |
|---|---|
| `MESSAGE` | The tree of `Service`, as `celaut.proto` has it. The detail pane gives the path, the number of the field, the comment of the contract, the value, the descriptor and its state for this node. A field that the proto gets later appears with no change in the code. |
| `BIBLIOGRAPHY` | The entries of `Service.bibliography`, with the size and who names each one. `✓` is named and has an entry. `○` is an entry that nobody names. `!` is an id with no entry. |
| `VERDICT` | The answer "this node would run this service?" (`✓ YES` or `✗ NO` with the number of reasons) and each check of the node: `✓` the node accepts it, `✗` it refuses it, `—` the node could not judge, with the reason. A refusal gives the id of the descriptor of the setting. If a file of `contract/descriptors/` has it, the line says `→ folder/name (○ exists, not used)`, else `! no file`. If the command gives no verdict, the tab says `not computed`. |

| Key | Action |
|---|---|
| `m` (SERVICES) | Open the view. A second `m` on the same service shows the data that the view kept |
| `Esc` | Close the view |
| `↑` `↓`, `PgUp` `PgDn`, `Home` `End` | Move |
| `→` or `Enter` | MESSAGE: open a node. BIBLIOGRAPHY: go to the descriptor in MESSAGE. VERDICT: go to the field of the check in MESSAGE. If the tree has no node at the path, the status line says so |
| `←` or `Backspace` | Close a node, or go back from the detail to the tree |
| `Tab`, `1` `2` `3` | Change pane or tab |
| `b`, `v` | Go to the tab BIBLIOGRAPHY, VERDICT |
| `/`, `n`, `N` | Search the paths, names and comments of the message |
| `u`, `x`, `d`, `o` | BIBLIOGRAPHY: who names an entry, expand an entry, hide documents, only `○` and `!` |
| `c` | Copy the id of the selected descriptor (OSC 52) |
| `r` | Run the command again for this service |
| wheel / click | The wheel acts on the pane under the pointer. A click picks a tab or a row. Right-click lists the actions |

**The column in the list.** The SERVICES table has a column `Runs`, and the selected
service has the line `This node runs it`. Both show `✓` (this node runs the service),
`✗` (it does not) or `—` (not computed). The verdict is computed when you open `m`, and
the view keeps it for the session. The console does not run the command for the other
services of the list, so they show `—` until you open them. A second `m` on a service
shows the kept data and runs nothing. `r` in the view reads the command again. The column gives way after the two sizes,
and it shows only when it fits.

**Narrow terminal.** Below 80 columns the view shows one pane at a time, and the tabs have
the short names `MSG`, `BIB` and `VERDICT`. The footer drops whole hints from the end.

**Nothing in a frame.** No frame reads a file or runs a command. Opening `m` starts one
background task. A frame only draws what the task returned.

## Applying a change

Every configuration change made in this TUI — a raw key on All, a price on Pricing,
a lever or a profile on Policies, the working day on Schedule, an electricity setting on
Energy — is applied as one transaction:

1. `config.yaml` is snapshotted to `config-<YYYYMMDDHHMMSS>-<nnnn>.yaml` beside it (the ten
   most recent are kept, matching what the Python `ConfigManager` prunes to).
2. The change is written with nodo's configured `yq`, in place, comments preserved.
   A change that spans several keys — a lever, a profile, the whole schedule a
   working day is — is **one** `yq` invocation, so the file never holds half of it.
   That is also why Schedule collects an edit and applies it on `Enter` rather than
   writing per keypress: `ENABLED`, every window in `WINDOWS`, and `ON_CLOSE` are one
   decision, and a node restarted mid-edit would be running a schedule nobody chose.
3. If something is serving on the gateway port, `nodo daemon restart` runs and the
   port is waited on until it answers again.
4. **If the node does not come back, the snapshot is put straight back** and the node
   is restarted on it.

So what the file says is what the running node loaded. A change that cannot be
restarted into is not left on disk to be discovered later, and there is no state in
which the node's behaviour and its configuration disagree.

Step 3 is not a convenience. `ConfigManager` reads `config.yaml` once per process and
never re-reads it, so a change that is not restarted into is a change the node never
sees — which is what makes this TUI the supported way to edit a serving node.

Two consequences worth knowing:

- **The restart needs root**, because `nodo.service` is a system unit
  (`nodo daemon restart` → `systemctl`, refused outright by `daemon_command` under a
  non-zero euid). Run the TUI as root to edit configuration on a serving node;
  without it the restart fails, and the change is reverted rather than half-applied.
- **A node that is not serving is edited without a restart** — there is no running
  node to disagree with the file, so the change simply stands and the next start
  reads it. The status line says which of the two happened.

This pair is also why a config edit can look as though one particular key has been
singled out for a sudo prompt while its neighbours have not. It never is. `config.yaml`
is `chmod a+w` by `install.sh`, `chown`ed to the installing user and rewritten `0o666`
on every save, and every editor on every page — the ENERGY page's `PRICE_PER_KWH`, a
price nudge, a POLICIES profile, a raw All row — goes through the one
`write_config_value` funnel into the one transaction above. The file is never the
obstacle and the key is never the obstacle; the restart is. What varies is only
**whether something is serving**, so the same edit is refused on a running node and
lands silently on a stopped one.

The editor now says this before the value is typed, rather than leaving it to be
inferred from a value that was written and then put back: an `EditConfig` popup opened
by an unprivileged process against a node reporting `running` carries a one-line
warning naming the restart. The revert itself is unchanged — a node running settings
that are not the settings on disk is the worse outcome, and always was.

Values are handed to `yq` through the environment, never interpolated into the
expression, so nothing typed here can be read as yq syntax. `env()` rather than
`strenv()` means a value keeps its YAML type: `true` stays a bool, `2.0` a float,
`["*"]` a list.

## Policies

The All page is the whole YAML tree, ordered by where a key lives in the file.
That is what you want when you already know the key. The Policies page is the other half:
a closed catalogue of *decisions*, each named by the question it answers.

The page groups the decisions by what they govern, one section per concern:

| Section | What it decides |
|---|---|
| `NETWORK · reach` | The gateway port, whether this node publishes its address, whether an instance gets a port of its own |
| `WORKLOAD · services offered` | Whether outside work is taken at all, foreign architectures, descendant admission, spare-capacity work |
| `PUBLISHING · announcements` | Delegating work to peers and paying for it, announcing to peers, how much an announcement carries |
| `IDENTITY · keys & wallets` | Three headed runs. GENERAL: the identity mnemonic and whether payments are real. ERGO and BITCOIN: each chain's wallet mnemonic (replacing one first shows what it holds and that peers may know its address), cold wallet, hot limit and price rate (MU per nanoERG / per satoshi); Ergo also has `assets`, the tokens accepted besides ERG (`a` opens a form to add one, `d` removes the highlighted) |
| `SECURITY · trust` | Service egress, child isolation, integrity checks, device nodes, manifest claims |
| `RESOURCES · footprint & hours` | How much of this machine may be held at once (CPU, RAM, disk, network), and the hours of the day work is taken in |
| `PAYMENTS · pricing & earnings` | The scarcity surcharge, the free tier, instance debt, the display unit — and a link to Pricing, which owns the prices themselves |
| `STORAGE · disk & upkeep` | Debug logging, failure retention, downloaded files |

A wide terminal draws all eight; a narrow one collapses to one column with the
focused section open. The keys are the same either way. A box shorter than its own
list of levers scrolls to whatever is selected, so nothing in it becomes unreachable.

### Levers

One row is one decision, and it may span several keys. `debug mode` writes four of
them (`logs.DEBUG_MODE`, `logs.MEMORY_LOGS`, `logs.TUNNEL_LOGS`,
`CONSERVE_RUNTIME_DIR_ON_FAILURE`); `delegate work` writes two, because delegating
and paying for it are separately answerable.

- `Enter` moves the lever to its next position — after showing every key that would
  change, and only writing on `y`.
- `e` opens the ordinary value editor on a single-key lever, or lists the keys behind
  a multi-key one so you can see exactly what one named position stands for. The
  All page remains the place to break them apart.
- A row marked `⁓ custom` means the keys are set to a combination the catalogue has
  no name for. That is reported rather than rounded to the nearest position: the page
  will not misdescribe what your node is doing. `e` shows the keys; `Enter` moves it
  to the first named position.
- A `→` row is not a setting. It navigates to the page that owns it.

### Profiles

`p` opens the profile deck (see [Choose a profile, once](#choose-a-profile-once)) and
applies a posture — a whole set of policy keys at once, ordered from the most closed to
the most open:

| Profile | For |
|---|---|
| `JUST ME` | I run my own things here. Nothing from outside, nothing spent outside. |
| `REMOTE ONLY` | I run nothing here. Every service runs on other nodes, and I pay for it. |
| `CAUTIOUS RENTER` | I will rent this machine out, but on a short leash. |
| `OPEN RENTER` | I want this machine earning: reachable, delegating, priced by load. |
| `LAN LAB` | A few machines on my own network, sharing capacity for free. |
| `WORKBENCH` | I am developing against this node. Nothing here is real money. |

`REMOTE ONLY` turns off local execution (`network.EXECUTE_LOCALLY: false`) and turns
on delegation, so every service runs on a peer. It also turns on the automatic refill of
the deposit on the peer, because a node that only consumes has no income to pay with.
The list of changes shows this line, as it does for `OPEN RENTER`. The other keys keep
the node closed: no new deposits, no direct exposure, no low-demand fallback. A test
makes sure that no profile turns local execution off without turning delegation on,
because a node that runs nothing here and delegates nothing can run nothing anywhere.
With that key off, the node also refuses to quote a price and answers "no room" when a
peer asks, and it says why, so a peer that did not read its announcement does not select
it. See `docs/CONFIG.md`.

A profile writes **policy only**. None of them touches an identity, a wallet, a
filesystem path, a port or a core-service id — a posture is a decision about how the
node behaves, never about who it is or where its things live.

Nothing records which profile is active. The page **derives** it by asking which
posture the file already satisfies, so it cannot go stale when a key is nudged
elsewhere, and `d` lists exactly where this node differs from the closest one. That
deviation report is the most instructive thing on the page: it is how an operator who
has never opened `config.yaml` learns their own configuration.

The catalogue is checked against the real `config.example.yaml` in the test suite, so
a lever cannot point at a key the node no longer reads, no two levers can own the
same key, and no profile can leave a lever in a state the page cannot name.

## Configuration editor

The All page operates on the full YAML tree instead of a small hard-coded allowlist. For
example, list values appear as `core_services[1].id` and nested values as
`virtualizers.ch.MIN_MEM_MIB`. It is the node's only configuration editor — the
`nodo config` wizard it replaced has been removed ([`docs/CONFIG.md`](../../../docs/CONFIG.md)).

- `→` enters the selected branch, `←` collapses it or steps out to its parent, so a
  nested key is reachable (and escapable) with the arrows alone. `↑`/`↓` move through
  whatever is currently visible.
- Input is parsed as YAML, so `true`, `5000`, `1.5`, `null`, `[]`, and quoted strings retain
  the expected type.
- Lists are the one shape a single-value editor cannot cover, so they have their own two
  keys: `a` appends an element, `d` removes the selected one (asking first). `a` works on
  the list itself — an empty one is a leaf, which is the only way to fill it — and on any
  of its elements, which is where the cursor lands after an add. `d` only ever takes an
  element (`[0]`, `[1]`, …): with a key *inside* an element selected it says so rather
  than removing the element that key belongs to.
- A new element is a YAML literal like any other value, so a leading `*` has to be
  quoted (`"*.example.com"`) — there it is YAML's alias indicator, not text. A `*`
  anywhere else, as in `dns:*`, needs no quoting.
- The update is performed with nodo's configured `yq` binary, preserving comments and the
  rest of the file layout.
- Before every write, the previous file is snapshotted to
  `config-<YYYYMMDDHHMMSS>-<nnnn>.yaml` beside it; the ten most recent are kept. The
  stamp is UTC and the four trailing digits are random, so writes inside one second
  each keep a snapshot.
- Paths containing `mnemonic`, `password`, `secret`, `private_key`, `token`, or `api_key` are
  masked in tables and modal input. Leaving a secret editor blank keeps the existing value;
  enter `""` explicitly to clear it.
- A saved value is immediately visible in the TUI; a running nodo process observes it
  only after the restart above, because it reads `config.yaml` once at start.

## How `nodo tui` finds a binary to run

This is a separate Rust binary, and a node is not required to own a compiler to
run it. Resolution goes (`src/utils/rust_toolchain.py`):

1. **A prebuilt whose marker names this host.** The binary lives at
   `src/commands/tui/target/release/tui` — where `cargo build --release` would put
   it, so a shipped binary and a locally built one are the same file and neither
   can shadow the other. Beside it, `tui.host-triple` holds the `rustc -vV` host
   line it was built for (`aarch64-unknown-linux-gnu`, …). nodo computes the
   expected triple from the host's architecture, OS and libc and **refuses to
   execute a binary whose marker disagrees**: running an aarch64 ELF on x86_64
   fails with `Exec format error`, which an operator experiences as `nodo tui`
   doing nothing at all. A missing marker counts as a mismatch. The last check is
   `tui --version`, which prints one line and exits — the only entry point that
   does not take over the terminal, which is why the flag exists.
2. **This node's own cargo**, at
   `<main.MAIN_DIR>/runtime/rust/cargo/bin/cargo`, to build it once. Then the
   marker is written from that compiler's own `rustc -vV`, so the next launch
   takes step 1 and starts immediately.
3. **Install that toolchain** into the installation root, then build.

There is deliberately no step onto a `cargo` from `$PATH`. That was the bug
(issue #375): the installer piped `sh.rustup.rs` into `$HOME/.cargo` and sourced
`~/.cargo/env` in its own subshell, so `nodo tui` found nothing, printed
"Installing Rust (Cargo)..." and reinstalled the toolchain on every launch —
into a different `$HOME` under `sudo` than without it. An existing `~/.cargo` is
never read, moved or removed; it is the operator's, not the node's.

The binaries come from `.github/workflows/tui-release.yml`, which builds
`x86_64-unknown-linux-gnu` and `aarch64-unknown-linux-gnu` on native runners and
publishes each with its marker and a checksum to the `tui` release. Relocate the
toolchain with `dependencies.rust.RUNTIME_ROOT`; force it onto a machine that
would otherwise skip it with `dependencies.rust.INSTALL_TOOLCHAIN: true`
([`docs/CONFIG.md`](../../../docs/CONFIG.md)).

## Development

The protobuf compiler is vendored through `protoc-bin-vendored`; no system `protoc` is needed.

```bash
cd src/commands/tui
cargo test
cargo clippy --all-targets -- -D warnings
cargo build --release && ./target/release/tui
```

`cargo build --release` then running the binary, rather than `cargo run`: `cargo
run` re-checks the build graph on every launch, and on a cold cache that is a
compile. Fine at a prompt; not fine behind a desktop shortcut, where it reads as
an app that failed to open. Building into `target/release` also puts the binary
exactly where `nodo tui` looks, so a local build is picked up with no extra step
— write the marker beside it (`rustc -vV | awk '/^host:/ {print $2}' >
target/release/tui.host-triple`) or let `nodo tui` build it once and write it for
you.

Render tests cover every page at 80×24 and 140×40, and a dedicated regression test verifies
that plaintext secrets never appear in the terminal buffer.
