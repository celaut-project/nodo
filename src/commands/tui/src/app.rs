use crate::cell::{self, Lever, LeverKind, LeverStatus, Organelle};
use crate::chat::{
    get_conversation_messages, ChatCardAction, ChatCompose, ChatEntry,
    ChatService,
    ChatMessageRow,
};
use crate::clients::{get_client_detail, get_clients, Client, ClientDetail};
use crate::energy::{self, EnergyEntry};
use crate::peers::{get_peer_detail, get_peers, Peer, PeerDetail};
use crate::schedule::{self};
use base64::Engine;
use prost::Message;
use ratatui::layout::{Position, Rect};
use ratatui::widgets::TableState;
use rusqlite::{Connection, OptionalExtension, Result as SqlResult};
use serde_yaml::Value;
use sha1::{Digest, Sha1};
use std::collections::{HashMap, HashSet, VecDeque};
use std::error;
use std::fs::{self, File};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::net::SocketAddr;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use sysinfo::{Disks, System};
use tokio::process::Command;
use tokio::task::JoinHandle;
use tui_tree_widget::TreeState;

/// Application result type.
pub type AppResult<T> = std::result::Result<T, Box<dyn error::Error>>;

const DATA_REFRESH_INTERVAL: Duration = Duration::from_secs(2);
/// Refresh the visible schedule clock independently of local data reads.
const CLOCK_REFRESH_INTERVAL: Duration = Duration::from_secs(5);
const WALLET_REFRESH_INTERVAL: Duration = Duration::from_secs(60);
/// How often the on-chain reputation report is re-read. Far slower than the wallet,
/// because it costs a paginated scan of the whole reputation contract and an opinion
/// changes when somebody publishes a transaction -- minutes apart at best. `r` forces
/// it, for the operator who has just been told a peer vouched for them.
const REPUTATION_REFRESH_INTERVAL: Duration = Duration::from_secs(300);
/// How often the donation report is re-read. Slower still than reputation: it reads
/// rows the node's own hourly indexing tick wrote, plus config, so refreshing it
/// faster than the tick that fills it in would only re-read the same numbers.
const DONATIONS_REFRESH_INTERVAL: Duration = Duration::from_secs(600);
/// How often this node's own announced resources are re-read (`nodo resources
/// --json`, issue #455). Ceilings, not headroom: they move when the machine, its
/// `host_limits` caps or its benchmark scores do, so there is no point asking often.
const OWN_RESOURCES_REFRESH_INTERVAL: Duration = Duration::from_secs(300);
/// How much demand history the SCHEDULE page reads back. A month shows the weekly shape
/// without letting one unusual day set the scale of the whole chart.
const DEMAND_HISTORY_DAYS: u16 = 30;
/// How much `energy_consumption` history the ENERGY page and the OVERVIEW card read
/// back (issue #442). 30 days, matching `RETENTION_DAYS` in
/// `src/manager/energy/monitor.py` -- so the ENERGY page's monthly median always
/// covers the whole month it claims to, rather than whatever fraction of it a
/// shorter fetch window would leave. At the default 60s sample interval this is
/// still only 720 hourly buckets: the chart itself only ever draws as many of the
/// most recent of them as the terminal is wide, and it is the medians underneath it
/// that need the rest.
const ENERGY_HISTORY_HOURS: u16 = 24 * 30;
/// Shortest gap between two counter samples that yields a meaningful rate. The
/// ordinary sweep is `DATA_REFRESH_INTERVAL` apart, but a forced refresh (after a
/// kill, or an `r` keypress) can land immediately after one; dividing a counter
/// delta by a few milliseconds of wall time produces noise, not a measurement.
const MIN_RATE_INTERVAL: Duration = Duration::from_millis(500);

pub mod protos {
    include!(concat!("protos", "/celaut.rs"));
}

/// The local records of the node (`protos/registry.proto`). They are not part of the
/// contract and never go on the wire.
pub mod registry {
    include!(concat!("protos", "/registry.rs"));
}

pub trait Identifiable {
    fn id(&self) -> &str;
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Page {
    Overview,
    Instances,
    /// The `nodo tunnel` processes running on this host: where each listens and
    /// what it reaches. Opened here or with `t` on INSTANCES; see `tunnels.rs`.
    Tunnels,
    /// Instances that were killed or died, kept after the fact: why, when, and the
    /// logs the node saved. Read-only; INSTANCES lists only the live ones. See
    /// `dead.rs`.
    Dead,
    Services,
    /// The `nodo pack` runs on this host, current and recent: what each packs, where
    /// it is, and the service id it produced. Launched here or with `p` on SERVICES;
    /// see `packs.rs`.
    Packs,
    /// Peers we talk to, and what we have paid them.
    Peers,
    /// Clients that talk to us, and what they have paid.
    Clients,
    /// Free-text conversations with peer operators (issue #431): every thread this
    /// node opened or one of its clients opened with it, plus each peer's topic-less
    /// history, merged into one sidebar sorted by recency.
    Chat,
    /// What this node has been paid, and what the network stakes on it — the two
    /// things it earns by being up.
    Earnings,
    /// The balance statement of every account this node keeps, and the movements
    /// behind each one (`nodo statement`); see `ledger.rs`.
    Ledger,
    /// The execution receipts of instances delegated to peers, and the faults found
    /// when a peer's statement contradicts them; see `receipts.rs`.
    Receipts,
    /// The claims of synonym and of subset between descriptors, and where each one
    /// comes from; the operator marks and removes `root` claims here (`nodo claims`);
    /// see `claims.rs`.
    Claims,
    /// The policy panel: what this node lets in, sells, trusts and says, as a set
    /// of named decisions rather than as a YAML tree.
    Cell,
    Pricing,
    /// The hours this node takes work in, drawn as a day rather than typed as two
    /// times: `activity_window` is one window even when it runs through midnight, and
    /// two separate fields cannot say so.
    Schedule,
    /// What the machine costs to run, as watts and as money (`energy:`). Its own page
    /// rather than a branch of All because the block is a dozen keys spread over
    /// five mutually exclusive measurement sources, and the comments that say which
    /// one applies to a given machine are the whole difference between a reading and
    /// a number somebody invented (issue #395).
    Energy,
    Config,
    Logs,
    /// The installation's own `docs/` folder: an index of every page, and the
    /// selected one rendered to read in place.
    Docs,
    /// What the node exposes and what it accepts, read from `nodo offer --json` and
    /// from `contract/` (issue #700); see `offer.rs`.
    Offer,
}

/// Which band of the tab bar a page belongs to.
///
/// A dozen tabs read as one undifferentiated row: nothing said where the read-only
/// pages stopped and the editors began, so finding one meant reading every title.
/// Four bands, each answering one question (issue #395).
///
/// A heavier rule inside a single row marked the boundaries without reducing what
/// had to be read. The bands are now the *primary* row and the active one's pages
/// the second: five things to read instead of twelve.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PageGroup {
    /// Where this node stands right now.
    Status,
    /// What is running here: instances, their tunnels, and the ones that died.
    Activity,
    /// What this node can run: the services in its registry, and the packs that
    /// put them there.
    Catalog,
    /// Who the node deals with: the peers it talks to, the clients that talk to it,
    /// and the conversations with their operators.
    Network,
    /// What being up has been worth.
    Money,
    /// What the node did, in its own words.
    Record,
    /// The pages that change the node rather than describe it.
    Settings,
    /// How the node works, as its own documentation says.
    Reference,
}

impl PageGroup {
    /// Group order, and the single source of truth for a group's index.
    ///
    /// Derived from [`Page::ALL`] in the sense that it must agree with it — pinned by
    /// a test — but written out, because the top row's order is a fact about the top
    /// row and a reader should be able to see it without folding twelve pages down
    /// into five.
    pub const ALL: [PageGroup; 8] = [
        PageGroup::Status,
        PageGroup::Activity,
        PageGroup::Catalog,
        PageGroup::Network,
        PageGroup::Money,
        PageGroup::Record,
        PageGroup::Settings,
        PageGroup::Reference,
    ];

    /// The short name on the group row.
    ///
    /// Not the name of the first page inside it: `OVERVIEW` happens to be its
    /// group's only page, but `INSTANCES` is not what `WORKLOAD` means, and a group
    /// labelled by its first member would send an operator looking for CLIENTS into
    /// a group that appears to be about instances.
    pub fn title(self) -> &'static str {
        match self {
            PageGroup::Status => "OVERVIEW",
            PageGroup::Activity => "WORKLOAD",
            PageGroup::Catalog => "CATALOG",
            PageGroup::Network => "NETWORK",
            PageGroup::Money => "EARNINGS",
            PageGroup::Record => "LOGS",
            PageGroup::Settings => "SETTINGS",
            PageGroup::Reference => "DOCS",
        }
    }

    /// The name on the group row when the full ones do not fit (issue #453). Four
    /// letters or fewer, so all six fit a 40-column terminal.
    pub fn short_title(self) -> &'static str {
        match self {
            PageGroup::Status => "OVER",
            PageGroup::Activity => "WORK",
            PageGroup::Catalog => "CAT",
            PageGroup::Network => "NET",
            PageGroup::Money => "EARN",
            PageGroup::Record => "LOGS",
            PageGroup::Settings => "SET",
            PageGroup::Reference => "DOCS",
        }
    }

    /// The pages in this group, in [`Page::ALL`] order.
    ///
    /// Filtered from `Page::ALL` rather than listed again: one place decides what is
    /// in a group and where it sits, so a page moved there cannot end up in one
    /// order on the second row and another in the hit test.
    pub fn pages(self) -> Vec<Page> {
        Page::ALL
            .iter()
            .copied()
            .filter(|page| page.group() == self)
            .collect()
    }

    /// Position in [`PageGroup::ALL`].
    pub fn index(self) -> usize {
        PageGroup::ALL
            .iter()
            .position(|group| *group == self)
            .unwrap_or(0)
    }
}

impl Page {
    /// Tab order, and the single source of truth for a page's index.
    ///
    /// Grouped rather than merely listed (issue #395): status, then the four pages
    /// that name what is happening and who with, then what it earned, then what it
    /// logged, then every page that *writes*. Logs moved above the editors because it
    /// is the last read-only page and belongs on that side of the divide; PEERS moved
    /// before SERVICES because a node's peers are what it has, and its services are
    /// what it can offer them. ENERGY sits among the editors with the other pages
    /// that own one config block.
    pub const ALL: [Page; 21] = [
        Page::Overview,
        // What is running here and who it runs for. Instances first because it is
        // what is happening now; peers before services because the peers are the
        // network this node is part of and the services are what it brings to it.
        Page::Instances,
        // Beside Instances: a tunnel is a way into one of them.
        Page::Tunnels,
        // Beside Instances too: it is where an instance goes when it stops.
        Page::Dead,
        Page::Services,
        // Beside Services: a pack is how a service gets into the registry.
        Page::Packs,
        // Who this node deals with, apart from what it runs: peers first because
        // they are the network it belongs to, then the clients it serves.
        Page::Peers,
        Page::Clients,
        // Beside Clients: both are "who is on the other end", and Chat is often
        // reached from noticing something worth telling that operator about.
        Page::Chat,
        // After the pages that name who we deal with, because it is the sum of
        // what dealing with them came to.
        Page::Earnings,
        // Beside Earnings: the signed statements and receipts that money is checked
        // against.
        Page::Ledger,
        Page::Receipts,
        // After the signed records: the claims are what the node trusts about the
        // descriptors of its peers, with the reputation that weighed them.
        Page::Claims,
        // The last page that only reads, and the boundary of the read-only half.
        Page::Logs,
        // The editors sit together and run from the most general to the most
        // specific: postures, then the three that own a decision with a shape of its
        // own -- prices as bars, the working day as a day, electricity as its own
        // block of keys -- then single keys.
        Page::Cell,
        Page::Pricing,
        Page::Schedule,
        Page::Energy,
        Page::Config,
        // Last, and a group of its own: it describes the node rather than being
        // part of it, and it is where an operator goes from any page above.
        Page::Docs,
        // After DOCS, in the same group: the contract that the docs describe.
        Page::Offer,
    ];

    pub fn title(self) -> &'static str {
        match self {
            Page::Overview => "OVERVIEW",
            Page::Instances => "INSTANCES",
            Page::Tunnels => "TUNNELS",
            Page::Dead => "DEAD",
            Page::Services => "SERVICES",
            Page::Packs => "PACKS",
            Page::Peers => "PEERS",
            Page::Clients => "CLIENTS",
            Page::Chat => "CHAT",
            Page::Earnings => "EARNINGS",
            Page::Ledger => "LEDGER",
            Page::Receipts => "RECEIPTS",
            Page::Claims => "CLAIMS",
            Page::Cell => "POLICIES",
            Page::Pricing => "PRICING",
            Page::Schedule => "SCHEDULE",
            Page::Energy => "ENERGY",
            Page::Config => "ALL",
            Page::Logs => "LOGS",
            Page::Docs => "DOCS",
            Page::Offer => "OFFER",
        }
    }

    /// The name on the page row when the full ones do not fit (issue #453): short
    /// enough that the widest group's six pages fit a 40-column terminal (unpadded).
    pub fn short_title(self) -> &'static str {
        match self {
            Page::Overview => "OVER",
            Page::Instances => "INST",
            Page::Tunnels => "TUNL",
            Page::Dead => "DEAD",
            Page::Services => "SERV",
            Page::Packs => "PACK",
            Page::Peers => "PEERS",
            Page::Clients => "CLNT",
            Page::Chat => "CHAT",
            Page::Earnings => "EARN",
            Page::Ledger => "LEDGR",
            Page::Receipts => "RCPT",
            Page::Claims => "CLAIM",
            Page::Cell => "POLICY",
            Page::Pricing => "PRICE",
            Page::Schedule => "SCHED",
            Page::Energy => "ENERGY",
            Page::Config => "ALL",
            Page::Logs => "LOGS",
            Page::Docs => "DOCS",
            Page::Offer => "OFFER",
        }
    }

    /// Which band this page belongs to. Only used to decide where a wider divider is
    /// drawn, so it has no ordering of its own: [`Page::ALL`] remains the one place
    /// order is written down, and a page moved there moves its group boundary with it.
    pub fn group(self) -> PageGroup {
        match self {
            Page::Overview => PageGroup::Status,
            Page::Instances
            | Page::Tunnels
            | Page::Dead => PageGroup::Activity,
            Page::Services | Page::Packs => PageGroup::Catalog,
            Page::Peers | Page::Clients | Page::Chat => PageGroup::Network,
            Page::Earnings | Page::Ledger | Page::Receipts | Page::Claims => PageGroup::Money,
            Page::Logs => PageGroup::Record,
            Page::Cell | Page::Pricing | Page::Schedule | Page::Energy | Page::Config => {
                PageGroup::Settings
            }
            Page::Docs | Page::Offer => PageGroup::Reference,
        }
    }
}

/// What a tab row draws at a given width: its titles, and the padding either side
/// of each.
///
/// The full titles with one space of padding when they fit; the short ones
/// ([`Page::short_title`]) when they do not; the short ones unpadded when even that
/// is too wide (issue #453). Chosen here, once, for both the drawing and the hit
/// test, so a click lands on the tab drawn under it whichever form was drawn.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TabRow {
    pub titles: Vec<&'static str>,
    pub padding: u16,
}

impl TabRow {
    fn fit(full: Vec<&'static str>, short: Vec<&'static str>, available: u16) -> Self {
        let needed = |titles: &[&str], padding: u16| -> usize {
            titles.iter().map(|title| title.chars().count() + 2 * padding as usize).sum::<usize>()
                + TAB_DIVIDER.chars().count() * titles.len().saturating_sub(1)
        };
        for (titles, padding) in [(&full, 1), (&short, 1)] {
            if needed(titles, padding) <= available as usize {
                return Self { titles: titles.clone(), padding };
            }
        }
        Self { titles: short, padding: 0 }
    }

    /// The bordered group row drawn `width` columns wide.
    pub fn groups(width: u16) -> Self {
        Self::fit(
            PageGroup::ALL.iter().map(|group| group.title()).collect(),
            PageGroup::ALL.iter().map(|group| group.short_title()).collect(),
            width.saturating_sub(2),
        )
    }

    /// `group`'s borderless page row drawn `width` columns wide.
    pub fn pages(group: PageGroup, width: u16) -> Self {
        let pages = group.pages();
        Self::fit(
            pages.iter().map(|page| page.title()).collect(),
            pages.iter().map(|page| page.short_title()).collect(),
            width,
        )
    }

    /// The padding as the string `Tabs::padding` takes.
    pub fn pad(&self) -> &'static str {
        if self.padding > 0 {
            " "
        } else {
            ""
        }
    }
}

/// The divider the `Tabs` widget draws between every pair of tabs.
///
/// One character, not `" │ "`: `Tabs` pads each title already, so both render the
/// same and the two spaces saved per divider are what kept CONFIG on screen at 140
/// columns. A tab bar that does not fit is a page that cannot be clicked.
pub const TAB_DIVIDER: &str = "│";
/// Which of a row of `titles` covers column `x`, given the row's own `Rect`.
///
/// Retraces what `Tabs` lays out rather than asking it — the widget keeps no hit
/// map. Each title sits in `padding` spaces either side, and tabs are joined by
/// [`TAB_DIVIDER`]. Measured in characters, not bytes.
///
/// One function for both rows so the group row and the page row cannot drift into
/// two slightly different pieces of arithmetic, which is the kind of bug that shows
/// up as a click landing on the neighbouring tab and gets worked around rather than
/// reported. `x_offset` is where the titles begin: the bordered group row starts one
/// column in, the borderless page row starts at its own left edge.
///
/// A title the row was too narrow to draw is not clickable: `Tabs` stops at the
/// row's inner edge, and so does this.
fn title_row_at(x: u16, area: Rect, row: &TabRow, x_offset: u16) -> Option<usize> {
    let divider_width = TAB_DIVIDER.chars().count() as u32;
    let right = area.x as u32 + area.width.saturating_sub(x_offset) as u32;
    let x = x as u32;
    if x >= right {
        return None;
    }
    let mut cursor = area.x as u32 + x_offset as u32;
    for (index, title) in row.titles.iter().enumerate() {
        if index > 0 {
            cursor += divider_width;
        }
        let width = title.chars().count() as u32 + 2 * row.padding as u32;
        if x >= cursor && x < cursor + width {
            return Some(index);
        }
        cursor += width;
    }
    None
}

/// Which group the click at column `x` on the group row landed on.
pub fn group_at(x: u16, area: Rect) -> Option<PageGroup> {
    title_row_at(x, area, &TabRow::groups(area.width), 1).map(|index| PageGroup::ALL[index])
}

/// Which page of `group` the click at column `x` on the page row landed on.
///
/// `None` for a group with one page, which draws no page row at all — a row
/// containing a single title that is already selected is a row that only costs the
/// pages below it a line.
pub fn page_at(x: u16, area: Rect, group: PageGroup) -> Option<Page> {
    let pages = group.pages();
    if pages.len() <= 1 {
        return None;
    }
    title_row_at(x, area, &TabRow::pages(group, area.width), 0).map(|index| pages[index])
}

/// How many rows below the first visible one a click at terminal row `y` lands, for a
/// table drawn in `area`. `None` when the click was on the border, the header, or
/// outside the table entirely.
///
/// The three-row lead-in is the block's top border, the header, and the blank line
/// `header_row` puts under it (`bottom_margin(1)`) — pinned by
/// `mouse_clicks::a_click_lands_on_the_row_under_the_pointer`, which reads it off a
/// real render rather than trusting this arithmetic.
/// Which visible row of the table drawn in `area` the pointer is over, if any.
///
/// Tests both axes. It used to take only `y`, which made every table's hit area the
/// full width of the terminal: on PRICING, where the table occupies the right-hand
/// 38% and two bar charts fill the rest, a click anywhere on the bars selected
/// whatever price row happened to share that line. The row highlight moved somewhere
/// the operator was not pointing, and `e` then edited it.
fn visible_row_at(position: Position, area: Rect) -> Option<usize> {
    const HEADER_ROWS: u16 = 3;
    if !area.contains(position) {
        return None;
    }
    let first_row = area.y + HEADER_ROWS;
    let last_row = area.y + area.height.checked_sub(1)?; // bottom border
    (area.height > HEADER_ROWS && position.y >= first_row && position.y < last_row)
        .then(|| (position.y - first_row) as usize)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum InputMode {
    Normal,
    /// The DOCS page's `/`: text to find on the open page.
    SearchDocs,
    /// The Know-your-Assumptions gate, shown once, before anything else is reachable
    /// (issue #395).
    ///
    /// The CLI has asked this since `nodo` first ran and records it in
    /// `storage/.acceptedkya`; `nodo tui` did not, so the one question the node is
    /// conditional on could be skipped by starting the console instead.
    ///
    /// An `InputMode` rather than a screen before the event loop, which is what makes
    /// it inescapable by construction: every key goes through `handle_key_events`,
    /// which dispatches on this enum before any page shortcut. Declining calls
    /// `quit()`, as the CLI exits non-zero -- a refusal is not a dismissible dialog.
    AcceptKya,
    Connect,
    EditConfig,
    /// A new element for the list the All page's selection points at.
    AddConfigItem,
    FilterConfig,
    /// The LOGS page's `/`: text a node log line must hold to be shown.
    FilterLogs,
    /// Amount entry for crediting/debiting the selected client's balance.
    CreditClient,
    /// Yes/no confirmation before a destructive action (delete service, kill instance).
    Confirm,
    /// Read-only, scrollable overlay (e.g. `nodo inspect` output).
    Details,
    /// Profile picker on the POLICIES page: choose a posture, then confirm its diff.
    PickProfile,
    /// Which of the config keys behind one POLICIES lever to edit (issue #414).
    ///
    /// A lever stands for several keys, and used to answer `e` with a read-only
    /// list that ended by sending the operator to the All page. This is that
    /// list made actionable, over exactly the same keys.
    PickLeverKey,
    /// Confirmation showing every key a lever or profile would change, before any
    /// of them is written. A posture is a dozen keys, and writing them without
    /// showing them is the failure this page exists to prevent.
    ConfirmWrites,
    /// Naming a new `ui.DISPLAY_UNIT`, reached by picking `custom…` off its picker.
    ///
    /// A display unit outside the built-in ones is only real once it has a rate
    /// (`src/utils/monetary.py::display_unit` refuses one with none), so this does
    /// not just set `ui.DISPLAY_UNIT` -- it takes a name and a MU-per-unit ratio
    /// together and writes both `ui.DISPLAY_UNIT` and `ui.UNITS.<name>.MU_PER_UNIT`
    /// in the one transaction, the same way a POLICIES profile writes a dozen keys
    /// rather than leaving the node to run on a partial edit.
    AddCustomUnit,
    /// The tokens this node accepts besides ERG, reached from the POLICIES page's
    /// `assets` lever: the list, with `a` to add one and `d` to remove the selected.
    EditAssets,
    /// The form for one new asset, inside the assets modal (see [`AssetForm`]).
    AddAsset,
    /// The env vars of a service whose execution was just confirmed
    /// (see [`crate::env_form`]).
    ExecuteEnvs,
    /// CHAT page, new-chat wizard step 1: pick which peer to start a chat with,
    /// narrowed by typing (issue: TUI chat/peers/clients redesign).
    PickChatPeer,
    /// CHAT page, new-chat wizard step 2: typing the topic. A topic is always
    /// required: each run of the wizard opens a new conversation.
    NewChatTopic,
    /// CHAT page, the final step of the wizard, and the reply box: a real, possibly multi-line
    /// message, docked in the conversation pane rather than a centered popup --
    /// `Enter` inserts a newline here instead of submitting (see `handler.rs`).
    ComposeChatMessage,
    /// SERVICES page: the hash of a service this node does not hold, to ask the
    /// network for with `nodo get` (issue #438).
    GetService,
    /// A new tunnel: `<slot> [flags]` from INSTANCES (`t`, to the selected
    /// instance) or `<instance> <slot> [flags]` from TUNNELS (`n`).
    NewTunnel,
    /// PACKS page (`n`) or SERVICES (`p`): a folder or an https git URL to pack. Tab
    /// completes folder names.
    NewPack,
    /// The CLAIMS page's `a`: the ids and the kind of a claim to mark as `root`.
    NewClaim,
    /// CHAT page, a step of `ComposeChatMessage`: which of this node's services to
    /// attach to the message as a card (issue #438). Esc goes back to the message
    /// rather than dropping it.
    PickChatService,
    /// A right-click menu of the clicked row's actions (issue #438). Choosing an
    /// entry presses its key, in Normal mode, as if it had been typed.
    ContextMenu,
}

/// How the `EditConfig` popup should let the user set a value, chosen from the
/// entry's inferred YAML type (and, for a handful of known keys, a fixed set of
/// accepted values) rather than always falling back to freeform text.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum EditKind {
    /// Freeform YAML literal (the original behaviour) — strings, secrets, lists,
    /// objects, and anything else with no more specific editor.
    Text,
    /// A checkbox: Space/←/→ toggles, no character input.
    Bool,
    /// A number: ↑/↓ steps by 1 on top of ordinary typing.
    Number,
    /// A closed set of accepted values (e.g. `network.DELEGATION_TUNNEL_POLICY`):
    /// ↑/↓ cycles through them on top of ordinary typing.
    Enum(Vec<String>),
}

/// Fixed value sets for config keys whose comment in `config.example.yaml` documents
/// a closed set of options. Listing a value here claims it is a real, working one.
///
/// Not necessarily the *complete* set a key accepts: `Enum` adds an ↑/↓ cycle on top
/// of ordinary typing, and `save_config_edit` validates as YAML rather than against
/// this list. So `hashing.HASH` belongs here despite also accepting a hex hash-id.
pub fn known_enum_values(path: &str) -> Option<&'static [&'static str]> {
    match path {
        "network.DELEGATION_TUNNEL_POLICY" => Some(&["auto", "always", "never"]),
        "hashing.HASH" => Some(&["sha2_256", "sha3_256", "shake_256", "blake2b_256"]),
        // Tor for .onion peers: `auto` uses nodo's own copy if it is installed, `true`
        // also installs it on the next start, `false` never.
        "routing.tor.ENABLED" => Some(&["auto", "true", "false"]),
        // The colour scheme, cycled with ↑/↓ rather than typed (issue #395). The one
        // key on this page whose whole set is known and short, and the one where a
        // typo costs nothing — an unrecognised name falls back to the default rather
        // than refusing to draw.
        "ui.THEME" => Some(&crate::theme::NAMES),
        _ => None,
    }
}

/// Picking this off the `ui.DISPLAY_UNIT` picker does not set the unit to a value
/// literally named "custom" -- it opens [`InputMode::AddCustomUnit`], which asks for
/// a real name and a rate instead. Not a valid YAML scalar on its own (the ellipsis),
/// so it can never be saved by mistake as if it were an ordinary option.
pub const CUSTOM_UNIT_OPTION: &str = "custom…";

/// What `ui.DISPLAY_UNIT` can be set to right now: `mu`, `erg`, `btc` once
/// `ledgers.bitcoin.payments.MU_PER_SATOSHI` is a positive rate, and whatever the
/// operator already declared under `ui.UNITS`, in that order, with
/// [`CUSTOM_UNIT_OPTION`] last.
///
/// Unlike `known_enum_values`, this reads `document`: which units exist depends on
/// what is configured, not on a fixed list the binary ships with. A name already on
/// this list will not be offered twice.
fn display_unit_options(document: Option<&Value>) -> Vec<String> {
    let mut options = vec!["mu".to_string(), "erg".to_string()];
    let bitcoin_configured = yaml_scalar(
        document,
        &["ledgers", "bitcoin", "payments", "MU_PER_SATOSHI"],
    )
    .and_then(|value| value.parse::<f64>().ok())
    .is_some_and(|value| value > 0.0);
    if bitcoin_configured {
        options.push("btc".to_string());
    }
    let declared = document
        .and_then(|document| document.get("ui"))
        .and_then(|ui| ui.get("UNITS"))
        .and_then(|units| units.as_mapping());
    if let Some(declared) = declared {
        for key in declared.keys() {
            if let Some(name) = key.as_str() {
                if !options.iter().any(|existing| existing == name) {
                    options.push(name.to_string());
                }
            }
        }
    }
    options.push(CUSTOM_UNIT_OPTION.to_string());
    options
}

/// Parse and validate `"<name> <rate>"`, typed into [`InputMode::AddCustomUnit`],
/// against `existing` (a [`display_unit_options`] list, so the sentinel and every
/// unit already on offer are covered by the same check). `Ok` gives the two writes
/// `save_custom_unit` applies together: the unit's own name, lower-cased, and its
/// `MU_PER_UNIT` rate exactly as typed (a decimal literal, kept as a string so it
/// reaches `yq` unrounded).
fn parse_custom_unit(input: &str, existing: &[String]) -> Result<(String, String), String> {
    let Some((name, rate)) = input.trim().split_once(char::is_whitespace) else {
        return Err("Type a name and a MU-per-unit rate, separated by a space".to_string());
    };
    let name = name.trim().to_lowercase();
    let rate = rate.trim();
    if name.is_empty()
        || !name
            .chars()
            .all(|character| character.is_ascii_alphanumeric() || character == '_')
    {
        return Err("Unit name must be letters, digits or underscore".to_string());
    }
    if existing.iter().any(|option| option == &name) || name == "custom" {
        return Err(format!("\"{name}\" is already a unit; pick another name"));
    }
    let Ok(rate_value) = rate.parse::<f64>() else {
        return Err("MU per unit must be a positive number".to_string());
    };
    if !(rate_value.is_finite() && rate_value > 0.0) {
        return Err("MU per unit must be a positive number".to_string());
    }
    Ok((name, rate.to_string()))
}

/// A destructive action awaiting user confirmation.
#[derive(Debug, Clone)]
pub enum PendingAction {
    DeleteService { id: String, label: String },
    KillInstance { id: String, label: String },
    /// Put an instance in hibernation: `nodo hibernate`. Confirmed because its VM stops
    /// and its memory and processes are lost, and only a resize wakes it again.
    HibernateInstance { id: String, label: String },
    /// Start an instance of a service. Confirmed like the destructive ones because
    /// what it does is spend: the instance is funded out of this node's balance the
    /// moment it launches, and goes on burning MU until something stops it.
    ExecuteService { id: String, label: String },
    DisconnectPeer { id: String, label: String },
    /// Choose a peer this node only learned over the network: `nodo connect <target>`.
    /// Confirmed because a chosen peer is funded by the automatic refill.
    ChoosePeer { label: String, target: String },
    /// Re-fetch every peer and our balance there. Confirmed because it contacts all of
    /// them, which is heavy on network and disk I/O.
    RefreshPeers,
    /// Stop a running tunnel. Confirmed because whatever is connected through it is
    /// cut off, and reopening it may not get the same local port back.
    CloseTunnel { id: String, label: String },
    /// Open a tunnel (`t` on INSTANCES, `n` on TUNNELS). Confirmed because every
    /// connection through it spends `pricing.TUNNEL_OPEN_MU` of the instance's balance;
    /// the question says how much.
    OpenTunnel { label: String, args: Vec<String> },
    /// Remove the `operator` source of a claim: `nodo claims remove`. Confirmed because
    /// the node removes the claims that need it, in cascade.
    RemoveClaim { claim: Box<crate::claims::Claim>, label: String },
    /// Stop a running pack. Confirmed because the build so far is thrown away.
    CancelPack { id: String, label: String },
    /// Remove one element from a list in config.yaml. Confirmed like the others
    /// because dropping an entry from, say, a network policy loosens it silently.
    DeleteConfigItem {
        path: Vec<ConfigPathSegment>,
        label: String,
    },
    /// Apply a set of config keys — one cell lever, or a whole profile — after the
    /// operator has seen every key it changes.
    ApplyWrites {
        label: String,
        writes: Vec<(String, String)>,
    },
    /// Open the value editor on a lever's key once the operator has read what
    /// replacing it costs. Nothing is written by this: it only lets the editor open.
    EditLever {
        lever: &'static Lever,
        path: &'static str,
    },
}

/// The `nodo` invocation a confirmed [`PendingAction`] turns into, and the label its
/// outcome is reported under. Destructive actions go through the CLI the operator
/// would type, so the TUI can never do something `nodo` cannot.
///
/// `None` where there is no equivalent: no `nodo` subcommand edits a single config
/// key, which is why the config editor writes through `yq`.
pub(crate) fn pending_command(action: PendingAction) -> Option<(String, Vec<String>)> {
    match action {
        PendingAction::DeleteService { id, label } => Some((
            format!("Delete service {label}"),
            vec!["remove".to_string(), id],
        )),
        PendingAction::KillInstance { id, label } => {
            Some((format!("Kill instance {label}"), vec!["kill".to_string(), id]))
        }
        PendingAction::HibernateInstance { id, label } => Some((
            format!("Hibernate instance {label}"),
            vec!["hibernate".to_string(), id],
        )),
        PendingAction::ExecuteService { id, label } => Some((
            format!("Execute service {label}"),
            crate::env_form::execute_args(&id, &[]),
        )),
        PendingAction::DisconnectPeer { id, label } => Some((
            format!("Forget peer {label}"),
            vec!["disconnect".to_string(), id],
        )),
        PendingAction::ChoosePeer { label, target } => Some((
            format!("Choose peer {label}"),
            vec!["connect".to_string(), target],
        )),
        PendingAction::RefreshPeers => {
            Some(("Refresh peers".to_string(), vec!["refresh_peers".to_string()]))
        }
        PendingAction::CloseTunnel { id, label } => Some((
            format!("Close tunnel {label}"),
            vec!["tunnel_close".to_string(), id, "--json".to_string()],
        )),
        PendingAction::RemoveClaim { claim, label } => Some((
            format!("Remove claim {label}"),
            crate::claims::remove_args(&claim),
        )),
        PendingAction::DeleteConfigItem { .. } => None,
        PendingAction::ApplyWrites { .. } => None,
        PendingAction::OpenTunnel { label, args } => Some((label, args)),
        PendingAction::CancelPack { id, label } => Some((
            format!("Cancel pack {label}"),
            vec!["pack_cancel".to_string(), id, "--json".to_string()],
        )),
        PendingAction::EditLever { .. } => None,
    }
}

/// One configuration change, as the transaction that applies it.
///
/// The write and whatever makes the node read it are a single step, and the file is
/// put back if that step fails. Every editor in this TUI goes through this same
/// transaction: raw config, prices and cell levers alike.
#[derive(Debug, Clone)]
struct ConfigWrite {
    /// What the status line calls this change.
    label: String,
    /// The `yq` expression to apply in place. Several key assignments may be
    /// chained with `|`, which is what makes a lever or a profile one write.
    expression: String,
    /// Values handed to `yq` through the environment, never interpolated into the
    /// expression, so nothing an operator types can be read as yq syntax. `env()`
    /// (not `strenv()`) parses each one, which is what keeps a number a number.
    values: Vec<(String, String)>,
    follow_up: ConfigFollowUp,
}

/// What the interface has to do once a transaction lands, beyond the reload every
/// one of them does.
#[derive(Debug, Clone)]
enum ConfigFollowUp {
    None,
    /// Open a config-tree branch: a list that was empty was a leaf and became a
    /// section, so an element appended to it would be written but invisible.
    OpenBranch(Vec<String>),
    /// Move the config-tree selection: every index after a removed element shifts
    /// down, so the selection cannot stay on a position that now holds something
    /// else.
    SelectNode(Vec<String>),
}

/// How far a configuration change got.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Applied {
    /// Written, and the node restarted and came back serving with it.
    Restarted,
    /// Written while nothing was serving on the gateway port. There is no running
    /// node to disagree with the file, so the change stands and the next start
    /// reads it.
    NotRunning,
    /// Written to config.pending.yaml and not to config.yaml. Restarting the node
    /// stops its instances and this process cannot do it, so the node picks the
    /// file up the next time it starts.
    Staged,
}

/// Result of a configuration transaction.
#[derive(Debug)]
struct ConfigTransaction {
    label: String,
    result: Result<Applied, String>,
}

/// One `yq` expression that assigns every key in `writes`, and the environment
/// each value travels in.
///
/// Chained with `|` so a whole posture is one in-place edit: one backup, one
/// restart, and no window in which the file holds half a profile. Each value gets
/// its own variable because they are passed through the environment rather than
/// interpolated into the expression -- nothing an operator types can be read as yq
/// syntax, and `env()` (not `strenv()`) parses it, so a number stays a number and a
/// list stays a list.
fn chained_write(writes: &[(String, String)]) -> (String, Vec<(String, String)>) {
    let mut expressions: Vec<String> = Vec::with_capacity(writes.len());
    let mut values: Vec<(String, String)> = Vec::with_capacity(writes.len());
    for (index, (path, value)) in writes.iter().enumerate() {
        let variable = format!("NODO_TUI_V{index}");
        let segments = crate::cell::path_segments(path);
        expressions.push(format!(
            "{} = env({variable})",
            yq_path_expression(&segments)
        ));
        values.push((variable, value.clone()));
    }
    (expressions.join(" | "), values)
}

/// Whether this process could drive systemd, i.e. whether `nodo daemon restart`
/// would get past its euid check (`daemon_command`, src/commands/daemon.py).
///
/// Asked here rather than by trying the restart and reading the failure: the point
/// is to warn before the value is typed.
///
/// `#[cfg(unix)]` because the shipped targets are `tui-linux-*`; the fallback keeps
/// a non-Unix build compiling.
#[cfg(unix)]
fn is_root() -> bool {
    // SAFETY: `geteuid` takes no arguments, touches no memory, and cannot fail.
    unsafe { libc::geteuid() == 0 }
}

#[cfg(not(unix))]
fn is_root() -> bool {
    false
}

/// Longest a `nodo daemon restart` may take before it is called failed.
const RESTART_TIMEOUT: Duration = Duration::from_secs(180);
/// Longest to wait for the node to accept connections again after a restart.
/// Cloud Hypervisor assets, the database migration and the gateway reachability
/// probe all happen before the port opens, so this is generous on purpose.
const NODE_READY_TIMEOUT: Duration = Duration::from_secs(120);
/// Gap between two checks of the gateway port while waiting for the node.
const NODE_READY_POLL: Duration = Duration::from_millis(500);

/// Back up config.yaml, apply the change, restart the node, and restore the backup
/// if the node does not come back.
///
/// The invariant: **what the file says is what the running node loaded.** A change
/// that cannot be restarted into is undone rather than left on disk, so the operator
/// is never handed a node whose behaviour and configuration disagree.
///
/// Also the single place that invalidates the gateway-port verdict: the node skips
/// its startup probe while `<CACHE>/gateway_port_passed` holds, and a port edited
/// here has never been proven. Compared before and after rather than matched against
/// the expression, since only the value matters.
async fn apply_config_change(
    yq: PathBuf,
    config: PathBuf,
    cache: PathBuf,
    write: ConfigWrite,
) -> ConfigTransaction {
    let label = write.label.clone();
    let fail = |error: String| ConfigTransaction {
        label: label.clone(),
        result: Err(error),
    };

    // Asked before the write, because the change may be to the port itself: what
    // decides whether a restart is owed is whether a node is serving now.
    let port_before = read_gateway_port(&config);
    let plaintext_before = read_gateway_plaintext_port_raw(&config);
    let was_serving = match restart_required(port_before.as_deref()).await {
        Ok(required) => required,
        Err(error) => return fail(error),
    };
    // A staged file takes every later edit, serving or not: the node swaps it in
    // when it starts, so a write to config.yaml would be overwritten by it.
    let pending = pending_config_path(&config);
    if pending.is_file() || (was_serving && !is_root()) {
        return stage_config_change(&yq, &config, &pending, &write, label).await;
    }

    let backup = match backup_config(&config) {
        Ok(backup) => backup,
        Err(error) => return fail(format!("Could not create config backup: {error}")),
    };

    let mut command = Command::new(&yq);
    command
        .arg("e")
        .arg("-i")
        .arg(&write.expression)
        .arg(&config);
    for (variable, value) in &write.values {
        command.env(variable, value);
    }
    match command.output().await {
        Ok(output) if output.status.success() => {}
        Ok(output) => {
            return fail(format!(
                "yq could not update configuration: {}",
                String::from_utf8_lossy(&output.stderr).trim()
            ))
        }
        Err(error) => return fail(format!("Could not run {}: {error}", yq.display())),
    }

    let tls_moved = read_gateway_port(&config) != port_before;
    let plaintext_moved = read_gateway_plaintext_port_raw(&config) != plaintext_before;
    forget_gateway_verdicts(&config, &cache, tls_moved, plaintext_moved);

    if !was_serving {
        return ConfigTransaction {
            label,
            result: Ok(Applied::NotRunning),
        };
    }

    match restart_node().await {
        Ok(()) => {}
        Err(error) => {
            return fail(revert(&backup, &config, &format!("{label} NOT applied: {error}")));
        }
    }

    // A restart command that returned successfully is not yet a node that serves:
    // systemd reports the unit started, and the process still has its assets,
    // migrations and reachability probe ahead of it. The port answering is the only
    // evidence that the new configuration was actually loadable.
    if !wait_until_serving(&config).await {
        let message = revert(
            &backup,
            &config,
            &format!(
                "{label} NOT applied: nodo did not come back within {}s",
                NODE_READY_TIMEOUT.as_secs()
            ),
        );
        // Best effort: bring the node back up on the configuration that was working
        // before, so a failed change costs the operator a change and not their node.
        let _ = restart_node().await;
        return fail(message);
    }

    ConfigTransaction {
        label,
        result: Ok(Applied::Restarted),
    }
}

/// Apply the change to config.pending.yaml and leave config.yaml, and the node,
/// alone. The file is made from config.yaml when it does not exist yet.
async fn stage_config_change(
    yq: &Path,
    config: &Path,
    pending: &Path,
    write: &ConfigWrite,
    label: String,
) -> ConfigTransaction {
    let fail = |error: String| ConfigTransaction {
        label: label.clone(),
        result: Err(error),
    };
    let created = !pending.is_file();
    if created {
        if let Err(error) = fs::copy(config, pending) {
            return fail(format!("Could not create {}: {error}", pending.display()));
        }
        keep_config_owner(config, pending);
    }
    let mut command = Command::new(yq);
    command
        .arg("e")
        .arg("-i")
        .arg(&write.expression)
        .arg(pending);
    for (variable, value) in &write.values {
        command.env(variable, value);
    }
    let failure = match command.output().await {
        Ok(output) if output.status.success() => None,
        Ok(output) => Some(format!(
            "yq could not update configuration: {}",
            String::from_utf8_lossy(&output.stderr).trim()
        )),
        Err(error) => Some(format!("Could not run {}: {error}", yq.display())),
    };
    if let Some(error) = failure {
        if created {
            let _ = fs::remove_file(pending);
        }
        return fail(error);
    }
    ConfigTransaction {
        label,
        result: Ok(Applied::Staged),
    }
}

/// Drop what is known about a gateway port an edit just moved: the "proven
/// reachable" marker the node would skip its probe on, and the pending notice --
/// with its command and port companions -- that `nodo` and the TUI report from.
///
/// Both halves, as `ConfigManager.set` does on the Python side. Dropping only the
/// marker (issue #438) left the notice about the old port on disk: the alert then
/// named the new port and the old port's firewall command, the operator opened the
/// old one, restarted, and only then heard about the port the node actually used.
///
/// A moved TLS port moves the plaintext one too: `auto` is GATEWAY_PORT + 1 (see
/// ConfigManager.get_plaintext_gateway_port), even when GATEWAY_PLAINTEXT_PORT
/// itself was never touched by this write.
fn forget_gateway_verdicts(config: &Path, cache: &Path, tls_moved: bool, plaintext_moved: bool) {
    if tls_moved {
        let _ = fs::remove_file(cache.join("gateway_port_passed"));
        for path in crate::alerts::notice_files(config, crate::alerts::GATEWAY_NOTICE_FILE) {
            let _ = fs::remove_file(path);
        }
    }
    if tls_moved || plaintext_moved {
        let _ = fs::remove_file(cache.join("gateway_plaintext_port_passed"));
        for path in
            crate::alerts::notice_files(config, crate::alerts::GATEWAY_PLAINTEXT_NOTICE_FILE)
        {
            let _ = fs::remove_file(path);
        }
    }
}

/// Put `backup` back over `config`, and say what state that leaves things in.
///
/// The backup is removed once it has been restored: it is byte-identical to the
/// file beside it and records no change that was ever kept. A backup that could NOT
/// be restored is kept and named, because it is then the only copy of the working
/// configuration.
fn revert(backup: &Path, config: &Path, reason: &str) -> String {
    match fs::copy(backup, config) {
        Ok(_) => {
            let _ = fs::remove_file(backup);
            format!("{reason} • config.yaml restored")
        }
        Err(error) => format!(
            "{reason} • COULD NOT RESTORE config.yaml ({error}) — the previous file is {}",
            backup.display()
        ),
    }
}

/// Restart the node through the same command an operator would type.
///
/// `nodo daemon restart` drives systemd and needs root, and it exits non-zero when
/// it could not do that -- which is what makes "the node was restarted" a fact here
/// rather than a hope (`src/commands/daemon.py`).
async fn restart_node() -> Result<(), String> {
    let output = tokio::time::timeout(
        RESTART_TIMEOUT,
        Command::new("nodo")
            .arg("daemon")
            .arg("restart")
            .kill_on_drop(true)
            .output(),
    )
    .await
    .map_err(|_| {
        format!(
            "nodo daemon restart timed out after {}s",
            RESTART_TIMEOUT.as_secs()
        )
    })?
    .map_err(|error| format!("could not run nodo daemon restart: {error}"))?;
    if output.status.success() {
        return Ok(());
    }
    let reason = failure_reason(&output);
    Err(if reason.is_empty() {
        "nodo daemon restart failed".to_string()
    } else {
        reason
    })
}

// A temporarily closed gateway is not evidence that the daemon is stopped.
fn restart_decision(state: &str, serving: bool) -> Result<bool, String> {
    match state.trim() {
        "active" | "activating" | "reloading" | "deactivating" => Ok(true),
        "inactive" | "failed" if !serving => Ok(false),
        _ if serving => Ok(true),
        _ => Err("Cannot determine nodo.service state; configuration unchanged. Check nodo daemon status.".into()),
    }
}

async fn restart_required(port: Option<&str>) -> Result<bool, String> {
    let serving = serving_on(port).await;
    let output = tokio::time::timeout(Duration::from_secs(5),
        Command::new("systemctl").args(["show", "nodo.service", "--property=ActiveState", "--value"])
            .kill_on_drop(true).output()).await;
    let state = match output {
        Ok(Ok(output)) if output.status.success() => String::from_utf8_lossy(&output.stdout).into_owned(),
        _ => String::new(),
    };
    restart_decision(&state, serving)
}

/// Whether anything is serving on the gateway port.
///
/// The same question `nodo info` asks (`is_nodo_service_running` in nodo.py): a
/// connection to the port, rather than a systemd unit state, so a node someone
/// started by hand counts as running too. `auto` and `0` are not ports and read as
/// nothing serving.
async fn serving_on(port: Option<&str>) -> bool {
    let Some(port) = port.and_then(|port| port.trim().parse::<u16>().ok()) else {
        return false;
    };
    if port == 0 {
        return false;
    }
    let address = SocketAddr::from(([127, 0, 0, 1], port));
    tokio::time::timeout(
        Duration::from_millis(500),
        tokio::net::TcpStream::connect(address),
    )
    .await
    .map(|attempt| attempt.is_ok())
    .unwrap_or(false)
}

/// Wait for the node to accept connections on `port` again, up to
/// `NODE_READY_TIMEOUT`. False means it never did.
async fn wait_until_serving(config: &Path) -> bool {
    let deadline = Instant::now() + NODE_READY_TIMEOUT;
    loop {
        if serving_on(read_gateway_port(config).as_deref()).await {
            return true;
        }
        if Instant::now() >= deadline {
            return false;
        }
        tokio::time::sleep(NODE_READY_POLL).await;
    }
}

/// What to report a failed command by: its stderr, or its stdout when the command
/// printed the reason there. `nodo daemon restart` prints its permission refusal on
/// stdout, and reporting an empty stderr would drop the one line that explains it.
fn failure_reason(output: &std::process::Output) -> String {
    let stderr = String::from_utf8_lossy(&output.stderr);
    if stderr.trim().is_empty() {
        first_line(&String::from_utf8_lossy(&output.stdout))
    } else {
        first_line(&stderr)
    }
}

/// What to do with a background command's output once it finishes.
#[derive(Debug, Clone)]
pub(crate) enum CommandKind {
    /// Append output to the action log and report status.
    Generic,
    /// Render stdout in the Details overlay (carries the service id for the title).
    Inspect(String),
    /// Report the command's own last line of stdout as the status. For commands
    /// that print their outcome rather than exit non-zero on it: `nodo get` says
    /// "not a valid service hash" and "queued" alike with a zero exit, so
    /// `Generic`'s "completed" would read the same for both.
    Report,
    /// `nodo tunnel --detach --json` / `nodo tunnel_close --json`: the status comes
    /// from the one JSON object, whose `error` is on stdout (`tunnels::outcome_status`).
    Tunnel,
    /// `nodo pack --detach --json` / `nodo pack_cancel --json`, read the same way
    /// (`packs::outcome_status`).
    Pack,
    /// `nodo service_envs <id> --json` for a confirmed execution: opens the env var
    /// form, or runs `nodo execute` when the service asks for none.
    ServiceEnvs { id: String, label: String },
    /// `nodo claims accept` / `nodo claims remove --json`, read the same way
    /// (`claims::outcome_status`).
    Claims,
    /// `nodo invite`: its stdout is the QR code, shown in the Details overlay.
    Invite,
}

/// Result of a background `nodo` invocation.
#[derive(Debug)]
pub(crate) struct CommandOutcome {
    kind: CommandKind,
    label: String,
    stdout: String,
    stderr: String,
    success: bool,
}

/// Scrollable read-only overlay contents.
#[derive(Debug, Clone)]
pub struct DetailsView {
    pub title: String,
    pub lines: Vec<String>,
    pub scroll: usize,
}

/// One `payments` row, as the detail cards show it. The amount stays in raw MU and is
/// rendered in the operator's display unit at draw time, like every other balance here.
#[derive(Debug, Clone)]
pub struct PaymentRow {
    pub created_at: String,
    pub amount: String,
    /// `communicated` / `unacknowledged` / `accepted` / `rejected` — see the
    /// `payments` table. `unacknowledged` is the one worth reading: money left and
    /// no balance arrived.
    pub status: String,
    pub tx_id: String,
    pub deposit_token: String,
}

/// One `reputation_events` row: what moved a score, by how much, and why.
#[derive(Debug, Clone)]
pub struct ReputationEvent {
    pub created_at: String,
    pub amount: i64,
    pub reason: String,
    pub score_after: Option<i64>,
}

/// A service's reputation: the score every instance of it contributed to, and the
/// events that got it there.
#[derive(Debug, Clone, Default)]
pub struct ServiceDetail {
    pub service_id: String,
    /// None when the service has never been scored — different from a score of 0,
    /// which is a service that earned and lost in equal measure.
    pub score: Option<i64>,
    pub events: Vec<ReputationEvent>,
}

/// One wallet of a donation list, as `nodo donations --json` reports it.
///
/// Weights are carried as text: through an f64 one would print 0.30000000000000004
/// beside a config file that says 0.3. `share` is that weight normalised against its
/// list, which is what decides how much the wallet gets.
#[derive(Debug, Clone, Default)]
pub struct DonationWallet {
    pub address: String,
    pub weight: String,
    pub share: String,
    /// Whether this address is also in the *other* list. A wallet this node funds but
    /// does not count, or counts but does not fund, is the asymmetry an operator wants
    /// to see -- see `NodeDonations::warnings`.
    pub in_other_list: bool,
    /// What has actually reached this wallet, per asset, in that asset's smallest
    /// unit and as written. Empty for a wallet never paid, and for a counted one.
    ///
    /// A `share` is a claim and this is the only way to check it. Per asset, because
    /// a credit in nanoERG says nothing about what arrived in a token.
    pub paid: Vec<(String, String)>,
}

/// One ledger's donation state: what has gone out, what is waiting to, and to whom.
#[derive(Debug, Clone, Default)]
pub struct LedgerDonations {
    pub ledger: String,
    /// Share of incoming payments donated, as written in the config.
    pub percentage: String,
    /// What is accrued and not yet paid, per asset, in that asset's smallest native
    /// unit. Text, not a number: it is stored exactly, fraction included, because a
    /// 2 % cut of a small payment has one and discarding it would make the node donate
    /// slightly less than it says it does.
    pub owed: Vec<(String, String)>,
    /// What has actually been paid out, in MU, so it renders in the display unit like
    /// every other amount on the page.
    pub paid_mu: u128,
    pub paid_count: u64,
    pub pay_wallets: Vec<DonationWallet>,
    pub credit_wallets: Vec<DonationWallet>,
}

impl Identifiable for LedgerDonations {
    fn id(&self) -> &str {
        &self.ledger
    }
}

/// What this node donates and what it counts, from `nodo donations --json`.
///
/// Read through the CLI rather than recomputed: the credit arithmetic decides where
/// work is routed, and a second implementation in another language would be a second
/// answer. The Python side is the one the balancer uses.
#[derive(Debug, Clone, Default)]
pub struct NodeDonations {
    pub ledgers: Vec<LedgerDonations>,
    /// `balancers.DONATION_WEIGHT`: the largest price premium the best donor can beat.
    pub donation_weight: f64,
    /// Per peer: its bonus in [0, 1) and what that adds to its score.
    pub peers: HashMap<String, (f64, f64)>,
    /// Which addresses are in one list and not the other, in words.
    pub warnings: Vec<String>,
    pub read_at: Option<i64>,
    pub error: String,
}

impl NodeDonations {
    /// Whether the report has come back at all. An empty read is not the same thing as
    /// a node that donates nothing, and the card says which it is looking at.
    pub fn is_read(&self) -> bool {
        self.read_at.is_some() || !self.error.is_empty()
    }

    /// The bonus and score term for one peer, or `None` when it has no credit here.
    pub fn for_peer(&self, peer_id: &str) -> Option<(f64, f64)> {
        self.peers.get(peer_id).copied()
    }
}

/// What one payment network has brought in, per window.
///
/// Only accepted payments count as earned: a `rejected` row credited no balance. It
/// is carried alongside rather than dropped, because a network that keeps refusing
/// deposits is the operator's problem to see.
///
/// Amounts stay in raw MU and are rendered at draw time. `u128` because MU exceeds
/// what SQLite holds as an integer, which is why the column is TEXT.
#[derive(Debug, Clone, Default)]
pub struct LedgerEarnings {
    /// Ledger tag from the payment row (`ergo`), or `unknown` for a row that carries
    /// none — a payment we took without recording which network it came over.
    pub ledger: String,
    pub day: u128,
    pub week: u128,
    pub month: u128,
    pub year: u128,
    pub total: u128,
    /// Deposits refused, all time.
    pub refused: u128,
}

impl Identifiable for LedgerEarnings {
    fn id(&self) -> &str {
        &self.ledger
    }
}

/// Opinions added up, with for and against kept apart.
///
/// Not a single net number by construction: +0.4 with -0.3 against is a different
/// position from +0.1 with no detractor, and only the net would call them the same.
/// Mirrors `ReputationTotals` in `src/reputation_system/opinions.py`.
#[derive(Debug, Clone, Default)]
pub struct ReputationTotals {
    pub positive: f64,
    pub negative: f64,
    pub positive_proofs: u32,
    pub negative_proofs: u32,
    /// nanoERG of unrecoverable sunk cost behind the opinions in each direction.
    ///
    /// The half a share cannot give: minting a proof is free, so the same share of
    /// cheap and of expensive proofs are very different positions.
    pub positive_backing: f64,
    pub negative_backing: f64,
}

impl ReputationTotals {
    pub fn net(&self) -> f64 {
        self.positive - self.negative
    }

    pub fn net_backing(&self) -> f64 {
        self.positive_backing - self.negative_backing
    }

    pub fn proofs(&self) -> u32 {
        self.positive_proofs + self.negative_proofs
    }

    pub fn is_empty(&self) -> bool {
        self.proofs() == 0
    }
}

/// One on-chain opinion about this node: who staked, how much of themselves, and when.
#[derive(Debug, Clone)]
pub struct NodeOpinion {
    /// The reputation box, which is what identifies the row: one proof may hold
    /// several opinions about the same node, so the proof id is not unique here.
    pub box_id: String,
    pub proof_id: String,
    /// R7, the owner proposition of the wallet that can spend the box.
    pub owner: String,
    pub amount: u128,
    /// The publishing proof's tokens that are actually saying something: what it holds
    /// minus the reserve in its self-pointing box. The minted supply would be the wrong
    /// denominator by six orders of magnitude — see `proof_standing` on the Python side.
    pub assigned_amount: u128,
    /// `amount / assigned_amount` — the share of what that proof has said which is
    /// said about this node.
    pub weight: f64,
    pub positive: bool,
    /// Unix seconds of the block the box was created in, or `None` when it could not
    /// be dated. A revised opinion is dated by its revision: changing a reputation box
    /// spends it and writes a new one, so there is no older date on the chain to show.
    pub published_at: Option<i64>,
    /// Total nanoERG sunk into the publishing proof, across all of its boxes. One-way:
    /// the reputation contract lets that total grow and never shrink, on the owner's
    /// own spending path as much as on the public top-up path.
    pub burned_nanoerg: f64,
    /// `weight * burned_nanoerg` — the share of that sunk cost standing behind this
    /// node. What makes two equal shares comparable, since a proof costs nothing to
    /// mint and the ERG behind it cannot be reclaimed.
    pub backed_nanoerg: f64,
}

impl Identifiable for NodeOpinion {
    fn id(&self) -> &str {
        &self.box_id
    }
}

/// What the network stakes on this node, as `nodo reputation --json` reports it.
///
/// Read through the CLI rather than from the chain: the lookup and the arithmetic
/// exist already in `src/reputation_system/opinions.py`, and re-deriving them would
/// be a second answer to a number other readers of the same chain also compute.
#[derive(Debug, Clone, Default)]
pub struct NodeReputation {
    pub node_id: String,
    /// The proofs the subject publishes through, whose opinions are in `own`. Plural
    /// because a node may announce several, and the subject's rather than the reader's
    /// (issue #351). This page only ever asks about this node, which announces one.
    pub own_proof_ids: Vec<String>,
    /// Everything staked on this node, whenever it was staked.
    ///
    /// Reputation is a stock rather than a flow, and the chain cannot answer "earned
    /// this week": a proof re-dates its whole supply on every submission, so a window
    /// over those dates would measure the publisher's cadence. Only money is windowed.
    pub standing: ReputationTotals,
    /// Every opinion behind `standing`. `App` keeps its own selectable list of these
    /// (see `App::opinions`); this is the report as it was read.
    pub opinions: Vec<NodeOpinion>,
    /// What this node's own proof stakes on it, kept out of the totals: a node
    /// vouching for itself is not reputation.
    pub own: Vec<NodeOpinion>,
    /// Unix seconds the report was produced, `None` before the first one lands.
    pub read_at: Option<i64>,
    /// Why the chain could not be read, when it could not.
    pub error: String,
}

impl NodeReputation {
    /// Whether a report has landed at all, however empty it turned out.
    ///
    /// Distinct from "nothing is staked on this node": the page has to be able to say
    /// "not read yet" without claiming the network is silent.
    pub fn is_read(&self) -> bool {
        self.read_at.is_some()
    }
}

#[derive(Debug, Clone)]
pub struct Service {
    pub id: String,
    pub tag: String,
    /// What this service occupies in the registry directory alone.
    ///
    /// Not what deleting it would free: the bulk of a service is usually in blocks,
    /// which live outside this directory and are shared between every service that
    /// references them.
    pub size_bytes: u64,
    /// The whole service, blocks included -- what it would weigh as a single file,
    /// and what it costs to send to a peer.
    ///
    /// `None` when the manifest could not be read or a block it names is missing,
    /// because a total that silently omits the blocks it could not find is the same
    /// number as one from a service that has none.
    pub total_size_bytes: Option<u64>,
}

impl Identifiable for Service {
    fn id(&self) -> &str {
        &self.id
    }
}

/// What an instance is *using* right now, as opposed to what it was allocated.
///
/// Read from cgroupfs/sysfs where `nodo observe` reads it. Every field stays `None`
/// rather than `0` when its source is absent: a delegated instance has no local
/// cgroup, and `0` would read as "idle", which is a different claim than "unknown".
#[derive(Debug, Clone, Default)]
pub struct InstanceUsage {
    pub memory_current: Option<u64>,
    /// Cumulative `usage_usec` from the instance's cgroup `cpu.stat`. Kept on the
    /// row so the next sweep can delta against it (see `derive_instance_rates`).
    pub cpu_usage_usec: Option<u64>,
    /// CPU use over the interval between the last two sweeps, in the convention
    /// `observe` uses (`compute_cpu_percent`, `observe.py:192`): cumulative core
    /// time, so a 2-vCPU guest pinning both cores reads 200%, not 100%. The
    /// allowance it should be judged against is `Instance::vcpus`.
    pub cpu_percent: Option<f64>,
    pub disk_read_bytes: Option<u64>,
    pub disk_write_bytes: Option<u64>,
    pub net_rx_bytes: Option<u64>,
    pub net_tx_bytes: Option<u64>,
    /// Bytes per second over the same interval, from the tap byte counters.
    /// Orientation is the host tap's, as in `_tap_net_snapshot`: `rx` is what the
    /// host received from the VM (VM egress), `tx` what it sent to the VM.
    pub net_rx_rate: Option<f64>,
    pub net_tx_rate: Option<f64>,
}

#[derive(Debug, Clone)]
pub struct Instance {
    pub id: String,
    pub name: String,
    pub ip: String,
    pub service: String,
    pub balance: String,
    pub virtualizer: String,
    pub memory_limit: u64,
    pub disk_limit: u64,
    /// vCPU allowance from the CFS pair (`cpu_quota / cpu_period`), or `None` when
    /// the row stores no quota (unbounded). This is what `usage.cpu_percent` is
    /// saturating when it reaches `vcpus * 100`.
    pub vcpus: Option<f64>,
    /// Live readings, sampled per refresh; see `InstanceUsage`.
    pub usage: InstanceUsage,
    /// "local" for locally-run instances, otherwise the owning peer id for
    /// delegated/remote instances.
    pub location: String,
    /// Parent instance id (from `father_id`); empty when this is a root.
    pub father_id: String,
    /// Seconds since this instance was started, from `local_instances.launched_at`.
    ///
    /// `None` for a row written before the column existed, which is "not recorded"
    /// rather than "just now" -- an instance that has been up for a week must not
    /// read as one that started this second. Measured from when *this node* recorded
    /// the launch, so it survives the guest being rebooted underneath it, which the
    /// VM process's own start time does not.
    pub age_secs: Option<f64>,
    /// Who asked for this instance: the client or parent instance in `father_id`,
    /// resolved to what it actually is.
    ///
    /// `father_id` alone does not say: the same column holds a client id, another
    /// instance's id, and a dev-client id, and they read identically. The page
    /// grouped by it and never said whose work any of it was.
    pub client: InstanceClient,
    /// Burn rate in MU per minute / per hour, from the `instance_consumption` running
    /// average. `None` rather than `0` before the first charge, and always `None` for
    /// delegated instances. Prices *reserved* resources at current scarcity, so it is
    /// "cost at present prices" rather than measured usage (#245).
    pub mu_per_minute: Option<f64>,
    pub mu_per_hour: Option<f64>,
    /// How many samples the average is built from, and how long ago it was last
    /// updated (seconds), so a rate from two stale samples reads differently from a
    /// fresh one. Both `None` when there is no consumption row.
    pub consumption_samples: Option<u64>,
    pub consumption_age_secs: Option<f64>,
    /// Latest attributed watts and share of node watts from `instance_energy`.
    /// `None` when no energy sample has landed, and always `None` for delegated
    /// instances (their draw is on the owning peer). A stored `0` is a real idle
    /// reading after a sample; missing is unknown.
    pub energy_watts: Option<f64>,
    pub energy_share: Option<f64>,
    /// Whether its VM is stopped while it stays alive, and how often it was started
    /// again on its own disk (issue #594). Default for a delegated instance.
    pub revive: InstanceRevive,
}

/// What the node did to keep a local instance afloat, from its `local_instances` row.
///
/// A crash loop is invisible in the rest of the page: between two turns the instance
/// is suspended for seconds, and then it is back with the same id and address. The
/// count is the part that grows.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct InstanceRevive {
    /// `Some` while its VM is stopped and its disk kept: the reason it was suspended
    /// for (`out_of_balance`, `process_lost`, `guest_panic`), empty when the row has none.
    pub suspended: Option<String>,
    /// How many times its VM was started again on its own disk.
    pub count: u64,
    /// Why it was suspended before the last of them, and how long ago that was.
    pub last_reason: Option<String>,
    pub last_age_secs: Option<i64>,
    /// What this node told the client about closing time at launch (issue #344): the
    /// action (`refuse`, `stop`, `hibernate`) and the unix time of the next close, 0 when
    /// none was scheduled. `None` for a row that holds no value.
    pub on_close: Option<String>,
    pub closes_at: Option<i64>,
    /// The unix time at which the instance was suspended, to see whether the window put
    /// it down before the close that was announced.
    pub suspended_epoch: Option<i64>,
}

/// Latest node-level energy sample. Cost is derived from watts * price, never stored.
#[derive(Debug, Clone, Default)]
pub struct NodeEnergy {
    pub watts: Option<f64>,
    pub price_per_kwh: f64,
    pub currency: String,
    pub backend: String,
    pub is_floor: bool,
}

/// Joules in a kilowatt-hour. Mirrors `price.JOULES_PER_KWH` on the Python side,
/// which the `energy_consumption` table's `energy_joules` column is written in.
const JOULES_PER_KWH: f64 = 3.6e6;

/// One local hour of `energy_consumption`, folded from however many samples landed
/// in it (issue #442).
#[derive(Debug, Clone, Copy, Default)]
pub struct EnergyBucket {
    /// The peak instantaneous reading within the hour -- the number a "picos" chart
    /// exists to show, which an average across the hour would sand off.
    pub peak_watts: f64,
    /// What the hour actually cost, summed from each sample's own tariff
    /// (`energy_joules / 3.6e6 * price_per_kwh`) rather than the hour's *current*
    /// price, so a tariff change never rewrites a bucket already drawn.
    pub cost: f64,
    /// Energy for the hour, in joules; kept alongside `cost` so kWh can be read back
    /// without re-deriving it from watts and a sample interval nobody here knows.
    pub joules: f64,
}

/// `energy_consumption` folded into local hours, oldest first (issue #442).
///
/// `hours[i]` is `keys[i]`'s bucket; kept as two parallel vectors rather than a map
/// so the chart can walk them in the chronological order the query already produced,
/// without a sort a `HashMap` would force.
#[derive(Debug, Clone, Default)]
pub struct EnergySeries {
    /// Local hour keys, `YYYY-MM-DDTHH`, ascending -- oldest first, same format
    /// `demand_history.hour_key` uses, so the two read the same at a glance.
    pub keys: Vec<String>,
    pub buckets: Vec<EnergyBucket>,
}

impl EnergySeries {
    pub fn is_empty(&self) -> bool {
        self.buckets.is_empty()
    }

    /// The worst hour in the whole series -- what "picos" asks for, not a mean.
    pub fn peak_watts(&self) -> f64 {
        self.buckets
            .iter()
            .map(|bucket| bucket.peak_watts)
            .fold(0.0_f64, f64::max)
    }

    pub fn total_kwh(&self) -> f64 {
        self.buckets.iter().map(|bucket| bucket.joules).sum::<f64>() / JOULES_PER_KWH
    }

    pub fn total_cost(&self) -> f64 {
        self.buckets.iter().map(|bucket| bucket.cost).sum()
    }

    /// The buckets sharing the most recent bucket's calendar date -- "today" without
    /// asking the host clock, since the series is already sorted and local: the last
    /// key's own date prefix *is* today, as of the sample the series was built from.
    fn today_buckets(&self) -> impl Iterator<Item = &EnergyBucket> {
        let today = self.keys.last().map(|key| &key[..10]);
        self.keys
            .iter()
            .zip(self.buckets.iter())
            .filter(move |(key, _)| today == Some(&key[..10]))
            .map(|(_, bucket)| bucket)
    }

    pub fn today_kwh(&self) -> f64 {
        self.today_buckets().map(|bucket| bucket.joules).sum::<f64>() / JOULES_PER_KWH
    }

    pub fn today_cost(&self) -> f64 {
        self.today_buckets().map(|bucket| bucket.cost).sum()
    }

    /// The trailing `hours` of buckets, oldest first -- clamped to what the series
    /// actually holds rather than panicking on a window wider than the history a
    /// freshly-started node has had time to collect.
    fn trailing(&self, hours: usize) -> &[EnergyBucket] {
        let start = self.buckets.len().saturating_sub(hours);
        &self.buckets[start..]
    }

    /// The worst hour within the trailing `hours` (issue #442) -- a bounded window
    /// for a caller that wants a stable "peak of the last N hours" (the OVERVIEW
    /// card) independent of how far back `energy_history_hours` actually reaches.
    pub fn peak_watts_over(&self, hours: u16) -> f64 {
        self.trailing(hours as usize)
            .iter()
            .map(|bucket| bucket.peak_watts)
            .fold(0.0_f64, f64::max)
    }

    /// The middle hour's cost among today's (issue #453). `today_cost` is a sum, and
    /// a sum answers "what did today cost"; this answers "what does a typical hour
    /// cost", which a handful of spike hours must not be allowed to stand in for.
    pub fn median_cost_today(&self) -> f64 {
        median(self.today_buckets().map(|bucket| bucket.cost).collect())
    }

    /// The middle hour's cost among the trailing `days` days -- the same "typical
    /// hour" question as `median_cost_today`, asked over a week or a month instead.
    pub fn median_cost_over(&self, days: u16) -> f64 {
        median(
            self.trailing(days as usize * 24)
                .iter()
                .map(|bucket| bucket.cost)
                .collect(),
        )
    }
}

/// The middle value of `values`, averaging the two middle ones on an even count.
/// Empty reads as zero, the same "nothing happened" default every other energy
/// figure here uses rather than `Option`.
fn median(mut values: Vec<f64>) -> f64 {
    if values.is_empty() {
        return 0.0;
    }
    values.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let mid = values.len() / 2;
    if values.len() % 2 == 0 {
        (values[mid - 1] + values[mid]) / 2.0
    } else {
        values[mid]
    }
}

/// Who an instance is running for.
///
/// Resolved against the lists the page already holds rather than stored: a column
/// saying "client" would start lying the moment that client expired, and the
/// distinction an operator needs is exactly whether the requester still exists.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub enum InstanceClient {
    /// A client of this node, by id. The work is paid for by somebody outside.
    Client(String),
    /// Another instance running here, by id: this one is a dependency of that one,
    /// and whoever is paying for the parent is paying for this too.
    Instance(String),
    /// A dev client -- `nodo execute`, `nodo pack`, the core services. The
    /// operator's own work, exempt from the activity window and billed to nobody.
    Dev(String),
    /// A `father_id` naming nothing this node knows: a client that has since
    /// expired, or a parent instance that stopped. Reported as unknown rather than
    /// rounded to "client", which would claim somebody is paying for it.
    Unknown(String),
    /// No `father_id` at all.
    #[default]
    None,
}

impl InstanceClient {
    /// The short form for a table cell.
    pub fn short(&self) -> String {
        match self {
            Self::Client(id) => shorten(id, 16),
            Self::Instance(id) => format!("↳ {}", shorten(id, 14)),
            Self::Dev(_) => "dev (local)".to_string(),
            Self::Unknown(id) => format!("? {}", shorten(id, 14)),
            Self::None => "—".to_string(),
        }
    }

    /// The spelled-out form for the detail card, where there is room to say what
    /// kind of requester this is rather than only its id.
    pub fn detail(&self) -> String {
        match self {
            Self::Client(id) => format!("client {id}"),
            Self::Instance(id) => format!("instance {id} • a dependency of it"),
            Self::Dev(id) => format!("dev client {id} • this operator's own work"),
            Self::Unknown(id) => {
                format!("{id} • no longer known here (expired client, or a stopped parent)")
            }
            Self::None => "— • nothing recorded a requester".to_string(),
        }
    }
}

impl Instance {
    pub fn is_local(&self) -> bool {
        self.location == "local"
    }

    /// How long this instance's balance lasts at the rate it is currently burning,
    /// in seconds. `None` when the question has no answer rather than a large one.
    ///
    /// Three separate unknowns, all of which would be wrong to render as a number:
    /// no burn rate yet (the instance has never been charged), a rate of zero (it
    /// costs nothing, so its balance is not being spent and "remaining" is not a
    /// duration), and a balance that is not a figure -- which is every delegated
    /// instance, whose balance lives on the owning peer.
    ///
    /// A projection at the *current* rate, not a prediction: the maintenance tick
    /// prices reserved resources at present scarcity, so this moves when prices move
    /// or when the instance is resized. It answers "if nothing changes, how long",
    /// which is the question an operator asks before topping a balance up.
    pub fn remaining_secs(&self) -> Option<f64> {
        let mu_per_hour = self.mu_per_hour.filter(|rate| rate.is_finite() && *rate > 0.0)?;
        let balance: f64 = self.balance.trim().parse().ok()?;
        if !balance.is_finite() || balance <= 0.0 {
            return Some(0.0);
        }
        Some(balance / mu_per_hour * 3600.0)
    }

    /// The CPU percentage that means "saturating its whole allowance", against which
    /// `usage.cpu_percent` is read. `None` when the instance has no quota.
    pub fn cpu_allowance_percent(&self) -> Option<f64> {
        self.vcpus.map(|vcpus| vcpus * 100.0)
    }
}

/// One instance's raw counters plus the rates last derived from them.
///
/// `refresh()` rebuilds the instance list wholesale, so the previous sweep's
/// counters are kept here by id. The derived rates are stored alongside so a forced
/// refresh landing milliseconds later carries them forward rather than blanking the
/// columns (see `MIN_RATE_INTERVAL`).
#[derive(Debug, Clone)]
struct InstanceCounters {
    sampled_at: Instant,
    cpu_usage_usec: Option<u64>,
    net_rx_bytes: Option<u64>,
    net_tx_bytes: Option<u64>,
    cpu_percent: Option<f64>,
    net_rx_rate: Option<f64>,
    net_tx_rate: Option<f64>,
}

impl Identifiable for Instance {
    fn id(&self) -> &str {
        &self.id
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ConfigPathSegment {
    Key(String),
    Index(usize),
}

#[derive(Debug, Clone)]
pub struct ConfigEntry {
    pub path: String,
    pub path_segments: Vec<ConfigPathSegment>,
    pub value: String,
    pub edit_value: String,
    pub value_type: String,
    pub secret: bool,
    /// Set when `config.pending.yaml` holds a different value than the config
    /// the node runs on: what the running node has now, or `unset`. `None` when
    /// both agree, or when nothing is staged.
    pub running: Option<String>,
}

impl Identifiable for ConfigEntry {
    fn id(&self) -> &str {
        &self.path
    }
}

impl ConfigEntry {
    pub fn display_value(&self) -> String {
        if self.secret && !self.value.is_empty() && self.value != "null" {
            "•••••••• (set)".to_string()
        } else {
            self.value.clone()
        }
    }
}

#[derive(Debug, Clone, Default)]
pub struct NodeInfo {
    pub service_status: String,
    pub version: String,
    pub address: String,
    /// This node's identity public key, as `nodo info` prints it.
    ///
    /// Not cosmetic and not derivable from anything else on screen: the reputation
    /// system keys every opinion this node publishes, and every opinion published
    /// *about* it, by exactly this hex string. An operator asking a peer to vouch
    /// for them, or reading a proof that names them, has nothing else to compare
    /// against -- and until now the console that is left open all day was the one
    /// place it could not be read.
    ///
    /// Empty while `nodo info` has not answered yet, or on a node that has been
    /// given no identity mnemonic, which is an ordinary state rather than a fault.
    pub node_id: String,
    pub reputation_proof: String,
    /// One entry per payment system this node offers, in the order `nodo info` printed
    /// them. A list rather than one wallet: two payment systems are two balances in two
    /// places, held on different chains in different money, and only one of them can
    /// pay any given peer -- so there is nothing to add up and nothing to pick.
    pub wallets: Vec<LedgerWallet>,
    pub error: String,
}

/// One payment system's wallet, as `nodo info` reports it.
#[derive(Debug, Clone, Default)]
pub struct LedgerWallet {
    /// Ledger tag: `ergo`, `bitcoin`. Empty for the older single-wallet output, which
    /// named no ledger because there was only ever one.
    pub ledger: String,
    pub address: String,
    pub balance: Option<f64>,
    /// The chain's own symbol for its native unit -- ERG, BTC. Never converted to MU:
    /// what a chain holds is denominated by that chain.
    pub unit: String,
    pub cold_address: String,
}

#[derive(Debug, Clone, Default)]
pub struct DashboardStats {
    pub cpu_percent: u64,
    pub memory_used: u64,
    pub memory_total: u64,
    pub disk_used: u64,
    pub disk_total: u64,
    pub storage_bytes: u64,
    pub instance_memory_current: u64,
    pub instance_memory_reserved: u64,
    pub instance_disk_reserved: u64,
    /// The node daemon's own cgroup `memory.current` -- what `nodo.service` itself
    /// holds, as opposed to anything it has spun up. Read straight from cgroupfs the
    /// same way an instance's is, since the daemon is just another leaf of the same
    /// unified hierarchy (`daemon_cgroup_dir`).
    pub daemon_memory_used: u64,
    /// Logical cores on the host (`sys.cpus().len()`), the denominator that turns a
    /// core-normalised CPU reading -- 200% meaning two cores pinned, the same scale
    /// `Instance::usage.cpu_percent` uses -- into a share of `cpu_percent`, which is
    /// already averaged across every core.
    pub cpu_cores: u64,
    /// The daemon's own cgroup CPU rate, core-normalised like an instance's
    /// `usage.cpu_percent` (100.0 = one core fully busy), derived from `cpu.stat`
    /// `usage_usec` across ticks (`daemon_cpu_counter`).
    pub daemon_cpu_percent: f64,
    /// Running instances' CPU rates summed, same core-normalised scale as
    /// `daemon_cpu_percent`.
    pub instance_cpu_percent: f64,
}

/// The three groups OVERVIEW's RAM bar splits host memory into.
///
/// `instances_reserved` is what running instances have committed (`memory_limit`,
/// summed as `instance_memory_reserved`), not what they happen to be using inside
/// that limit right now (`instance_memory_current`) -- a limit is memory nothing
/// else on the host can be handed, whether or not the instance is currently touching
/// all of it. `host_other` is everything `memory_used` accounts for once the daemon
/// and those reservations are set aside: no reading anywhere samples "every other
/// process", so it is a subtraction rather than its own measurement.
#[derive(Debug, Clone, Copy, Default)]
pub struct MemoryBreakdown {
    pub daemon: u64,
    pub instances_reserved: u64,
    pub host_other: u64,
    pub total: u64,
}

impl MemoryBreakdown {
    pub fn daemon_percent(&self) -> u64 {
        percent(self.daemon, self.total)
    }
    pub fn instances_percent(&self) -> u64 {
        percent(self.instances_reserved, self.total)
    }
    pub fn host_other_percent(&self) -> u64 {
        percent(self.host_other, self.total)
    }
}

/// `saturating_sub` rather than a signed difference: the daemon, the instance
/// reservations and `memory_used` are three independent readings taken a moment
/// apart, so one can momentarily overshoot another. Reporting zero for "other" then
/// is a smaller lie than reporting a negative amount of memory.
pub fn memory_breakdown(stats: &DashboardStats) -> MemoryBreakdown {
    let host_other = stats
        .memory_used
        .saturating_sub(stats.daemon_memory_used)
        .saturating_sub(stats.instance_memory_reserved);
    MemoryBreakdown {
        daemon: stats.daemon_memory_used,
        instances_reserved: stats.instance_memory_reserved,
        host_other,
        total: stats.memory_total,
    }
}

/// The three groups OVERVIEW's CPU bar splits host CPU into, mirroring
/// `MemoryBreakdown`: the daemon's own cgroup, what running instances are using, and
/// everything else on the host. Percentage points of `cpu_percent` (already averaged
/// across every core), not core-normalised readings -- `total` is always 100, so a
/// group's field *is* its percentage of the host, and `percent()` on it is a no-op
/// kept only so both breakdowns share the same shape.
#[derive(Debug, Clone, Copy, Default)]
pub struct CpuBreakdown {
    pub daemon: u64,
    pub instances: u64,
    pub host_other: u64,
    pub total: u64,
}

impl CpuBreakdown {
    pub fn daemon_percent(&self) -> u64 {
        percent(self.daemon, self.total)
    }
    pub fn instances_percent(&self) -> u64 {
        percent(self.instances, self.total)
    }
    pub fn host_other_percent(&self) -> u64 {
        percent(self.host_other, self.total)
    }
}

/// `daemon_cpu_percent` and `instance_cpu_percent` are core-normalised (100.0 = one
/// core), the scale `usage.cpu_percent` already uses per instance, so both are
/// divided by `cpu_cores` to land on the same 0-100 scale `cpu_percent` reads on.
/// `saturating_sub` for the same reason `memory_breakdown` uses it: three independent
/// readings taken a moment apart can momentarily disagree, and zero is a smaller lie
/// than negative CPU.
pub fn cpu_breakdown(stats: &DashboardStats) -> CpuBreakdown {
    let cores = (stats.cpu_cores.max(1)) as f64;
    let daemon = (stats.daemon_cpu_percent / cores).round().max(0.0) as u64;
    let instances = (stats.instance_cpu_percent / cores).round().max(0.0) as u64;
    let host_other = stats
        .cpu_percent
        .saturating_sub(daemon)
        .saturating_sub(instances);
    CpuBreakdown {
        daemon,
        instances,
        host_other,
        total: 100,
    }
}

/// The RAM bar's three-way split of host memory, and the clamp that keeps a
/// momentary disagreement between readings from reporting negative usage.
#[cfg(test)]
mod memory_breakdown_tests {
    use super::{memory_breakdown, DashboardStats};

    fn stats(memory_used: u64, memory_total: u64, daemon: u64, reserved: u64) -> DashboardStats {
        DashboardStats {
            memory_used,
            memory_total,
            daemon_memory_used: daemon,
            instance_memory_reserved: reserved,
            ..Default::default()
        }
    }

    /// The ordinary case: a daemon, some reserved instances, and whatever is left of
    /// `memory_used` is everyone else on the host.
    #[test]
    fn the_third_group_is_what_is_left_of_used_memory() {
        let breakdown = memory_breakdown(&stats(8_000, 10_000, 200, 3_000));

        assert_eq!(breakdown.daemon, 200);
        assert_eq!(breakdown.instances_reserved, 3_000);
        assert_eq!(breakdown.host_other, 8_000 - 200 - 3_000);
        assert_eq!(breakdown.total, 10_000);
    }

    /// Percentages read off `memory_total`, the same denominator the single RAM gauge
    /// this replaced already used, so the three groups compare directly against the
    /// figure an operator remembers from before.
    #[test]
    fn percentages_are_taken_against_the_host_total() {
        let breakdown = memory_breakdown(&stats(8_000, 10_000, 500, 2_500));

        assert_eq!(breakdown.daemon_percent(), 5);
        assert_eq!(breakdown.instances_percent(), 25);
        assert_eq!(breakdown.host_other_percent(), 50);
    }

    /// Instances can reserve more than `memory_used` currently reflects (a limit set
    /// the moment before a sweep samples usage, say), and the daemon's own reading is
    /// independent of both. Neither should ever hand back a host group that reads as
    /// more memory freed up than the host had -- zero, not an underflow panic or a
    /// number that reads as "negative usage".
    #[test]
    fn a_reservation_that_outgrows_used_memory_floors_the_host_group_at_zero() {
        let breakdown = memory_breakdown(&stats(1_000, 10_000, 200, 5_000));

        assert_eq!(breakdown.host_other, 0);
        assert_eq!(breakdown.host_other_percent(), 0);
    }

    /// A daemon reading taken from an unreadable or missing cgroup defaults to zero
    /// (`refresh`'s `unwrap_or(0)`), which this function must treat as "none of it is
    /// the daemon's" rather than propagate as a sentinel.
    #[test]
    fn a_zeroed_daemon_reading_attributes_nothing_to_the_daemon() {
        let breakdown = memory_breakdown(&stats(5_000, 10_000, 0, 1_000));

        assert_eq!(breakdown.daemon, 0);
        assert_eq!(breakdown.daemon_percent(), 0);
        assert_eq!(breakdown.host_other, 4_000);
    }
}

/// The CPU bar's three-way split of host CPU, the same shape `memory_breakdown_tests`
/// covers for RAM: the ordinary case, the shared percentage denominator, and the
/// clamp against a momentary disagreement between readings.
#[cfg(test)]
mod cpu_breakdown_tests {
    use super::{cpu_breakdown, DashboardStats};

    fn stats(cpu_percent: u64, cores: u64, daemon: f64, instances: f64) -> DashboardStats {
        DashboardStats {
            cpu_percent,
            cpu_cores: cores,
            daemon_cpu_percent: daemon,
            instance_cpu_percent: instances,
            ..Default::default()
        }
    }

    /// A daemon barely ticking over, an instance pinning most of a core, and whatever
    /// is left of the host-wide reading is everyone else -- all normalised by the
    /// core count, the way a per-instance `cpu_percent` already is.
    #[test]
    fn groups_are_normalised_by_core_count() {
        // 4 cores: 100% host average is 400 core-normalised percentage points.
        // Daemon uses 4 points (1% of a core), instances 200 (half of one core).
        let breakdown = cpu_breakdown(&stats(52, 4, 4.0, 200.0));

        assert_eq!(breakdown.daemon, 1);
        assert_eq!(breakdown.instances, 50);
        assert_eq!(breakdown.host_other, 52 - 1 - 50);
        assert_eq!(breakdown.total, 100);
    }

    /// The three groups read directly as percentages, since `total` is fixed at 100 --
    /// no separate scaling step the way `memory_breakdown`'s bytes need.
    #[test]
    fn percentages_match_the_groups_directly() {
        let breakdown = cpu_breakdown(&stats(80, 2, 40.0, 80.0));

        assert_eq!(breakdown.daemon_percent(), 20);
        assert_eq!(breakdown.instances_percent(), 40);
        assert_eq!(breakdown.host_other_percent(), 20);
    }

    /// Daemon and instance rates are sampled independently of the host-wide reading,
    /// so together they can momentarily outrun it. The host group floors at zero
    /// rather than underflowing.
    #[test]
    fn groups_that_outgrow_the_host_reading_floor_the_host_group_at_zero() {
        let breakdown = cpu_breakdown(&stats(10, 1, 6.0, 8.0));

        assert_eq!(breakdown.host_other, 0);
        assert_eq!(breakdown.host_other_percent(), 0);
    }

    /// No cores reported (an `App` built before the first `sys.refresh_cpu()`, say)
    /// must not divide by zero.
    #[test]
    fn root_is_found_when_the_compiled_path_does_not_exist() {
        use super::locate_root;
        let base = std::env::temp_dir().join(format!("nodo-tui-root-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        let install = base.join("install");
        std::fs::create_dir_all(install.join("bin")).unwrap();
        std::fs::write(install.join("config.yaml"), "main: {}\n").unwrap();
        let ghost = base.join("home/runner/work/nodo");

        // Explicit variable wins.
        assert_eq!(
            locate_root(Some(install.clone()), &ghost, None, None),
            install
        );
        // Otherwise it is found from the binary's own location.
        assert_eq!(
            locate_root(None, &ghost, Some(install.join("bin/tui")), None),
            install
        );
        // Nothing matches: the compiled root, as before.
        assert_eq!(locate_root(None, &ghost, None, None), ghost);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn zero_cores_does_not_panic() {
        let breakdown = cpu_breakdown(&stats(0, 0, 0.0, 0.0));

        assert_eq!(breakdown.daemon, 0);
        assert_eq!(breakdown.instances, 0);
    }
}

#[derive(Debug, Clone)]
pub struct Paths {
    pub root: PathBuf,
    pub config: PathBuf,
    pub database: PathBuf,
    pub storage: PathBuf,
    pub registry: PathBuf,
    pub metadata: PathBuf,
    pub log: PathBuf,
    pub cgroups: PathBuf,
    pub cache: PathBuf,
    /// `main.BLOCKDIR`: the content-addressed block store every service's large
    /// content is shared through.
    pub blocks: PathBuf,
    pub yq: PathBuf,
}

/// Names the nodo checkout explicitly. `nodo.py` sets it when it launches the TUI,
/// because the path this crate was compiled at is the CI runner's
/// (`/home/runner/work/nodo/...`) in a released binary and does not exist on the
/// operator's machine.
pub const ROOT_ENV: &str = "NODO_ROOT";

/// Whether `dir` is a nodo checkout: it has the config or the docs tree.
fn is_nodo_root(dir: &Path) -> bool {
    dir.join("config.yaml").is_file() || dir.join("docs").join("KyA.md").is_file()
}

/// The directory `config.yaml` and `docs/` are resolved against.
///
/// In order: the explicit variable (taken at its word when it is a directory); the
/// compile-time root when it still looks like a checkout (a local build); then the
/// first ancestor of the executable or working directory that does. When nothing
/// matches, the compile-time root is returned, as before.
pub fn locate_root(
    explicit: Option<PathBuf>,
    compiled: &Path,
    executable: Option<PathBuf>,
    working_dir: Option<PathBuf>,
) -> PathBuf {
    if let Some(dir) = explicit.filter(|dir| dir.is_dir()) {
        return dir;
    }
    if is_nodo_root(compiled) {
        return compiled.to_path_buf();
    }
    for start in [executable, working_dir].into_iter().flatten() {
        if let Some(found) = start.ancestors().find(|dir| is_nodo_root(dir)) {
            return found.to_path_buf();
        }
    }
    compiled.to_path_buf()
}

impl Paths {
    pub fn discover() -> Self {
        let compiled = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..");
        let compiled = compiled.canonicalize().unwrap_or(compiled);
        let explicit = std::env::var_os(ROOT_ENV)
            .filter(|value| !value.is_empty())
            .map(PathBuf::from);
        // A test must not read the checkout that it runs in: that has the config and the
        // storage of a real node, and the result would depend on this machine. With no
        // root named, the tests get an empty one.
        #[cfg(test)]
        let explicit = explicit.or_else(|| {
            let empty = std::env::temp_dir().join(format!("nodo-tui-test-root-{}", std::process::id()));
            std::fs::create_dir_all(&empty).ok().map(|_| empty)
        });
        let root = locate_root(
            explicit,
            &compiled,
            std::env::current_exe().ok(),
            std::env::current_dir().ok(),
        );
        let config = root.join("config.yaml");
        let document = read_yaml(&config).ok();

        let main_dir = yaml_string(document.as_ref(), &["main", "MAIN_DIR"])
            .map(PathBuf::from)
            .unwrap_or_else(|| root.clone());
        let storage = yaml_string(document.as_ref(), &["main", "STORAGE"])
            .map(|value| resolve_config_path(&value, &main_dir, None))
            .unwrap_or_else(|| root.join("storage"));

        let resolve = |keys: &[&str], fallback: PathBuf| {
            yaml_string(document.as_ref(), keys)
                .map(|value| resolve_config_path(&value, &main_dir, Some(&storage)))
                .unwrap_or(fallback)
        };

        Self {
            root: root.clone(),
            config,
            database: resolve(&["main", "DATABASE_FILE"], storage.join("database.sqlite")),
            registry: resolve(&["main", "REGISTRY"], storage.join("__registry__")),
            metadata: resolve(&["main", "METADATA_REGISTRY"], storage.join("__metadata__")),
            log: storage.join("app.log"),
            cgroups: resolve(
                &["virtualizers", "ch", "CGROUPS_BASE_DIR"],
                PathBuf::from("/sys/fs/cgroup"),
            ),
            cache: resolve(&["main", "CACHE"], storage.join("__cache__")),
            blocks: resolve(&["main", "BLOCKDIR"], storage.join("__block__")),
            yq: resolve(&["dependencies", "yq", "BIN"], PathBuf::from("yq")),
            storage,
        }
    }

    /// Where the accepted-KyA marker lives: `<storage>/.acceptedkya`.
    ///
    /// The same file `src/commands/onboarding.py` writes, deliberately: the question
    /// is about the node, not the interface it was asked through, so accepting in
    /// either place answers it for both (issue #395).
    ///
    /// Resolved from `main.STORAGE` rather than assuming `<root>/storage`: an
    /// installation may move it, and a marker in the wrong directory is a question
    /// asked forever.
    pub fn kya_marker(&self) -> PathBuf {
        self.storage.join(KYA_MARKER)
    }

    /// Where the "profile picker was answered" marker lives: `<storage>/.profilepicked`.
    ///
    /// Needed because the active profile is derived from `config.yaml`, never stored
    /// (see `cell.rs`): nothing else can say whether the first-run picker was shown.
    /// Same directory and same empty-file convention as the KyA marker.
    pub fn profile_marker(&self) -> PathBuf {
        self.storage.join(PROFILE_MARKER)
    }

    /// Where the KyA document itself lives, in the checkout this binary belongs to.
    pub fn kya_document(&self) -> PathBuf {
        self.root.join("docs").join("KyA.md")
    }
}

/// The filename `src/commands/onboarding.py` records an accepted KyA under. Written
/// out here rather than derived, because the two sides of this agreement are in
/// different languages and the only thing tying them together is this string.
pub const KYA_MARKER: &str = ".acceptedkya";

/// The file that records the first-run profile picker was answered, by choosing a
/// profile or by skipping it. Presence means "do not show it again".
pub const PROFILE_MARKER: &str = ".profilepicked";

/// How the operator's money is denominated.
///
/// Three separate things the TUI keeps apart as the node does: amounts are stored in
/// **MU** (`src/utils/monetary.py`), what an MU is worth is the payment contract's
/// rate (`ledgers.ergo.payments.MU_PER_NANOERG`), and what the operator reads is
/// `ui.DISPLAY_UNIT`.
///
/// Resolved from `config.yaml` rather than asked of the node, since the TUI reads the
/// catalogue directly. A second payment system would need its rate read here too.
#[derive(Debug, Clone)]
pub struct Money {
    pub unit_name: String,
    pub symbol: String,
    /// MU in one display unit.
    pub mu_per_unit: f64,
    /// Set when `mu_per_unit` is an exact power of ten, which makes formatting a
    /// digit shift on the decimal string rather than an f64 division -- exact for any
    /// balance. Only an awkward custom rate falls back to floating point.
    pub mu_per_unit_pow10: Option<u32>,
    pub decimals: usize,
    /// MU bought by one nanoERG. Only meaningful against the Ergo ledger.
    pub mu_per_nanoerg: f64,
}

impl Default for Money {
    fn default() -> Self {
        Self {
            unit_name: "erg".to_string(),
            symbol: "ERG".to_string(),
            mu_per_unit: 1e9,
            mu_per_unit_pow10: Some(9),
            decimals: 9,
            mu_per_nanoerg: 1.0,
        }
    }
}

fn exact_pow10(value: f64) -> Option<u32> {
    if !(value.is_finite() && value >= 1.0) {
        return None;
    }
    let exponent = value.log10().round();
    if !(0.0..=30.0).contains(&exponent) {
        return None;
    }
    let candidate = 10f64.powf(exponent);
    ((candidate - value).abs() < f64::EPSILON * candidate.max(1.0)).then_some(exponent as u32)
}

/// `5100000` -> `5.1M`: the figure itself when no suffix can say it exactly.
///
/// The same rule as `abbreviate_mu` in `src/utils/monetary.py`. Never rounds: a suffix is
/// used only when it needs at most two decimals, so what is shown is the exact amount.
/// `digits` is a non-negative integer with no leading zeros (empty for zero).
fn abbreviate_mu(digits: &str) -> String {
    for (suffix, zeros) in [("G", 9usize), ("M", 6), ("K", 3)] {
        // Needs at least one digit above the scale, and the last `zeros - 2` digits zero
        // (the two before them are the decimals the suffix may show).
        if digits.len() <= zeros || !digits.ends_with(&"0".repeat(zeros - 2)) {
            continue;
        }
        let kept = &digits[..digits.len() - (zeros - 2)];
        let (whole, fraction) = kept.split_at(kept.len() - 2);
        let fraction = fraction.trim_end_matches('0');
        return if fraction.is_empty() {
            format!("{whole}{suffix}")
        } else {
            format!("{whole}.{fraction}{suffix}")
        };
    }
    digits.to_string()
}

impl Money {
    /// Resolve the display unit from `config.yaml`, falling back to MU: what the node
    /// counts in, not money anyone holds (see `ui.DISPLAY_UNIT`).
    pub fn load(config: &Path) -> Self {
        let document = read_yaml(config).ok();
        let mu_per_nanoerg = yaml_scalar(
            document.as_ref(),
            &["ledgers", "ergo", "payments", "MU_PER_NANOERG"],
        )
        .and_then(|value| value.parse::<f64>().ok())
        .filter(|value| *value > 0.0)
        .unwrap_or(1.0);

        let name = yaml_string(document.as_ref(), &["ui", "DISPLAY_UNIT"])
            .unwrap_or_else(|| "mu".to_string())
            .trim()
            .to_lowercase();

        match name.as_str() {
            "mu" => Self {
                unit_name: name,
                symbol: "MU".to_string(),
                mu_per_unit: 1.0,
                mu_per_unit_pow10: Some(0),
                decimals: 0,
                mu_per_nanoerg,
            },
            "erg" => {
                let mu_per_unit = mu_per_nanoerg * 1e9;
                Self {
                    unit_name: name,
                    symbol: "ERG".to_string(),
                    mu_per_unit_pow10: exact_pow10(mu_per_unit),
                    mu_per_unit,
                    decimals: 9,
                    mu_per_nanoerg,
                }
            }
            // Bitcoin's own rate key, the same way `MU_PER_NANOERG` is Ergo's --
            // never `ui.UNITS.btc`, which is for units nobody's ledger contributes.
            // Mirrors `src/payment_system/contracts/bitcoin/rate.py`: `UNIT_SYMBOL`,
            // `UNIT_DECIMALS`, and one whole BTC being `SATOSHI_PER_BTC` (1e8) satoshi.
            "btc" => {
                let mu_per_satoshi = yaml_scalar(
                    document.as_ref(),
                    &["ledgers", "bitcoin", "payments", "MU_PER_SATOSHI"],
                )
                .and_then(|value| value.parse::<f64>().ok())
                .filter(|value| *value > 0.0)
                .unwrap_or(1.0);
                let mu_per_unit = mu_per_satoshi * 1e8;
                Self {
                    unit_name: name,
                    symbol: "BTC".to_string(),
                    mu_per_unit_pow10: exact_pow10(mu_per_unit),
                    mu_per_unit,
                    decimals: 8,
                    mu_per_nanoerg,
                }
            }
            // A unit the operator declared under `ui.UNITS.<name>`. Its rate is static
            // and nothing refreshes it, exactly as on the node side.
            _ => {
                let unit_keys = ["ui", "UNITS", name.as_str()];
                let mu_per_unit = yaml_scalar(
                    document.as_ref(),
                    &[unit_keys[0], unit_keys[1], unit_keys[2], "MU_PER_UNIT"],
                )
                .and_then(|value| value.parse::<f64>().ok())
                .filter(|value| *value > 0.0)
                .unwrap_or(1.0);
                Self {
                    symbol: yaml_string(
                        document.as_ref(),
                        &[unit_keys[0], unit_keys[1], unit_keys[2], "SYMBOL"],
                    )
                    .unwrap_or_else(|| name.to_uppercase()),
                    decimals: yaml_scalar(
                        document.as_ref(),
                        &[unit_keys[0], unit_keys[1], unit_keys[2], "DECIMALS"],
                    )
                    .and_then(|value| value.parse::<usize>().ok())
                    .unwrap_or(2),
                    unit_name: name,
                    mu_per_unit_pow10: exact_pow10(mu_per_unit),
                    mu_per_unit,
                    mu_per_nanoerg,
                }
            }
        }
    }

    /// Render a raw MU amount (as stored in the catalogue) in the display unit.
    /// Anything unparseable is passed through untouched rather than guessed at.
    pub fn format_raw(&self, raw: &str) -> String {
        let digits = raw.trim();
        let (sign, digits) = match digits.strip_prefix('-') {
            Some(rest) => ("-", rest),
            None => ("", digits),
        };
        if digits.is_empty() || !digits.bytes().all(|byte| byte.is_ascii_digit()) {
            return raw.to_string();
        }

        let text = match self.mu_per_unit_pow10 {
            Some(0) => abbreviate_mu(digits.trim_start_matches('0')),
            Some(shift) => {
                let shift = shift as usize;
                let padded = format!("{digits:0>width$}", width = shift + 1);
                let split = padded.len() - shift;
                let whole = &padded[..split];
                let fraction = padded[split..].trim_end_matches('0');
                if fraction.is_empty() {
                    whole.to_string()
                } else {
                    format!("{whole}.{fraction}")
                }
            }
            None => {
                let Ok(value) = digits.parse::<f64>() else {
                    return raw.to_string();
                };
                let text = format!("{:.*}", self.decimals, value / self.mu_per_unit);
                text.trim_end_matches('0').trim_end_matches('.').to_string()
            }
        };
        let text = if text.is_empty() { "0" } else { &text };
        format!("{sign}{text} {}", self.symbol)
    }

    pub fn format_mu(&self, mu: u64) -> String {
        self.format_raw(&mu.to_string())
    }
}

/// One configurable price. The catalogue mirrors `PRICE_KEYS` in
/// `src/utils/config_validation.py`; keeping the two in step is what makes the bars an
/// editor for the real config rather than a decoration.
#[derive(Debug, Clone)]
pub struct PriceEntry {
    /// Unique row id. The config key for a node-wide price, and `<arch>/<key>` for a
    /// per-architecture override -- the two would otherwise collide on the same key,
    /// and the selection is tracked by id.
    pub id: String,
    /// Key under `pricing:` (or under `pricing.BY_ARCH.<arch>:`) in config.yaml.
    pub key: &'static str,
    /// Short label for the bar.
    pub short: String,
    /// What the price is charged per, for the legend.
    pub per: &'static str,
    /// Recurring prices are charged for as long as a resource is held; one-off ones
    /// price an event. They are shown apart because their magnitudes are unrelated,
    /// and a shared axis would flatten one of the groups into nothing.
    pub recurring: bool,
    /// The architecture this price applies to, for a per-arch override; `None` for the
    /// node-wide price, which every arch pays unless overridden.
    pub arch: Option<&'static str>,
    /// True when this row is a per-arch override that is NOT written in config.yaml:
    /// it shows the scalar price it inherits, so the operator can see what an arch is
    /// charged and edit it in place, rather than having to know the block exists.
    pub inherited: bool,
    pub mu: u64,
}

impl PriceEntry {
    /// Where this price lives in config.yaml.
    pub fn config_path(&self) -> Vec<ConfigPathSegment> {
        let mut path = vec![ConfigPathSegment::Key("pricing".to_string())];
        if let Some(arch) = self.arch {
            path.push(ConfigPathSegment::Key(PRICING_BY_ARCH_KEY.to_string()));
            path.push(ConfigPathSegment::Key(arch.to_string()));
        }
        path.push(ConfigPathSegment::Key(self.key.to_string()));
        path
    }

    /// How this price is named in status lines and editor titles.
    pub fn config_label(&self) -> String {
        match self.arch {
            Some(arch) => format!("pricing.{PRICING_BY_ARCH_KEY}.{arch}.{}", self.key),
            None => format!("pricing.{}", self.key),
        }
    }
}

impl Identifiable for PriceEntry {
    fn id(&self) -> &str {
        &self.id
    }
}

const PRICE_CATALOGUE: [(&str, &str, &str, bool); 9] = [
    ("RAM_MU_PER_GIB_HOUR", "RAM", "per GiB-hour", true),
    ("CPU_MU_PER_VCPU_HOUR", "CPU", "per vCPU-hour", true),
    ("DISK_MU_PER_GIB_HOUR", "DISK", "per GiB-hour", true),
    ("NET_MU_PER_GIB", "NET", "per GiB relayed", true),
    ("BUILD_MU", "BUILD", "per container build", false),
    ("TUNNEL_OPEN_MU", "TUNNEL", "per tunnel opened", false),
    ("MODIFY_RESOURCES_MU", "RESIZE", "per resource change", false),
    ("STATEMENT_QUERY_MU", "STATEMENT", "per balance statement", false),
    ("STATEMENT_ROW_MU", "ROW", "per statement row", false),
];

/// The block under `pricing:` holding per-architecture overrides. Mirrors
/// `PRICING_BY_ARCH_KEY` in `src/utils/monetary.py`.
pub const PRICING_BY_ARCH_KEY: &str = "BY_ARCH";

/// Prices that may be set per architecture, and the architectures they may be set for.
/// Mirrors `PER_ARCH_PRICE_KEYS` in `src/utils/config_validation.py`.
///
/// Only memory: the guest kernel reserve the node absorbs differs per arch, and
/// nothing else has a per-arch cost to recover.
const PER_ARCH_PRICE_KEYS: [&str; 1] = ["RAM_MU_PER_GIB_HOUR"];
pub const PRICED_ARCHITECTURES: [&str; 2] = ["linux/amd64", "linux/arm64"];

/// The guest kernel reserve, per architecture: how much MORE than a service's declared
/// memory the VM is booted with, so the service really gets what it declared.
///
/// Mirrors `_DEFAULT_GUEST_KERNEL_RESERVE` in `src/virtualizers/ch/limits.py` and is
/// overridden from the same config keys, so the figure shown is the one the node
/// will reserve.
///
/// It matters on the PRICING page because **the node absorbs it**: every GiB sold
/// commits more than a GiB of host RAM, so a memory price set without it in view
/// under-recovers silently.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct GuestKernelReserve {
    pub fixed_mib: u64,
    pub ratio: f64,
}

impl GuestKernelReserve {
    /// Bytes reserved on top of `usable_bytes`. The same model as
    /// `limits.guest_kernel_reserve_bytes`: a fixed part (the kernel image, percpu
    /// areas, reserved low memory -- what actually differs per arch) plus a share of
    /// the guest (one `struct page` per 4 KiB frame, near-identical on both).
    pub fn bytes_for(&self, usable_bytes: u64) -> u64 {
        if usable_bytes == 0 {
            return 0;
        }
        self.fixed_mib * 1024 * 1024 + (usable_bytes as f64 * self.ratio).ceil() as u64
    }

    /// What one GiB sold actually costs the node in host RAM, as a multiplier: at
    /// 1.18, a node earning `p` per GiB-hour declared earns `p / 1.18` per GiB-hour
    /// of host RAM committed.
    pub fn commitment_multiplier(&self, usable_bytes: u64) -> f64 {
        if usable_bytes == 0 {
            return 1.0;
        }
        (usable_bytes + self.bytes_for(usable_bytes)) as f64 / usable_bytes as f64
    }
}

/// The ratio is the same on both arches because the physics is: one `struct page`
/// per 4 KiB frame does not know what instruction set it describes. 2.5% clears the
/// fitted measurements (1.80% amd64, 2.10% arm64) and the 1.5625% floor with
/// headroom. Margin on a multiplier is multiplied too, so the fixed part -- which
/// does differ per arch -- is where it is cheap.
const DEFAULT_GUEST_KERNEL_RESERVE: [(&str, u64, f64); 2] = [
    ("linux/amd64", 40, GUEST_KERNEL_RESERVE_RATIO),
    ("linux/arm64", 32, GUEST_KERNEL_RESERVE_RATIO),
];

/// Mirrors `_GUEST_KERNEL_RESERVE_RATIO` in `src/virtualizers/ch/limits.py`.
const GUEST_KERNEL_RESERVE_RATIO: f64 = 0.025;

/// The reserve for each priced architecture, config overrides applied.
fn get_guest_kernel_reserves(config: &Path) -> Vec<(&'static str, GuestKernelReserve)> {
    let document = read_yaml(config).ok();
    PRICED_ARCHITECTURES
        .iter()
        .map(|arch| {
            let (_, default_mib, default_ratio) = DEFAULT_GUEST_KERNEL_RESERVE
                .iter()
                .find(|(tag, ..)| tag == arch)
                .copied()
                .unwrap_or(("", 0, 0.0));
            let read = |leaf: &str| -> Option<String> {
                yaml_scalar(
                    document.as_ref(),
                    &["virtualizers", "ch", "GUEST_KERNEL_RESERVE", arch, leaf],
                )
            };
            let reserve = GuestKernelReserve {
                fixed_mib: read("MIB")
                    .and_then(|value| value.trim().parse::<u64>().ok())
                    .unwrap_or(default_mib),
                ratio: read("RATIO")
                    .and_then(|value| value.trim().parse::<f64>().ok())
                    .filter(|value| value.is_finite() && *value >= 0.0)
                    .unwrap_or(default_ratio),
            };
            (*arch, reserve)
        })
        .collect()
}

/// The scarcity surcharge, which bounds what any of these prices can become, and the
/// price bound that the quotes promise over it (#636).
#[derive(Debug, Clone, Copy)]
pub struct Scarcity {
    pub max_multiplier: u64,
    pub curve: f64,
    /// `pricing.PRICE_BOUNDED`.
    pub price_bounded: bool,
    /// `pricing.PRICE_VOLATILITY`, or `None` when the node computes it.
    pub price_volatility: Option<f64>,
    /// `pricing.PRICE_VOLATILITY_PERIOD_HOURS`; 0 is one period for the whole life.
    pub volatility_period_hours: f64,
    /// `pricing.PRICE_VOLATILITY_MIN`, the floor of the computed volatility.
    pub volatility_min: f64,
}

impl Default for Scarcity {
    fn default() -> Self {
        Self {
            max_multiplier: 1,
            curve: 1.0,
            price_bounded: true,
            price_volatility: None,
            volatility_period_hours: 24.0,
            volatility_min: 0.05,
        }
    }
}

impl Scarcity {
    /// The price bound as one line: whether the quotes promise it, and how far a price
    /// may rise per period, from the launch of the instance.
    pub fn bound_text(&self) -> String {
        if !self.price_bounded {
            return "none (the price follows the load)".to_string();
        }
        let period = if self.volatility_period_hours > 0.0 {
            format!("per {} h", self.volatility_period_hours)
        } else {
            "for the whole life".to_string()
        };
        match self.price_volatility {
            Some(v) => format!("+{}% {period}", v * 100.0),
            None => format!("computed, at least +{}% {period}", self.volatility_min * 100.0),
        }
    }
}

pub(crate) fn get_prices(config: &Path) -> (Vec<PriceEntry>, Scarcity) {
    let document = read_yaml(config).ok();
    let read = |key: &str| -> u64 {
        yaml_scalar(document.as_ref(), &["pricing", key])
            .and_then(|value| value.trim().parse::<f64>().ok())
            .filter(|value| value.is_finite() && *value >= 0.0)
            .map(|value| value as u64)
            .unwrap_or(0)
    };
    let mut entries: Vec<PriceEntry> = PRICE_CATALOGUE
        .iter()
        .map(|(key, short, per, recurring)| PriceEntry {
            id: (*key).to_string(),
            key,
            short: (*short).to_string(),
            per,
            recurring: *recurring,
            arch: None,
            inherited: false,
            mu: read(key),
        })
        .collect();

    // One row per (architecture, key), always -- including arches with no price
    // written, which show the scalar they inherit. An arch that appeared only once
    // configured would have to be known about before it could be reached.
    for arch in PRICED_ARCHITECTURES {
        for key in PER_ARCH_PRICE_KEYS {
            let (short, per, recurring) = PRICE_CATALOGUE
                .iter()
                .find(|(catalogue_key, ..)| *catalogue_key == key)
                .map(|(_, short, per, recurring)| (*short, *per, *recurring))
                .unwrap_or((key, "", true));
            let configured = yaml_scalar(
                document.as_ref(),
                &["pricing", PRICING_BY_ARCH_KEY, arch, key],
            )
            .and_then(|value| value.trim().parse::<f64>().ok())
            .filter(|value| value.is_finite() && *value >= 0.0)
            .map(|value| value as u64);
            entries.push(PriceEntry {
                id: format!("{arch}/{key}"),
                key,
                // The arch after the resource, so the per-arch rows sort and read as
                // variations of the price above them rather than as separate prices.
                short: format!("{short}·{}", arch.rsplit('/').next().unwrap_or(arch)),
                per,
                recurring,
                arch: Some(arch),
                inherited: configured.is_none(),
                mu: configured.unwrap_or_else(|| read(key)),
            });
        }
    }
    let scarcity = Scarcity {
        max_multiplier: yaml_scalar(document.as_ref(), &["pricing", "SCARCITY_MAX_MULTIPLIER"])
            .and_then(|value| value.trim().parse::<u64>().ok())
            .unwrap_or(1)
            .max(1),
        curve: yaml_scalar(document.as_ref(), &["pricing", "SCARCITY_CURVE"])
            .and_then(|value| value.trim().parse::<f64>().ok())
            .filter(|value| *value > 0.0)
            .unwrap_or(1.0),
        price_bounded: yaml_scalar(document.as_ref(), &["pricing", "PRICE_BOUNDED"])
            .map(|value| value.trim() != "false")
            .unwrap_or(true),
        price_volatility: yaml_scalar(document.as_ref(), &["pricing", "PRICE_VOLATILITY"])
            .and_then(|value| value.trim().parse::<f64>().ok())
            .filter(|value| value.is_finite() && *value >= 0.0),
        volatility_period_hours: yaml_scalar(
            document.as_ref(),
            &["pricing", "PRICE_VOLATILITY_PERIOD_HOURS"],
        )
        .and_then(|value| value.trim().parse::<f64>().ok())
        .filter(|value| value.is_finite() && *value >= 0.0)
        .unwrap_or(24.0),
        volatility_min: yaml_scalar(document.as_ref(), &["pricing", "PRICE_VOLATILITY_MIN"])
            .and_then(|value| value.trim().parse::<f64>().ok())
            .filter(|value| value.is_finite() && *value >= 0.0)
            .unwrap_or(0.05),
    };
    (entries, scarcity)
}

/// Seconds since the Unix epoch, or `None` on a machine whose clock predates it.
///
/// Only ever used to say how long ago something happened, so a clock that cannot be
/// read means "no age to show" rather than an age of zero.
pub fn unix_now() -> Option<i64> {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .ok()
        .map(|elapsed| elapsed.as_secs() as i64)
}

/// Minutes since local midnight.
///
/// Asked of SQLite, the only thing in this binary that knows local time -- `std` has
/// no local clock, and a date library for one number is a poor trade. Falls back to
/// midnight rather than refusing to draw the day.
pub fn local_minute_of_day() -> u16 {
    fn query() -> Option<u16> {
        let connection = rusqlite::Connection::open_in_memory().ok()?;
        let text: String = connection
            .query_row("SELECT strftime('%H:%M', 'now', 'localtime')", [], |row| {
                row.get(0)
            })
            .ok()?;
        crate::schedule::parse_clock(&text)
    }
    query().unwrap_or(0)
}

/// The four keys a working day is, and the label the change is reported under.
///
/// Pure, and separate from `App::commit_schedule`, like `chained_write`: starting the
/// write spawns a task, so a test going through the method would need a runtime to
/// ask what reaches config.yaml.
///
/// `WINDOWS` is written whole as one flow-style sequence: the count of windows
/// changes between edits, so there is no fixed set of per-window keys to assign into.
pub fn schedule_writes(schedule: &schedule::Schedule) -> (String, Vec<(String, String)>) {
    let windows_yaml = format!(
        "[{}]",
        schedule
            .windows
            .iter()
            .map(|window| format!(
                "{{START: \"{}\", END: \"{}\"}}",
                schedule::format_clock(window.start),
                schedule::format_clock(window.end),
            ))
            .collect::<Vec<_>>()
            .join(", ")
    );
    let writes = vec![
        (
            "activity_window.ENABLED".to_string(),
            schedule.enabled.to_string(),
        ),
        ("activity_window.WINDOWS".to_string(), windows_yaml),
        (
            "activity_window.ON_CLOSE".to_string(),
            schedule.on_close.as_str().to_string(),
        ),
    ];
    // All three every time, including the ones that did not move: `yq` sets what it is
    // given, and a schedule written as a partial set would leave the node running some
    // of the old decision and some of the new.
    let label = if schedule.always_open() {
        "Set schedule: always open".to_string()
    } else if schedule.windows.len() == 1 {
        let window = schedule.windows[0];
        format!(
            "Set schedule {} -> {}",
            schedule::format_clock(window.start),
            schedule::format_clock(window.end)
        )
    } else {
        format!("Set schedule: {} windows", schedule.windows.len())
    };
    (label, writes)
}

/// `activity_window.WINDOWS` as the page edits it: one [`schedule::Window`] per list
/// entry, or none of them read at all if any entry cannot be parsed -- mirroring
/// `activity_window.windows()`, which voids the whole schedule rather than only the
/// entry that is wrong, so a typo cannot silently narrow the hours to whatever else
/// happened to parse.
fn schedule_windows_from_document(document: Option<&Value>) -> Vec<schedule::Window> {
    let Some(sequence) =
        yaml_at(document, &["activity_window", "WINDOWS"]).and_then(Value::as_sequence)
    else {
        return Vec::new();
    };
    let mut parsed = Vec::with_capacity(sequence.len());
    for entry in sequence {
        let start = entry
            .get("START")
            .and_then(Value::as_str)
            .and_then(schedule::parse_clock);
        let end = entry
            .get("END")
            .and_then(Value::as_str)
            .and_then(schedule::parse_clock);
        match (start, end) {
            (Some(start), Some(end)) => parsed.push(schedule::Window { start, end }),
            _ => return Vec::new(),
        }
    }
    parsed
}

fn read_yaml(path: &Path) -> Result<Value, String> {
    let content = fs::read_to_string(path)
        .map_err(|error| format!("Unable to read {}: {error}", path.display()))?;
    serde_yaml::from_str(&content)
        .map_err(|error| format!("Unable to parse {}: {error}", path.display()))
}

fn yaml_string(document: Option<&Value>, keys: &[&str]) -> Option<String> {
    let mut value = document?;
    for key in keys {
        value = value.get(*key)?;
    }
    value.as_str().map(ToString::to_string)
}

/// The value at a dotted path, whatever shape it is -- a mapping, a sequence, or a
/// scalar. `yaml_string`/`yaml_scalar` stop at a leaf scalar; this is for a list like
/// `activity_window.WINDOWS`, read whole rather than key by key.
fn yaml_at<'a>(document: Option<&'a Value>, keys: &[&str]) -> Option<&'a Value> {
    let mut value = document?;
    for key in keys {
        value = value.get(*key)?;
    }
    Some(value)
}

/// Read a scalar as text, whatever YAML type it happens to be.
///
/// `yaml_string` only sees quoted strings, so a bare `1000000` -- which is how
/// prices are written -- would read as absent and show as free.
pub fn yaml_scalar(document: Option<&Value>, keys: &[&str]) -> Option<String> {
    let mut value = document?;
    for key in keys {
        value = value.get(*key)?;
    }
    match value {
        Value::String(text) => Some(text.clone()),
        Value::Number(number) => Some(number.to_string()),
        Value::Bool(flag) => Some(flag.to_string()),
        _ => None,
    }
}

/// `network.GATEWAY_PORT` as written, or None when the file cannot be read.
///
/// The sentinel `auto` and a real port are both just text here: what matters is
/// whether the value changed, not what it means.
fn read_gateway_port(config: &Path) -> Option<String> {
    read_yaml(config)
        .ok()
        .and_then(|document| yaml_scalar(Some(&document), &["network", "GATEWAY_PORT"]))
}

/// `network.GATEWAY_PLAINTEXT_PORT` exactly as written, unresolved.
///
/// Read raw rather than through `alerts::plaintext_assigned_port`: this is a
/// before/after diff to decide whether to drop `gateway_plaintext_port_passed`, so
/// what matters is whether the *key* changed, not what it resolves to. Resolving
/// `auto` here would also need the (possibly also-changing) TLS port, which the
/// caller already diffs on its own.
fn read_gateway_plaintext_port_raw(config: &Path) -> Option<String> {
    read_yaml(config).ok().and_then(|document| {
        yaml_scalar(Some(&document), &["network", "GATEWAY_PLAINTEXT_PORT"])
    })
}

fn resolve_config_path(value: &str, main_dir: &Path, storage: Option<&Path>) -> PathBuf {
    let main = main_dir.to_string_lossy();
    let storage_text = storage
        .map(|path| path.to_string_lossy().to_string())
        .unwrap_or_default();
    let expanded = value
        .replace("${main.MAIN_DIR}", &main)
        .replace("${main.STORAGE}", &storage_text);
    let path = PathBuf::from(expanded);
    if path.is_absolute() {
        path
    } else {
        main_dir.join(path)
    }
}

#[derive(Debug)]
pub struct TabsState {
    pub index: usize,
}

impl TabsState {
    pub fn page(&self) -> Page {
        Page::ALL[self.index]
    }

    /// The group the current page is in, which is the group highlighted on the top
    /// row. Derived rather than stored: two pieces of state that can disagree about
    /// which group is open is a bug waiting for a page to be moved.
    pub fn group(&self) -> PageGroup {
        self.page().group()
    }

    /// Move to the group `delta` steps away, wrapping, and land on its first page.
    ///
    /// Its *first* page, not the one last visited: a remembered position would mean
    /// `]` twice then `[` twice does not return you where you started.
    pub fn cycle_group(&mut self, delta: isize) {
        let groups = PageGroup::ALL.len() as isize;
        let current = self.group().index() as isize;
        let next = (current + delta).rem_euclid(groups) as usize;
        self.select_group(PageGroup::ALL[next]);
    }

    /// Open `group` on its first page. A no-op if it is already the open group, so
    /// pressing a group's own number key does not throw away the page you are on.
    pub fn select_group(&mut self, group: PageGroup) {
        if self.group() == group {
            return;
        }
        if let Some(index) = Page::ALL.iter().position(|page| page.group() == group) {
            self.index = index;
        }
    }

    /// Move `delta` tabs within the current group, wrapping inside it.
    ///
    /// Within, not across: the two axes of navigation are kept on two sets of keys.
    pub fn cycle_tab(&mut self, delta: isize) {
        let pages = self.group().pages();
        if pages.len() <= 1 {
            return;
        }
        let current = pages
            .iter()
            .position(|page| *page == self.page())
            .unwrap_or(0) as isize;
        let next = (current + delta).rem_euclid(pages.len() as isize) as usize;
        self.select_page(pages[next]);
    }

    pub fn select_page(&mut self, page: Page) {
        if let Some(index) = Page::ALL.iter().position(|candidate| *candidate == page) {
            self.index = index;
        }
    }

    pub fn next(&mut self) {
        self.index = (self.index + 1) % Page::ALL.len();
    }

    pub fn previous(&mut self) {
        self.index = if self.index == 0 {
            Page::ALL.len() - 1
        } else {
            self.index - 1
        };
    }
}

#[derive(Debug)]
pub struct StatefulList<T: Identifiable> {
    pub state: TableState,
    pub state_id: Option<String>,
    pub items: Vec<T>,
}

impl<T: Identifiable> StatefulList<T> {
    pub fn with_items(items: Vec<T>) -> Self {
        Self {
            state: TableState::default(),
            state_id: None,
            items,
        }
    }

    pub fn refresh(&mut self, items: Vec<T>) {
        let selected_id = self.state_id.clone();
        self.items = items;
        if self.items.is_empty() {
            self.state.select(None);
            self.state_id = None;
            return;
        }
        if let Some(id) = selected_id {
            if let Some(index) = self.items.iter().position(|item| item.id() == id) {
                self.state.select(Some(index));
                self.state_id = Some(id);
                return;
            }
        }
        self.state.select(None);
        self.state_id = None;
    }

    pub fn selected(&self) -> Option<&T> {
        self.state
            .selected()
            .and_then(|index| self.items.get(index))
    }

    /// Select the row `visible` places down from the first one on screen — what a
    /// click lands on, since a scrolled table's first visible row is `offset`, not 0.
    /// Ignores a click past the last row, so empty space below the table selects nothing.
    pub fn select_visible(&mut self, visible: usize) {
        self.select_visible_index(self.state.offset() + visible);
    }

    /// Select by absolute index, for a click that resolved to an item rather than to
    /// a position on screen (a price bar, which is drawn in its own order).
    pub fn select_visible_index(&mut self, index: usize) {
        if let Some(item) = self.items.get(index) {
            self.state_id = Some(item.id().to_string());
            self.state.select(Some(index));
        }
    }

    pub fn next(&mut self) {
        if self.items.is_empty() {
            return;
        }
        let index = match self.state.selected() {
            Some(index) if index + 1 < self.items.len() => index + 1,
            _ => 0,
        };
        self.state.select(Some(index));
        self.state_id = Some(self.items[index].id().to_string());
    }

    pub fn previous(&mut self) {
        if self.items.is_empty() {
            return;
        }
        let index = match self.state.selected() {
            Some(0) | None => self.items.len() - 1,
            Some(index) => index - 1,
        };
        self.state.select(Some(index));
        self.state_id = Some(self.items[index].id().to_string());
    }
}

/// Where the cursor is on the POLICIES page, and where the page last drew things so a
/// click can be resolved back to them.
///
/// (organelle, lever) rather than a flat index: ←/→ move between boxes while ↑/↓
/// move inside one, which is what makes the layout navigable without a mouse.
#[derive(Debug, Default)]
pub struct CellState {
    pub organelle: usize,
    pub lever: usize,
    /// Which profile the picker has highlighted.
    pub profile: usize,
    /// Where each organelle's box was drawn, for click routing.
    pub organelle_areas: Vec<(usize, Rect)>,
    /// Where each lever row was drawn: (organelle, lever, row).
    pub lever_areas: Vec<(usize, usize, Rect)>,
}

impl CellState {
    /// The organelle the cursor is in.
    pub fn organelle(&self) -> Organelle {
        Organelle::ALL[self.organelle.min(Organelle::ALL.len() - 1)]
    }

    /// The lever under the cursor, or None when the organelle is empty.
    pub fn selected(&self) -> Option<&'static Lever> {
        self.organelle().levers().get(self.lever).copied()
    }

    /// Move to another organelle, keeping the cursor on a row that exists there.
    fn go_to_organelle(&mut self, index: usize) {
        self.organelle = index % Organelle::ALL.len();
        let count = self.organelle().levers().len();
        self.lever = self.lever.min(count.saturating_sub(1));
    }
}

pub struct App {
    pub title: &'static str,
    pub tabs: TabsState,
    pub running: bool,
    pub peers: StatefulList<Peer>,
    pub clients: StatefulList<Client>,
    /// The DEAD page: instances that are gone, newest death first.
    pub dead: StatefulList<crate::dead::DeadInstance>,
    /// What the DEAD page shows under the table for the selected row.
    pub dead_view: crate::dead::DeadView,
    /// The TUNNELS page: running `nodo tunnel` processes, read from the registry.
    pub tunnels: StatefulList<crate::tunnels::Tunnel>,
    /// The TUNNELS page's second table: the `ServiceTunnel` streams this node relays
    /// for others, from the daemon's snapshot. Listed only, never selected.
    pub inbound_tunnels: Vec<crate::tunnels::InboundStream>,
    /// The instance a `t` on INSTANCES opened the new-tunnel prompt for; `None` when
    /// the prompt came from TUNNELS and the instance is typed.
    pub tunnel_instance: Option<String>,
    /// The PACKS page: `nodo pack` runs, newest first, read from the registry.
    pub packs: StatefulList<crate::packs::Pack>,
    /// The CHAT sidebar (issue #431): every conversation, served here or mirrored,
    /// grouped by peer -- see `chat::ChatEntry`.
    pub conversations: StatefulList<ChatEntry>,
    pub conversations_error: Option<String>,
    pub instances: StatefulList<Instance>,
    pub services: StatefulList<Service>,
    pub config_all: Vec<ConfigEntry>,
    pub config_filter: String,
    /// Case-insensitive text a node log line must hold to be shown on LOGS. Empty shows all.
    pub log_filter: String,
    /// Open/selected state for the collapsible configuration tree. The identifier
    /// is the per-segment token path (e.g. `["virtualizers", "ch", "MIN_MEM_MIB"]`,
    /// or `["servers", "[1]", "id"]` for a sequence element), which lets the tree
    /// keep its expanded sections and selection stable across refreshes and edits.
    pub config_tree_state: TreeState<String>,
    /// Cursor and hit-test geometry for the POLICIES page.
    pub cell: CellState,
    /// config.yaml as a parsed document, from which every cell lever's position is
    /// derived. Cached and refreshed with the rest of the data rather than read per
    /// frame: the page is redrawn on every keystroke and tick, and re-parsing a
    /// 40 KB file that often is work nobody asked for.
    pub config_document: Option<Value>,
    /// config.yaml itself: what the running node loaded. Differs from
    /// `config_document` while a change is staged in config.pending.yaml.
    pub running_document: Option<Value>,
    /// Editable price vector, and how the operator's money is denominated.
    pub prices: StatefulList<PriceEntry>,
    /// Which row of the ENERGY page's fixed catalogue the cursor is on (issue #395).
    ///
    /// A plain index rather than a `StatefulList`: the catalogue is a compile-time
    /// constant, so nothing can reorder it and there is nothing for re-find-by-id to
    /// protect against.
    pub energy_selected: usize,
    /// Where the ENERGY page last drew each row, so a click can be mapped back to the
    /// key under it. Written by `draw_energy` each frame, same as the SCHEDULE page's
    /// edge and button areas.
    pub energy_row_areas: Vec<(usize, Rect)>,
    pub scarcity: Scarcity,
    pub money: Money,
    /// Which window the SCHEDULE page is editing, which of its edges the arrows move,
    /// and the schedule as edited but not yet applied.
    ///
    /// A draft rather than a write per keypress: the three keys are one decision, and
    /// applying them separately would restart the node onto a combination nobody
    /// chose -- 22:00→06:00 reached through 22:00→18:00 is a day shift that
    /// `ON_CLOSE: stop` would act on.
    pub schedule_edge: schedule::Edge,
    /// Index into `schedule().windows` of the window the arrows and `d` act on.
    /// Clamped to the list's length every time it changes size.
    pub schedule_selected: usize,
    pub schedule_draft: Option<schedule::Schedule>,
    /// Where the SCHEDULE page last drew each clickable element, so a click can be
    /// mapped back to it. Written by `draw_schedule` each frame.
    pub schedule_edge_areas: Vec<(usize, schedule::Edge, Rect)>,
    pub schedule_remove_areas: Vec<(usize, Rect)>,
    pub schedule_add_area: Rect,
    pub schedule_enabled_area: Rect,
    pub schedule_on_close_area: Rect,
    /// Where the 24-hour bar was drawn last frame, and how many minutes one of its
    /// cells covers. `None` before the page has been drawn, or when the pane is too
    /// narrow for a bar at all.
    ///
    /// The bar is the page's picture of the day; dragging an edge along it is the
    /// one gesture that matches what the operator is looking at. Recorded rather
    /// than recomputed, for the same reason the price bars are: the layout depends
    /// on the width the pane happened to get.
    pub schedule_bar: Option<schedule::ScheduleBar>,
    /// Which window edge the mouse is currently dragging, while a button is held.
    pub schedule_drag: Option<(usize, schedule::Edge)>,
    /// Where each price bar was drawn last frame, by [`PriceEntry::id`].
    ///
    /// Recorded rather than recomputed: `BarChart` decides the bars' widths and gaps
    /// from the space it is given, and an arithmetic reconstruction of that in the
    /// click handler would be a second implementation of the widget's layout, wrong
    /// the first time either side changed.
    pub price_bar_areas: Vec<(String, Rect)>,
    /// The config keys the open lever-key picker is offering, and which one is
    /// selected. Empty whenever the picker is closed.
    pub lever_keys: Vec<&'static str>,
    pub lever_key_index: usize,
    /// Which asset the `EditAssets` modal has highlighted.
    pub assets_index: usize,
    /// The new-asset form, while `AddAsset` is open.
    pub asset_form: AssetForm,
    /// The env vars of the service about to run ([`InputMode::ExecuteEnvs`]).
    pub env_form: crate::env_form::EnvForm,
    /// A month of demand folded onto the hours of a clock, drawn under the window on
    /// the SCHEDULE page so the hours can be chosen against what was actually asked
    /// for (issue #337).
    pub demand: DemandByHour,
    /// How many days of history `demand` covers.
    pub demand_days: u16,
    /// Minutes since local midnight: where "now" is on the working day.
    ///
    /// Local because `activity_window` is (`datetime.now()`, in `is_open`): a day drawn
    /// in UTC would not be the day the node enforces.
    ///
    /// A plain field, and deliberately so -- it is what makes the marker testable. No
    /// draw function asks the clock what time it is; they are handed this, so a test
    /// can render two different "now"s and watch the marker move (`schedule_now` in
    /// ui.rs). [`App::refresh_clock`] is the one place it is answered from the host.
    pub now_minute: u16,
    /// Last schedule clock refresh.
    last_clock_refresh: Instant,
    /// The guest kernel reserve per architecture, as the node will apply it. Shown on
    /// the pricing page because the node absorbs it: it is the gap between memory sold
    /// and host RAM committed, and it is what a memory price has to cover.
    pub guest_kernel_reserves: Vec<(&'static str, GuestKernelReserve)>,
    /// Detail for the selected peer / client, reloaded when the selection moves or the
    /// data refreshes — never per frame, since drawing must not touch the database.
    /// What each payment network has brought in, per window. Read from the catalogue
    /// with the rest of the local data, so it is as live as any balance on screen.
    pub earnings: Vec<LedgerEarnings>,
    /// What the network stakes on this node, from `nodo reputation --json`.
    pub reputation: NodeReputation,
    /// The LEDGER page: accounts, the open chain and the reads in flight (`ledger.rs`).
    pub ledger: crate::ledger::LedgerState,
    /// The RECEIPTS page: hops and faults (`receipts.rs`).
    pub receipts: crate::receipts::ReceiptsState,
    /// The CLAIMS page: the three tables of claims and the read in flight (`claims.rs`).
    pub claims: crate::claims::ClaimsState,
    /// What this node donates and what it counts, from `nodo donations --json`.
    pub donations: NodeDonations,
    /// What this node itself announces it can run, from `nodo resources --json`
    /// (issue #455): its own row of the Overview's total, and a card of its own.
    pub own_resources: crate::peer_resources::OwnResources,
    pub payment_report: serde_json::Value,
    pub payment_error: String,
    pub payment_rate_areas: Vec<(String, Rect)>,
    payment_task: Option<JoinHandle<Result<serde_json::Value, String>>>,
    last_payment_refresh: Option<Instant>,
    /// The same report's opinions, as the page's selectable table.
    ///
    /// A `StatefulList` rather than a cursor into `reputation.opinions`: the report
    /// is re-read wholesale every few minutes, and `refresh` re-finds the selection
    /// by id across that rather than leaving it on a row number.
    pub opinions: StatefulList<NodeOpinion>,
    pub peer_detail: Option<PeerDetail>,
    pub client_detail: Option<ClientDetail>,
    pub service_detail: Option<ServiceDetail>,
    /// The selected CHAT conversation's own messages, oldest first.
    pub conversation_messages: Vec<ChatMessageRow>,
    pub instances_grouped: bool,
    pub app_logs: Vec<String>,
    pub node_logs: Vec<String>,
    pub stats: DashboardStats,
    pub node_info: NodeInfo,
    /// Latest energy sample (issue #258). Missing until the node has written a row.
    pub node_energy: NodeEnergy,
    /// `energy_consumption` folded into hourly buckets over `energy_history_hours`,
    /// oldest first, for the ENERGY page's chart and the OVERVIEW card's totals
    /// (issue #442). Chronological, not folded by hour-of-day like `demand`: the
    /// question this answers is "when did this actually spike", which folding
    /// identical clock hours across days would erase.
    pub energy_series: EnergySeries,
    /// How many hours of history `energy_series` covers.
    pub energy_history_hours: u16,
    /// Whether [`Self::refresh`] should re-answer the operator alerts from disk.
    ///
    /// Off by default, so building an `App` does not consult the filesystem and a
    /// rendering test does not draw whatever banner its machine deserves.
    pub poll_alerts: bool,
    /// True when `with_profile_gate` ran: the first-run profile picker is wanted
    /// after the KyA. Off by default so constructing an `App` consults no files.
    pub profile_gate: bool,
    /// True while the picker is open as the first-run step, not from POLICIES. Then
    /// Esc skips and records the marker instead of just closing.
    pub profile_first_run: bool,
    /// Where each part of the profile deck was drawn last, for clicks. `None` when
    /// the picker is not open or the terminal showed the plain list instead.
    pub deck_zones: Option<crate::profile_deck_ui::DeckLayout>,
    /// The slide between two cards that is running, if any.
    pub deck_anim: Option<crate::profile_deck_ui::DeckSlide>,
    /// When the picker was opened: the clock of the blink of its title.
    pub deck_opened: Option<Instant>,
    /// The profile whose list of changes is waiting for `y` or `n`. While it is set,
    /// the list is drawn inside the deck, not in the plain text popup, and `n` goes
    /// back to the deck. Set only by a choice made in the deck.
    pub deck_confirm: Option<usize>,
    /// Where the buttons of that confirmation were drawn last, for clicks.
    pub deck_confirm_zones: Option<crate::profile_deck_ui::ConfirmLayout>,
    /// What the operator has to act on: the gateway port's firewall rule, and a
    /// missing Java runtime.
    ///
    /// Both were announced only to `app.log`, so a node that cannot serve and one
    /// that cannot be paid looked identical from this screen. Polled on the data
    /// tick, because drawing must not touch the filesystem.
    pub alerts: crate::alerts::Alerts,
    /// Why the peer list is empty, when it is empty because the query failed rather
    /// than because this node knows nobody.
    ///
    /// `get_peers` used to be `unwrap_or_default()`-ed straight into the list, so a
    /// schema the query had fallen behind rendered as `PEERS • 0 connected` — the
    /// same screen a brand-new node draws, and the reason nobody noticed for a
    /// release. The two states are not the same claim and no longer look the same.
    pub peers_error: Option<String>,
    pub paths: Paths,
    pub input_mode: InputMode,
    pub input: String,
    pub input_title: String,
    pub edit_config_path: Option<Vec<ConfigPathSegment>>,
    pub edit_config_secret: bool,
    /// Which widget the `EditConfig` popup should present for the value
    /// currently being edited (checkbox, stepper, enum picker, or freeform text).
    pub edit_kind: EditKind,
    /// Destructive action awaiting a y/N confirmation.
    pub pending_action: Option<PendingAction>,
    /// Client id and direction (true = debit) for the open `CreditClient` amount modal.
    pub credit_client_id: Option<String>,
    pub credit_client_decrement: bool,
    /// True when the open `CreditClient` modal moves the balance of an instance, not of
    /// a client: `nodo increase_deposit` / `decrease_deposit` instead of
    /// `credit_client` / `debit_client`.
    pub credit_is_instance: bool,
    /// The new-chat wizard's state (issue: TUI chat/peers/clients redesign): typed
    /// filter and highlighted index for `PickChatPeer`, and the peer it settled on.
    pub chat_wizard_peer_filter: String,
    pub chat_wizard_peer_index: usize,
    pub chat_wizard_peer_id: Option<String>,
    /// What the open `ComposeChatMessage` box will do with its body once sent --
    /// which `nodo` subcommand, and with what -- set by whichever of the new-chat
    /// wizard or `open_reply_prompt` opened it.
    pub chat_compose: Option<ChatCompose>,
    /// The service the open compose box will share as a card, and the attach
    /// picker's highlighted row (0 is "no attachment") -- issue #438.
    pub chat_attachment: Option<ChatService>,
    pub chat_service_index: usize,
    /// Where each service card's buttons, and the compose box's Attach button,
    /// were drawn this frame -- the same lifecycle as `id_copy_areas`.
    pub chat_card_buttons: Vec<(ChatCardAction, Rect)>,
    /// The eye at the right of each env var field, by field index, as last drawn.
    pub env_form_eye_buttons: Vec<(usize, Rect)>,
    pub chat_attach_area: Rect,
    pub chat_send_area: Rect,
    /// The ⟳ button on the PEERS table's border; `Rect::ZERO` when not drawn.
    pub peers_refresh_area: Rect,
    /// The invitation QR button next to it; `Rect::ZERO` when not drawn.
    pub peers_invite_area: Rect,
    /// The "change profile" button on the POLICIES page, where it was drawn last.
    pub profile_button_area: Rect,
    /// The open right-click menu, while `input_mode` is `ContextMenu`.
    pub context_menu: Option<crate::context_menu::ContextMenu>,
    /// The DOCS page: its index, the page open in it, and where both were drawn.
    pub docs: crate::docs::DocsState,
    /// The OFFER page: the model that the background task returned, and the view.
    pub offer: crate::offer::OfferState,
    /// The message view of the SERVICES page (`m`): see `message_view.rs`.
    pub service_message: crate::message_view::MessageState,
    /// Contents of the read-only Details overlay, when open.
    pub details: Option<DetailsView>,
    /// The sections of the Details overlay, when it has any (`nodo inspect --json`):
    /// a title and the lines of each. `details.lines` is the one now shown.
    pub details_tabs: Vec<(String, Vec<String>)>,
    pub details_tab: usize,
    pub status: String,
    /// Where the tab bar and the current page's selectable table were last drawn, so a
    /// click can be mapped back to a tab or a row. Written by the draw path each frame;
    /// `list_area` stays empty on pages with no table (Overview, Logs, All — the
    /// config tree tracks its own rendered area).
    pub tabs_area: Rect,
    /// Where the second row — the pages inside the open group — was last drawn, so a
    /// click on a page title can be mapped back to it. `Rect::ZERO` for a group with
    /// one page, which draws no second row at all.
    pub page_tabs_area: Rect,
    /// Whether the last frame was the "terminal too small" notice instead of a page
    /// (issue #453). The mouse is ignored while it is: every hit-test area a page
    /// recorded describes something not on screen.
    pub too_small: bool,
    pub list_area: Rect,
    /// The clickable id column's `[start, end)` on whichever table `list_area` names
    /// this frame (Peers/Clients/Chat all have one; every other page leaves this
    /// `None`) -- a click inside it copies that row's id instead of only selecting
    /// the row (issue: click-to-copy full IDs).
    pub id_column_x: Option<(u16, u16)>,
    /// Every precise "clicking here copies this id" hotspot drawn this frame --
    /// detail-card headers, mostly, where the id is already shown in full. Cleared
    /// and repopulated every draw, the same lifecycle as `list_area`.
    pub id_copy_areas: Vec<(String, Rect)>,
    pub sys: System,
    /// Previous sweep's per-instance counters, keyed by instance id, so CPU and
    /// network *rates* can be derived across refresh ticks. Rebuilt every sweep, so
    /// an instance that disappears takes its entry with it.
    instance_counters: HashMap<String, InstanceCounters>,
    /// The daemon's own cgroup `cpu.stat` `usage_usec`, and when it was read, so its
    /// CPU *rate* can be derived across ticks the same way `instance_counters` derives
    /// one per instance. A single reading rather than a map, since there is only ever
    /// one daemon.
    daemon_cpu_counter: Option<(Instant, u64)>,
    last_data_refresh: Instant,
    last_storage_refresh: Instant,
    last_wallet_refresh: Instant,
    wallet_task: Option<JoinHandle<Result<NodeInfo, String>>>,
    last_reputation_refresh: Instant,
    reputation_task: Option<JoinHandle<Result<NodeReputation, String>>>,
    last_donations_refresh: Instant,
    donations_task: Option<JoinHandle<Result<NodeDonations, String>>>,
    last_own_resources_refresh: Instant,
    own_resources_task: Option<JoinHandle<Result<crate::peer_resources::Announced, String>>>,
    /// In-flight background `nodo` command, if any (keeps the UI responsive).
    pub(crate) command_task: Option<JoinHandle<CommandOutcome>>,
    /// In-flight configuration transaction: write, restart, and revert on failure.
    /// Separate from `command_task` because it holds config.yaml's backup for its
    /// whole duration, and only one may do that at a time.
    config_task: Option<JoinHandle<ConfigTransaction>>,
    /// What to do with the interface once that transaction lands.
    config_follow_up: ConfigFollowUp,
}

impl Default for App {
    fn default() -> Self {
        let paths = Paths::discover();
        let config_all = get_config_entries(&paths.config).unwrap_or_default();
        let (prices, scarcity) = get_prices(&paths.config);
        let now = Instant::now();
        Self {
            title: "NODO OPERATIONS",
            tabs: TabsState { index: 0 },
            running: true,
            peers: StatefulList::with_items(get_peers(&paths.database).unwrap_or_default()),
            clients: StatefulList::with_items(get_clients(&paths.database).unwrap_or_default()),
            dead: StatefulList::with_items(Vec::new()),
            dead_view: crate::dead::DeadView::default(),
            tunnels: StatefulList::with_items(crate::tunnels::read_tunnels(
                &crate::tunnels::tunnels_dir(&paths.storage),
            )),
            inbound_tunnels: crate::tunnels::read_inbound(&crate::tunnels::tunnels_dir(&paths.storage)),
            tunnel_instance: None,
            packs: StatefulList::with_items(crate::packs::read_packs(&crate::packs::packs_dir(
                &paths.storage,
            ))),
            conversations: StatefulList::with_items(
                crate::chat::load_entries(&paths.database).unwrap_or_default(),
            ),
            conversations_error: None,
            instances: StatefulList::with_items(Vec::new()),
            services: StatefulList::with_items(Vec::new()),
            config_all,
            config_filter: String::new(),
            log_filter: String::new(),
            config_tree_state: TreeState::default(),
            cell: CellState::default(),
            config_document: read_effective_yaml(&paths.config).ok(),
            running_document: read_yaml(&paths.config).ok(),
            prices: StatefulList::with_items(prices),
            energy_selected: 0,
            energy_row_areas: Vec::new(),
            scarcity,
            schedule_edge: schedule::Edge::Start,
            schedule_selected: 0,
            schedule_draft: None,
            schedule_edge_areas: Vec::new(),
            schedule_remove_areas: Vec::new(),
            schedule_add_area: Rect::ZERO,
            schedule_enabled_area: Rect::ZERO,
            schedule_on_close_area: Rect::ZERO,
            schedule_bar: None,
            schedule_drag: None,
            price_bar_areas: Vec::new(),
            lever_keys: Vec::new(),
            lever_key_index: 0,
            assets_index: 0,
            asset_form: AssetForm::default(),
            env_form: crate::env_form::EnvForm::default(),
            now_minute: local_minute_of_day(),
            last_clock_refresh: now,
            demand: DemandByHour::default(),
            demand_days: DEMAND_HISTORY_DAYS,
            money: Money::load(&paths.config),
            guest_kernel_reserves: get_guest_kernel_reserves(&paths.config),
            earnings: Vec::new(),
            reputation: NodeReputation::default(),
            ledger: Default::default(),
            receipts: Default::default(),
            claims: Default::default(),
            donations: NodeDonations::default(),
            own_resources: Default::default(),
            payment_report: serde_json::Value::Null,
            payment_error: String::new(),
            payment_rate_areas: Vec::new(),
            payment_task: None,
            last_payment_refresh: None,
            opinions: StatefulList::with_items(Vec::new()),
            peer_detail: None,
            client_detail: None,
            service_detail: None,
            conversation_messages: Vec::new(),
            instances_grouped: false,
            app_logs: vec!["TUI ready".to_string()],
            node_logs: read_last_matching(&paths.log, 250, "").unwrap_or_default(),
            stats: DashboardStats::default(),
            node_info: NodeInfo {
                service_status: "checking…".to_string(),
                ..NodeInfo::default()
            },
            node_energy: NodeEnergy::default(),
            energy_series: EnergySeries::default(),
            energy_history_hours: ENERGY_HISTORY_HOURS,
            poll_alerts: false,
            profile_gate: false,
            profile_first_run: false,
            deck_zones: None,
            deck_anim: None,
            deck_opened: None,
            deck_confirm: None,
            deck_confirm_zones: None,
            alerts: crate::alerts::Alerts::default(),
            peers_error: None,
            paths,
            input_mode: InputMode::Normal,
            input: String::new(),
            input_title: String::new(),
            edit_config_path: None,
            edit_config_secret: false,
            edit_kind: EditKind::Text,
            pending_action: None,
            credit_client_id: None,
            credit_client_decrement: false,
            credit_is_instance: false,
            chat_wizard_peer_filter: String::new(),
            chat_wizard_peer_index: 0,
            chat_wizard_peer_id: None,
            chat_compose: None,
            chat_attachment: None,
            chat_service_index: 0,
            chat_card_buttons: Vec::new(),
            env_form_eye_buttons: Vec::new(),
            chat_attach_area: Rect::ZERO,
            chat_send_area: Rect::ZERO,
            peers_refresh_area: Rect::ZERO,
            peers_invite_area: Rect::ZERO,
            profile_button_area: Rect::ZERO,
            context_menu: None,
            docs: crate::docs::DocsState::default(),
            offer: crate::offer::OfferState::default(),
            service_message: crate::message_view::MessageState::default(),
            details: None,
            details_tabs: Vec::new(),
            details_tab: 0,
            // Nothing to report until something happens: the footer's first line
            // already lists `r` and `q`, and saying them twice was noise.
            status: String::new(),
            tabs_area: Rect::ZERO,
            page_tabs_area: Rect::ZERO,
            too_small: false,
            list_area: Rect::ZERO,
            id_column_x: None,
            id_copy_areas: Vec::new(),
            sys: System::new_all(),
            instance_counters: HashMap::new(),
            daemon_cpu_counter: None,
            last_data_refresh: now.checked_sub(DATA_REFRESH_INTERVAL).unwrap_or(now),
            last_storage_refresh: now.checked_sub(Duration::from_secs(30)).unwrap_or(now),
            last_wallet_refresh: now.checked_sub(WALLET_REFRESH_INTERVAL).unwrap_or(now),
            wallet_task: None,
            last_reputation_refresh: now
                .checked_sub(REPUTATION_REFRESH_INTERVAL)
                .unwrap_or(now),
            reputation_task: None,
            last_donations_refresh: now
                .checked_sub(DONATIONS_REFRESH_INTERVAL)
                .unwrap_or(now),
            donations_task: None,
            last_own_resources_refresh: now
                .checked_sub(OWN_RESOURCES_REFRESH_INTERVAL)
                .unwrap_or(now),
            own_resources_task: None,
            command_task: None,
            config_task: None,
            config_follow_up: ConfigFollowUp::None,
        }
    }
}

/// The KyA overlay's contents: the document, or an honest account of why it is not
/// here (issue #395).
///
/// A missing `docs/KyA.md` does **not** refuse the operator. That is the CLI's rule
/// (`accept_kya` returns True when the script is absent), and refusing here would
/// make the TUI unusable from any install shipping the binary without the docs tree
/// -- which is what the released `tui-linux-amd64` asset is.
fn kya_view(paths: &Paths) -> DetailsView {
    let document = paths.kya_document();
    let lines = match fs::read_to_string(&document) {
        Ok(text) => text.lines().map(ToString::to_string).collect(),
        Err(error) => vec![
            format!("Could not read {} ({error}).", document.display()),
            String::new(),
            "The Know-your-Assumptions document is part of this installation and it is"
                .to_string(),
            "not where it should be, which means the install is incomplete rather than"
                .to_string(),
            "that there is nothing to agree to. It is also readable online:".to_string(),
            "  https://github.com/celaut-project/nodo/blob/dev/docs/KyA.md".to_string(),
            String::new(),
            "In short: nodo is alpha software, you run it at your own risk, you are".to_string(),
            "responsible for your own assets, and payments settle on a public chain".to_string(),
            "and are irreversible.".to_string(),
        ],
    };
    DetailsView {
        title: "KNOW YOUR ASSUMPTIONS".to_string(),
        lines,
        scroll: 0,
    }
}

impl App {
    pub fn new() -> Self {
        let mut app = Self::default();
        app.refresh_local(true);
        app
    }

    /// Start answering the operator alerts from disk (issue #395).
    ///
    /// Separate from construction, like `with_kya_gate`: these checks read files, and
    /// a constructor that consulted them would make every rendering test depend on
    /// what the machine happens to have on disk.
    pub fn with_operator_alerts(mut self) -> Self {
        self.poll_alerts = true;
        // `None`: the first `nodo info` has not answered yet, so whether the node
        // is running is genuinely not known here. The next tick knows.
        self.alerts
            .poll(&self.paths.config, self.running_document.as_ref(), None);
        self
    }

    /// Raise the KyA gate when this installation has not accepted one yet (#395).
    ///
    /// Separate from construction, taken once in `main.rs`: a constructor that
    /// consulted the filesystem would make every rendering test draw the overlay
    /// instead of the page it was written for.
    /// `main_asks_the_kya_before_it_draws_anything` pins that the line is still there.
    ///
    /// A no-op when the marker is present, which is the whole of "don't ask twice":
    /// one `exists()` against the same path the CLI writes.
    pub fn with_kya_gate(mut self) -> Self {
        if !self.paths.kya_marker().exists() {
            self.details = Some(kya_view(&self.paths));
            self.input_mode = InputMode::AcceptKya;
            self.status = "Read this before the node does anything.".to_string();
        }
        self
    }

    /// True while the KyA gate is up. Nothing but the gate's own keys should reach
    /// the application in this state.
    pub fn awaiting_kya(&self) -> bool {
        self.input_mode == InputMode::AcceptKya
    }

    /// Accept the KyA: record it, and let the interface start (issue #395).
    ///
    /// A marker that could not be written is **not** fatal, which is the rule
    /// `onboarding.py::_record` already follows: the operator is told, and the
    /// question is asked again next time. The alternative — refusing to start
    /// because a dotfile would not write — turns a read-only or full `storage/` into
    /// a node nobody can look at, at exactly the moment somebody needs to.
    pub fn accept_kya(&mut self) {
        let marker = self.paths.kya_marker();
        let recorded = fs::create_dir_all(&self.paths.storage)
            .and_then(|()| fs::OpenOptions::new().create(true).append(true).open(&marker))
            .map(|_| ());
        self.details = None;
        self.input_mode = InputMode::Normal;
        self.status = match recorded {
            Ok(()) => "KyA accepted • press r to refresh • q to quit".to_string(),
            Err(error) => format!(
                "KyA accepted, but {} could not be written ({error}); this will be asked again",
                marker.display()
            ),
        };
        self.raise_profile_gate();
    }

    /// Ask for a profile once, right after the KyA (see `docs/proposals/profile-deck.md`).
    ///
    /// Separate from construction and taken once in `main.rs`, for the same reason as
    /// `with_kya_gate`. When the KyA is still unanswered the picker waits: it is
    /// raised by `accept_kya`, so the order is always KyA first, profile second.
    pub fn with_profile_gate(mut self) -> Self {
        self.profile_gate = true;
        if !self.awaiting_kya() {
            self.raise_profile_gate();
        }
        self
    }

    /// Open the picker as the first-run step, if it was never answered.
    fn raise_profile_gate(&mut self) {
        if self.profile_gate && !self.paths.profile_marker().exists() {
            self.show_profile_picker(true);
        }
    }

    /// Record that the picker was answered. A marker that cannot be written is not
    /// fatal, as for the KyA: the picker is shown again at the next start.
    fn record_profile_picked(&mut self) -> bool {
        if !self.profile_first_run {
            return true;
        }
        self.profile_first_run = false;
        let marker = self.paths.profile_marker();
        let recorded = fs::create_dir_all(&self.paths.storage)
            .and_then(|()| fs::OpenOptions::new().create(true).append(true).open(&marker))
            .map(|_| ());
        match recorded {
            Ok(()) => true,
            Err(error) => {
                self.status = format!(
                    "{} could not be written ({error}); the profile picker will be shown again",
                    marker.display()
                );
                false
            }
        }
    }

    /// Leave the picker without choosing. On first run this is the SKIP button: it
    /// records the marker and changes nothing.
    pub fn skip_profile_picker(&mut self) {
        let first_run = self.profile_first_run;
        let recorded = self.record_profile_picked();
        let failure = self.status.clone();
        self.close_input();
        if first_run && !recorded {
            self.status = failure;
        } else if first_run {
            self.status = "Profile skipped • change it any time on the POLICIES page".to_string();
        }
    }

    /// Decline the KyA: stop, exactly as the CLI does (`accept_kya.sh` exits 1).
    ///
    /// There is no "declined but browsing" state: offering one would make the console
    /// the way around the question.
    pub fn decline_kya(&mut self) {
        self.details = None;
        self.quit();
    }

    pub fn page(&self) -> Page {
        self.tabs.page()
    }

    /// Tab: the next page **within the open group**, wrapping inside it.
    ///
    /// Within, not across: a Tab that crossed a boundary would re-highlight the top
    /// row while the operator was cycling the bottom one. `[`/`]` move between
    /// groups.
    pub fn next_page(&mut self) {
        self.tabs.cycle_tab(1);
    }

    pub fn previous_page(&mut self) {
        self.tabs.cycle_tab(-1);
    }

    /// `]` / `[`: the next or previous group, landing on its first page.
    pub fn next_group(&mut self) {
        self.tabs.cycle_group(1);
    }

    pub fn previous_group(&mut self) {
        self.tabs.cycle_group(-1);
    }

    /// `1`..`8`: jump straight to a group.
    ///
    /// One-based, matching the labels as counted on screen rather than as indexed in
    /// an array — nobody reading a row of five looks for a zeroth.
    pub fn select_group_by_number(&mut self, number: usize) {
        if let Some(group) = PageGroup::ALL.get(number.wrapping_sub(1)) {
            self.tabs.select_group(*group);
        }
    }

    /// →: enter the selected configuration branch (page-local, not page navigation —
    /// pages cycle with Tab/Shift+Tab). Ignored by every page that has no use for it.
    pub fn on_right(&mut self) {
        match self.page() {
            Page::Schedule => self.nudge_schedule(1),
            Page::Config => {
                self.config_tree_state.key_right();
            }
            // The cell is laid out in boxes, so ←/→ step between them.
            Page::Cell => {
                let next = (self.cell.organelle + 1) % Organelle::ALL.len();
                self.cell.go_to_organelle(next);
            }
            // Two panes side by side: → reads the page, ← goes back to the index.
            Page::Docs => self.docs_focus(crate::docs::Focus::Page),
            Page::Offer => self.offer_right(),
            _ => {}
        }
    }

    /// ←: leave the current configuration branch — collapse it if it is open,
    /// otherwise step up to its parent, which is what `key_left` does.
    pub fn on_left(&mut self) {
        match self.page() {
            Page::Schedule => self.nudge_schedule(-1),
            Page::Config => {
                self.config_tree_state.key_left();
            }
            Page::Cell => {
                let count = Organelle::ALL.len();
                let previous = (self.cell.organelle + count - 1) % count;
                self.cell.go_to_organelle(previous);
            }
            Page::Docs => self.docs_focus(crate::docs::Focus::Index),
            Page::Offer => self.offer_left(),
            Page::Ledger => {
                self.ledger_close();
            }
            _ => {}
        }
    }

    pub fn on_up(&mut self) {
        match self.page() {
            // Two edges, so up and down both mean "the other one". ←/→ are the ones
            // that move an hour, which is why the arrows are split this way rather
            // than up/down adjusting and ←/← selecting.
            Page::Schedule => self.toggle_schedule_edge(),
            Page::Instances => self.instances.previous(),
            Page::Tunnels => self.tunnels.previous(),
            Page::Dead => {
                self.dead.previous();
                self.load_dead_view(true);
            }
            Page::Packs => self.packs.previous(),
            Page::Services => {
                self.services.previous();
                self.load_selection_details();
            }
            Page::Peers => {
                self.peers.previous();
                self.load_selection_details();
            }
            Page::Clients => {
                self.clients.previous();
                self.load_selection_details();
            }
            Page::Chat => {
                self.conversations.previous();
                self.load_selection_details();
            }
            Page::Earnings => self.opinions.previous(),
            Page::Ledger => self.ledger_move(-1),
            Page::Receipts => self.receipts_move(-1),
            Page::Claims => self.claims_move(-1),
            Page::Pricing => self.prices.previous(),
            Page::Energy => self.move_energy_selection(-1),
            Page::Cell => {
                let count = self.cell.organelle().levers().len();
                if count > 0 {
                    self.cell.lever = (self.cell.lever + count - 1) % count;
                }
            }
            Page::Config => {
                self.config_tree_state.key_up();
            }
            Page::Docs => self.docs_up_down(-1),
            Page::Offer => self.offer_move(-1),
            _ => {}
        }
    }

    pub fn on_down(&mut self) {
        match self.page() {
            Page::Schedule => self.toggle_schedule_edge(),
            Page::Instances => self.instances.next(),
            Page::Tunnels => self.tunnels.next(),
            Page::Dead => {
                self.dead.next();
                self.load_dead_view(true);
            }
            Page::Packs => self.packs.next(),
            Page::Services => {
                self.services.next();
                self.load_selection_details();
            }
            Page::Peers => {
                self.peers.next();
                self.load_selection_details();
            }
            Page::Clients => {
                self.clients.next();
                self.load_selection_details();
            }
            Page::Chat => {
                self.conversations.next();
                self.load_selection_details();
            }
            Page::Earnings => self.opinions.next(),
            Page::Ledger => self.ledger_move(1),
            Page::Receipts => self.receipts_move(1),
            Page::Claims => self.claims_move(1),
            Page::Pricing => self.prices.next(),
            Page::Energy => self.move_energy_selection(1),
            Page::Cell => {
                let count = self.cell.organelle().levers().len();
                if count > 0 {
                    self.cell.lever = (self.cell.lever + 1) % count;
                }
            }
            Page::Config => {
                self.config_tree_state.key_down();
            }
            Page::Docs => self.docs_up_down(1),
            Page::Offer => self.offer_move(1),
            _ => {}
        }
    }

    /// Route a left click to whatever was drawn under it: a tab, a config tree node, or
    /// a table row. Geometry comes from the last frame (`tabs_area` / `list_area`), which
    /// is always the frame the user was looking at when they clicked.
    pub fn click_at(&mut self, column: u16, row: u16) {
        let position = Position::new(column, row);
        // Two rows, two hit tests. The page row is checked first: it is the narrower
        // target and sits below the bordered group row, so a click is only ever in
        // one of them.
        if self.page_tabs_area.contains(position) {
            if let Some(page) = page_at(column, self.page_tabs_area, self.tabs.group()) {
                self.tabs.select_page(page);
            }
            return;
        }
        if self.tabs_area.contains(position) {
            if let Some(group) = group_at(column, self.tabs_area) {
                self.tabs.select_group(group);
            }
            return;
        }
        // A precise "this id, right here" hotspot -- a detail card's own id line,
        // mostly -- takes priority over every page's own click handling below, the
        // same way the tab rows above do (issue: click-to-copy full IDs).
        if let Some((id, _)) = self
            .id_copy_areas
            .iter()
            .find(|(_, area)| area.contains(position))
            .cloned()
        {
            self.copy_to_clipboard(&id);
            return;
        }
        if self.page() == Page::Peers && self.peers_refresh_area.contains(position) {
            self.open_refresh_peers_confirm();
            return;
        }
        if self.page() == Page::Peers && self.peers_invite_area.contains(position) {
            self.open_invite();
            return;
        }
        // The same thing the `p` key does: open the profile deck.
        if self.page() == Page::Cell && self.profile_button_area.contains(position) {
            self.open_profile_picker();
            return;
        }
        // The config tree remembers where it drew each node, so it can resolve the
        // click itself — including collapsing a section that was already selected.
        if self.page() == Page::Config {
            self.config_tree_state.click_at(position);
            return;
        }
        if self.page() == Page::Cell {
            self.click_cell(position);
            return;
        }
        if self.page() == Page::Schedule {
            self.click_schedule(position);
            return;
        }
        if self.page() == Page::Energy {
            self.click_energy(position);
            return;
        }
        if self.page() == Page::Pricing {
            self.click_pricing(position);
            return;
        }
        if self.page() == Page::Docs {
            self.click_docs(position);
            return;
        }
        if self.page() == Page::Offer {
            self.click_offer(position);
            return;
        }
        // A service card's Get/Execute (issue #438).
        if let Some((action, _)) = self
            .chat_card_buttons
            .iter()
            .find(|(_, area)| area.contains(position))
            .cloned()
        {
            self.run_chat_card_action(action);
            return;
        }
        // A click landing in the table's own id column copies that row's id in
        // addition to selecting it, since that column is exactly where an
        // operator would click to read an id the table truncated.
        let in_id_column = self
            .id_column_x
            .map(|(start, end)| column >= start && column < end)
            .unwrap_or(false);
        if self.select_row_at(position) && in_id_column {
            if let Some(id) = self.selected_row_id() {
                self.copy_to_clipboard(&id);
            }
        }
    }

    /// Select the table row drawn at `position`, if there is one there. What a left
    /// click and a right click (`open_context_menu`) have in common.
    pub(crate) fn select_row_at(&mut self, position: Position) -> bool {
        let Some(visible) = visible_row_at(position, self.list_area) else {
            return false;
        };
        self.select_visible_row(visible);
        true
    }

    /// The id of whatever `select_visible_row` just selected, for the pages whose
    /// table has an id column worth click-to-copying.
    fn selected_row_id(&self) -> Option<String> {
        match self.page() {
            Page::Peers => self.peers.selected().map(|peer| peer.id.clone()),
            Page::Clients => self.clients.selected().map(|client| client.id.clone()),
            Page::Chat => self.conversations.selected().map(|entry| entry.them_id().to_string()),
            _ => None,
        }
    }

    /// Copy `text` to the operator's terminal clipboard via OSC 52, which reaches a
    /// real clipboard even over SSH/mosh and needs no platform clipboard crate --
    /// unlike a native one, it only requires the terminal itself to support it (most
    /// modern ones do). Written straight to stdout: harmless alongside ratatui's own
    /// buffered backend, since the escape sequence has no visible effect of its own.
    pub fn copy_to_clipboard(&mut self, text: &str) {
        let encoded = base64::engine::general_purpose::STANDARD.encode(text.as_bytes());
        let _ = write!(io::stdout(), "\x1b]52;c;{encoded}\x07");
        let _ = io::stdout().flush();
        self.status = format!("Copied {} to clipboard", shorten(text, 32));
    }

    /// Route a click on the PRICING page: a bar, or a row of the table beside it.
    ///
    /// The bars are the page's main feature and were not clickable at all -- an
    /// operator could see which price was out of line with the rest and then had to
    /// go and find its row in the table to change it. Geometry comes from the rects
    /// `draw_price_bars` recorded last frame, so a bar is hit where it was actually
    /// drawn rather than where an arithmetic reconstruction thinks it was.
    fn click_pricing(&mut self, position: Position) {
        if let Some((ledger, _)) = self.payment_rate_areas.iter().find(|(_, area)| area.contains(position)).cloned() {
            self.open_payment_rate_editor(&ledger);
            return;
        }
        if let Some((id, _)) = self
            .price_bar_areas
            .iter()
            .find(|(_, area)| area.contains(position))
            .cloned()
        {
            if let Some(index) = self
                .prices
                .items
                .iter()
                .position(|entry| entry.id == id)
            {
                self.prices.select_visible_index(index);
            }
            return;
        }
        if let Some(visible) = visible_row_at(position, self.list_area) {
            self.select_visible_row(visible);
        }
    }

    /// Route a click on the SCHEDULE page: an edge label selects that window and
    /// edge, an `x` removes its window, `+ add window` appends one, and the enabled /
    /// on-close lines toggle exactly as their keys do. Geometry comes from the areas
    /// `draw_schedule` recorded last frame.
    fn click_schedule(&mut self, position: Position) {
        // The bar first: it is the page's picture of the day, and dragging an edge
        // along it is the one gesture that matches what the operator is looking at.
        // A press grabs the nearest edge and moves it at once, so a plain click is a
        // one-step drag and nothing has to be held to get an effect.
        if self.grab_schedule_edge(position) {
            return;
        }
        if let Some((index, edge, _)) = self
            .schedule_edge_areas
            .iter()
            .find(|(_, _, area)| area.contains(position))
            .copied()
        {
            self.schedule_selected = index;
            self.schedule_edge = edge;
            self.status = format!("Moving when window {} {}", index + 1, edge.label());
            return;
        }
        if let Some((index, _)) = self
            .schedule_remove_areas
            .iter()
            .find(|(_, area)| area.contains(position))
            .copied()
        {
            self.schedule_selected = index;
            self.remove_schedule_window();
            return;
        }
        if self.schedule_add_area.contains(position) {
            self.add_schedule_window();
            return;
        }
        if self.schedule_enabled_area.contains(position) {
            self.toggle_schedule_enabled();
            return;
        }
        if self.schedule_on_close_area.contains(position) {
            self.toggle_schedule_on_close();
        }
    }

    /// A press on the day bar: take hold of the nearest window edge and move it to
    /// where the pointer is. Returns whether the press landed on the bar at all.
    ///
    /// Grabs the *nearest* edge rather than requiring the pointer to be on one. At
    /// this resolution a cell can be a whole hour, so an edge has no column of its
    /// own to aim at -- demanding a hit on one would make the gesture a lottery.
    fn grab_schedule_edge(&mut self, position: Position) -> bool {
        let Some(bar) = self.schedule_bar else {
            return false;
        };
        if !bar.contains(position.x, position.y) {
            return false;
        }
        let Some(minute) = bar.minute_at(position.x) else {
            return false;
        };
        let schedule = self.schedule();
        let Some((index, edge)) = schedule::nearest_edge(&schedule.windows, minute) else {
            self.status = "No window yet — press `a` to add one".to_string();
            return true;
        };
        self.schedule_selected = index;
        self.schedule_edge = edge;
        self.schedule_drag = Some((index, edge));
        self.set_schedule_edge(index, edge, minute);
        true
    }

    /// Continue a drag: move the edge already held to wherever the pointer now is.
    ///
    /// Keeps hold of the edge it grabbed rather than re-picking the nearest one on
    /// every motion event. Re-picking would hand the drag over to the *other* edge
    /// the moment the pointer crossed the middle of the window -- the edge would
    /// appear to stick, and the one being dragged would jump.
    pub fn drag_schedule(&mut self, column: u16, row: u16) {
        if self.page() != Page::Schedule {
            return;
        }
        let Some((index, edge)) = self.schedule_drag else {
            return;
        };
        let Some(bar) = self.schedule_bar else {
            return;
        };
        // Only the column matters: a drag that strays off the bar's row is still a
        // drag, and dropping it there would make the gesture need a steady hand.
        let Some(minute) = bar.minute_at(column.clamp(bar.x, bar.x + bar.width - 1)) else {
            return;
        };
        let _ = row;
        self.set_schedule_edge(index, edge, minute);
    }

    /// Let go of whatever edge the mouse was dragging.
    pub fn release_schedule_drag(&mut self) {
        self.schedule_drag = None;
    }

    /// Put one window's edge at `minute` in the draft.
    ///
    /// The draft, never the file: a drag crosses a lot of values on its way to the
    /// one the operator means, and each of them would otherwise be a config write and
    /// a node restart. `Enter` applies, exactly as it does for the arrow keys.
    fn set_schedule_edge(&mut self, index: usize, edge: schedule::Edge, minute: u16) {
        let mut schedule = self.schedule();
        let Some(window) = schedule.windows.get_mut(index) else {
            return;
        };
        match edge {
            schedule::Edge::Start => window.start = minute,
            schedule::Edge::End => window.end = minute,
        }
        self.schedule_draft = Some(schedule);
        self.status = self.schedule_draft_status();
    }

    /// Select the row `visible` places below the top of the visible table, on whichever
    /// page owns a table. Mirrors `on_up`/`on_down`, detail reload included.
    fn select_visible_row(&mut self, visible: usize) {
        match self.page() {
            Page::Instances => self.instances.select_visible(visible),
            Page::Tunnels => self.tunnels.select_visible(visible),
            Page::Dead => {
                self.dead.select_visible(visible);
                self.load_dead_view(true);
            }
            Page::Packs => self.packs.select_visible(visible),
            Page::Services => {
                self.services.select_visible(visible);
                self.load_selection_details();
            }
            Page::Peers => {
                self.peers.select_visible(visible);
                self.load_selection_details();
            }
            Page::Clients => {
                self.clients.select_visible(visible);
                self.load_selection_details();
            }
            Page::Chat => {
                self.conversations.select_visible(visible);
                self.load_selection_details();
            }
            Page::Earnings => self.opinions.select_visible(visible),
            Page::Pricing => self.prices.select_visible(visible),
            _ => {}
        }
    }

    /// Reload the payment and reputation history behind the selected peer and client.
    ///
    /// Called when the selection moves and after each data refresh, never from the
    /// draw path: a frame is redrawn on every keystroke.
    pub fn load_selection_details(&mut self) {
        let database = self.paths.database.clone();
        self.peer_detail = self
            .peers
            .selected()
            .map(|peer| peer.id.clone())
            .and_then(|peer_id| get_peer_detail(&database, &peer_id).ok());
        self.client_detail = self
            .clients
            .selected()
            .map(|client| client.id.clone())
            .and_then(|client_id| get_client_detail(&database, &client_id).ok());
        self.service_detail = self
            .services
            .selected()
            .map(|service| service.id.clone())
            .and_then(|service_id| get_service_detail(&database, &service_id).ok());
        self.conversation_messages = self
            .conversations
            .selected()
            .map(|entry| {
                get_conversation_messages(&database, &entry.client_id, entry.number, entry.opened_by_us)
                    .unwrap_or_default()
            })
            .unwrap_or_default();
    }

    /// Expand or collapse the selected configuration section (Enter/Space on the
    /// All page). A no-op on a scalar leaf, which has nothing to expand.
    pub fn toggle_selected_config_node(&mut self) {
        self.config_tree_state.toggle_selected();
    }

    /// Toggle the Instances page between the flat table and the dependency
    /// tree (grouped by father_id).
    pub fn toggle_instances_grouped(&mut self) {
        if self.page() == Page::Instances {
            self.instances_grouped = !self.instances_grouped;
            self.status = if self.instances_grouped {
                "Instances: dependency tree (g toggles)".to_string()
            } else {
                "Instances: flat list (g toggles)".to_string()
            };
        }
    }

    pub fn quit(&mut self) {
        self.running = false;
    }

    pub fn close_input(&mut self) {
        self.input_mode = InputMode::Normal;
        self.deck_confirm = None;
        self.deck_confirm_zones = None;
        self.input.clear();
        self.input_title.clear();
        self.edit_config_path = None;
        self.edit_config_secret = false;
        self.edit_kind = EditKind::Text;
        self.pending_action = None;
        self.credit_client_id = None;
        self.lever_keys.clear();
        self.lever_key_index = 0;
        self.assets_index = 0;
        self.asset_form = AssetForm::default();
        self.chat_wizard_peer_filter.clear();
        self.chat_wizard_peer_index = 0;
        self.chat_wizard_peer_id = None;
        self.chat_compose = None;
        self.chat_attachment = None;
        self.chat_service_index = 0;
    }

    /// True while a background `nodo` command is still running.
    pub fn command_running(&self) -> bool {
        self.command_task.is_some()
    }

    pub fn open_config_filter(&mut self) {
        self.input_mode = InputMode::FilterConfig;
        self.input = self.config_filter.clone();
        self.input_title = "Filter configuration paths".to_string();
        self.edit_kind = EditKind::Text;
    }

    pub fn open_log_filter(&mut self) {
        self.input_mode = InputMode::FilterLogs;
        self.input = self.log_filter.clone();
        self.input_title = "Filter node log lines".to_string();
        self.edit_kind = EditKind::Text;
    }

    pub fn clear_log_filter(&mut self) {
        self.log_filter.clear();
        self.reload_node_logs();
        self.status = "Log filter cleared".to_string();
    }

    /// Read the node log again, keeping only the lines the log filter accepts.
    pub fn reload_node_logs(&mut self) {
        self.node_logs =
            read_last_matching(&self.paths.log, 250, &self.log_filter).unwrap_or_default();
    }

    pub fn clear_config_filter(&mut self) {
        self.config_filter.clear();
        self.apply_config_filter();
        self.status = "Configuration filter cleared".to_string();
    }

    /// Resolve the config tree's current selection to the editable scalar it
    /// points at. Returns `None` when nothing is selected or the selection is a
    /// section (mapping/sequence) node, which has no single value to edit.
    pub fn selected_config_entry(&self) -> Option<ConfigEntry> {
        let selected = self.config_tree_state.selected();
        if selected.is_empty() {
            return None;
        }
        self.config_all
            .iter()
            .find(|entry| entry_tokens(entry).as_slice() == selected)
            .cloned()
    }

    /// The config path the tree selection points at, section or leaf alike.
    ///
    /// A section has no [`ConfigEntry`] of its own, so the segments come from the
    /// first leaf underneath it, truncated to the selection's depth: the path is read
    /// back out of the data rather than parsed out of the tree's `[1]`-style tokens,
    /// which a mapping key could otherwise imitate.
    fn selected_config_path(&self) -> Option<Vec<ConfigPathSegment>> {
        let selected = self.config_tree_state.selected();
        if selected.is_empty() {
            return None;
        }
        self.config_all.iter().find_map(|entry| {
            let tokens = entry_tokens(entry);
            (tokens.len() >= selected.len() && tokens[..selected.len()] == selected[..])
                .then(|| entry.path_segments[..selected.len()].to_vec())
        })
    }

    /// Whether `path` names a list.
    ///
    /// An empty list is a leaf that says so (`flatten_yaml` stops there), a populated
    /// one has no entry of its own and is recognised by its children being indexed.
    fn is_list_at(&self, path: &[ConfigPathSegment]) -> bool {
        self.config_all.iter().any(|entry| {
            if entry.path_segments == path {
                return entry.value_type == "list";
            }
            entry.path_segments.len() > path.len()
                && entry.path_segments[..path.len()] == *path
                && matches!(entry.path_segments[path.len()], ConfigPathSegment::Index(_))
        })
    }

    /// The list the selection can append to: itself when it is one, or its parent
    /// when the selection is an element of one -- so `a` works both on the list and
    /// with an element highlighted, which is where the cursor already is after
    /// adding one.
    fn selected_list_path(&self) -> Option<Vec<ConfigPathSegment>> {
        let path = self.selected_config_path()?;
        if self.is_list_at(&path) {
            return Some(path);
        }
        match path.last() {
            Some(ConfigPathSegment::Index(_)) => Some(path[..path.len() - 1].to_vec()),
            _ => None,
        }
    }

    /// The list element the selection points at: any path ending in an index, a
    /// scalar element and a whole object in a list alike.
    ///
    /// A leaf *inside* such an object (`network.FREE_PORTS_RANGE[0].START`) is not
    /// one: removing the element a key belongs to is not what selecting that key
    /// asks for, so the operator is told to select the element itself.
    fn selected_list_item(&self) -> Option<Vec<ConfigPathSegment>> {
        let path = self.selected_config_path()?;
        matches!(path.last(), Some(ConfigPathSegment::Index(_))).then_some(path)
    }

    /// Start appending an element to the list the selection points at.
    pub fn open_config_list_add(&mut self) {
        if self.page() != Page::Config {
            return;
        }
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }
        let Some(path) = self.selected_list_path() else {
            self.status = "Select a list, or one of its elements, to add to".to_string();
            return;
        };
        self.input_mode = InputMode::AddConfigItem;
        self.input_title = format!("Add to {}", config_path_display(&path));
        self.input.clear();
        self.edit_config_path = Some(path);
        self.edit_config_secret = false;
        self.edit_kind = EditKind::Text;
    }

    /// Append what was typed to the list, as one more element.
    ///
    /// The value is parsed as YAML exactly as an ordinary edit is, so a number stays
    /// a number and an object stays an object; a glob has to be quoted (`"*.foo"`),
    /// because a bare leading `*` is a YAML alias and not a string.
    fn save_config_list_add(&mut self) {
        let Some(path) = self.edit_config_path.clone() else {
            self.status = "No list selected".to_string();
            self.close_input();
            return;
        };
        if self.input.trim().is_empty() {
            self.status = "Nothing to add: type a value".to_string();
            return;
        }
        if let Err(error) = serde_yaml::from_str::<Value>(&self.input) {
            self.status = format!("Invalid YAML value: {error}");
            return;
        }

        let value = self.input.clone();
        self.close_input();
        self.start_config_write(ConfigWrite {
            label: format!("Add to {}", config_path_display(&path)),
            expression: format!("{} += [env(NODO_TUI_V0)]", yq_path_expression(&path)),
            values: vec![("NODO_TUI_V0".to_string(), value)],
            follow_up: ConfigFollowUp::OpenBranch(path_tokens(&path)),
        });
    }

    /// Confirm removing the list element the selection points at.
    pub fn open_delete_config_item_confirm(&mut self) {
        if self.page() != Page::Config {
            return;
        }
        let Some(path) = self.selected_list_item() else {
            self.status = "Select a list element ([0], [1], ...) to remove".to_string();
            return;
        };
        let label = config_path_display(&path);
        self.input_mode = InputMode::Confirm;
        self.input_title = format!("Remove {label}? (y/N)");
        self.pending_action = Some(PendingAction::DeleteConfigItem { path, label });
    }

    /// Whether `path` (a dotted config path) or a key under it holds a value that
    /// config.pending.yaml changes from config.yaml. What every page uses to mark a
    /// setting the operator has changed and the running node does not have yet.
    pub fn path_is_staged(&self, path: &str) -> bool {
        self.config_all.iter().any(|entry| {
            entry.running.is_some()
                && entry.path.strip_prefix(path).is_some_and(|rest| {
                    rest.is_empty() || rest.starts_with('.') || rest.starts_with('[')
                })
        })
    }

    /// Whether any key a lever writes is staged.
    pub fn lever_is_staged(&self, lever: &crate::cell::Lever) -> bool {
        lever.paths().iter().any(|path| self.path_is_staged(path))
    }

    /// Put the selected staged value back to what config.yaml (the running node) holds.
    ///
    /// Only a value marked as staged has anything to go back to. The change is made in
    /// config.pending.yaml, like every edit while a staged file exists.
    pub fn reset_selected_config_entry(&mut self) {
        if self.page() != Page::Config {
            return;
        }
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }
        let Some(entry) = self.selected_config_entry() else {
            self.status = "Select a value to reset".to_string();
            return;
        };
        if entry.running.is_none() {
            self.status = format!("{} is not staged: nothing to reset", entry.path);
            return;
        }
        let label = format!("Reset {}", entry.path);
        let running = self
            .running_document
            .as_ref()
            .and_then(|document| value_at(document, &entry.path_segments));
        match running {
            Some(value) => {
                let writes = [(entry.path.clone(), yaml_edit_value(value))];
                self.write_config_values(label, &writes, ConfigFollowUp::None);
            }
            // The running config has no such key: resetting means removing it.
            None => self.start_config_write(ConfigWrite {
                label,
                expression: format!("del({})", yq_path_expression(&entry.path_segments)),
                values: Vec::new(),
                follow_up: ConfigFollowUp::None,
            }),
        }
    }

    /// Drop every staged value: delete config.pending.yaml, so the node keeps config.yaml.
    pub fn reset_all_staged_config(&mut self) {
        if self.page() != Page::Config {
            return;
        }
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }
        if pending_change_count(&self.config_all) == 0 && !self.config_write_is_staged() {
            self.status = "Nothing is staged".to_string();
            return;
        }
        match fs::remove_file(pending_config_path(&self.paths.config)) {
            Ok(()) => {
                self.reload_after_config_write();
                self.status = "All staged values reset to config.yaml".to_string();
                self.app_logs
                    .push("Staged configuration discarded".to_string());
            }
            Err(error) => {
                self.status = format!("Could not remove {PENDING_CONFIG_FILE}: {error}");
            }
        }
    }

    /// Remove one element from a list in config.yaml.
    fn delete_config_list_item(&mut self, path: &[ConfigPathSegment], label: &str) {
        self.start_config_write(ConfigWrite {
            label: format!("Remove {label}"),
            expression: format!("del({})", yq_path_expression(path)),
            values: Vec::new(),
            // Every index after the removed one shifts down, so the selection moves
            // to the list rather than staying on a position that now holds a
            // different element than the one that was on screen.
            follow_up: ConfigFollowUp::SelectNode(
                path_tokens(&path[..path.len().saturating_sub(1)]),
            ),
        });
    }

    pub fn open_config_editor(&mut self) {
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }
        let Some(entry) = self.selected_config_entry() else {
            self.status =
                "Select a value to edit (press Enter to expand a section)".to_string();
            return;
        };
        self.input_mode = InputMode::EditConfig;
        self.input_title = format!("Edit {} ({})", entry.path, entry.value_type);
        self.input = if entry.secret {
            String::new()
        } else {
            entry.edit_value.clone()
        };
        self.edit_config_path = Some(entry.path_segments);
        self.edit_config_secret = entry.secret;
        self.edit_kind = if entry.secret {
            // A secret is always retyped from scratch as plain text (see the blank
            // `self.input` above); a checkbox/stepper/picker would have nothing to
            // show without briefly displaying the value it exists to hide.
            EditKind::Text
        } else if entry.path == "ui.DISPLAY_UNIT" {
            // Which units exist depends on what is configured, so this cannot be one
            // of `known_enum_values`'s fixed lists -- it is computed instead.
            EditKind::Enum(display_unit_options(self.config_document.as_ref()))
        } else {
            infer_edit_kind(&entry.path, &entry.value_type)
        };
    }

    /// Apply Up/Down (and, for a checkbox, Space/←/→) inside the `EditConfig`
    /// popup: toggles a bool, steps a number by 1, or cycles an enum by one
    /// position. A no-op for freeform text, where arrow keys do nothing special.
    pub fn adjust_edit_value(&mut self, delta: i32) {
        match self.edit_kind.clone() {
            EditKind::Bool => {
                let current = self.input.trim() == "true";
                self.input = (!current).to_string();
            }
            EditKind::Number => {
                let trimmed = self.input.trim();
                let Ok(current) = trimmed.parse::<f64>() else {
                    return;
                };
                let next = current + delta as f64;
                self.input = if trimmed.contains('.') {
                    format!("{next}")
                } else {
                    format!("{}", next.round() as i64)
                };
            }
            EditKind::Enum(options) => {
                if options.is_empty() {
                    return;
                }
                let current_index = options
                    .iter()
                    .position(|option| option == self.input.trim())
                    .unwrap_or(0) as i32;
                let len = options.len() as i32;
                // Minus, where the number branch above adds: `delta` is the screen
                // direction the arrow points (+1 for Up, see the handler), and the
                // options are drawn as a vertical list in declaration order, so Up
                // has to reach the option *above* -- the one at a lower index. The
                // sign that makes Up increment a number is the opposite of the one
                // that walks a list upwards.
                let next_index = (current_index - delta).rem_euclid(len) as usize;
                self.input = options[next_index].clone();
            }
            EditKind::Text => {}
        }
    }

    /// Live side effect of a keystroke inside a text-entry popup: only
    /// `FilterConfig` reacts as-you-type (search results narrow immediately
    /// instead of waiting for Enter); `EditConfig`/`Connect` are unaffected.
    pub fn on_input_changed(&mut self) {
        match self.input_mode {
            InputMode::FilterConfig => {
                self.config_filter = self.input.clone();
                self.apply_config_filter();
            }
            InputMode::FilterLogs => {
                self.log_filter = self.input.clone();
                self.reload_node_logs();
            }
            _ => {}
        }
    }

    /// Apply the `/` filter to the tree. Unlike the old flat table, a filter does
    /// not hide non-matching rows: it opens the ancestors of every match so the
    /// matching leaves become visible in place (their siblings stay for context),
    /// selects the first match, and lets [`draw_config`] highlight the matches.
    /// An empty needle leaves the tree's expansion/selection untouched, so
    /// clearing the filter keeps whatever the operator had open.
    pub fn apply_config_filter(&mut self) {
        let needle = self.config_filter.to_lowercase();
        if needle.is_empty() {
            return;
        }
        // Collect the opens/selection first so the immutable borrow of
        // `config_all` is released before mutating `config_tree_state`.
        let mut ancestors: Vec<Vec<String>> = Vec::new();
        let mut first_match: Option<Vec<String>> = None;
        for entry in &self.config_all {
            let matches = entry.path.to_lowercase().contains(&needle)
                || (!entry.secret && entry.value.to_lowercase().contains(&needle));
            if !matches {
                continue;
            }
            let tokens = entry_tokens(entry);
            for depth in 1..tokens.len() {
                ancestors.push(tokens[..depth].to_vec());
            }
            if first_match.is_none() {
                first_match = Some(tokens);
            }
        }
        for identifier in ancestors {
            self.config_tree_state.open(identifier);
        }
        if let Some(identifier) = first_match {
            self.config_tree_state.select(identifier);
        }
    }

    /// How many scalar values match the current filter (all of them when empty).
    fn config_match_count(&self) -> usize {
        let needle = self.config_filter.to_lowercase();
        if needle.is_empty() {
            return self.config_all.len();
        }
        self.config_all
            .iter()
            .filter(|entry| {
                entry.path.to_lowercase().contains(&needle)
                    || (!entry.secret && entry.value.to_lowercase().contains(&needle))
            })
            .count()
    }

    pub async fn submit_input(&mut self) {
        match self.input_mode {
            InputMode::Connect => self.connect(),
            InputMode::CreditClient => self.submit_credit_client(),
            InputMode::EditConfig => self.save_config_edit(),
            InputMode::AddConfigItem => self.save_config_list_add(),
            InputMode::FilterConfig => {
                self.config_filter = self.input.trim().to_string();
                self.apply_config_filter();
                let count = self.config_match_count();
                self.close_input();
                self.status = format!("Configuration filter: {count} matching values");
            }
            InputMode::FilterLogs => {
                self.log_filter = self.input.trim().to_string();
                self.reload_node_logs();
                let count = self.node_logs.len();
                self.close_input();
                self.status = format!("Log filter: {count} matching lines");
            }
            InputMode::PickProfile => self.submit_profile_selection(),
            InputMode::PickLeverKey => self.submit_lever_key_selection(),
            InputMode::AddCustomUnit => self.save_custom_unit(),
            InputMode::AddAsset => self.save_new_asset(),
            InputMode::ExecuteEnvs => self.submit_env_form(),
            InputMode::PickChatPeer => self.submit_chat_peer_pick(),
            InputMode::NewChatTopic => self.submit_new_chat_topic(),
            InputMode::ComposeChatMessage => self.submit_chat_compose(),
            InputMode::GetService => self.submit_get_service(),
            InputMode::NewTunnel => self.submit_new_tunnel(),
            InputMode::NewPack => self.submit_new_pack(),
            InputMode::NewClaim => self.submit_accept_claim(),
            InputMode::PickChatService => self.submit_chat_service_pick(),
            InputMode::SearchDocs => self.submit_docs_search(),
            // The writes confirmation answers y/n, never Enter: Enter on a
            // twelve-key diff would apply it on a keystroke meant to scroll. The KyA
            // gate answers y/n for the same reason and one stronger: Enter is the
            // key somebody presses to get past a screen, and getting past this one
            // without reading it is precisely what it exists to prevent (#395).
            InputMode::Normal
            | InputMode::AcceptKya
            | InputMode::Confirm
            | InputMode::ConfirmWrites
            | InputMode::EditAssets
            | InputMode::Details
            | InputMode::ContextMenu => {}
        }
    }

    fn save_config_edit(&mut self) {
        let Some(path) = self.edit_config_path.clone() else {
            self.status = "No configuration path selected".to_string();
            self.close_input();
            return;
        };
        if self.edit_config_secret && self.input.is_empty() {
            self.status = "Secret unchanged; type \"\" explicitly to clear it".to_string();
            self.close_input();
            return;
        }
        let label_path = config_path_display(&path);
        if label_path == "ui.DISPLAY_UNIT" && self.input.trim() == CUSTOM_UNIT_OPTION {
            self.open_custom_unit_prompt();
            return;
        }
        if let Err(error) = serde_yaml::from_str::<Value>(&self.input) {
            self.status = format!("Invalid YAML value: {error}");
            return;
        }
        if is_mnemonic_path(&label_path) {
            if let Err(message) = check_mnemonic_shape(&self.input) {
                self.status = message;
                return;
            }
        }

        if label_path.ends_with("MU_PER_NANOERG") || label_path.ends_with("MU_PER_SATOSHI") {
            let value = self.input.trim().parse::<f64>().unwrap_or(f64::NAN);
            let scale = if label_path.ends_with("MU_PER_NANOERG") { 1e9 } else { 1e8 };
            if !value.is_finite() || value <= 0.0 || !(value * scale).is_finite() || (value * scale).fract() != 0.0 {
                self.status = "Rate must be positive and give a whole number of MU per coin".into();
                return;
            }
        }
        let value = self.input.clone();
        let label = format!("Set {}", config_path_display(&path));
        self.close_input();
        self.write_config_value(label, &path, &value, ConfigFollowUp::None);
    }

    /// Reached by picking [`CUSTOM_UNIT_OPTION`] off the `ui.DISPLAY_UNIT` picker:
    /// name the unit and give it a rate, since neither means anything alone.
    fn open_custom_unit_prompt(&mut self) {
        self.input_mode = InputMode::AddCustomUnit;
        self.input.clear();
        self.input_title = "New display unit: name and MU per unit".to_string();
        self.edit_config_secret = false;
        self.edit_kind = EditKind::Text;
        self.status = "e.g. \"usd 500000000\" -- work the rate out against your own market, \
                        as for a ledger (see docs/PRICING.md)"
            .to_string();
    }

    /// Declare a new `ui.DISPLAY_UNIT` and its `ui.UNITS.<name>.MU_PER_UNIT` rate
    /// together, in the one transaction: a name with no rate is exactly the state
    /// `src/utils/monetary.py::display_unit` refuses to start against, so the two are
    /// never written apart.
    fn save_custom_unit(&mut self) {
        let existing = display_unit_options(self.config_document.as_ref());
        match parse_custom_unit(&self.input, &existing) {
            Ok((name, rate)) => {
                self.close_input();
                self.write_config_values(
                    format!("Set ui.DISPLAY_UNIT to {name}"),
                    &[
                        (format!("ui.UNITS.{name}.MU_PER_UNIT"), rate),
                        ("ui.DISPLAY_UNIT".to_string(), name),
                    ],
                    ConfigFollowUp::None,
                );
            }
            Err(message) => self.status = message,
        }
    }

    /// Write one value into config.yaml through `yq`, keeping a timestamped backup.
    ///
    /// Shared by the configuration editor, the pricing bars and the cell levers so a
    /// price is written exactly the way any other setting is -- same quoting, same
    /// backup, same restart, same failure reporting -- rather than through a second,
    /// subtly different path.
    fn write_config_value(
        &mut self,
        label: String,
        path: &[ConfigPathSegment],
        value: &str,
        follow_up: ConfigFollowUp,
    ) {
        self.start_config_write(ConfigWrite {
            label,
            expression: format!("{} = env(NODO_TUI_V0)", yq_path_expression(path)),
            values: vec![("NODO_TUI_V0".to_string(), value.to_string())],
            follow_up,
        });
    }

    /// Write several keys as one change: one backup, one `yq` run, one restart.
    ///
    /// What a lever or a profile needs. Applying its keys one at a time would leave
    /// the node briefly running a combination nobody chose, restart it once per key,
    /// and -- on a failure halfway through -- leave a posture half applied, which is
    /// the state this page exists to keep an operator out of.
    fn write_config_values(
        &mut self,
        label: String,
        writes: &[(String, String)],
        follow_up: ConfigFollowUp,
    ) {
        if writes.is_empty() {
            self.status = format!("{label}: nothing to change");
            return;
        }
        let (expression, values) = chained_write(writes);
        self.start_config_write(ConfigWrite {
            label,
            expression,
            values,
            follow_up,
        });
    }

    /// Begin a configuration change: back up, write, restart, and put the old file
    /// back if the node does not come back up.
    ///
    /// Runs in the background so the interface stays alive across a restart, which
    /// takes seconds. Only one at a time: two overlapping transactions would each
    /// hold a backup of a file the other had already changed, and a revert would
    /// then restore a state neither operator asked for.
    fn start_config_write(&mut self, write: ConfigWrite) {
        if self.config_task.is_some() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }
        if self.command_running() {
            self.status = "Busy: a command is already running".to_string();
            return;
        }
        self.status = format!("{} • applying…", write.label);
        self.config_follow_up = write.follow_up.clone();
        // Said once, here, on the way in: this is the single funnel every config
        // write in the interface passes through, so one line covers the ENERGY
        // page's kWh price, a cell profile, a price nudge and a raw All row
        // alike. It was previously learned by watching a value be written and then
        // silently put back.
        if let Some(hint) = self.config_write_stage_hint() {
            self.app_logs.push(hint.to_string());
        }
        self.config_task = Some(tokio::spawn(apply_config_change(
            self.paths.yq.clone(),
            self.paths.config.clone(),
            self.paths.cache.clone(),
            write,
        )));
    }

    /// True while a configuration change is being applied, so nothing else edits
    /// config.yaml underneath it.
    pub fn config_write_running(&self) -> bool {
        self.config_task.is_some()
    }

    /// Whether a configuration change made right now is staged rather than applied.
    ///
    /// **This is not about the file.** `config.yaml` is `chmod 0660` at install time
    /// (`install.sh`) and `chown`ed to the installing user, so the operator who
    /// installed the node can write every key in it. What cannot be done without
    /// root is the **restart** that would make a serving node read the change:
    /// `nodo daemon restart` is `systemctl`, and `daemon_command` in
    /// `src/commands/daemon.py` refuses under a non-zero euid. A restart also stops
    /// every instance the node runs, so it is not something to do for each edit.
    ///
    /// So an unprivileged edit to a **serving** node goes to `config.pending.yaml`.
    /// The running node keeps its config.yaml, and the next start swaps the staged
    /// file in. The same edit on a stopped node, or from root, is written to
    /// config.yaml as before; once a staged file exists, every edit goes into it.
    ///
    /// Read off `node_info.service_status`, which `nodo info` already reports and
    /// this interface already polls, rather than opening a socket per keystroke. It
    /// can be up to one wallet-refresh stale; that is acceptable for a *warning*,
    /// and the transaction itself still asks the live question
    /// (`serving_on(port_before)`) before deciding.
    pub fn config_write_is_staged(&self) -> bool {
        pending_config_path(&self.paths.config).is_file()
            || (!is_root() && self.node_info.service_status == "running")
    }

    /// The one-line note shown beside a config editor whose change will be staged,
    /// or `None` when the change lands in config.yaml.
    pub fn config_write_stage_hint(&self) -> Option<&'static str> {
        self.config_write_is_staged().then_some(
            "This change is staged in config.pending.yaml, not config.yaml. It applies \
             when nodo restarts, and a restart stops its instances.",
        )
    }

    /// Collect a finished configuration transaction and tell the operator what
    /// state their node is in -- which, either way, is a state that matches the file
    /// on disk.
    async fn poll_config_task(&mut self) {
        if !self
            .config_task
            .as_ref()
            .map(|task| task.is_finished())
            .unwrap_or(false)
        {
            return;
        }
        let task = self.config_task.take().unwrap();
        let follow_up = std::mem::replace(&mut self.config_follow_up, ConfigFollowUp::None);
        let transaction = match task.await {
            Ok(transaction) => transaction,
            Err(error) => {
                self.status = format!("Configuration task failed: {error}");
                return;
            }
        };

        self.paths = Paths::discover();
        self.reload_after_config_write();
        self.forget_node_info_from_before(&transaction.result);

        match transaction.result {
            Ok(applied) => {
                match follow_up {
                    ConfigFollowUp::None => {}
                    ConfigFollowUp::OpenBranch(tokens) => {
                        self.config_tree_state.open(tokens);
                    }
                    ConfigFollowUp::SelectNode(tokens) => {
                        self.config_tree_state.select(tokens);
                    }
                }
                let note = match applied {
                    Applied::Restarted => "applied • nodo restarted".to_string(),
                    Applied::NotRunning => {
                        "applied • nodo is not serving, so it loads on next start".to_string()
                    }
                    Applied::Staged => "staged in config.pending.yaml • restart nodo to apply \
                         (its instances stop)"
                        .to_string(),
                };
                self.status = format!("{} • {note}", transaction.label);
                self.app_logs
                    .push(format!("{} — {note}", transaction.label));
            }
            Err(error) => {
                self.status = error.clone();
                self.app_logs.push(format!("ERROR: {error}"));
            }
        }
        self.refresh_local(true);
    }

    /// Whether the node serves, as the operator alerts must read it.
    ///
    /// `None` while a configuration transaction is in flight. That transaction
    /// restarts the node, so the gateway port is closed for a time on purpose, and
    /// "nothing is listening" is not a fact to report in that window.
    pub(crate) fn serving_for_alerts(&self) -> Option<bool> {
        if self.config_task.is_some() {
            return None;
        }
        match self.node_info.service_status.as_str() {
            "running" => Some(true),
            "not running" => Some(false),
            _ => None,
        }
    }

    /// Make `node_info` agree with the node that a configuration transaction left.
    ///
    /// `nodo info` runs on its own 60 s timer. A run that fell in the restart
    /// probed a closed port and reported "not running". Without this, that stale
    /// answer stays until the next run. The alerts then read the new port with no
    /// notice beside it, and show "nothing is listening" for up to a minute on a
    /// node that serves.
    ///
    /// A run still in flight is dropped for the same reason: it can have probed
    /// the port before the node opened it. Then the next tick starts a new run.
    fn forget_node_info_from_before(&mut self, result: &Result<Applied, String>) {
        if let Some(task) = self.wallet_task.take() {
            task.abort();
        }
        let now = Instant::now();
        self.last_wallet_refresh = now.checked_sub(WALLET_REFRESH_INTERVAL).unwrap_or(now);
        // `wait_until_serving` proved the new port answers before it returned
        // `Restarted`. The other results leave the state unknown until `nodo info`
        // answers again.
        if matches!(result, Ok(Applied::Restarted)) {
            self.node_info.service_status = "running".to_string();
        }
    }

    // --- Cell ---------------------------------------------------------------

    /// What the selected lever is set to right now.
    pub fn cell_status(&self, lever: &Lever) -> LeverStatus {
        cell::status(lever, self.config_document.as_ref())
    }

    /// How close this node is to one of the catalogue's postures, which is what the
    /// profile bar names the page after.
    pub fn cell_profile(&self) -> cell::ProfileReport {
        cell::closest_profile(self.config_document.as_ref())
    }

    /// Route a click on the POLICIES page: a lever row selects it, anywhere else in an
    /// organelle's box moves the cursor into that box.
    fn click_cell(&mut self, position: Position) {
        if let Some((organelle, lever, _)) = self
            .cell
            .lever_areas
            .iter()
            .find(|(_, _, area)| area.contains(position))
            .copied()
        {
            self.cell.organelle = organelle;
            self.cell.lever = lever;
            return;
        }
        if let Some((organelle, _)) = self
            .cell
            .organelle_areas
            .iter()
            .find(|(_, area)| area.contains(position))
            .copied()
        {
            self.cell.go_to_organelle(organelle);
        }
    }

    /// Enter on the selected lever: move it to its next position, open the value
    /// editor, or jump to the page that owns the setting properly.
    pub fn toggle_selected_lever(&mut self) {
        if self.page() != Page::Cell {
            return;
        }
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }

        let Some(lever) = self.cell.selected() else {
            return;
        };
        match lever.kind {
            LeverKind::Link(page, _) => {
                if let Some(index) = Page::ALL.iter().position(|candidate| *candidate == page) {
                    self.tabs.index = index;
                    self.status =
                        format!("{} is edited here — or `e` on the POLICIES row for one key", lever.label);
                }
            }
            LeverKind::Scalar { .. } => self.open_lever_editor(),
            LeverKind::Assets { .. } => self.open_assets_modal(),
            LeverKind::Cycle(states) => {
                let document = self.config_document.clone();
                let current = cell::status(lever, document.as_ref());
                let Some(next) = cell::next_state(lever, &current) else {
                    return;
                };
                let Some(state) = states.get(next) else {
                    return;
                };
                let writes: Vec<(String, String)> = state
                    .writes
                    .iter()
                    .map(|(path, value)| ((*path).to_string(), (*value).to_string()))
                    .collect();
                let changes = cell::changes(state.writes, document.as_ref());
                if changes.is_empty() {
                    self.status = format!("{} is already {}", lever.label, state.label);
                    return;
                }
                self.confirm_writes(
                    format!("{} → {}", lever.label, state.label),
                    writes,
                    changes,
                    Some(lever.consequence),
                    lever.warning,
                );
            }
        }
    }

    /// Open the ordinary config editor on the selected lever's key.
    ///
    /// A cycle lever has no single key to edit, so `e` there lists the keys it owns
    /// instead: the operator gets to see exactly which settings one named position
    /// stands for, and the All page remains the place to break them apart.
    /// `e` on the selected lever: edit one of the keys behind it, here.
    ///
    /// A scalar lever is one key, so it opens straight into the editor. Anything
    /// else stands for several, and used to answer with a read-only list ending in
    /// "Edit them one at a time on the CONFIG page" -- a row that told the operator
    /// what it controlled and then refused to control it (issue #414). It now opens
    /// a picker over exactly those keys, and picking one opens the same editor, with
    /// the same restart semantics and the same root warning as everywhere else.
    pub fn open_lever_editor(&mut self) {
        if self.page() != Page::Cell {
            return;
        }
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }
        let Some(lever) = self.cell.selected() else {
            return;
        };
        match lever.kind {
            LeverKind::Scalar { path, .. } => self.edit_lever_key(lever, path),
            LeverKind::Assets { .. } => self.open_assets_modal(),
            _ => self.open_lever_key_picker(lever),
        }
    }

    /// Edit one config key of `lever`.
    ///
    /// A wallet mnemonic is not an ordinary value: what it opens may hold money, and
    /// its address may already be in other nodes' hands. Replacing one first shows
    /// both, and the editor only opens on `y`.
    fn edit_lever_key(&mut self, lever: &'static Lever, path: &'static str) {
        if let Some(ledger) = wallet_mnemonic_ledger(path) {
            self.confirm_wallet_replacement(lever, path, ledger);
            return;
        }
        self.open_lever_value_editor(lever, path);
    }

    /// Show what replacing a ledger's wallet mnemonic leaves behind, and hold the
    /// editor until the operator has read it.
    fn confirm_wallet_replacement(
        &mut self,
        lever: &'static Lever,
        path: &'static str,
        ledger: &str,
    ) {
        let lines = wallet_replacement_lines(ledger, &self.node_info.wallets);
        self.details = Some(DetailsView {
            title: format!("Replace the {} wallet? (y/N)", capitalised(ledger)),
            lines,
            scroll: 0,
        });
        self.input_mode = InputMode::ConfirmWrites;
        self.status = "y opens the editor • n cancels • nothing is written yet".to_string();
        self.pending_action = Some(PendingAction::EditLever { lever, path });
    }

    /// Open the value editor on one config key of `lever`.
    fn open_lever_value_editor(&mut self, lever: &'static Lever, path: &'static str) {
        let document = self.config_document.clone();
        let current = yaml_scalar(document.as_ref(), &path.split('.').collect::<Vec<_>>())
            .unwrap_or_default();
        let segments = cell::path_segments(path);
        self.input_mode = InputMode::EditConfig;
        self.input_title = format!("Edit {path}");
        self.edit_config_path = Some(segments);
        self.edit_config_secret = lever.secret;
        self.edit_kind = if lever.secret {
            EditKind::Text
        } else if path == "ui.DISPLAY_UNIT" {
            EditKind::Enum(display_unit_options(document.as_ref()))
        } else {
            let value_type = document
                .as_ref()
                .and_then(|document| {
                    let mut value = document;
                    for key in path.split('.') {
                        value = value.get(key)?;
                    }
                    Some(yaml_type(value))
                })
                .unwrap_or("string");
            infer_edit_kind(path, value_type)
        };
        // A secret opens empty, so the plaintext is never on screen -- the same rule
        // the All editor follows.
        self.input = if lever.secret { String::new() } else { current };
        self.status = if wallet_mnemonic_ledger(path).is_some() {
            "12 or 24 words • \"\" has the node generate a fresh one • Esc cancels".to_string()
        } else {
            lever.question.to_string()
        };
    }

    /// The tokens this node accepts besides ERG, with the keys to add and remove one.
    ///
    /// Add and remove only: an asset is five fields that price a payment method, and
    /// changing one in place is the same decision as replacing it -- the rate peers
    /// were told is the old one until the node restarts either way.
    pub fn open_assets_modal(&mut self) {
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }
        self.input_mode = InputMode::EditAssets;
        self.input_title = "Ergo assets".to_string();
        self.assets_index = 0;
        self.status = "a add • d remove • ↑/↓ choose • Esc close".to_string();
    }

    pub fn move_assets_selection(&mut self, delta: i32) {
        let count = configured_assets(self.config_document.as_ref()).len();
        if count == 0 {
            return;
        }
        self.assets_index =
            (self.assets_index as i32 + delta).rem_euclid(count as i32) as usize;
    }

    /// Open the form for a new asset, over the list.
    pub fn open_add_asset_prompt(&mut self) {
        self.input_mode = InputMode::AddAsset;
        self.input.clear();
        self.input_title = "New Ergo asset".to_string();
        self.edit_config_secret = false;
        self.edit_kind = EditKind::Text;
        self.asset_form = AssetForm::default();
        self.status = "Tab/↑/↓ move • Enter next, and saves on the last field • Esc back".to_string();
    }

    /// Back to the list without adding anything.
    pub fn cancel_asset_form(&mut self) {
        self.asset_form = AssetForm::default();
        self.input_mode = InputMode::EditAssets;
        self.input_title = "Ergo assets".to_string();
        self.status = "a add • d remove • ↑/↓ choose • Esc close".to_string();
    }

    pub fn asset_form_move(&mut self, delta: i32) {
        let count = ASSET_FIELDS.len() as i32;
        self.asset_form.focus = (self.asset_form.focus as i32 + delta).rem_euclid(count) as usize;
    }

    pub fn asset_form_type(&mut self, character: char) {
        self.asset_form.error = None;
        let focus = self.asset_form.focus;
        self.asset_form.values[focus].push(character);
    }

    pub fn asset_form_backspace(&mut self) {
        self.asset_form.error = None;
        let focus = self.asset_form.focus;
        self.asset_form.values[focus].pop();
    }

    pub fn asset_form_clear_field(&mut self) {
        self.asset_form.error = None;
        let focus = self.asset_form.focus;
        self.asset_form.values[focus].clear();
    }

    /// Enter: on to the next field, and on the last one, save.
    pub fn asset_form_enter(&mut self) {
        if self.asset_form.focus + 1 < ASSET_FIELDS.len() {
            self.asset_form_move(1);
        } else {
            self.save_new_asset();
        }
    }

    fn save_new_asset(&mut self) {
        let document = self.config_document.clone();
        let existing = configured_assets(document.as_ref());
        let declared_units: Vec<String> = document
            .as_ref()
            .and_then(|document| document.get("ui")?.get("UNITS")?.as_mapping())
            .map(|units| {
                units
                    .keys()
                    .filter_map(|key| key.as_str().map(str::to_string))
                    .collect()
            })
            .unwrap_or_default();
        let entry = match parse_asset_fields(&self.asset_form.values, &existing, &declared_units) {
            Ok(entry) => entry,
            Err((field, message)) => {
                // The form stays open on the field that is wrong: a message about
                // "field 3" the operator has to go and find is half an answer.
                self.asset_form.focus = field;
                self.asset_form.error = Some(message);
                return;
            }
        };
        let symbol = entry.symbol.clone();
        let path = config_path_segments(ASSETS_PATH);
        self.close_input();
        self.start_config_write(ConfigWrite {
            label: format!("Add asset {symbol}"),
            expression: format!("{} += [env(NODO_TUI_V0)]", yq_path_expression(&path)),
            values: vec![("NODO_TUI_V0".to_string(), entry.flow_yaml())],
            follow_up: ConfigFollowUp::None,
        });
    }

    /// Confirm removing the highlighted asset.
    pub fn open_remove_asset_confirm(&mut self) {
        let assets = configured_assets(self.config_document.as_ref());
        let Some(asset) = assets.get(self.assets_index) else {
            self.status = "No asset to remove".to_string();
            return;
        };
        let mut path = config_path_segments(ASSETS_PATH);
        path.push(ConfigPathSegment::Index(self.assets_index));
        let label = format!("{} ({})", asset.symbol, short_token_id(&asset.token_id));
        self.input_mode = InputMode::Confirm;
        self.input_title = format!("Remove {label}? (y/N)");
        self.status = "The node stops advertising it and restarts onto the new list".to_string();
        self.pending_action = Some(PendingAction::DeleteConfigItem { path, label });
    }

    /// Offer the keys one lever stands for, so any of them can be edited from here.
    ///
    /// A lever whose keys are all lists or mappings has nothing a single-value
    /// editor can open, and says so rather than presenting a picker that refuses
    /// every row -- `activity_window.WINDOWS` is a list of windows, and the SCHEDULE
    /// page is genuinely the way to edit it.
    fn open_lever_key_picker(&mut self, lever: &'static Lever) {
        let document = self.config_document.clone();
        let keys: Vec<&'static str> = lever
            .paths()
            .into_iter()
            .filter(|path| {
                yaml_scalar(document.as_ref(), &path.split('.').collect::<Vec<_>>()).is_some()
            })
            .collect();
        if keys.is_empty() {
            self.status = format!(
                "{} has no single value to edit — Enter opens the page that edits it",
                lever.label
            );
            return;
        }
        if keys.len() == 1 {
            // One editable key: the picker would be a list of one, which is a
            // keystroke asking the operator to confirm there was no choice.
            self.edit_lever_key(lever, keys[0]);
            return;
        }
        self.lever_keys = keys;
        self.lever_key_index = 0;
        self.input_mode = InputMode::PickLeverKey;
        self.input_title = format!("Edit {}", lever.label);
        self.status = "↑/↓ choose a key • Enter edit it • Esc cancel".to_string();
    }

    /// Move the selection in the lever-key picker.
    pub fn move_lever_key_selection(&mut self, delta: i32) {
        let count = self.lever_keys.len();
        if count == 0 {
            return;
        }
        let current = self.lever_key_index as i32;
        self.lever_key_index = (current + delta).rem_euclid(count as i32) as usize;
    }

    /// Open the editor on the key the picker is standing on.
    pub fn submit_lever_key_selection(&mut self) {
        let Some(path) = self.lever_keys.get(self.lever_key_index).copied() else {
            self.close_input();
            return;
        };
        let Some(lever) = self.cell.selected() else {
            self.close_input();
            return;
        };
        self.edit_lever_key(lever, path);
    }

    /// Open the profile picker.
    pub fn open_profile_picker(&mut self) {
        if self.page() != Page::Cell {
            return;
        }
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }
        self.show_profile_picker(false);
    }

    /// Open the picker from POLICIES (`first_run = false`) or as the first-run step.
    fn show_profile_picker(&mut self, first_run: bool) {
        let report = self.cell_profile();
        self.cell.profile = cell::profiles()
            .iter()
            .position(|profile| profile.id == report.profile.id)
            .unwrap_or(0);
        self.profile_first_run = first_run;
        self.deck_anim = None;
        self.deck_opened = Some(Instant::now());
        self.input_mode = InputMode::PickProfile;
        if first_run {
            self.input_title = "Choose your profile".to_string();
            self.status = "↑/↓ choose • Enter see what changes • Esc SKIP".to_string();
        } else {
            self.input_title = "Apply a profile".to_string();
            self.status = "↑/↓ choose • Enter see what changes • Esc cancel".to_string();
        }
    }

    pub fn move_profile_selection(&mut self, delta: i32) {
        let count = cell::profiles().len();
        if count == 0 {
            return;
        }
        let current = self.cell.profile as i32;
        let target = (current + delta).rem_euclid(count as i32) as usize;
        self.slide_to(target, delta > 0);
    }

    /// Change the open card, and start the slide when the deck is on screen.
    ///
    /// A move made during a slide starts the next one from where the last one was
    /// going: the old slide jumps to its end rather than queuing behind it.
    fn slide_to(&mut self, target: usize, forward: bool) {
        let from = self.cell.profile;
        if target == from {
            return;
        }
        if self.deck_zones.is_some() && self.input_mode == InputMode::PickProfile {
            self.deck_anim = Some(crate::profile_deck_ui::DeckSlide::new(
                from,
                forward,
                Instant::now(),
            ));
        }
        self.cell.profile = target;
    }

    /// True while a slide runs, which is when the loop must redraw each frame and
    /// not each tick.
    pub fn deck_animating(&self) -> bool {
        self.input_mode == InputMode::PickProfile
            && self
                .deck_anim
                .map(|slide| !slide.done(Instant::now()))
                .unwrap_or(false)
    }

    /// Go to the profile at `index`, if there is one: a dot or a number key.
    pub fn select_profile(&mut self, index: usize) {
        if index < cell::profiles().len() {
            self.slide_to(index, index > self.cell.profile);
        }
    }

    /// What a click on the confirmation of a profile landed on, if the confirmation
    /// is on screen.
    pub fn confirm_hit(&self, position: Position) -> Option<crate::profile_deck_ui::ConfirmHit> {
        let zones = self.deck_confirm_zones.as_ref()?;
        crate::profile_deck_ui::confirm_hit(zones, position)
    }

    /// A left click on the deck. Does nothing when the deck is not on screen, as when
    /// the plain list is shown instead.
    pub fn click_deck(&mut self, position: Position) {
        use crate::profile_deck_ui::{hit, Hit};
        let Some(zones) = self.deck_zones.as_ref() else {
            return;
        };
        match hit(zones, position) {
            Some(Hit::Prev) => self.move_profile_selection(-1),
            Some(Hit::Next) => self.move_profile_selection(1),
            Some(Hit::Dot(index)) => self.select_profile(index),
            Some(Hit::Choose | Hit::Card) => self.submit_profile_selection(),
            Some(Hit::Skip) => self.skip_profile_picker(),
            None => {}
        }
    }

    /// Confirm the selected profile, showing every key it would change.
    pub fn submit_profile_selection(&mut self) {
        let Some(profile) = cell::profiles().get(self.cell.profile) else {
            self.close_input();
            return;
        };
        let document = self.config_document.clone();
        let changes = cell::changes(profile.writes, document.as_ref());
        let _ = self.record_profile_picked();
        self.close_input();
        if changes.is_empty() {
            self.status = format!("Already in {} — nothing to change", profile.label);
            return;
        }
        let writes: Vec<(String, String)> = profile
            .writes
            .iter()
            .map(|(path, value)| ((*path).to_string(), (*value).to_string()))
            .collect();
        self.confirm_writes(
            format!("Profile {}", profile.label),
            writes,
            changes,
            Some(profile.blurb),
            None,
        );
        // After `confirm_writes`, which does not touch it, and after `close_input`
        // above, which clears it.
        self.deck_confirm = Some(self.cell.profile);
    }

    /// Show every key a change would touch, and hold it until the operator agrees.
    ///
    /// Only the keys that actually change are listed. A diff padded with keys that
    /// already hold the wanted value hides the ones that do not, which is the whole
    /// thing the operator is being asked to read.
    fn confirm_writes(
        &mut self,
        label: String,
        writes: Vec<(String, String)>,
        changes: Vec<cell::Change>,
        consequence: Option<&str>,
        warning: Option<&str>,
    ) {
        let mut lines = Vec::new();
        if let Some(warning) = warning {
            lines.push(format!("!! {warning}"));
            lines.push(String::new());
        }
        if let Some(consequence) = consequence {
            lines.push(consequence.to_string());
            lines.push(String::new());
        }
        lines.push(format!(
            "{} of {} {} change:",
            changes.len(),
            writes.len(),
            if writes.len() == 1 { "key" } else { "keys" }
        ));
        for change in &changes {
            lines.push(format!(
                "  {}   {}  →  {}",
                change.path,
                change.from.clone().unwrap_or_else(|| "(unset)".to_string()),
                change.to
            ));
        }
        lines.push(String::new());
        lines.push("config.yaml is backed up, written, and nodo is restarted.".to_string());
        lines.push("If it does not come back, the backup is put straight back.".to_string());
        self.details = Some(DetailsView {
            title: format!("{label}? (y/N)"),
            lines,
            scroll: 0,
        });
        self.input_mode = InputMode::ConfirmWrites;
        self.status = format!(
            "{} {} change • y applies and restarts nodo • n cancels",
            changes.len(),
            if changes.len() == 1 { "key" } else { "keys" }
        );
        self.pending_action = Some(PendingAction::ApplyWrites { label, writes });
    }

    /// Show how this node differs from the posture it is closest to.
    ///
    /// The most instructive thing on the page: an operator who has never opened
    /// config.yaml learns their own configuration by reading the handful of keys
    /// where they are not standard.
    pub fn show_profile_deviations(&mut self) {
        if self.page() != Page::Cell {
            return;
        }
        let report = self.cell_profile();
        let mut lines = vec![
            report.profile.blurb.to_string(),
            String::new(),
            format!("{} of {} keys match.", report.matched(), report.total),
            String::new(),
        ];
        if report.deviations.is_empty() {
            lines.push("This node is exactly in this posture.".to_string());
        } else {
            lines.push("Where this node differs (yours → the profile's):".to_string());
            for change in &report.deviations {
                lines.push(format!(
                    "  {}   {}  →  {}",
                    change.path,
                    change.from.clone().unwrap_or_else(|| "(unset)".to_string()),
                    change.to
                ));
            }
            lines.push(String::new());
            lines.push("Nothing is wrong with a deviation: it is a choice this".to_string());
            lines.push("profile does not make for you. Press p to apply the".to_string());
            lines.push("profile and drop them.".to_string());
        }
        self.details = Some(DetailsView {
            title: format!("Closest profile: {}", report.profile.label),
            lines,
            scroll: 0,
        });
        self.input_mode = InputMode::Details;
    }

    /// Show the router steps for making this node reachable (`nodo nat-guide`).
    pub fn open_nat_guide(&mut self) {
        self.spawn_command(
            CommandKind::Inspect("nat-guide".to_string()),
            "Router guide".to_string(),
            vec!["nat-guide".to_string()],
        );
    }

    // --- Energy -----------------------------------------------------------

    /// The catalogue row the cursor is on (issue #395). The index is clamped rather
    /// than trusted, so a catalogue that shrinks between builds cannot panic here.
    pub fn selected_energy(&self) -> Option<&'static EnergyEntry> {
        energy::entries()
            .get(self.energy_selected)
            .map(|(_, entry)| entry)
    }

    /// Move the ENERGY cursor, wrapping.
    ///
    /// Wraps because the catalogue is short and fully visible: with fourteen rows on
    /// screen at once, stopping at the end is a keypress that does nothing for no
    /// reason the operator can see. Same behaviour the POLICIES page's lever cursor has.
    pub fn move_energy_selection(&mut self, delta: i32) {
        let count = energy::entries().len();
        if count == 0 {
            return;
        }
        let next = (self.energy_selected as i32 + delta).rem_euclid(count as i32);
        self.energy_selected = next as usize;
    }

    /// What config.yaml currently holds for one energy key, as text.
    ///
    /// `None` when the key is absent or is not a scalar, which the page renders as
    /// `(not set)` rather than as an empty value: "this installation's config predates
    /// the key" and "this key is set to the empty string" are different facts, and
    /// `SMART_PLUG_URL` can legitimately be the second.
    pub fn energy_value(&self, entry: &EnergyEntry) -> Option<String> {
        yaml_scalar(
            self.config_document.as_ref(),
            &entry.path.split('.').collect::<Vec<_>>(),
        )
    }

    /// Open the ordinary config editor on the selected energy key (issue #395).
    ///
    /// The same popup, path and transaction the All page uses. This page
    /// contributes the catalogue and the explanation beside it, and nothing else: a
    /// second way to write YAML would be a second set of quoting rules.
    ///
    /// The widget comes from the catalogue rather than from the current value's type:
    /// `PRICE_PER_KWH: 0` parses as an integer but wants a number field, and an empty
    /// `SMART_PLUG_URL` says nothing about what belongs in it.
    pub fn open_energy_editor(&mut self) {
        if self.page() != Page::Energy {
            return;
        }
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }
        let Some(entry) = self.selected_energy() else {
            self.status = "Select a setting first".to_string();
            return;
        };
        let current = self.energy_value(entry).unwrap_or_default();
        self.input_mode = InputMode::EditConfig;
        self.input_title = format!("Edit {}", entry.path);
        self.input = current;
        self.edit_config_path = Some(entry.config_path());
        self.edit_config_secret = false;
        self.edit_kind = entry.kind.to_edit_kind();
        self.status = entry.label.to_string();
    }

    /// Route a click on the ENERGY page to the row under it.
    ///
    /// Reads the areas `draw_energy` recorded last frame rather than recomputing a
    /// row height: the page draws three section blocks with their own borders, so
    /// there is no single table geometry to retrace.
    ///
    /// Selects rather than opens. The help panel is the reason this page exists, and
    /// a click straight into an editor would skip it; `Enter`/`e` is the deliberate
    /// act.
    fn click_energy(&mut self, position: Position) {
        if let Some((index, _)) = self
            .energy_row_areas
            .iter()
            .find(|(_, area)| area.contains(position))
            .copied()
        {
            self.energy_selected = index;
        }
    }

    pub fn open_payment_rate_editor(&mut self, ledger: &str) {
        if self.config_write_running() { return; }
        let key = match ledger {
            "ergo" => "MU_PER_NANOERG",
            "bitcoin" => "MU_PER_SATOSHI",
            _ => return,
        };
        let path = format!("ledgers.{ledger}.payments.{key}");
        self.input = yaml_scalar(self.config_document.as_ref(), &["ledgers", ledger, "payments", key])
            .unwrap_or_else(|| if ledger == "ergo" { "1".into() } else { String::new() });
        self.input_title = format!("Edit {path}");
        self.edit_config_path = Some(cell::path_segments(&path));
        self.edit_config_secret = false;
        self.edit_kind = EditKind::Number;
        self.input_mode = InputMode::EditConfig;
    }

    // --- Pricing ----------------------------------------------------------

    /// Nudge the selected price up or down.
    ///
    /// Steps by 10 % rather than by 1, because prices span decades: +1 MU on a build
    /// price of 10 000 000 is not an edit anybody can see. The floor of 1 MU keeps a
    /// price that is being raised from zero from staying there, and a price is only
    /// ever taken to exactly 0 (free) by typing it, never by nudging.
    pub fn adjust_selected_price(&mut self, delta: i32) {
        if self.page() != Page::Pricing {
            return;
        }
        let Some(entry) = self.prices.selected().cloned() else {
            self.status = "Select a price first".to_string();
            return;
        };

        let step = ((entry.mu as f64) * 0.1).round() as u64;
        let step = step.max(1);
        let next = if delta >= 0 {
            entry.mu.saturating_add(step)
        } else {
            entry.mu.saturating_sub(step).max(1)
        };
        if next == entry.mu {
            return;
        }

        self.write_price(&entry, next.to_string());
    }

    /// Open the ordinary config editor on the selected price, for an exact value.
    pub fn open_price_editor(&mut self) {
        if self.page() != Page::Pricing {
            return;
        }
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }

        let Some(entry) = self.prices.selected().cloned() else {
            self.status = "Select a price first".to_string();
            return;
        };
        self.input_mode = InputMode::EditConfig;
        self.input_title = format!("Edit {} (MU, {})", entry.config_label(), entry.per);
        self.input = entry.mu.to_string();
        self.edit_config_path = Some(entry.config_path());
        self.edit_config_secret = false;
        self.edit_kind = EditKind::Number;
    }

    /// Persist one price and reload, so the bars always show what is on disk rather
    /// than what the TUI hoped it wrote.
    ///
    /// A per-arch row writes under `pricing.BY_ARCH.<arch>`, which materialises the
    /// block on first edit -- so an operator who has never seen the block can still
    /// give one architecture its own price by nudging the row that shows what it
    /// currently inherits.
    fn write_price(&mut self, entry: &PriceEntry, value: String) {
        let path = entry.config_path();
        let label = format!("{} = {value} MU", entry.config_label());
        self.write_config_value(label, &path, &value, ConfigFollowUp::None);
    }

    /// Re-read prices, the scarcity ceiling and the display unit from config.yaml,
    /// keeping whatever price was selected selected.
    fn reload_money(&mut self) {
        let selected = self.prices.state_id.clone();
        let (prices, scarcity) = get_prices(&self.paths.config);
        self.prices.refresh(prices);
        if let Some(id) = selected {
            if let Some(index) = self.prices.items.iter().position(|entry| entry.key == id) {
                self.prices.state.select(Some(index));
                self.prices.state_id = Some(id);
            }
        }
        self.scarcity = scarcity;
        self.money = Money::load(&self.paths.config);
        self.guest_kernel_reserves = get_guest_kernel_reserves(&self.paths.config);
    }

    /// Everything a config write invalidates: the money view and the config table.
    /// The working day as `config.yaml` states it, or as the page has edited it.
    ///
    /// Read from `config_document` rather than mirrored into a field of its own: that
    /// document is already reloaded after every write, and a second copy would be one
    /// more thing that can disagree with the file the node actually booted with.
    pub fn schedule(&self) -> schedule::Schedule {
        if let Some(draft) = self.schedule_draft.clone() {
            return draft;
        }
        self.schedule_saved()
    }

    /// The schedule on disk, ignoring any unapplied edit.
    pub fn schedule_saved(&self) -> schedule::Schedule {
        let document = self.config_document.as_ref();
        schedule::Schedule {
            enabled: yaml_scalar(document, &["activity_window", "ENABLED"])
                .map(|value| value.trim().eq_ignore_ascii_case("true"))
                .unwrap_or(false),
            on_close: schedule::OnClose::parse(
                &yaml_scalar(document, &["activity_window", "ON_CLOSE"]).unwrap_or_default(),
            ),
            windows: schedule_windows_from_document(document),
        }
    }

    /// The window `schedule_selected` points at, clamped to what the schedule
    /// actually holds -- the list can shrink out from under a stale index between one
    /// frame and the next.
    fn selected_schedule_window(&self, schedule: &schedule::Schedule) -> Option<usize> {
        if schedule.windows.is_empty() {
            None
        } else {
            Some(self.schedule_selected.min(schedule.windows.len() - 1))
        }
    }

    /// Whether the page holds an edit that the node is not running yet.
    pub fn schedule_is_dirty(&self) -> bool {
        self.schedule_draft
            .as_ref()
            .map(|draft| draft != &self.schedule_saved())
            .unwrap_or(false)
    }

    /// Move the selected edge of the selected window by `steps` half-hours, in the
    /// draft. A no-op with no window to move: `a` adds one first.
    pub fn nudge_schedule(&mut self, steps: i32) {
        if self.page() != Page::Schedule {
            return;
        }
        let mut schedule = self.schedule();
        let Some(index) = self.selected_schedule_window(&schedule) else {
            self.status = "No window yet — press `a` to add one".to_string();
            return;
        };
        let window = &mut schedule.windows[index];
        // Snapped on the first nudge so an hour typed into the file by hand -- 22:17 --
        // lands on the grid the cursor moves along, instead of carrying its odd minutes
        // through every later edit.
        let edge = match self.schedule_edge {
            schedule::Edge::Start => &mut window.start,
            schedule::Edge::End => &mut window.end,
        };
        *edge = schedule::nudge(schedule::snap(*edge), steps);
        self.schedule_draft = Some(schedule);
        self.status = self.schedule_draft_status();
    }

    /// Switch which edge the arrows move.
    pub fn toggle_schedule_edge(&mut self) {
        if self.page() != Page::Schedule {
            return;
        }
        self.schedule_edge = self.schedule_edge.other();
        self.status = format!("Moving when the selected window {}", self.schedule_edge.label());
    }

    /// Select the next (`steps > 0`) or previous window, wrapping. A no-op with fewer
    /// than two windows.
    pub fn select_schedule_window(&mut self, steps: i32) {
        if self.page() != Page::Schedule {
            return;
        }
        let schedule = self.schedule();
        let count = schedule.windows.len();
        if count < 2 {
            return;
        }
        let current = self.selected_schedule_window(&schedule).unwrap_or(0) as i32;
        self.schedule_selected = (current + steps).rem_euclid(count as i32) as usize;
        self.status = format!("Window {} of {count} selected", self.schedule_selected + 1);
    }

    /// Append a new, empty window (both edges at 00:00, contributing no hours) and
    /// select it, in the draft.
    pub fn add_schedule_window(&mut self) {
        if self.page() != Page::Schedule {
            return;
        }
        let mut schedule = self.schedule();
        schedule.windows.push(schedule::Window::default());
        self.schedule_selected = schedule.windows.len() - 1;
        self.schedule_edge = schedule::Edge::Start;
        self.schedule_draft = Some(schedule);
        self.status = self.schedule_draft_status();
    }

    /// Remove the selected window, in the draft.
    pub fn remove_schedule_window(&mut self) {
        if self.page() != Page::Schedule {
            return;
        }
        let mut schedule = self.schedule();
        let Some(index) = self.selected_schedule_window(&schedule) else {
            self.status = "No window to remove".to_string();
            return;
        };
        schedule.windows.remove(index);
        self.schedule_selected = index.saturating_sub(if index >= schedule.windows.len() { 1 } else { 0 });
        self.schedule_draft = Some(schedule);
        self.status = self.schedule_draft_status();
    }

    /// Turn the schedule on or off, in the draft.
    pub fn toggle_schedule_enabled(&mut self) {
        if self.page() != Page::Schedule {
            return;
        }
        let mut schedule = self.schedule();
        schedule.enabled = !schedule.enabled;
        self.schedule_draft = Some(schedule);
        self.status = self.schedule_draft_status();
    }

    /// Swap `ON_CLOSE` between refusing new work and stopping what runs, in the draft.
    pub fn toggle_schedule_on_close(&mut self) {
        if self.page() != Page::Schedule {
            return;
        }
        let mut schedule = self.schedule();
        schedule.on_close = schedule.on_close.next();
        self.schedule_draft = Some(schedule);
        self.status = self.schedule_draft_status();
    }

    /// Throw the unapplied edit away.
    pub fn discard_schedule_draft(&mut self) {
        if self.schedule_draft.take().is_some() {
            self.status = "Schedule edit discarded".to_string();
        }
    }

    fn schedule_draft_status(&self) -> String {
        let schedule = self.schedule();
        if self.schedule_is_dirty() {
            format!(
                "{} window(s), {} a day - Enter applies, Esc discards",
                schedule.windows.len(),
                schedule.open_duration(),
            )
        } else {
            "Schedule matches the running node".to_string()
        }
    }

    /// Apply the edited schedule: one backup, one write, one restart.
    pub fn commit_schedule(&mut self) {
        if self.page() != Page::Schedule {
            return;
        }
        if self.config_write_running() {
            self.status = "Busy: a configuration change is being applied".to_string();
            return;
        }
        let Some(draft) = self.schedule_draft.clone() else {
            self.status = "Nothing to apply".to_string();
            return;
        };
        if draft == self.schedule_saved() {
            self.schedule_draft = None;
            self.status = "Schedule matches the running node".to_string();
            return;
        }

        let (label, writes) = schedule_writes(&draft);
        self.schedule_draft = None;
        self.write_config_values(label, &writes, ConfigFollowUp::None);
    }

    fn reload_after_config_write(&mut self) {
        self.config_document = read_effective_yaml(&self.paths.config).ok();
        self.running_document = read_yaml(&self.paths.config).ok();
        crate::theme::refresh_from_document(self.config_document.as_ref());
        self.reload_money();
        self.config_all = get_config_entries(&self.paths.config).unwrap_or_default();
        self.apply_config_filter();
    }

    /// What an hour of a reference instance costs at the current prices, with no
    /// scarcity surcharge. A worked example beats a price list for judging whether a
    /// change was the one intended.
    pub fn reference_hourly_mu(&self) -> u64 {
        let price = |key: &str| -> u64 {
            self.prices
                .items
                .iter()
                .find(|entry| entry.arch.is_none() && entry.key == key)
                .map(|entry| entry.mu)
                .unwrap_or(0)
        };
        // 256 MiB of memory, one vCPU, 10 GiB of disk -- the example in docs/PRICING.md.
        price("RAM_MU_PER_GIB_HOUR") / 4 + price("CPU_MU_PER_VCPU_HOUR") + price("DISK_MU_PER_GIB_HOUR") * 10
    }

    /// The reserve the node will apply to a guest of `arch`, if it prices that arch.
    pub fn reserve_for(&self, arch: &str) -> Option<GuestKernelReserve> {
        self.guest_kernel_reserves
            .iter()
            .find(|(tag, _)| *tag == arch)
            .map(|(_, reserve)| *reserve)
    }

    /// What a memory price actually earns the node, per GiB of HOST RAM committed.
    ///
    /// The number the operator is really setting and cannot see from the price. A
    /// service declaring one GiB is billed for one GiB, but the node boots the VM
    /// larger so the kernel's footprint does not come out of the service's share --
    /// it absorbs that difference, so the price has to cover it.
    ///
    /// Quoted against a 1 GiB guest, because the fixed part of the reserve is not
    /// scale-free and the effective rate therefore depends on guest size.
    pub fn effective_memory_mu(&self, entry: &PriceEntry) -> Option<(f64, f64)> {
        if entry.key != "RAM_MU_PER_GIB_HOUR" {
            return None;
        }
        let arch = entry.arch?;
        let reserve = self.reserve_for(arch)?;
        let multiplier = reserve.commitment_multiplier(1024 * 1024 * 1024);
        if multiplier <= 0.0 {
            return None;
        }
        Some((entry.mu as f64 / multiplier, multiplier))
    }

    /// The memory price to set so the node earns `target` per GiB of host RAM it
    /// commits on `arch` -- i.e. the price that makes the overhead break even.
    pub fn suggested_memory_mu(&self, arch: &str, target_mu: u64) -> Option<u64> {
        let reserve = self.reserve_for(arch)?;
        let multiplier = reserve.commitment_multiplier(1024 * 1024 * 1024);
        Some((target_mu as f64 * multiplier).ceil() as u64)
    }

    /// Ask for confirmation before starting an instance of the selected service.
    ///
    /// `e` used to launch on the keystroke. Nothing about starting an instance is
    /// undoable by pressing the key again: it is funded out of this node's balance
    /// at launch and burns MU until it is killed, so a mistyped `e` on the Services
    /// page spends money in the background with no way to take it back. Same
    /// confirmation the kill on the Instances page gets, for the same reason --
    /// these are the two keys on this interface that cost something.
    pub fn execute_selected_service(&mut self) {
        if self.page() != Page::Services {
            return;
        }
        if self.command_running() {
            self.status = "Busy: a command is already running".to_string();
            return;
        }
        let Some(service) = self.services.selected().cloned() else {
            self.status = "Select a service first".to_string();
            return;
        };
        let label = if service.tag.trim().is_empty() {
            shorten(&service.id, 18)
        } else {
            service.tag.clone()
        };
        self.confirm_execute_service(service.id, label);
    }

    /// The one spend confirmation both `e` on SERVICES and a chat card's Execute
    /// button go through.
    pub(crate) fn confirm_execute_service(&mut self, id: String, label: String) {
        self.input_mode = InputMode::Confirm;
        self.input_title = format!("Run {label}? It is funded now and burns until killed. (y/N)");
        self.pending_action = Some(PendingAction::ExecuteService { id, label });
    }

    /// Open the read-only Details overlay for the selected service by running
    /// `nodo inspect <id>` in the background.
    pub fn open_service_details(&mut self) {
        if self.page() != Page::Services {
            return;
        }
        let Some(id) = self.services.state_id.clone() else {
            self.status = "Select a service first".to_string();
            return;
        };
        self.status = format!("Inspecting {}…", shorten(&id, 18));
        self.spawn_command(
            CommandKind::Inspect(id.clone()),
            "Inspect service".to_string(),
            vec!["inspect".to_string(), id, "--json".to_string()],
        );
    }

    /// Ask for the hash of a service to fetch from the network (`g` on SERVICES).
    ///
    /// A popup rather than the selected row: the services this action is for are
    /// exactly the ones this table does not list.
    pub fn open_get_service(&mut self) {
        if self.page() != Page::Services {
            return;
        }
        if self.command_running() {
            self.status = "Busy: a command is already running".to_string();
            return;
        }
        self.input_mode = InputMode::GetService;
        self.input.clear();
        self.input_title = "Get service (hash)".to_string();
        self.edit_kind = EditKind::Text;
    }

    pub(crate) fn submit_get_service(&mut self) {
        match get_service_command(&self.input) {
            Ok((label, args)) => {
                self.close_input();
                self.spawn_command(CommandKind::Report, label, args);
            }
            Err(message) => self.status = message,
        }
    }

    /// Ask for confirmation before deleting the selected service.
    pub fn open_delete_service_confirm(&mut self) {
        if self.page() != Page::Services {
            return;
        }
        if self.command_running() {
            self.status = "Busy: a command is already running".to_string();
            return;
        }
        let Some(service) = self.services.selected().cloned() else {
            self.status = "Select a service first".to_string();
            return;
        };
        let label = if service.tag.trim().is_empty() {
            shorten(&service.id, 18)
        } else {
            service.tag.clone()
        };
        self.input_mode = InputMode::Confirm;
        self.input_title = format!("Delete service {label}? (y/N)");
        self.pending_action = Some(PendingAction::DeleteService {
            id: service.id.clone(),
            label,
        });
    }

    /// Ask for confirmation before killing the selected instance.
    pub fn open_kill_instance_confirm(&mut self) {
        if self.page() != Page::Instances {
            return;
        }
        if self.command_running() {
            self.status = "Busy: a command is already running".to_string();
            return;
        }
        let Some(instance) = self.instances.selected().cloned() else {
            self.status = "Select an instance first".to_string();
            return;
        };
        let label = if instance.name.trim().is_empty() {
            shorten(&instance.id, 18)
        } else {
            instance.name.clone()
        };
        // `nodo kill` closes the tunnels this host opened to it, so say so here.
        let tunnels = crate::tunnels::reaching(&self.tunnels.items, &instance.id, &instance.name).len();
        let also = match tunnels {
            0 => String::new(),
            1 => " Its tunnel is closed too.".to_string(),
            count => format!(" Its {count} tunnels are closed too."),
        };
        self.input_mode = InputMode::Confirm;
        self.input_title = format!("Kill instance {label}?{also} (y/N)");
        self.pending_action = Some(PendingAction::KillInstance {
            id: instance.id.clone(),
            label,
        });
    }

    /// Ask for confirmation before hibernating the selected instance. The statement of
    /// the instance says that the operator did it (`detail.actor`).
    pub fn open_hibernate_instance_confirm(&mut self) {
        if self.page() != Page::Instances {
            return;
        }
        if self.command_running() {
            self.status = "Busy: a command is already running".to_string();
            return;
        }
        let Some(instance) = self.instances.selected().cloned() else {
            self.status = "Select an instance first".to_string();
            return;
        };
        if instance.location != "local" {
            self.status = "Only an instance that runs on this node can be hibernated".to_string();
            return;
        }
        if instance.revive.suspended.is_some() {
            self.status = "That instance is already suspended or hibernated".to_string();
            return;
        }
        let label = if instance.name.trim().is_empty() {
            shorten(&instance.id, 18)
        } else {
            instance.name.clone()
        };
        self.input_mode = InputMode::Confirm;
        self.input_title = format!(
            "Hibernate instance {label}? Its VM stops and its disk is kept (y/N)"
        );
        self.pending_action = Some(PendingAction::HibernateInstance {
            id: instance.id.clone(),
            label,
        });
    }

    /// Run the pending destructive action (called on `y` in a Confirm modal).
    pub async fn confirm_pending(&mut self) {
        let Some(action) = self.pending_action.take() else {
            self.close_input();
            return;
        };
        self.close_input();
        match action {
            PendingAction::DeleteConfigItem { path, label } => {
                self.delete_config_list_item(&path, &label)
            }
            PendingAction::ApplyWrites { label, writes } => {
                self.details = None;
                self.write_config_values(label, &writes, ConfigFollowUp::None);
            }
            PendingAction::EditLever { lever, path } => {
                self.details = None;
                self.open_lever_value_editor(lever, path);
            }
            PendingAction::CloseTunnel { id, label } => {
                if let Some((label, args)) = pending_command(PendingAction::CloseTunnel { id, label }) {
                    self.spawn_command(CommandKind::Tunnel, label, args);
                }
            }
            PendingAction::RefreshPeers => {
                if let Some((label, args)) = pending_command(PendingAction::RefreshPeers) {
                    self.spawn_command(CommandKind::Report, label, args);
                }
            }
            PendingAction::OpenTunnel { label, args } => {
                self.spawn_command(CommandKind::Tunnel, label, args);
            }
            PendingAction::RemoveClaim { claim, label } => {
                if let Some((label, args)) = pending_command(PendingAction::RemoveClaim { claim, label }) {
                    self.spawn_command(CommandKind::Claims, label, args);
                }
            }
            PendingAction::CancelPack { id, label } => {
                if let Some((label, args)) = pending_command(PendingAction::CancelPack { id, label }) {
                    self.spawn_command(CommandKind::Pack, label, args);
                }
            }
            // The spend is confirmed; what the service asks for is read next, and
            // answered in a form before it runs (`env_form`).
            PendingAction::ExecuteService { id, label } => {
                let args = vec!["service_envs".to_string(), id.clone(), "--json".to_string()];
                self.spawn_command(
                    CommandKind::ServiceEnvs { id, label: label.clone() },
                    format!("Read env vars of {label}"),
                    args,
                );
            }
            other => {
                if let Some((label, args)) = pending_command(other) {
                    self.spawn_command(CommandKind::Generic, label, args);
                }
            }
        }
    }

    /// Scroll the Details overlay by `delta` lines (clamped).
    pub fn scroll_details(&mut self, delta: isize) {
        if let Some(details) = self.details.as_mut() {
            let max = details.lines.len().saturating_sub(1) as isize;
            details.scroll = (details.scroll as isize + delta).clamp(0, max) as usize;
        }
    }

    /// Show another section of the Details overlay: `delta` steps from the current one,
    /// wrapping round. Does nothing when the overlay has no sections.
    pub fn switch_details_tab(&mut self, delta: isize) {
        let count = self.details_tabs.len() as isize;
        if count > 0 {
            self.select_details_tab((self.details_tab as isize + delta).rem_euclid(count) as usize);
        }
    }

    /// Show section `index` of the Details overlay, from its top.
    pub fn select_details_tab(&mut self, index: usize) {
        let Some((_, lines)) = self.details_tabs.get(index) else {
            return;
        };
        self.details_tab = index;
        if let Some(details) = self.details.as_mut() {
            details.lines = lines.clone();
            details.scroll = 0;
        }
    }

    /// Dismiss a writes confirmation without writing anything.
    pub fn cancel_pending_writes(&mut self) {
        self.pending_action = None;
        // A refusal in the deck goes back to the deck, with the same card open, so a
        // user who looked at the changes and did not like them can try another
        // profile. Anywhere else it closes, as it always did.
        match self.deck_confirm {
            Some(index) => self.return_to_deck(index),
            None => self.close_details(),
        }
    }

    /// Show the deck again at the card `index`, after a confirmation was refused.
    ///
    /// The first-run marker was written when the profile was chosen, so this is an
    /// ordinary picker: Esc closes it and changes nothing.
    fn return_to_deck(&mut self, index: usize) {
        self.details = None;
        self.deck_confirm = None;
        self.deck_confirm_zones = None;
        self.cell.profile = index.min(cell::profiles().len().saturating_sub(1));
        self.profile_first_run = false;
        self.deck_anim = None;
        self.input_mode = InputMode::PickProfile;
        self.input_title = "Apply a profile".to_string();
        self.status = "↑/↓ choose • Enter see what changes • Esc cancel".to_string();
    }

    /// Close the Details overlay and return to normal mode.
    pub fn close_details(&mut self) {
        self.details = None;
        self.details_tabs.clear();
        self.details_tab = 0;
        self.deck_confirm = None;
        self.deck_confirm_zones = None;
        self.input_mode = InputMode::Normal;
        self.status.clear();
    }

    /// Spawn a `nodo` command in the background so the UI stays responsive.
    /// Only one command runs at a time; new requests are rejected while busy.
    pub(crate) fn spawn_command(&mut self, kind: CommandKind, label: String, args: Vec<String>) {
        if self.command_task.is_some() {
            self.status = "Busy: a command is already running".to_string();
            return;
        }
        self.status = format!("Running nodo {}…", args.join(" "));
        self.command_task = Some(tokio::spawn(run_command(kind, label, args)));
    }

    /// Collect a finished background command, route its output, and refresh.
    async fn poll_command_task(&mut self) {
        if !self
            .command_task
            .as_ref()
            .map(|task| task.is_finished())
            .unwrap_or(false)
        {
            return;
        }
        let task = self.command_task.take().unwrap();
        let outcome = match task.await {
            Ok(outcome) => outcome,
            Err(error) => {
                self.status = format!("Command task failed: {error}");
                return;
            }
        };

        self.app_logs
            .extend(outcome.stdout.lines().map(ToString::to_string));
        self.app_logs
            .extend(outcome.stderr.lines().map(|line| format!("ERROR: {line}")));

        match outcome.kind {
            CommandKind::Inspect(service_id) => {
                if outcome.success {
                    let tabs = parse_inspect_sections(&outcome.stdout);
                    let mut lines: Vec<String> = match tabs.first() {
                        Some((_, lines)) => lines.clone(),
                        None => outcome.stdout.lines().map(ToString::to_string).collect(),
                    };
                    if lines.is_empty() {
                        lines.push("(no output)".to_string());
                    }
                    self.details = Some(DetailsView {
                        title: format!("Service {}", shorten(&service_id, 24)),
                        lines,
                        scroll: 0,
                    });
                    self.details_tabs = tabs;
                    self.details_tab = 0;
                    self.input_mode = InputMode::Details;
                    self.status =
                        "Service details • ←/→ section • ↑/↓ scroll • Esc close".to_string();
                } else {
                    self.status = format!("nodo inspect failed: {}", first_line(&outcome.stderr));
                }
            }
            CommandKind::Report => {
                self.status = if outcome.success {
                    let report = last_line(&outcome.stdout);
                    if report.is_empty() {
                        format!("{} completed", outcome.label)
                    } else {
                        report
                    }
                } else {
                    format!("{} failed: {}", outcome.label, first_line(&outcome.stderr))
                };
            }
            CommandKind::Pack => {
                self.status = crate::packs::outcome_status(
                    &outcome.label,
                    outcome.success,
                    &outcome.stdout,
                    &outcome.stderr,
                );
            }
            CommandKind::Tunnel => {
                self.status = crate::tunnels::outcome_status(
                    &outcome.label,
                    outcome.success,
                    &outcome.stdout,
                    &outcome.stderr,
                );
            }
            CommandKind::ServiceEnvs { id, label } => {
                let envs = if outcome.success {
                    crate::env_form::parse_service_envs(&outcome.stdout)
                } else {
                    Err(crate::env_form::parse_service_envs(&outcome.stdout)
                        .err()
                        .unwrap_or_else(|| first_line(&outcome.stderr)))
                };
                self.on_service_envs(id, label, envs);
            }
            CommandKind::Claims => {
                self.status = crate::claims::outcome_status(
                    &outcome.label,
                    outcome.success,
                    &outcome.stdout,
                    &outcome.stderr,
                );
                self.claims.last_refresh = None;
            }
            CommandKind::Invite => {
                self.on_invite_outcome(outcome.success, &outcome.stdout, &outcome.stderr);
            }
            CommandKind::Generic => {
                self.status = if outcome.success {
                    format!("{} completed", outcome.label)
                } else {
                    format!("{} failed: {}", outcome.label, first_line(&outcome.stderr))
                };
            }
        }
        self.refresh_local(true);
    }

    pub async fn refresh(&mut self, force: bool) {
        // OFFER: take the result of the background task, and start it on first use.
        self.poll_offer_task().await;
        self.sync_offer();
        self.poll_message_task().await;
        if self.payment_task.as_ref().map(|task| task.is_finished()).unwrap_or(false) {
            match self.payment_task.take().unwrap().await {
                Ok(Ok(report)) => { self.payment_report = report; self.payment_error.clear(); }
                Ok(Err(error)) => self.payment_error = error,
                Err(error) => self.payment_error = error.to_string(),
            }
        }
        if self.page() == Page::Pricing && self.payment_task.is_none()
            && (force || self.last_payment_refresh.map(|t| t.elapsed() >= Duration::from_secs(60)).unwrap_or(true)) {
            self.last_payment_refresh = Some(Instant::now());
            self.payment_task = Some(tokio::spawn(async {
                let output = tokio::time::timeout(Duration::from_secs(45),
                    Command::new("nodo").args(["tx_history", "--json"]).kill_on_drop(true).output())
                    .await.map_err(|_| "Payment history timed out; rates remain editable".to_string())?
                    .map_err(|e| e.to_string())?;
                if !output.status.success() { return Err(failure_reason(&output)); }
                let stdout = String::from_utf8_lossy(&output.stdout);
                serde_json::from_str(report_line(&stdout).ok_or("No payment report returned")?).map_err(|e| e.to_string())
            }));
        }
        // DOCS: `r` re-reads the folder; otherwise only the open page, and only
        // when it changed on disk -- one stat per tick, and only on this page.
        if self.page() == Page::Docs {
            if force {
                self.reload_docs();
            } else {
                self.docs.reload_if_changed(false);
            }
        }
        self.refresh_clock();
        self.refresh_local(force);
        self.poll_config_task().await;
        self.poll_command_task().await;
        self.poll_wallet_task().await;
        if self.wallet_task.is_none()
            && (force || self.last_wallet_refresh.elapsed() >= WALLET_REFRESH_INTERVAL)
        {
            self.last_wallet_refresh = Instant::now();
            self.wallet_task = Some(tokio::spawn(fetch_node_info()));
        }
        self.refresh_ledger(force).await;
        self.refresh_receipts(force).await;
        self.refresh_claims(force).await;
        self.poll_reputation_task().await;
        if self.reputation_task.is_none()
            && (force || self.last_reputation_refresh.elapsed() >= REPUTATION_REFRESH_INTERVAL)
        {
            self.last_reputation_refresh = Instant::now();
            self.reputation_task = Some(tokio::spawn(fetch_node_reputation()));
        }
        self.poll_donations_task().await;
        if self.donations_task.is_none()
            && (force || self.last_donations_refresh.elapsed() >= DONATIONS_REFRESH_INTERVAL)
        {
            self.last_donations_refresh = Instant::now();
            self.donations_task = Some(tokio::spawn(fetch_node_donations()));
        }
        self.poll_own_resources_task().await;
        if self.own_resources_task.is_none()
            && (force || self.last_own_resources_refresh.elapsed() >= OWN_RESOURCES_REFRESH_INTERVAL)
        {
            self.last_own_resources_refresh = Instant::now();
            self.own_resources_task = Some(tokio::spawn(fetch_own_resources()));
        }
    }

    /// Update the schedule marker on its own timer.
    fn refresh_clock(&mut self) {
        if self.last_clock_refresh.elapsed() < CLOCK_REFRESH_INTERVAL {
            return;
        }
        self.last_clock_refresh = Instant::now();
        self.now_minute = local_minute_of_day();
    }

    fn refresh_local(&mut self, force: bool) {
        if !force && self.last_data_refresh.elapsed() < DATA_REFRESH_INTERVAL {
            return;
        }
        self.last_data_refresh = Instant::now();
        self.demand = get_demand_by_hour(&self.paths.database, DEMAND_HISTORY_DAYS)
            .unwrap_or_default();
        self.paths = Paths::discover();
        // Picks up an edit made on the All page, or in a shell, so the cell's
        // levers describe the file as it is rather than as it was at start-up.
        self.config_document = read_effective_yaml(&self.paths.config).ok();
        self.running_document = read_yaml(&self.paths.config).ok();

        let services = get_services(&self.paths).unwrap_or_default();
        let service_names = services
            .iter()
            .map(|service| (service.id.clone(), service.tag.clone()))
            .collect::<HashMap<_, _>>();
        self.services.refresh(services);
        let mut instances = get_instances(&self.paths, &service_names).unwrap_or_default();
        self.derive_instance_rates(&mut instances, Instant::now());
        self.instances.refresh(instances);
        self.refresh_peers();
        self.clients
            .refresh(get_clients(&self.paths.database).unwrap_or_default());
        self.refresh_dead(&service_names);
        self.refresh_tunnels();
        self.refresh_packs();
        self.refresh_chat();
        self.earnings = get_earnings(&self.paths.database).unwrap_or_default();
        self.node_energy = get_node_energy(&self.paths);
        self.energy_series = get_energy_series(&self.paths.database, ENERGY_HISTORY_HOURS)
            .unwrap_or_default();
        // Re-answered from disk every tick rather than remembered, so an alert
        // cannot outlive its condition. Uses the `config_document` re-read above,
        // so this costs two `stat` calls.
        //
        // Gated on `with_operator_alerts` so an `App` built in a test does not
        // inherit whatever the machine running it has on disk.
        if self.poll_alerts {
            // Whether a node is *running* is already on screen, polled from
            // `nodo info`. Handed to the alert so the firewall banner can say
            // "running but unreachable" -- the state no local check can see --
            // rather than only "not reachable". `None` until the first `nodo info`
            // answers, which is what the third wording is for.
            let serving = self.serving_for_alerts();
            self.alerts
                .poll(&self.paths.config, self.running_document.as_ref(), serving);
        }
        // After the lists, since a selection that vanished takes its detail with it.
        self.load_selection_details();
        self.reload_node_logs();

        // Prices and the display unit come from config.yaml, which the operator may be
        // editing from outside the TUI. Re-reading them here keeps the bars and every
        // balance on screen consistent with the file rather than with whatever was
        // loaded at startup.
        self.reload_money();

        self.sys.refresh_cpu();
        self.sys.refresh_memory();
        self.stats.cpu_percent = self.sys.global_cpu_info().cpu_usage().round() as u64;
        self.stats.cpu_cores = self.sys.cpus().len() as u64;
        self.stats.memory_used = self.sys.used_memory();
        self.stats.memory_total = self.sys.total_memory();
        (self.stats.disk_used, self.stats.disk_total) = disk_usage(&self.paths.storage);
        if force || self.last_storage_refresh.elapsed() >= Duration::from_secs(30) {
            self.stats.storage_bytes = path_size(&self.paths.storage).unwrap_or(0);
            self.last_storage_refresh = Instant::now();
        }
        self.stats.instance_memory_current = self
            .instances
            .items
            .iter()
            .filter_map(|instance| instance.usage.memory_current)
            .sum();
        self.stats.instance_memory_reserved = self
            .instances
            .items
            .iter()
            .map(|instance| instance.memory_limit)
            .sum();
        self.stats.instance_disk_reserved = self
            .instances
            .items
            .iter()
            .map(|instance| instance.disk_limit)
            .sum();
        self.stats.instance_cpu_percent = self
            .instances
            .items
            .iter()
            .filter_map(|instance| instance.usage.cpu_percent)
            .sum();
        self.stats.daemon_memory_used =
            read_cgroup_memory_working_set(&daemon_cgroup_dir(&self.paths)).unwrap_or(0);
        self.stats.daemon_cpu_percent = self.derive_daemon_cpu_rate(Instant::now());
    }

    /// The daemon's own CPU rate since the previous sweep, core-normalised like an
    /// instance's `usage.cpu_percent` (`derive_instance_rates`'s sibling, for the one
    /// cgroup that isn't an instance). No reading yet, or the cgroup gone backwards
    /// (the service restarted), keeps the last known rate rather than reporting zero
    /// -- a momentary read failure should not flash the daemon's slice of the CPU bar
    /// to empty.
    fn derive_daemon_cpu_rate(&mut self, now: Instant) -> f64 {
        let usage_usec = read_cgroup_keyed_u64(&daemon_cgroup_dir(&self.paths).join("cpu.stat"), "usage_usec");
        let Some(current) = usage_usec else {
            return self.stats.daemon_cpu_percent;
        };
        let rate = match self.daemon_cpu_counter {
            Some((previous_time, previous_usec)) => {
                let elapsed = now.duration_since(previous_time).as_secs_f64();
                counter_rate(Some(previous_usec), Some(current), elapsed)
                    .map(|usec_per_sec| usec_per_sec / 10_000.0)
            }
            None => None,
        };
        self.daemon_cpu_counter = Some((now, current));
        rate.unwrap_or(self.stats.daemon_cpu_percent)
    }

    /// Turn the cumulative counters just read into rates, using the previous sweep's
    /// readings for the same instance id.
    ///
    /// The first tick after an instance appears has nothing to delta against, so its
    /// rate columns show `—` rather than `0`. The counter map is rebuilt from the
    /// instances present now, so it does not grow with every instance ever run.
    ///
    /// `now` is passed in so a test can advance the clock without sleeping through
    /// `MIN_RATE_INTERVAL`.
    fn derive_instance_rates(&mut self, instances: &mut [Instance], now: Instant) {
        let mut counters = HashMap::with_capacity(instances.len());
        for instance in instances.iter_mut() {
            let sample = match self.instance_counters.get(&instance.id) {
                // Too soon after the previous sweep for a trustworthy delta: keep the
                // older baseline (so the *next* sweep still measures a full interval)
                // along with the rates it produced.
                Some(previous) if now.duration_since(previous.sampled_at) < MIN_RATE_INTERVAL => {
                    previous.clone()
                }
                Some(previous) => {
                    let elapsed = now.duration_since(previous.sampled_at).as_secs_f64();
                    // usage_usec is CPU-microseconds; a microsecond of CPU per second of
                    // wall clock is 1/10_000 of a percent of one core. Dividing by
                    // 10_000 therefore reproduces observe's `(Δusage / Δwall) * 100`,
                    // deliberately un-normalised by the vCPU count so a 2-vCPU guest
                    // pinning both cores reads 200% and the two commands agree.
                    let cpu_percent = counter_rate(
                        previous.cpu_usage_usec,
                        instance.usage.cpu_usage_usec,
                        elapsed,
                    )
                    .map(|usec_per_sec| usec_per_sec / 10_000.0);
                    InstanceCounters {
                        sampled_at: now,
                        cpu_usage_usec: instance.usage.cpu_usage_usec,
                        net_rx_bytes: instance.usage.net_rx_bytes,
                        net_tx_bytes: instance.usage.net_tx_bytes,
                        cpu_percent,
                        net_rx_rate: counter_rate(
                            previous.net_rx_bytes,
                            instance.usage.net_rx_bytes,
                            elapsed,
                        ),
                        net_tx_rate: counter_rate(
                            previous.net_tx_bytes,
                            instance.usage.net_tx_bytes,
                            elapsed,
                        ),
                    }
                }
                None => InstanceCounters {
                    sampled_at: now,
                    cpu_usage_usec: instance.usage.cpu_usage_usec,
                    net_rx_bytes: instance.usage.net_rx_bytes,
                    net_tx_bytes: instance.usage.net_tx_bytes,
                    cpu_percent: None,
                    net_rx_rate: None,
                    net_tx_rate: None,
                },
            };
            instance.usage.cpu_percent = sample.cpu_percent;
            instance.usage.net_rx_rate = sample.net_rx_rate;
            instance.usage.net_tx_rate = sample.net_tx_rate;
            counters.insert(instance.id.clone(), sample);
        }
        self.instance_counters = counters;
    }

    /// Collect a finished reputation report, or the reason there is none.
    ///
    /// A failed read leaves the previous report on screen with the failure beside it,
    /// rather than blanking the page: the last known standing is still the truest
    /// thing available, and an operator whose explorer is down is better told that than
    /// shown zeros.
    async fn poll_reputation_task(&mut self) {
        if !self
            .reputation_task
            .as_ref()
            .map(|task| task.is_finished())
            .unwrap_or(false)
        {
            return;
        }
        let task = self.reputation_task.take().unwrap();
        match task.await {
            Ok(Ok(reputation)) => {
                self.opinions.refresh(reputation.opinions.clone());
                self.reputation = reputation;
            }
            Ok(Err(error)) => self.reputation.error = error,
            Err(error) => self.reputation.error = format!("Reputation read failed: {error}"),
        }
    }

    /// Collect this node's announced resources. A failed read keeps the last
    /// announcement on screen with the failure beside it, as reputation does.
    async fn poll_own_resources_task(&mut self) {
        if !self
            .own_resources_task
            .as_ref()
            .map(|task| task.is_finished())
            .unwrap_or(false)
        {
            return;
        }
        let task = self.own_resources_task.take().unwrap();
        match task.await {
            Ok(Ok(announced)) => {
                self.own_resources.announced = Some(announced);
                self.own_resources.error.clear();
            }
            Ok(Err(error)) => self.own_resources.error = error,
            Err(error) => self.own_resources.error = format!("Resources read failed: {error}"),
        }
    }

    async fn poll_donations_task(&mut self) {
        if !self
            .donations_task
            .as_ref()
            .map(|task| task.is_finished())
            .unwrap_or(false)
        {
            return;
        }
        let task = self.donations_task.take().unwrap();
        match task.await {
            Ok(Ok(donations)) => self.donations = donations,
            // The previous report is kept and the error is carried on it: a failed read
            // is not evidence that this node has stopped donating, and blanking the
            // card would read as though it had.
            Ok(Err(error)) => self.donations.error = error,
            Err(error) => self.donations.error = format!("Donation read failed: {error}"),
        }
    }

    async fn poll_wallet_task(&mut self) {
        if !self
            .wallet_task
            .as_ref()
            .map(|task| task.is_finished())
            .unwrap_or(false)
        {
            return;
        }
        let task = self.wallet_task.take().unwrap();
        match task.await {
            Ok(Ok(info)) => self.node_info = info,
            Ok(Err(error)) => self.node_info.error = error,
            Err(error) => self.node_info.error = format!("Wallet refresh failed: {error}"),
        }
    }
}

/// Run `nodo <args>` to completion off the UI thread, capturing its output.
async fn run_command(kind: CommandKind, label: String, args: Vec<String>) -> CommandOutcome {
    match Command::new("nodo")
        .args(&args)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .output()
        .await
    {
        Ok(output) => CommandOutcome {
            kind,
            label,
            stdout: String::from_utf8_lossy(&output.stdout).to_string(),
            stderr: String::from_utf8_lossy(&output.stderr).to_string(),
            success: output.status.success(),
        },
        Err(error) => CommandOutcome {
            kind,
            label,
            stdout: String::new(),
            stderr: format!("Unable to launch nodo command: {error}"),
            success: false,
        },
    }
}

/// First non-blank line of `text`, trimmed — used for one-line status messages.
fn first_line(text: &str) -> String {
    text.lines()
        .map(str::trim)
        .find(|line| !line.is_empty())
        .unwrap_or("")
        .to_string()
}

/// Last non-blank line of `text`, trimmed: where a command that narrates its
/// progress (`Asking known peers…`) puts its verdict.
fn last_line(text: &str) -> String {
    text.lines()
        .map(str::trim)
        .filter(|line| !line.is_empty())
        .last()
        .unwrap_or("")
        .to_string()
}

/// The `nodo get` a typed service hash turns into, or why it does not.
///
/// Queued, not `--now`: the running node retries a wanted service across every
/// peer on its own schedule (`src/commands/get_service.py`), whereas `--now` would
/// hold the TUI's one command slot for as long as a download from a slow peer
/// takes. The service shows up in the table once it lands.
///
/// Checked here only for shape -- hex -- so a typo is answered in the popup rather
/// than by a round trip; whether any peer has it is the CLI's question.
pub(crate) fn get_service_command(input: &str) -> Result<(String, Vec<String>), String> {
    let hash = input.trim();
    if hash.is_empty() {
        return Err("Type a service hash first".to_string());
    }
    if !hash.chars().all(|c| c.is_ascii_hexdigit()) {
        return Err("A service hash is hexadecimal".to_string());
    }
    Ok((
        format!("Get service {}", shorten(hash, 18)),
        vec!["get".to_string(), hash.to_lowercase()],
    ))
}

/// Run `nodo reputation --json` off the UI thread.
///
/// Generously timed against the wallet's twenty seconds: the report walks the whole
/// reputation contract a page at a time, and the point of doing it in a task is that a
/// slow explorer costs a stale figure rather than a frozen interface.
async fn fetch_node_reputation() -> Result<NodeReputation, String> {
    let output = tokio::time::timeout(
        Duration::from_secs(120),
        Command::new("nodo").args(["reputation", "--json"]).output(),
    )
    .await
    .map_err(|_| "nodo reputation timed out after 120 seconds".to_string())?
    .map_err(|error| format!("Unable to run nodo reputation: {error}"))?;
    let stdout = String::from_utf8_lossy(&output.stdout);
    match report_line(&stdout) {
        Some(line) => parse_node_reputation(line),
        None => Err(nonblank_error(&String::from_utf8_lossy(&output.stderr))),
    }
}

/// Run `nodo resources --json` off the UI thread: this node's own `Peer.resources`.
async fn fetch_own_resources() -> Result<crate::peer_resources::Announced, String> {
    let output = tokio::time::timeout(
        Duration::from_secs(30),
        Command::new("nodo").args(["resources", "--json"]).output(),
    )
    .await
    .map_err(|_| "nodo resources timed out after 30 seconds".to_string())?
    .map_err(|error| format!("Unable to run nodo resources: {error}"))?;
    let stdout = String::from_utf8_lossy(&output.stdout);
    match report_line(&stdout) {
        Some(line) => crate::peer_resources::parse_own_resources(line),
        None => {
            let stderr = first_line(&String::from_utf8_lossy(&output.stderr));
            Err(if stderr.is_empty() {
                "nodo resources produced no output".to_string()
            } else {
                stderr
            })
        }
    }
}

async fn fetch_node_donations() -> Result<NodeDonations, String> {
    let output = tokio::time::timeout(
        Duration::from_secs(60),
        Command::new("nodo").args(["donations", "--json"]).output(),
    )
    .await
    .map_err(|_| "nodo donations timed out after 60 seconds".to_string())?
    .map_err(|error| format!("Unable to run nodo donations: {error}"))?;
    let stdout = String::from_utf8_lossy(&output.stdout);
    match report_line(&stdout) {
        Some(line) => parse_node_donations(line),
        None => {
            let stderr = first_line(&String::from_utf8_lossy(&output.stderr));
            Err(if stderr.is_empty() {
                "nodo donations produced no output".to_string()
            } else {
                stderr
            })
        }
    }
}

/// The report out of `nodo`'s stdout, or None when it printed none.
///
/// Not the whole of stdout: `ConfigManager` prints on its way past whenever it fills a
/// default in -- a node loading a fresh config generates its identity mnemonics and
/// says so -- and any such line ahead of the report would make the lot unparseable.
/// The report is printed as one line, last, so it is the last line that looks like one.
pub fn report_line(stdout: &str) -> Option<&str> {
    stdout
        .lines()
        .map(str::trim)
        .rev()
        .find(|line| line.starts_with('{'))
}

/// First non-blank line of a command's stderr, or a fallback when it said nothing.
fn nonblank_error(stderr: &str) -> String {
    let line = first_line(stderr);
    if line.is_empty() {
        "nodo reputation produced no output".to_string()
    } else {
        line
    }
}

async fn fetch_node_info() -> Result<NodeInfo, String> {
    // `nodo info` was folded into the bare `nodo` invocation: the fields this
    // parses are printed under the quick-start banner now, not by a separate
    // subcommand. `parse_node_info` matches on line prefixes, so the banner
    // lines ahead of them are simply ignored.
    let output = tokio::time::timeout(
        Duration::from_secs(20),
        // A run that is aborted (see `forget_node_info_from_before`) must not leave
        // its `nodo` process behind.
        Command::new("nodo").kill_on_drop(true).output(),
    )
    .await
    .map_err(|_| "nodo timed out after 20 seconds".to_string())?
    .map_err(|error| format!("Unable to run nodo: {error}"))?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_string());
    }
    Ok(parse_node_info(&String::from_utf8_lossy(&output.stdout)))
}

/// Where the Ergo tokens live in config.yaml.
pub const ASSETS_PATH: &str = "ledgers.ergo.payments.ASSETS";

fn config_path_segments(path: &str) -> Vec<ConfigPathSegment> {
    path.split('.')
        .map(|key| ConfigPathSegment::Key(key.to_string()))
        .collect()
}

/// One entry of `ledgers.ergo.payments.ASSETS`, as the modal lists it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AssetRow {
    pub token_id: String,
    pub symbol: String,
    pub unit_name: String,
    pub decimals: String,
    pub mu_per_unit: String,
}

impl AssetRow {
    /// The entry as a one-line YAML flow mapping, for `yq`'s `env()` to parse.
    ///
    /// Strings go in as JSON, which is valid YAML and cannot be read as anything but a
    /// string; the two numbers go in bare so they stay numbers.
    fn flow_yaml(&self) -> String {
        let quoted = |text: &str| serde_json::to_string(text).unwrap_or_default();
        format!(
            "{{TOKEN_ID: {}, SYMBOL: {}, UNIT_NAME: {}, DECIMALS: {}, MU_PER_UNIT: {}}}",
            quoted(&self.token_id),
            quoted(&self.symbol),
            quoted(&self.unit_name),
            self.decimals,
            self.mu_per_unit
        )
    }
}

/// `003bd19d…85d0`: enough of a 64-hex id to tell two apart on one row.
pub fn short_token_id(token_id: &str) -> String {
    if token_id.chars().count() <= 12 {
        return token_id.to_string();
    }
    let head: String = token_id.chars().take(8).collect();
    let tail: String = token_id.chars().skip(token_id.chars().count() - 4).collect();
    format!("{head}…{tail}")
}

/// The assets config.yaml declares now, in order.
pub fn configured_assets(document: Option<&Value>) -> Vec<AssetRow> {
    let text = |entry: &Value, key: &str| match entry.get(key) {
        Some(Value::String(text)) => text.clone(),
        Some(Value::Number(number)) => number.to_string(),
        _ => String::new(),
    };
    let Some(Value::Sequence(entries)) = document
        .and_then(|document| document.get("ledgers")?.get("ergo")?.get("payments")?.get("ASSETS"))
    else {
        return Vec::new();
    };
    entries
        .iter()
        .map(|entry| AssetRow {
            token_id: text(entry, "TOKEN_ID"),
            symbol: text(entry, "SYMBOL"),
            unit_name: text(entry, "UNIT_NAME"),
            decimals: text(entry, "DECIMALS"),
            mu_per_unit: text(entry, "MU_PER_UNIT"),
        })
        .collect()
}

/// The fields of the new-asset form, in the order they are asked.
pub struct AssetFieldInfo {
    pub name: &'static str,
    /// One line under the form while the field is focused.
    pub help: &'static str,
}

pub const ASSET_FIELDS: [AssetFieldInfo; 5] = [
    AssetFieldInfo {
        name: "TOKEN_ID",
        help: "The token's 64-hex id, never its name: anyone can mint a token called SigUSD.",
    },
    AssetFieldInfo {
        name: "SYMBOL",
        help: "Shown to people (SigUSD). Never used to match a box.",
    },
    AssetFieldInfo {
        name: "UNIT_NAME",
        help: "The display unit's name (sigusd): unique, and not erg or one in ui.UNITS.",
    },
    AssetFieldInfo {
        name: "DECIMALS",
        help: "Stated here, not read from the minter (SigUSD: 2). A wrong one misprices by 10^n.",
    },
    AssetFieldInfo {
        name: "MU_PER_UNIT",
        help: "MU per BASE unit, as MU_PER_NANOERG is for ERG: one cent of a 2-decimal token.",
    },
];

/// What the operator has typed into the new-asset form.
#[derive(Debug, Clone, Default)]
pub struct AssetForm {
    pub values: [String; 5],
    pub focus: usize,
    /// Why the last save was refused; cleared by the next keystroke.
    pub error: Option<String>,
}

/// Validate the form: the asset, or the field that is wrong and why.
///
/// The same rules the node enforces at startup (`parse_assets` in
/// `contracts/ergo/rate.py`), checked here so a mistake is reported at the form rather
/// than as a restart that does not come back. A rate out of scale with `MU_PER_NANOERG`
/// is not caught here -- that is a warning the node prints at start.
pub fn parse_asset_fields(
    values: &[String; 5],
    existing: &[AssetRow],
    declared_units: &[String],
) -> Result<AssetRow, (usize, String)> {
    let [token_id, symbol, unit_name, decimals, rate] = values.each_ref().map(|v| v.trim());

    let token_id = token_id.to_lowercase();
    if token_id.len() != 64 || !token_id.chars().all(|c| c.is_ascii_hexdigit()) {
        return Err((0, "TOKEN_ID is the token's 64-hex id, never its name".to_string()));
    }
    if existing.iter().any(|asset| asset.token_id == token_id) {
        return Err((
            0,
            "That token is already accepted; one asset cannot have two rates".to_string(),
        ));
    }
    if symbol.is_empty() {
        return Err((1, "SYMBOL is required: an amount has to say what it is".to_string()));
    }
    if symbol.chars().any(|c| c.is_control()) {
        return Err((1, "SYMBOL has a control character in it".to_string()));
    }
    let unit_name = unit_name.to_lowercase();
    if unit_name.is_empty() {
        return Err((2, "UNIT_NAME is required".to_string()));
    }
    if !unit_name
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || c == '_')
    {
        return Err((2, "UNIT_NAME is letters, digits or underscore".to_string()));
    }
    if unit_name == "erg"
        || existing.iter().any(|asset| asset.unit_name == unit_name)
        || declared_units.iter().any(|unit| unit == &unit_name)
    {
        return Err((
            2,
            format!("\"{unit_name}\" is already a unit name (ERG, another asset or ui.UNITS)"),
        ));
    }
    if decimals.parse::<u32>().is_err() {
        return Err((3, "DECIMALS is a whole number, 0 or more".to_string()));
    }
    let positive = rate.parse::<f64>().map(|rate| rate.is_finite() && rate > 0.0);
    if positive != Ok(true) {
        return Err((4, "MU_PER_UNIT is MU per BASE unit, a positive number".to_string()));
    }
    Ok(AssetRow {
        token_id,
        symbol: symbol.to_string(),
        unit_name,
        decimals: decimals.to_string(),
        mu_per_unit: rate.to_string(),
    })
}

/// `ledgers.<ledger>.WALLET_MNEMONIC` -> `<ledger>`.
fn wallet_mnemonic_ledger(path: &str) -> Option<&str> {
    path.strip_prefix("ledgers.")?
        .strip_suffix(".WALLET_MNEMONIC")
        .filter(|ledger| !ledger.is_empty() && !ledger.contains('.'))
}

/// A key that holds a BIP-39 phrase: a wallet's, or the node's identity.
fn is_mnemonic_path(path: &str) -> bool {
    path == "identity.MNEMONIC" || wallet_mnemonic_ledger(path).is_some()
}

fn capitalised(word: &str) -> String {
    let mut letters = word.chars();
    match letters.next() {
        Some(first) => first.to_uppercase().chain(letters).collect(),
        None => String::new(),
    }
}

/// Whether `input` looks like a mnemonic, or like the explicit ask for a fresh one.
///
/// A shape check, not a BIP-39 one: the checksum needs the 2048-word list, which lives
/// on the Python side and is what the node checks at the restart. This catches the
/// mistakes that are made at a keyboard -- a pasted sentence, a missing word, a stray
/// capital -- before they are written, restarted on, and rolled back.
fn check_mnemonic_shape(input: &str) -> Result<(), String> {
    let trimmed = input.trim();
    // `""` is how a secret is cleared on purpose, and a cleared mnemonic is one the
    // node generates on its next load.
    if matches!(trimmed, "\"\"" | "''" | "auto") {
        return Ok(());
    }
    let words: Vec<&str> = trimmed.split_whitespace().collect();
    if ![12, 15, 18, 21, 24].contains(&words.len()) {
        return Err(format!(
            "A mnemonic is 12, 15, 18, 21 or 24 words; this has {}. \"\" has the node generate one.",
            words.len()
        ));
    }
    if let Some(word) = words
        .iter()
        .find(|word| !word.chars().all(|c| c.is_ascii_lowercase()))
    {
        return Err(format!(
            "Mnemonic words are lowercase letters only; \"{}\" is not.",
            word.chars().take(1).collect::<String>() + "…"
        ));
    }
    Ok(())
}

/// What to tell an operator before they replace a ledger's wallet mnemonic.
///
/// Two things the editor cannot show them and that cannot be undone from it: whether
/// the wallet they are about to stop using holds money, and that other nodes may
/// already know its address. The balance is the one `nodo info` last reported; a
/// wallet it did not report is treated as funded, because "I could not read it" is not
/// "it is empty".
fn wallet_replacement_lines(ledger: &str, wallets: &[LedgerWallet]) -> Vec<String> {
    let name = capitalised(ledger);
    let wallet = wallets.iter().find(|wallet| wallet.ledger == ledger);
    let mut lines = vec![
        format!("!! This replaces the {name} wallet the node is using now."),
        "   Nothing on-chain is deleted, but only the old words can ever move what it holds."
            .to_string(),
        String::new(),
        "FUNDS".to_string(),
    ];
    let whose = wallet
        .map(|wallet| wallet.address.as_str())
        .filter(|address| !address.is_empty())
        .map(|address| format!("{address} "))
        .unwrap_or_default();
    match wallet.and_then(|wallet| wallet.balance.map(|balance| (balance, wallet.unit.as_str()))) {
        Some((balance, unit)) if balance > 0.0 => {
            lines.push(format!("  !! {whose}holds {balance} {unit}.").trim_end().to_string());
            lines.push(
                "     Back up the old words, or sweep it to your cold wallet, before going on."
                    .to_string(),
            );
        }
        Some(_) => {
            lines.push(format!("  {whose}holds nothing that node info can see."));
            lines.push("     Unconfirmed payments are not counted.".to_string());
        }
        None => {
            lines.push(format!("  !! The balance of {whose}could not be read."));
            lines.push("     Treat it as holding funds.".to_string());
        }
    }
    lines.push(String::new());
    lines.push("ANNOUNCED TO PEERS".to_string());
    lines.push("  The wallet's address is part of the payment contract this node advertises,".to_string());
    lines.push("  so peers may already hold it — and may have paid to it. After the restart".to_string());
    lines.push("  the node advertises the new address; a deposit still on its way to the old".to_string());
    lines.push("  one is rejected, and its money stays at the old address.".to_string());
    if ledger == "ergo" {
        lines.push(String::new());
        lines.push("  Reputation proofs published from the old wallet stay on-chain under it;".to_string());
        lines.push("  the new wallet starts with none.".to_string());
    }
    lines.push(String::new());
    lines.push("y opens the editor. Nothing is written until you save there.".to_string());
    lines
}

pub fn parse_node_info(output: &str) -> NodeInfo {
    let mut info = NodeInfo::default();
    for line in output.lines().map(str::trim) {
        if let Some(value) = line.strip_prefix("Nodo service is currently ") {
            info.service_status = value.trim_end_matches('.').to_string();
        } else if let Some(value) = line.strip_prefix("Nodo version: ") {
            info.version = value.to_string();
        } else if let Some(value) = line.strip_prefix("Nodo address: ") {
            info.address = value.to_string();
        } else if let Some(value) = line.strip_prefix("Node id: ") {
            // `nodo info` prints "unavailable (...)" for a node with no identity
            // mnemonic, and for one whose key could not be read. Neither is an id,
            // and neither should be rendered as though it were: left empty, so the
            // card says what it says about every other unknown field.
            if !value.starts_with("unavailable") {
                info.node_id = value.to_string();
            }
        } else if let Some(value) = line.strip_prefix("Reputation Proof ID: ") {
            info.reputation_proof = value.to_string();
        } else if let Some((ledger, rest)) = split_wallet_line(line, "Wallet: ") {
            let (address, balance, unit) = parse_wallet_line(&rest, ", Amount:");
            info.wallets.push(LedgerWallet {
                ledger,
                address,
                balance,
                unit,
                cold_address: String::new(),
            });
        } else if let Some((ledger, rest)) = split_wallet_line(line, "Cold Wallet: ") {
            // Printed straight after its own wallet line, so it belongs to the last
            // entry -- matched by ledger when there is one, because a contract that
            // sweeps nowhere prints no cold line at all and the positions shift.
            let cold = rest.trim().to_string();
            let target = info
                .wallets
                .iter_mut()
                .rev()
                .find(|wallet| ledger.is_empty() || wallet.ledger == ledger);
            if let Some(wallet) = target {
                wallet.cold_address = cold;
            }
        }
    }
    info
}

/// Split `"<ledger>: <marker><rest>"`, or `"<marker><rest>"` with no ledger.
///
/// `nodo info` prints one block per payment system, each line prefixed with its ledger.
/// The unprefixed form is the older single-wallet output, which named no ledger because
/// there was only ever one -- kept so a TUI does not go blank against an older node.
fn split_wallet_line(line: &str, marker: &str) -> Option<(String, String)> {
    if let Some(rest) = line.strip_prefix(marker) {
        return Some((String::new(), rest.to_string()));
    }
    let (ledger, rest) = line.split_once(": ")?;
    if ledger.contains(' ') {
        // "Nodo address: …" and friends: a label, not a ledger tag.
        return None;
    }
    let rest = rest.strip_prefix(marker)?;
    Some((ledger.trim().to_string(), rest.to_string()))
}

/// `"<address>, Amount: <n> <UNIT>"` -> the three of them.
fn parse_wallet_line(value: &str, separator: &str) -> (String, Option<f64>, String) {
    match value.split_once(separator) {
        Some((address, amount)) => {
            let (balance, unit) = parse_amount_and_unit(amount);
            (address.trim().to_string(), balance, unit)
        }
        None => (value.trim().to_string(), None, String::new()),
    }
}

/// `"1.25 ERG"` -> `(Some(1.25), "ERG")`. The unit is whatever the chain calls it.
///
/// Read off the line rather than assumed: this used to trim a literal `"ERGs"`, which
/// is exactly the kind of thing that silently stops parsing when a second chain
/// appears and prints `BTC`.
fn parse_amount_and_unit(value: &str) -> (Option<f64>, String) {
    let value = value.trim();
    match value.split_once(char::is_whitespace) {
        Some((amount, unit)) => (amount.trim().parse::<f64>().ok(), unit.trim().to_string()),
        None => (value.parse::<f64>().ok(), String::new()),
    }
}

/// Peak instances held and work refused for a shut window, per hour of the clock.
///
/// Two arrays of 24, folded from `demand_history` (issue #337): the worst hour of
/// each name, and the refusals accumulated across it. A mean would flatten a machine
/// busy every evening into one mildly busy all day, which is the opposite of what
/// choosing working hours needs to see.
///
/// An absent table is an empty history rather than an error.
fn get_demand_by_hour(database: &Path, days: u16) -> SqlResult<DemandByHour> {
    let connection = Connection::open(database)?;
    let mut statement = connection.prepare(
        "SELECT CAST(substr(hour, -2) AS INTEGER),
                MAX(instances_held),
                SUM(refused_closed)
         FROM demand_history
         WHERE hour >= strftime('%Y-%m-%dT%H', 'now', 'localtime', ?1)
         GROUP BY substr(hour, -2)",
    )?;
    let rows = statement.query_map([format!("-{days} days")], |row| {
        Ok((
            row.get::<_, i64>(0)?,
            row.get::<_, i64>(1).unwrap_or(0),
            row.get::<_, i64>(2).unwrap_or(0),
        ))
    })?;

    let mut demand = DemandByHour::default();
    for row in rows {
        let (hour, held, refused) = row?;
        if (0..24).contains(&hour) {
            demand.held[hour as usize] = held.max(0) as u32;
            demand.refused[hour as usize] = refused.max(0) as u32;
        }
    }
    Ok(demand)
}

/// A month of demand folded onto the 24 hours of a clock.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct DemandByHour {
    /// Peak instances held in each hour of the day.
    pub held: [u32; 24],
    /// Launches refused because the window was shut, per hour of the day.
    pub refused: [u32; 24],
}

impl DemandByHour {
    /// Whether anything was ever recorded. A node with no history gets a note saying
    /// so, rather than a flat bar that reads as "nobody ever asked for anything".
    pub fn is_empty(&self) -> bool {
        self.held.iter().all(|value| *value == 0)
            && self.refused.iter().all(|value| *value == 0)
    }

    pub fn peak_held(&self) -> u32 {
        self.held.iter().copied().max().unwrap_or(0)
    }

    pub fn total_refused(&self) -> u32 {
        self.refused.iter().sum()
    }
}

/// What each payment network brought in, over each window, from the `payments` table.
///
/// One query for the whole page. Amounts are summed here rather than in SQL because
/// `amount_mu` is TEXT, and `SUM` over it would go through a float and start
/// rounding above 2^53 MU.
///
/// Rolling windows rather than calendar ones, so two readings of this page are
/// comparable on a Monday and on a Sunday.
///
/// A payment with no date is in no window but still in the all-time total.
/// `COALESCE` because one unreadable flag must not fail the whole query.
fn get_earnings(database: &Path) -> SqlResult<Vec<LedgerEarnings>> {
    let connection = Connection::open(database)?;
    if !table_exists(&connection, "payments") {
        return Ok(Vec::new());
    }
    let mut statement = connection.prepare(
        "SELECT COALESCE(NULLIF(TRIM(ledger), ''), 'unknown') AS ledger,
                status,
                amount_mu,
                COALESCE(created_at, '') >= datetime('now', '-1 day')    AS in_day,
                COALESCE(created_at, '') >= datetime('now', '-7 days')   AS in_week,
                COALESCE(created_at, '') >= datetime('now', '-30 days')  AS in_month,
                COALESCE(created_at, '') >= datetime('now', '-365 days') AS in_year
         FROM payments WHERE direction = 'in'",
    )?;
    let rows = statement.query_map([], |row| {
        Ok((
            row.get::<_, String>(0)?,
            row.get::<_, String>(1)?,
            row.get::<_, String>(2)?,
            row.get::<_, bool>(3)?,
            row.get::<_, bool>(4)?,
            row.get::<_, bool>(5)?,
            row.get::<_, bool>(6)?,
        ))
    })?;

    let mut by_ledger: HashMap<String, LedgerEarnings> = HashMap::new();
    for row in rows {
        let (ledger, status, amount, in_day, in_week, in_month, in_year) = row?;
        // An unparseable amount is dropped rather than read as zero: a row we cannot
        // read is not a payment of nothing, and silently sinking it into a total is
        // how an accounting page starts lying. `record_payment` writes `str(int(...))`,
        // so this is a corrupted row, not a shape we support.
        let Ok(amount) = amount.trim().parse::<u128>() else {
            continue;
        };
        let entry = by_ledger.entry(ledger.clone()).or_insert_with(|| LedgerEarnings {
            ledger,
            ..LedgerEarnings::default()
        });
        if status == "rejected" {
            entry.refused += amount;
            continue;
        }
        if status != "accepted" {
            continue;
        }
        entry.total += amount;
        if in_year {
            entry.year += amount;
        }
        if in_month {
            entry.month += amount;
        }
        if in_week {
            entry.week += amount;
        }
        if in_day {
            entry.day += amount;
        }
    }

    let mut earnings: Vec<LedgerEarnings> = by_ledger.into_values().collect();
    // Biggest earner first, and alphabetical between equals so the rows do not swap
    // places between refreshes on a node that has taken nothing yet.
    earnings.sort_by(|a, b| b.total.cmp(&a.total).then_with(|| a.ledger.cmp(&b.ledger)));
    Ok(earnings)
}

/// Parse `nodo reputation --json` into the page's own shapes.
///
/// The command reports an error as a body of its own (`{"error": …}`) rather than as a
/// non-zero exit with nothing on stdout, so a failed chain read arrives here as a
/// readable reason and reaches the page as one.
pub fn parse_node_reputation(output: &str) -> Result<NodeReputation, String> {
    let document: serde_json::Value =
        serde_json::from_str(output).map_err(|error| format!("unreadable report: {error}"))?;
    if let Some(error) = document.get("error").and_then(|value| value.as_str()) {
        return Err(error.to_string());
    }

    let totals = |value: Option<&serde_json::Value>| ReputationTotals {
        positive: json_f64(value, "positive"),
        negative: json_f64(value, "negative"),
        positive_proofs: json_f64(value, "positive_proofs") as u32,
        negative_proofs: json_f64(value, "negative_proofs") as u32,
        positive_backing: json_f64(value, "positive_backing"),
        negative_backing: json_f64(value, "negative_backing"),
    };
    let opinions = |key: &str| {
        document
            .get(key)
            .and_then(|value| value.as_array())
            .map(|items| items.iter().map(parse_opinion).collect())
            .unwrap_or_default()
    };

    Ok(NodeReputation {
        node_id: json_str(document.get("node_id")),
        own_proof_ids: document
            .get("own_proof_ids")
            .and_then(|value| value.as_array())
            .map(|items| {
                items
                    .iter()
                    .filter_map(|item| item.as_str())
                    .filter(|item| !item.is_empty())
                    .map(str::to_string)
                    .collect()
            })
            .unwrap_or_default(),
        standing: totals(document.get("standing")),
        opinions: opinions("opinions"),
        own: opinions("own"),
        read_at: document
            .get("read_at")
            .and_then(|value| value.as_i64()),
        error: document
            .get("errors")
            .and_then(|value| value.as_object())
            .map(|errors| {
                errors
                    .iter()
                    .map(|(ledger, reason)| format!("{ledger}: {}", json_str(Some(reason))))
                    .collect::<Vec<_>>()
                    .join(" • ")
            })
            .unwrap_or_default(),
    })
}

fn parse_opinion(value: &serde_json::Value) -> NodeOpinion {
    NodeOpinion {
        box_id: json_str(value.get("box_id")),
        proof_id: json_str(value.get("proof_id")),
        owner: json_str(value.get("owner")),
        amount: json_u128(value.get("amount")),
        assigned_amount: json_u128(value.get("assigned_amount")),
        weight: json_f64(Some(value), "weight"),
        positive: value
            .get("positive")
            .and_then(|value| value.as_bool())
            .unwrap_or(false),
        published_at: value.get("published_at").and_then(|value| value.as_i64()),
        burned_nanoerg: json_f64(Some(value), "burned_nanoerg"),
        backed_nanoerg: json_f64(Some(value), "backed_nanoerg"),
    }
}

pub fn parse_node_donations(output: &str) -> Result<NodeDonations, String> {
    let document: serde_json::Value =
        serde_json::from_str(output).map_err(|error| format!("unreadable report: {error}"))?;
    if let Some(error) = document.get("error").and_then(|value| value.as_str()) {
        return Err(error.to_string());
    }

    let wallets = |value: Option<&serde_json::Value>| -> Vec<DonationWallet> {
        value
            .and_then(|value| value.as_array())
            .map(|items| {
                items
                    .iter()
                    .map(|item| DonationWallet {
                        address: json_str(item.get("address")),
                        weight: json_str(item.get("weight")),
                        share: json_str(item.get("normalised")),
                        in_other_list: item
                            .get("in_other_list")
                            .and_then(|value| value.as_bool())
                            .unwrap_or(false),
                        paid: item
                            .get("paid_native")
                            .and_then(|value| value.as_object())
                            .map(|assets| {
                                let mut pairs: Vec<(String, String)> = assets
                                    .iter()
                                    .map(|(asset, amount)| {
                                        (asset.clone(), json_str(Some(amount)))
                                    })
                                    .collect();
                                // A map has no order and this is rendered, so it is
                                // given one rather than left to the parser's.
                                pairs.sort();
                                pairs
                            })
                            .unwrap_or_default(),
                    })
                    .collect()
            })
            .unwrap_or_default()
    };

    let ledgers = document
        .get("ledgers")
        .and_then(|value| value.as_array())
        .map(|items| {
            items
                .iter()
                .map(|item| LedgerDonations {
                    ledger: json_str(item.get("ledger")),
                    percentage: json_str(item.get("percentage")),
                    owed: item
                        .get("owed_native")
                        .and_then(|value| value.as_object())
                        .map(|owed| {
                            let mut assets: Vec<(String, String)> = owed
                                .iter()
                                .map(|(asset, amount)| {
                                    (asset.clone(), json_str(Some(amount)))
                                })
                                .collect();
                            assets.sort();
                            assets
                        })
                        .unwrap_or_default(),
                    paid_mu: json_u128(item.get("paid_mu")),
                    paid_count: item
                        .get("paid_count")
                        .and_then(|value| value.as_u64())
                        .unwrap_or(0),
                    pay_wallets: wallets(item.get("pay_wallets")),
                    credit_wallets: wallets(item.get("credit_wallets")),
                })
                .collect()
        })
        .unwrap_or_default();

    let peers = document
        .get("peers")
        .and_then(|value| value.as_array())
        .map(|items| {
            items
                .iter()
                .filter_map(|item| {
                    let peer_id = json_str(item.get("peer_id"));
                    if peer_id.is_empty() {
                        return None;
                    }
                    Some((
                        peer_id,
                        (json_f64(Some(item), "bonus"), json_f64(Some(item), "score_term")),
                    ))
                })
                .collect()
        })
        .unwrap_or_default();

    Ok(NodeDonations {
        ledgers,
        donation_weight: json_f64(Some(&document), "donation_weight"),
        peers,
        warnings: document
            .get("warnings")
            .and_then(|value| value.as_array())
            .map(|items| items.iter().map(|item| json_str(Some(item))).collect())
            .unwrap_or_default(),
        // Present even on an empty report: it is what separates "read, and this node
        // donates nothing" from "not read yet".
        read_at: document.get("read_at").and_then(|value| value.as_i64()),
        error: String::new(),
    })
}

fn json_str(value: Option<&serde_json::Value>) -> String {
    value
        .and_then(|value| value.as_str())
        .unwrap_or_default()
        .to_string()
}

fn json_f64(value: Option<&serde_json::Value>, key: &str) -> f64 {
    value
        .and_then(|value| value.get(key))
        .and_then(|value| value.as_f64())
        .unwrap_or(0.0)
}

fn json_u128(value: Option<&serde_json::Value>) -> u128 {
    value
        .and_then(|value| value.as_u64())
        .map(u128::from)
        .unwrap_or(0)
}

/// How many rows of history a detail card asks for. Enough to read a pattern, few
/// enough that the card cannot push the table it belongs to off a short terminal.
pub(crate) const DETAIL_ROWS: usize = 8;

/// A service's score and the events behind it. Scored by `service_id`, so this is the
/// history of every instance of it that ever ran here, not of the one running now.
fn get_service_detail(database: &Path, service_id: &str) -> SqlResult<ServiceDetail> {
    let connection = Connection::open(database)?;
    let score = connection
        .query_row(
            "SELECT reputation_score FROM service_reputation WHERE service_id = ?1",
            [service_id],
            |row| row.get::<_, i64>(0),
        )
        .optional()?;
    Ok(ServiceDetail {
        service_id: service_id.to_string(),
        score,
        events: get_reputation_events(&connection, "service", service_id)?,
    })
}

/// Payment rows for one counterparty, newest first.
///
/// `column` is the caller's choice of `peer_id` or `account_id` and is interpolated,
/// which is safe only because both are literals in this file — the *value* is bound.
pub(crate) fn get_payments(connection: &Connection, column: &str, id: &str) -> SqlResult<Vec<PaymentRow>> {
    let mut statement = connection.prepare(&format!(
        "SELECT created_at, amount_mu, status, COALESCE(tx_id, ''), COALESCE(deposit_token, '')
         FROM payments WHERE {column} = ?1 ORDER BY created_at DESC, id DESC LIMIT {DETAIL_ROWS}"
    ))?;
    let payments = statement
        .query_map([id], |row| {
            Ok(PaymentRow {
                created_at: row.get(0)?,
                amount: row.get::<_, String>(1)?,
                status: row.get(2)?,
                tx_id: row.get(3)?,
                deposit_token: row.get(4)?,
            })
        })?
        .collect();
    payments
}

/// Reputation events for one subject, newest first.
pub(crate) fn get_reputation_events(
    connection: &Connection,
    kind: &str,
    id: &str,
) -> SqlResult<Vec<ReputationEvent>> {
    let mut statement = connection.prepare(
        "SELECT created_at, amount, reason, score_after
         FROM reputation_events
         WHERE subject_kind = ?1 AND subject_id = ?2
         ORDER BY created_at DESC, id DESC LIMIT ?3",
    )?;
    let events = statement
        .query_map(rusqlite::params![kind, id, DETAIL_ROWS as i64], |row| {
            Ok(ReputationEvent {
                created_at: row.get(0)?,
                amount: row.get(1)?,
                reason: row.get(2)?,
                score_after: row.get(3)?,
            })
        })?
        .collect();
    events
}

fn get_instances(
    paths: &Paths,
    service_names: &HashMap<String, String>,
) -> SqlResult<Vec<Instance>> {
    let connection = Connection::open(&paths.database)?;
    // The burn-rate columns live in `instance_consumption`, LEFT JOINed so an instance
    // with no samples yet reads NULL (→ `—`) rather than a fabricated 0. The table is
    // created by the node's migration on first run; guard for the case where the TUI
    // opens a database the node has never migrated, so a fresh DB still lists instances.
    let has_consumption = table_exists(&connection, "instance_consumption");
    // `launched_at` arrived after this table did, and the TUI opens whatever database
    // is on disk -- including one the running node has not migrated yet. Selecting a
    // column that is not there fails at `prepare` and takes the whole list with it,
    // which is precisely how the Peers page came to show nobody.
    let has_launched_at = column_exists(&connection, "local_instances", "launched_at");
    let age = if has_launched_at {
        "CAST(strftime('%s','now') AS INTEGER) - CAST(strftime('%s', li.launched_at) AS INTEGER)"
    } else {
        "NULL"
    };
    // A dead instance has its own page (`dead.rs`). Same guard as above: a database
    // the node has not migrated has no `killed_at`, and then every row is alive.
    let alive = if column_exists(&connection, "local_instances", "killed_at") {
        " WHERE li.killed_at IS NULL"
    } else {
        ""
    };
    // The suspension and the revives (issue #594), with the same guard: each column
    // that is not there yet reads as an instance that runs and was never revived.
    let optional = |column: &str, missing: &str| -> String {
        if column_exists(&connection, "local_instances", column) {
            format!("li.{column}")
        } else {
            missing.to_string()
        }
    };
    let revived_ago = if column_exists(&connection, "local_instances", "last_revived_at") {
        "CAST(strftime('%s','now') AS INTEGER) - CAST(strftime('%s', li.last_revived_at) AS INTEGER)"
            .to_string()
    } else {
        "NULL".to_string()
    };
    let revive_columns = format!(
        "{}, {}, {}, {}, {revived_ago}",
        optional("suspended_at", "NULL"),
        optional("suspended_reason", "NULL"),
        optional("revive_count", "0"),
        optional("last_revive_reason", "NULL"),
    );
    let base = format!(
        "SELECT li.id, li.name, li.ip, li.balance_mu, li.service_id, li.mem_limit,
                li.disk_space, li.virtualizer, li.father_id, li.cpu_period, li.cpu_quota,
                {age}, {revive_columns}"
    );
    // What the node told the client about closing time (issue #344). Put after every
    // other column, so the positions that the rest of this query reads do not move.
    let suspended_epoch = if column_exists(&connection, "local_instances", "suspended_at") {
        "CAST(strftime('%s', li.suspended_at) AS INTEGER)".to_string()
    } else {
        "NULL".to_string()
    };
    let closing_columns = format!(
        "{}, {}, {suspended_epoch}",
        optional("launch_on_close", "NULL"),
        optional("launch_closes_at", "NULL"),
    );
    let closing_at = if has_consumption { 20 } else { 17 };
    let sql = if has_consumption {
        format!(
            "{base}, ic.mu_per_second, ic.sample_count,
                CAST(strftime('%s','now') AS INTEGER) - CAST(strftime('%s', ic.last_refresh) AS INTEGER),
                {closing_columns}
             FROM local_instances li
             LEFT JOIN instance_consumption ic ON ic.instance_id = li.id{alive}"
        )
    } else {
        format!("{base}, {closing_columns} FROM local_instances li{alive}")
    };
    let mut statement = connection.prepare(&sql)?;
    let mut instances: Vec<Instance> = statement
        .query_map([], |row| {
            let id: String = row.get(0)?;
            let service_id: String = row.get::<_, Option<String>>(4)?.unwrap_or_default();
            let service = service_names
                .get(&service_id)
                .cloned()
                .unwrap_or_else(|| shorten(&service_id, 18));
            let cpu_period: Option<i64> = row.get(9)?;
            let cpu_quota: Option<i64> = row.get(10)?;
            let cgroup = instance_cgroup_dir(paths, &id);
            // The persisted CFS pair from the `local_instances` row is the source of
            // truth (PR #251 makes both the launch and hotplug paths write the *resolved*
            // period/quota there), and it is the only answer for delegated instances,
            // which have no local cgroup. `read_cpu_max_allowance` stays as a defensive
            // fallback for a row written before #251 that still holds `0 / 0`.
            let vcpus = vcpu_allowance(cpu_period, cpu_quota)
                .or_else(|| read_cpu_max_allowance(&cgroup.join("cpu.max")));
            // Burn-rate columns are only present when the join ran; a per-second
            // average scales to per-minute / per-hour, and all four fields stay `None`
            // when the instance has no consumption row yet.
            let mu_per_second: Option<f64> = if has_consumption { row.get(17)? } else { None };
            let consumption_samples: Option<i64> = if has_consumption { row.get(18)? } else { None };
            let consumption_age_secs: Option<i64> = if has_consumption { row.get(19)? } else { None };
            let suspended_at: Option<String> = row.get(12)?;
            let revive = InstanceRevive {
                suspended: suspended_at
                    .map(|_| row.get::<_, Option<String>>(13).ok().flatten().unwrap_or_default()),
                count: row.get::<_, Option<i64>>(14)?.unwrap_or(0).max(0) as u64,
                last_reason: row.get(15)?,
                last_age_secs: row.get::<_, Option<i64>>(16)?.filter(|secs| *secs >= 0),
                on_close: row.get(closing_at)?,
                closes_at: row.get(closing_at + 1)?,
                suspended_epoch: row.get(closing_at + 2)?,
            };
            // Negative when the row's clock is ahead of ours (a database copied off
            // another machine); dropped rather than shown, since "started in the
            // future" is not an age.
            let age_secs: Option<i64> = row.get::<_, Option<i64>>(11)?.filter(|secs| *secs >= 0);
            Ok(Instance {
                age_secs: age_secs.map(|secs| secs as f64),
                // Resolved after the query, against the lists the page already holds.
                client: InstanceClient::None,
                usage: read_instance_usage(&cgroup, &id),
                vcpus,
                id,
                name: row.get::<_, Option<String>>(1)?.unwrap_or_default(),
                ip: row.get::<_, Option<String>>(2)?.unwrap_or_default(),
                balance: row.get::<_, String>(3)?,
                service,
                memory_limit: row.get::<_, Option<u64>>(5)?.unwrap_or(0),
                disk_limit: row.get::<_, Option<u64>>(6)?.unwrap_or(0),
                virtualizer: row
                    .get::<_, Option<String>>(7)?
                    .unwrap_or_else(|| "ch".to_string()),
                location: "local".to_string(),
                father_id: row.get::<_, Option<String>>(8)?.unwrap_or_default(),
                mu_per_minute: mu_per_second.map(|rate| rate * 60.0),
                mu_per_hour: mu_per_second.map(|rate| rate * 3600.0),
                consumption_samples: consumption_samples.map(|count| count as u64),
                consumption_age_secs: consumption_age_secs.map(|secs| secs as f64),
                energy_watts: None,
                energy_share: None,
                revive,
            })
        })?
        .collect::<SqlResult<Vec<_>>>()?;

    let energy = get_instance_energy_map(&connection);
    for instance in &mut instances {
        if let Some((watts, share)) = energy.get(&instance.id) {
            instance.energy_watts = Some(*watts);
            instance.energy_share = Some(*share);
        }
    }

    // Delegated (remote) instances live on other peers. The table carries no
    // balance / memory / disk columns, and a remote balance needs an async gRPC call
    // (see manager/metrics.py __get_metrics_external) that would block the UI.
    // We therefore surface them here with placeholders ("—") and location set
    // to the owning peer id, without any blocking network round-trip.
    let remote = get_delegated_instances(&connection, service_names)?;
    instances.extend(remote);
    resolve_instance_clients(&connection, &mut instances);
    Ok(instances)
}

/// Fill in each instance's [`InstanceClient`] from what its `father_id` turns out
/// to be.
///
/// The column holds three different things -- a client id, another instance's id,
/// and a dev-client id -- and they are indistinguishable by eye, which is why the
/// page could group by parentage without ever saying whose work any of it was
/// (issue #414). Resolved on read rather than stored: the interesting case is a
/// requester that no longer exists, and a stored label would still name it.
///
/// One query for the client ids, matched against the instance ids already in hand,
/// so this costs a single extra statement for the whole page rather than one per row.
fn resolve_instance_clients(connection: &Connection, instances: &mut [Instance]) {
    let known_instances: HashSet<String> =
        instances.iter().map(|instance| instance.id.clone()).collect();
    let mut clients: HashSet<String> = HashSet::new();
    if table_exists(connection, "clients") {
        if let Ok(mut statement) = connection.prepare("SELECT id FROM clients") {
            if let Ok(rows) = statement.query_map([], |row| row.get::<_, String>(0)) {
                clients.extend(rows.filter_map(Result::ok));
            }
        }
    }

    for instance in instances.iter_mut() {
        let father = instance.father_id.trim();
        // `None` is what the Python side writes for "no parent" (see instances.py),
        // so it is a spelling of absence rather than an id.
        instance.client = if father.is_empty() || father == "None" {
            InstanceClient::None
        } else if is_dev_client_id(father) {
            InstanceClient::Dev(father.to_string())
        } else if known_instances.contains(father) {
            InstanceClient::Instance(father.to_string())
        } else if clients.contains(father) {
            InstanceClient::Client(father.to_string())
        } else {
            InstanceClient::Unknown(father.to_string())
        };
    }
}

/// Whether an id names one of this node's own dev clients.
///
/// Prefix only: the Python
/// side also checks the clients table, because there it is deciding whether to grant
/// a privilege on the strength of an id that arrived over the wire. This decides
/// what word to print, and a dev client that has expired out of the table is still
/// what launched the instance -- calling it "unknown" would lose the one fact the
/// row has.
fn is_dev_client_id(id: &str) -> bool {
    id.starts_with("dev-")
}

fn get_delegated_instances(
    connection: &Connection,
    service_names: &HashMap<String, String>,
) -> SqlResult<Vec<Instance>> {
    // A database the node has not migrated may not have this table at all, and
    // querying it then fails at `prepare` -- which would take the *local* instances
    // down with it, since they are collected in the same call.
    if !table_exists(connection, "delegated_instances") {
        return Ok(Vec::new());
    }
    let has_launched_at = column_exists(connection, "delegated_instances", "launched_at");
    let age = if has_launched_at {
        "CAST(strftime('%s','now') AS INTEGER) - CAST(strftime('%s', launched_at) AS INTEGER)"
    } else {
        "NULL"
    };
    let alive = if column_exists(connection, "delegated_instances", "killed_at") {
        " WHERE killed_at IS NULL"
    } else {
        ""
    };
    let suspended = if column_exists(connection, "delegated_instances", "suspended_at") {
        "suspended_at"
    } else {
        "NULL"
    };
    let mut statement = connection.prepare(&format!(
        "SELECT id, peer_id, service_id, father_id, {age}, {suspended} FROM delegated_instances{alive}"
    ))?;
    let instances = statement
        .query_map([], |row| {
            let id: String = row.get::<_, Option<String>>(0)?.unwrap_or_default();
            let peer_id: String = row.get::<_, Option<String>>(1)?.unwrap_or_default();
            let service_id: String = row.get::<_, Option<String>>(2)?.unwrap_or_default();
            let service = service_names
                .get(&service_id)
                .cloned()
                .unwrap_or_else(|| shorten(&service_id, 18));
            let location = if peer_id.is_empty() {
                "remote".to_string()
            } else {
                peer_id
            };
            let age_secs: Option<i64> = row.get::<_, Option<i64>>(4)?.filter(|secs| *secs >= 0);
            let suspended_at: Option<String> = row.get(5)?;
            Ok(Instance {
                id,
                name: String::new(),
                ip: String::new(),
                balance: "—".to_string(),
                service,
                // When *this node* delegated it, which is the fact it holds. The
                // instance's own uptime is the owning peer's to report.
                age_secs: age_secs.map(|secs| secs as f64),
                client: InstanceClient::None,
                // A delegated instance runs inside another peer: there is no local
                // cgroup and no local tap to read, so every live figure stays unset
                // and the UI shows "—" rather than a fabricated zero.
                usage: InstanceUsage::default(),
                vcpus: None,
                memory_limit: 0,
                disk_limit: 0,
                virtualizer: "remote".to_string(),
                location,
                father_id: row.get::<_, Option<String>>(3)?.unwrap_or_default(),
                // A delegated instance is charged on the owning peer, so there is no
                // local consumption row to read and no rate to show — reading it would
                // mean the same blocking gRPC round-trip already ruled out for balance.
                mu_per_minute: None,
                mu_per_hour: None,
                consumption_samples: None,
                consumption_age_secs: None,
                energy_watts: None,
                energy_share: None,
                // Suspended on the peer that runs it (issue #594): this node charges
                // nothing for it until the peer runs it again.
                revive: InstanceRevive {
                    suspended: suspended_at.map(|_| "on the peer".to_string()),
                    ..InstanceRevive::default()
                },
            })
        })?
        .collect();
    instances
}

fn get_instance_energy_map(connection: &Connection) -> HashMap<String, (f64, f64)> {
    let mut out = HashMap::new();
    if !table_exists(connection, "instance_energy") {
        return out;
    }
    let Ok(mut statement) = connection.prepare(
        "SELECT instance_id, watts, share FROM instance_energy",
    ) else {
        return out;
    };
    if let Ok(rows) = statement.query_map([], |row| {
        Ok((
            row.get::<_, String>(0)?,
            row.get::<_, f64>(1)?,
            row.get::<_, f64>(2)?,
        ))
    }) {
        for row in rows.flatten() {
            out.insert(row.0, (row.1, row.2));
        }
    }
    out
}

fn get_node_energy(paths: &Paths) -> NodeEnergy {
    let Ok(connection) = Connection::open(&paths.database) else {
        return NodeEnergy::default();
    };
    if !table_exists(&connection, "energy_consumption") {
        return NodeEnergy::default();
    }
    connection
        .query_row(
            "SELECT watts, price_per_kwh, currency, backend, is_floor
             FROM energy_consumption ORDER BY id DESC LIMIT 1",
            [],
            |row| {
                Ok(NodeEnergy {
                    watts: row.get(0)?,
                    price_per_kwh: row.get::<_, Option<f64>>(1)?.unwrap_or(0.0),
                    currency: row.get::<_, Option<String>>(2)?.unwrap_or_default(),
                    backend: row.get::<_, Option<String>>(3)?.unwrap_or_default(),
                    is_floor: row.get::<_, Option<i64>>(4)?.unwrap_or(0) != 0,
                })
            },
        )
        .unwrap_or_default()
}

/// `energy_consumption` folded into local hours over the last `hours` (issue #442).
///
/// Grouped by local hour rather than read raw: at the default 60s sample interval a
/// raw read would be a row per minute, which is both far more than a terminal's
/// width can show and finer than "when did this spike" needs. `timestamp` is stored
/// as SQLite's `CURRENT_TIMESTAMP` (UTC), so the bucket key and the window bound
/// convert or compare in UTC deliberately -- comparing a UTC column against a
/// `'localtime'`-shifted bound the way `get_demand_by_hour` compares
/// `demand_history.hour` (already local text) would silently miss or double-count
/// samples near a UTC offset boundary.
fn get_energy_series(database: &Path, hours: u16) -> SqlResult<EnergySeries> {
    let connection = Connection::open(database)?;
    if !table_exists(&connection, "energy_consumption") {
        return Ok(EnergySeries::default());
    }
    let mut statement = connection.prepare(
        "SELECT strftime('%Y-%m-%dT%H', timestamp, 'localtime'),
                MAX(watts),
                SUM(energy_joules),
                SUM(energy_joules / 3.6e6 * price_per_kwh)
         FROM energy_consumption
         WHERE timestamp >= datetime('now', ?1)
         GROUP BY 1
         ORDER BY 1 ASC",
    )?;
    let rows = statement.query_map([format!("-{hours} hours")], |row| {
        Ok((
            row.get::<_, String>(0)?,
            row.get::<_, Option<f64>>(1)?.unwrap_or(0.0),
            row.get::<_, Option<f64>>(2)?.unwrap_or(0.0),
            row.get::<_, Option<f64>>(3)?.unwrap_or(0.0),
        ))
    })?;

    let mut series = EnergySeries::default();
    for row in rows {
        let (key, peak_watts, joules, cost) = row?;
        series.keys.push(key);
        series.buckets.push(EnergyBucket {
            peak_watts,
            joules,
            cost,
        });
    }
    Ok(series)
}

/// Whether a table exists, so a query can degrade gracefully against a database the
/// node has not migrated yet (e.g. a brand-new install the TUI opens first).
pub(crate) fn table_exists(connection: &Connection, name: &str) -> bool {
    connection
        .query_row(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?1",
            [name],
            |_| Ok(()),
        )
        .is_ok()
}

/// Whether `table` has a `column`, so a query can leave out one this database has
/// not been migrated for.
///
/// The TUI opens whatever file is on disk, which may predate a column the node now
/// writes. Selecting a missing column fails at `prepare` and empties the whole list;
/// a page that silently shows nothing is the failure mode issue #414 was about.
///
/// `PRAGMA table_info` cannot be parameterised, so the name is interpolated -- every
/// caller passes a literal from this file.
pub(crate) fn column_exists(connection: &Connection, table: &str, column: &str) -> bool {
    let Ok(mut statement) = connection.prepare(&format!("PRAGMA table_info({table})")) else {
        return false;
    };
    statement
        .query_map([], |row| row.get::<_, String>(1))
        .map(|rows| rows.filter_map(Result::ok).any(|name| name == column))
        .unwrap_or(false)
}

fn get_services(paths: &Paths) -> Result<Vec<Service>, io::Error> {
    let mut services = Vec::new();
    let entries = match fs::read_dir(&paths.registry) {
        Ok(entries) => entries,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(services),
        Err(error) => return Err(error),
    };
    let catalogue = catalogue_blocks(&paths.database).unwrap_or_default();
    for entry in entries {
        let entry = entry?;
        let id = entry.file_name().to_string_lossy().into_owned();
        // The node uses these names while it stores a service (STAGING_PREFIX in
        // src/utils/partial_service.py).
        if id.starts_with(".tmp-") {
            continue;
        }
        let tag = read_service_tag(&paths.metadata.join(&id)).unwrap_or_else(|| "—".to_string());
        let size_bytes = path_size(&entry.path()).unwrap_or(0);
        let total_size_bytes = service_total_size(&entry.path(), &paths.blocks, &catalogue);
        services.push(Service {
            id,
            tag,
            size_bytes,
            total_size_bytes,
        });
    }
    services.sort_by(|left, right| left.tag.cmp(&right.tag).then(left.id.cmp(&right.id)));
    Ok(services)
}

fn read_service_tag(path: &Path) -> Option<String> {
    let mut bytes = Vec::new();
    File::open(path).ok()?.read_to_end(&mut bytes).ok()?;
    let metadata = registry::Metadata::decode(&*bytes).ok()?;
    metadata.hashtag?.tag.first().cloned()
}

/// The file a configuration change is staged in while the node cannot be restarted.
///
/// Beside config.yaml. The node swaps it in when it starts (`apply_pending_config`
/// in src/commands/config_edit.py), keeps the old config.yaml as a timestamped
/// backup, and deletes this file.
pub(crate) const PENDING_CONFIG_FILE: &str = "config.pending.yaml";

pub(crate) fn pending_config_path(config: &Path) -> PathBuf {
    config.with_file_name(PENDING_CONFIG_FILE)
}

/// The configuration the operator has asked for: the staged file when there is one,
/// otherwise config.yaml. Every editor reads this, so a second edit builds on the
/// first instead of on the file the node still runs on.
fn read_effective_yaml(config: &Path) -> Result<Value, String> {
    let pending = pending_config_path(config);
    if pending.is_file() {
        read_yaml(&pending)
    } else {
        read_yaml(config)
    }
}

/// Every entry of the effective configuration, each marked when it differs from
/// the config the node runs on.
pub(crate) fn get_config_entries(path: &Path) -> Result<Vec<ConfigEntry>, String> {
    let document = read_effective_yaml(path)?;
    let mut entries = Vec::new();
    flatten_yaml(&document, &mut Vec::new(), &mut entries);
    if pending_config_path(path).is_file() {
        if let Ok(running) = read_yaml(path) {
            let mut before = Vec::new();
            flatten_yaml(&running, &mut Vec::new(), &mut before);
            let before: HashMap<String, String> = before
                .into_iter()
                .map(|entry| (entry.path, entry.value))
                .collect();
            for entry in &mut entries {
                match before.get(&entry.path) {
                    Some(value) if *value == entry.value => {}
                    Some(value) => entry.running = Some(value.clone()),
                    None => entry.running = Some("unset".to_string()),
                }
            }
        }
    }
    Ok(entries)
}

/// How many values of the staged configuration differ from the running one.
pub fn pending_change_count(entries: &[ConfigEntry]) -> usize {
    entries.iter().filter(|entry| entry.running.is_some()).count()
}

fn flatten_yaml(value: &Value, path: &mut Vec<ConfigPathSegment>, entries: &mut Vec<ConfigEntry>) {
    match value {
        Value::Mapping(mapping) if !mapping.is_empty() => {
            for (key, child) in mapping {
                let key = key
                    .as_str()
                    .map(ToString::to_string)
                    .unwrap_or_else(|| yaml_value(key));
                path.push(ConfigPathSegment::Key(key));
                flatten_yaml(child, path, entries);
                path.pop();
            }
        }
        Value::Sequence(sequence) if !sequence.is_empty() => {
            for (index, child) in sequence.iter().enumerate() {
                path.push(ConfigPathSegment::Index(index));
                flatten_yaml(child, path, entries);
                path.pop();
            }
        }
        _ => {
            let display_path = config_path_display(path);
            entries.push(ConfigEntry {
                secret: is_secret_path(&display_path),
                path: display_path,
                path_segments: path.clone(),
                value: yaml_value(value),
                edit_value: yaml_edit_value(value),
                value_type: yaml_type(value).to_string(),
                running: None,
            });
        }
    }
}

fn yaml_value(value: &Value) -> String {
    match value {
        Value::Null => "null".to_string(),
        Value::Bool(value) => value.to_string(),
        Value::Number(value) => value.to_string(),
        Value::String(value) => value.clone(),
        Value::Sequence(value) if value.is_empty() => "[]".to_string(),
        Value::Mapping(value) if value.is_empty() => "{}".to_string(),
        _ => serde_yaml::to_string(value)
            .unwrap_or_else(|_| "<unprintable>".to_string())
            .trim()
            .to_string(),
    }
}

/// The value at `path` in a parsed document, or `None` when the key is absent.
fn value_at<'a>(document: &'a Value, path: &[ConfigPathSegment]) -> Option<&'a Value> {
    path.iter().try_fold(document, |value, segment| match segment {
        ConfigPathSegment::Key(key) => value.get(key.as_str()),
        ConfigPathSegment::Index(index) => value.get(*index),
    })
}

fn yaml_edit_value(value: &Value) -> String {
    serde_yaml::to_string(value)
        .unwrap_or_else(|_| yaml_value(value))
        .trim()
        .to_string()
}

/// Which editor widget a key gets: the closed value set some keys document, else
/// the widget for its YAML type. Shared by the All page and the cell levers, so
/// one key is edited the same way whichever page opened it.
fn infer_edit_kind(path: &str, value_type: &str) -> EditKind {
    if let Some(options) = known_enum_values(path) {
        return EditKind::Enum(options.iter().map(|value| value.to_string()).collect());
    }
    match value_type {
        "bool" => EditKind::Bool,
        "number" => EditKind::Number,
        _ => EditKind::Text,
    }
}

fn yaml_type(value: &Value) -> &'static str {
    match value {
        Value::Null => "null",
        Value::Bool(_) => "bool",
        Value::Number(_) => "number",
        Value::String(_) => "string",
        Value::Sequence(_) => "list",
        Value::Mapping(_) => "object",
        Value::Tagged(_) => "tagged",
    }
}

/// The tree-identifier token for a single path segment: the key itself, or a
/// bracketed index (`[1]`) for a sequence element. Joined across a path these
/// tokens form the `Vec<String>` identifier that `tui-tree-widget` keys the
/// tree's open/selected state by, and that maps a selection back to its entry.
pub(crate) fn segment_token(segment: &ConfigPathSegment) -> String {
    match segment {
        ConfigPathSegment::Key(key) => key.clone(),
        ConfigPathSegment::Index(index) => format!("[{index}]"),
    }
}

pub(crate) fn entry_tokens(entry: &ConfigEntry) -> Vec<String> {
    path_tokens(&entry.path_segments)
}

/// The tree identifier for a path, whether or not a leaf sits at the end of it.
pub(crate) fn path_tokens(path: &[ConfigPathSegment]) -> Vec<String> {
    path.iter().map(segment_token).collect()
}

fn config_path_display(path: &[ConfigPathSegment]) -> String {
    let mut output = String::new();
    for segment in path {
        match segment {
            ConfigPathSegment::Key(key) => {
                if !output.is_empty() {
                    output.push('.');
                }
                output.push_str(key);
            }
            ConfigPathSegment::Index(index) => output.push_str(&format!("[{index}]")),
        }
    }
    output
}

pub fn yq_path_expression(path: &[ConfigPathSegment]) -> String {
    let mut output = ".".to_string();
    for segment in path {
        match segment {
            ConfigPathSegment::Key(key) => {
                let quoted = serde_json::to_string(key).expect("JSON string serialization");
                output.push_str(&format!("[{quoted}]"));
            }
            ConfigPathSegment::Index(index) => output.push_str(&format!("[{index}]")),
        }
    }
    output
}

fn is_secret_path(path: &str) -> bool {
    let normalized = path.to_ascii_lowercase();
    if ["mnemonic", "password", "secret", "private_key", "api_key"]
        .iter()
        .any(|marker| normalized.contains(marker))
    {
        return true;
    }
    let leaf = normalized
        .rsplit(['.', ']'])
        .find(|part| !part.is_empty() && !part.chars().all(|character| character.is_ascii_digit()))
        .unwrap_or(&normalized)
        .trim_start_matches('[');
    leaf == "token" || leaf.ends_with("_token")
}

pub(crate) fn read_last_lines(path: &Path, count: usize) -> io::Result<Vec<String>> {
    read_last_matching(path, count, "")
}

/// The last `count` lines, out of the last 256 KiB of the file, that hold `needle`
/// (ignoring case). An empty `needle` keeps every line.
pub(crate) fn read_last_matching(path: &Path, count: usize, needle: &str) -> io::Result<Vec<String>> {
    const TAIL_BYTES: u64 = 256 * 1024;
    let needle = needle.to_lowercase();
    let mut file = File::open(path)?;
    let length = file.metadata()?.len();
    let offset = length.saturating_sub(TAIL_BYTES);
    file.seek(SeekFrom::Start(offset))?;
    let mut content = Vec::new();
    file.read_to_end(&mut content)?;
    let content = String::from_utf8_lossy(&content);
    let content = if offset > 0 {
        content.split_once('\n').map(|(_, rest)| rest).unwrap_or("")
    } else {
        &content
    };
    let mut lines = VecDeque::with_capacity(count);
    for line in content.lines() {
        if !needle.is_empty() && !line.to_lowercase().contains(&needle) {
            continue;
        }
        if lines.len() == count {
            lines.pop_front();
        }
        lines.push_back(line.to_string());
    }
    Ok(lines.into_iter().collect())
}

/// The name of the manifest inside a service's registry directory.
/// `METADATA_FILE_NAME` in `bee_rpc.utils`.
const SERVICE_MANIFEST: &str = "_.json";

/// The length of each block that the node reads from a file of `contract/descriptors/`,
/// by the id of the block. The block directory has no copy of these blocks.
///
/// The node writes the table `descriptor_block`
/// (`src/utils/descriptor_block_index.py`). As in its function `location`, a file with
/// another size or time than its row gives no block: the text can be different now.
fn catalogue_blocks(database: &Path) -> SqlResult<HashMap<String, u64>> {
    let connection = Connection::open(database)?;
    if !table_exists(&connection, "descriptor_block") {
        return Ok(HashMap::new());
    }
    let mut statement =
        connection.prepare("SELECT block_id, path, length, size, mtime_ns FROM descriptor_block")?;
    let mut rows = statement.query([])?;
    // A file has many texts, and it is examined one time.
    let mut files: HashMap<String, Option<(i64, i64)>> = HashMap::new();
    let mut lengths = HashMap::new();
    while let Some(row) = rows.next()? {
        let path: String = row.get(1)?;
        let stamp = (row.get::<_, i64>(3)?, row.get::<_, i64>(4)?);
        let found = *files.entry(path).or_insert_with_key(|path| {
            let metadata = fs::metadata(path).ok()?;
            let mtime_ns = metadata.mtime() * 1_000_000_000 + metadata.mtime_nsec();
            Some((metadata.len() as i64, mtime_ns))
        });
        if found == Some(stamp) {
            lengths.insert(row.get(0)?, row.get::<_, i64>(2)? as u64);
        }
    }
    Ok(lengths)
}

/// Everything a service weighs, its blocks included.
///
/// The registry directory holds the parts of a service that are unique to it; the
/// rest is content-addressed blocks under `main.BLOCKDIR`, shared with every other
/// service that references the same bytes. So the directory's own size is what this
/// service *adds* to the disk, and this is what it *is* -- and they can differ by
/// orders of magnitude for a service whose weight is one large shared layer.
///
/// Computed here rather than through `nodo`: the manifest is a small JSON file and
/// the blocks are `stat` calls, which is what this page already does for every other
/// figure it shows. A Python helper would mean an interpreter spawn per service on
/// every refresh, four times a second, to re-read files the TUI has open anyway.
///
/// Mirrors `bee_rpc.utils.getsize` as pinned (bee-rpc-over-grpc-py v0.0.2), which is
/// what `nodo services` prints (issue #438): an integer entry is a local part, a
/// list entry is `[block_id, ...]` and contributes the block's whole expansion
/// (`get_expanded_block_length`) -- a block file's full length, or for a multiblock
/// *directory* its own manifest measured the same way, to any depth. This used to
/// mirror an older `getsize` instead: it took 36 bytes of pointer off every block,
/// and read a directory block as the size of its directory entry, a few hundred
/// bytes standing in for however much the block holds.
///
/// A block that is not in the block directory can be a text of the catalogue, which
/// the node reads from its own file. `catalogue` has its length (`catalogue_blocks`).
///
/// `None` rather than a partial total when the manifest is unreadable, a block it
/// names is missing or a block contains itself -- a total quietly short by a 2 GiB
/// layer is worse than no total, because it reads as a real measurement.
fn service_total_size(
    service_dir: &Path,
    blocks: &Path,
    catalogue: &HashMap<String, u64>,
) -> Option<u64> {
    manifest_size(service_dir, blocks, catalogue, &mut Vec::new())
}

/// The expansion of the object whose `_.json` is in `dir`. `stack` is the chain of
/// directory blocks being measured, so one that names itself is a loop, not a hang;
/// a block referenced twice from one object is not a loop, and counts twice, as
/// `getsize` counts it.
fn manifest_size(
    dir: &Path,
    blocks: &Path,
    catalogue: &HashMap<String, u64>,
    stack: &mut Vec<String>,
) -> Option<u64> {
    let manifest = fs::read_to_string(dir.join(SERVICE_MANIFEST)).ok()?;
    let entries: Vec<serde_json::Value> = serde_json::from_str(&manifest).ok()?;
    let mut total: u64 = 0;
    for entry in entries {
        match entry {
            // A local part, named by its index in this directory.
            serde_json::Value::Number(index) => {
                let part = dir.join(index.to_string());
                total = total.checked_add(fs::metadata(part).ok()?.len())?;
            }
            // `[block_id, ...]`: content that lives in the shared block store.
            serde_json::Value::Array(items) => {
                let block_id = items.first()?.as_str()?;
                // A block id is a file name from a manifest this node wrote. Refuse
                // anything with a path separator in it rather than following it out
                // of the block directory.
                if block_id.is_empty() || block_id.contains('/') || block_id.contains('\\') {
                    return None;
                }
                let block = blocks.join(block_id);
                let length = match fs::metadata(&block) {
                    Err(_) => *catalogue.get(block_id)?,
                    Ok(metadata) if !metadata.is_dir() => metadata.len(),
                    Ok(_) => {
                        if stack.iter().any(|seen| seen == block_id) {
                            return None;
                        }
                        stack.push(block_id.to_string());
                        let length = manifest_size(&block, blocks, catalogue, stack);
                        stack.pop();
                        length?
                    }
                };
                total = total.checked_add(length)?;
            }
            _ => return None,
        }
    }
    Some(total)
}

fn path_size(path: &Path) -> io::Result<u64> {
    let metadata = fs::symlink_metadata(path)?;
    if metadata.is_file() {
        return Ok(metadata.len());
    }
    if !metadata.is_dir() {
        return Ok(0);
    }
    let mut total = 0;
    for entry in fs::read_dir(path)? {
        total += path_size(&entry?.path()).unwrap_or(0);
    }
    Ok(total)
}

fn disk_usage(storage: &Path) -> (u64, u64) {
    let disks = Disks::new_with_refreshed_list();
    disks
        .iter()
        .filter(|disk| storage.starts_with(disk.mount_point()))
        .max_by_key(|disk| disk.mount_point().as_os_str().len())
        .map(|disk| {
            let total = disk.total_space();
            (total.saturating_sub(disk.available_space()), total)
        })
        .unwrap_or((0, 0))
}

fn read_u64(path: &Path) -> Option<u64> {
    fs::read_to_string(path).ok()?.trim().parse().ok()
}

/// Where the CH virtualizer puts an instance's cgroup: `<CGROUPS_BASE_DIR>/nodo-ch/<id>`
/// (`ch/cgroups.py::_vm_cgroup_dir`). The base comes from config, so an operator who
/// moves it keeps working readings.
fn instance_cgroup_dir(paths: &Paths, instance_id: &str) -> PathBuf {
    paths.cgroups.join("nodo-ch").join(instance_id)
}

/// Where systemd puts `nodo.service`'s own cgroup: `<CGROUPS_BASE_DIR>/system.slice/
/// nodo.service`. The unit template (`bash/nodo.service.template`) sets no `Slice=`,
/// so a system-level unit lands under `system.slice` by systemd's own default --
/// nothing here needs a config key the way `nodo-ch` needed `CGROUPS_BASE_DIR`.
fn daemon_cgroup_dir(paths: &Paths) -> PathBuf {
    paths.cgroups.join("system.slice").join("nodo.service")
}

/// One sweep of an instance's live counters, read straight from cgroupfs and sysfs.
///
/// This is the TUI's port of what `nodo observe` samples per tick. `cgroup` is the
/// instance's leaf directory (`instance_cgroup_dir`) and the tap name is re-derived from
/// the id, so nothing here needs a catalogue column or any privilege beyond reading.
/// Every read is independently fallible and independently `None`: a leaf cgroup that
/// carries `cpu`/`memory` but no delegated `io` controller yields CPU and memory but no
/// disk figures, which is the common case on a real node rather than an error worth
/// reporting.
fn read_instance_usage(cgroup: &Path, instance_id: &str) -> InstanceUsage {
    let (disk_read_bytes, disk_write_bytes) = read_cgroup_io_bytes(&cgroup.join("io.stat"));
    let tap = tap_ifname_for_instance(instance_id);
    InstanceUsage {
        memory_current: read_u64(&cgroup.join("memory.current")),
        cpu_usage_usec: read_cgroup_keyed_u64(&cgroup.join("cpu.stat"), "usage_usec"),
        disk_read_bytes,
        disk_write_bytes,
        net_rx_bytes: read_net_counter(&tap, "rx_bytes"),
        net_tx_bytes: read_net_counter(&tap, "tx_bytes"),
        // Rates need a previous sample; `App::derive_instance_rates` fills them in.
        cpu_percent: None,
        net_rx_rate: None,
        net_tx_rate: None,
    }
}

/// Read one `key value` line out of a flat cgroup v2 stat file (`cpu.stat` and
/// friends). Mirrors `observe.py::_read_cgroup_cpu_usage_usec`.
fn read_cgroup_keyed_u64(path: &Path, key: &str) -> Option<u64> {
    let contents = fs::read_to_string(path).ok()?;
    contents.lines().find_map(|line| {
        let mut fields = line.split_whitespace();
        if fields.next()? != key {
            return None;
        }
        fields.next()?.parse().ok()
    })
}

/// A cgroup's working set: `memory.current` minus the `inactive_file` it reports in
/// `memory.stat`, the figure `docker stats` and cAdvisor show.
///
/// `memory.current` charges the page cache to whoever faulted it in, so a daemon that
/// has just read a few GiB of microVM rootfs images carries all of it -- a reading
/// that once put `nodo.service` at 29% of host RAM while its own anonymous memory was
/// 230 MiB. Inactive file pages are the first thing the kernel reclaims, so they are
/// not memory the cgroup is holding onto. A missing `memory.stat` (or key) subtracts
/// nothing rather than hiding the reading.
fn read_cgroup_memory_working_set(cgroup: &Path) -> Option<u64> {
    let current = read_u64(&cgroup.join("memory.current"))?;
    let inactive_file =
        read_cgroup_keyed_u64(&cgroup.join("memory.stat"), "inactive_file").unwrap_or(0);
    Some(current.saturating_sub(inactive_file))
}

/// Cumulative block-IO from cgroup v2 `io.stat`, summed over every backing device.
///
/// Each line is `MAJ:MIN key=value …` carrying `rbytes`/`wbytes`. A port of
/// `observability.py::_cgroup_io_snapshot`, including its central caveat: when the
/// file exists but names no counters, the answer is `None` rather than `(0, 0)` — the
/// `io` controller simply is not delegated to this leaf.
fn read_cgroup_io_bytes(path: &Path) -> (Option<u64>, Option<u64>) {
    let Ok(contents) = fs::read_to_string(path) else {
        return (None, None);
    };
    let mut read_total = 0u64;
    let mut write_total = 0u64;
    let mut saw_any = false;
    for field in contents
        .lines()
        .flat_map(|line| line.split_whitespace().skip(1))
    {
        let Some((key, value)) = field.split_once('=') else {
            continue;
        };
        let Ok(number) = value.parse::<u64>() else {
            continue;
        };
        match key {
            "rbytes" => {
                read_total = read_total.saturating_add(number);
                saw_any = true;
            }
            "wbytes" => {
                write_total = write_total.saturating_add(number);
                saw_any = true;
            }
            _ => {}
        }
    }
    if saw_any {
        (Some(read_total), Some(write_total))
    } else {
        (None, None)
    }
}

/// The host tap interface the CH virtualizer creates for `instance_id`: `tap` plus the
/// first 10 hex chars of its sha1. A pure re-derivation of
/// `ch/execute.py::_create_tap`, matching `observe.py::tap_ifname_for_instance`, so it
/// can never drift from the name the runtime actually programmed.
fn tap_ifname_for_instance(instance_id: &str) -> String {
    let digest = Sha1::digest(instance_id.as_bytes());
    let mut name = String::from("tap");
    for byte in digest.iter().take(5) {
        name.push_str(&format!("{byte:02x}"));
    }
    name
}

/// A `/sys/class/net/<ifname>/statistics/<counter>` reading, or `None` when the
/// interface is gone (delegated instance, non-`ch` virtualizer, VM already torn down).
fn read_net_counter(ifname: &str, counter: &str) -> Option<u64> {
    if ifname.is_empty() {
        return None;
    }
    read_u64(
        &PathBuf::from("/sys/class/net")
            .join(ifname)
            .join("statistics")
            .join(counter),
    )
}

/// The vCPU allowance the runtime actually programmed, read from the cgroup's `cpu.max`.
///
/// Since PR #251 the resolved pair is persisted to the `local_instances` row, so
/// `get_instances` trusts the row first. This read is a fallback for rows written
/// before #251 that still hold `0 / 0`; it has no answer for delegated instances,
/// which have no local cgroup.
///
/// The file is `"<quota|max> <period>"`. A literal `max` is unbounded, which reads
/// as `None` -- the same answer as an unreadable file, since neither gives a ceiling.
fn read_cpu_max_allowance(path: &Path) -> Option<f64> {
    let contents = fs::read_to_string(path).ok()?;
    let mut fields = contents.split_whitespace();
    let quota = fields.next()?;
    let period: f64 = fields.next()?.parse().ok()?;
    if quota == "max" || period <= 0.0 {
        return None;
    }
    let quota: f64 = quota.parse().ok()?;
    (quota > 0.0).then_some(quota / period)
}

/// vCPU allowance from a CFS pair, as the maintenance tick prices it: `quota / period`.
/// `None` when either half is missing or non-positive, i.e. the instance is unbounded.
fn vcpu_allowance(period: Option<i64>, quota: Option<i64>) -> Option<f64> {
    match (period, quota) {
        (Some(period), Some(quota)) if period > 0 && quota > 0 => {
            Some(quota as f64 / period as f64)
        }
        _ => None,
    }
}

/// A monotonic counter's per-second rate between two samples.
///
/// `None` — never `0` — whenever the delta cannot be trusted: an endpoint is missing,
/// the samples are too close together to measure, or the counter went *backwards*,
/// which means the cgroup was recreated (the instance restarted) and the two readings
/// belong to different lifetimes. Same guards as `observe.py::compute_cpu_percent`.
fn counter_rate(previous: Option<u64>, current: Option<u64>, elapsed_secs: f64) -> Option<f64> {
    let (previous, current) = (previous?, current?);
    if elapsed_secs <= 0.0 || current < previous {
        return None;
    }
    Some((current - previous) as f64 / elapsed_secs)
}

pub fn percent(used: u64, total: u64) -> u64 {
    if total == 0 {
        0
    } else {
        ((used as f64 / total as f64) * 100.0).round() as u64
    }
}

/// A byte count in binary units, one decimal. `format_bytes` in
/// src/commands/services.py is the same function, so `nodo services` and the
/// SERVICES table say the same size the same way (issue #438).
pub fn format_bytes(bytes: u64) -> String {
    const UNITS: [&str; 5] = ["B", "KiB", "MiB", "GiB", "TiB"];
    let mut value = bytes as f64;
    let mut unit = 0;
    while value >= 1024.0 && unit < UNITS.len() - 1 {
        value /= 1024.0;
        unit += 1;
    }
    if unit == 0 {
        format!("{bytes} {}", UNITS[unit])
    } else {
        format!("{value:.1} {}", UNITS[unit])
    }
}

/// `format_bytes` squeezed into a table cell: a single-letter unit and no space, so a
/// used/allocated pair (`412M / 1.0G`) fits where one `format_bytes` value used to.
/// The detail card keeps the spelled-out form.
pub fn format_bytes_compact(bytes: u64) -> String {
    const UNITS: [&str; 5] = ["B", "K", "M", "G", "T"];
    let mut value = bytes as f64;
    let mut unit = 0;
    while value >= 1024.0 && unit < UNITS.len() - 1 {
        value /= 1024.0;
        unit += 1;
    }
    if unit == 0 {
        format!("{bytes}B")
    } else if value < 10.0 {
        format!("{value:.1}{}", UNITS[unit])
    } else {
        format!("{value:.0}{}", UNITS[unit])
    }
}

/// A byte-per-second rate for a table cell, or `—` when there is no reading yet.
/// Deliberately unit-suffixed only in the header (`Net ↓/↑ B/s`) to save width.
pub fn format_rate_compact(rate: Option<f64>) -> String {
    match rate {
        Some(rate) if rate.is_finite() && rate >= 0.0 => format_bytes_compact(rate.round() as u64),
        _ => "—".to_string(),
    }
}

pub fn shorten(value: &str, max: usize) -> String {
    if value.chars().count() <= max {
        return value.to_string();
    }
    if max < 5 {
        return value.chars().take(max).collect();
    }
    let front = (max - 1) / 2;
    let back = max - front - 1;
    let start: String = value.chars().take(front).collect();
    let end: String = value
        .chars()
        .rev()
        .take(back)
        .collect::<String>()
        .chars()
        .rev()
        .collect();
    format!("{start}…{end}")
}

/// How many timestamped config backups to keep. The Python ConfigManager
/// (src/utils/config.py) prunes to the same count, so a node's backup directory
/// looks identical however the last write happened (issue #255).
const CONFIG_BACKUP_RETENTION: usize = 10;

/// Snapshot `config` to `config-<YYYYMMDDHHMMSS>-<nnnn>.yaml` beside it, then prune
/// to the newest `CONFIG_BACKUP_RETENTION`. UTC, so the name sorts the same in any
/// timezone and matches the Python path byte for byte.
///
/// The four random digits make it one snapshot per write rather than per second: two
/// writes in the same second would share a name, and the second would overwrite the
/// only record of the state a revert wants.
fn backup_config(config: &Path) -> io::Result<PathBuf> {
    let backup = config.with_file_name(format!(
        "config-{}-{:04}.yaml",
        utc_stamp(SystemTime::now()),
        backup_nonce(),
    ));
    fs::copy(config, &backup)?;
    keep_config_owner(config, &backup);
    prune_config_backups(config)?;
    Ok(backup)
}

/// Give `copy` the owner of `config` when this TUI runs under sudo.
///
/// `fs::copy` keeps the mode (0660) but not the owner, so a backup taken as root
/// would be root's and the installing user could no longer read it. Same rule as
/// `_match_config_file` in src/utils/config.py. Best effort: the backup exists
/// either way.
#[cfg(unix)]
fn keep_config_owner(config: &Path, copy: &Path) {
    use std::os::unix::fs::MetadataExt;
    if !is_root() {
        return;
    }
    if let Ok(meta) = fs::metadata(config) {
        let _ = std::os::unix::fs::chown(copy, Some(meta.uid()), Some(meta.gid()));
    }
}

#[cfg(not(unix))]
fn keep_config_owner(_config: &Path, _copy: &Path) {}

/// Four random digits for a backup filename.
///
/// `RandomState` is the std hasher seed: freshly keyed from the OS per instance, which
/// is exactly the entropy wanted here and the reason this needs no `rand` dependency
/// for four digits. Nothing about a backup name is security-sensitive -- it only has
/// to differ from its neighbour.
fn backup_nonce() -> u16 {
    use std::collections::hash_map::RandomState;
    use std::hash::{BuildHasher, Hasher};
    (RandomState::new().build_hasher().finish() % 10_000) as u16
}

/// Delete all but the newest `CONFIG_BACKUP_RETENTION` `config-<stamp>-<nnnn>.yaml`
/// files in `config`'s directory. A lexical sort is a time sort because the stamp is
/// zero-padded, so "keep the last N names" is "keep the N most recent"; the random
/// tail only orders backups that share a second, where there is no order to get right.
fn prune_config_backups(config: &Path) -> io::Result<()> {
    let dir = config.parent().filter(|p| !p.as_os_str().is_empty());
    let dir = dir.unwrap_or_else(|| Path::new("."));
    let mut backups: Vec<PathBuf> = fs::read_dir(dir)?
        .filter_map(|entry| entry.ok().map(|entry| entry.path()))
        .filter(|path| is_config_backup(path))
        .collect();
    if backups.len() <= CONFIG_BACKUP_RETENTION {
        return Ok(());
    }
    backups.sort();
    for stale in &backups[..backups.len() - CONFIG_BACKUP_RETENTION] {
        let _ = fs::remove_file(stale);
    }
    Ok(())
}

/// True for a `config-<14 digits>-<4 digits>.yaml` backup name, so pruning never
/// touches `config.yaml` itself or anything a user dropped in the directory.
fn is_config_backup(path: &Path) -> bool {
    let Some(name) = path.file_name().and_then(|name| name.to_str()) else {
        return false;
    };
    let Some(tail) = name
        .strip_prefix("config-")
        .and_then(|rest| rest.strip_suffix(".yaml"))
    else {
        return false;
    };
    let Some((stamp, nonce)) = tail.split_once('-') else {
        return false;
    };
    stamp.len() == 14
        && nonce.len() == 4
        && tail.bytes().all(|byte| byte.is_ascii_digit() || byte == b'-')
}

/// Format a `SystemTime` as `YYYYMMDDHHMMSS` in UTC, without pulling in a date
/// crate. Times before the epoch (a badly wrong clock) fall back to the epoch
/// rather than panicking -- a backup is never worth aborting a config write over.
fn utc_stamp(time: SystemTime) -> String {
    let secs = time.duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    let days = (secs / 86_400) as i64;
    let tod = secs % 86_400;
    let (year, month, day) = civil_from_days(days);
    format!(
        "{year:04}{month:02}{day:02}{:02}{:02}{:02}",
        tod / 3_600,
        (tod % 3_600) / 60,
        tod % 60,
    )
}

/// Format a Chat message's stored `ts` (Unix seconds) as `YYYY-MM-DD HH:MM:SS` UTC --
/// readable, unlike `utc_stamp`'s compact filename shape. A negative or otherwise
/// unreadable value (never written by this node, but this reads whatever a peer's
/// clock produced) falls back to the epoch rather than panicking.
pub(crate) fn format_unix_timestamp(seconds: i64) -> String {
    let seconds = seconds.max(0);
    let days = seconds.div_euclid(86_400);
    let tod = seconds.rem_euclid(86_400);
    let (year, month, day) = civil_from_days(days);
    format!(
        "{year:04}-{month:02}-{day:02} {:02}:{:02}:{:02}",
        tod / 3_600,
        (tod % 3_600) / 60,
        tod % 60,
    )
}

/// Days-since-epoch to (year, month, day), UTC. Howard Hinnant's `civil_from_days`
/// -- the same arithmetic every date library uses, small enough to inline rather
/// than take a dependency for six filename characters.
fn civil_from_days(z: i64) -> (i64, u32, u32) {
    let z = z + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64; // [0, 146096]
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365; // [0, 399]
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100); // [0, 365]
    let mp = (5 * doy + 2) / 153; // [0, 11]
    let day = (doy - (153 * mp + 2) / 5 + 1) as u32; // [1, 31]
    let month = if mp < 10 { mp + 3 } else { mp - 9 } as u32; // [1, 12]
    let year = yoe as i64 + era * 400 + if month <= 2 { 1 } else { 0 };
    (year, month, day)
}

#[cfg(test)]
mod tests {

    /// Mouse hit tests. Both retrace geometry the widgets do not expose, so they are
    /// pinned here: a wrong offset silently selects the neighbouring tab or row.
    mod mouse_geometry {
        use super::super::{
            group_at, page_at, visible_row_at, Page, PageGroup, Position, Rect, TAB_DIVIDER,
        };

        /// A row wide enough for every title in `titles`, with a column of slack past
        /// the last one.
        ///
        /// Derived from the titles rather than written down, so adding a group or a
        /// page cannot quietly turn "the column past the last tab" into "inside the
        /// last tab" and leave the tests below passing for the wrong reason.
        fn row(titles: &[&str], x_offset: u16) -> Rect {
            let widths: usize = titles.iter().map(|title| title.chars().count() + 2).sum();
            let dividers = TAB_DIVIDER.chars().count() * titles.len().saturating_sub(1);
            Rect {
                x: 0,
                y: 0,
                width: (x_offset as usize + widths + dividers + 1) as u16,
                height: 3,
            }
        }

        fn group_titles() -> Vec<&'static str> {
            PageGroup::ALL.iter().map(|group| group.title()).collect()
        }

        /// Every group label on the top row maps to its own group, with each label
        /// claiming exactly its own width. One wrong offset and a click opens the
        /// neighbouring group.
        #[test]
        fn every_group_label_maps_to_its_own_group() {
            let titles = group_titles();
            let bar = row(&titles, 1);
            let claimed: Vec<PageGroup> = (bar.x..bar.x + bar.width)
                .filter_map(|x| group_at(x, bar))
                .collect();
            let mut seen = claimed.clone();
            seen.dedup();
            assert_eq!(seen, PageGroup::ALL.to_vec());

            for (index, group) in PageGroup::ALL.iter().enumerate() {
                let width = claimed.iter().filter(|claim| *claim == group).count();
                assert_eq!(
                    width,
                    titles[index].chars().count() + 2,
                    "{group:?} claims the wrong number of columns"
                );
            }
        }

        /// And the same for the second row, for every group that draws one.
        #[test]
        fn every_page_title_maps_to_its_own_page() {
            for group in PageGroup::ALL {
                let pages = group.pages();
                if pages.len() <= 1 {
                    continue;
                }
                let titles: Vec<&str> = pages.iter().map(|page| page.title()).collect();
                let bar = row(&titles, 0);
                let claimed: Vec<Page> = (bar.x..bar.x + bar.width)
                    .filter_map(|x| page_at(x, bar, group))
                    .collect();
                let mut seen = claimed.clone();
                seen.dedup();
                assert_eq!(seen, pages, "{group:?}");

                for (index, page) in pages.iter().enumerate() {
                    let width = claimed.iter().filter(|claim| *claim == page).count();
                    assert_eq!(
                        width,
                        titles[index].chars().count() + 2,
                        "{page:?} claims the wrong number of columns"
                    );
                }
            }
        }

        /// A one-page group draws no second row, so nothing on that row can be hit.
        /// Returning a page here would mean a click on the page BELOW the tab bar
        /// silently changing tabs.
        #[test]
        fn a_single_page_group_answers_no_click_on_the_second_row() {
            let bar = row(&["OVERVIEW"], 0);

            for x in bar.x..bar.x + bar.width {
                assert_eq!(page_at(x, bar, PageGroup::Status), None, "column {x}");
            }
        }

        /// The order the issue asks for, read off the single source of truth.
        #[test]
        fn the_tabs_are_in_the_order_the_issue_asks_for() {
            assert_eq!(
                Page::ALL.to_vec(),
                vec![
                    Page::Overview,
                    Page::Instances,
                    Page::Tunnels,
                    Page::Dead,
                    Page::Services,
                    Page::Packs,
                    Page::Peers,
                    Page::Clients,
                    Page::Chat,
                    Page::Earnings,
                    Page::Ledger,
                    Page::Receipts,
                    Page::Claims,
                    Page::Logs,
                    Page::Cell,
                    Page::Pricing,
                    Page::Schedule,
                    Page::Energy,
                    Page::Config,
                    Page::Docs,
                    Page::Offer,
                ]
            );
        }

        #[test]
        fn clicks_outside_any_label_select_nothing() {
            let titles = group_titles();
            let bar = row(&titles, 1);
            assert_eq!(group_at(bar.x, bar), None, "left border");
            assert_eq!(
                group_at(bar.x + bar.width - 1, bar),
                None,
                "past the last label"
            );
        }

        #[test]
        fn rows_start_below_the_border_header_and_its_margin() {
            let table = Rect {
                x: 0,
                y: 4,
                width: 80,
                height: 10,
            };
            let at = |y| visible_row_at(Position::new(4, y), table);
            assert_eq!(at(4), None, "top border");
            assert_eq!(at(5), None, "header");
            assert_eq!(at(6), None, "the header's bottom margin");
            assert_eq!(at(7), Some(0), "first row");
            assert_eq!(at(12), Some(5), "last row");
            assert_eq!(at(13), None, "bottom border");
            assert_eq!(at(99), None, "below the table");
        }

        /// The hit test used to take only `y`, which made every table's clickable
        /// area the full width of the terminal. On PRICING that meant a click on a
        /// bar chart selected whatever price row shared its line -- the highlight
        /// moved somewhere the operator was not pointing, and `e` then edited it.
        #[test]
        fn a_click_beside_the_table_is_not_a_click_in_it() {
            let table = Rect {
                x: 40,
                y: 4,
                width: 30,
                height: 10,
            };
            let at = |x| visible_row_at(Position::new(x, 7), table);
            assert_eq!(at(40), Some(0), "the table's own left edge");
            assert_eq!(at(69), Some(0), "its right edge");
            assert_eq!(at(39), None, "one column to the left of it");
            assert_eq!(at(70), None, "one column to the right of it");
            assert_eq!(at(0), None, "the far side of the screen");
        }

        #[test]
        fn a_table_with_no_room_for_rows_has_none() {
            let squeezed = Rect {
                x: 0,
                y: 0,
                width: 80,
                height: 3,
            };
            assert_eq!(visible_row_at(Position::new(4, 2), squeezed), None);
            assert_eq!(
                visible_row_at(Position::new(0, 0), Rect::ZERO),
                None,
                "unrendered page"
            );
        }
    }

    /// Timestamped config.yaml backups + retention (issue #255). The prune is
    /// pinned on hand-made filenames rather than real writes so nothing here has to
    /// sleep a second per backup to get distinct UTC stamps.
    /// The cursor is two-dimensional: ←/→ walk the organelles, ↑/↓ the levers inside
    /// the one in focus. Getting that wrong makes a lever unreachable by keyboard.
    mod cell_navigation {
        use crate::app::{
            check_mnemonic_shape, config_path_display, configured_assets, is_mnemonic_path,
            parse_asset_fields, wallet_mnemonic_ledger, AssetRow, ConfigPathSegment, ASSET_FIELDS,
            wallet_replacement_lines, App, InputMode, LedgerWallet, Page, PendingAction,
        };
        use crate::cell::{LeverKind, LeverStatus, Organelle};

        fn on_cell_page() -> App {
            let mut app = App::default();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Cell)
                .unwrap();
            app
        }

        #[test]
        fn left_and_right_walk_the_organelles_and_wrap() {
            let mut app = on_cell_page();
            assert_eq!(app.cell.organelle(), Organelle::Channels);
            app.on_right();
            assert_eq!(app.cell.organelle(), Organelle::Ribosomes);
            app.on_left();
            app.on_left();
            assert_eq!(
                app.cell.organelle(),
                Organelle::ALL[Organelle::ALL.len() - 1],
                "stepping left off the first organelle wraps to the last"
            );
        }

        #[test]
        fn up_and_down_move_within_the_focused_organelle() {
            let mut app = on_cell_page();
            let first = app.cell.selected().unwrap().id;
            app.on_down();
            assert_ne!(app.cell.selected().unwrap().id, first);
            app.on_up();
            assert_eq!(app.cell.selected().unwrap().id, first);
        }

        /// Moving to an organelle with fewer levers than the cursor's current row
        /// must not leave the cursor pointing past the end of it.
        #[test]
        fn the_cursor_never_points_past_the_end_of_an_organelle() {
            let mut app = on_cell_page();
            for _ in 0..6 {
                app.on_down();
            }
            for index in 0..Organelle::ALL.len() {
                let _ = index;
                app.on_right();
                assert!(
                    app.cell.selected().is_some(),
                    "{} left the cursor on nothing",
                    app.cell.organelle().title()
                );
            }
        }

        /// A lever that points at another page navigates there rather than writing
        /// a second, cruder version of what that page already does properly.
        #[test]
        fn the_prices_lever_jumps_to_the_pricing_page() {
            let mut app = on_cell_page();
            while app.cell.organelle() != Organelle::Mitochondria {
                app.on_right();
            }
            app.cell.lever = Organelle::Mitochondria
                .levers()
                .iter()
                .position(|lever| matches!(lever.kind, LeverKind::Link(..)))
                .unwrap();
            app.toggle_selected_lever();
            assert_eq!(app.page(), Page::Pricing);
        }

        /// `e` on a lever with several keys used to answer with a read-only list
        /// ending in "Edit them one at a time on the CONFIG page" -- a row that told
        /// the operator exactly what it controlled and then declined to control it
        /// (issue #414). It now opens a picker over those same keys.
        #[test]
        fn a_multi_key_lever_offers_its_keys_instead_of_naming_another_page() {
            let mut app = on_cell_page();
            app.config_document = Some(
                serde_yaml::from_str(
                    "pricing:\n  RAM_MU_PER_GIB_HOUR: 1000000\n  CPU_MU_PER_VCPU_HOUR: 4000000\n",
                )
                .unwrap(),
            );
            while app.cell.organelle() != Organelle::Mitochondria {
                app.on_right();
            }
            app.cell.lever = Organelle::Mitochondria
                .levers()
                .iter()
                .position(|lever| lever.id == "prices")
                .unwrap();

            app.open_lever_editor();

            assert_eq!(app.input_mode, InputMode::PickLeverKey);
            assert!(
                app.lever_keys.contains(&"pricing.RAM_MU_PER_GIB_HOUR"),
                "{:?}",
                app.lever_keys
            );
            // Only keys that are actually in the file: a row for a key the document
            // does not have would open an editor on nothing.
            assert!(
                !app.lever_keys.contains(&"pricing.BUILD_MU"),
                "{:?}",
                app.lever_keys
            );
        }

        /// Picking one opens the ordinary value editor, on that key, by name -- the
        /// same editor with the same restart semantics as every other edit here.
        #[test]
        fn picking_a_key_opens_the_ordinary_editor_on_it() {
            let mut app = on_cell_page();
            app.config_document = Some(
                serde_yaml::from_str(
                    "pricing:\n  RAM_MU_PER_GIB_HOUR: 1000000\n  CPU_MU_PER_VCPU_HOUR: 4000000\n",
                )
                .unwrap(),
            );
            while app.cell.organelle() != Organelle::Mitochondria {
                app.on_right();
            }
            app.cell.lever = Organelle::Mitochondria
                .levers()
                .iter()
                .position(|lever| lever.id == "prices")
                .unwrap();
            app.open_lever_editor();
            let chosen = app.lever_keys[app.lever_key_index];

            app.submit_lever_key_selection();

            assert_eq!(app.input_mode, InputMode::EditConfig);
            assert!(app.input_title.contains(chosen), "{}", app.input_title);
            // Prefilled with what the file says, not blank: an editor that forgets
            // the current value makes every edit a retype.
            assert!(!app.input.is_empty(), "the editor opened empty");
            assert!(app.edit_config_path.is_some());
        }

        /// Enter still opens the page that edits the setting properly. The two are
        /// not in competition: the page is better at the whole setting, `e` reaches
        /// one key of it without leaving.
        #[test]
        fn enter_still_opens_the_page_that_owns_the_setting() {
            let mut app = on_cell_page();
            while app.cell.organelle() != Organelle::Mitochondria {
                app.on_right();
            }
            app.cell.lever = Organelle::Mitochondria
                .levers()
                .iter()
                .position(|lever| lever.id == "prices")
                .unwrap();

            app.toggle_selected_lever();

            assert_eq!(app.page(), Page::Pricing);
        }

        /// A lever whose only key is a list has nothing a value editor can open, and
        /// says so rather than offering a row that would refuse.
        #[test]
        fn a_lever_with_no_single_value_says_so_rather_than_offering_a_dead_row() {
            let mut app = on_cell_page();
            app.config_document = Some(
                serde_yaml::from_str(
                    "activity_window:\n  WINDOWS:\n    - START: '22:00'\n      END: '06:00'\n",
                )
                .unwrap(),
            );
            while app.cell.organelle() != Organelle::Wall {
                app.on_right();
            }
            app.cell.lever = Organelle::Wall
                .levers()
                .iter()
                .position(|lever| lever.id == "working-hours")
                .unwrap();

            app.open_lever_editor();

            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(
                app.status.contains("no single value"),
                "{}",
                app.status
            );
        }

        /// A change is never written on the keystroke that asks for it: the diff is
        /// shown first, and only y applies it.
        #[test]
        fn changing_a_lever_asks_before_it_writes() {
            let mut app = on_cell_page();
            app.config_document =
                Some(serde_yaml::from_str("client:\n  ACCEPT_NEW_DEPOSITS: false\n").unwrap());
            app.cell.lever = Organelle::Ribosomes
                .levers()
                .iter()
                .position(|lever| lever.id == "outside-work")
                .unwrap();
            app.on_right();
            assert_eq!(app.cell.organelle(), Organelle::Ribosomes);
            app.toggle_selected_lever();
            assert!(app.pending_action.is_some(), "the write is held pending");
            let details = app.details.expect("the diff is shown");
            let body = details.lines.join("\n");
            assert!(body.contains("client.ACCEPT_NEW_DEPOSITS"), "{body}");
            assert!(body.contains("1 of 1 key change"), "{body}");
            assert!(
                body.contains("restarted"),
                "the confirmation says the node is restarted: {body}"
            );
        }

        /// A lever whose position can break something says so in the confirmation,
        /// where it is read before the write rather than discovered after it. The
        /// service-egress case is the one that matters: "nothing" refuses this
        /// node's own core services too.
        #[test]
        fn a_dangerous_position_carries_its_warning_into_the_confirmation() {
            let mut app = on_cell_page();
            app.config_document = Some(
                serde_yaml::from_str(
                    "service_networks:\n  blacklist: []\n  whitelist: []\n",
                )
                .unwrap(),
            );
            app.cell.organelle = Organelle::ALL
                .iter()
                .position(|organelle| *organelle == Organelle::Immune)
                .unwrap();
            app.cell.lever = Organelle::Immune
                .levers()
                .iter()
                .position(|lever| lever.id == "service-egress")
                .unwrap();
            app.toggle_selected_lever();
            let body = app.details.expect("the diff is shown").lines.join("\n");
            assert!(body.contains("core services"), "no warning shown:\n{body}");
            assert!(body.contains("service_networks.blacklist"), "{body}");
            // Flow style, the way the catalogue and the editor write a list.
            assert!(body.contains("[\"*\"]"), "{body}");
        }

        fn nucleus_lever(app: &mut App, id: &str) {
            app.cell.organelle = Organelle::ALL
                .iter()
                .position(|organelle| *organelle == Organelle::Nucleus)
                .unwrap();
            app.cell.lever = Organelle::Nucleus
                .levers()
                .iter()
                .position(|lever| lever.id == id)
                .unwrap();
        }

        fn funded(ledger: &str, balance: Option<f64>, unit: &str) -> LedgerWallet {
            LedgerWallet {
                ledger: ledger.to_string(),
                address: format!("{ledger}-address"),
                balance,
                unit: unit.to_string(),
                cold_address: String::new(),
            }
        }

        /// Enter on a wallet mnemonic does not open the editor: it shows what
        /// replacing it leaves behind, and only `y` goes on.
        #[test]
        fn replacing_a_wallet_mnemonic_asks_before_the_editor_opens() {
            for (id, ledger) in [
                ("ergo-wallet-mnemonic", "ergo"),
                ("bitcoin-wallet-mnemonic", "bitcoin"),
            ] {
                let mut app = on_cell_page();
                app.config_document =
                    Some(serde_yaml::from_str("ledgers:\n  ergo: {}\n  bitcoin: {}\n").unwrap());
                nucleus_lever(&mut app, id);
                app.toggle_selected_lever();

                assert_eq!(app.input_mode, InputMode::ConfirmWrites, "{id}");
                let details = app.details.as_ref().expect("the alert is shown");
                assert!(details.title.contains("wallet"), "{}", details.title);
                assert!(
                    matches!(app.pending_action, Some(PendingAction::EditLever { .. })),
                    "{id}: nothing may be written by this"
                );
                assert!(app.edit_config_path.is_none(), "{id}: the editor opened early");
                let _ = ledger;
            }
        }

        #[tokio::test]
        async fn confirming_opens_the_secret_editor_empty_and_cancelling_does_not() {
            let mut app = on_cell_page();
            app.config_document =
                Some(serde_yaml::from_str("ledgers:\n  ergo:\n    WALLET_MNEMONIC: old words\n").unwrap());
            nucleus_lever(&mut app, "ergo-wallet-mnemonic");
            app.toggle_selected_lever();
            app.cancel_pending_writes();
            assert!(app.edit_config_path.is_none());
            assert_eq!(app.input_mode, InputMode::Normal);

            app.toggle_selected_lever();
            app.confirm_pending().await;
            assert_eq!(app.input_mode, InputMode::EditConfig);
            assert!(app.edit_config_secret);
            assert!(app.input.is_empty(), "the old mnemonic must not be on screen");
            assert_eq!(
                app.edit_config_path.as_ref().map(|path| config_path_display(path)),
                Some("ledgers.ergo.WALLET_MNEMONIC".to_string())
            );
        }

        /// Only the wallet mnemonics are held back. The cold wallet and the hot limit
        /// open straight into their editor, as before.
        #[test]
        fn other_nucleus_levers_still_open_their_editor_directly() {
            let mut app = on_cell_page();
            app.config_document = Some(
                serde_yaml::from_str("ledgers:\n  bitcoin:\n    payments:\n      COLD_WALLET: ''\n")
                    .unwrap(),
            );
            nucleus_lever(&mut app, "bitcoin-cold-wallet");
            app.toggle_selected_lever();
            assert_eq!(app.input_mode, InputMode::EditConfig);
            assert!(app.pending_action.is_none());
        }

        #[test]
        fn the_alert_says_what_the_wallet_holds() {
            let text = |wallets: &[LedgerWallet]| wallet_replacement_lines("ergo", wallets).join("\n");

            let funded_text = text(&[funded("ergo", Some(12.5), "ERG")]);
            assert!(funded_text.contains("holds 12.5 ERG"), "{funded_text}");
            assert!(funded_text.contains("ergo-address"), "{funded_text}");

            let empty_text = text(&[funded("ergo", Some(0.0), "ERG")]);
            assert!(empty_text.contains("holds nothing"), "{empty_text}");
            assert!(!empty_text.contains("holding funds"), "{empty_text}");

            // "I could not read it" is not "it is empty": both a wallet with no
            // balance and one `nodo info` did not report at all read as funded.
            for unreadable in [text(&[funded("ergo", None, "")]), text(&[])] {
                assert!(unreadable.contains("could not be read"), "{unreadable}");
                assert!(unreadable.contains("holding funds"), "{unreadable}");
            }
        }

        #[test]
        fn the_alert_reads_the_wallet_of_the_ledger_being_replaced() {
            let wallets = [funded("ergo", Some(3.0), "ERG"), funded("bitcoin", Some(0.5), "BTC")];
            let bitcoin = wallet_replacement_lines("bitcoin", &wallets).join("\n");
            assert!(bitcoin.contains("holds 0.5 BTC"), "{bitcoin}");
            assert!(!bitcoin.contains("ERG"), "{bitcoin}");
        }

        #[test]
        fn the_alert_warns_that_peers_may_already_know_the_address() {
            for ledger in ["ergo", "bitcoin"] {
                let body = wallet_replacement_lines(ledger, &[]).join("\n");
                assert!(body.contains("ANNOUNCED TO PEERS"), "{ledger}:\n{body}");
                assert!(body.contains("may already hold it"), "{ledger}:\n{body}");
            }
        }

        #[test]
        fn only_ergo_has_reputation_proofs_to_leave_behind() {
            assert!(wallet_replacement_lines("ergo", &[]).join("\n").contains("Reputation proofs"));
            assert!(!wallet_replacement_lines("bitcoin", &[]).join("\n").contains("Reputation"));
        }

        #[test]
        fn the_ledger_is_read_off_the_key_and_nothing_else_is_a_wallet() {
            assert_eq!(wallet_mnemonic_ledger("ledgers.ergo.WALLET_MNEMONIC"), Some("ergo"));
            assert_eq!(wallet_mnemonic_ledger("ledgers.bitcoin.WALLET_MNEMONIC"), Some("bitcoin"));
            for path in [
                "identity.MNEMONIC",
                "ledgers.bitcoin.payments.COLD_WALLET",
                "ledgers.ergo.payments.WALLET_MNEMONIC",
                "ledgers..WALLET_MNEMONIC",
            ] {
                assert_eq!(wallet_mnemonic_ledger(path), None, "{path}");
            }
        }

        #[test]
        fn a_mnemonic_is_checked_for_its_shape_before_it_is_written() {
            let twelve = "abandon ".repeat(11) + "about";
            assert!(check_mnemonic_shape(&twelve).is_ok());
            assert!(check_mnemonic_shape(&("abandon ".repeat(23) + "art")).is_ok());
            // Clearing it on purpose is how a fresh one is asked for.
            for clear in ["\"\"", "''", "auto"] {
                assert!(check_mnemonic_shape(clear).is_ok(), "{clear}");
            }
            assert!(check_mnemonic_shape(&"abandon ".repeat(11)).unwrap_err().contains("has 11"));
            assert!(check_mnemonic_shape("").is_err());
            let capital = twelve.replacen("abandon", "Abandon", 1);
            let message = check_mnemonic_shape(&capital).unwrap_err();
            assert!(message.contains("lowercase"), "{message}");
            // The offending word is not repeated whole: it is part of a secret.
            assert!(!message.contains("Abandon"), "{message}");
        }

        const TOKEN: &str = "003bd19d0187117f130b62e1bcab0939929ff5c7709f843c5c4dd158949285d0";

        fn sigusd() -> AssetRow {
            AssetRow {
                token_id: TOKEN.to_string(),
                symbol: "SigUSD".to_string(),
                unit_name: "sigusd".to_string(),
                decimals: "2".to_string(),
                mu_per_unit: "20000000".to_string(),
            }
        }

        fn fields(token_id: &str, symbol: &str, unit: &str, decimals: &str, rate: &str) -> [String; 5] {
            [token_id, symbol, unit, decimals, rate].map(str::to_string)
        }

        #[test]
        fn a_filled_form_becomes_an_asset() {
            let asset =
                parse_asset_fields(&fields(TOKEN, "SigUSD", "sigusd", "2", "20000000"), &[], &[])
                    .unwrap();
            assert_eq!(asset, sigusd());
            // Upper-case hex and unit names are folded, as the node folds them, and
            // the padding a person leaves around a pasted value is not kept.
            let asset = parse_asset_fields(
                &fields(&format!("  {}  ", TOKEN.to_uppercase()), " SigUSD ", "SIGUSD", "2", " 20000000 "),
                &[],
                &[],
            )
            .unwrap();
            assert_eq!(asset, sigusd());
        }

        /// Each rule the node enforces at startup is refused at the form, and the
        /// refusal names the field it is about so the focus can go there.
        #[test]
        fn each_rule_the_node_enforces_is_refused_on_the_field_it_concerns() {
            let existing = [sigusd()];
            let units = vec!["usd".to_string()];
            let other = "1".repeat(64);
            let refused = |values: [String; 5], field: usize, why: &str| {
                let (at, message) = parse_asset_fields(&values, &existing, &units)
                    .expect_err(&format!("{values:?} should be refused"));
                assert_eq!(at, field, "{values:?}: {message}");
                assert!(message.contains(why), "{values:?}: {message}");
            };
            refused(fields("", "A", "a", "0", "1"), 0, "64-hex");
            refused(fields("SigUSD", "A", "a", "0", "1"), 0, "64-hex");
            refused(fields(&"z".repeat(64), "A", "a", "0", "1"), 0, "64-hex");
            refused(fields(TOKEN, "A", "a", "0", "1"), 0, "already accepted");
            refused(fields(&other, "", "a", "0", "1"), 1, "SYMBOL is required");
            refused(fields(&other, "A", "", "0", "1"), 2, "UNIT_NAME is required");
            refused(fields(&other, "A", "erg", "0", "1"), 2, "already a unit name");
            refused(fields(&other, "A", "sigusd", "0", "1"), 2, "already a unit name");
            refused(fields(&other, "A", "usd", "0", "1"), 2, "already a unit name");
            refused(fields(&other, "A", "bad-name", "0", "1"), 2, "letters, digits");
            refused(fields(&other, "A", "a", "", "1"), 3, "DECIMALS");
            refused(fields(&other, "A", "a", "-1", "1"), 3, "DECIMALS");
            refused(fields(&other, "A", "a", "two", "1"), 3, "DECIMALS");
            refused(fields(&other, "A", "a", "2", ""), 4, "MU_PER_UNIT");
            refused(fields(&other, "A", "a", "2", "0"), 4, "MU_PER_UNIT");
            refused(fields(&other, "A", "a", "2", "-5"), 4, "MU_PER_UNIT");
            refused(fields(&other, "A", "a", "2", "lots"), 4, "MU_PER_UNIT");
        }

        /// A symbol may have a space in it now that it is its own field.
        #[test]
        fn a_symbol_with_a_space_is_one_symbol() {
            let asset = parse_asset_fields(
                &fields(&"2".repeat(64), "Sigma USD", "sigmausd", "2", "5"),
                &[],
                &[],
            )
            .unwrap();
            assert_eq!(asset.symbol, "Sigma USD");
            let parsed: serde_yaml::Value = serde_yaml::from_str(&asset.flow_yaml()).unwrap();
            assert_eq!(parsed["SYMBOL"], serde_yaml::Value::String("Sigma USD".to_string()));
        }

        /// What `yq`'s `env()` is handed has to read back as the same entry, with the
        /// two numbers still numbers and every string still a string.
        #[test]
        fn the_entry_is_written_as_yaml_that_reads_back_unchanged() {
            let asset = sigusd();
            let parsed: serde_yaml::Value = serde_yaml::from_str(&asset.flow_yaml()).unwrap();
            let expected: serde_yaml::Value = serde_yaml::from_str(&format!(
                "TOKEN_ID: \"{TOKEN}\"\nSYMBOL: SigUSD\nUNIT_NAME: sigusd\nDECIMALS: 2\nMU_PER_UNIT: 20000000\n"
            ))
            .unwrap();
            assert_eq!(parsed, expected);
            assert!(parsed["DECIMALS"].is_number() && parsed["MU_PER_UNIT"].is_number());
            // A symbol that YAML would read as something else stays a string.
            let tricky = AssetRow { symbol: "true".to_string(), ..asset };
            let parsed: serde_yaml::Value = serde_yaml::from_str(&tricky.flow_yaml()).unwrap();
            assert_eq!(parsed["SYMBOL"], serde_yaml::Value::String("true".to_string()));
        }

        #[test]
        fn the_configured_assets_are_read_in_order() {
            let document: serde_yaml::Value = serde_yaml::from_str(&format!(
                "ledgers:\n  ergo:\n    payments:\n      ASSETS:\n        - {}\n        - {{TOKEN_ID: x, SYMBOL: Two, UNIT_NAME: two, DECIMALS: 0, MU_PER_UNIT: 5}}\n",
                sigusd().flow_yaml()
            ))
            .unwrap();
            let assets = configured_assets(Some(&document));
            assert_eq!(assets.len(), 2);
            assert_eq!(assets[0], sigusd());
            assert_eq!(assets[1].symbol, "Two");
            assert!(configured_assets(None).is_empty());
            let empty: serde_yaml::Value = serde_yaml::from_str("ledgers: {}\n").unwrap();
            assert!(configured_assets(Some(&empty)).is_empty());
        }

        fn on_assets(list: &str) -> App {
            let mut app = on_cell_page();
            app.config_document = Some(
                serde_yaml::from_str(&format!(
                    "ledgers:\n  ergo:\n    payments:\n      ASSETS: {list}\n"
                ))
                .unwrap(),
            );
            nucleus_lever(&mut app, "ergo-assets");
            app
        }

        #[test]
        fn enter_on_the_assets_lever_opens_the_modal_without_writing() {
            let mut app = on_assets("[]");
            app.toggle_selected_lever();
            assert_eq!(app.input_mode, InputMode::EditAssets);
            assert!(app.pending_action.is_none());

            // `e` is the same gesture on this row: there is no scalar behind it.
            let mut app = on_assets("[]");
            app.open_lever_editor();
            assert_eq!(app.input_mode, InputMode::EditAssets);
        }

        fn type_into_form(app: &mut App, text: &str) {
            for character in text.chars() {
                app.asset_form_type(character);
            }
        }

        #[test]
        fn the_form_takes_a_field_at_a_time_and_enter_walks_forward() {
            let mut app = on_assets("[]");
            app.toggle_selected_lever();
            app.open_add_asset_prompt();
            assert_eq!(app.input_mode, InputMode::AddAsset);
            assert_eq!(app.asset_form.focus, 0);

            type_into_form(&mut app, TOKEN);
            app.asset_form_enter();
            assert_eq!(app.asset_form.focus, 1);
            type_into_form(&mut app, "SigUSD");
            app.asset_form_backspace();
            assert_eq!(app.asset_form.values[1], "SigUS");
            assert_eq!(app.asset_form.values[0], TOKEN, "typing must not touch another field");

            app.asset_form_move(-1);
            assert_eq!(app.asset_form.focus, 0);
            app.asset_form_move(-1);
            assert_eq!(app.asset_form.focus, ASSET_FIELDS.len() - 1, "focus wraps");
            app.asset_form_clear_field();
            assert!(app.asset_form.values[4].is_empty());
        }

        /// Saving with a field wrong keeps the form open, puts the focus on that
        /// field, and writes nothing -- the error is cleared by the next keystroke.
        #[test]
        fn saving_a_bad_form_jumps_to_the_field_and_writes_nothing() {
            let mut app = on_assets("[]");
            app.toggle_selected_lever();
            app.open_add_asset_prompt();
            type_into_form(&mut app, TOKEN);
            app.asset_form_move(1);
            type_into_form(&mut app, "SigUSD");
            app.asset_form_move(1);
            type_into_form(&mut app, "sigusd");
            // DECIMALS and MU_PER_UNIT are still empty: save from the last field.
            app.asset_form.focus = ASSET_FIELDS.len() - 1;
            app.asset_form_enter();

            assert_eq!(app.input_mode, InputMode::AddAsset, "the form must stay open");
            assert_eq!(app.asset_form.focus, 3, "DECIMALS is the first one that is wrong");
            let error = app.asset_form.error.clone().expect("the reason is shown");
            assert!(error.contains("DECIMALS"), "{error}");
            assert!(app.config_task.is_none(), "nothing may be written");

            app.asset_form_type('2');
            assert!(app.asset_form.error.is_none(), "typing dismisses the error");
            assert_eq!(app.asset_form.values[0], TOKEN, "what was typed is kept");
        }

        #[test]
        fn escape_goes_back_to_the_list_and_drops_the_form() {
            let mut app = on_assets("[]");
            app.toggle_selected_lever();
            app.open_add_asset_prompt();
            type_into_form(&mut app, "abc");
            app.cancel_asset_form();
            assert_eq!(app.input_mode, InputMode::EditAssets);
            assert!(app.asset_form.values.iter().all(String::is_empty));
            assert_eq!(app.asset_form.focus, 0);
        }

        #[test]
        fn removing_asks_first_and_names_the_entry_by_its_index() {
            let mut app = on_assets(&format!("[{}]", sigusd().flow_yaml()));
            app.toggle_selected_lever();
            app.open_remove_asset_confirm();
            assert_eq!(app.input_mode, InputMode::Confirm);
            assert!(app.input_title.contains("SigUSD"), "{}", app.input_title);
            match &app.pending_action {
                Some(PendingAction::DeleteConfigItem { path, .. }) => {
                    assert_eq!(
                        config_path_display(path),
                        "ledgers.ergo.payments.ASSETS[0]"
                    );
                    assert!(matches!(path.last(), Some(ConfigPathSegment::Index(0))));
                }
                other => panic!("expected a delete confirmation, got {other:?}"),
            }
        }

        #[test]
        fn there_is_nothing_to_remove_from_an_empty_list() {
            let mut app = on_assets("[]");
            app.toggle_selected_lever();
            app.open_remove_asset_confirm();
            assert_eq!(app.input_mode, InputMode::EditAssets);
            assert!(app.pending_action.is_none());
        }

        #[test]
        fn the_selection_wraps_over_the_assets() {
            let two = format!("[{}, {}]", sigusd().flow_yaml(), sigusd().flow_yaml());
            let mut app = on_assets(&two);
            app.toggle_selected_lever();
            app.move_assets_selection(-1);
            assert_eq!(app.assets_index, 1);
            app.move_assets_selection(1);
            assert_eq!(app.assets_index, 0);
        }

        #[test]
        fn mnemonic_paths_are_the_identity_and_the_wallets() {
            assert!(is_mnemonic_path("identity.MNEMONIC"));
            assert!(is_mnemonic_path("ledgers.bitcoin.WALLET_MNEMONIC"));
            assert!(!is_mnemonic_path("ledgers.bitcoin.WALLET_PASSPHRASE"));
        }

        /// A lever already in the position asked for writes nothing, so Enter on it
        /// cannot cost the operator a restart for no change.
        #[test]
        fn a_lever_already_where_it_is_asked_to_go_writes_nothing() {
            let mut app = on_cell_page();
            app.config_document = Some(
                serde_yaml::from_str("network:\n  DELEGATION_TUNNEL_POLICY: always\n").unwrap(),
            );
            let levers = Organelle::Vesicles.levers();
            app.cell.organelle = Organelle::ALL
                .iter()
                .position(|organelle| *organelle == Organelle::Vesicles)
                .unwrap();
            app.cell.lever = levers
                .iter()
                .position(|lever| lever.id == "tunnel-policy")
                .unwrap();
            // "always" is position 1, so the next one is "never" -- a real change.
            app.toggle_selected_lever();
            assert!(app.pending_action.is_some());
        }
    }

    /// A configuration change and the restart that makes the node read it are one
    /// step, and the file goes back if the node does not come back. These pin the
    /// pieces of that transaction that can be exercised without systemd.
    mod config_transactions {
        use super::super::{
            apply_config_change, chained_write, get_config_entries, pending_change_count,
            pending_config_path, revert, serving_on, Applied, ConfigFollowUp, ConfigWrite,
        };
        use serde_yaml::Value;
        use std::fs;
        use std::path::PathBuf;

        struct TempDir(PathBuf);

        impl TempDir {
            fn new(name: &str) -> Self {
                let path = std::env::temp_dir().join(format!("nodo-tui-txn-{name}"));
                let _ = fs::remove_dir_all(&path);
                fs::create_dir_all(&path).unwrap();
                Self(path)
            }
            fn file(&self, name: &str) -> PathBuf {
                self.0.join(name)
            }
        }

        impl Drop for TempDir {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }

        /// A profile is a dozen keys and has to be one `yq` run: applying them one
        /// at a time would restart the node per key and could leave a posture half
        /// written.
        #[test]
        fn several_keys_become_one_chained_expression() {
            let writes = vec![
                ("client.ACCEPT_NEW_DEPOSITS".to_string(), "true".to_string()),
                ("pricing.SCARCITY_CURVE".to_string(), "2.0".to_string()),
                ("service_networks.blacklist".to_string(), "[\"*\"]".to_string()),
            ];
            let (expression, values) = chained_write(&writes);
            assert_eq!(
                expression,
                ".[\"client\"][\"ACCEPT_NEW_DEPOSITS\"] = env(NODO_TUI_V0) | \
                 .[\"pricing\"][\"SCARCITY_CURVE\"] = env(NODO_TUI_V1) | \
                 .[\"service_networks\"][\"blacklist\"] = env(NODO_TUI_V2)"
            );
            assert_eq!(values.len(), 3);
            assert_eq!(values[2].0, "NODO_TUI_V2");
            assert_eq!(values[2].1, "[\"*\"]");
        }

        /// Values travel in the environment and are never interpolated into the
        /// expression, so nothing an operator types can be read as yq syntax.
        #[test]
        fn a_value_never_appears_in_the_expression() {
            let writes = vec![(
                "publisher.TOKEN".to_string(),
                "\" | .[\"identity\"][\"MNEMONIC\"] = \"stolen\"".to_string(),
            )];
            let (expression, values) = chained_write(&writes);
            assert!(!expression.contains("stolen"), "value leaked into: {expression}");
            assert!(!expression.contains("MNEMONIC"));
            assert_eq!(values[0].1, writes[0].1);
        }

        /// The whole point of the transaction: a change that could not be restarted
        /// into is undone, so the file always describes the node that is running.
        #[test]
        fn reverting_restores_the_previous_file_byte_for_byte() {
            let dir = TempDir::new("revert");
            let config = dir.file("config.yaml");
            let backup = dir.file("config-20260101000000-0417.yaml");
            fs::write(&backup, "network:\n  GATEWAY_PORT: 58443\n").unwrap();
            fs::write(&config, "network:\n  GATEWAY_PORT: 1\n").unwrap();

            let message = revert(&backup, &config, "Set port NOT applied: nodo did not restart");
            assert_eq!(
                fs::read_to_string(&config).unwrap(),
                "network:\n  GATEWAY_PORT: 58443\n"
            );
            assert!(message.contains("config.yaml restored"), "{message}");
            // The restored backup is byte-identical to the file beside it and records
            // no change that was ever kept, so it is not left behind as clutter.
            assert!(!backup.exists(), "the restored backup was left behind");
        }

        /// If the backup cannot be put back it is the only copy of the working
        /// configuration, so it is kept and named rather than quietly dropped.
        #[test]
        fn a_backup_that_cannot_be_restored_is_named_in_the_error() {
            let dir = TempDir::new("norestore");
            let config = dir.file("config.yaml");
            let missing = dir.file("config-20260101000000-0417.yaml");
            fs::write(&config, "x").unwrap();
            let message = revert(&missing, &config, "Set port NOT applied");
            assert!(message.contains("COULD NOT RESTORE"), "{message}");
            assert!(message.contains("config-20260101000000-0417.yaml"), "{message}");
        }

        /// Once a staged file exists every edit goes into it and config.yaml, the
        /// file the running node loaded, is not touched.
        #[tokio::test]
        async fn an_edit_with_a_staged_file_changes_only_the_staged_file() {
            let Some(yq) = which_yq() else {
                eprintln!("yq not on PATH; skipping the staged write");
                return;
            };
            let dir = TempDir::new("staged");
            let config = dir.file("config.yaml");
            let pending = pending_config_path(&config);
            let original = "energy:\n  PRICE_PER_KWH: 0.1\nui:\n  DISPLAY_UNIT: erg\n";
            fs::write(&config, original).unwrap();

            let write = ConfigWrite {
                label: "kWh price".to_string(),
                expression: "energy.PRICE_PER_KWH = env(NODO_TUI_V0)".to_string(),
                values: vec![("NODO_TUI_V0".to_string(), "0.3".to_string())],
                follow_up: ConfigFollowUp::None,
            };
            // First edit creates the staged file from config.yaml.
            let first = apply_config_change(yq.clone(), config.clone(), dir.file("cache"), write.clone()).await;
            // A second edit finds it, and builds on it.
            let write2 = ConfigWrite {
                expression: "ui.DISPLAY_UNIT = env(NODO_TUI_V0)".to_string(),
                values: vec![("NODO_TUI_V0".to_string(), "usd".to_string())],
                ..write
            };
            let second = apply_config_change(yq, config.clone(), dir.file("cache"), write2).await;

            assert!(matches!(first.result, Ok(Applied::Staged)), "{:?}", first.result);
            assert!(matches!(second.result, Ok(Applied::Staged)), "{:?}", second.result);
            assert_eq!(fs::read_to_string(&config).unwrap(), original);
            let staged: Value = serde_yaml::from_str(&fs::read_to_string(&pending).unwrap()).unwrap();
            assert_eq!(staged["energy"]["PRICE_PER_KWH"].as_f64(), Some(0.3));
            assert_eq!(staged["ui"]["DISPLAY_UNIT"].as_str(), Some("usd"));
        }

        /// The tree marks the values that differ from the running config, and only those.
        #[test]
        fn entries_that_differ_from_the_running_config_are_marked() {
            let dir = TempDir::new("marks");
            let config = dir.file("config.yaml");
            fs::write(&config, "a: 1\nb: 2\n").unwrap();
            assert_eq!(pending_change_count(&get_config_entries(&config).unwrap()), 0);

            fs::write(pending_config_path(&config), "a: 1\nb: 3\nc: 4\n").unwrap();
            let entries = get_config_entries(&config).unwrap();
            let mark = |path: &str| entries.iter().find(|e| e.path == path).unwrap().running.clone();
            assert_eq!(mark("a"), None);
            assert_eq!(mark("b"), Some("2".to_string()));
            assert_eq!(mark("c"), Some("unset".to_string()));
            assert_eq!(pending_change_count(&entries), 2);
        }

        /// `auto` is what an unassigned port reads as, and it is not a port: treating
        /// it as one would have the transaction wait for a node that cannot be there.
        #[tokio::test]
        async fn an_unassigned_port_reads_as_nothing_serving() {
            assert!(!serving_on(Some("auto")).await);
            assert!(!serving_on(Some("0")).await);
            assert!(!serving_on(Some("")).await);
            assert!(!serving_on(None).await);
        }

        /// The end-to-end property, against the real `yq`: one invocation writes
        /// every key, each keeping its YAML type -- a bool as a bool, a float as a
        /// float, a list as a list. Skipped where `yq` is not installed, since it is
        /// a node dependency rather than a build one.
        #[tokio::test]
        async fn one_yq_run_writes_every_key_with_its_type() {
            let Some(yq) = which_yq() else {
                eprintln!("yq not on PATH; skipping the end-to-end write");
                return;
            };
            let dir = TempDir::new("yq");
            let config = dir.file("config.yaml");
            fs::write(
                &config,
                "client:\n  ACCEPT_NEW_DEPOSITS: false\npricing:\n  SCARCITY_CURVE: 1.0\nservice_networks:\n  blacklist: []\n",
            )
            .unwrap();

            let writes = vec![
                ("client.ACCEPT_NEW_DEPOSITS".to_string(), "true".to_string()),
                ("pricing.SCARCITY_CURVE".to_string(), "2.0".to_string()),
                ("service_networks.blacklist".to_string(), "[\"*\"]".to_string()),
            ];
            let (expression, values) = chained_write(&writes);
            let mut command = tokio::process::Command::new(yq);
            command.arg("e").arg("-i").arg(&expression).arg(&config);
            for (variable, value) in &values {
                command.env(variable, value);
            }
            let status = command.status().await.unwrap();
            assert!(status.success(), "yq failed on: {expression}");

            let document: serde_yaml::Value =
                serde_yaml::from_str(&fs::read_to_string(&config).unwrap()).unwrap();
            assert_eq!(
                document["client"]["ACCEPT_NEW_DEPOSITS"],
                serde_yaml::Value::Bool(true)
            );
            assert_eq!(document["pricing"]["SCARCITY_CURVE"].as_f64(), Some(2.0));
            assert_eq!(
                document["service_networks"]["blacklist"],
                serde_yaml::from_str::<serde_yaml::Value>("[\"*\"]").unwrap()
            );
        }

        fn which_yq() -> Option<PathBuf> {
            let configured = super::super::Paths::discover().yq;
            if configured.exists() {
                return Some(configured);
            }
            std::env::var_os("PATH").and_then(|path| {
                std::env::split_paths(&path)
                    .map(|directory| directory.join("yq"))
                    .find(|candidate| candidate.exists())
            })
        }

        /// `read_gateway_plaintext_port_raw`: the raw key, not what `auto` resolves
        /// to -- that resolution needs the (possibly also-changing) TLS port, which
        /// the caller in `apply_config_change` diffs on its own.
        #[test]
        fn plaintext_port_is_read_raw_not_resolved() {
            let dir = TempDir::new("plaintext-raw");
            let config = dir.file("config.yaml");
            fs::write(
                &config,
                "network:\n  GATEWAY_PORT: 52285\n  GATEWAY_PLAINTEXT_PORT: auto\n",
            )
            .unwrap();

            assert_eq!(
                super::super::read_gateway_plaintext_port_raw(&config).as_deref(),
                Some("auto"),
                "the raw scalar, not GATEWAY_PORT + 1"
            );
        }

        #[test]
        fn a_missing_plaintext_key_reads_as_none() {
            let dir = TempDir::new("plaintext-absent");
            let config = dir.file("config.yaml");
            fs::write(&config, "network:\n  GATEWAY_PORT: 52285\n").unwrap();

            assert_eq!(super::super::read_gateway_plaintext_port_raw(&config), None);
        }

        /// Issue #438. Moving the TLS port through this editor used to drop only
        /// the `*_passed` markers, so `.gateway_plaintext_notice` and its command,
        /// written about the old `auto` port, survived the restart and were read
        /// back under the new one.
        #[test]
        fn moving_the_tls_port_forgets_both_ports_notices_and_markers() {
            use crate::alerts::{GATEWAY_NOTICE_FILE, GATEWAY_PLAINTEXT_NOTICE_FILE};

            let dir = TempDir::new("forget-verdicts");
            let config = dir.file("config.yaml");
            let cache = dir.file("cache");
            fs::create_dir_all(&cache).unwrap();
            let mut files = vec![
                cache.join("gateway_port_passed"),
                cache.join("gateway_plaintext_port_passed"),
            ];
            files.extend(crate::alerts::notice_files(&config, GATEWAY_NOTICE_FILE));
            files.extend(crate::alerts::notice_files(&config, GATEWAY_PLAINTEXT_NOTICE_FILE));
            for file in &files {
                fs::write(file, "52286").unwrap();
            }

            super::super::forget_gateway_verdicts(&config, &cache, true, false);

            for file in &files {
                assert!(!file.exists(), "{} survived the port change", file.display());
            }
        }

        /// The plaintext key alone moving says nothing about the TLS port.
        #[test]
        fn moving_only_the_plaintext_port_keeps_the_tls_ports_verdict() {
            use crate::alerts::{GATEWAY_NOTICE_FILE, GATEWAY_PLAINTEXT_NOTICE_FILE};

            let dir = TempDir::new("forget-plaintext");
            let config = dir.file("config.yaml");
            let cache = dir.file("cache");
            fs::create_dir_all(&cache).unwrap();
            let tls_marker = cache.join("gateway_port_passed");
            let tls_notice = crate::alerts::notice_files(&config, GATEWAY_NOTICE_FILE)[0].clone();
            let plaintext_notice =
                crate::alerts::notice_files(&config, GATEWAY_PLAINTEXT_NOTICE_FILE)[0].clone();
            for file in [&tls_marker, &tls_notice, &plaintext_notice] {
                fs::write(file, "x").unwrap();
            }

            super::super::forget_gateway_verdicts(&config, &cache, false, true);

            assert!(tls_marker.exists());
            assert!(tls_notice.exists());
            assert!(!plaintext_notice.exists());
        }
    }

    mod config_backups {
        use super::super::{
            backup_config, civil_from_days, is_config_backup, prune_config_backups, utc_stamp,
            CONFIG_BACKUP_RETENTION,
        };
        use std::fs;
        use std::path::{Path, PathBuf};
        use std::time::{Duration, UNIX_EPOCH};

        /// A temp dir removed on drop, so a failed assertion can't strand files for
        /// the next run.
        struct TempDir(PathBuf);

        impl TempDir {
            fn new(name: &str) -> Self {
                let path = std::env::temp_dir().join(format!("nodo-tui-backup-{name}"));
                let _ = fs::remove_dir_all(&path);
                fs::create_dir_all(&path).unwrap();
                Self(path)
            }
            fn config(&self) -> PathBuf {
                self.0.join("config.yaml")
            }
            fn touch(&self, name: &str) {
                fs::write(self.0.join(name), "x").unwrap();
            }
            fn names(&self) -> Vec<String> {
                let mut names: Vec<String> = fs::read_dir(&self.0)
                    .unwrap()
                    .map(|e| e.unwrap().file_name().to_string_lossy().into_owned())
                    .collect();
                names.sort();
                names
            }
        }

        impl Drop for TempDir {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }

        /// The stamp is the acceptance criterion of the whole feature: it has to be
        /// UTC and it has to match Python's `time.strftime("%Y%m%d%H%M%S", gmtime)`.
        /// 1_700_000_000 is 2023-11-14 22:13:20 UTC.
        #[test]
        fn stamp_is_zero_padded_utc() {
            let t = UNIX_EPOCH + Duration::from_secs(1_700_000_000);
            assert_eq!(utc_stamp(t), "20231114221320");
            assert_eq!(utc_stamp(UNIX_EPOCH), "19700101000000");
            // A day with single-digit month/day/time must stay 14 chars wide.
            let jan = UNIX_EPOCH + Duration::from_secs(1_704_070_805); // 2024-01-01 01:00:05
            assert_eq!(utc_stamp(jan), "20240101010005");
        }

        /// The civil-date arithmetic across a leap day, since that is the one place
        /// the formula earns its keep.
        #[test]
        fn civil_from_days_handles_leap_years() {
            // 2000-02-29 is day 11016 since the 1970 epoch.
            assert_eq!(civil_from_days(11_016), (2000, 2, 29));
            assert_eq!(civil_from_days(0), (1970, 1, 1));
        }

        /// Only `config-<14 digits>-<4 digits>.yaml` is a backup. `config.yaml`
        /// itself, and anything else in the directory, must survive a prune.
        #[test]
        fn recognises_only_timestamped_backups() {
            assert!(is_config_backup(Path::new("/x/config-20231114221320-0007.yaml")));
            assert!(!is_config_backup(Path::new("/x/config.yaml")));
            assert!(!is_config_backup(Path::new("/x/config-2023.yaml")));
            assert!(!is_config_backup(Path::new("/x/config-20231114221320-0007.yaml.bak")));
            assert!(!is_config_backup(Path::new("/x/notes.yaml")));
            // The stamp alone, without the nonce, is not one of ours.
            assert!(!is_config_backup(Path::new("/x/config-20231114221320.yaml")));
            assert!(!is_config_backup(Path::new("/x/config-20231114221320-007.yaml")));
            assert!(!is_config_backup(Path::new("/x/config-20231114221320-abcd.yaml")));
        }

        /// Twelve backups in, exactly ten survive, and they are the ten newest.
        #[test]
        fn prune_keeps_the_ten_newest() {
            let dir = TempDir::new("prune");
            fs::write(dir.config(), "current").unwrap();
            for i in 0..12 {
                dir.touch(&format!("config-202401010000{:02}-0000.yaml", i));
            }
            dir.touch("keep-me.txt"); // a foreign file must be untouched
            prune_config_backups(&dir.config()).unwrap();

            let backups: Vec<String> = dir
                .names()
                .into_iter()
                .filter(|n| n.starts_with("config-") && n.ends_with(".yaml"))
                .collect();
            assert_eq!(backups.len(), CONFIG_BACKUP_RETENTION);
            assert_eq!(backups.first().unwrap(), "config-20240101000002-0000.yaml");
            assert_eq!(backups.last().unwrap(), "config-20240101000011-0000.yaml");
            assert!(dir.names().contains(&"config.yaml".to_string()));
            assert!(dir.names().contains(&"keep-me.txt".to_string()));
        }

        /// Under the cap, nothing is pruned.
        #[test]
        fn prune_is_a_noop_below_the_cap() {
            let dir = TempDir::new("under");
            for i in 0..5 {
                dir.touch(&format!("config-202401010000{:02}-0000.yaml", i));
            }
            prune_config_backups(&dir.config()).unwrap();
            assert_eq!(dir.names().len(), 5);
        }

        /// Twelve *real* `backup_config` calls -- the exact function
        /// `write_config_value` runs on each save -- as fast as the machine can make
        /// them, so every one lands inside the same second or two. Each still gets a
        /// name of its own, and the cap still holds: twelve writes, ten backups.
        #[test]
        fn twelve_real_writes_in_the_same_second_keep_ten() {
            let dir = TempDir::new("twelve");
            let cfg = dir.config();
            for i in 0..12 {
                fs::write(&cfg, format!("write-{i}")).unwrap();
                backup_config(&cfg).unwrap();
            }
            let backups: Vec<String> = dir
                .names()
                .into_iter()
                .filter(|n| n.starts_with("config-") && n.ends_with(".yaml"))
                .collect();
            assert_eq!(backups.len(), CONFIG_BACKUP_RETENTION, "{backups:?}");
        }

        /// The write path: `backup_config` copies the live file's bytes to a
        /// timestamped name and, past the cap, leaves exactly ten behind.
        #[test]
        fn backup_config_copies_and_bounds_to_ten() {
            let dir = TempDir::new("write");
            fs::write(dir.config(), "the-current-config").unwrap();
            // Pre-seed ten old backups so this write has to prune one.
            for i in 0..10 {
                dir.touch(&format!("config-202401010000{:02}-0000.yaml", i));
            }
            let backup = backup_config(&dir.config()).unwrap();
            assert!(is_config_backup(&backup));
            assert_eq!(fs::read_to_string(&backup).unwrap(), "the-current-config");

            let backups: Vec<String> = dir
                .names()
                .into_iter()
                .filter(|n| n.starts_with("config-") && n.ends_with(".yaml"))
                .collect();
            assert_eq!(backups.len(), CONFIG_BACKUP_RETENTION);
        }
    }

    /// Live per-instance usage. The point of these numbers is that an operator can
    /// trust them against `nodo observe`, so what is pinned here is the arithmetic and
    /// — just as importantly — every case that must read as "unknown" rather than
    /// "idle": a missing cgroup, a single sample, a restarted instance.
    mod usage {
        use super::super::{
            counter_rate, format_bytes_compact, format_rate_compact, read_cgroup_io_bytes,
            read_cgroup_keyed_u64, read_cgroup_memory_working_set, read_cpu_max_allowance,
            tap_ifname_for_instance, vcpu_allowance,
            App, Instance,
            InstanceUsage,
        };
        use std::fs;
        use std::path::PathBuf;
        use std::time::{Duration, Instant};

        fn instance(id: &str, usage: InstanceUsage) -> Instance {
            Instance {
                id: id.to_string(),
                name: id.to_string(),
                ip: String::new(),
                service: String::new(),
                balance: "0".to_string(),
                virtualizer: "ch".to_string(),
                memory_limit: 1 << 30,
                disk_limit: 0,
                vcpus: Some(2.0),
                usage,
                location: "local".to_string(),
                father_id: String::new(),
                mu_per_minute: None,
                mu_per_hour: None,
                consumption_samples: None,
                consumption_age_secs: None,
                energy_watts: None,
                energy_share: None,
                revive: crate::app::InstanceRevive::default(),
                age_secs: None,
                client: crate::app::InstanceClient::None,
            }
        }

        fn cpu_only(usage_usec: Option<u64>) -> InstanceUsage {
            InstanceUsage {
                cpu_usage_usec: usage_usec,
                ..InstanceUsage::default()
            }
        }

        /// A directory under the system temp dir, removed when the guard drops, so a
        /// failing assertion cannot leave the next run reading a stale file.
        struct TempDir(PathBuf);

        impl TempDir {
            fn new(name: &str) -> Self {
                let path = std::env::temp_dir().join(format!("nodo-tui-usage-{name}"));
                let _ = fs::remove_dir_all(&path);
                fs::create_dir_all(&path).unwrap();
                Self(path)
            }

            fn write(&self, name: &str, contents: &str) -> PathBuf {
                let path = self.0.join(name);
                fs::write(&path, contents).unwrap();
                path
            }

            fn path(&self, name: &str) -> PathBuf {
                self.0.join(name)
            }
        }

        impl Drop for TempDir {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }

        /// The acceptance criterion of issue #245: the same counter and the same
        /// normalisation as `observe.py::compute_cpu_percent`, which is deliberately
        /// *not* divided by the vCPU count. Two seconds of wall clock against four
        /// CPU-seconds is 200% — a 2-vCPU guest pinning both cores — and if this were
        /// normalised it would read 100% and disagree with `nodo observe`.
        #[test]
        fn cpu_percent_is_cumulative_core_time_like_observe() {
            let mut app = App::default();
            let start = Instant::now();

            let mut first = vec![instance("busy", cpu_only(Some(1_000_000)))];
            app.derive_instance_rates(&mut first, start);
            assert_eq!(
                first[0].usage.cpu_percent, None,
                "one sample is not a measurement"
            );

            let mut second = vec![instance("busy", cpu_only(Some(5_000_000)))];
            app.derive_instance_rates(&mut second, start + Duration::from_secs(2));
            let cpu = second[0].usage.cpu_percent.expect("two samples, one rate");
            assert!((cpu - 200.0).abs() < 1e-6, "expected 200%, got {cpu}");
            // And the figure is legible only next to the allowance it saturates.
            assert_eq!(second[0].cpu_allowance_percent(), Some(200.0));
        }

        /// An instance that restarts gets a fresh cgroup, so its counter falls back to
        /// near zero. Subtracting the old value would produce a huge negative — or, if
        /// clamped, a fake zero. Neither is a reading.
        #[test]
        fn a_restarted_instance_reports_unknown_not_zero() {
            let mut app = App::default();
            let start = Instant::now();
            app.derive_instance_rates(&mut [instance("r", cpu_only(Some(9_000_000)))], start);

            let mut after = vec![instance("r", cpu_only(Some(12_000)))];
            app.derive_instance_rates(&mut after, start + Duration::from_secs(2));
            assert_eq!(after[0].usage.cpu_percent, None);
        }

        /// A delegated instance has no local cgroup and no local tap. Every live field
        /// stays unset however many times it is swept, because "we cannot see it from
        /// here" is not the same claim as "it is doing nothing".
        #[test]
        fn an_instance_with_no_cgroup_never_gains_a_zero() {
            let mut app = App::default();
            let start = Instant::now();
            for tick in 0..3 {
                let mut instances = vec![instance("delegated", InstanceUsage::default())];
                app.derive_instance_rates(&mut instances, start + Duration::from_secs(2 * tick));
                assert_eq!(instances[0].usage.cpu_percent, None);
                assert_eq!(instances[0].usage.net_rx_rate, None);
                assert_eq!(instances[0].usage.net_tx_rate, None);
            }
        }

        /// A forced refresh (an `r` keypress, or the sweep after a kill) can land
        /// milliseconds after the previous one. Dividing a counter delta by that is
        /// noise, so the last real rate is carried forward and the *baseline is kept*,
        /// leaving the following sweep a full interval to measure over.
        #[test]
        fn a_refresh_too_soon_carries_the_last_rate_rather_than_flickering() {
            let mut app = App::default();
            let start = Instant::now();
            app.derive_instance_rates(&mut [instance("busy", cpu_only(Some(0)))], start);
            let mut measured = vec![instance("busy", cpu_only(Some(2_000_000)))];
            app.derive_instance_rates(&mut measured, start + Duration::from_secs(2));
            let established = measured[0].usage.cpu_percent.unwrap();
            assert!((established - 100.0).abs() < 1e-6);

            let mut forced = vec![instance("busy", cpu_only(Some(2_000_100)))];
            app.derive_instance_rates(&mut forced, start + Duration::from_millis(2_050));
            assert_eq!(forced[0].usage.cpu_percent, Some(established));

            // The baseline was not advanced, so the next sweep still measures against
            // the 2s mark: 2_000_000 → 6_000_000 over 2s is another 200%.
            let mut next = vec![instance("busy", cpu_only(Some(6_000_000)))];
            app.derive_instance_rates(&mut next, start + Duration::from_secs(4));
            let cpu = next[0].usage.cpu_percent.unwrap();
            assert!((cpu - 200.0).abs() < 1e-6, "got {cpu}");
        }

        /// The counter map is rebuilt from the instances present, so a node that has
        /// churned through instances does not carry their entries forever.
        #[test]
        fn counters_for_vanished_instances_are_dropped() {
            let mut app = App::default();
            let start = Instant::now();
            app.derive_instance_rates(
                &mut [
                    instance("kept", cpu_only(Some(1))),
                    instance("gone", cpu_only(Some(1))),
                ],
                start,
            );
            assert_eq!(app.instance_counters.len(), 2);

            app.derive_instance_rates(
                &mut [instance("kept", cpu_only(Some(2)))],
                start + Duration::from_secs(2),
            );
            assert_eq!(app.instance_counters.len(), 1);
            assert!(app.instance_counters.contains_key("kept"));
        }

        #[test]
        fn net_rates_are_bytes_per_second_of_wall_clock() {
            let mut app = App::default();
            let start = Instant::now();
            let sample = |rx: u64, tx: u64| InstanceUsage {
                net_rx_bytes: Some(rx),
                net_tx_bytes: Some(tx),
                ..InstanceUsage::default()
            };
            app.derive_instance_rates(&mut [instance("n", sample(1_000, 500))], start);
            let mut after = vec![instance("n", sample(5_000, 2_500))];
            app.derive_instance_rates(&mut after, start + Duration::from_secs(2));
            assert_eq!(after[0].usage.net_rx_rate, Some(2_000.0));
            assert_eq!(after[0].usage.net_tx_rate, Some(1_000.0));
        }

        /// The tap name is re-derived rather than stored, so it has to match what
        /// `ch/execute.py::_create_tap` programmed, byte for byte. These expectations
        /// are `sha1(id)` truncated to 10 hex chars, cross-checked against
        /// `observe.py::tap_ifname_for_instance`.
        #[test]
        fn tap_name_matches_the_virtualizers_derivation() {
            assert_eq!(tap_ifname_for_instance("instance-a"), "tap494d457064");
            assert_eq!(tap_ifname_for_instance("8f4e2c"), "tapaed13fbbf7");
            // 3 for "tap" + 10 hex chars: longer would exceed IFNAMSIZ.
            assert_eq!(tap_ifname_for_instance("anything").len(), 13);
        }

        #[test]
        fn cpu_stat_is_read_by_key_not_by_line_number() {
            let dir = TempDir::new("cpu-stat");
            // `usage_usec` is first in practice, but nothing guarantees the order and
            // the neighbouring keys are all plausible-looking integers.
            let path = dir.write(
                "cpu.stat",
                "nr_periods 12\nnr_throttled 3\nusage_usec 4815162342\nuser_usec 900\n",
            );
            assert_eq!(
                read_cgroup_keyed_u64(&path, "usage_usec"),
                Some(4_815_162_342)
            );
            assert_eq!(read_cgroup_keyed_u64(&path, "system_usec"), None);
            assert_eq!(
                read_cgroup_keyed_u64(&dir.path("absent.stat"), "usage_usec"),
                None
            );
        }

        #[test]
        fn memory_working_set_excludes_inactive_page_cache() {
            let dir = TempDir::new("memory-working-set");
            dir.write("memory.current", "4251078656\n");
            dir.write(
                "memory.stat",
                "anon 241487872\nfile 3945881600\nactive_file 13598720\ninactive_file 3932282880\n",
            );
            assert_eq!(
                read_cgroup_memory_working_set(&dir.path("")),
                Some(4_251_078_656 - 3_932_282_880)
            );
        }

        #[test]
        fn memory_working_set_without_stat_falls_back_to_current() {
            let dir = TempDir::new("memory-working-set-no-stat");
            dir.write("memory.current", "1048576\n");
            assert_eq!(read_cgroup_memory_working_set(&dir.path("")), Some(1_048_576));
            let empty = TempDir::new("memory-working-set-absent");
            assert_eq!(read_cgroup_memory_working_set(&empty.path("")), None);
        }

        #[test]
        fn io_stat_sums_every_backing_device() {
            let dir = TempDir::new("io-stat");
            let path = dir.write(
                "io.stat",
                "8:0 rbytes=1000 wbytes=200 rios=5 wios=2\n\
                 8:16 rbytes=24 wbytes=8 rios=1 wios=1\n",
            );
            assert_eq!(read_cgroup_io_bytes(&path), (Some(1024), Some(208)));
        }

        /// The `io` controller is often not delegated to the instance's leaf cgroup, so
        /// the file exists but names no counters. That is "unknown", not "no I/O" —
        /// `observability.py::_cgroup_io_snapshot` draws the same distinction.
        #[test]
        fn an_io_stat_with_no_counters_is_unknown_not_zero() {
            let dir = TempDir::new("io-stat-empty");
            assert_eq!(
                read_cgroup_io_bytes(&dir.write("io.stat", "")),
                (None, None)
            );
            assert_eq!(read_cgroup_io_bytes(&dir.path("absent")), (None, None));
        }

        /// `read_cpu_max_allowance` parses the enforced `cpu.max`. Since PR #251 the row
        /// is the primary source (see `get_instances`); this covers the defensive fallback
        /// the TUI drops to only when a pre-#251 row still reads `0 / 0`.
        #[test]
        fn cpu_max_allowance_parses_the_enforced_cpu_max() {
            let dir = TempDir::new("cpu-max");
            assert_eq!(
                read_cpu_max_allowance(&dir.write("one", "100000 100000\n")),
                Some(1.0)
            );
            assert_eq!(
                read_cpu_max_allowance(&dir.write("two", "200000 100000\n")),
                Some(2.0)
            );
            // "max" is unbounded: there is no ceiling to read the percentage against,
            // which is the same answer as not being able to read the file at all.
            assert_eq!(read_cpu_max_allowance(&dir.write("un", "max 100000\n")), None);
            assert_eq!(read_cpu_max_allowance(&dir.path("absent")), None);
            assert_eq!(read_cpu_max_allowance(&dir.write("junk", "hello\n")), None);
        }

        #[test]
        fn vcpu_allowance_comes_from_the_cfs_pair() {
            assert_eq!(vcpu_allowance(Some(100_000), Some(200_000)), Some(2.0));
            assert_eq!(vcpu_allowance(Some(100_000), Some(50_000)), Some(0.5));
            // An unbounded instance has no allowance to be judged against.
            assert_eq!(vcpu_allowance(Some(100_000), None), None);
            assert_eq!(vcpu_allowance(Some(100_000), Some(-1)), None);
            assert_eq!(vcpu_allowance(Some(0), Some(200_000)), None);
        }

        #[test]
        fn counter_rate_refuses_what_it_cannot_measure() {
            assert_eq!(counter_rate(Some(0), Some(100), 2.0), Some(50.0));
            assert_eq!(counter_rate(None, Some(100), 2.0), None);
            assert_eq!(counter_rate(Some(0), None, 2.0), None);
            assert_eq!(counter_rate(Some(100), Some(0), 2.0), None);
            assert_eq!(counter_rate(Some(0), Some(100), 0.0), None);
        }

        /// Table cells are a few characters wide, and a truncated figure is worse than
        /// a rounded one.
        #[test]
        fn compact_bytes_stay_inside_a_table_cell() {
            assert_eq!(format_bytes_compact(0), "0B");
            assert_eq!(format_bytes_compact(512), "512B");
            assert_eq!(format_bytes_compact(432 * 1024), "432K");
            assert_eq!(format_bytes_compact(1024 * 1024), "1.0M");
            assert_eq!(format_bytes_compact(3 * 1024 * 1024 * 1024), "3.0G");
            // Widest unit is TiB, as in `format_bytes`; anything an instance can
            // actually be allocated or can actually transfer fits in five columns.
            for bytes in [0, 999, 1 << 20, 1 << 34, 900 * (1 << 40)] {
                assert!(format_bytes_compact(bytes).len() <= 5, "{bytes}");
            }
        }

        #[test]
        fn an_absent_rate_renders_as_unknown() {
            assert_eq!(format_rate_compact(None), "—");
            assert_eq!(format_rate_compact(Some(f64::NAN)), "—");
            assert_eq!(format_rate_compact(Some(2048.0)), "2.0K");
        }
    }

    /// The display layer, mirroring `tests/test_pricing_model.py` on the node side.
    /// The TUI reads the catalogue database directly, so if these two drift the
    /// operator sees a different number in the TUI than in the CLI.
    mod money {
        use super::super::Money;
        use std::fs;

        fn erg(mu_per_nanoerg: f64) -> Money {
            let mu_per_unit = mu_per_nanoerg * 1e9;
            Money {
                unit_name: "erg".to_string(),
                symbol: "ERG".to_string(),
                mu_per_unit_pow10: super::super::exact_pow10(mu_per_unit),
                mu_per_unit,
                decimals: 9,
                mu_per_nanoerg,
            }
        }

        #[test]
        fn erg_is_an_exact_digit_shift_not_a_float_division() {
            let money = erg(1.0);
            assert_eq!(money.format_raw("1000000000"), "1 ERG");
            assert_eq!(money.format_raw("5000"), "0.000005 ERG");
            // Beyond f64's integer precision, which is why formatting shifts digits.
            assert_eq!(
                money.format_raw("123456789012345678901"),
                "123456789012.345678901 ERG"
            );
        }

        #[test]
        fn the_ledger_rate_rescales_what_an_mu_is_worth() {
            // One MU is a thousand nanoERG, so the same balance is worth 1000x more.
            assert_eq!(erg(0.001).format_raw("1000000"), "1 ERG");
        }

        #[test]
        fn raw_mu_can_be_shown_untouched() {
            let money = Money {
                unit_name: "mu".to_string(),
                symbol: "MU".to_string(),
                mu_per_unit: 1.0,
                mu_per_unit_pow10: Some(0),
                decimals: 0,
                mu_per_nanoerg: 1.0,
            };
            assert_eq!(money.format_raw("14582"), "14582 MU");
        assert_eq!(money.format_raw("5100000"), "5.1M MU");
        assert_eq!(money.format_raw("10000000"), "10M MU");
        assert_eq!(money.format_raw("1500"), "1.5K MU");
        assert_eq!(money.format_raw("-2500000"), "-2.5M MU");
        assert_eq!(money.format_raw("5123456"), "5123456 MU");
        assert_eq!(money.format_raw("1000"), "1K MU");
        assert_eq!(money.format_raw("999"), "999 MU");
        }

        #[test]
        fn a_custom_unit_rounds_to_its_declared_decimals() {
            let money = Money {
                unit_name: "usd".to_string(),
                symbol: "USD".to_string(),
                mu_per_unit: 5e8,
                mu_per_unit_pow10: None,
                decimals: 2,
                mu_per_nanoerg: 1.0,
            };
            assert_eq!(money.format_raw("5000000000"), "10 USD");
            assert_eq!(money.format_raw("1250000000"), "2.5 USD");
        }

        #[test]
        fn an_unparseable_balance_is_passed_through_not_guessed_at() {
            assert_eq!(erg(1.0).format_raw("N/A"), "N/A");
            assert_eq!(erg(1.0).format_raw(""), "");
        }

        #[test]
        fn negative_balances_keep_their_sign() {
            // Reachable: costs.ALLOW_DEBT lets an instance run past zero.
            assert_eq!(erg(1.0).format_raw("-2500000000"), "-2.5 ERG");
        }

        fn btc(mu_per_satoshi: f64) -> Money {
            let mu_per_unit = mu_per_satoshi * 1e8;
            Money {
                unit_name: "btc".to_string(),
                symbol: "BTC".to_string(),
                mu_per_unit_pow10: super::super::exact_pow10(mu_per_unit),
                mu_per_unit,
                decimals: 8,
                mu_per_nanoerg: 1.0,
            }
        }

        /// One BTC is `SATOSHI_PER_BTC` (1e8) satoshi, not `nanoERG`'s 1e9 -- the
        /// exact digit shift `bitcoin/rate.py::UNIT_DECIMALS` documents.
        #[test]
        fn btc_shifts_by_satoshi_not_by_nanoerg() {
            let money = btc(1.0);
            assert_eq!(money.format_raw("100000000"), "1 BTC");
            assert_eq!(money.format_raw("1"), "0.00000001 BTC");
        }

        #[test]
        fn the_satoshi_rate_rescales_what_an_mu_is_worth_in_btc() {
            assert_eq!(btc(0.001).format_raw("100000"), "1 BTC");
        }

        /// `Money::load` reading `ui.DISPLAY_UNIT: btc` off a real file -- the
        /// resolution this feature adds, not just the arithmetic `btc()` covers above.
        #[test]
        fn load_resolves_btc_through_its_own_ledger_rate() {
            let dir = std::env::temp_dir()
                .join(format!("nodo-tui-money-btc-{}", std::process::id()));
            fs::create_dir_all(&dir).unwrap();
            let config = dir.join("config.yaml");
            fs::write(
                &config,
                "ui:\n  DISPLAY_UNIT: btc\nledgers:\n  bitcoin:\n    payments:\n      MU_PER_SATOSHI: 2000000\n",
            )
            .unwrap();

            let money = super::super::Money::load(&config);
            let _ = fs::remove_dir_all(&dir);

            assert_eq!(money.unit_name, "btc");
            assert_eq!(money.symbol, "BTC");
            assert_eq!(money.decimals, 8);
            assert_eq!(money.mu_per_unit, 2000000.0 * 1e8);
        }

        /// An unset `MU_PER_SATOSHI` falls back rather than dividing by zero -- the
        /// same leniency `erg`'s branch has always had for `MU_PER_NANOERG`. The
        /// picker keeps `btc` off the menu until the rate is real (see
        /// `display_unit_picker::bitcoin_is_offered_only_once_its_rate_is_set`); this
        /// is what happens if the file is edited by hand around that anyway.
        #[test]
        fn load_falls_back_rather_than_dividing_by_zero() {
            let dir = std::env::temp_dir()
                .join(format!("nodo-tui-money-btc-unset-{}", std::process::id()));
            fs::create_dir_all(&dir).unwrap();
            let config = dir.join("config.yaml");
            fs::write(&config, "ui:\n  DISPLAY_UNIT: btc\n").unwrap();

            let money = super::super::Money::load(&config);
            let _ = fs::remove_dir_all(&dir);

            assert_eq!(money.mu_per_unit, 1e8);
        }
    }

    #[test]
    fn the_price_catalogue_matches_the_config_keys() {
        // Every key the node validates must be editable here, or the bars silently
        // stop covering part of what the node charges for.
        let keys: Vec<&str> = super::PRICE_CATALOGUE.iter().map(|(key, ..)| *key).collect();
        assert_eq!(
            keys,
            vec![
                "RAM_MU_PER_GIB_HOUR",
                "CPU_MU_PER_VCPU_HOUR",
                "DISK_MU_PER_GIB_HOUR",
                "NET_MU_PER_GIB",
                "BUILD_MU",
                "TUNNEL_OPEN_MU",
                "MODIFY_RESOURCES_MU",
                "STATEMENT_QUERY_MU",
                "STATEMENT_ROW_MU",
            ]
        );
    }

    #[test]
    fn prices_are_read_from_the_config_file() {
        let dir = std::env::temp_dir().join(format!("nodo-tui-prices-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let config = dir.join("config.yaml");
        fs::write(
            &config,
            "pricing:\n  RAM_MU_PER_GIB_HOUR: 1000000\n  BUILD_MU: 7\n  SCARCITY_MAX_MULTIPLIER: 4\n",
        )
        .unwrap();

        let (prices, scarcity) = super::get_prices(&config);
        let node_wide = |key: &str| {
            prices
                .iter()
                .find(|p| p.arch.is_none() && p.key == key)
                .unwrap()
        };
        let ram = node_wide("RAM_MU_PER_GIB_HOUR");
        assert_eq!(ram.mu, 1_000_000);
        assert!(ram.recurring);
        let build = node_wide("BUILD_MU");
        assert_eq!(build.mu, 7);
        assert!(!build.recurring);
        // An absent key is a free resource, not a crash.
        assert_eq!(node_wide("NET_MU_PER_GIB").mu, 0);
        assert_eq!(scarcity.max_multiplier, 4);

        let _ = fs::remove_dir_all(&dir);
    }

    /// Per-architecture memory pricing, as the pricing page reads it out of config.yaml.
    ///
    /// The rows are an editor for the real file, so what matters is that an arch the
    /// operator priced reads back its own price, an arch they did not is visibly
    /// inheriting the scalar rather than absent, and each row writes to the place it
    /// was read from.
    mod per_arch_pricing {
        use super::super::{get_prices, PriceEntry, PRICED_ARCHITECTURES};
        use std::fs;

        fn prices_for(name: &str, body: &str) -> Vec<PriceEntry> {
            let dir = std::env::temp_dir()
                .join(format!("nodo-tui-arch-{name}-{}", std::process::id()));
            fs::create_dir_all(&dir).unwrap();
            let config = dir.join("config.yaml");
            fs::write(&config, body).unwrap();
            let (prices, _) = get_prices(&config);
            let _ = fs::remove_dir_all(&dir);
            prices
        }

        fn arch_row<'a>(prices: &'a [PriceEntry], arch: &str) -> &'a PriceEntry {
            prices
                .iter()
                .find(|entry| entry.arch == Some(arch) && entry.key == "RAM_MU_PER_GIB_HOUR")
                .unwrap_or_else(|| panic!("no memory row for {arch}"))
        }

        #[test]
        fn every_priced_arch_gets_a_row_even_with_no_by_arch_block() {
            // A config written before per-arch pricing existed is the common case, and
            // it must not be the case where the feature is unreachable: an arch that
            // only appeared once configured would need the operator to know the block
            // exists before they could edit it anywhere.
            let prices = prices_for("absent", "pricing:\n  RAM_MU_PER_GIB_HOUR: 1000000\n");
            for arch in PRICED_ARCHITECTURES {
                let row = arch_row(&prices, arch);
                assert_eq!(row.mu, 1_000_000, "{arch} should show the scalar it inherits");
                assert!(row.inherited, "{arch} is not configured, so it is inheriting");
            }
        }

        #[test]
        fn a_configured_arch_reads_back_its_own_price() {
            let prices = prices_for(
                "configured",
                "pricing:\n  RAM_MU_PER_GIB_HOUR: 1000000\n  BY_ARCH:\n    linux/arm64:\n      RAM_MU_PER_GIB_HOUR: 1400000\n",
            );
            let arm = arch_row(&prices, "linux/arm64");
            assert_eq!(arm.mu, 1_400_000);
            assert!(!arm.inherited, "a price that is written is not inherited");

            // And the arch that was NOT given one still inherits, rather than picking
            // up its neighbour's.
            let amd = arch_row(&prices, "linux/amd64");
            assert_eq!(amd.mu, 1_000_000);
            assert!(amd.inherited);
        }

        #[test]
        fn a_per_arch_row_writes_under_its_own_architecture() {
            // The row is read from `pricing.BY_ARCH.<arch>.<key>` and must be written
            // back there. Writing to `pricing.<key>` instead would silently retune
            // every architecture from a row labelled with one.
            let prices = prices_for(
                "paths",
                "pricing:\n  RAM_MU_PER_GIB_HOUR: 1000000\n",
            );
            let arm = arch_row(&prices, "linux/arm64");
            assert_eq!(
                super::super::yq_path_expression(&arm.config_path()),
                ".[\"pricing\"][\"BY_ARCH\"][\"linux/arm64\"][\"RAM_MU_PER_GIB_HOUR\"]"
            );
            assert_eq!(arm.config_label(), "pricing.BY_ARCH.linux/arm64.RAM_MU_PER_GIB_HOUR");

            let scalar = prices
                .iter()
                .find(|entry| entry.arch.is_none() && entry.key == "RAM_MU_PER_GIB_HOUR")
                .unwrap();
            assert_eq!(
                super::super::yq_path_expression(&scalar.config_path()),
                ".[\"pricing\"][\"RAM_MU_PER_GIB_HOUR\"]"
            );
            assert_eq!(scalar.config_label(), "pricing.RAM_MU_PER_GIB_HOUR");
        }

        #[test]
        fn only_memory_is_offered_per_architecture() {
            // The node hands a guest the vCPUs and the image it asked for whatever
            // architecture it is, so nothing else has a per-arch cost to recover.
            // Offering a per-arch CPU price here would let an operator write config the
            // node rejects (`config_validation._validate_pricing_by_arch`).
            let prices = prices_for("scope", "pricing:\n  RAM_MU_PER_GIB_HOUR: 1000000\n");
            let per_arch: Vec<&str> = prices
                .iter()
                .filter(|entry| entry.arch.is_some())
                .map(|entry| entry.key)
                .collect();
            assert!(
                per_arch.iter().all(|key| *key == "RAM_MU_PER_GIB_HOUR"),
                "a non-memory price was offered per arch: {per_arch:?}"
            );
        }

        #[test]
        fn the_reserve_defaults_match_the_nodes_and_config_overrides_win() {
            // The page advises against the overhead the node will ACTUALLY apply, so an
            // operator who has measured their own guest kernel and corrected the config
            // must be advised against their figure, not against the shipped default.
            let dir = std::env::temp_dir()
                .join(format!("nodo-tui-reserve-{}", std::process::id()));
            fs::create_dir_all(&dir).unwrap();
            let config = dir.join("config.yaml");

            fs::write(&config, "pricing:\n  RAM_MU_PER_GIB_HOUR: 1\n").unwrap();
            let defaults = super::super::get_guest_kernel_reserves(&config);
            let amd = defaults
                .iter()
                .find(|(arch, _)| *arch == "linux/amd64")
                .unwrap()
                .1;
            let arm = defaults
                .iter()
                .find(|(arch, _)| *arch == "linux/arm64")
                .unwrap()
                .1;
            // The measured difference: amd64's kernel image, percpu areas and reserved
            // low memory cost more than arm64's. If these ever match, the per-arch
            // constant has stopped being per-arch.
            assert!(
                amd.fixed_mib > arm.fixed_mib,
                "amd64 measured costlier than arm64; the defaults must say so"
            );

            fs::write(
                &config,
                "virtualizers:\n  ch:\n    GUEST_KERNEL_RESERVE:\n      linux/amd64:\n        MIB: 64\n        RATIO: 0.1\n",
            )
            .unwrap();
            let overridden = super::super::get_guest_kernel_reserves(&config);
            let amd = overridden
                .iter()
                .find(|(arch, _)| *arch == "linux/amd64")
                .unwrap()
                .1;
            assert_eq!(amd.fixed_mib, 64);
            assert!((amd.ratio - 0.1).abs() < f64::EPSILON);
            // The arch that was not overridden keeps its measured default.
            let arm = overridden
                .iter()
                .find(|(arch, _)| *arch == "linux/arm64")
                .unwrap()
                .1;
            assert_eq!(arm.fixed_mib, 32);

            let _ = fs::remove_dir_all(&dir);
        }
    }

    use super::*;

    #[test]
    fn parses_the_older_single_wallet_output() {
        // No ledger named, because there was only ever one. Kept working so a TUI does
        // not go blank against a node that has not been updated.
        let output = "Nodo service is currently running.\n\
Nodo version: abc123\n\
Nodo address: 10.0.0.1:5000\n\
Reputation Proof ID: proof-id\n\
Wallet: 9wallet, Amount: 1.25 ERGs\n\
Cold Wallet: 9cold\n";
        let info = parse_node_info(output);
        assert_eq!(info.service_status, "running");
        assert_eq!(info.wallets.len(), 1);
        assert_eq!(info.wallets[0].address, "9wallet");
        assert_eq!(info.wallets[0].balance, Some(1.25));
        assert_eq!(info.wallets[0].cold_address, "9cold");
    }

    /// The string every opinion about this node is keyed by.
    #[test]
    fn parses_the_node_id() {
        let output = "Nodo service is currently running.\n\
Node id: 3f2a91c0deadbeef3f2a91c0deadbeef3f2a91c0deadbeef3f2a91c0deadbeef\n\
Nodo address: 10.0.0.1:5000\n";

        let info = parse_node_info(output);

        assert_eq!(
            info.node_id,
            "3f2a91c0deadbeef3f2a91c0deadbeef3f2a91c0deadbeef3f2a91c0deadbeef"
        );
        // The address line is still an address, not an id: the two are adjacent in
        // the output and both end in something that looks like a value.
        assert_eq!(info.address, "10.0.0.1:5000");
    }

    /// A node with no identity mnemonic is an ordinary state, and `nodo info` says
    /// so in prose. Storing that prose as the id would put "unavailable (no identity
    /// mnemonic yet)" on the card in the place a key belongs, where it reads as a
    /// key -- and would be compared against one.
    #[test]
    fn an_unavailable_node_id_is_no_id_rather_than_a_sentence() {
        for line in [
            "Node id: unavailable (no identity mnemonic yet)",
            "Node id: unavailable (some error)",
        ] {
            let info = parse_node_info(&format!("{line}\n"));
            assert_eq!(info.node_id, "", "{line}");
        }
    }

    /// A node that has not been updated prints no such line, and must not make the
    /// rest of the output unreadable.
    #[test]
    fn output_without_a_node_id_still_parses() {
        let info = parse_node_info("Nodo service is currently running.\nNodo version: abc\n");

        assert_eq!(info.node_id, "");
        assert_eq!(info.version, "abc");
    }

    /// `nodo info` is where this string comes from, so the prefix the TUI strips has
    /// to be the prefix nodo.py prints. Read rather than run: a Rust test suite has
    /// no interpreter to hand, and the two drifting apart shows as a blank field.
    #[test]
    fn the_node_id_prefix_matches_what_nodo_info_prints() {
        let python = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/../../../nodo.py"))
            .expect("nodo.py ships with the repository");

        assert!(
            python.contains("f\"Node id: {node_id}\""),
            "nodo.py no longer prints `Node id: <id>`, which is what the TUI reads"
        );
    }

    #[test]
    fn parses_one_block_per_payment_system() {
        let output = "Nodo service is currently running.\n\
Reputation Proof ID: proof-id\n\
ergo: Wallet: 9wallet, Amount: 1.25 ERG\n\
ergo: Cold Wallet: 9cold\n\
bitcoin: Wallet: bc1qxyz, Amount: 0.5 BTC\n";
        let info = parse_node_info(output);

        assert_eq!(info.wallets.len(), 2);
        assert_eq!(info.wallets[0].ledger, "ergo");
        assert_eq!(info.wallets[0].balance, Some(1.25));
        // The unit comes off the line: it used to trim a literal "ERGs", which is
        // exactly what stops parsing when a second chain starts printing BTC.
        assert_eq!(info.wallets[0].unit, "ERG");
        assert_eq!(info.wallets[0].cold_address, "9cold");

        assert_eq!(info.wallets[1].ledger, "bitcoin");
        assert_eq!(info.wallets[1].address, "bc1qxyz");
        assert_eq!(info.wallets[1].balance, Some(0.5));
        assert_eq!(info.wallets[1].unit, "BTC");
        // Sweeping nowhere is the default, and it must not inherit the line above it.
        assert_eq!(info.wallets[1].cold_address, "");
    }

    #[test]
    fn a_cold_line_is_matched_by_ledger_and_not_by_position() {
        // A contract that sweeps nowhere prints no cold line at all, so the lines do
        // not alternate and a positional match would file one under the wrong chain.
        let output = "bitcoin: Wallet: bc1qxyz, Amount: 0.5 BTC\n\
ergo: Wallet: 9wallet, Amount: 1.25 ERG\n\
ergo: Cold Wallet: 9cold\n";
        let info = parse_node_info(output);
        assert_eq!(info.wallets[0].cold_address, "");
        assert_eq!(info.wallets[1].cold_address, "9cold");
    }

    #[test]
    fn a_label_with_a_space_is_not_read_as_a_ledger() {
        // "Nodo address: …" splits on ": " too; taking it for a ledger tag would
        // invent a wallet out of every labelled line.
        let info = parse_node_info("Nodo address: 10.0.0.1:5000\n");
        assert!(info.wallets.is_empty());
        assert_eq!(info.address, "10.0.0.1:5000");
    }

    #[test]
    fn a_node_that_cannot_read_a_wallet_reports_no_balance_rather_than_zero() {
        // `print_payment_info` says so in words when a wallet is unreachable; zero
        // would read as an empty wallet, which is a different fact.
        let info = parse_node_info("ergo: wallet unavailable (node unreachable)\n");
        assert!(info.wallets.is_empty());
    }

    #[test]
    fn flattens_all_yaml_leaf_values_and_masks_secrets() {
        let value: Value = serde_yaml::from_str(
            "network:\n  port: 5000\nidentity:\n  MNEMONIC: name words\nledgers:\n  ergo:\n    WALLET_MNEMONIC: secret words\nservers:\n  - name: packer\n    id: abc\nempty: []\n",
        )
        .unwrap();
        let mut entries = Vec::new();
        flatten_yaml(&value, &mut Vec::new(), &mut entries);
        let paths: Vec<_> = entries.iter().map(|entry| entry.path.as_str()).collect();
        assert!(paths.contains(&"network.port"));
        assert!(paths.contains(&"servers[0].id"));
        assert!(paths.contains(&"empty"));
        let mnemonic = entries
            .iter()
            .find(|entry| entry.path.ends_with("WALLET_MNEMONIC"))
            .unwrap();
        assert!(mnemonic.secret);
        assert_eq!(mnemonic.display_value(), "•••••••• (set)");

        // The node's name is a secret of the same kind, and losing it is worse: it
        // orphans every deposit and every reputation entry recorded against this node.
        let identity = entries
            .iter()
            .find(|entry| entry.path == "identity.MNEMONIC")
            .unwrap();
        assert!(identity.secret);
        assert_eq!(identity.display_value(), "•••••••• (set)");
    }

    #[test]
    fn editor_preserves_ambiguous_string_types() {
        let value: Value = serde_yaml::from_str("value: 'true'\nempty: ''\n").unwrap();
        let mut entries = Vec::new();
        flatten_yaml(&value, &mut Vec::new(), &mut entries);
        let string_bool = entries.iter().find(|entry| entry.path == "value").unwrap();
        assert_eq!(string_bool.value_type, "string");
        assert!(matches!(
            serde_yaml::from_str::<Value>(&string_bool.edit_value).unwrap(),
            Value::String(_)
        ));
    }

    fn config_entry(path: &str, value: &str, edit_value: &str, value_type: &str, secret: bool) -> ConfigEntry {
        ConfigEntry {
            path: path.to_string(),
            path_segments: path
                .split('.')
                .map(|key| ConfigPathSegment::Key(key.to_string()))
                .collect(),
            value: value.to_string(),
            edit_value: edit_value.to_string(),
            value_type: value_type.to_string(),
            secret,
            running: None,
        }
    }

    fn select_config_entry(app: &mut App, entry: ConfigEntry) {
        app.config_tree_state.select(entry_tokens(&entry));
        app.config_all = vec![entry];
    }

    /// An app on the All page whose tree is the real `flatten_yaml` reading of
    /// `yaml`, so a list is a leaf or a section here for exactly the reason it is one
    /// on screen.
    fn on_config_page(yaml: &str) -> App {
        let document: Value = serde_yaml::from_str(yaml).unwrap();
        let mut entries = Vec::new();
        flatten_yaml(&document, &mut Vec::new(), &mut entries);
        let mut app = App::default();
        app.tabs.index = Page::ALL
            .iter()
            .position(|page| *page == Page::Config)
            .unwrap();
        app.config_all = entries;
        app
    }

    fn key(path: &str) -> Vec<String> {
        path.split('.').map(ToString::to_string).collect()
    }

    #[test]
    fn an_empty_list_can_be_added_to_where_it_sits() {
        // `service_networks.blacklist: []` is a leaf: there is no element to select,
        // so `a` has to work on the list itself or the list can never be filled.
        let mut app = on_config_page("service_networks:\n  blacklist: []\n");
        app.config_tree_state
            .select(key("service_networks.blacklist"));

        assert_eq!(
            app.selected_list_path(),
            Some(vec![
                ConfigPathSegment::Key("service_networks".to_string()),
                ConfigPathSegment::Key("blacklist".to_string()),
            ])
        );
    }

    #[test]
    fn a_populated_list_can_be_added_to_from_the_list_or_from_an_element() {
        // Once it has elements the list is a section with no entry of its own, and
        // the cursor sits on an element after every add -- both have to work.
        let mut app = on_config_page("service_networks:\n  blacklist: [\"*.a\", \"*.b\"]\n");
        let list = vec![
            ConfigPathSegment::Key("service_networks".to_string()),
            ConfigPathSegment::Key("blacklist".to_string()),
        ];

        app.config_tree_state
            .select(key("service_networks.blacklist"));
        assert_eq!(app.selected_list_path(), Some(list.clone()));

        app.config_tree_state.select(vec![
            "service_networks".to_string(),
            "blacklist".to_string(),
            "[1]".to_string(),
        ]);
        assert_eq!(app.selected_list_path(), Some(list));
    }

    #[test]
    fn a_scalar_is_not_a_list_to_add_to() {
        let mut app = on_config_page("network:\n  GATEWAY_PORT: 8080\n");
        app.config_tree_state.select(key("network.GATEWAY_PORT"));

        assert_eq!(app.selected_list_path(), None);

        app.open_config_list_add();
        assert_eq!(app.input_mode, InputMode::Normal);
        assert!(app.status.contains("Select a list"), "{}", app.status);
    }

    #[test]
    fn only_an_element_can_be_removed() {
        let mut app = on_config_page(
            "network:\n  FREE_PORTS_RANGE:\n    - START: 50000\n      END: 60000\n",
        );

        // The element itself: removing it takes the whole range with it.
        app.config_tree_state.select(vec![
            "network".to_string(),
            "FREE_PORTS_RANGE".to_string(),
            "[0]".to_string(),
        ]);
        assert_eq!(
            app.selected_list_item(),
            Some(vec![
                ConfigPathSegment::Key("network".to_string()),
                ConfigPathSegment::Key("FREE_PORTS_RANGE".to_string()),
                ConfigPathSegment::Index(0),
            ])
        );

        // A key inside it is not: selecting START does not ask for the range to go.
        app.config_tree_state.select(vec![
            "network".to_string(),
            "FREE_PORTS_RANGE".to_string(),
            "[0]".to_string(),
            "START".to_string(),
        ]);
        assert_eq!(app.selected_list_item(), None);

        app.open_delete_config_item_confirm();
        assert_eq!(app.input_mode, InputMode::Normal);
        assert!(app.pending_action.is_none());
        assert!(app.status.contains("Select a list element"), "{}", app.status);
    }

    #[test]
    fn removing_an_element_asks_first_and_names_it() {
        let mut app = on_config_page("service_networks:\n  blacklist: [\"*.a\", \"*.b\"]\n");
        app.config_tree_state.select(vec![
            "service_networks".to_string(),
            "blacklist".to_string(),
            "[1]".to_string(),
        ]);

        app.open_delete_config_item_confirm();

        assert_eq!(app.input_mode, InputMode::Confirm);
        assert!(
            app.input_title.contains("service_networks.blacklist[1]"),
            "{}",
            app.input_title
        );
        assert!(matches!(
            app.pending_action,
            Some(PendingAction::DeleteConfigItem { ref path, .. })
                if path.last() == Some(&ConfigPathSegment::Index(1))
        ));
    }

    #[test]
    fn a_config_deletion_is_not_a_nodo_invocation() {
        // Every other confirmable action turns into the CLI command the operator
        // would type; this one goes through the same `yq` path as any config write,
        // because no `nodo` subcommand edits one key.
        assert!(pending_command(PendingAction::DeleteConfigItem {
            path: vec![ConfigPathSegment::Index(0)],
            label: "blacklist[0]".to_string(),
        })
        .is_none());
    }

    #[test]
    fn the_add_popup_appends_rather_than_overwriting() {
        let mut app = on_config_page("service_networks:\n  blacklist: []\n");
        app.config_tree_state
            .select(key("service_networks.blacklist"));
        app.open_config_list_add();

        assert_eq!(app.input_mode, InputMode::AddConfigItem);
        assert!(app.input.is_empty(), "the field starts blank, it is a new element");
        assert!(app.input_title.starts_with("Add to "), "{}", app.input_title);
        assert_eq!(
            yq_path_expression(app.edit_config_path.as_ref().unwrap()),
            ".[\"service_networks\"][\"blacklist\"]"
        );
    }

    #[test]
    fn a_leading_star_has_to_be_quoted_and_only_a_leading_one() {
        // Why the add popup's hint singles out a leading `*`: there it is YAML's alias
        // indicator, so the same check that keeps an ordinary edit well-formed rejects
        // it before yq is ever run. Anywhere else a `*` is ordinary text, and a
        // pattern like `dns:*` needs no quoting at all.
        assert!(serde_yaml::from_str::<Value>("*google.com").is_err());
        assert!(serde_yaml::from_str::<Value>("\"*google.com\"").is_ok());
        assert_eq!(
            serde_yaml::from_str::<Value>("dns:*").unwrap(),
            Value::String("dns:*".to_string())
        );
    }

    #[test]
    fn known_enum_values_covers_only_the_documented_keys() {
        assert_eq!(
            known_enum_values("network.DELEGATION_TUNNEL_POLICY"),
            Some(["auto", "always", "never"].as_slice())
        );
        assert_eq!(
            known_enum_values("hashing.HASH"),
            Some(["sha2_256", "sha3_256", "shake_256", "blake2b_256"].as_slice())
        );
        assert_eq!(
            known_enum_values("routing.tor.ENABLED"),
            Some(["auto", "true", "false"].as_slice())
        );
        assert_eq!(known_enum_values("packer.local"), None);
    }

    #[test]
    fn opening_the_editor_picks_the_widget_from_the_inferred_type() {
        let mut app = App::default();

        select_config_entry(&mut app, config_entry("virtualizers.qemu.ENABLE", "true", "true", "bool", false));
        app.open_config_editor();
        assert_eq!(app.edit_kind, EditKind::Bool);

        select_config_entry(&mut app, config_entry("timing.MANAGER_ITERATION_TIME", "30", "30", "number", false));
        app.open_config_editor();
        assert_eq!(app.edit_kind, EditKind::Number);

        select_config_entry(
            &mut app,
            config_entry("network.DELEGATION_TUNNEL_POLICY", "auto", "auto", "string", false),
        );
        app.open_config_editor();
        assert_eq!(
            app.edit_kind,
            EditKind::Enum(vec!["auto".to_string(), "always".to_string(), "never".to_string()])
        );

        select_config_entry(
            &mut app,
            config_entry("hashing.HASH", "sha3_256", "sha3_256", "string", false),
        );
        app.open_config_editor();
        assert_eq!(
            app.edit_kind,
            EditKind::Enum(vec![
                "sha2_256".to_string(),
                "sha3_256".to_string(),
                "shake_256".to_string(),
                "blake2b_256".to_string(),
            ])
        );

        select_config_entry(&mut app, config_entry("publisher.REPOSITORY", "owner/repo", "owner/repo", "string", false));
        app.open_config_editor();
        assert_eq!(app.edit_kind, EditKind::Text);

        // A secret always gets the plain text field, whatever its inferred type --
        // there's nothing meaningful to check/step/cycle in a value that is never shown.
        select_config_entry(
            &mut app,
            config_entry("ledgers.ergo.WALLET_MNEMONIC", "word word word", "word word word", "string", true),
        );
        app.open_config_editor();
        assert_eq!(app.edit_kind, EditKind::Text);
        assert!(app.input.is_empty());
    }

    /// The change this feature is about: `ui.DISPLAY_UNIT` used to be freeform text
    /// (any string was a "valid" YAML value, whether or not the node could resolve
    /// it) and is a picker now, same as `ui.THEME`.
    mod display_unit_picker {
        use super::*;

        #[test]
        fn with_nothing_configured_only_the_built_ins_and_custom_are_offered() {
            assert_eq!(
                display_unit_options(None),
                vec!["mu", "erg", CUSTOM_UNIT_OPTION]
            );
        }

        /// `btc` mirrors the node's own rule (`bitcoin/rate.py::display_units`):
        /// nothing at all until the ledger's rate is a positive number, because an
        /// invented rate would misprice every balance shown in it.
        #[test]
        fn bitcoin_is_offered_only_once_its_rate_is_set() {
            let unset = serde_yaml::from_str("ledgers:\n  bitcoin: {}\n").unwrap();
            assert_eq!(
                display_unit_options(Some(&unset)),
                vec!["mu", "erg", CUSTOM_UNIT_OPTION]
            );

            let zero = serde_yaml::from_str(
                "ledgers:\n  bitcoin:\n    payments:\n      MU_PER_SATOSHI: 0\n",
            )
            .unwrap();
            assert_eq!(
                display_unit_options(Some(&zero)),
                vec!["mu", "erg", CUSTOM_UNIT_OPTION]
            );

            let set = serde_yaml::from_str(
                "ledgers:\n  bitcoin:\n    payments:\n      MU_PER_SATOSHI: 2000000\n",
            )
            .unwrap();
            assert_eq!(
                display_unit_options(Some(&set)),
                vec!["mu", "erg", "btc", CUSTOM_UNIT_OPTION]
            );
        }

        #[test]
        fn units_already_declared_under_ui_units_are_offered_without_duplicates() {
            let document = serde_yaml::from_str(
                "ui:\n  UNITS:\n    usd: { MU_PER_UNIT: 500000000 }\n    mu: { MU_PER_UNIT: 1 }\n",
            )
            .unwrap();
            // `mu` is already built in, so it is not repeated even though it is also
            // (redundantly) declared under `ui.UNITS`.
            assert_eq!(
                display_unit_options(Some(&document)),
                vec!["mu", "erg", "usd", CUSTOM_UNIT_OPTION]
            );
        }

        #[test]
        fn the_config_page_offers_it_as_a_picker() {
            let mut app = App::default();
            select_config_entry(
                &mut app,
                config_entry("ui.DISPLAY_UNIT", "erg", "erg", "string", false),
            );
            app.open_config_editor();
            assert_eq!(
                app.edit_kind,
                EditKind::Enum(vec!["mu".to_string(), "erg".to_string(), CUSTOM_UNIT_OPTION.to_string()])
            );
        }

        /// Picking `custom…` must not write a unit literally named "custom" -- it has
        /// no rate, so `monetary.py::display_unit` would refuse the node on it.
        #[test]
        fn picking_custom_opens_the_new_unit_prompt_instead_of_writing_it() {
            let mut app = App::default();
            select_config_entry(
                &mut app,
                config_entry("ui.DISPLAY_UNIT", "erg", "erg", "string", false),
            );
            app.open_config_editor();
            app.input = CUSTOM_UNIT_OPTION.to_string();

            app.save_config_edit();

            assert_eq!(app.input_mode, InputMode::AddCustomUnit);
            assert!(app.input.is_empty(), "the name/rate prompt starts blank");
        }

        #[test]
        fn a_name_with_no_rate_is_rejected() {
            let existing = vec!["mu".to_string(), "erg".to_string()];
            assert!(parse_custom_unit("usd", &existing).is_err());
            assert!(parse_custom_unit("   ", &existing).is_err());
        }

        #[test]
        fn a_name_outside_letters_digits_and_underscore_is_rejected() {
            let existing = vec!["mu".to_string(), "erg".to_string()];
            assert!(parse_custom_unit("us-d 500000000", &existing).is_err());
            assert!(parse_custom_unit("$ 500000000", &existing).is_err());
        }

        #[test]
        fn a_zero_or_negative_or_unparseable_rate_is_rejected() {
            let existing = vec!["mu".to_string(), "erg".to_string()];
            assert!(parse_custom_unit("usd 0", &existing).is_err());
            assert!(parse_custom_unit("usd -5", &existing).is_err());
            assert!(parse_custom_unit("usd not-a-number", &existing).is_err());
        }

        /// Reusing a name already on offer -- built in, ledger-contributed or already
        /// declared -- would silently repoint an existing unit at a different rate.
        #[test]
        fn a_name_already_on_offer_is_rejected() {
            let existing = vec![
                "mu".to_string(),
                "erg".to_string(),
                "btc".to_string(),
                "usd".to_string(),
                CUSTOM_UNIT_OPTION.to_string(),
            ];
            assert!(parse_custom_unit("erg 500000000", &existing).is_err());
            assert!(parse_custom_unit("usd 500000000", &existing).is_err());
            assert!(parse_custom_unit("custom 500000000", &existing).is_err());
        }

        /// The happy path: a new name, lower-cased, with its rate carried through
        /// untouched -- `save_custom_unit` writes it exactly as typed, in MU.
        #[test]
        fn a_fresh_name_and_a_positive_rate_are_accepted() {
            let existing = vec!["mu".to_string(), "erg".to_string(), CUSTOM_UNIT_OPTION.to_string()];
            assert_eq!(
                parse_custom_unit("  USD   500000000  ", &existing),
                Ok(("usd".to_string(), "500000000".to_string()))
            );
        }

        /// An invalid submission leaves the prompt open with a reason, rather than
        /// silently discarding what was typed or closing on a value that was refused.
        #[test]
        fn an_invalid_submission_leaves_the_prompt_open() {
            let mut app = App::default();
            app.open_custom_unit_prompt();
            app.input = "not valid at all".to_string();

            app.save_custom_unit();

            assert_eq!(app.input_mode, InputMode::AddCustomUnit);
            assert!(!app.status.is_empty());
        }
    }

    #[test]
    fn arrow_keys_toggle_a_checkbox_both_ways() {
        let mut app = App::default();
        app.edit_kind = EditKind::Bool;
        app.input = "false".to_string();
        app.adjust_edit_value(1);
        assert_eq!(app.input, "true");
        app.adjust_edit_value(1);
        assert_eq!(app.input, "false");
    }

    #[test]
    fn arrow_keys_step_a_number_preserving_int_vs_float_shape() {
        let mut app = App::default();
        app.edit_kind = EditKind::Number;

        app.input = "30".to_string();
        app.adjust_edit_value(1);
        assert_eq!(app.input, "31");
        app.adjust_edit_value(-1);
        assert_eq!(app.input, "30");

        app.input = "2.5".to_string();
        app.adjust_edit_value(1);
        assert_eq!(app.input, "3.5");
    }

    #[test]
    fn the_enum_picker_walks_the_way_the_arrow_points_and_wraps_at_both_ends() {
        // Up is `adjust_edit_value(1)` (see the handler) and the options are drawn as
        // a vertical list in declaration order, so Up has to land on the option
        // *above* the marker. It used to land on the one below: the picker was the
        // only ↑/↓ in the TUI that moved against the key.
        let mut app = App {
            edit_kind: EditKind::Enum(vec![
                "auto".to_string(),
                "always".to_string(),
                "never".to_string(),
            ]),
            ..Default::default()
        };

        app.input = "always".to_string();
        app.adjust_edit_value(1);
        assert_eq!(app.input, "auto", "Up moves to the option above");
        app.adjust_edit_value(-1);
        assert_eq!(app.input, "always", "Down moves to the option below");
        app.adjust_edit_value(-1);
        assert_eq!(app.input, "never");
        app.adjust_edit_value(-1);
        assert_eq!(app.input, "auto", "Down past the last option wraps to the first");
        app.adjust_edit_value(1);
        assert_eq!(app.input, "never", "Up before the first wraps to the last");
    }

    #[test]
    fn the_hash_picker_does_not_discard_an_existing_hex_id() {
        // hashing.HASH also accepts an arbitrary hex hash-id (see
        // src/utils/hashing.py's resolve_hash_config), which the picker's four
        // canonical names cannot represent. Opening the editor on a node
        // already configured that way must show the hex id as-is, not snap it
        // to one of the four -- and character typing is unrestricted for Enum
        // (only Bool blocks it, in handler.rs), so it stays editable by hand.
        let mut app = App::default();
        let hex_id = "a7ffc6f8bf1ed76651c14756a061d662f580ff4de43b49fa82d80a4b80f8434a";
        select_config_entry(
            &mut app,
            config_entry("hashing.HASH", hex_id, hex_id, "string", false),
        );
        app.open_config_editor();
        assert_eq!(app.input, hex_id, "the existing value must survive opening the editor");
        assert_eq!(
            app.edit_kind,
            EditKind::Enum(vec![
                "sha2_256".to_string(),
                "sha3_256".to_string(),
                "shake_256".to_string(),
                "blake2b_256".to_string(),
            ])
        );

        // Cycling from a value the list does not contain must not panic --
        // adjust_edit_value falls back to treating it as index 0.
        app.adjust_edit_value(1);
        assert_eq!(app.input, "blake2b_256");
    }

    #[test]
    fn typing_in_a_filter_expands_and_selects_the_match_live_without_hiding_the_rest() {
        let mut app = App::default();
        app.config_all = vec![
            config_entry("network.GATEWAY_PORT", "5000", "5000", "number", false),
            config_entry("packer.local", "false", "false", "bool", false),
        ];
        app.input_mode = InputMode::FilterConfig;

        app.input = "gateway".to_string();
        app.on_input_changed();

        // The filter no longer hides anything: both sections are still present so
        // the surrounding context stays visible.
        assert_eq!(app.config_all.len(), 2);
        // The matching branch's ancestor is opened so the match is revealed...
        assert!(app
            .config_tree_state
            .opened()
            .contains(&vec!["network".to_string()]));
        // ...and the match itself is selected.
        assert_eq!(
            app.config_tree_state.selected(),
            &["network".to_string(), "GATEWAY_PORT".to_string()]
        );
        // Live expansion shouldn't require Enter to have been pressed.
        assert_eq!(app.config_filter, "gateway");
    }

    #[test]
    fn typing_in_the_log_filter_keeps_only_matching_lines_ignoring_case() {
        let dir = std::env::temp_dir().join(format!("nodo-log-filter-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let log = dir.join("app.log");
        std::fs::write(&log, "Tunnel open\nother\ntunnel closed\n").unwrap();
        let mut app = App::default();
        app.paths.log = log.clone();
        app.input_mode = InputMode::FilterLogs;

        app.input = "TUNNEL".to_string();
        app.on_input_changed();

        assert_eq!(app.log_filter, "TUNNEL");
        assert_eq!(app.node_logs, vec!["Tunnel open", "tunnel closed"]);
        std::fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn typing_while_editing_a_value_does_not_touch_the_filter() {
        let mut app = App::default();
        app.config_filter = "kept".to_string();
        app.input_mode = InputMode::EditConfig;
        app.input = "anything".to_string();
        app.on_input_changed();
        assert_eq!(app.config_filter, "kept");
    }

    #[test]
    fn only_actual_tokens_are_masked() {
        assert!(is_secret_path("publisher.TOKEN"));
        assert!(is_secret_path("publisher.FALLBACK_TOKEN"));
        assert!(!is_secret_path("reputation.TOTAL_REPUTATION_TOKEN_AMOUNT"));
        assert!(!is_secret_path("reputation.REPUTATION_PROOF_ID"));
    }

    #[test]
    fn current_example_config_is_fully_navigable() {
        let document: Value =
            serde_yaml::from_str(include_str!("../../../../config.example.yaml")).unwrap();
        let mut entries = Vec::new();
        flatten_yaml(&document, &mut Vec::new(), &mut entries);
        assert!(entries.len() > 100);
        assert!(entries
            .iter()
            .any(|entry| entry.path == "virtualizers.ch.MIN_MEM_MIB"));
        // core_services is a role -> id mapping (issue #232), not an array.
        assert!(entries
            .iter()
            .any(|entry| entry.path == "core_services.packer"));
        assert!(
            entries
                .iter()
                .find(|entry| entry.path == "ledgers.ergo.WALLET_MNEMONIC")
                .unwrap()
                .secret
        );
    }

    #[test]
    fn emits_safe_yq_paths() {
        let path = vec![
            ConfigPathSegment::Key("servers".to_string()),
            ConfigPathSegment::Index(1),
            ConfigPathSegment::Key("id".to_string()),
        ];
        assert_eq!(yq_path_expression(&path), ".[\"servers\"][1][\"id\"]");
    }

    #[test]
    fn formats_sizes_and_percentages() {
        assert_eq!(format_bytes(1_073_741_824), "1.0 GiB");
        assert_eq!(percent(25, 100), 25);
        assert_eq!(percent(1, 0), 0);
    }

    /// ←/→ walk the All tree; pages are cycled with Tab/Shift+Tab only.
    /// Editing the working day: what the keys move, and what reaches config.yaml.
    ///
    /// The arithmetic of a window lives in `crate::schedule` and is tested there. What
    /// is here is the part that can only go wrong in the page: which edge an arrow
    /// moves, that an edit is held rather than applied per keypress, and that applying
    /// it writes all four keys at once.
    mod working_hours {
        use super::*;
        use crate::schedule::{format_clock, parse_clock, Edge, OnClose};
        use super::super::schedule_writes;

        fn on_schedule_page(yaml: &str) -> App {
            let mut app = App::default();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Schedule)
                .unwrap();
            app.config_document = serde_yaml::from_str(yaml).ok();
            app
        }

        const NIGHT: &str = "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '22:00'\n      END: '06:00'\n  ON_CLOSE: refuse\n";
        const SPLIT: &str = "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '22:00'\n      END: '06:00'\n    - START: '12:00'\n      END: '13:00'\n  ON_CLOSE: refuse\n";

        /// Dragging an edge along the day bar (issue #414).
        ///
        /// The bar is the page's picture of the day, so moving an edge along it is
        /// the gesture that matches what the operator is looking at. These drive the
        /// real geometry -- the page is rendered first, and the coordinates come from
        /// the rect the draw recorded, not from arithmetic about where it ought to be.
        mod dragging_an_edge {
            use super::*;
            use ratatui::{backend::TestBackend, Terminal};

            /// Render the page so `schedule_bar` holds this frame's geometry.
            fn rendered(yaml: &str) -> App {
                let mut app = on_schedule_page(yaml);
                let mut terminal = Terminal::new(TestBackend::new(120, 40)).unwrap();
                terminal
                    .draw(|frame| crate::ui::render(&mut app, frame))
                    .unwrap();
                app
            }

            /// The column the bar draws `time` at.
            fn column_of(app: &App, time: &str) -> u16 {
                let bar = app.schedule_bar.expect("the page must record its bar");
                bar.x + parse_clock(time).unwrap() / bar.per_slot
            }

            fn window(app: &App) -> crate::schedule::Window {
                app.schedule().windows[0]
            }

            #[test]
            fn the_page_records_where_it_drew_the_bar() {
                let app = rendered(NIGHT);
                let bar = app.schedule_bar.expect("a bar");

                assert_eq!(bar.width % 24, 0, "the bar is a whole number of hours");
                assert_eq!(
                    bar.per_slot * (bar.width / 24),
                    60,
                    "every cell of an hour adds up to the hour"
                );
            }

            /// A press grabs the nearest edge and moves it at once, so a plain click
            /// is a one-step drag -- nothing has to be held to get an effect.
            #[test]
            fn a_press_moves_the_nearest_edge_to_the_pointer() {
                let mut app = rendered(NIGHT); // 22:00 -> 06:00
                let bar = app.schedule_bar.unwrap();

                // Nearer 22:00 than 06:00, so it is the opening that moves.
                app.click_at(column_of(&app, "21:00"), bar.y);

                assert_eq!(format_clock(window(&app).start), "21:00");
                assert_eq!(format_clock(window(&app).end), "06:00", "the other edge");
                assert_eq!(app.schedule_edge, Edge::Start);
            }

            /// Both edges, which is the whole ask: the closing time is draggable from
            /// its own end of the bar rather than only reachable by switching edges
            /// with the keyboard first.
            #[test]
            fn the_other_edge_drags_from_its_own_end_of_the_bar() {
                let mut app = rendered(NIGHT);
                let bar = app.schedule_bar.unwrap();

                app.click_at(column_of(&app, "05:00"), bar.y);

                assert_eq!(app.schedule_edge, Edge::End);
                assert_eq!(format_clock(window(&app).end), "05:00");
                assert_eq!(format_clock(window(&app).start), "22:00", "the other edge");
            }

            /// A drag keeps hold of the edge it grabbed. Re-picking the nearest edge
            /// on every motion event would hand the drag to the *other* edge the
            /// moment the pointer crossed the middle of the window: the dragged edge
            /// would appear to stick, and the other would jump.
            #[test]
            fn a_drag_keeps_the_edge_it_grabbed_even_past_the_middle() {
                let mut app = rendered("activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '09:00'\n      END: '18:00'\n  ON_CLOSE: refuse\n");
                let bar = app.schedule_bar.unwrap();

                // Grab the opening, then drag right past the middle of the window.
                app.click_at(column_of(&app, "09:30"), bar.y);
                assert_eq!(app.schedule_edge, Edge::Start);
                app.drag_schedule(column_of(&app, "16:00"), bar.y);

                assert_eq!(format_clock(window(&app).start), "16:00");
                assert_eq!(
                    format_clock(window(&app).end),
                    "18:00",
                    "the closing edge must not have been dragged instead"
                );
            }

            /// Releasing ends the gesture. Without it the edge follows the pointer
            /// around the screen afterwards.
            #[test]
            fn releasing_lets_go() {
                let mut app = rendered(NIGHT);
                let bar = app.schedule_bar.unwrap();
                app.click_at(column_of(&app, "21:00"), bar.y);

                app.release_schedule_drag();
                app.drag_schedule(column_of(&app, "03:00"), bar.y);

                assert_eq!(
                    format_clock(window(&app).start),
                    "21:00",
                    "the edge moved after the button was released"
                );
            }

            /// A drag that strays off the bar's row is still a drag: dropping it
            /// there would make the gesture need a steady hand.
            #[test]
            fn a_drag_that_wanders_off_the_row_keeps_working() {
                let mut app = rendered(NIGHT);
                let bar = app.schedule_bar.unwrap();
                app.click_at(column_of(&app, "21:00"), bar.y);

                app.drag_schedule(column_of(&app, "20:00"), bar.y + 3);

                assert_eq!(format_clock(window(&app).start), "20:00");
            }

            /// Nothing is written until Enter. A drag crosses a lot of values on the
            /// way to the one the operator means, and each of them would otherwise be
            /// a config write and a node restart.
            #[test]
            fn a_drag_edits_the_draft_and_writes_nothing() {
                let mut app = rendered(NIGHT);
                let bar = app.schedule_bar.unwrap();

                app.click_at(column_of(&app, "21:00"), bar.y);

                assert!(app.schedule_is_dirty(), "the draft holds the change");
                assert!(
                    !app.config_write_running(),
                    "a drag must not write config.yaml"
                );
            }

            /// A click elsewhere on the pane is not a drag, and must not grab
            /// anything.
            #[test]
            fn a_click_off_the_bar_grabs_nothing() {
                let mut app = rendered(NIGHT);
                let bar = app.schedule_bar.unwrap();

                // The axis row, one line above the bar itself.
                app.click_at(column_of(&app, "21:00"), bar.y - 1);

                assert!(app.schedule_drag.is_none());
                assert!(!app.schedule_is_dirty(), "nothing was moved");
            }
        }

        #[test]
        fn the_schedule_is_read_from_the_config_document() {
            let app = on_schedule_page(NIGHT);
            let schedule = app.schedule();
            assert!(schedule.enabled);
            assert_eq!(schedule.windows.len(), 1);
            assert_eq!(schedule.windows[0].start, parse_clock("22:00").unwrap());
            assert_eq!(schedule.windows[0].end, parse_clock("06:00").unwrap());
            assert_eq!(schedule.on_close, OnClose::Refuse);
            assert!(!app.schedule_is_dirty());
        }

        #[test]
        fn every_window_is_read_from_the_list() {
            let app = on_schedule_page(SPLIT);
            let schedule = app.schedule();
            assert_eq!(schedule.windows.len(), 2);
            assert_eq!(schedule.windows[1].start, parse_clock("12:00").unwrap());
            assert_eq!(schedule.windows[1].end, parse_clock("13:00").unwrap());
        }

        #[test]
        fn a_config_with_no_window_at_all_reads_as_always_open() {
            // What a node that has never been given hours looks like -- and what an
            // unparseable hour looks like too, since it cannot reach a running node:
            // `config_validation` stops the node on one.
            let app = on_schedule_page("network:\n  GATEWAY_PORT: 4040\n");
            assert!(app.schedule().always_open());
            assert!(!app.schedule_is_dirty());
        }

        #[test]
        fn the_arrows_move_the_selected_edge_of_the_selected_window_only() {
            let mut app = on_schedule_page(NIGHT);
            assert_eq!(app.schedule_edge, Edge::Start);

            app.on_right();
            let schedule = app.schedule();
            assert_eq!(schedule.windows[0].start, parse_clock("22:30").unwrap());
            assert_eq!(
                schedule.windows[0].end,
                parse_clock("06:00").unwrap(),
                "the far edge stayed"
            );

            app.on_up();
            assert_eq!(app.schedule_edge, Edge::End);
            app.on_left();
            let schedule = app.schedule();
            assert_eq!(schedule.windows[0].start, parse_clock("22:30").unwrap());
            assert_eq!(schedule.windows[0].end, parse_clock("05:30").unwrap());
        }

        #[test]
        fn an_edit_is_held_rather_than_applied_per_keypress() {
            // Applying each nudge would restart the node onto a schedule nobody chose:
            // 22:00→06:00 reached from 22:00→18:00 is a day shift, and `ON_CLOSE: stop`
            // would act on it.
            let mut app = on_schedule_page(NIGHT);
            app.on_right();
            app.on_right();

            assert!(app.schedule_is_dirty());
            assert!(
                app.config_task.is_none(),
                "moving an edge started a configuration write"
            );
            assert_eq!(
                app.schedule_saved().windows[0].start,
                parse_clock("22:00").unwrap(),
                "the file was changed before Enter"
            );
        }

        #[test]
        fn esc_gives_the_edit_up_and_leaves_the_saved_schedule() {
            let mut app = on_schedule_page(NIGHT);
            app.on_right();
            app.discard_schedule_draft();

            assert!(!app.schedule_is_dirty());
            assert_eq!(app.schedule().windows[0].start, parse_clock("22:00").unwrap());
        }

        #[test]
        fn an_hour_typed_by_hand_snaps_onto_the_grid_when_first_moved() {
            let mut app = on_schedule_page(
                "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '22:17'\n      END: '06:00'\n",
            );
            assert_eq!(
                app.schedule().windows[0].start,
                parse_clock("22:17").unwrap(),
                "shown as the file spells it"
            );

            app.on_right();
            assert_eq!(
                app.schedule().windows[0].start,
                parse_clock("23:00").unwrap(),
                "22:17 snaps to 22:30, then moves half an hour"
            );
        }

        #[test]
        fn w_turns_the_schedule_on_without_touching_its_hours() {
            let mut app = on_schedule_page(
                "activity_window:\n  ENABLED: false\n  WINDOWS:\n    - START: '09:00'\n      END: '18:00'\n",
            );
            assert!(app.schedule().always_open(), "off means open");

            app.toggle_schedule_enabled();
            let schedule = app.schedule();
            assert!(schedule.enabled);
            assert!(!schedule.always_open());
            assert_eq!(schedule.windows[0].start, parse_clock("09:00").unwrap());
            assert_eq!(schedule.windows[0].end, parse_clock("18:00").unwrap());
        }

        #[test]
        fn c_swaps_what_closing_time_does() {
            // From the safest to the most destructive: refuse, hibernate, stop (#344).
            let mut app = on_schedule_page(NIGHT);
            app.toggle_schedule_on_close();
            assert_eq!(app.schedule().on_close, OnClose::Hibernate);
            app.toggle_schedule_on_close();
            assert_eq!(app.schedule().on_close, OnClose::Stop);
            app.toggle_schedule_on_close();
            assert_eq!(app.schedule().on_close, OnClose::Refuse);
        }

        #[test]
        fn a_adds_an_empty_window_that_refuses_nothing_until_moved() {
            let mut app = on_schedule_page(NIGHT);
            app.add_schedule_window();
            let schedule = app.schedule();
            assert_eq!(schedule.windows.len(), 2);
            assert!(schedule.windows[1].is_empty());
            // The new window is selected, and its Start edge, so the arrows reach it
            // immediately rather than the operator having to find it first.
            assert_eq!(app.schedule_selected, 1);
            assert_eq!(app.schedule_edge, Edge::Start);
        }

        #[test]
        fn d_removes_the_selected_window() {
            let mut app = on_schedule_page(SPLIT);
            app.select_schedule_window(1);
            assert_eq!(app.schedule_selected, 1);
            app.remove_schedule_window();
            let schedule = app.schedule();
            assert_eq!(schedule.windows.len(), 1);
            assert_eq!(schedule.windows[0].start, parse_clock("22:00").unwrap());
        }

        #[test]
        fn brackets_cycle_the_selected_window_and_wrap() {
            let mut app = on_schedule_page(SPLIT);
            assert_eq!(app.schedule_selected, 0);
            app.select_schedule_window(1);
            assert_eq!(app.schedule_selected, 1);
            app.select_schedule_window(1);
            assert_eq!(app.schedule_selected, 0, "wraps back to the first window");
            app.select_schedule_window(-1);
            assert_eq!(app.schedule_selected, 1, "wraps the other way too");
        }

        #[test]
        fn the_node_is_open_in_either_window_of_a_split_schedule() {
            let app = on_schedule_page(SPLIT);
            let schedule = app.schedule();
            assert!(schedule.contains(parse_clock("23:00").unwrap()));
            assert!(schedule.contains(parse_clock("12:30").unwrap()));
            assert!(!schedule.contains(parse_clock("09:00").unwrap()));
        }

        #[test]
        fn applying_writes_the_windows_list_as_one_change() {
            // One backup, one yq run, one restart: the whole schedule is one decision,
            // and a node restarted mid-edit would be running a combination nobody
            // picked -- 22:00→06:00 arrived at through 22:00→18:00 is a day shift, and
            // `ON_CLOSE: stop` would act on it.
            let mut app = on_schedule_page(NIGHT);
            app.on_right();
            // Refuse, hibernate, stop: two presses reach `stop`.
            app.toggle_schedule_on_close();
            app.toggle_schedule_on_close();

            let (_, writes) = schedule_writes(&app.schedule());
            let keys: Vec<&str> = writes.iter().map(|(key, _)| key.as_str()).collect();
            assert_eq!(
                keys,
                vec![
                    "activity_window.ENABLED",
                    "activity_window.WINDOWS",
                    "activity_window.ON_CLOSE",
                ]
            );
            let written: Vec<&str> = writes.iter().map(|(_, value)| value.as_str()).collect();
            assert_eq!(written[0], "true");
            assert!(written[1].contains("22:30"), "{}", written[1]);
            assert!(written[1].contains("06:00"), "{}", written[1]);
            assert_eq!(written[2], "stop");
        }

        #[test]
        fn applying_nothing_starts_no_write() {
            // Reaches the spawn only when there is a change, so this also pins that a
            // no-op does not restart the node -- `tokio::spawn` off a runtime would
            // panic here if it did.
            let mut app = on_schedule_page(NIGHT);
            app.commit_schedule();
            assert!(app.config_task.is_none());

            // An edit that lands back where it started is not a change either.
            app.on_right();
            app.on_left();
            app.commit_schedule();
            assert!(app.config_task.is_none(), "a no-op restarted the node");
            assert!(!app.schedule_is_dirty());
        }

        #[test]
        fn the_label_says_what_is_being_applied() {
            let mut app = on_schedule_page(NIGHT);
            app.on_right();
            let (label, _) = schedule_writes(&app.schedule());
            assert!(
                label.contains(&format_clock(parse_clock("22:30").unwrap())),
                "label: {label}"
            );

            let mut always = app.schedule();
            always.enabled = false;
            assert!(
                schedule_writes(&always).0.contains("always open"),
                "a schedule that refuses nothing should say so"
            );

            let mut several = app.schedule();
            several.windows.push(schedule::Window {
                start: parse_clock("12:00").unwrap(),
                end: parse_clock("13:00").unwrap(),
            });
            assert!(
                schedule_writes(&several).0.contains("2 windows"),
                "label: {}",
                schedule_writes(&several).0
            );
        }
    }

    mod config_tree_navigation {
        use super::*;

        fn on_config_page() -> App {
            let mut app = App::default();
            app.tabs.index = Page::ALL.iter().position(|page| *page == Page::Config).unwrap();
            app
        }

        #[test]
        fn right_enters_a_branch_and_left_leaves_it() {
            let mut app = on_config_page();
            app.config_tree_state.select(vec!["network".to_string()]);

            app.on_right();
            assert!(
                app.config_tree_state.opened().contains(&vec!["network".to_string()]),
                "→ opens the selected branch"
            );

            app.on_left();
            assert!(
                !app.config_tree_state.opened().contains(&vec!["network".to_string()]),
                "← closes the branch it is standing in"
            );
        }

        #[test]
        fn left_steps_out_to_the_parent_once_the_branch_is_closed() {
            // The way out of a nested value: ← until there is nothing left to leave.
            let mut app = on_config_page();
            app.config_tree_state.select(vec![
                "virtualizers".to_string(),
                "ch".to_string(),
                "MIN_MEM_MIB".to_string(),
            ]);

            app.on_left();
            assert_eq!(
                app.config_tree_state.selected(),
                &["virtualizers".to_string(), "ch".to_string()]
            );
            app.on_left();
            assert_eq!(app.config_tree_state.selected(), &["virtualizers".to_string()]);
        }

        #[test]
        fn the_arrows_never_change_page() {
            // They used to be page navigation; a stray ← on All must no longer
            // throw the operator onto another page mid-edit.
            let mut app = on_config_page();
            app.config_tree_state.select(vec!["network".to_string()]);
            app.on_left();
            app.on_right();
            assert_eq!(app.page(), Page::Config);

            // And on a page with no tree they do nothing at all.
            app.tabs.index = Page::ALL.iter().position(|page| *page == Page::Logs).unwrap();
            app.on_left();
            app.on_right();
            assert_eq!(app.page(), Page::Logs);
        }
    }

    /// What a service really weighs (issue #414).
    ///
    /// The registry directory is what a service *adds* to the disk; its blocks are
    /// content-addressed and shared, and for a service whose bulk is one large layer
    /// they are nearly all of it. The page showed only the first figure, so a 2 GiB
    /// service could read as 4 KiB.
    mod service_size {
        use super::*;

        struct Registry {
            dir: PathBuf,
            services: PathBuf,
            blocks: PathBuf,
        }

        impl Registry {
            fn new(name: &str) -> Self {
                let dir = std::env::temp_dir().join(format!("nodo-tui-size-{name}"));
                let _ = fs::remove_dir_all(&dir);
                let services = dir.join("__registry__");
                let blocks = dir.join("__block__");
                fs::create_dir_all(&services).unwrap();
                fs::create_dir_all(&blocks).unwrap();
                Self {
                    dir,
                    services,
                    blocks,
                }
            }

            /// A service directory holding `parts` (local bytes, by index) and
            /// naming `blocks`, in the `_.json` shape `bee_rpc` writes.
            fn service(&self, id: &str, parts: &[usize], blocks: &[&str]) -> PathBuf {
                let dir = self.services.join(id);
                fs::create_dir_all(&dir).unwrap();
                let mut manifest = Vec::new();
                for (index, size) in parts.iter().enumerate() {
                    fs::write(dir.join(index.to_string()), vec![0u8; *size]).unwrap();
                    manifest.push(serde_json::json!(index));
                }
                for block in blocks {
                    manifest.push(serde_json::json!([block, 0]));
                }
                fs::write(
                    dir.join(SERVICE_MANIFEST),
                    serde_json::to_string(&manifest).unwrap(),
                )
                .unwrap();
                dir
            }

            /// A block file of `content` bytes.
            fn block(&self, id: &str, content: usize) {
                fs::write(self.blocks.join(id), vec![0u8; content]).unwrap();
            }

            /// A multiblock directory: `parts` of its own and sub-`blocks`, in the
            /// same `_.json` shape as a service.
            fn directory_block(&self, id: &str, parts: &[usize], blocks: &[&str]) {
                let dir = self.blocks.join(id);
                fs::create_dir_all(&dir).unwrap();
                let mut manifest = Vec::new();
                for (index, size) in parts.iter().enumerate() {
                    fs::write(dir.join(index.to_string()), vec![0u8; *size]).unwrap();
                    manifest.push(serde_json::json!(index));
                }
                for block in blocks {
                    manifest.push(serde_json::json!([block, 0]));
                }
                fs::write(dir.join(SERVICE_MANIFEST), serde_json::to_string(&manifest).unwrap())
                    .unwrap();
            }
        }

        impl Drop for Registry {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.dir);
            }
        }

        #[test]
        fn the_total_is_the_local_parts_plus_the_blocks() {
            let registry = Registry::new("total");
            registry.block("block-a", 4096);
            registry.block("block-b", 1024);
            let service = registry.service("svc", &[100, 200], &["block-a", "block-b"]);

            let total = service_total_size(&service, &registry.blocks, &HashMap::new());

            assert_eq!(total, Some(100 + 200 + 4096 + 1024));
        }

        /// Issue #438: a block counts its whole length, as the pinned `getsize` --
        /// and so `nodo services` -- counts it. This used to take a 36-byte pointer
        /// header off each one, after an older `getsize`.
        #[test]
        fn a_block_counts_its_whole_length_as_nodo_services_does() {
            let registry = Registry::new("whole-block");
            registry.block("block-a", 100);
            let service = registry.service("svc", &[], &["block-a"]);

            assert_eq!(service_total_size(&service, &registry.blocks, &HashMap::new()), Some(100));
        }

        /// A multiblock directory is measured by its own manifest, to any depth --
        /// not as the size of its directory entry.
        #[test]
        fn a_directory_block_is_its_expansion_not_its_dirent() {
            let registry = Registry::new("directory-block");
            registry.block("leaf", 3000);
            registry.directory_block("inner", &[200], &["leaf"]);
            registry.directory_block("outer", &[10], &["inner", "leaf"]);
            let service = registry.service("svc", &[1], &["outer"]);

            assert_eq!(
                service_total_size(&service, &registry.blocks, &HashMap::new()),
                Some(1 + 10 + (200 + 3000) + 3000)
            );
        }

        /// A block that names itself is refused, as `getsize` refuses it, rather than
        /// measured forever.
        #[test]
        fn a_block_that_contains_itself_has_no_total() {
            let registry = Registry::new("loop");
            registry.directory_block("ouroboros", &[1], &["ouroboros"]);
            let service = registry.service("svc", &[], &["ouroboros"]);

            assert_eq!(service_total_size(&service, &registry.blocks, &HashMap::new()), None);
        }

        /// The case the column exists for: a service that stores almost nothing of
        /// its own and weighs gigabytes.
        #[test]
        fn a_service_whose_bulk_is_shared_reads_far_larger_than_what_it_stores() {
            let registry = Registry::new("shared");
            registry.block("big", 8 * 1024 * 1024);
            let service = registry.service("svc", &[64], &["big"]);

            let stored = path_size(&service).unwrap();
            let total = service_total_size(&service, &registry.blocks, &HashMap::new()).unwrap();

            assert!(total > stored * 100, "stored {stored}, total {total}");
        }

        /// A total short by a block it could not find is the same number as one from
        /// a service that has none, and it reads as a measurement. Better to say
        /// nothing.
        #[test]
        fn a_missing_block_makes_the_total_unknown_rather_than_wrong() {
            let registry = Registry::new("missing");
            registry.block("present", 1024);
            let service = registry.service("svc", &[10], &["present", "pruned-away"]);

            assert_eq!(service_total_size(&service, &registry.blocks, &HashMap::new()), None);
        }

        /// `store_service` (src/utils/partial_service.py) uses a name of its own in the
        /// registry while it works, and a stop can leave it there.
        #[test]
        fn a_service_that_is_not_stored_yet_is_not_in_the_list() {
            let registry = Registry::new("staging");
            registry.service("svc", &[10], &[]);
            registry.service(".tmp-0a", &[10], &[]);
            let paths = Paths {
                registry: registry.services.clone(),
                blocks: registry.blocks.clone(),
                database: registry.dir.join("database.sqlite"),
                metadata: registry.dir.join("__metadata__"),
                ..Paths::discover()
            };
            let ids: Vec<_> = get_services(&paths).unwrap().into_iter().map(|s| s.id).collect();
            assert_eq!(ids, ["svc"]);
        }

        /// The node keeps no copy of a text of `contract/descriptors/` in the block
        /// directory: the table `descriptor_block` gives its place in the file.
        #[test]
        fn a_text_of_the_catalogue_counts_with_no_copy_of_it() {
            let registry = Registry::new("catalogue");
            registry.block("filesystem", 1024);
            registry.service("svc", &[10], &["filesystem", "document"]);
            let paths = Paths {
                registry: registry.services.clone(),
                blocks: registry.blocks.clone(),
                database: registry.dir.join("database.sqlite"),
                metadata: registry.dir.join("__metadata__"),
                ..Paths::discover()
            };
            let total = || get_services(&paths).unwrap()[0].total_size_bytes;
            // A database that has no table yet.
            assert_eq!(total(), None);

            let file = registry.dir.join("document.descriptor");
            fs::write(&file, vec![0u8; 5000]).unwrap();
            let metadata = fs::metadata(&file).unwrap();
            let connection = Connection::open(&paths.database).unwrap();
            connection
                .execute_batch(
                    "CREATE TABLE descriptor_block (block_id TEXT, path TEXT, offset INTEGER,
                        length INTEGER, size INTEGER, mtime_ns INTEGER);",
                )
                .unwrap();
            connection
                .execute(
                    "INSERT INTO descriptor_block VALUES ('document', ?1, 100, 4900, ?2, ?3)",
                    rusqlite::params![
                        file.to_str().unwrap(),
                        metadata.len() as i64,
                        metadata.mtime() * 1_000_000_000 + metadata.mtime_nsec()
                    ],
                )
                .unwrap();
            assert_eq!(total(), Some(10 + 1024 + 4900));

            // The text of a file that changed after the index was made is not known.
            fs::write(&file, vec![0u8; 5001]).unwrap();
            assert_eq!(total(), None);
            fs::remove_file(&file).unwrap();
            assert_eq!(total(), None);
        }

        /// Issue #438: the same cases as tests/test_services_sizes.py, so the CLI's
        /// `format_bytes` and this one cannot come to say one size two ways again.
        #[test]
        fn sizes_read_as_nodo_services_prints_them() {
            for (bytes, text) in [
                (0, "0 B"),
                (394, "394 B"),
                (1023, "1023 B"),
                (1024, "1.0 KiB"),
                (1536, "1.5 KiB"),
                (41_628_467, "39.7 MiB"),
                (5 * 1024 * 1024 * 1024, "5.0 GiB"),
            ] {
                assert_eq!(format_bytes(bytes), text, "{bytes} bytes");
            }
        }

        #[test]
        fn a_service_with_no_manifest_has_no_total() {
            let registry = Registry::new("no-manifest");
            let dir = registry.services.join("svc");
            fs::create_dir_all(&dir).unwrap();

            assert_eq!(service_total_size(&dir, &registry.blocks, &HashMap::new()), None);
        }

        /// A block id is a file name out of a manifest. One with a separator in it
        /// is refused rather than followed out of the block directory.
        #[test]
        fn a_block_id_is_never_a_path() {
            let registry = Registry::new("traversal");
            let service = registry.service("svc", &[], &["../../etc/passwd"]);

            assert_eq!(service_total_size(&service, &registry.blocks, &HashMap::new()), None);
        }

        /// The manifest name is `bee_rpc`'s, restated here so the TUI need not
        /// spawn an interpreter per service per refresh. Read rather than run: a
        /// Rust test suite has no interpreter to hand, and the two drifting apart
        /// would show as every total being quietly wrong.
        #[test]
        fn the_manifest_name_matches_bee_rpc() {
            let Ok(utils) = std::fs::read_to_string(
                "/opt/homebrew/lib/python3.11/site-packages/bee_rpc/utils.py",
            )
            .or_else(|_| {
                std::fs::read_to_string("/usr/lib/python3/dist-packages/bee_rpc/utils.py")
            }) else {
                // bee_rpc is a Python dependency and is not installed everywhere the
                // Rust suite runs. Skipping is honest; asserting against a file that
                // is not there would make this a test of the build machine.
                return;
            };

            assert!(
                utils.contains(&format!("METADATA_FILE_NAME = '{SERVICE_MANIFEST}'")),
                "bee_rpc no longer names its manifest {SERVICE_MANIFEST}"
            );
        }
    }

    /// What the Instances page could not answer: how long has this been running,
    /// how long can it keep running, and whose work is it.
    mod instance_lifetime {
        use super::*;

        fn burning(balance: &str, mu_per_hour: Option<f64>) -> Instance {
            Instance {
                id: "inst-1".to_string(),
                name: "worker".to_string(),
                ip: String::new(),
                service: String::new(),
                balance: balance.to_string(),
                virtualizer: "ch".to_string(),
                memory_limit: 0,
                disk_limit: 0,
                vcpus: None,
                usage: InstanceUsage::default(),
                location: "local".to_string(),
                father_id: String::new(),
                mu_per_minute: mu_per_hour.map(|rate| rate / 60.0),
                mu_per_hour,
                consumption_samples: None,
                consumption_age_secs: None,
                energy_watts: None,
                energy_share: None,
                revive: crate::app::InstanceRevive::default(),
                age_secs: None,
                client: InstanceClient::None,
            }
        }

        /// The arithmetic the operator was doing by hand: balance divided by the
        /// rate beside it.
        #[test]
        fn a_balance_over_a_burn_rate_is_a_duration() {
            // 7200 MU at 3600 MU/h is two hours.
            let remaining = burning("7200", Some(3600.0)).remaining_secs();
            assert_eq!(remaining, Some(7200.0));
        }

        /// Three unknowns that would each be wrong as a number.
        #[test]
        fn a_lifetime_that_cannot_be_projected_is_not_projected() {
            // Never charged: there is no rate to divide by, and "forever" would be a
            // claim about prices this instance has not been billed at yet.
            assert_eq!(burning("7200", None).remaining_secs(), None);
            // Costs nothing, so the balance is not being spent at all. That is not a
            // duration; rendering it as one would put an enormous number on screen.
            assert_eq!(burning("7200", Some(0.0)).remaining_secs(), None);
            // A delegated instance's balance lives on the owning peer, and the column
            // holds the em dash the page renders rather than a figure.
            assert_eq!(burning("—", Some(3600.0)).remaining_secs(), None);
        }

        /// Zero is a reading, not an unknown: this instance's balance is already
        /// spent and the next maintenance tick stops it.
        #[test]
        fn an_exhausted_balance_reads_as_no_time_left_rather_than_as_unknown() {
            assert_eq!(burning("0", Some(3600.0)).remaining_secs(), Some(0.0));
            assert_eq!(burning("-500", Some(3600.0)).remaining_secs(), Some(0.0));
        }

        /// A `father_id` is three different things wearing the same clothes.
        #[test]
        fn a_father_id_is_resolved_to_what_it_actually_is() {
            let dir = std::env::temp_dir().join("nodo-tui-test-instance-clients");
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            let database = dir.join("database.sqlite");
            let connection = Connection::open(&database).unwrap();
            connection
                .execute_batch(
                    "CREATE TABLE clients (id TEXT PRIMARY KEY);
                     INSERT INTO clients (id) VALUES ('client-abc');",
                )
                .unwrap();

            let mut instances = vec![
                Instance {
                    father_id: "client-abc".to_string(),
                    ..burning("0", None)
                },
                Instance {
                    id: "child".to_string(),
                    father_id: "inst-1".to_string(),
                    ..burning("0", None)
                },
                Instance {
                    father_id: "dev-7f3a".to_string(),
                    ..burning("0", None)
                },
                Instance {
                    father_id: "gone-forever".to_string(),
                    ..burning("0", None)
                },
                Instance {
                    // What the Python side writes for "no parent": a spelling of
                    // absence, not an id to go looking for.
                    father_id: "None".to_string(),
                    ..burning("0", None)
                },
            ];

            resolve_instance_clients(&connection, &mut instances);

            assert_eq!(
                instances[0].client,
                InstanceClient::Client("client-abc".to_string())
            );
            assert_eq!(
                instances[1].client,
                InstanceClient::Instance("inst-1".to_string())
            );
            assert_eq!(instances[2].client, InstanceClient::Dev("dev-7f3a".to_string()));
            // Not rounded to "client": claiming somebody is paying for this when the
            // requester is gone is the one answer that would mislead.
            assert_eq!(
                instances[3].client,
                InstanceClient::Unknown("gone-forever".to_string())
            );
            assert_eq!(instances[4].client, InstanceClient::None);

            let _ = fs::remove_dir_all(&dir);
        }

        /// The TUI opens whatever database is on disk, including one the running
        /// node has not migrated. A missing column must cost the column, not the
        /// page -- which is exactly how the Peers page came to list nobody.
        #[test]
        fn a_database_without_launched_at_still_lists_its_instances() {
            let dir = std::env::temp_dir().join("nodo-tui-test-no-launched-at");
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            let database = dir.join("database.sqlite");
            Connection::open(&database)
                .unwrap()
                .execute_batch(
                    "CREATE TABLE local_instances (id TEXT PRIMARY KEY, name TEXT, ip TEXT,
                        father_id TEXT, balance_mu TEXT, mem_limit INTEGER,
                        disk_space INTEGER, cpu_period INTEGER, cpu_quota INTEGER,
                        serialized_instance TEXT, service_id TEXT, virtualizer TEXT);
                     INSERT INTO local_instances (id, name, balance_mu) VALUES ('a', 'w', '10');",
                )
                .unwrap();
            let mut paths = Paths::discover();
            paths.database = database;

            let instances = get_instances(&paths, &HashMap::new())
                .expect("a database without the column must still list instances");

            assert_eq!(instances.len(), 1);
            // The column is missing, so the age is unknown -- not zero, which would
            // date every instance to this second.
            assert_eq!(instances[0].age_secs, None);
            let _ = fs::remove_dir_all(&dir);
        }

        /// And with the column, it is read.
        #[test]
        fn launched_at_becomes_an_age() {
            let dir = std::env::temp_dir().join("nodo-tui-test-launched-at");
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            let database = dir.join("database.sqlite");
            Connection::open(&database)
                .unwrap()
                .execute_batch(
                    "CREATE TABLE local_instances (id TEXT PRIMARY KEY, name TEXT, ip TEXT,
                        father_id TEXT, balance_mu TEXT, mem_limit INTEGER,
                        disk_space INTEGER, cpu_period INTEGER, cpu_quota INTEGER,
                        serialized_instance TEXT, service_id TEXT, virtualizer TEXT,
                        launched_at DATETIME);
                     INSERT INTO local_instances (id, name, balance_mu, launched_at)
                     VALUES ('a', 'w', '10', datetime('now', '-2 hours'));
                     INSERT INTO local_instances (id, name, balance_mu, launched_at)
                     VALUES ('b', 'x', '10', NULL);",
                )
                .unwrap();
            let mut paths = Paths::discover();
            paths.database = database;

            let instances = get_instances(&paths, &HashMap::new()).unwrap();
            let by_id = |id: &str| {
                instances
                    .iter()
                    .find(|instance| instance.id == id)
                    .unwrap()
                    .age_secs
            };

            let two_hours = by_id("a").expect("a recorded launch has an age");
            assert!((two_hours - 7200.0).abs() < 60.0, "{two_hours}");
            // A row from before the column: not recorded, which is not "just now".
            assert_eq!(by_id("b"), None);
            let _ = fs::remove_dir_all(&dir);
        }

        /// A dead instance has its own page; INSTANCES lists only the live ones, local
        /// and delegated.
        #[test]
        fn a_dead_instance_is_not_listed_as_live() {
            let dir = std::env::temp_dir().join("nodo-tui-test-live-only");
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            let database = dir.join("database.sqlite");
            Connection::open(&database)
                .unwrap()
                .execute_batch(
                    "CREATE TABLE local_instances (id TEXT PRIMARY KEY, name TEXT, ip TEXT,
                        father_id TEXT, balance_mu TEXT, mem_limit INTEGER,
                        disk_space INTEGER, cpu_period INTEGER, cpu_quota INTEGER,
                        serialized_instance TEXT, service_id TEXT, virtualizer TEXT,
                        launched_at DATETIME, killed_at DATETIME, death_reason TEXT);
                     INSERT INTO local_instances (id, name, balance_mu, killed_at, death_reason)
                     VALUES ('alive', 'w', '10', NULL, NULL);
                     INSERT INTO local_instances (id, name, balance_mu, killed_at, death_reason)
                     VALUES ('dead', 'x', '10', '2026-01-01 10:00:00', 'father_stop');
                     CREATE TABLE delegated_instances (token_delegation TEXT, id TEXT,
                        peer_id TEXT, father_id TEXT, service_id TEXT, launched_at DATETIME,
                        killed_at DATETIME, death_reason TEXT);
                     INSERT INTO delegated_instances (id, killed_at) VALUES ('r-alive', NULL);
                     INSERT INTO delegated_instances (id, killed_at)
                     VALUES ('r-dead', '2026-01-01 10:00:00');",
                )
                .unwrap();
            let mut paths = Paths::discover();
            paths.database = database;

            let instances = get_instances(&paths, &HashMap::new()).unwrap();
            let mut ids: Vec<&str> = instances.iter().map(|instance| instance.id.as_str()).collect();
            ids.sort();

            assert_eq!(ids, ["alive", "r-alive"]);
            let _ = fs::remove_dir_all(&dir);
        }
    }

    /// `g` on the Services page: fetch a service this node does not hold (#438).
    mod getting_a_service {
        use super::*;
        use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};

        fn on_services_page() -> App {
            let mut app = App::default();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Services)
                .unwrap();
            app
        }

        #[test]
        fn g_opens_a_popup_asking_for_the_hash() {
            let mut app = on_services_page();
            let rt = tokio::runtime::Builder::new_current_thread().build().unwrap();
            rt.block_on(crate::handler::handle_key_events(
                KeyEvent::new(KeyCode::Char('g'), KeyModifiers::NONE),
                &mut app,
            ))
            .unwrap();

            assert_eq!(app.input_mode, InputMode::GetService);
            assert!(app.input.is_empty());
            assert!(app.command_task.is_none(), "nothing runs before a hash is given");
        }

        #[test]
        fn g_means_nothing_on_other_pages_it_is_not_bound_on() {
            let mut app = on_services_page();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Peers)
                .unwrap();
            app.open_get_service();
            assert_eq!(app.input_mode, InputMode::Normal);
        }

        #[test]
        fn a_hash_becomes_the_same_nodo_get_the_operator_would_type() {
            let hash = "AB".repeat(32);
            let (label, args) = get_service_command(&format!("  {hash} ")).unwrap();
            assert_eq!(args, vec!["get".to_string(), hash.to_lowercase()]);
            assert!(label.starts_with("Get service"), "{label}");
        }

        #[test]
        fn a_typo_is_answered_in_the_popup_rather_than_run() {
            let mut app = on_services_page();
            app.open_get_service();
            app.input = "not-a-hash".to_string();

            app.submit_get_service();

            assert_eq!(app.input_mode, InputMode::GetService, "still open to fix it");
            assert!(app.command_task.is_none());
            assert!(app.status.contains("hexadecimal"), "{}", app.status);
            assert!(get_service_command("   ").is_err());
        }

        #[test]
        fn the_verdict_is_the_commands_last_line() {
            assert_eq!(
                last_line("Asking known peers for ab...\nService ab retrieved.\n\n"),
                "Service ab retrieved."
            );
            assert_eq!(last_line(""), "");
        }
    }

    /// `e` on the Services page. The other key in this interface that spends.
    mod running_a_service {
        use super::*;

        fn on_services_page(services: Vec<Service>) -> App {
            let mut app = App::default();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Services)
                .unwrap();
            app.services = StatefulList::with_items(services);
            app.services.next();
            app
        }

        fn service(id: &str, tag: &str) -> Service {
            Service {
                id: id.to_string(),
                tag: tag.to_string(),
                size_bytes: 0,
                total_size_bytes: None,
            }
        }

        /// It used to launch on the keystroke. An instance is funded at launch and
        /// burns until something kills it, so a mistyped `e` spent money with no way
        /// to take it back.
        #[test]
        fn it_asks_before_spending_anything() {
            let mut app = on_services_page(vec![service("svc-abc", "hello-world")]);

            app.execute_selected_service();

            assert_eq!(app.input_mode, InputMode::Confirm);
            assert!(matches!(
                app.pending_action,
                Some(PendingAction::ExecuteService { ref id, .. }) if id == "svc-abc"
            ));
            assert!(app.command_task.is_none(), "nothing may run before the answer");
        }

        /// The question names what it costs, not just what it starts. "Run this?"
        /// is answerable without knowing it is a spend; this is the fact that makes
        /// the answer an informed one.
        #[test]
        fn the_question_says_what_it_costs() {
            let mut app = on_services_page(vec![service("svc-abc", "hello-world")]);

            app.execute_selected_service();

            assert!(app.input_title.contains("hello-world"), "{}", app.input_title);
            assert!(app.input_title.contains("burns"), "{}", app.input_title);
            // Defaults to no, like every other confirmation here.
            assert!(app.input_title.contains("(y/N)"), "{}", app.input_title);
        }

        /// An untagged service is named by its id rather than by a blank, so the
        /// question is never "Run ?".
        #[test]
        fn an_untagged_service_is_named_by_its_id() {
            let mut app = on_services_page(vec![service("svc-abcdef0123456789aa", "  ")]);

            app.execute_selected_service();

            assert!(app.input_title.contains("svc-ab"), "{}", app.input_title);
            assert!(!app.input_title.contains("Run ?"), "{}", app.input_title);
        }

        #[test]
        fn confirming_runs_the_command_the_operator_would_type() {
            let (label, args) = pending_command(PendingAction::ExecuteService {
                id: "svc-abc".to_string(),
                label: "hello-world".to_string(),
            })
            .expect("executing a service is a `nodo` invocation");

            // --no-input: `nodo` inherits this terminal, and must not ask on it.
            assert_eq!(args, vec!["execute", "--no-input", "svc-abc"]);
            assert_eq!(label, "Execute service hello-world");
        }

        #[test]
        fn with_nothing_selected_it_says_so_instead_of_asking() {
            let mut app = on_services_page(Vec::new());

            app.execute_selected_service();

            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(app.pending_action.is_none());
            assert!(app.status.contains("Select a service"), "{}", app.status);
        }
    }

    /// The KyA gate (issue #395).
    ///
    /// The two ways this fails *silently*: a gate that never comes up on a node that
    /// never accepted, and one that comes up every time on a node that did. Neither
    /// shows as an error.
    ///
    /// A test run has no terminal, so what is pinned is the state machine one would
    /// drive: the mode the gate sets, the keys routed to it, and what the answers do.
    mod kya_gate {
        use super::super::*;
        use crate::handler::{handle_key_events, handle_mouse_events};
        use crossterm::event::{
            KeyCode, KeyEvent, KeyEventKind, KeyEventState, KeyModifiers, MouseButton,
            MouseEvent, MouseEventKind,
        };

        /// A throwaway MAIN_DIR with a `storage/` in it, removed on drop.
        struct Install(PathBuf);

        impl Install {
            fn new(name: &str) -> Self {
                let path = std::env::temp_dir().join(format!("nodo-tui-kya-{name}"));
                let _ = fs::remove_dir_all(&path);
                fs::create_dir_all(path.join("storage")).unwrap();
                Self(path)
            }

            /// An `App` whose paths point at this install, with the gate applied --
            /// the same two steps `main.rs` takes, against a directory a test owns.
            fn app(&self) -> App {
                let mut app = App::default();
                app.paths.root = self.0.clone();
                app.paths.storage = self.0.join("storage");
                app.with_kya_gate()
            }

            fn accept_marker(&self) {
                fs::write(self.0.join("storage").join(KYA_MARKER), "").unwrap();
            }
        }

        impl Drop for Install {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }

        fn press(code: KeyCode) -> KeyEvent {
            KeyEvent {
                code,
                modifiers: KeyModifiers::NONE,
                kind: KeyEventKind::Press,
                state: KeyEventState::NONE,
            }
        }

        async fn send(app: &mut App, code: KeyCode) {
            handle_key_events(press(code), app).await.unwrap();
        }

        #[test]
        fn a_node_that_has_never_accepted_is_asked() {
            let install = Install::new("fresh");
            let app = install.app();

            assert!(app.awaiting_kya());
            assert_eq!(app.input_mode, InputMode::AcceptKya);
            assert!(app.details.is_some(), "the document should be on screen");
        }

        /// The same criterion the CLI uses, and the same file: an operator who
        /// accepted at a shell prompt is not asked again by the console.
        #[test]
        fn an_accepted_kya_is_not_asked_again() {
            let install = Install::new("accepted");
            install.accept_marker();

            let app = install.app();

            assert!(!app.awaiting_kya());
            assert_eq!(app.input_mode, InputMode::Normal);
        }

        /// And the marker is the one `src/commands/onboarding.py` writes, at the path
        /// it writes it to. This is the whole of the agreement between the two
        /// languages, so it is asserted literally rather than derived.
        #[test]
        fn the_marker_is_the_one_the_cli_writes() {
            let install = Install::new("marker-path");
            let app = install.app();

            assert_eq!(KYA_MARKER, ".acceptedkya");
            assert_eq!(
                app.paths.kya_marker(),
                install.0.join("storage").join(".acceptedkya")
            );
        }

        #[tokio::test]
        async fn accepting_records_it_and_lets_the_interface_start() {
            let install = Install::new("accept-key");
            let mut app = install.app();

            send(&mut app, KeyCode::Char('y')).await;

            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(app.running, "accepting must not quit");
            assert!(app.details.is_none(), "the overlay should be gone");
            assert!(
                app.paths.kya_marker().exists(),
                "accepting must write the marker the CLI reads"
            );
            // And it stays accepted: a second start does not ask.
            assert!(!install.app().awaiting_kya());
        }

        /// A refusal stops the node, exactly as `nodo`'s CLI exits 1 on one. There is
        /// no "declined but browsing" state, because that would make the console the
        /// way around the question.
        #[tokio::test]
        async fn declining_quits_without_recording_anything() {
            let install = Install::new("decline");
            let mut app = install.app();

            send(&mut app, KeyCode::Char('n')).await;

            assert!(!app.running, "declining must stop the TUI");
            assert!(
                !app.paths.kya_marker().exists(),
                "a refusal must not be recorded as an acceptance"
            );
        }

        /// Esc and q are the keys that mean "I am not doing this" everywhere else in
        /// this interface. A gate they merely dismissed would be a gate that could be
        /// walked past, so here they decline.
        #[tokio::test]
        async fn esc_and_q_decline_rather_than_dismiss() {
            for key in [KeyCode::Esc, KeyCode::Char('q')] {
                let install = Install::new("dismiss");
                let mut app = install.app();

                send(&mut app, key).await;

                assert!(!app.running, "{key:?} should have declined");
                assert!(!app.paths.kya_marker().exists());
            }
        }

        /// The reason the gate is an `InputMode` and the first arm of the handler: no
        /// page shortcut may leak past it. `r` refreshes, `d` deletes things, Tab
        /// changes page -- none of them may do anything while the question is open.
        #[tokio::test]
        async fn no_page_shortcut_leaks_through_the_gate() {
            let install = Install::new("leak");
            let mut app = install.app();
            let page = app.page();

            for key in [
                KeyCode::Tab,
                KeyCode::Char('r'),
                KeyCode::Char('d'),
                KeyCode::Char('e'),
                KeyCode::Char('a'),
                KeyCode::Char('c'),
                KeyCode::Char('p'),
                KeyCode::Char('/'),
                KeyCode::Enter,
                KeyCode::Char(' '),
            ] {
                send(&mut app, key).await;
                assert!(
                    app.awaiting_kya(),
                    "{key:?} got past the KyA gate"
                );
                assert_eq!(app.page(), page, "{key:?} changed page behind the gate");
                assert!(app.running, "{key:?} quit instead of doing nothing");
            }
        }

        /// The document is longer than the overlay on a small terminal, so it has to
        /// scroll -- a question nobody can read to the end of is not a question.
        #[tokio::test]
        async fn the_document_scrolls() {
            let install = Install::new("scroll");
            let mut app = install.app();

            send(&mut app, KeyCode::Down).await;
            assert_eq!(app.details.as_ref().unwrap().scroll, 1);
            send(&mut app, KeyCode::Up).await;
            assert_eq!(app.details.as_ref().unwrap().scroll, 0);
            // And it does not scroll off the top.
            send(&mut app, KeyCode::Up).await;
            assert_eq!(app.details.as_ref().unwrap().scroll, 0);
        }

        /// The mouse is ignored entirely: a click on the page behind the overlay
        /// would act on something the operator cannot see, and a wheel event aimed at
        /// whatever is underneath is indistinguishable from one aimed at the gate.
        #[test]
        fn the_mouse_does_nothing_while_the_gate_is_up() {
            let install = Install::new("mouse");
            let mut app = install.app();
            let page = app.page();

            let rt = tokio::runtime::Builder::new_current_thread().build().unwrap();
            for kind in [
                MouseEventKind::ScrollUp,
                MouseEventKind::ScrollDown,
                MouseEventKind::Down(MouseButton::Left),
                MouseEventKind::Down(MouseButton::Right),
            ] {
                rt.block_on(handle_mouse_events(
                    MouseEvent {
                        kind,
                        column: 4,
                        row: 1,
                        modifiers: KeyModifiers::NONE,
                    },
                    &mut app,
                ))
                .unwrap();
            }

            assert!(app.awaiting_kya());
            assert_eq!(app.page(), page);
            assert_eq!(app.details.as_ref().unwrap().scroll, 0);
        }

        /// A missing document is a broken install, not a refusal -- the rule
        /// `onboarding.py::accept_kya` already follows, and the one that keeps a
        /// released binary shipped without the docs tree usable. The operator is told
        /// what is missing and may still continue.
        #[test]
        fn a_missing_document_says_so_and_still_lets_the_operator_answer() {
            let install = Install::new("nodoc");
            let mut app = install.app();
            app.paths.root = install.0.join("does-not-exist");

            let view = kya_view(&app.paths);
            let text = view.lines.join("\n");

            assert!(text.contains("Could not read"), "{text}");
            assert!(text.contains("KyA.md"), "{text}");
            // Not a blank refusal: the substance is restated, so somebody can still
            // decide.
            assert!(text.contains("at your own risk"), "{text}");
        }

        /// A marker that cannot be written is annoying (asked again next start), not
        /// fatal. Refusing to start over a dotfile would turn a full or read-only
        /// `storage/` into a node nobody can look at, exactly when somebody needs to.
        #[test]
        fn a_marker_that_cannot_be_written_is_not_fatal() {
            let install = Install::new("unwritable");
            let mut app = install.app();
            // A path whose parent is a *file* can never be created.
            let blocked = install.0.join("blocked");
            fs::write(&blocked, "").unwrap();
            app.paths.storage = blocked.join("storage");

            app.accept_kya();

            assert!(app.running, "a failed marker write must not stop the node");
            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(
                app.status.contains("asked again"),
                "the operator should be told: {}",
                app.status
            );
        }

        /// The gate is applied in `main.rs`, before the draw loop. Read off the source
        /// because there is no way to run the real entry point from a test, and the
        /// failure it guards against -- somebody refactoring the line away -- is
        /// otherwise completely silent.
        ///
        /// The operator alerts are pinned in the same line for the same reason. Both
        /// are deliberately kept out of `App::new()` so that constructing an `App`
        /// consults no files; the cost of that decision is that the real program has
        /// to remember to ask, so the fact that it does is a test.
        #[test]
        fn main_asks_the_kya_before_it_draws_anything() {
            let main = include_str!("main.rs");
            assert!(
                main.contains("with_kya_gate()"),
                "main.rs must build its App behind the KyA gate"
            );
            assert!(
                main.contains("with_operator_alerts()"),
                "main.rs must switch on the operator alerts, or the banner never appears"
            );
            // Order matters: an unanswered KyA covers the whole screen, and polling
            // the alerts first means the banner is already correct underneath it
            // rather than one tick behind when the gate comes down.
            let alerts = main.find("with_operator_alerts()").unwrap();
            let gate = main.find("with_kya_gate()").unwrap();
            assert!(alerts < gate, "the alerts should be primed before the gate");
        }
    }

    /// The first-run profile picker (docs/proposals/profile-deck.md, phase 1).
    ///
    /// Pinned here is the state machine: it comes after the KyA and never before,
    /// it is not asked twice, and skipping records the marker without writing config.
    mod profile_gate {
        use super::super::*;
        use crate::handler::handle_key_events;
        use crossterm::event::{KeyCode, KeyEvent, KeyEventKind, KeyEventState, KeyModifiers};

        struct Install(PathBuf);

        impl Install {
            fn new(name: &str) -> Self {
                let path = std::env::temp_dir().join(format!("nodo-tui-profile-{name}"));
                let _ = fs::remove_dir_all(&path);
                fs::create_dir_all(path.join("storage")).unwrap();
                Self(path)
            }

            /// The same steps `main.rs` takes, against a directory a test owns.
            fn app(&self) -> App {
                let mut app = App::default();
                app.paths.root = self.0.clone();
                app.paths.storage = self.0.join("storage");
                app.with_kya_gate().with_profile_gate()
            }

            fn mark(&self, name: &str) {
                fs::write(self.0.join("storage").join(name), "").unwrap();
            }
        }

        impl Drop for Install {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }

        async fn send(app: &mut App, code: KeyCode) {
            let key = KeyEvent {
                code,
                modifiers: KeyModifiers::NONE,
                kind: KeyEventKind::Press,
                state: KeyEventState::NONE,
            };
            handle_key_events(key, app).await.unwrap();
        }

        #[test]
        fn the_marker_name_is_fixed() {
            let install = Install::new("marker");
            let app = install.app();

            assert_eq!(PROFILE_MARKER, ".profilepicked");
            assert_eq!(
                app.paths.profile_marker(),
                install.0.join("storage").join(".profilepicked")
            );
        }

        /// The KyA is the question the node is conditional on, so it covers the
        /// picker: with both unanswered the gate is the KyA.
        #[test]
        fn the_kya_comes_first() {
            let install = Install::new("order");
            let app = install.app();

            assert!(app.awaiting_kya());
            assert_eq!(app.input_mode, InputMode::AcceptKya);
        }

        #[tokio::test]
        async fn accepting_the_kya_opens_the_picker() {
            let install = Install::new("after-kya");
            let mut app = install.app();

            send(&mut app, KeyCode::Char('y')).await;

            assert_eq!(app.input_mode, InputMode::PickProfile);
            assert!(app.profile_first_run);
        }

        #[test]
        fn an_accepted_kya_with_no_profile_marker_opens_the_picker_at_start() {
            let install = Install::new("existing");
            install.mark(KYA_MARKER);

            let app = install.app();

            assert_eq!(app.input_mode, InputMode::PickProfile);
            assert!(app.profile_first_run);
        }

        #[test]
        fn an_answered_picker_is_not_shown_again() {
            let install = Install::new("answered");
            install.mark(KYA_MARKER);
            install.mark(PROFILE_MARKER);

            let app = install.app();

            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(!app.profile_first_run);
        }

        /// Without `with_profile_gate`, nothing consults the marker: the KyA tests and
        /// every rendering test keep their behaviour.
        #[test]
        fn the_picker_is_off_unless_main_asks_for_it() {
            let install = Install::new("off");
            install.mark(KYA_MARKER);
            let mut app = App::default();
            app.paths.root = install.0.clone();
            app.paths.storage = install.0.join("storage");

            let app = app.with_kya_gate();

            assert_eq!(app.input_mode, InputMode::Normal);
        }

        #[tokio::test]
        async fn skipping_records_the_marker_and_writes_nothing() {
            let install = Install::new("skip");
            install.mark(KYA_MARKER);
            let mut app = install.app();

            send(&mut app, KeyCode::Esc).await;

            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(app.running, "skipping must not quit");
            assert!(app.paths.profile_marker().exists());
            assert!(app.pending_action.is_none(), "skipping must not queue a write");
            assert!(!install.app().profile_first_run);
        }

        #[tokio::test]
        async fn choosing_records_the_marker_and_shows_the_diff() {
            let install = Install::new("choose");
            install.mark(KYA_MARKER);
            let mut app = install.app();
            // A profile whose keys differ from an empty config.
            app.config_document = None;

            send(&mut app, KeyCode::Enter).await;

            assert!(app.paths.profile_marker().exists());
            assert!(!app.profile_first_run);
            assert_eq!(app.input_mode, InputMode::ConfirmWrites);
        }

        /// Esc from POLICIES only closes: a second look at the profiles is not an
        /// answer to the first-run question and must not write a marker.
        #[tokio::test]
        async fn the_policies_picker_does_not_write_the_marker() {
            let install = Install::new("policies");
            install.mark(KYA_MARKER);
            let mut app = install.app();
            app.input_mode = InputMode::Normal;
            app.profile_first_run = false;
            app.tabs.index = Page::ALL.iter().position(|page| *page == Page::Cell).unwrap();

            app.open_profile_picker();
            assert_eq!(app.input_mode, InputMode::PickProfile);
            assert!(!app.profile_first_run);
            send(&mut app, KeyCode::Esc).await;

            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(!app.paths.profile_marker().exists());
        }

        #[tokio::test]
        async fn a_marker_that_cannot_be_written_is_not_fatal() {
            let install = Install::new("unwritable");
            install.mark(KYA_MARKER);
            let mut app = install.app();
            let blocked = install.0.join("blocked");
            fs::write(&blocked, "").unwrap();
            app.paths.storage = blocked.join("storage");

            send(&mut app, KeyCode::Esc).await;

            assert!(app.running);
            assert!(app.status.contains("shown again"), "{}", app.status);
        }

        /// An app with the picker open and the deck "drawn" at a known size.
        fn deck_app(install: &Install) -> App {
            install.mark(KYA_MARKER);
            let mut app = install.app();
            app.cell.profile = 0;
            app.deck_zones = crate::profile_deck_ui::layout(
                ratatui::layout::Rect::new(0, 0, 100, 32),
                cell::profiles().len(),
                true,
            );
            assert!(app.deck_zones.is_some());
            app
        }

        async fn click(app: &mut App, x: u16, y: u16) {
            use crate::handler::handle_mouse_events;
            use crossterm::event::{MouseButton, MouseEvent, MouseEventKind};
            handle_mouse_events(
                MouseEvent {
                    kind: MouseEventKind::Down(MouseButton::Left),
                    column: x,
                    row: y,
                    modifiers: KeyModifiers::NONE,
                },
                app,
            )
            .await
            .unwrap();
        }

        async fn wheel(app: &mut App, kind: crossterm::event::MouseEventKind) {
            use crate::handler::handle_mouse_events;
            use crossterm::event::MouseEvent;
            handle_mouse_events(
                MouseEvent {
                    kind,
                    column: 50,
                    row: 10,
                    modifiers: KeyModifiers::NONE,
                },
                app,
            )
            .await
            .unwrap();
        }

        fn centre(rect: ratatui::layout::Rect) -> (u16, u16) {
            (rect.x + rect.width / 2, rect.y + rect.height / 2)
        }

        #[tokio::test]
        async fn the_arrow_keys_turn_the_cards_and_wrap() {
            let install = Install::new("keys-arrows");
            let mut app = deck_app(&install);
            let count = cell::profiles().len();

            send(&mut app, KeyCode::Right).await;
            assert_eq!(app.cell.profile, 1);
            send(&mut app, KeyCode::Left).await;
            send(&mut app, KeyCode::Left).await;
            assert_eq!(app.cell.profile, count - 1, "left of the first wraps");
            send(&mut app, KeyCode::Right).await;
            assert_eq!(app.cell.profile, 0, "right of the last wraps");
            assert_eq!(app.input_mode, InputMode::PickProfile);
        }

        #[tokio::test]
        async fn h_l_tab_and_shift_tab_do_the_same() {
            let install = Install::new("keys-vi");
            let mut app = deck_app(&install);

            send(&mut app, KeyCode::Char('l')).await;
            send(&mut app, KeyCode::Tab).await;
            assert_eq!(app.cell.profile, 2);
            send(&mut app, KeyCode::Char('h')).await;
            send(&mut app, KeyCode::BackTab).await;
            assert_eq!(app.cell.profile, 0);
        }

        /// The plain list shown on a small terminal keeps its keys.
        #[tokio::test]
        async fn up_and_down_still_move_the_list() {
            let install = Install::new("keys-updown");
            let mut app = deck_app(&install);

            send(&mut app, KeyCode::Down).await;
            assert_eq!(app.cell.profile, 1);
            send(&mut app, KeyCode::Up).await;
            assert_eq!(app.cell.profile, 0);
        }

        #[tokio::test]
        async fn number_keys_home_and_end_jump() {
            let install = Install::new("keys-jump");
            let mut app = deck_app(&install);
            let count = cell::profiles().len();

            send(&mut app, KeyCode::Char('3')).await;
            assert_eq!(app.cell.profile, 2);
            send(&mut app, KeyCode::End).await;
            assert_eq!(app.cell.profile, count - 1);
            send(&mut app, KeyCode::Home).await;
            assert_eq!(app.cell.profile, 0);
            // A number with no profile behind it changes nothing.
            send(&mut app, KeyCode::Char('9')).await;
            assert_eq!(app.cell.profile, 0);
            assert_eq!(app.input_mode, InputMode::PickProfile);
        }

        #[tokio::test]
        async fn s_skips_like_escape() {
            let install = Install::new("keys-s");
            let mut app = deck_app(&install);

            send(&mut app, KeyCode::Char('s')).await;

            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(app.paths.profile_marker().exists());
        }

        #[tokio::test]
        async fn a_click_on_an_arrow_turns_the_card() {
            let install = Install::new("mouse-arrows");
            let mut app = deck_app(&install);
            let zones = app.deck_zones.clone().unwrap();

            let (x, y) = centre(zones.next);
            click(&mut app, x, y).await;
            assert_eq!(app.cell.profile, 1);
            let (x, y) = centre(zones.prev);
            click(&mut app, x, y).await;
            assert_eq!(app.cell.profile, 0);
        }

        #[tokio::test]
        async fn a_click_on_a_dot_goes_to_that_card() {
            let install = Install::new("mouse-dots");
            let mut app = deck_app(&install);
            let zones = app.deck_zones.clone().unwrap();

            let dot = zones.dots[3];
            click(&mut app, dot.x, dot.y).await;

            assert_eq!(app.cell.profile, 3);
        }

        #[tokio::test]
        async fn a_click_on_the_card_or_the_choose_button_chooses() {
            for target in ["card", "choose"] {
                let install = Install::new(&format!("mouse-choose-{target}"));
                let mut app = deck_app(&install);
                app.config_document = None;
                let zones = app.deck_zones.clone().unwrap();

                let (x, y) = centre(if target == "card" { zones.card } else { zones.choose });
                click(&mut app, x, y).await;

                assert_eq!(app.input_mode, InputMode::ConfirmWrites, "{target}");
                assert!(app.paths.profile_marker().exists(), "{target}");
            }
        }

        #[tokio::test]
        async fn a_click_on_skip_skips() {
            let install = Install::new("mouse-skip");
            let mut app = deck_app(&install);
            let zones = app.deck_zones.clone().unwrap();

            let (x, y) = centre(zones.skip);
            click(&mut app, x, y).await;

            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(app.paths.profile_marker().exists());
            assert!(app.pending_action.is_none());
        }

        /// A click on the frame, or on the page behind it, does nothing: the deck is
        /// a modal, and a click that fell through would act on a page nobody sees.
        #[tokio::test]
        async fn a_click_outside_the_parts_does_nothing() {
            let install = Install::new("mouse-outside");
            let mut app = deck_app(&install);
            let page = app.page();

            click(&mut app, 0, 0).await;
            click(&mut app, 99, 31).await;

            assert_eq!(app.input_mode, InputMode::PickProfile);
            assert_eq!(app.cell.profile, 0);
            assert_eq!(app.page(), page);
        }

        #[tokio::test]
        async fn the_wheel_turns_the_cards() {
            use crossterm::event::MouseEventKind::{ScrollDown, ScrollLeft, ScrollRight, ScrollUp};
            let install = Install::new("mouse-wheel");
            let mut app = deck_app(&install);

            wheel(&mut app, ScrollDown).await;
            wheel(&mut app, ScrollRight).await;
            assert_eq!(app.cell.profile, 2);
            wheel(&mut app, ScrollUp).await;
            wheel(&mut app, ScrollLeft).await;
            assert_eq!(app.cell.profile, 0);
        }

        /// On a small terminal the plain list is shown, and nothing was drawn to click.
        #[tokio::test]
        async fn without_a_drawn_deck_a_click_does_nothing() {
            let install = Install::new("mouse-list");
            let mut app = deck_app(&install);
            app.deck_zones = None;

            click(&mut app, 50, 16).await;

            assert_eq!(app.input_mode, InputMode::PickProfile);
        }

        /// Drawing the picker records where its parts are, and drawing the list in
        /// its place forgets them.
        #[test]
        fn drawing_records_the_zones_and_the_list_forgets_them() {
            use ratatui::backend::TestBackend;
            use ratatui::Terminal;
            let install = Install::new("zones");
            let mut app = deck_app(&install);
            app.deck_zones = None;

            let mut terminal = Terminal::new(TestBackend::new(100, 32)).unwrap();
            terminal.draw(|frame| crate::ui::render(&mut app, frame)).unwrap();
            assert!(app.deck_zones.is_some(), "a big terminal draws the deck");

            let mut terminal = Terminal::new(TestBackend::new(70, 20)).unwrap();
            terminal.draw(|frame| crate::ui::render(&mut app, frame)).unwrap();
            assert!(app.deck_zones.is_none(), "a small terminal draws the list");
        }

        #[tokio::test]
        async fn a_move_starts_a_slide_in_the_direction_of_the_move() {
            let install = Install::new("slide-direction");
            let mut app = deck_app(&install);

            send(&mut app, KeyCode::Right).await;
            let slide = app.deck_anim.expect("a slide");
            assert_eq!((slide.from, slide.forward), (0, true));
            assert!(app.deck_animating());

            send(&mut app, KeyCode::Left).await;
            let slide = app.deck_anim.unwrap();
            assert_eq!((slide.from, slide.forward), (1, false));
        }

        /// From the first card, "left" wraps to the last one, and it is still a
        /// backward move: the arrow the user pressed decides the side.
        #[tokio::test]
        async fn a_wrap_slides_the_way_the_key_points() {
            let install = Install::new("slide-wrap");
            let mut app = deck_app(&install);

            send(&mut app, KeyCode::Left).await;

            assert_eq!(app.cell.profile, cell::profiles().len() - 1);
            assert!(!app.deck_anim.unwrap().forward);
        }

        #[tokio::test]
        async fn a_jump_slides_towards_the_card_it_goes_to() {
            let install = Install::new("slide-jump");
            let mut app = deck_app(&install);

            send(&mut app, KeyCode::Char('4')).await;
            assert!(app.deck_anim.unwrap().forward);
            send(&mut app, KeyCode::Char('1')).await;
            assert!(!app.deck_anim.unwrap().forward);
        }

        /// A move during a slide starts the next slide from the card the last one was
        /// going to: they do not queue.
        #[tokio::test]
        async fn a_move_during_a_slide_replaces_it() {
            let install = Install::new("slide-replace");
            let mut app = deck_app(&install);

            send(&mut app, KeyCode::Right).await;
            send(&mut app, KeyCode::Right).await;

            assert_eq!(app.cell.profile, 2);
            assert_eq!(app.deck_anim.unwrap().from, 1);
        }

        /// Without a deck on screen (the plain list), or when nothing moved, nothing
        /// slides, and the loop is not asked for frames.
        #[tokio::test]
        async fn nothing_slides_without_a_deck_or_a_move() {
            let install = Install::new("slide-none");
            let mut app = deck_app(&install);
            app.deck_zones = None;
            send(&mut app, KeyCode::Right).await;
            assert!(app.deck_anim.is_none());
            assert!(!app.deck_animating());

            let mut app = deck_app(&install);
            send(&mut app, KeyCode::Char('1')).await;
            assert!(app.deck_anim.is_none(), "already on the first card");
        }

        #[tokio::test]
        async fn a_slide_that_is_over_does_not_ask_for_frames() {
            let install = Install::new("slide-over");
            let mut app = deck_app(&install);
            send(&mut app, KeyCode::Right).await;
            let old = Instant::now() - crate::profile_deck_ui::SLIDE * 2;
            app.deck_anim = Some(crate::profile_deck_ui::DeckSlide::new(0, true, old));

            assert!(!app.deck_animating());
        }

        #[tokio::test]
        async fn leaving_the_picker_stops_the_frames() {
            let install = Install::new("slide-leave");
            let mut app = deck_app(&install);
            send(&mut app, KeyCode::Right).await;
            assert!(app.deck_animating());

            send(&mut app, KeyCode::Esc).await;

            assert!(!app.deck_animating());
        }

        #[tokio::test]
        async fn opening_the_picker_again_starts_with_no_slide() {
            let install = Install::new("slide-reopen");
            let mut app = deck_app(&install);
            send(&mut app, KeyCode::Right).await;

            app.show_profile_picker(false);

            assert!(app.deck_anim.is_none());
        }

        /// The loop wakes each frame only while a slide runs. Read off the source,
        /// like the gates: dropping the line would make the slide a slideshow with
        /// no failure anywhere.
        #[test]
        fn main_draws_each_frame_while_a_slide_runs() {
            let main = include_str!("main.rs");
            assert!(main.contains("deck_animating()"));
            assert!(main.contains("profile_deck_ui::FRAME"));
        }

        fn screen_text(app: &mut App, width: u16, height: u16) -> String {
            use ratatui::backend::TestBackend;
            use ratatui::Terminal;
            let mut terminal = Terminal::new(TestBackend::new(width, height)).unwrap();
            terminal.draw(|frame| crate::ui::render(app, frame)).unwrap();
            let buffer = terminal.backend().buffer().clone();
            let mut text = String::new();
            for y in 0..buffer.area.height {
                for x in 0..buffer.area.width {
                    text.push_str(buffer.get(x, y).symbol());
                }
                text.push('\n');
            }
            text
        }

        /// The report of the bug: a click on the card chose the profile, and the list
        /// of changes came up as the plain text popup, so the deck disappeared. It
        /// has to stay the deck, with the list inside it.
        #[tokio::test]
        async fn a_click_keeps_the_deck_and_shows_the_changes_inside_it() {
            for target in ["card", "choose"] {
                let install = Install::new(&format!("confirm-style-{target}"));
                let mut app = deck_app(&install);
                app.config_document = None;
                app.deck_zones = None;
                // One draw, so the zones are those of the real screen.
                screen_text(&mut app, 100, 34);
                let zones = app.deck_zones.clone().unwrap();

                let (x, y) = centre(if target == "card" { zones.card } else { zones.choose });
                click(&mut app, x, y).await;
                assert_eq!(app.input_mode, InputMode::ConfirmWrites, "{target}");
                assert!(app.deck_confirm.is_some(), "{target}");
                let text = screen_text(&mut app, 100, 34);

                assert!(text.contains("SELECT YOUR RIG"), "{target}: the deck is gone\n{text}");
                assert!(text.contains("JACK IN · "), "{target}\n{text}");
                assert!(text.contains(crate::profile_deck_ui::APPLY_LABEL), "{target}");
                assert!(text.contains(crate::profile_deck_ui::BACK_LABEL), "{target}");
                assert!(text.contains("client.ACCEPT_NEW_DEPOSITS"), "{target}\n{text}");
                assert!(!text.contains("(y/N)"), "{target}: the plain popup came back");
            }
        }

        /// The same on the keyboard: Enter and a click lead to one screen.
        #[tokio::test]
        async fn enter_shows_the_same_confirmation() {
            let install = Install::new("confirm-enter");
            let mut app = deck_app(&install);
            app.config_document = None;

            send(&mut app, KeyCode::Enter).await;
            let text = screen_text(&mut app, 100, 34);

            assert!(text.contains("JACK IN · "), "{text}");
            assert!(!text.contains("(y/N)"));
        }

        /// A terminal too small for the deck has the plain list, and so the plain
        /// confirmation: the deck cannot be drawn there.
        #[tokio::test]
        async fn a_small_terminal_keeps_the_plain_confirmation() {
            let install = Install::new("confirm-small");
            let mut app = deck_app(&install);
            app.config_document = None;
            send(&mut app, KeyCode::Enter).await;

            let text = screen_text(&mut app, 70, 20);

            assert!(app.deck_confirm_zones.is_none());
            assert!(text.contains("(y/N)"), "{text}");
            assert!(!text.contains("JACK IN · "));
        }

        /// Every other confirmation is untouched.
        #[test]
        fn another_confirmation_is_still_the_plain_popup() {
            let install = Install::new("confirm-other");
            let mut app = deck_app(&install);
            app.input_mode = InputMode::Normal;
            app.confirm_writes(
                "Lever".to_string(),
                vec![("ui.THEME".to_string(), "x".to_string())],
                Vec::new(),
                None,
                None,
            );

            let text = screen_text(&mut app, 100, 34);

            assert!(app.deck_confirm.is_none());
            assert!(text.contains("(y/N)"), "{text}");
            assert!(!text.contains("SELECT YOUR RIG"));
        }

        #[tokio::test]
        async fn refusing_goes_back_to_the_same_card_in_the_deck() {
            for key in [KeyCode::Char('n'), KeyCode::Esc] {
                let install = Install::new("confirm-back-key");
                let mut app = deck_app(&install);
                app.config_document = None;
                send(&mut app, KeyCode::Char('4')).await;
                send(&mut app, KeyCode::Enter).await;
                assert_eq!(app.input_mode, InputMode::ConfirmWrites);

                send(&mut app, key).await;

                assert_eq!(app.input_mode, InputMode::PickProfile, "{key:?}");
                assert_eq!(app.cell.profile, 3, "{key:?}: the same card");
                assert!(app.deck_confirm.is_none());
                assert!(app.pending_action.is_none(), "nothing is left to apply");
                assert!(app.details.is_none());
                assert!(app.running);
                let text = screen_text(&mut app, 100, 34);
                assert!(text.contains("SELECT YOUR RIG"), "{key:?}");
            }
        }

        /// The marker was written when the profile was chosen, so going back and then
        /// leaving with Esc is an ordinary close: no second marker, no write.
        #[tokio::test]
        async fn leaving_after_going_back_changes_nothing() {
            let install = Install::new("confirm-back-leave");
            let mut app = deck_app(&install);
            app.config_document = None;
            send(&mut app, KeyCode::Enter).await;
            send(&mut app, KeyCode::Char('n')).await;

            send(&mut app, KeyCode::Esc).await;

            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(app.pending_action.is_none());
            assert!(app.paths.profile_marker().exists());
        }

        #[tokio::test]
        async fn the_back_button_goes_back_and_the_buttons_have_zones() {
            let install = Install::new("confirm-back-click");
            let mut app = deck_app(&install);
            app.config_document = None;
            send(&mut app, KeyCode::Char('2')).await;
            send(&mut app, KeyCode::Enter).await;
            screen_text(&mut app, 100, 34);
            let zones = app.deck_confirm_zones.clone().expect("zones after a draw");

            // A click on the text of the changes does nothing.
            click(&mut app, zones.body.x, zones.body.y).await;
            assert_eq!(app.input_mode, InputMode::ConfirmWrites);

            let (x, y) = centre(zones.back);
            click(&mut app, x, y).await;

            assert_eq!(app.input_mode, InputMode::PickProfile);
            assert_eq!(app.cell.profile, 1);
        }

        #[tokio::test]
        async fn the_wheel_scrolls_the_changes() {
            use crossterm::event::MouseEventKind::{ScrollDown, ScrollUp};
            let install = Install::new("confirm-wheel");
            let mut app = deck_app(&install);
            app.config_document = None;
            send(&mut app, KeyCode::Enter).await;
            screen_text(&mut app, 100, 34);

            wheel(&mut app, ScrollDown).await;
            wheel(&mut app, ScrollDown).await;
            assert_eq!(app.details.as_ref().unwrap().scroll, 2);
            wheel(&mut app, ScrollUp).await;
            assert_eq!(app.details.as_ref().unwrap().scroll, 1);
            assert_eq!(app.input_mode, InputMode::ConfirmWrites);
        }

        /// Leaving through any other way forgets the confirmation, so a stale index
        /// can never turn a later plain confirmation into a deck one.
        #[test]
        fn closing_forgets_the_confirmation() {
            let install = Install::new("confirm-forget");
            let mut app = deck_app(&install);
            app.deck_confirm = Some(2);
            app.close_input();
            assert!(app.deck_confirm.is_none());

            app.deck_confirm = Some(2);
            app.close_details();
            assert!(app.deck_confirm.is_none());
        }

        /// The gate is applied in `main.rs`, after the KyA gate. Read off the source
        /// like `main_asks_the_kya_before_it_draws_anything`.
        #[test]
        fn main_raises_the_profile_gate_after_the_kya_gate() {
            let main = include_str!("main.rs");
            let kya = main.find("with_kya_gate()").unwrap();
            let profile = main
                .find("with_profile_gate()")
                .expect("main.rs must build its App behind the profile gate");
            assert!(kya < profile, "the KyA gate must come first");
        }
    }

    /// The ENERGY page (issue #395): a catalogue, a cursor, and the ordinary config
    /// editor behind it. What is pinned is that it writes through the *existing*
    /// pipeline -- a page with its own YAML writer would be a second set of quoting
    /// rules and a second backup policy to keep in step.
    mod energy_page {
        use super::super::*;
        use crate::energy;

        fn app_on_energy() -> App {
            let mut app = App::default();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Energy)
                .unwrap();
            // Deliberately not the whole block: HWMON_CHIP and friends are absent, so
            // the "a key this config predates reads as (not set)" case is covered too.
            app.config_document = serde_yaml::from_str(
                r#"
energy:
  ENABLED: true
  PRICE_PER_KWH: 0.21
  CURRENCY: "EUR"
  PRICE_SOURCE: "fixed"
  IDLE_WATTS: 0
  SMART_PLUG_URL: ""
  NVML_ENABLED: false
"#,
            )
            .ok();
            app
        }

        #[test]
        fn the_cursor_moves_and_wraps() {
            let mut app = app_on_energy();
            let count = energy::entries().len();

            app.on_down();
            assert_eq!(app.energy_selected, 1);
            app.on_up();
            assert_eq!(app.energy_selected, 0);
            // Up from the first row lands on the last: the catalogue is short and
            // fully visible, so a keypress that does nothing has no visible reason.
            app.on_up();
            assert_eq!(app.energy_selected, count - 1);
            app.on_down();
            assert_eq!(app.energy_selected, 0);
        }

        /// Arrow keys on this page must not disturb any other page's selection: they
        /// share `on_up`/`on_down`, and a missing `Page::Energy` arm would have fallen
        /// through to whatever the catch-all does.
        #[test]
        fn moving_here_does_not_move_another_pages_cursor() {
            let mut app = app_on_energy();
            app.prices.state.select(Some(2));

            app.on_down();

            assert_eq!(app.prices.state.selected(), Some(2));
        }

        #[test]
        fn the_current_value_is_read_from_the_config_document() {
            let app = app_on_energy();
            let price = energy::entries()
                .iter()
                .map(|(_, entry)| entry)
                .find(|entry| entry.path == "energy.PRICE_PER_KWH")
                .unwrap();
            let idle = energy::entries()
                .iter()
                .map(|(_, entry)| entry)
                .find(|entry| entry.path == "energy.IDLE_WATTS")
                .unwrap();
            let hwmon = energy::entries()
                .iter()
                .map(|(_, entry)| entry)
                .find(|entry| entry.path == "energy.HWMON_CHIP")
                .unwrap();

            assert_eq!(app.energy_value(price).as_deref(), Some("0.21"));
            assert_eq!(app.energy_value(idle).as_deref(), Some("0"));
            // Absent from this document: `(not set)` on screen, never a silent blank
            // that reads as "configured to nothing".
            assert_eq!(app.energy_value(hwmon), None);
        }

        /// Enter opens the ordinary `EditConfig` popup, on the selected key's real
        /// path. This is the whole design of the page: the catalogue and the
        /// explanation are new, the writer is not.
        #[test]
        fn enter_opens_the_ordinary_config_editor_on_the_selected_key() {
            let mut app = app_on_energy();
            app.energy_selected = energy::entries()
                .iter()
                .position(|(_, entry)| entry.path == "energy.PRICE_PER_KWH")
                .unwrap();

            app.open_energy_editor();

            assert_eq!(app.input_mode, InputMode::EditConfig);
            assert_eq!(app.input, "0.21");
            assert_eq!(app.edit_kind, EditKind::Number);
            assert_eq!(
                app.edit_config_path.as_deref(),
                Some(
                    [
                        ConfigPathSegment::Key("energy".to_string()),
                        ConfigPathSegment::Key("PRICE_PER_KWH".to_string()),
                    ]
                    .as_slice()
                )
            );
            // And that path becomes the same yq expression any other page's write
            // would produce for it.
            assert_eq!(
                yq_path_expression(app.edit_config_path.as_ref().unwrap()),
                r#".["energy"]["PRICE_PER_KWH"]"#
            );
        }

        /// The widget comes from the catalogue, not from the type of whatever is
        /// currently written: an empty `SMART_PLUG_URL` says nothing about what
        /// belongs in it, and a `PRICE_SOURCE` with one implemented value is a picker.
        #[test]
        fn the_editor_widget_comes_from_the_catalogue() {
            let expected = [
                ("energy.ENABLED", EditKind::Bool),
                ("energy.SMART_PLUG_URL", EditKind::Text),
                (
                    "energy.PRICE_SOURCE",
                    EditKind::Enum(vec!["fixed".to_string()]),
                ),
            ];
            for (path, kind) in expected {
                let mut app = app_on_energy();
                app.energy_selected = energy::entries()
                    .iter()
                    .position(|(_, entry)| entry.path == path)
                    .unwrap();

                app.open_energy_editor();

                assert_eq!(app.edit_kind, kind, "{path}");
            }
        }

        /// Nothing edits config.yaml while a transaction holds its backup: the same
        /// guard the All and Pricing editors have, for the same reason.
        #[tokio::test]
        async fn the_editor_refuses_to_open_while_a_change_is_being_applied() {
            let mut app = app_on_energy();
            // A task that never finishes: what matters is that one is in flight, not
            // what it would have returned.
            app.config_task = Some(tokio::spawn(async {
                std::future::pending::<()>().await;
                unreachable!()
            }));

            app.open_energy_editor();

            assert_eq!(app.input_mode, InputMode::Normal);
            assert!(app.status.contains("Busy"), "{}", app.status);
        }

        /// A page that is not open must not react to its own keys: `open_energy_editor`
        /// is reachable from the global handler and guards on the page, the way the
        /// pricing and cell editors do.
        #[test]
        fn the_editor_does_nothing_from_another_page() {
            let mut app = App::default();
            app.tabs.index = 0;

            app.open_energy_editor();

            assert_eq!(app.input_mode, InputMode::Normal);
        }
    }
}


/// The schedule clock is independent of data refreshes.
#[cfg(test)]
mod the_clock_runs_on_its_own {
    use super::{local_minute_of_day, App, CLOCK_REFRESH_INTERVAL, DATA_REFRESH_INTERVAL};
    use std::time::{Duration, Instant};

    /// An `App` whose clock is due to be re-read and whose data sweep is not.
    fn app_with_a_stale_clock() -> App {
        let mut app = App::new();
        app.now_minute = 7 * 60;
        let now = Instant::now();
        app.last_clock_refresh = now.checked_sub(CLOCK_REFRESH_INTERVAL).unwrap_or(now);
        app.last_data_refresh = now;
        app
    }

    #[test]
    fn the_clock_is_re_read_without_the_data_sweep_running() {
        let mut app = app_with_a_stale_clock();
        let before = app.last_data_refresh;

        app.refresh_clock();

        assert_eq!(app.now_minute, local_minute_of_day(), "the clock did not advance");
        assert_eq!(
            app.last_data_refresh, before,
            "re-reading the clock ran the data sweep"
        );
    }

    /// Cheap, but not free: one `strftime` per tick is fine, four a second is not,
    /// and the marker cannot move faster than a cell a quarter of an hour anyway.
    #[test]
    fn it_is_not_re_read_on_every_tick() {
        let mut app = App::new();
        app.last_clock_refresh = Instant::now();
        app.now_minute = 7 * 60;

        app.refresh_clock();

        assert_eq!(app.now_minute, 7 * 60, "the clock was re-read inside its interval");
    }

    /// The interval has to be well inside the bar's own resolution, or the marker
    /// lands on a cell late and the OPEN/CLOSED beside it is briefly wrong.
    #[test]
    fn the_interval_is_finer_than_the_bar_can_show() {
        assert!(CLOCK_REFRESH_INTERVAL < Duration::from_secs(15 * 60));
        // The inexpensive data sweep may run more frequently than the minute display.
        assert!(CLOCK_REFRESH_INTERVAL >= DATA_REFRESH_INTERVAL);
    }
}

/// Two-level navigation: five groups on the top row, the open group's pages on the
/// second (issue #395).
///
/// One row of twelve tabs was twelve titles to read at once, with the last cut off
/// at 80 columns. The groups are now the primary row.
#[cfg(test)]
mod tab_groups {
    use super::{Page, PageGroup, TabsState};

    fn tabs_on(page: Page) -> TabsState {
        TabsState {
            index: Page::ALL.iter().position(|p| *p == page).unwrap(),
        }
    }

    /// The one invariant tying the two rows together: `PageGroup::ALL` is the order
    /// the groups are actually in, as `Page::ALL` lays them out. A group added to
    /// one and not the other would be a label with nothing behind it, or a set of
    /// pages with no way in.
    #[test]
    fn the_group_order_matches_the_page_order() {
        let mut from_pages: Vec<PageGroup> = Vec::new();
        for page in Page::ALL {
            if from_pages.last() != Some(&page.group()) {
                from_pages.push(page.group());
            }
        }

        assert_eq!(from_pages, PageGroup::ALL.to_vec());
    }

    /// Groups do not interleave. If they did, "the pages of this group" would not be
    /// a contiguous run of the tab bar, and the second row would show pages in an
    /// order the first row does not imply.
    #[test]
    fn each_group_is_one_contiguous_run_of_pages() {
        let mut seen: Vec<PageGroup> = Vec::new();
        for page in Page::ALL {
            if seen.last() != Some(&page.group()) {
                assert!(
                    !seen.contains(&page.group()),
                    "{:?} appears in two separate runs of Page::ALL",
                    page.group()
                );
                seen.push(page.group());
            }
        }
    }

    /// Every group has at least one page, so every label on the top row opens
    /// something. A label that opened nothing would be a dead end an operator would
    /// keep trying.
    #[test]
    fn every_group_holds_at_least_one_page() {
        for group in PageGroup::ALL {
            assert!(!group.pages().is_empty(), "{:?} has no pages", group);
        }
    }

    /// Tab cycles WITHIN the open group and wraps inside it.
    ///
    /// Within, not across: with the groups on their own row, a Tab that crossed a
    /// boundary would silently re-highlight the top row while the operator was
    /// cycling the bottom one.
    #[test]
    fn tab_cycles_inside_the_group_and_wraps_there() {
        let mut tabs = tabs_on(Page::Instances);
        let pages = PageGroup::Activity.pages();

        for expected in pages.iter().skip(1) {
            tabs.cycle_tab(1);
            assert_eq!(tabs.page(), *expected);
        }
        // Past the last page of the group is the first page of the same group, not
        // the first page of the next one.
        tabs.cycle_tab(1);
        assert_eq!(tabs.page(), pages[0]);
        assert_eq!(tabs.group(), PageGroup::Activity);
    }

    #[test]
    fn shift_tab_wraps_backwards_inside_the_group() {
        let mut tabs = tabs_on(Page::Instances);
        let pages = PageGroup::Activity.pages();

        tabs.cycle_tab(-1);

        assert_eq!(tabs.page(), *pages.last().unwrap());
    }

    /// Tab on a one-page group does nothing, rather than escaping to another group.
    /// A key that jumps somewhere unrelated because there was nowhere to go is worse
    /// than a key that does nothing.
    #[test]
    fn tab_in_a_single_page_group_stays_put() {
        let mut tabs = tabs_on(Page::Overview);

        tabs.cycle_tab(1);
        tabs.cycle_tab(-1);

        assert_eq!(tabs.page(), Page::Overview);
    }

    /// `]` moves to the next group and lands on its FIRST page, not the one last
    /// visited there: otherwise `]` twice then `[` twice does not return you where
    /// you started.
    #[test]
    fn the_group_keys_land_on_the_first_page_of_each_group() {
        let mut tabs = tabs_on(Page::Overview);

        tabs.cycle_group(1);
        assert_eq!(tabs.page(), PageGroup::Activity.pages()[0]);

        tabs.cycle_group(1);
        assert_eq!(tabs.page(), PageGroup::Catalog.pages()[0]);
    }

    #[test]
    fn the_group_keys_wrap_in_both_directions() {
        let mut tabs = tabs_on(Page::Overview);

        tabs.cycle_group(-1);
        assert_eq!(tabs.group(), *PageGroup::ALL.last().unwrap());

        tabs.cycle_group(1);
        assert_eq!(tabs.group(), PageGroup::ALL[0]);
    }

    /// The round trip. Stated on its own because it is the reason the group keys do
    /// not remember a position, and a future change that adds that memory would
    /// break exactly this and nothing else.
    #[test]
    fn stepping_forward_and_back_returns_to_the_same_page() {
        for start in Page::ALL {
            let mut tabs = tabs_on(start);
            let group = tabs.group();

            tabs.cycle_group(1);
            tabs.cycle_group(-1);

            assert_eq!(tabs.group(), group);
            assert_eq!(tabs.page(), group.pages()[0]);
        }
    }

    /// Re-selecting the group you are already in does not throw away the page you
    /// are on. Pressing a group's own number key is something an operator does while
    /// orienting themselves, and losing their place for it would be a punishment.
    #[test]
    fn reopening_the_current_group_keeps_the_current_page() {
        let mut tabs = tabs_on(Page::Clients);

        tabs.select_group(PageGroup::Network);

        assert_eq!(tabs.page(), Page::Clients);
    }

    /// The digits are one-based, matching how the labels are counted on screen.
    /// Nobody reading a row of five looks for a zeroth.
    #[test]
    fn the_number_keys_are_one_based_and_ignore_anything_out_of_range() {
        let mut app = super::App::default();

        app.select_group_by_number(1);
        assert_eq!(app.tabs.group(), PageGroup::ALL[0]);

        app.select_group_by_number(5);
        assert_eq!(app.tabs.group(), PageGroup::ALL[4]);

        // Out of range leaves things alone rather than clamping to an end: a
        // mistyped key that silently jumped somewhere is worse than one that did
        // nothing.
        let before = app.page();
        app.select_group_by_number(0);
        app.select_group_by_number(9);
        assert_eq!(app.page(), before);
    }

    /// Every page is reachable by keyboard from every other page, in at most a
    /// group step plus a few tabs. The property the whole scheme exists to provide.
    #[test]
    fn every_page_is_reachable_from_every_other_page() {
        for start in Page::ALL {
            for target in Page::ALL {
                let mut tabs = tabs_on(start);
                tabs.select_group(target.group());
                for _ in 0..target.group().pages().len() {
                    if tabs.page() == target {
                        break;
                    }
                    tabs.cycle_tab(1);
                }
                assert_eq!(
                    tabs.page(),
                    target,
                    "could not reach {:?} from {:?}",
                    target,
                    start
                );
            }
        }
    }
}

#[cfg(test)]
mod restart_state_regressions {
    use super::*;

    #[test]
    fn active_daemon_with_closed_gateway_still_owes_a_restart() {
        for state in ["active", "activating", "reloading", "deactivating"] {
            assert_eq!(restart_decision(state, false), Ok(true));
        }
    }

    #[test]
    fn only_a_confirmed_stopped_node_skips_restart() {
        for state in ["inactive", "failed"] {
            assert_eq!(restart_decision(state, false), Ok(false));
            assert_eq!(restart_decision(state, true), Ok(true));
        }
        assert!(restart_decision("", false).is_err());
        assert!(restart_decision("unknown", false).is_err());
        assert_eq!(restart_decision("", true), Ok(true));
    }

    #[tokio::test]
    async fn readiness_reads_the_assigned_port_instead_of_the_auto_sentinel() {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let config = std::env::temp_dir().join(format!("nodo-ready-{}.yaml", std::process::id()));
        std::fs::write(&config, "network:\n  GATEWAY_PORT: auto\n").unwrap();
        let assigned_config = config.clone();
        let port = listener.local_addr().unwrap().port();
        let assign = tokio::spawn(async move {
            tokio::time::sleep(Duration::from_millis(20)).await;
            std::fs::write(assigned_config, format!("network:\n  GATEWAY_PORT: {port}\n")).unwrap();
        });
        assert!(tokio::time::timeout(Duration::from_secs(2), wait_until_serving(&config)).await.unwrap());
        assign.await.unwrap();
    }

    /// A finished transaction whose result `poll_config_task` can take at once.
    async fn finished_transaction(result: Result<Applied, String>) -> JoinHandle<ConfigTransaction> {
        let task = tokio::spawn(async move {
            ConfigTransaction {
                label: "network.GATEWAY_PORT".to_string(),
                result,
            }
        });
        while !task.is_finished() {
            tokio::task::yield_now().await;
        }
        task
    }

    /// A `nodo info` that never answers: a run still in flight.
    fn node_info_in_flight() -> JoinHandle<Result<NodeInfo, String>> {
        tokio::spawn(async {
            std::future::pending::<()>().await;
            unreachable!()
        })
    }

    /// The restart closes the gateway port on purpose. While the transaction is in
    /// flight, the alerts must not read that as "nothing is listening".
    #[tokio::test]
    async fn a_restart_in_flight_does_not_report_the_port_as_closed() {
        let mut app = App::default();
        app.node_info.service_status = "not running".to_string();
        app.config_task = Some(tokio::spawn(async {
            std::future::pending::<()>().await;
            unreachable!()
        }));

        assert_eq!(app.serving_for_alerts(), None);
    }

    /// The bug: a gateway port moved to a port that peers can reach. A `nodo info`
    /// run in the restart reported "not running", and the Overview then showed
    /// "nothing is listening" for up to 60 s on a node that served.
    #[tokio::test]
    async fn a_restart_that_came_back_clears_a_stale_not_running() {
        let mut app = App::default();
        app.node_info.service_status = "not running".to_string();
        app.last_wallet_refresh = Instant::now();
        let stale = node_info_in_flight();
        let stale_abort = stale.abort_handle();
        app.wallet_task = Some(stale);
        app.config_task = Some(finished_transaction(Ok(Applied::Restarted)).await);

        app.poll_config_task().await;

        assert_eq!(app.node_info.service_status, "running");
        assert_eq!(app.serving_for_alerts(), Some(true));
        assert!(app.wallet_task.is_none(), "a stale nodo info run is still in flight");
        tokio::task::yield_now().await;
        assert!(stale_abort.is_finished(), "the stale nodo info run was not aborted");
        assert!(
            app.last_wallet_refresh.elapsed() >= WALLET_REFRESH_INTERVAL,
            "the next tick does not ask nodo info again"
        );
    }

    /// A failed transaction proves nothing about the port. The status stays as it
    /// was, and a new `nodo info` is due at once.
    #[tokio::test]
    async fn a_failed_restart_asks_nodo_info_again_without_a_guess() {
        let mut app = App::default();
        app.node_info.service_status = "not running".to_string();
        app.last_wallet_refresh = Instant::now();
        app.wallet_task = Some(node_info_in_flight());
        app.config_task = Some(finished_transaction(Err("restart failed".to_string())).await);

        app.poll_config_task().await;

        assert_eq!(app.node_info.service_status, "not running");
        assert!(app.wallet_task.is_none());
        assert!(app.last_wallet_refresh.elapsed() >= WALLET_REFRESH_INTERVAL);
    }
}

/// `energy_consumption` folded into hours, and the totals the ENERGY page and the
/// OVERVIEW card read from that fold (issue #442).
#[cfg(test)]
mod energy_series {
    use super::*;

    /// The real `CREATE TABLE` for `name`, from `src/database/migrate.py` -- lifted
    /// rather than restated, for the same reason `tests::migration_table` is
    /// (issue #414): a hand-copied schema is exactly what lets a query fall a
    /// column behind the table it actually reads.
    fn migration_table(name: &str) -> String {
        let python = std::fs::read_to_string(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../../src/database/migrate.py"
        ))
        .expect("src/database/migrate.py ships with the repository");
        let marker = format!("CREATE TABLE IF NOT EXISTS {name} (");
        let start = python
            .find(&marker)
            .unwrap_or_else(|| panic!("migrate.py no longer creates a '{name}' table"));
        let rest = &python[start..];
        let end = rest
            .find("'''")
            .unwrap_or_else(|| panic!("the '{name}' table's SQL is unterminated"));
        rest[..end].to_string()
    }

    struct TempDir(PathBuf);

    impl TempDir {
        fn new(label: &str) -> Self {
            let dir = std::env::temp_dir().join(format!(
                "nodo-tui-energy-series-{label}-{}",
                std::process::id()
            ));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            TempDir(dir)
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    /// A database built from the node's own `energy_consumption` schema, with one
    /// row per `(hours_ago, watts, joules, price_per_kwh)`. `hours_ago` is applied
    /// by SQLite itself (`datetime('now', ?)`) rather than computed here, the same
    /// way the peer/donation fixtures elsewhere in this file seed relative
    /// timestamps -- a test has no calendar library to disagree with SQLite's own.
    fn energy_database(dir: &Path, rows: &[(i64, f64, f64, f64)]) -> PathBuf {
        let path = dir.join("database.sqlite");
        let connection = Connection::open(&path).unwrap();
        connection
            .execute_batch(&migration_table("energy_consumption"))
            .unwrap();
        for (hours_ago, watts, joules, price_per_kwh) in rows {
            connection
                .execute(
                    "INSERT INTO energy_consumption
                        (timestamp, energy_joules, watts, price_per_kwh, currency, backend, is_floor)
                     VALUES (datetime('now', ?1), ?2, ?3, ?4, 'EUR', 'rapl', 0)",
                    rusqlite::params![format!("-{hours_ago} hours"), joules, watts, price_per_kwh],
                )
                .unwrap();
        }
        path
    }

    #[test]
    fn a_database_with_no_table_reads_as_no_history() {
        let dir = TempDir::new("no-table");
        let path = dir.0.join("database.sqlite");
        Connection::open(&path).unwrap(); // empty database, no migration run

        let series = get_energy_series(&path, 48).unwrap();
        assert!(series.is_empty());
    }

    #[test]
    fn samples_past_the_window_are_left_out() {
        let dir = TempDir::new("window");
        let path = energy_database(&dir.0, &[(80, 5.0, 18_000.0, 0.2), (1, 5.0, 18_000.0, 0.2)]);

        let series = get_energy_series(&path, 48).unwrap();
        assert_eq!(series.buckets.len(), 1, "the 80h-old sample is outside a 48h window");
    }

    #[test]
    fn two_samples_in_the_same_hour_fold_into_one_bucket() {
        let dir = TempDir::new("fold");
        // Same hour: one sample peaks at 40W, the other at 10W; the bucket keeps
        // the peak and sums both the energy and the cost, exactly like
        // `get_demand_by_hour` keeps a peak rather than a mean.
        let path = energy_database(
            &dir.0,
            &[(0, 40.0, 2_400.0, 0.20), (0, 10.0, 600.0, 0.20)],
        );

        let series = get_energy_series(&path, 48).unwrap();
        assert_eq!(series.buckets.len(), 1, "two samples an hour apart, not two hours");
        let bucket = series.buckets[0];
        assert_eq!(bucket.peak_watts, 40.0);
        assert_eq!(bucket.joules, 3_000.0);
        assert!((bucket.cost - (3_000.0 / 3.6e6 * 0.20)).abs() < 1e-9);
    }

    #[test]
    fn peak_watts_is_the_worst_hour_not_the_last_one() {
        let mut series = EnergySeries::default();
        for (key, watts) in [("2026-09-20T00", 5.0), ("2026-09-20T01", 40.0), ("2026-09-20T02", 12.0)] {
            series.keys.push(key.to_string());
            series.buckets.push(EnergyBucket {
                peak_watts: watts,
                cost: 0.0,
                joules: 0.0,
            });
        }
        assert_eq!(series.peak_watts(), 40.0);
    }

    /// "Today" is read off the series' own last key rather than the host clock, so
    /// it agrees with whatever `get_energy_series` actually returned instead of
    /// racing the wall clock at a day boundary.
    #[test]
    fn today_is_the_most_recent_buckets_own_date() {
        let mut series = EnergySeries::default();
        for (key, joules, cost) in [
            ("2026-09-19T23", 3_600_000.0, 1.0),
            ("2026-09-20T00", 3_600_000.0, 2.0),
            ("2026-09-20T01", 3_600_000.0, 3.0),
        ] {
            series.keys.push(key.to_string());
            series.buckets.push(EnergyBucket {
                peak_watts: 0.0,
                cost,
                joules,
            });
        }
        assert_eq!(series.today_kwh(), 2.0, "only the two 09-20 hours count");
        assert_eq!(series.today_cost(), 5.0);
        assert_eq!(series.total_kwh(), 3.0, "the total covers all three hours");
        assert_eq!(series.total_cost(), 6.0);
    }

    /// A synthetic month: `days` days of 24 hourly buckets each, day `d`'s buckets
    /// all carrying `cost(d)` and `peak_watts(d)` -- day-granular values are enough
    /// to test the trailing-hours window without needing 720 distinct numbers.
    fn synthetic_days(days: u32, cost: impl Fn(u32) -> f64, watts: impl Fn(u32) -> f64) -> EnergySeries {
        let mut series = EnergySeries::default();
        for day in 1..=days {
            for hour in 0..24 {
                series.keys.push(format!("2026-01-{day:02}T{hour:02}"));
                series.buckets.push(EnergyBucket {
                    peak_watts: watts(day),
                    cost: cost(day),
                    joules: 0.0,
                });
            }
        }
        series
    }

    /// The trailing window excludes what fell off the front (issue #453): a spike
    /// ten days ago must not still set "peak" once ten days have actually passed.
    #[test]
    fn peak_watts_over_drops_buckets_older_than_the_window() {
        // Day 1 spikes to 100 W; every later day sits at a quiet 5 W.
        let series = synthetic_days(10, |_| 0.0, |day| if day == 1 { 100.0 } else { 5.0 });

        assert_eq!(series.peak_watts(), 100.0, "the whole series still has the spike");
        assert_eq!(
            series.peak_watts_over(7 * 24),
            5.0,
            "day 1 is 9 days back, outside a 7-day window"
        );
    }

    /// `median_cost_today` reads only the most recent calendar day, same as
    /// `today_kwh`/`today_cost` -- a cheap day is not averaged into an expensive one.
    #[test]
    fn median_cost_today_ignores_earlier_days() {
        let series = synthetic_days(3, |day| if day == 3 { 9.0 } else { 1.0 }, |_| 0.0);
        assert_eq!(series.median_cost_today(), 9.0);
    }

    /// The trailing-week and trailing-month medians read different amounts of the
    /// same series (issue #453): a window of ten distinct days' costs has a
    /// different middle value depending on how many of the ten it is asked to cover.
    #[test]
    fn median_cost_over_widens_with_the_window() {
        let series = synthetic_days(10, |day| day as f64, |_| 0.0);

        // Trailing 7 days are 4..=10; their median is the middle of that run, 7.
        assert_eq!(series.median_cost_over(7), 7.0);
        // 30 days asked for, but only 10 exist: the median of 1..=10, 5.5.
        assert_eq!(series.median_cost_over(30), 5.5);
    }

    #[test]
    fn median_of_an_empty_series_reads_as_zero_not_a_panic() {
        let series = EnergySeries::default();
        assert_eq!(series.median_cost_today(), 0.0);
        assert_eq!(series.median_cost_over(7), 0.0);
    }
}

/// The sections of `nodo inspect <id> --json`, as (title, lines). Empty when `stdout`
/// is not that report, so the overlay falls back to showing the text as it is.
pub(crate) fn parse_inspect_sections(stdout: &str) -> Vec<(String, Vec<String>)> {
    let Ok(report) = serde_json::from_str::<serde_json::Value>(stdout) else {
        return Vec::new();
    };
    report["sections"]
        .as_array()
        .map(|sections| {
            sections
                .iter()
                .filter_map(|section| {
                    let title = section["title"].as_str()?.to_string();
                    let lines = section["lines"]
                        .as_array()?
                        .iter()
                        .filter_map(|line| line.as_str().map(ToString::to_string))
                        .collect();
                    Some((title, lines))
                })
                .collect()
        })
        .unwrap_or_default()
}
