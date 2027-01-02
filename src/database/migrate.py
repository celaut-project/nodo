import sqlite3
import os
from src.utils.config import ConfigManager

env_manager = ConfigManager()

DATABASE_FILE = env_manager.get("DATABASE_FILE")
STORAGE = env_manager.get("STORAGE")

def create_directory(path):
    """Ensure the storage directory exists."""
    if not os.path.exists(path):
        os.makedirs(path)
        print(f"Directory created at: {path}")
    else:
        print(f"Directory already exists at: {path}")

def connect_to_database(db_file):
    """Connect to the SQLite database."""
    try:
        conn = sqlite3.connect(db_file)
        print("Connected to database.")
        return conn
    except sqlite3.Error as e:
        print(f"Error connecting to database: {e}")
        return None


# Know that the advertisement on the peer table is a serialized celaut.Peer,
# carrying what a peer declares node-wide (payment contracts and rates). Its
# addresses live in the `uri` table, one row each, since they are queried by
# ip/port rather than read back as a whole.
#
# `remote_client_id` and `local_client_id` are the two ends of the *same* client
# relationship, read from opposite sides. `remote_client_id` is the client_id THIS
# node was handed when it registered as a client of that peer's own gateway
# (get_client_id_on_other_peer) -- this node is the caller there. `local_client_id`
# is the reverse: the client_id THIS node handed out, on some earlier
# `GenerateClient`, to whichever caller that peer turned out to be -- this node is
# the callee there. `local_client_id` is set at that exact moment, not discovered
# later: a peer that wants to be recognised signs its own identity over the
# client_id it is requesting (a Signed Client, verified in
# `manager.associate_client_with_peer`)
# in the very call that mints it, since that is the one place the id and a
# verifiable claimant exist together and nothing has to be taken on trust
# afterwards. A peer that never asserts its identity there -- most callers never
# do; see docs/CONCEPTS.md's "Peers and clients" -- simply stays unassociated,
# same as `remote_client_id` stays unset for a peer this node has never needed to
# call.
#
# `statement_seq`, `statement_hash`, `statement_balance_mu` and `statement_ts` are the mark
# of the statement of `remote_client_id` on that peer (#570): the last movement that was
# checked, its hash, the balance after it, and a time on the clock of the peer before
# which nothing after it was written. The same as on `delegated_instances`.
#
# What a peer may charge our account for the statements that we read from it (#570) is
# kept in four counters that never go back: `statement_reads` is how many we asked for,
# `statement_rows_priced` the rows that they may have been priced for, and
# `statement_queries_verified` and `statement_queries_verified_mu` the `statement_query`
# movements that the peer showed in our account, and what they took. Verified never
# exceeds what we asked for, so a peer cannot add queries that we did not make.
# `statement_ticks` counts the ticks since our account on that peer was last read.
#
# A new `remote_client_id` is a new account, which starts from its genesis: the mark and
# the counters are set again with it, so the mark is never older than the account.
# Signed pages that a peer gave, kept as evidence of its faults (#652):
# - `delegated_instances.start_statement`: the page with movement 1 of the child, whose
#   `start` holds the quote that the peer signed. `quote_launch_ts` is the date of that
#   movement: the launch on the clock of the peer.
# - `delegated_instances.peer_statement_raw`: the last page that set the mark.
# - `descendant_peers.head_statement`: the last page that gave the kept head.
SIGNED_PAGE_COLUMNS = {
    "delegated_instances": {
        "quote_launch_ts": "INTEGER DEFAULT NULL",
        "start_statement": "BLOB DEFAULT NULL",
        "peer_statement_raw": "BLOB DEFAULT NULL",
    },
    "descendant_peers": {
        "head_statement": "BLOB DEFAULT NULL",
    },
}

TABLES = {
    "peer": '''
        CREATE TABLE IF NOT EXISTS peer (
            id TEXT PRIMARY KEY,
            advertisement BLOB,
            remote_client_id TEXT,
            local_client_id TEXT,
            balance_mu TEXT,
            balance_last_update DATETIME DEFAULT NULL,
            balance_last_error TEXT DEFAULT NULL,
            balance_error_since DATETIME DEFAULT NULL,
            reputation_score INTEGER,
            reputation_index INTEGER,
            last_index_on_ledger INTEGER,
            last_ts INTEGER DEFAULT NULL,
            learned_via_gossip INTEGER NOT NULL DEFAULT 0,
            statement_seq INTEGER DEFAULT NULL,
            statement_hash TEXT DEFAULT NULL,
            statement_balance_mu TEXT DEFAULT NULL,
            statement_ts INTEGER DEFAULT NULL,
            statement_ticks INTEGER NOT NULL DEFAULT 0,
            statement_reads INTEGER NOT NULL DEFAULT 0,
            statement_rows_priced INTEGER NOT NULL DEFAULT 0,
            statement_queries_verified INTEGER NOT NULL DEFAULT 0,
            statement_queries_verified_mu TEXT NOT NULL DEFAULT '0'
        )
    ''',
    "clients": '''
        CREATE TABLE IF NOT EXISTS clients (
            id TEXT PRIMARY KEY,
            balance_mu TEXT,
            last_usage FLOAT NULL,
            unlimited INTEGER NOT NULL DEFAULT 0
        )
    ''',
    # One row: how many clients this node made, the deleted ones too (#796). It sets the
    # proof of work of a new client, so it never goes down.
    "client_counter": '''
        CREATE TABLE IF NOT EXISTS client_counter (
            id INTEGER PRIMARY KEY CHECK( id = 1 ),
            created INTEGER NOT NULL
        )
    ''',
    "uri": '''
        CREATE TABLE IF NOT EXISTS uri (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            peer_id TEXT,
            ip TEXT,
            port INTEGER,
            expiry_unix_timestamp INTEGER DEFAULT NULL,
            transport TEXT DEFAULT NULL,
            FOREIGN KEY (peer_id) REFERENCES peer (id)
        )
    ''',
    # Only what a ledger *does*, never what it is. Which chains this node can settle
    # on is a property of the code -- `payment_system/contracts/registry.py` lists
    # them and each interface module declares its own tag, prose and formal identity
    # -- so storing a serialized `Contract.Ledger` here described nothing the build
    # did not already know, and keyed it by the sha3 of that description: two peers
    # announcing the same chain with a different prose were two ledgers, which is why
    # resolving the tag "ergo" used to mean scanning and parsing every row.
    #
    # What is left is the one thing the code cannot know: a per-chain cooldown after a
    # double-spending attempt. A tag with NO row here is available -- absence is the
    # normal state, not an unknown ledger.
    "ledger": '''
        CREATE TABLE IF NOT EXISTS ledger (
            tag TEXT PRIMARY KEY,
            double_spending_retry_time DATETIME DEFAULT NULL
        )
    ''',
    # A payment method is ledger + contract + **asset**, not ledger + contract. On Ergo
    # one P2PK contract is paid in ERG *and* in any EIP-4 token: same script, same
    # address, same contract_hash, different asset. `token_id` is that third dimension --
    # the reserved symbol of the chain's native unit ("ERG", "BTC") or a token's 64-hex
    # id, which can never collide with a symbol.
    #
    # It is part of the unique key because `mu_per_unit` lives on this row and
    # `add_contract` upserts it: without the asset, a node advertising ERG and SigUSD
    # would overwrite its own ERG rate with the SigUSD one, in the same row, and every
    # peer would convert ERG amounts at the SigUSD rate. Nothing would raise.
    #
    # `formal` is the key of the ledger (`ledger_descriptors.ledger_key`): the local hash of
    # its formal. Two networks are two keys, whatever tags a peer sent. A ledger with no
    # formal has no row.
    "contract_instance": '''
        CREATE TABLE IF NOT EXISTS contract_instance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            address TEXT,
            formal TEXT NOT NULL,
            contract_hash TEXT,
            token_id TEXT NOT NULL DEFAULT '',
            peer_id TEXT NOT NULL,
            mu_per_unit TEXT,
            FOREIGN KEY (peer_id) REFERENCES peer (id),
            UNIQUE (address, formal, contract_hash, token_id, peer_id)
        )
    ''',
    # A row with `killed_at` set is a dead instance, kept so the operator can read
    # what happened. A row with `killed_at` NULL is alive. A dead row never becomes
    # alive again (see TRIGGERS). `suspended_at` is set on a live row whose VM is
    # stopped but whose disk is kept (issue #594): it ran out of MU, and its father
    # can still top it up before the grace period ends. It is a live row on purpose --
    # its address stays reserved, its name stays taken and its account stays open to
    # the top-up -- and only a kill or the end of the grace period makes it dead. `name` is unique among live rows only (see INDEXES),
    # so the name of a dead instance can be used again.
    #
    # launch_cpu_bp, launch_mem_bp and launch_disk_bp are the scarcity multiplier of
    # each resource at the moment the instance launched, in basis points (10000 is 1x).
    # launch_*_rate_mu are the rates of `pricing` at that moment, in MU per unit-hour: the
    # memory rate of the architecture of the instance, the CPU, the disk, and the disk of a
    # hibernated instance (kept-state). The bound is on the price, which is rate times
    # multiplier, so a change of `pricing` does not move the ceiling (#985).
    # launch_volatility and launch_period_seconds are the price bound of the launch
    # (#636): v and T. The tick holds its charge to launch_*_bp * (1 + v)^k, where k is
    # the period since `launched_at`, and it should not have to re-derive a load or a
    # config that is gone. A node that was free when the instance launched records 1x,
    # so the bound still has a price to measure from. NULL (a launch with
    # pricing.PRICE_BOUNDED false, or a dev instance) means no bound: that instance is
    # charged at the current load.
    #
    # mem_limit, disk_space and the CFS pair (cpu_period/cpu_quota) are what the
    # maintenance tick prices an instance by, so all four have to be here: the tick
    # reads this row, not the service's manifest. Storing memory and disk but not
    # CPU meant compute was never billed on the recurring path, whatever the price.
    "local_instances": '''
        CREATE TABLE IF NOT EXISTS local_instances (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            ip TEXT,
            father_id TEXT NOT NULL,
            balance_mu TEXT,
            mem_limit INTEGER,
            disk_space INTEGER,
            cpu_period INTEGER,
            cpu_quota INTEGER,
            serialized_instance TEXT,
            service_id TEXT,
            virtualizer TEXT DEFAULT NULL,
            envs TEXT DEFAULT NULL,
            arch TEXT DEFAULT NULL,
            launch_cpu_bp INTEGER DEFAULT NULL,
            launch_mem_bp INTEGER DEFAULT NULL,
            launch_disk_bp INTEGER DEFAULT NULL,
            launch_cpu_rate_mu INTEGER DEFAULT NULL,
            launch_mem_rate_mu INTEGER DEFAULT NULL,
            launch_disk_rate_mu INTEGER DEFAULT NULL,
            launch_kept_state_rate_mu INTEGER DEFAULT NULL,
            launch_volatility REAL DEFAULT NULL,
            launch_period_seconds INTEGER DEFAULT NULL,
            max_disk_space INTEGER DEFAULT NULL,
            launch_on_close TEXT DEFAULT NULL,
            launch_closes_at INTEGER DEFAULT NULL,
            launch_schedule TEXT DEFAULT NULL,
            launch_hibernated_reclaim INTEGER NOT NULL DEFAULT 1,
            launched_at DATETIME DEFAULT NULL,
            killed_at DATETIME DEFAULT NULL,
            death_reason TEXT DEFAULT NULL,
            suspended_at DATETIME DEFAULT NULL,
            suspended_reason TEXT DEFAULT NULL,
            suspended_node_fault INTEGER NOT NULL DEFAULT 0,
            saved_mem_limit INTEGER DEFAULT NULL,
            saved_cpu_period INTEGER DEFAULT NULL,
            saved_cpu_quota INTEGER DEFAULT NULL,
            revive_count INTEGER NOT NULL DEFAULT 0,
            last_revive_reason TEXT DEFAULT NULL,
            last_revived_at DATETIME DEFAULT NULL,
            revive_failing_since DATETIME DEFAULT NULL,
            stopping_until REAL DEFAULT NULL,
            stopping_kind TEXT DEFAULT NULL,
            stopping_reason TEXT DEFAULT NULL
        )
    ''',
    # A delegated instance keeps its deposit in `balance_mu`, in *our* MU, exactly as
    # a local one keeps it in `local_instances.balance_mu`. The father is charged the
    # whole deposit when the child is delegated, and that MU is parked here instead of
    # being absorbed: the maintenance tick spends it down and whatever is left when
    # the instance stops goes back to the father. A deposit with no row to sit on is a
    # deposit nobody can hand back, and a parent that starts and stops delegated
    # children in a loop would then pay a full deposit per iteration and be refunded
    # nothing.
    #
    # `peer_balance_mu` is the child's balance as the *peer* keeps it, in the peer's
    # own MU, as of the last time this node read it. It is a high-water mark, not a
    # mirror: the tick reads the peer's figure again and charges the difference, so
    # what the client pays follows what the peer actually metered rather than what it
    # quoted -- through a price change, a rate change, or a hotplug that made the
    # child bigger than the shape it was quoted at. Storing it unconverted is what
    # makes that possible; a figure converted at write time goes stale the moment
    # either node moves its rate (same reason as `peer.balance_mu`).
    #
    # The mark is a movement of the child's statement on the peer (#570):
    # `peer_statement_seq` is its seq, `peer_statement_hash` its hash, `peer_balance_mu`
    # the balance after it and `peer_statement_ts` a time on the clock of the peer before
    # which nothing after it was written. `sent_peer_mu` is the `initial_mu` that this
    # node sent the peer, in the MU of the peer: the most that the peer can take from our
    # account for this start.
    #
    # What the child has consumed is kept in four totals, in the MU of the peer, so that a charge is the difference between what is owed and what was
    # charged, and a reading that comes late corrects the ones before it:
    # `verified_consumption_peer_mu` is what the statements checked so far show it spent
    # (every movement but those of its father); `verified_father_net_peer_mu` the top-ups
    # less the withdrawals of its father among them; `father_net_peer_mu` the same for all
    # the `ModifyDeposit` that this node has sent, written with the rows that they leave
    # here; `charged_peer_mu` what the tick has measured that the peer charged for it.
    # `statement_ticks` counts the ticks since the statement of the child was last read.
    # A delegated child is charged what this node advertises (#577), by the same
    # figures as a local one: `mem_limit`, `disk_space`, `cpu_period`, `cpu_quota`, `arch`
    # and the `launch_*_bp` are what `local_instances` keeps, and `charged_until` is the
    # time (epoch seconds) that the tick has charged up to. The service changes its
    # resources on the peer, and the statement of the child shows them: the shape is our
    # shape at the start (`base_*`) changed by what the resources on the peer changed
    # since the first ones that its statement showed (`peer_base_*`, NULL until then).
    # The floors of the two nodes differ, so only the changes are taken from the peer.
    # The `max_*` are the most that this node charges it for (the `at_most` of the
    # manifest, or the start when it declares none), so that the figures of the peer
    # cannot raise the charge above what the service can hold. `charged_peer_mu` is what the
    # peer has charged this node for it, and no part of what the child is charged.
    # The `quote_*` columns are the maintenance quote that the peer gave for this instance
    # (#567): `init_maintenance_cost`, `max_maintenance_cost`, `maintenance_seconds_loop`,
    # `price_bounded`, `price_volatility` and `volatility_period_seconds` of its
    # `EstimatedCost` (#636), in the MU of the peer, not converted. The statements of the
    # child are checked against them when `quote_price_bounded` is 1. NULL: no quote was
    # kept, and the charge of the peer is not checked.
    "delegated_instances": '''
        CREATE TABLE IF NOT EXISTS delegated_instances (
            token_delegation TEXT PRIMARY KEY,
            id TEXT,
            peer_id TEXT,
            father_id TEXT NOT NULL,
            serialized_instance TEXT,
            service_id TEXT,
            balance_mu TEXT,
            peer_balance_mu TEXT,
            peer_statement_seq INTEGER DEFAULT NULL,
            peer_statement_ts INTEGER DEFAULT NULL,
            peer_statement_hash TEXT DEFAULT NULL,
            statement_ticks INTEGER NOT NULL DEFAULT 0,
            verified_consumption_peer_mu TEXT NOT NULL DEFAULT '0',
            verified_father_net_peer_mu TEXT NOT NULL DEFAULT '0',
            father_net_peer_mu TEXT NOT NULL DEFAULT '0',
            charged_peer_mu TEXT NOT NULL DEFAULT '0',
            sent_peer_mu TEXT DEFAULT NULL,
            mem_limit INTEGER DEFAULT NULL,
            disk_space INTEGER DEFAULT NULL,
            cpu_period INTEGER DEFAULT NULL,
            cpu_quota INTEGER DEFAULT NULL,
            max_mem_limit INTEGER DEFAULT NULL,
            max_disk_space INTEGER DEFAULT NULL,
            max_cpu_period INTEGER DEFAULT NULL,
            max_cpu_quota INTEGER DEFAULT NULL,
            base_mem_limit INTEGER DEFAULT NULL,
            base_disk_space INTEGER DEFAULT NULL,
            base_cpu_period INTEGER DEFAULT NULL,
            base_cpu_quota INTEGER DEFAULT NULL,
            peer_base_mem_limit INTEGER DEFAULT NULL,
            peer_base_disk_space INTEGER DEFAULT NULL,
            peer_base_cpu_period INTEGER DEFAULT NULL,
            peer_base_cpu_quota INTEGER DEFAULT NULL,
            quote_init_maintenance_cost TEXT DEFAULT NULL,
            quote_max_maintenance_cost TEXT DEFAULT NULL,
            quote_maintenance_seconds_loop INTEGER DEFAULT NULL,
            quote_price_bounded INTEGER DEFAULT NULL,
            quote_price_volatility REAL DEFAULT NULL,
            quote_volatility_period_seconds INTEGER DEFAULT NULL,
            quote_on_close TEXT DEFAULT NULL,
            quote_closes_at INTEGER DEFAULT NULL,
            arch TEXT DEFAULT NULL,
            launch_cpu_bp INTEGER DEFAULT NULL,
            launch_mem_bp INTEGER DEFAULT NULL,
            launch_disk_bp INTEGER DEFAULT NULL,
            launch_cpu_rate_mu INTEGER DEFAULT NULL,
            launch_mem_rate_mu INTEGER DEFAULT NULL,
            launch_disk_rate_mu INTEGER DEFAULT NULL,
            launch_kept_state_rate_mu INTEGER DEFAULT NULL,
            charged_until REAL DEFAULT NULL,
            launched_at DATETIME DEFAULT NULL,
            killed_at DATETIME DEFAULT NULL,
            death_reason TEXT DEFAULT NULL,
            suspended_at DATETIME DEFAULT NULL
        )
    ''',
    # Every start that this node asked a peer for, written before the peer is asked
    # (#570). The peer takes MU from our account for it, and the movement may show before
    # this node knows the child, or when it never does: a start that timed out and that
    # the peer finished. `start_ref` is the reference that this node sent with the start
    # (#578), in hex, and the peer writes it in the `child_start` that pays the start.
    # `ref` is the `instance_ref` of the token once this node has the token.
    # `sent_peer_mu` is the most that the peer may take for it. NULL when the attempt
    # comes from a `child_start` with a reference of ours and no attempt here.
    # One attempt holds one movement. `start_seq` is the `child_start` that the attempt
    # holds, and `start_mu` its amount. A `refund` of that movement sets the attempt free
    # again. `consumed` is 1 when the attempt is closed: a `child_bound` names a child of
    # ours for its movement. `refused_at` is when the peer said that the start ran
    # nothing. The peer must then give back the movement that the attempt holds. `failed`
    # is 1 when the start failed there with no such statement: the peer may keep the
    # movement, and there is no child to ask for.
    "start_attempts": '''
        CREATE TABLE IF NOT EXISTS start_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            peer_id TEXT NOT NULL,
            start_ref TEXT NOT NULL,
            ts INTEGER NOT NULL,
            sent_peer_mu TEXT DEFAULT NULL,
            ref TEXT DEFAULT NULL,
            consumed INTEGER NOT NULL DEFAULT 0,
            start_seq INTEGER DEFAULT NULL,
            start_mu TEXT DEFAULT NULL,
            refused_at INTEGER DEFAULT NULL,
            failed INTEGER NOT NULL DEFAULT 0,
            UNIQUE (peer_id, start_ref)
        )
    ''',
    # The offers of this node that a start used (#821), by their `nonce`. The key makes the
    # take of an offer atomic: one offer starts one instance. A row is deleted when its
    # `valid_until`, in unix seconds, is past: the offer has no effect after that.
    "used_offers": '''
        CREATE TABLE IF NOT EXISTS used_offers (
            nonce BLOB PRIMARY KEY,
            valid_until INTEGER NOT NULL
        )
    ''',
    # The references of the StartService requests that this node answers (#578), keyed by
    # the caller: its client_id, or the local instance that asks. `state` is `running`,
    # `started` or `failed`. `instance` is the serialized ServiceInstance that the caller
    # got, and `token` its token. `error` is why a failed start failed. A row of an
    # instance that lives is kept. Any other row is deleted after ledger.RETENTION_DAYS.
    "start_refs": '''
        CREATE TABLE IF NOT EXISTS start_refs (
            caller_id TEXT NOT NULL,
            start_ref TEXT NOT NULL,
            ts INTEGER NOT NULL,
            state TEXT NOT NULL,
            instance BLOB DEFAULT NULL,
            token TEXT DEFAULT NULL,
            error TEXT DEFAULT NULL,
            PRIMARY KEY (caller_id, start_ref)
        )
    ''',
    # Each top-up that this node sends to a delegated child, written before the peer is
    # asked (#570). The peer takes MU from our account for it, and the movement may show
    # before the call returns. `ref` is the `instance_ref` of the token of the child on
    # the peer. `ts` is when the top-up was asked. `peer_mu` is what is left of it, in the
    # MU of the peer. A `top_up` movement takes from the reservations of its child that
    # are dated near it. A reservation is deleted when it is used up, or when the peer
    # refuses the top-up.
    "top_up_reservations": '''
        CREATE TABLE IF NOT EXISTS top_up_reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            peer_id TEXT NOT NULL,
            ref TEXT NOT NULL,
            ts INTEGER NOT NULL,
            peer_mu TEXT NOT NULL
        )
    ''',
    "deposit_tokens": '''
        CREATE TABLE IF NOT EXISTS deposit_tokens (
            id TEXT PRIMARY KEY,
            account_id TEXT,
            status TEXT CHECK( status IN ('pending', 'payed', 'rejected') ) NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''',
    # Node energy samples (issue #258). Energy for the interval plus the tariff
    # then in effect; cost is derived on read so a later price change does not
    # rewrite history. RAPL readings are a CPU-package floor (is_floor=1).
    "energy_consumption": '''
        CREATE TABLE IF NOT EXISTS energy_consumption (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME,
            energy_joules REAL,
            watts REAL,
            price_per_kwh REAL,
            currency TEXT,
            backend TEXT,
            is_floor INTEGER
        )
    ''',
    # Latest per-instance share of measured node watts. Same shape as
    # instance_consumption: one hot row, not a time series. Unattributed watts
    # (host, idle, nodo itself) are not stored here — they are node_watts minus
    # the sum of these rows.
    "instance_energy": '''
        CREATE TABLE IF NOT EXISTS instance_energy (
            instance_id TEXT PRIMARY KEY,
            watts REAL,
            share REAL,
            sample_count INTEGER,
            last_refresh DATETIME,
            FOREIGN KEY (instance_id) REFERENCES local_instances (id)
        )
    ''',
    "forced_execution_peer": '''
        CREATE TABLE IF NOT EXISTS forced_execution_peer (
            token TEXT PRIMARY KEY,
            peer_id TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''',
    # Per-instance MU burn rate. The maintenance tick already computes what each
    # instance costs for the interval it just held its resources; that charge is
    # sampled here (see SQLConnection.record_instance_consumption) so the TUI can
    # show a spend rate next to the balance. Kept in its own table -- not columns on
    # local_instances -- so it survives instance churn and keeps the hot row small.
    # `mu_per_second` is the running average of the last ~hour of samples; the TUI
    # derives per-minute / per-hour from it and renders in ui.DISPLAY_UNIT.
    "instance_consumption": '''
        CREATE TABLE IF NOT EXISTS instance_consumption (
            instance_id TEXT PRIMARY KEY,
            mu_per_second REAL,
            sample_count INTEGER,
            last_refresh DATETIME,
            FOREIGN KEY (instance_id) REFERENCES local_instances (id)
        )
    ''',
    # One row per payment this node took part in. Until this table existed a payment
    # left no local trace at all: `add_balance_to_peer` moved a counter and the tx id
    # reached a log line and nothing else, so "what did we send that peer, and when"
    # was unanswerable -- and unanswerable *on purpose* is different from a chain
    # nobody indexed, because the ledger cannot map an address back to a peer id.
    #
    # `status` is what happened, not what we hoped:
    #   signed        -- outgoing, the transaction is signed and its id known, and
    #                    it is being sent. Written BEFORE the send, so a daemon that
    #                    stops between the send and any later write still has the row:
    #                    the id is what a resume looks the transaction up by.
    #   broadcast     -- outgoing, the network took the transaction and it is not yet
    #                    confirmed, so a daemon that stops during the wait still knows
    #                    the money left.
    #   confirmed     -- outgoing, the transaction is confirmed and the peer has not
    #                    been told yet. These three are resumed at startup (see
    #                    `payment_process.resume_outgoing_payments`).
    #   failed        -- outgoing, the transaction never reached the chain: the network
    #                    refused it, or a 'signed' one never showed up before its
    #                    deposit token expired. No money moved.
    #   communicated  -- outgoing, the peer acknowledged our Payable call
    #   unacknowledged-- outgoing, the transaction was broadcast and the call failed.
    #                    Money left, credit never arrived. The row an operator needs.
    #   accepted      -- incoming, the deposit was validated and credited
    #   rejected      -- incoming, the deposit could not be validated
    #
    # `tx_id` is NULL on incoming rows: an incoming payment is proved by finding an
    # unspent box carrying the deposit token in R4, and the id of the transaction
    # that created the box is not part of that proof. The deposit token is the link
    # (see `tx_history`), and it is stored here.
    # `address` is the counterparty's, as hex propositionBytes -- the same form
    # `contract_instance.address` holds, so the two join. It is NULL on incoming
    # rows, where the only address involved is this node's own wallet.
    # `amount_mu` is TEXT for the same reason every other balance in this schema is:
    # MU exceeds what SQLite stores as an integer.
    # `peer_amount_mu` is the figure the peer is told, in the *peer's* MU. It is on the
    # row because a resumed payment has to send the peer the same `Payable` the
    # interrupted one would have sent, and it cannot be derived again from `amount_mu`
    # once the rates have moved.
    # Tunnelled bytes relayed per local calendar day, so `host_limits.MAX_NET_GIB_PER_DAY`
    # is an allowance for the day rather than for the current run of the daemon: a
    # counter living only in memory would reset on every restart, which on a metered
    # connection is the one moment the ceiling was there for. One row per day, written
    # in blocks (see src/utils/host_limits._DailyTraffic), read back at startup and at
    # each midnight rollover.
    "tunnel_traffic": '''
        CREATE TABLE IF NOT EXISTS tunnel_traffic (
            day TEXT PRIMARY KEY,
            bytes INTEGER NOT NULL DEFAULT 0
        )
    ''',
    # What this node was asked for, by local hour (issue #337). The operator chooses the
    # hours this machine works in; this is what makes that choice answerable against
    # something -- which hours anybody asks for, and what closing costs.
    #
    # `hour` is 'YYYY-MM-DDTHH' local, so a lexical sort is a time sort and the last
    # two characters are the hour of the clock -- which is how the TUI folds a month
    # into 24 columns. Local rather than UTC to line up with `activity_window`, the
    # setting it exists to be read against.
    #
    # `instances_held` is the *peak* within the hour, not the mean: the question is what
    # the machine had to fit at once. `mu_charged` is TEXT for the reason every balance
    # in this schema is -- MU exceeds what SQLite stores as an integer.
    #
    # `refused_closed` is the row's reason for existing. A refusal for want of memory
    # would have happened at any hour; one behind a shut window is work the operator
    # declined and could accept by moving an edge, so the two are counted apart.
    "demand_history": '''
        CREATE TABLE IF NOT EXISTS demand_history (
            hour TEXT PRIMARY KEY,
            instances_held INTEGER NOT NULL DEFAULT 0,
            mu_charged TEXT NOT NULL DEFAULT '0',
            admissions INTEGER NOT NULL DEFAULT 0,
            refusals INTEGER NOT NULL DEFAULT 0,
            refused_closed INTEGER NOT NULL DEFAULT 0
        )
    ''',
    # The price multiplier of this node over time (#636): one sample per minute of the
    # multiplier of each resource that a launch would record (`launch_price_bp`, 1x
    # while free), in basis points. The computed volatility of the quotes is the p95 of
    # its rises over one volatility period (`price_history.computed_volatility`). Pruned
    # to the window of that computation.
    "price_history": '''
        CREATE TABLE IF NOT EXISTS price_history (
            ts INTEGER PRIMARY KEY,
            cpu_bp INTEGER NOT NULL,
            mem_bp INTEGER NOT NULL,
            disk_bp INTEGER NOT NULL
        )
    ''',
    "payments": '''
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tx_id TEXT DEFAULT NULL,
            direction TEXT CHECK( direction IN ('out', 'in') ) NOT NULL,
            status TEXT CHECK( status IN ('signed', 'broadcast', 'confirmed', 'communicated', 'unacknowledged', 'failed', 'accepted', 'rejected') ) NOT NULL,
            peer_id TEXT DEFAULT NULL,
            -- The account that an incoming payment credited: a client_id or, for the
            -- self-recharge of a service, an instance token (#630).
            account_id TEXT DEFAULT NULL,
            deposit_token TEXT DEFAULT NULL,
            ledger TEXT DEFAULT NULL,
            contract_hash TEXT DEFAULT NULL,
            -- The asset the payment was made IN: a reserved native symbol ("ERG") or a
            -- token's 64-hex id. `amount_mu` is deliberately ledger-neutral, so without
            -- this a row cannot say what money moved -- and one contract settles in
            -- several assets (see contract_instance).
            token_id TEXT DEFAULT NULL,
            address TEXT DEFAULT NULL,
            amount_mu TEXT NOT NULL,
            peer_amount_mu TEXT DEFAULT NULL,
            purpose TEXT DEFAULT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''',
    # Why each score moved. `peer.reputation_score` is a running total, so a peer
    # sitting at -390 said nothing about whether that was one catastrophe or forty
    # refused calls -- and the amounts are hard-coded at their call sites, which is
    # exactly the kind of number that needs reviewing against what it punishes.
    #
    # `reason` is a stable string from `reputation_system.reasons.Reason`, not free
    # text: the detail views group by it. `score_after` is the running total once
    # this event was applied, so a history reads without replaying it, and stays
    # readable when the totals are later recomputed differently.
    "reputation_events": '''
        CREATE TABLE IF NOT EXISTS reputation_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_kind TEXT CHECK( subject_kind IN ('peer', 'service') ) NOT NULL,
            subject_id TEXT NOT NULL,
            amount INTEGER NOT NULL,
            reason TEXT NOT NULL,
            score_after INTEGER DEFAULT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''',
    # A service's score, aggregated over every instance of it that ever ran here.
    # Its own table rather than columns somewhere: a service outlives its instances
    # (that is the point of scoring the service and not the vmachine), and it has no
    # row of its own anywhere else -- services live in the registry, on disk.
    "service_reputation": '''
        CREATE TABLE IF NOT EXISTS service_reputation (
            service_id TEXT PRIMARY KEY,
            reputation_score INTEGER NOT NULL DEFAULT 0,
            reputation_index INTEGER NOT NULL DEFAULT 0
        )
    ''',
    # What this node owes in donations but has not paid yet. One row per payment
    # METHOD -- (ledger, contract, asset) -- because a debt incurred in one asset is
    # not a debt in another and cannot share a counter with it: paying it out would
    # mean converting at whatever rate happens to be configured later.
    #
    # `owed_native` counts the asset's smallest native unit (nanoERG for ERG), never
    # MU: a debt is incurred at the rate of the moment it was incurred, and storing it
    # in MU would let a later rate change retroactively reinterpret it.
    #
    # It is an exact DECIMAL string, not an integer, and that is deliberate. A 2 % cut
    # of a small payment has a fractional part; discarding it would make the effective
    # long-run donation rate drift below the configured one, and always in the node's
    # own favour. The fraction stays here and is paid once it grows into a whole unit.
    "donation_accrual": '''
        CREATE TABLE IF NOT EXISTS donation_accrual (
            ledger TEXT NOT NULL,
            contract_hash TEXT NOT NULL,
            token_id TEXT NOT NULL,
            owed_native TEXT NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (ledger, contract_hash, token_id)
        )
    ''',
    # What each donation wallet has already been credited against its share, per
    # payment method. This is what makes a *weight* mean something over time rather
    # than per transaction.
    #
    # Without it a payout recomputes every wallet's cut from whatever the debt happens
    # to be now, and a cut that could not go out -- below the chain's minimum output,
    # or an address that does not parse -- goes back into an unowned debt and is split
    # among everybody on the next tick. A wallet with a weight of 0.001 then never
    # clears the floor and never gets paid at all: its share is quietly handed to the
    # big wallets, which is exactly what the module promises not to do. Holding the
    # share only works if the ledger remembers *whose* it is.
    #
    # `paid_native` is cumulative and monotonic, in the asset's smallest native unit,
    # and it counts what the wallet's donations cost the debt -- its outputs plus the
    # portion of the fee its own transfers consumed. That is the figure that makes
    # `weight x everything ever accrued - paid` the wallet's outstanding entitlement:
    # crediting only the output would leave every paid fee looking still owed.
    #
    # A row survives a wallet leaving the config, so a wallet removed and later put
    # back is not paid twice for the same history.
    "donation_payouts": '''
        CREATE TABLE IF NOT EXISTS donation_payouts (
            ledger TEXT NOT NULL,
            contract_hash TEXT NOT NULL,
            token_id TEXT NOT NULL,
            address TEXT NOT NULL,
            paid_native TEXT NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (ledger, contract_hash, token_id, address)
        )
    ''',
    # Donations observed on-chain -- other peers' and our own. This is the credit
    # source of truth, and it is read from the chain by every node independently: a
    # peer telling us what it donated would be self-declared, therefore forgeable.
    #
    # The UNIQUE key is what makes a re-scan idempotent, so the indexer can be dumb
    # about overlapping page boundaries and about reorgs near the tip. `token_id` is
    # part of it because one Ergo transaction can pay the same address in ERG *and* in
    # a token, in the same box -- without it the second asset would collide with the
    # first and be lost.
    #
    # `peer_id` stays NULL until the donor address maps to a peer we know. The row is
    # stored anyway: the peer may be discovered later, and the donation was real when
    # it happened.
    "donations": '''
        CREATE TABLE IF NOT EXISTS donations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ledger TEXT NOT NULL,
            tx_id TEXT NOT NULL,
            to_address TEXT NOT NULL,
            from_address TEXT NOT NULL,
            peer_id TEXT DEFAULT NULL,
            token_id TEXT NOT NULL,
            amount_native TEXT NOT NULL,
            tx_height INTEGER NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (ledger, tx_id, to_address, from_address, token_id)
        )
    ''',
    # Where the incremental scan of each counted address got to, so a refresh resumes
    # instead of re-reading a chain's whole history.
    "donation_scan_state": '''
        CREATE TABLE IF NOT EXISTS donation_scan_state (
            ledger TEXT NOT NULL,
            address TEXT NOT NULL,
            last_scanned_height INTEGER NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (ledger, address)
        )
    ''',
    # What the ledgers say about each peer we know, read off the chain on the periodic
    # tick and never on the routing path (issue #353). One row per (ledger, subject,
    # publishing proof): the proof's boxes about one subject are netted into a single
    # `verdict` before they get here, which is what stops a proof that split its stake
    # into ten boxes from counting ten times.
    #
    # No publisher is filtered out, because a proof earns its voice by what it says and
    # not by who owns it -- minting a proof is free, so any owner test is one an attacker
    # passes for nothing. What it says is scored on the tick that reads it: grouped by
    # proof, the rows are that publisher's opinion vector, and `credibility` is how far
    # it matches this node's own local opinions of the same peers. A proof that agrees
    # with us about nothing weighs nothing.
    #
    # `burned_nanoerg` and `credibility` are both properties of the proof rather than of
    # a box, so every row one proof produces repeats them. Stored rather than joined or
    # recomputed: the reader takes one pass over one table on every routing decision and
    # does no agreement arithmetic at all.
    "onchain_opinions": '''
        CREATE TABLE IF NOT EXISTS onchain_opinions (
            ledger TEXT NOT NULL,
            subject_id TEXT NOT NULL,
            proof_id TEXT NOT NULL,
            verdict REAL NOT NULL,
            burned_nanoerg INTEGER NOT NULL DEFAULT 0,
            credibility REAL NOT NULL DEFAULT 0,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (ledger, subject_id, proof_id)
        )
    ''',
    # Chat: one conversation is `client_id#number`. A conversation is always opened by a
    # client against a node, so it lives on the node that serves it, under the client_id
    # that node gave to that client. `number` is the position among the conversations of
    # that client (1, 2, 3, ...); the serving node gives it, and it is never reused.
    # `remote_peer_id` is NULL on the serving node. It is set on the other side: when this
    # node is the client, the rows here are a local copy (a mirror) of a conversation that
    # lives on that peer, and `client_id` is the client_id that this node holds there.
    # A peer is never stored on a served conversation: the association of a client with a
    # peer (`peer.local_client_id`) is read when needed (see the view `chat_threads`), so
    # an association groups the conversations that already exist with no copy.
    # Closing is local bookkeeping with no message of its own on the wire.
    "chat_conversations": '''
        CREATE TABLE IF NOT EXISTS chat_conversations (
            client_id TEXT NOT NULL,
            number INTEGER NOT NULL,
            remote_peer_id TEXT DEFAULT NULL,
            topic TEXT,
            opened_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            closed_at DATETIME DEFAULT NULL,
            PRIMARY KEY (client_id, number),
            FOREIGN KEY (remote_peer_id) REFERENCES peer (id)
        )
    ''',
    # One row per message. `sequence` is the position in the messages of one client, over
    # all its conversations: it starts at 1, grows by 1, and is never reused or
    # renumbered, so a reader that has the messages up to one sequence asks for the ones
    # after it (`GetChatThread`) with a single cursor. On a mirror the serving node gave
    # the sequence. `from_operator` is the same on both sides: 1 if the operator of the
    # serving node wrote it, 0 if the client did. `body` is capped in code before the
    # insert, and the oldest rows of a client are removed on each insert
    # (`add_chat_message`) -- both bounds exist because a message here may come from a
    # peer this node did not choose, so neither one long message nor a client that never
    # stops sending can grow the table without limit. `signature` is the signature of the
    # node that keeps the conversation, over the entry and `prev_hash`, the `hash` of the
    # message before it in the same conversation (src/identity/chat_signature.py); `hash`
    # is the hash of this entry. They are empty on a row that was written before the
    # signature existed, or by a node with no identity key.
    "chat_messages": '''
        CREATE TABLE IF NOT EXISTS chat_messages (
            client_id TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            conversation INTEGER NOT NULL,
            from_operator INTEGER NOT NULL,
            body TEXT NOT NULL,
            ts INTEGER NOT NULL,
            service_id TEXT DEFAULT NULL,
            service_metadata BLOB DEFAULT NULL,
            hash TEXT NOT NULL DEFAULT '',
            prev_hash TEXT NOT NULL DEFAULT '',
            signature TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (client_id, sequence),
            FOREIGN KEY (client_id, conversation) REFERENCES chat_conversations (client_id, number)
        )
    ''',
    # One row per movement of a balance (#570): see src/database/ledger.py. The rows of
    # an account add up to its balance, because each one is written in the same
    # transaction as the balance, and they are a chain: `prev_hash` is the `hash` of
    # the row before (the genesis hash for seq 1), so the hash of the last row commits
    # to all of them. `seq` counts from 1 for each account, with no gaps. `ts` is unix
    # seconds. `amount_mu` is signed; both MU columns are TEXT, as every balance is.
    # `instance_ref` is a hash of the token of the instance that the row concerns,
    # never the token. `detail` is the cause, as canonical JSON. A row is never
    # changed. The retention sweep deletes rows older than `ledger.RETENTION_DAYS`, but
    # keeps the last row of a live account, so that the next row still hangs from it.
    # A fault of a peer in a statement (#570) is scored once: one row for each peer,
    # account (by `account_ref`), reason and seq, the movement where it shows. The same
    # fault read again at the next tick, or after a restart, finds its row and costs
    # nothing; a different fault, at another seq, is scored. A peer that refuses to give
    # a statement shows no movement to anchor the fault to. Such a fault is scored at
    # most once in a window of 24 hours, and `period` is the time when it was scored.
    # A fault with a movement has `period` 0. A refused read and a clock fault have the
    # time as a negative `period`: they are not a proof of an inconsistency.
    "statement_faults": '''
        CREATE TABLE IF NOT EXISTS statement_faults (
            peer_id TEXT NOT NULL,
            account_ref TEXT NOT NULL,
            reason TEXT NOT NULL,
            seq INTEGER NOT NULL,
            period INTEGER NOT NULL DEFAULT 0,
            ts INTEGER NOT NULL,
            PRIMARY KEY (peer_id, account_ref, reason, seq, period)
        )
    ''',
    # A statement that was asked for and did not come (a timeout) may have been charged
    # by the peer all the same. `from_seq` and `to_seq` are its range in the account
    # `account_ref`, and `rows_priced` is what it counts for until it is settled.
    # `own` is 1 for a read of our own account. Its charge is a `statement_query`
    # movement in that same account, and the rows that existed for the read are those
    # before that movement. Until the charge shows, the read counts for 0 rows.
    # A read of a child counts for the rows asked for. A second read of the same range
    # that is not settled yet counts for 0. Once the statements of the child show the
    # range, the read counts for the rows dated before it: `seen_to` is the last seq of
    # the range that a statement showed, and `rows_seen` how many of those rows count.
    # A read that is never settled is added to the counters of the peer as asked when it
    # is swept.
    "statement_failed_reads": '''
        CREATE TABLE IF NOT EXISTS statement_failed_reads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            peer_id TEXT NOT NULL,
            account_ref TEXT NOT NULL,
            from_seq INTEGER NOT NULL,
            to_seq INTEGER NOT NULL,
            ts INTEGER NOT NULL,
            rows_priced INTEGER NOT NULL,
            own INTEGER NOT NULL DEFAULT 0,
            seen_to INTEGER DEFAULT NULL,
            rows_seen INTEGER NOT NULL DEFAULT 0
        )
    ''',
    # What this node knows of each descendant that it reaches through a peer (#631), by
    # the peer and the instance_ref that this node sends to it. No token: the descendant
    # is a hash.
    # - `last_ok_ts`: the last DescendantTunnel hop that relayed a byte of it.
    # - `failed_at`, `last_failed_at`: the first and the last hop that failed with the
    #   descendant unavailable, after `last_ok_ts`.
    # - `head_seq`, `head_hash`, `head_ts`: the head of the last statement of it that the
    #   peer signed, and its date.
    # - `receipt`, `receipt_ts`: the last receipt that the peer signed for a hop.
    # - `linked_ts`: when a statement that the peer signed last linked it (child_bound).
    # - `read_failed_at`: the first read of it that failed in transport, after the last
    #   read that worked.
    # The signed messages that prove a fault of a peer (#652): a serialized
    # `FaultEvidence` that `fault_proofs.check` proves from itself alone. One row for each
    # fault: the accused, the reason, the account (`account_ref`) and the seq where it
    # shows. `source` is `own` when this node found the fault, `received` when it got the
    # evidence in the reputation proof of another node. A fault is scored once, whoever
    # found it first. `digest` is `fault_proofs.digest` of the evidence.
    "fault_evidence": '''
        CREATE TABLE IF NOT EXISTS fault_evidence (
            accused TEXT NOT NULL,
            reason TEXT NOT NULL,
            account_ref TEXT NOT NULL,
            seq INTEGER NOT NULL,
            digest TEXT NOT NULL,
            evidence BLOB NOT NULL,
            source TEXT NOT NULL,
            ts INTEGER NOT NULL,
            PRIMARY KEY (accused, reason, account_ref, seq)
        )
    ''',
    # The key of each fault that this node scored from evidence (#652), kept longer than the
    # evidence (`reputation.FAULT_TOMBSTONE_RETENTION_DAYS`). The evidence can be deleted
    # at 90 days, and the same fault would then be scored again when a node sends it again.
    # `seq` is `Proven.key_seq`. `source` is `own` or `received`, as in `fault_evidence`.
    "fault_tombstones": '''
        CREATE TABLE IF NOT EXISTS fault_tombstones (
            accused TEXT NOT NULL,
            reason TEXT NOT NULL,
            account_ref TEXT NOT NULL,
            seq INTEGER NOT NULL,
            source TEXT NOT NULL,
            ts INTEGER NOT NULL,
            PRIMARY KEY (accused, reason, account_ref, seq)
        )
    ''',
    # The newest signed `ReputationProof` of each publisher (#652), as it was received,
    # so that this node can relay it unchanged. Only publishers that are peers of this
    # node are kept.
    "offchain_proofs": '''
        CREATE TABLE IF NOT EXISTS offchain_proofs (
            publisher TEXT PRIMARY KEY,
            ts INTEGER NOT NULL,
            proof BLOB NOT NULL,
            received_at INTEGER NOT NULL,
            size INTEGER DEFAULT NULL
        )
    ''',
    # The ``Signed`` of each claim that this node published on a ledger (#849). A box of a
    # claim holds only its digest, so the publisher keeps the message.
    "claim_signed": '''
        CREATE TABLE IF NOT EXISTS claim_signed (
            digest TEXT PRIMARY KEY,
            signed BLOB NOT NULL,
            created_at INTEGER NOT NULL
        )
    ''',
    # The ``Signed`` of each claim of another node that this node got from a peer by its
    # digest (GetObject). A row stays while a box on a ledger holds the digest.
    "claim_fetched": '''
        CREATE TABLE IF NOT EXISTS claim_fetched (
            digest TEXT PRIMARY KEY,
            signed BLOB NOT NULL,
            size INTEGER NOT NULL,
            credibility REAL NOT NULL,
            created_at INTEGER NOT NULL
        )
    ''',
    # The successions of an identity (#730): one row for each `old_id`. `by_old` and
    # `by_new` are the two `Signed` as their signers signed them, kept to send the
    # succession again with no change. `sequence` and `not_before` are the ones of the
    # statement. `seen_at` is the time at which this node first saw the succession, by its
    # own clock, in unix seconds: it is the only time that a decision of this node uses
    # (`Signed` has no time, and `not_before` is chosen by the signers). `superseded_by` is
    # empty until this node marks `old_id` as replaced.
    "successions": '''
        CREATE TABLE IF NOT EXISTS successions (
            old_id TEXT PRIMARY KEY,
            new_id TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            not_before INTEGER NOT NULL DEFAULT 0,
            seen_at INTEGER NOT NULL,
            by_old BLOB NOT NULL,
            by_new BLOB NOT NULL,
            superseded_by TEXT DEFAULT NULL
        )
    ''',
    # A second successor of an `old_id` that this node already holds a succession of (#730).
    # The old key signed two statements with two different `new_id`: it was copied, or its
    # owner changed their mind. This node keeps the first one (`held_new_id`) and records the
    # second as a fault of the old key. Not the signed bytes: they can be 10 MB, and the record
    # only has to say that it happened, when this node saw it, and between which keys.
    "succession_conflicts": '''
        CREATE TABLE IF NOT EXISTS succession_conflicts (
            old_id TEXT NOT NULL,
            new_id TEXT NOT NULL,
            held_new_id TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            seen_at INTEGER NOT NULL,
            PRIMARY KEY (old_id, new_id)
        )
    ''',
    # The scores of the off-chain proofs, read on the periodic tick (#652): what the
    # proof of `publisher` says of `subject_id` (`verdict`, in -1..1), and the voice of
    # the publisher for this node (`weight`: cred times our score of the publisher).
    "offchain_opinions": '''
        CREATE TABLE IF NOT EXISTS offchain_opinions (
            subject_id TEXT NOT NULL,
            publisher TEXT NOT NULL,
            verdict REAL NOT NULL,
            weight REAL NOT NULL DEFAULT 0,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (subject_id, publisher)
        )
    ''',
    # The claims of synonym and of subset between a remote descriptor and a local
    # one (#758). Both ids are local hashes of descriptors (`formal_parts.local_hash`),
    # not paths: a path can hold another formal after an upgrade.
    # `kind` is `equal`, `remote_subset` or `local_subset`. `trust` is the grade of
    # the claim: `root` (the operator accepted it), `reputation` (a declared claim
    # above the threshold) or `derived` (the node checked the derivation). SQLite has
    # no enum type, so a CHECK constraint allows only these values.
    "descriptor_claim": '''
        CREATE TABLE IF NOT EXISTS descriptor_claim (
            remote_id TEXT NOT NULL,
            local_id TEXT NOT NULL,
            kind TEXT NOT NULL CHECK( kind IN ('equal', 'remote_subset', 'local_subset') ),
            trust TEXT NOT NULL CHECK( trust IN ('root', 'reputation', 'derived') ),
            reputation REAL DEFAULT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (remote_id, local_id, kind)
        )
    ''',
    # The claims that a derived claim needs: one row for each pair of its derivation.
    # If a pair is removed, the node removes the claims that need it. The key of a
    # claim is its three columns, so each side has three columns here.
    "descriptor_claim_basis": '''
        CREATE TABLE IF NOT EXISTS descriptor_claim_basis (
            claim_remote_id TEXT NOT NULL,
            claim_local_id TEXT NOT NULL,
            claim_kind TEXT NOT NULL CHECK( claim_kind IN ('equal', 'remote_subset', 'local_subset') ),
            pair_remote_id TEXT NOT NULL,
            pair_local_id TEXT NOT NULL,
            pair_kind TEXT NOT NULL CHECK( pair_kind IN ('equal', 'remote_subset', 'local_subset') ),
            PRIMARY KEY (claim_remote_id, claim_local_id, claim_kind,
                         pair_remote_id, pair_local_id, pair_kind)
        )
    ''',
    # The sources of a claim. One claim can have many sources, one row for each.
    # `operator`: marked in the CLI or the TUI. `opinion`: a declared claim that passed
    # the threshold. `derivation`: the verifier built it. `service`: a service gave it.
    # `note` is optional free text, for example the reason of the operator.
    "descriptor_claim_source": '''
        CREATE TABLE IF NOT EXISTS descriptor_claim_source (
            remote_id TEXT NOT NULL,
            local_id TEXT NOT NULL,
            kind TEXT NOT NULL CHECK( kind IN ('equal', 'remote_subset', 'local_subset') ),
            source TEXT NOT NULL CHECK( source IN ('operator', 'opinion', 'derivation', 'service') ),
            note TEXT DEFAULT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (remote_id, local_id, kind, source)
        )
    ''',
    # The texts of the catalogue that bee-rpc reads as blocks (#803,
    # ``src/utils/descriptor_block_index.py``): the block is `length` bytes of the file
    # `path`, from `offset`. `size` and `mtime_ns` are of the file when it was hashed.
    # `block_id` is not unique: two files can hold the same text.
    "descriptor_block": '''
        CREATE TABLE IF NOT EXISTS descriptor_block (
            block_id TEXT NOT NULL,
            path TEXT NOT NULL,
            offset INTEGER NOT NULL,
            length INTEGER NOT NULL,
            size INTEGER NOT NULL,
            mtime_ns INTEGER NOT NULL,
            PRIMARY KEY (path, offset)
        )
    ''',
    "descendant_peers": '''
        CREATE TABLE IF NOT EXISTS descendant_peers (
            peer_id TEXT NOT NULL,
            instance_ref TEXT NOT NULL,
            last_ok_ts INTEGER DEFAULT NULL,
            failed_at INTEGER DEFAULT NULL,
            last_failed_at INTEGER DEFAULT NULL,
            head_seq INTEGER DEFAULT NULL,
            head_hash TEXT DEFAULT NULL,
            head_ts INTEGER DEFAULT NULL,
            receipt BLOB DEFAULT NULL,
            receipt_ts INTEGER DEFAULT NULL,
            linked_ts INTEGER DEFAULT NULL,
            first_linked_ts INTEGER DEFAULT NULL,
            read_failed_at INTEGER DEFAULT NULL,
            PRIMARY KEY (peer_id, instance_ref)
        )
    ''',
    "balance_movements": '''
        CREATE TABLE IF NOT EXISTS balance_movements (
            account_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            ts INTEGER NOT NULL,
            amount_mu TEXT NOT NULL,
            balance_after_mu TEXT NOT NULL,
            kind TEXT NOT NULL,
            instance_ref TEXT DEFAULT NULL,
            detail TEXT DEFAULT NULL,
            prev_hash TEXT NOT NULL,
            hash TEXT NOT NULL,
            PRIMARY KEY (account_id, seq)
        )
    ''',
    # The published address of each live local instance: the `Uri` of its `uri_slot`, with
    # the instance and the internal port. A tunnel by `TunnelAddress` (#669) has no token, so
    # it finds the instance here instead of reading every stored instance. A dead instance has
    # no rows.
    "uri_slot_index": '''
        CREATE TABLE IF NOT EXISTS uri_slot_index (
            ip TEXT NOT NULL,
            port INTEGER NOT NULL,
            instance_id TEXT NOT NULL,
            internal_port INTEGER NOT NULL,
            PRIMARY KEY (ip, port)
        )
    '''
}

# Views: the same `"name": '''sql'''` shape as TABLES, created after the tables. A view
# holds no data, so code that empties every table (`TABLES`) must not see it.
VIEWS = {
    # The conversations as a reader needs them: with the peer they belong to, and a
    # summary of their messages. `peer_id` is the remote peer of a mirror, or the peer
    # that the client of a served conversation is bound to (NULL for a client with no
    # peer). `opened_by_us` is 1 for a mirror (this node is the client), 0 for a served
    # conversation. `last_from_operator` says who wrote last, so that a reader sees
    # which conversations wait for an answer. Not a table: it holds no row,
    # so nothing may write to it or empty it.
    "chat_threads": '''
        CREATE VIEW IF NOT EXISTS chat_threads AS
        SELECT c.client_id AS client_id,
               c.number AS number,
               c.client_id || '#' || c.number AS ref,
               COALESCE(c.remote_peer_id,
                        (SELECT p.id FROM peer p WHERE p.local_client_id = c.client_id)
               ) AS peer_id,
               (c.remote_peer_id IS NOT NULL) AS opened_by_us,
               c.topic AS topic,
               c.opened_at AS opened_at,
               c.closed_at AS closed_at,
               (SELECT COUNT(*) FROM chat_messages m
                WHERE m.client_id = c.client_id AND m.conversation = c.number) AS messages,
               COALESCE((SELECT MAX(m.sequence) FROM chat_messages m
                         WHERE m.client_id = c.client_id AND m.conversation = c.number), 0)
                   AS latest,
               COALESCE((SELECT m.ts FROM chat_messages m
                         WHERE m.client_id = c.client_id AND m.conversation = c.number
                         ORDER BY m.sequence DESC LIMIT 1), 0) AS last_ts,
               COALESCE((SELECT m.from_operator FROM chat_messages m
                         WHERE m.client_id = c.client_id AND m.conversation = c.number
                         ORDER BY m.sequence DESC LIMIT 1), 0) AS last_from_operator
        FROM chat_conversations c
    ''',
}

# The three ways `payments` is ever read: one peer's history, one client's, and the
# tx-id lookup `tx_history` does per explorer transaction. The TUI runs the first on
# every redraw of a selected peer.
INDEXES = (
    # Live instances are the hot path. The partial indexes hold live rows only, so
    # the queries that filter on `killed_at IS NULL` do not read dead rows.
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_local_instances_name_alive "
    "ON local_instances (name) WHERE killed_at IS NULL",
    "CREATE INDEX IF NOT EXISTS idx_local_instances_father_alive "
    "ON local_instances (father_id) WHERE killed_at IS NULL",
    "CREATE INDEX IF NOT EXISTS idx_delegated_instances_father_alive "
    "ON delegated_instances (father_id) WHERE killed_at IS NULL",
    # The retention sweep and the dead-instance lists read dead rows by age.
    "CREATE INDEX IF NOT EXISTS idx_local_instances_killed "
    "ON local_instances (killed_at)",
    "CREATE INDEX IF NOT EXISTS idx_delegated_instances_killed "
    "ON delegated_instances (killed_at)",
    "CREATE INDEX IF NOT EXISTS idx_successions_new ON successions (new_id)",
    "CREATE INDEX IF NOT EXISTS idx_payments_peer ON payments (peer_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_payments_client ON payments (account_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_payments_tx ON payments (tx_id)",
    # Reputation events are only ever read for one subject at a time, newest first.
    "CREATE INDEX IF NOT EXISTS idx_reputation_events_subject "
    "ON reputation_events (subject_kind, subject_id, created_at)",
    # The balancer aggregates a donor's credit on every routing decision, and the
    # indexer looks a donation up by the address it paid.
    "CREATE INDEX IF NOT EXISTS idx_donations_peer ON donations (peer_id)",
    "CREATE INDEX IF NOT EXISTS idx_donations_from ON donations (ledger, from_address)",
    # The balancer reads every attributable opinion in one pass per routing decision,
    # and the indexer replaces one subject's rows at a time.
    "CREATE INDEX IF NOT EXISTS idx_onchain_opinions_subject "
    "ON onchain_opinions (ledger, subject_id)",
    # The reputation proof of this node lists the faults by date, and the retention
    # deletes them by date (#652).
    "CREATE INDEX IF NOT EXISTS idx_fault_evidence_ts ON fault_evidence (ts)",
    "CREATE INDEX IF NOT EXISTS idx_fault_tombstones_ts ON fault_tombstones (ts)",
    # The messages of one conversation, in order (`get_conversation_messages`).
    "CREATE INDEX IF NOT EXISTS idx_chat_messages_conversation "
    "ON chat_messages (client_id, conversation, sequence)",
    # The conversations of one peer, as a mirror (`list_conversations`).
    "CREATE INDEX IF NOT EXISTS idx_chat_conversations_peer "
    "ON chat_conversations (remote_peer_id, opened_at)",
    # A statement reads one account from a time on, and finding where it starts
    # costs the same whatever the size of the account (#570).
    "CREATE INDEX IF NOT EXISTS idx_balance_movements_account_ts "
    "ON balance_movements (account_id, ts)",
    # The retention sweep deletes by age, across every account.
    "CREATE INDEX IF NOT EXISTS idx_balance_movements_ts ON balance_movements (ts)",
    # The comparison of formals reads the claims by remote id (#758).
    "CREATE INDEX IF NOT EXISTS idx_descriptor_claim_remote "
    "ON descriptor_claim (remote_id)",
)


def _dead_row_triggers(table: str) -> tuple:
    """Triggers that make a dead row final: it cannot be revived or changed."""
    return (
        f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_revive "
        f"BEFORE UPDATE ON {table} WHEN OLD.killed_at IS NOT NULL "
        f"BEGIN SELECT RAISE(ABORT, 'dead instance cannot be changed'); END",
    )


# A dead instance is never revived. The trigger rejects any UPDATE of a dead row,
# so a bug in the code cannot clear `killed_at` or spend the balance of a dead row.
# Only DELETE (the retention sweep) is allowed.
TRIGGERS = _dead_row_triggers("local_instances") + _dead_row_triggers("delegated_instances")


def ensure_tables(cursor, names) -> None:
    """Create the named tables (and their indexes) if they are absent. Silent.

    For tables added after a node was installed. `migrate` only runs from the setup
    scripts, and an upgrade that pulls code and restarts the service never reruns it --
    so a node would be running new code against an older schema. Everything here is
    `IF NOT EXISTS`, so this is a no-op on an up-to-date database.
    """
    for name in names:
        table_sql = TABLES.get(name)
        if not table_sql:
            continue
        cursor.execute(table_sql)
    for name in names:
        if name in VIEWS:
            cursor.execute(VIEWS[name])
    for index_sql in INDEXES:
        # Only the indexes belonging to the tables asked for; the rest may not exist.
        if any(f" ON {name} " in index_sql for name in names):
            cursor.execute(index_sql)


def create_tables(cursor):
    """Create every table in the SQLite database."""
    for table_name, table_sql in TABLES.items():
        try:
            cursor.execute(table_sql)
            print(f"Created or updated '{table_name}' table.")
        except sqlite3.Error as e:
            print(f"Error creating '{table_name}' table: {e}")

    for index_sql in INDEXES:
        try:
            cursor.execute(index_sql)
        except sqlite3.Error as e:
            print(f"Error creating index: {e}")

    for view_name, view_sql in VIEWS.items():
        try:
            cursor.execute(view_sql)
        except sqlite3.Error as e:
            print(f"Error creating '{view_name}' view: {e}")

    for trigger_sql in TRIGGERS:
        try:
            cursor.execute(trigger_sql)
        except sqlite3.Error as e:
            print(f"Error creating trigger: {e}")

    # Additive column migrations for databases created before a column existed.
    # `CREATE TABLE IF NOT EXISTS` never alters an existing table, so new columns
    # must be back-filled here. Each entry is idempotent (skipped when present).
    # `arch` is the guest's architecture, which selects the memory price when the
    # operator has set one per arch. NULL on every row written before this column
    # existed, and NULL is charged the node's scalar memory price, so an existing
    # database needs no back-fill.
    # When an instance started. Nothing recorded it: `local_instances` is a hot row
    # describing what an instance *holds*, and how long it has held it was only ever
    # answerable for a local one, by reading its VM process's start time off the host
    # (`instances.py`'s vm_uptime) -- which a delegated instance has no process for,
    # and which a restart of the VM resets.
    #
    # NULL on every row written before this column existed, and NULL means "not
    # recorded" rather than "just now": back-filling with CURRENT_TIMESTAMP would date
    # every instance running at upgrade time to the upgrade, which reads as a fleet
    # that all started at once.
    #
    # `DEFAULT NULL` here *and* in the CREATE above, deliberately: SQLite refuses a
    # non-constant default on `ALTER TABLE ADD COLUMN`, so a `DEFAULT CURRENT_TIMESTAMP`
    # that worked on a fresh database would silently be NULL on a migrated one -- and
    # the two schemas would disagree about every instance started after the upgrade.
    # The inserts write the timestamp themselves instead, which is the same on both.
    # The first date that a peer linked a descendant: a tie between peers that both
    # give a statement of it goes to the one that linked it first (#631).
    ensure_columns(cursor, "descendant_peers", {
        "first_linked_ts": "INTEGER DEFAULT NULL",
    })
    ensure_columns(cursor, "descendant_peers", SIGNED_PAGE_COLUMNS["descendant_peers"])
    ensure_columns(cursor, "delegated_instances", SIGNED_PAGE_COLUMNS["delegated_instances"])
    ensure_columns(cursor, "local_instances", {
        "envs": "TEXT DEFAULT NULL",
        "arch": "TEXT DEFAULT NULL",
        "launch_cpu_bp": "INTEGER DEFAULT NULL",
        "launch_mem_bp": "INTEGER DEFAULT NULL",
        "launch_disk_bp": "INTEGER DEFAULT NULL",
        "launch_volatility": "REAL DEFAULT NULL",
        "launch_period_seconds": "INTEGER DEFAULT NULL",
        # The most disk that the instance may hold with its shares (its ``at_most``).
        # NULL: no ceiling, as on every row written before this column existed.
        "max_disk_space": "INTEGER DEFAULT NULL",
        "launched_at": "DATETIME DEFAULT NULL",
        # NULL on every row written before this column existed: none of them is
        # suspended.
        "suspended_at": "DATETIME DEFAULT NULL",
        # Why it is suspended: `out_of_balance`, or the internal failure that took its
        # VM down (`process_lost`, `guest_panic`). It decides what brings it back.
        "suspended_reason": "TEXT DEFAULT NULL",
        # 1: a fault of the node suspended it, and it pays nothing meanwhile (#970).
        "suspended_node_fault": "INTEGER NOT NULL DEFAULT 0",
        # How many times its VM was started again on its own disk, why the last time
        # (the reason it had been suspended for) and when. What lets an operator see a
        # crash loop, and what a restart of the daemon does not reset.
        "revive_count": "INTEGER NOT NULL DEFAULT 0",
        "last_revive_reason": "TEXT DEFAULT NULL",
        "last_revived_at": "DATETIME DEFAULT NULL",
        # When the first of the revives that failed in a row failed, NULL once one
        # works: what `instances.REVIVE_FAILURE_GRACE_SECONDS` counts from.
        "revive_failing_since": "DATETIME DEFAULT NULL",
        # The node wrote a notice to the service (#645) and waits for it. `stopping_until`
        # is the unix time at which the node stops the VM whatever happens. `stopping_kind`
        # is `stop` or `hibernate`, `stopping_reason` the reason that the stop or the
        # hibernation records. The stop always credits the father.
        # NULL on a row that is not stopping. The tick does not score such a row as lost,
        # and it ends the stop when the time has come or the VM has ended.
        "stopping_until": "REAL DEFAULT NULL",
        "stopping_kind": "TEXT DEFAULT NULL",
        "stopping_reason": "TEXT DEFAULT NULL",
    })
    ensure_columns(cursor, "delegated_instances", {
        "launched_at": "DATETIME DEFAULT NULL",
        # Set while the peer has the child suspended (issue #594): this node charges
        # nothing for it then, and stops it at the end of its own grace period.
        "suspended_at": "DATETIME DEFAULT NULL",
    })
    ensure_columns(cursor, "peer", {
        "last_ts": "INTEGER DEFAULT NULL",
        "advertisement": "BLOB DEFAULT NULL",
        "local_client_id": "TEXT DEFAULT NULL",
        # Issue #427: a peer registered from somebody else's gossip rather than one
        # this node dialled, was dialled by, or has paid. The automatic refill skips
        # it (see maintain.peer_deposits). 0 on every row written before the column
        # existed: those peers all arrived directly.
        "learned_via_gossip": "INTEGER NOT NULL DEFAULT 0",
        # Issue #769: why our balance on the peer is unknown, and since when.
        "balance_last_error": "TEXT DEFAULT NULL",
        "balance_error_since": "DATETIME DEFAULT NULL",
    })
    # A message of a conversation holds the signature of the node and its place in the chain.
    ensure_columns(cursor, "chat_messages", {
        "hash": "TEXT NOT NULL DEFAULT ''",
        "prev_hash": "TEXT NOT NULL DEFAULT ''",
        "signature": "TEXT NOT NULL DEFAULT ''",
    })
    # What a payment was *for*, as opposed to how far it got. A donation this node
    # paid out of its own earnings is not a payment to a peer, and `status` cannot say
    # so: it describes the lifecycle (communicated / accepted / rejected), which a
    # donation has just as much as any other payment. NULL is an ordinary payment,
    # which is every row written before this column existed.
    # The bytes of the whole proof: `proof` holds its descriptors by reference (#777).
    ensure_columns(cursor, "offchain_proofs", {"size": "INTEGER DEFAULT NULL"})
    ensure_columns(cursor, "payments", {
        "purpose": "TEXT DEFAULT NULL",
        "token_id": "TEXT DEFAULT NULL",
    })
    ensure_columns(cursor, "uri", {
        "peer_id": "TEXT DEFAULT NULL",
        "expiry_unix_timestamp": "INTEGER DEFAULT NULL",
        "transport": "TEXT DEFAULT NULL",
    })
    retire_slot_table(cursor)
    retire_peer_chat_tables(cursor)
    empty_claims_of_authoring_ids(cursor)
    remove_old_descriptor_rows(cursor)

    retire_unmetered_column(cursor)
    ensure_peer_address_uniqueness(cursor)
    forget_peer_rates_per_whole_unit(cursor)
    name_the_network_in_ledger_tags(cursor)
    backfill_uri_slot_index(cursor)


def backfill_uri_slot_index(cursor) -> None:
    """Fill ``uri_slot_index`` from the stored instances that are alive (#669).

    Idempotent: a row that exists is replaced by the same row. An instance that cannot be
    read has no rows, and a failure here never stops the node.
    """
    try:
        from protos import celaut_pb2
        cursor.execute(
            "SELECT id, serialized_instance FROM local_instances "
            "WHERE killed_at IS NULL AND serialized_instance IS NOT NULL"
        )
        for row in cursor.fetchall():
            stored = celaut_pb2.ServiceInstance()
            try:
                stored.ParseFromString(bytes(row[1]))
            except Exception:
                continue
            for uri_slot in stored.instance.uri_slot:
                for uri in uri_slot.uri:
                    cursor.execute(
                        "INSERT OR REPLACE INTO uri_slot_index "
                        "(ip, port, instance_id, internal_port) VALUES (?, ?, ?, ?)",
                        (uri.ip, uri.port, row[0], uri_slot.internal_port),
                    )
    except Exception as e:
        print(f"Could not fill the index of published addresses: {e}")


def retire_unmetered_column(cursor) -> None:
    """Replace ``clients.unmetered`` with ``clients.unlimited`` (issue #594).

    ``unmetered`` said "never charge this client" and nothing ever read it: the tick
    charged every instance, and a dev client only stayed alive because its balance was
    kept just above what it was about to spend. ``unlimited`` says what the operator
    actually wants, "keep this client funded": the maintenance thread tops its balance
    up to a target, with the same ledger rows as any other credit.

    The values carry over -- an unmetered client is an unlimited one -- and so does every
    dev client, since "the node's own dev clients are unlimited by default" has to hold
    for the ones that predate the column too. The values are copied only by the call that
    adds the new column, so what the operator chooses afterwards is never undone by a
    later start. On an SQLite too old to drop a column the old one stays, unused, and
    the drop is simply tried again; it is a no-op once the old column is gone.

    One-way: an older checkout writes ``unmetered`` on every new client and fails once
    the column is gone. docs/INSTALL.md lists it among the migrations that need a backup
    to go back.
    """
    try:
        columns = [row[1] for row in cursor.execute("PRAGMA table_info(clients)").fetchall()]
        if "unmetered" not in columns:
            return
        if "unlimited" not in columns:
            cursor.execute("ALTER TABLE clients ADD COLUMN unlimited INTEGER NOT NULL DEFAULT 0")
            cursor.execute("UPDATE clients SET unlimited = 1 WHERE unmetered = 1 OR id LIKE 'dev-%'")
        try:
            cursor.execute("ALTER TABLE clients DROP COLUMN unmetered")
            print("Replaced 'clients.unmetered' with 'clients.unlimited'.")
        except sqlite3.Error:
            pass
    except sqlite3.Error as e:
        print(f"Error replacing 'clients.unmetered': {e}")


def retire_slot_table(cursor) -> None:
    """Move a peer's addresses off the ``slot`` indirection and onto the peer itself.

    ``slot`` grouped a peer's URIs by ``internal_port`` so they could be matched
    against an ``Api.Slot`` of the same port number. A ``Peer.Uri`` now carries its own
    transport and protocol stack, so there is nothing left to match and nothing left
    for the row to hold -- its other column, ``transport_protocol``, was only ever
    written, never read back.

    Idempotent: a no-op once the table is gone.
    """
    try:
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='slot'")
        if not cursor.fetchone():
            return
        # Adopt the owning peer before the join disappears. Rows whose slot is already
        # missing are orphans and would be unreachable anyway, so they go.
        cursor.execute(
            "UPDATE uri SET peer_id = (SELECT s.peer_id FROM slot s WHERE s.id = uri.slot_id) "
            "WHERE peer_id IS NULL"
        )
        cursor.execute("DELETE FROM uri WHERE peer_id IS NULL")
        cursor.execute("DROP INDEX IF EXISTS idx_uri_slot_ip_port")
        cursor.execute("DROP INDEX IF EXISTS idx_slot_peer_port")
        cursor.execute("DROP TABLE slot")
        print("Retired the 'slot' table; peer URIs now hang off the peer directly.")
    except sqlite3.Error as e:
        print(f"Error retiring the slot table: {e}")


def retire_peer_chat_tables(cursor) -> None:
    """Drop the three chat tables that `chat_conversations` and `chat_messages` replace.

    The old design had a flat history per peer, a thread per client and conversations
    with a string id that either side chose. The new one has one kind of conversation
    (`client_id#number`), so there is no mapping that keeps the old rows true: they go.
    """
    try:
        for name in ("peer_chat_messages", "client_chat_messages", "peer_chat_conversations"):
            cursor.execute(f"DROP TABLE IF EXISTS {name}")
    except sqlite3.Error as e:
        print(f"Error retiring the old chat tables: {e}")


def ensure_peer_address_uniqueness(cursor) -> None:
    """Enforce one row per (peer, ip, port).

    ``add_peer_uri`` merges a peer's advertisement instead of clearing and reinserting
    it, and it runs concurrently: gRPC serves IntroducePeer on a 30-thread pool, and
    ``_execute`` commits each statement separately, so a plain SELECT-then-INSERT is
    not atomic. This index makes the upsert the database's job rather than a race the
    application hopes to win.

    Existing databases may already hold duplicates (created before this), so de-dup
    first -- keeping the lowest rowid -- or the CREATE fails.
    """
    try:
        cursor.execute('''
            DELETE FROM uri WHERE id > (
                SELECT MIN(k.id) FROM uri k
                WHERE k.peer_id = uri.peer_id AND k.ip = uri.ip AND k.port = uri.port
            )
        ''')
        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_uri_peer_ip_port ON uri (peer_id, ip, port)"
        )
    except sqlite3.Error as e:
        print(f"Error enforcing peer address uniqueness: {e}")


def forget_peer_rates_per_whole_unit(cursor) -> None:
    """Clear every peer's stored ``contract_instance.mu_per_unit``, once.

    ``ContractRate.mu_per_unit`` used to be MU per whole unit (1e9 per ERG by default)
    and is now MU per base unit (nanoERG, satoshi, a token's smallest unit). Nothing on
    the wire marked the change, so a stored peer rate cannot be told apart from a new
    one: read as per base unit, an old one is wrong by 10^9 (10^8 on Bitcoin). They are
    set to NULL -- "no rate known", which every reader already handles -- and each peer's
    next announcement stores its rate again; one from a node that still announces per
    whole unit is refused, as it declares no ledger (``manager._accept_contract``).

    This node's own rows (``peer_id = 'LOCAL'``) are not touched: they are written from
    its own config at startup. Run once, recorded in ``applied_migrations``: after it, a
    stored rate is per base unit and must survive a restart.
    """
    name = "peer_mu_per_unit_is_per_base_unit"
    try:
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS applied_migrations "
            "(name TEXT PRIMARY KEY, applied_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        cursor.execute("SELECT 1 FROM applied_migrations WHERE name = ?", (name,))
        if cursor.fetchone():
            return
        cursor.execute(
            "UPDATE contract_instance SET mu_per_unit = NULL WHERE peer_id != 'LOCAL'"
        )
        cleared = cursor.rowcount
        cursor.execute("INSERT INTO applied_migrations (name) VALUES (?)", (name,))
        if cleared:
            print(f"Cleared {cleared} peer rate(s) stored per whole unit; "
                  "peers announce them again per base unit.")
    except sqlite3.Error as e:
        print(f"Error clearing peer rates stored per whole unit: {e}")


# Tables whose `ledger` column held a chain name ("ergo", "bitcoin") before the tag named
# the network too. `contract_instance` is not here: it has the key of the ledger.
_LEDGER_COLUMNS = (
    ("payments", "ledger"),
    ("donation_accrual", "ledger"),
    ("donation_payouts", "ledger"),
    ("donations", "ledger"),
    ("donation_scan_state", "ledger"),
    ("ledger", "tag"),
)


def name_the_network_in_ledger_tags(cursor) -> None:
    """Move every stored ledger tag from the chain (``bitcoin``) to the network
    (``bitcoin-mainnet``), once.

    A ledger tag names the chain and the network now (``ledger_descriptors``). Before,
    it named only the chain, so a row could not say which network it was written on.

    The history and the debts (payments, donations, the double-spending cooldown) get the
    tag of the network this node is configured on now. That is the network they were most
    probably written on, and a debt must not be lost. Recorded in ``applied_migrations``.
    """
    name = "ledger_tags_name_the_network"
    try:
        cursor.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        tables = {row[0] for row in cursor.fetchall()}
        if "contract_instance" not in tables:
            # A new database: `create_tables` makes its tables, with no old name in them.
            return
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS applied_migrations "
            "(name TEXT PRIMARY KEY, applied_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        cursor.execute("SELECT 1 FROM applied_migrations WHERE name = ?", (name,))
        if cursor.fetchone():
            return
        from src.utils import ledger_descriptors

        renames = {
            ledger_descriptors.ERGO: ledger_descriptors.ergo_tag(),
            ledger_descriptors.BITCOIN: ledger_descriptors.bitcoin_tag(),
        }
        for table, column in _LEDGER_COLUMNS:
            if table not in tables:
                continue
            for old, new in renames.items():
                # OR IGNORE: a row that already exists with the new tag keeps its value,
                # and the old one stays as it was rather than stop the migration.
                cursor.execute(
                    f"UPDATE OR IGNORE {table} SET {column} = ? WHERE {column} = ?",
                    (new, old),
                )
        cursor.execute("INSERT INTO applied_migrations (name) VALUES (?)", (name,))
    except sqlite3.Error as e:
        print(f"Error moving the ledger tags to name the network: {e}")


def empty_claims_of_authoring_ids(cursor) -> None:
    """Delete the claims whose sides are ids ``<type>:<digest>``. A claim holds local
    hashes now, and no comparison finds an old row."""
    tables = (("descriptor_claim", "remote_id"), ("descriptor_claim_source", "remote_id"),
              ("descriptor_claim_basis", "claim_remote_id"))
    try:
        for table, column in tables:
            cursor.execute(f"DELETE FROM {table} WHERE instr({column}, ':') > 0")
    except sqlite3.Error as e:
        print(f"Error emptying the claims of descriptor ids: {e}")


# What `remove_old_descriptor_rows` does with a value of the old form. A row that is only
# the message is deleted. A row that holds other state (a peer, an instance, the state of a
# start) stays, and only the column is emptied.
_OLD_ROWS = (("offchain_proofs", "proof"), ("fault_evidence", "evidence"),
             ("successions", "by_old"), ("successions", "by_new"))
_OLD_COLUMNS = (
    ("peer", "advertisement", None),
    # NOT NULL. "unreadable" is what a reader gets for a signature that it cannot read.
    ("chat_messages", "signature", "unreadable"),
    ("delegated_instances", "start_statement", None),
    ("delegated_instances", "peer_statement_raw", None),
    ("delegated_instances", "serialized_instance", None),
    ("descendant_peers", "head_statement", None),
    ("descendant_peers", "receipt", None),
    ("start_refs", "instance", None),
    ("local_instances", "serialized_instance", None),
)


def remove_old_descriptor_rows(cursor) -> None:
    """Delete each stored message whose bibliography has the form before #803: a stub with
    the id ``<type>:<digest>``. No code reads it, and there is no conversion. A message with
    no stub is the same in the two forms, and stays. Recorded in ``applied_migrations``.
    """
    from src.utils import descriptor_store

    name = "descriptor_keys_are_local_hashes"

    def old(value) -> bool:
        if isinstance(value, str):  # The hexadecimal of a chat signature.
            try:
                value = bytes.fromhex(value)
            except ValueError:
                return False
        return descriptor_store.has_old_stub(value)

    try:
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS applied_migrations "
            "(name TEXT PRIMARY KEY, applied_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        cursor.execute("SELECT 1 FROM applied_migrations WHERE name = ?", (name,))
        if cursor.fetchone():
            return
        cursor.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        tables = {row[0] for row in cursor.fetchall()}
        # A dead instance takes no UPDATE (TRIGGERS). The triggers are off for this change
        # only, in one transaction with it.
        cursor.execute(f"SAVEPOINT {name}")
        triggers = cursor.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND name LIKE "
            "'trg_%_no_revive'").fetchall()
        for trigger in triggers:
            cursor.execute(f"DROP TRIGGER {trigger[0]}")
        changes = [(table, column, f"DELETE FROM {table} WHERE rowid = ?", ())
                   for table, column in _OLD_ROWS]
        changes += [(table, column, f"UPDATE {table} SET {column} = ? WHERE rowid = ?", (new,))
                    for table, column, new in _OLD_COLUMNS]
        for table, column, statement, values in changes:
            if table not in tables:
                continue
            # Read the ids first, then one value at a time: the values can be large.
            ids = [row[0] for row in cursor.execute(
                f"SELECT rowid FROM {table} WHERE {column} IS NOT NULL").fetchall()]
            for rowid in ids:
                row = cursor.execute(
                    f"SELECT {column} FROM {table} WHERE rowid = ?", (rowid,)).fetchone()
                if row is None or not old(row[0]):
                    continue
                cursor.execute(statement, values + (rowid,))
        for trigger in triggers:
            cursor.execute(trigger[1])
        cursor.execute("INSERT INTO applied_migrations (name) VALUES (?)", (name,))
        cursor.execute(f"RELEASE {name}")
    except BaseException as e:
        # Undo all of it for each error: the triggers must not stay dropped.
        print(f"Error removing the descriptor rows of the old form: {e}")
        try:
            cursor.execute(f"ROLLBACK TO {name}")
            cursor.execute(f"RELEASE {name}")
        except sqlite3.Error:
            pass  # The error came before the savepoint.
        if not isinstance(e, sqlite3.Error):
            raise


def ensure_columns(cursor, table_name: str, columns: dict) -> None:
    """Add any missing ``columns`` to ``table_name`` (idempotent).

    ``columns`` maps column name -> its SQL declaration (e.g. ``"TEXT DEFAULT NULL"``).
    A column already present is left untouched. Safe to run on every startup.
    """
    cursor.execute(f"PRAGMA table_info({table_name})")
    existing = {row[1] for row in cursor.fetchall()}  # row[1] = column name
    for column, declaration in columns.items():
        if column in existing:
            continue
        try:
            cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column} {declaration}")
            print(f"Added column '{column}' to '{table_name}' table.")
        except sqlite3.Error as e:
            print(f"Error adding column '{column}' to '{table_name}': {e}")

def migrate():
    """Run the migration script."""
    create_directory(STORAGE)

    conn = connect_to_database(DATABASE_FILE)
    if conn is None:
        return

    with conn:
        cursor = conn.cursor()
        create_tables(cursor)
        conn.commit()
        print("Database schema created and saved.")

    conn.close()
    print("Database connection closed.")

if __name__ == "__main__":
    migrate()
