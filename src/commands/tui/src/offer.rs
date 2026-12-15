//! The OFFER page (issue #700): what this node exposes and what it accepts.
//!
//! The data is in `contract_model.rs`. It joins three sources by id: the JSON of
//! `nodo offer --json` (what the code uses), the files of `contract/descriptors/`, and
//! the comments of `celaut.proto`. This file only shows it.
//!
//! * Tab ANNOUNCEMENT: the `Peer` message field by field, as the node signs it.
//! * Tab ACCEPTED: what the node agrees to run, by place (`offer/accepted.rs`). It shares
//!   the tree and the detail pane with ANNOUNCEMENT.
//! * Tab CONTRACT: not ready. It says so.
//!
//! No frame reads a file or runs a command. [`App::sync_offer`] starts one background
//! task when the page opens. The key `r` starts it again. The task runs the command and
//! reads the files. A frame only draws what the task returned.

use crate::app::{App, Page};
use crate::contract_model::{
    discover_contract_dir, extra_keys, run_offer_command, ContractModel, Item, State, UsedEntry,
    CONTRACT_DIR_ENV,
};
use crate::docs::{split_to_width, truncate};
use crate::ui::{accent, good, label_colour, muted, section_block, selected_style, text_colour, warn};
use ratatui::layout::Position;
use ratatui::prelude::*;
use ratatui::widgets::{Paragraph, Wrap};
use serde_json::Value;
use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::time::Duration;
use tokio::task::JoinHandle;
use unicode_width::UnicodeWidthStr;

mod accepted;
mod contract;
mod search;
use accepted::Section;
use contract::{Sub, Target};
pub use search::Mode as SearchMode;

/// The fields of `Peer` that the node announces, each with the folders of
/// `contract/descriptors/` that hold its descriptors (`contract/descriptors/REASON.md`,
/// section "Folders"). A file is in a field if the folder of the file is one of these,
/// exactly: `architectures/devices` is not in `architectures`.
pub const FIELDS: [(&str, &[&str]); 7] = [
    ("payment_contracts", &["contracts/payment"]),
    ("rates", &["prices/node"]),
    ("limits", &["limits"]),
    ("resources", &["architectures"]),
    ("devices", &["architectures/devices"]),
    ("conditions", &["terms/conditions"]),
    ("promises", &["terms/promises"]),
];

/// The longest time that the command can run.
const COMMAND_TIMEOUT: Duration = Duration::from_secs(60);

/// Below this width the page shows one pane at a time.
const NARROW_WIDTH: u16 = 80;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Tab {
    #[default]
    Announcement,
    Accepted,
    Contract,
}

impl Tab {
    pub const ALL: [Tab; 3] = [Tab::Announcement, Tab::Accepted, Tab::Contract];

    fn title(self) -> &'static str {
        match self {
            Tab::Announcement => "ANNOUNCEMENT",
            Tab::Accepted => "ACCEPTED",
            Tab::Contract => "CONTRACT",
        }
    }

    fn short_title(self) -> &'static str {
        match self {
            Tab::Announcement => "ANN",
            Tab::Accepted => "ACC",
            Tab::Contract => "CON",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Focus {
    #[default]
    Tree,
    Detail,
}

/// A place that Backspace goes back to. It is a row of the ANNOUNCEMENT or the ACCEPTED
/// tab, or something of the CONTRACT tab. One history serves the three tabs.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Spot {
    Rows { tab: Tab, selected: usize, offset: usize },
    Contract(Target),
}

/// The history keeps at most this many places.
const HISTORY_LIMIT: usize = 100;

/// What the background task returns.
#[derive(Debug, Clone)]
pub struct Loaded {
    /// The folder `contract/`, or every place that was looked in.
    pub looked: Result<PathBuf, Vec<PathBuf>>,
    pub model: ContractModel,
}

impl Default for Loaded {
    fn default() -> Self {
        Loaded { looked: Err(Vec::new()), model: ContractModel::default() }
    }
}

impl Loaded {
    /// A result for a task that did not finish.
    fn failed(reason: String) -> Loaded {
        Loaded {
            looked: Err(Vec::new()),
            model: ContractModel { problems: vec![reason], ..ContractModel::default() },
        }
    }
}

/// Finds `contract/` and joins the files with the output of the command. It reads
/// files, so a frame must not call it.
pub fn load_blocking(root: &Path, offer_output: Result<String, String>) -> Loaded {
    let looked = discover_contract_dir(root);
    let dir = looked.as_ref().ok().cloned();
    let model = ContractModel::load(dir.as_deref(), offer_output);
    Loaded { looked, model }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Status {
    /// The page was never opened.
    #[default]
    NotLoaded,
    /// The task runs.
    Loading,
    Ready,
}

/// Everything the page remembers.
#[derive(Debug, Default)]
pub struct OfferState {
    pub status: Status,
    pub loaded: Option<Loaded>,
    pub task: Option<JoinHandle<Loaded>>,
    pub tab: Tab,
    pub focus: Focus,
    /// Index into the rows of the tree.
    pub selected: usize,
    pub tree_offset: usize,
    /// Keys of the folders that the operator opened or closed against their default.
    pub toggled: HashSet<String>,
    /// Show only what the node does not use, and the ids that it uses with no file.
    pub only_unused: bool,
    /// Show the whole bibliography of the announcement in the detail pane.
    pub show_bibliography: bool,
    /// Scroll to the bibliography when the next frame is drawn.
    pub jump_to_bibliography: bool,
    pub detail_scroll: usize,
    /// The CONTRACT tab: its views and its links.
    pub contract: contract::ContractState,
    /// Where the operator came from, for Backspace. It spans the three tabs.
    pub history: Vec<Spot>,
    /// The search popup and the last search.
    pub search: search::SearchState,
    /// The page was drawn with one pane at a time.
    pub narrow: bool,
    /// Where the tabs, the tree rows and the detail text were drawn last frame.
    pub tab_areas: Vec<(Tab, Rect)>,
    pub tree_area: Rect,
    pub detail_area: Rect,
    /// The height of the detail text, and the number of its lines, for scrolling.
    detail_lines: usize,
}

// ---------------------------------------------------------------------------
// The rows of the tree
// ---------------------------------------------------------------------------

/// One row of the tree.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Row {
    /// A field of `Peer`, with the number of entries that the node announces.
    Field { field: usize, count: usize, open: bool },
    /// An entry that the node announces: the `entry`-th of the field.
    Entry { field: usize, entry: usize },
    /// The line above the block "in the contract, not used".
    Rule,
    /// The files of the contract that the field takes and the node does not use.
    Group { field: usize, count: usize, open: bool },
    /// One of those files: an index in `ContractModel::items`.
    File { field: usize, item: usize },
    /// A line of text with no action: a problem, or an empty block.
    Note(String),
    /// Tab ACCEPTED: a group of services. `used` of `existing` files have an entry that
    /// the code uses. `unknown` entries have no file.
    Section { section: Section, used: usize, existing: usize, unknown: usize, open: bool },
    /// Tab ACCEPTED: one place of the settings, an index of `accepted::places`.
    Place { place: usize, used: usize, existing: usize, unknown: usize, open: bool },
    /// Tab ACCEPTED: one descriptor of a section or of a place, an index of
    /// `accepted::members`.
    Member { section: Section, place: Option<usize>, member: usize },
}

impl Row {
    pub fn selectable(&self) -> bool {
        !matches!(self, Row::Rule | Row::Note(_))
    }
}

fn field_key(field: usize) -> String {
    format!("f:{}", FIELDS[field].0)
}

fn group_key(field: usize) -> String {
    format!("g:{}", FIELDS[field].0)
}

/// The entries of the field `field` that the JSON lists.
fn entries_of(model: &ContractModel, field: usize) -> &[UsedEntry] {
    model
        .offer
        .as_ref()
        .and_then(|offer| offer.announcement.fields.iter().find(|list| list.name == FIELDS[field].0))
        .map(|list| list.entries.as_slice())
        .unwrap_or(&[])
}

/// Whether the file of the item is in a folder of the field.
fn in_field(model: &ContractModel, item: &Item, field: usize) -> bool {
    let Some(file) = model.file(item) else { return false };
    let folder = file.rel.rsplit_once('/').map_or("", |(folder, _)| folder);
    FIELDS[field].1.contains(&folder)
}

/// The items of the field that the node does not use. An item with state
/// [`State::NotListed`] is one that the JSON does not name: the page does not call it
/// used.
fn unused_items(model: &ContractModel, field: usize) -> Vec<usize> {
    model
        .items
        .iter()
        .enumerate()
        .filter(|(_, item)| matches!(item.state, State::NotUsed | State::NotListed))
        .filter(|(_, item)| in_field(model, item, field))
        .map(|(at, _)| at)
        .collect()
}

fn is_unknown(model: &ContractModel, entry: &UsedEntry) -> bool {
    model.descriptors.find(&entry.id).is_none()
}

impl OfferState {
    pub(super) fn is_open(&self, key: &str, default: bool) -> bool {
        default != self.toggled.contains(key)
    }

    /// The rows of the tree. It reads only the model that the task returned.
    pub fn rows(&self, model: &ContractModel) -> Vec<Row> {
        match self.tab {
            Tab::Accepted => self.accepted_rows(model),
            _ => self.announcement_rows(model),
        }
    }

    fn announcement_rows(&self, model: &ContractModel) -> Vec<Row> {
        let mut rows = Vec::new();
        for field in 0..FIELDS.len() {
            let entries = entries_of(model, field);
            let shown: Vec<usize> = (0..entries.len())
                .filter(|at| !self.only_unused || is_unknown(model, &entries[*at]))
                .collect();
            if self.only_unused && shown.is_empty() {
                continue;
            }
            let open = self.is_open(&field_key(field), !entries.is_empty());
            rows.push(Row::Field { field, count: entries.len(), open });
            if open {
                rows.extend(shown.into_iter().map(|entry| Row::Entry { field, entry }));
            }
        }
        rows.push(Row::Rule);
        if model.offer.is_none() {
            rows.push(Row::Note("no JSON: cannot say what is unused".to_string()));
        } else {
            let mut any = false;
            for field in 0..FIELDS.len() {
                let items = unused_items(model, field);
                if items.is_empty() {
                    continue;
                }
                any = true;
                let open = self.only_unused || self.is_open(&group_key(field), false);
                rows.push(Row::Group { field, count: items.len(), open });
                if open {
                    rows.extend(items.into_iter().map(|item| Row::File { field, item }));
                }
            }
            if !any {
                rows.push(Row::Note("nothing is unused".to_string()));
            }
        }
        if let Some(offer) = &model.offer {
            for error in &offer.announcement.errors {
                rows.push(Row::Note(format!("! announcement: {error}")));
            }
        }
        for problem in model.problems.iter().take(3) {
            rows.push(Row::Note(format!("! {problem}")));
        }
        rows
    }
}

/// The name of an entry: the name of its file, or a short id when no file has it.
fn entry_label(model: &ContractModel, entry: &UsedEntry) -> String {
    match model.descriptors.find(&entry.id) {
        Some(at) => model.descriptors.files[at].name().to_string(),
        None => short_id(&entry.id),
    }
}

/// `0e5751c0…:ffd75ac5…`
pub fn short_id(id: &str) -> String {
    let cut = |part: &str| {
        if part.chars().count() > 8 {
            format!("{}…", part.chars().take(8).collect::<String>())
        } else {
            part.to_string()
        }
    };
    match id.split_once(':') {
        Some((kind, digest)) => format!("{}:{}", cut(kind), cut(digest)),
        None => cut(id),
    }
}

/// `terms/promises/stop-notice.descriptor` as `terms/promises/stop-notice`.
fn rel_name(rel: &str) -> &str {
    rel.strip_suffix(".descriptor").unwrap_or(rel)
}

// ---------------------------------------------------------------------------
// The actions of the page
// ---------------------------------------------------------------------------

impl App {
    /// Start reading the first time the page is shown. Called after every event and
    /// every tick, never from the draw path.
    pub fn sync_offer(&mut self) {
        if self.page() == Page::Offer && self.offer.status == Status::NotLoaded {
            self.start_offer_task();
        }
    }

    /// `r`: run the command again and read the files again.
    pub fn reload_offer(&mut self) {
        if self.offer.task.is_some() {
            self.status = "Already reading the contract".to_string();
            return;
        }
        self.start_offer_task();
        self.status = "Running nodo offer --json".to_string();
    }

    fn start_offer_task(&mut self) {
        self.offer.status = Status::Loading;
        let root = self.paths.root.clone();
        self.offer.task = Some(tokio::spawn(async move {
            let output = match tokio::time::timeout(COMMAND_TIMEOUT, run_offer_command()).await {
                Ok(output) => output,
                Err(_) => Err(format!(
                    "`nodo offer --json` did not finish in {} seconds",
                    COMMAND_TIMEOUT.as_secs()
                )),
            };
            match tokio::task::spawn_blocking(move || load_blocking(&root, output)).await {
                Ok(loaded) => loaded,
                Err(error) => Loaded::failed(format!("reading the contract failed: {error}")),
            }
        }));
    }

    /// Take the result of the task if it finished. Called on every tick.
    pub async fn poll_offer_task(&mut self) {
        if !self.offer.task.as_ref().map_or(false, |task| task.is_finished()) {
            return;
        }
        let Some(task) = self.offer.task.take() else { return };
        let loaded = task
            .await
            .unwrap_or_else(|error| Loaded::failed(format!("reading the contract failed: {error}")));
        self.offer.set_loaded(loaded);
        self.status = match &self.offer.loaded {
            Some(loaded) if loaded.model.offer.is_some() && loaded.looked.is_ok() => {
                let (used, unused, unknown) = loaded.model.counts();
                format!("{used} used, {unused} not used, {unknown} unknown")
            }
            _ => "The contract could not be read".to_string(),
        };
    }

    pub fn offer_select_tab(&mut self, digit: char) {
        let tab = match digit {
            '1' => Tab::Announcement,
            '2' => Tab::Accepted,
            _ => Tab::Contract,
        };
        self.offer.show_tab(tab);
    }

    /// Tab: the next pane.
    pub fn offer_next_pane(&mut self) {
        self.offer.focus = match self.offer.focus {
            Focus::Tree => Focus::Detail,
            Focus::Detail => Focus::Tree,
        };
    }

    fn offer_ready(&self) -> bool {
        self.offer.tab != Tab::Contract
            && self.offer.status != Status::NotLoaded
            && self.offer.ready_model().is_some()
    }

    pub fn offer_move(&mut self, delta: isize) {
        if self.offer.tab == Tab::Contract {
            return self.offer.contract_move(delta);
        }
        if !self.offer_ready() {
            return;
        }
        match self.offer.focus {
            Focus::Tree => self.offer.move_selection(delta),
            Focus::Detail => self.offer.scroll_by(delta),
        }
    }

    pub fn offer_page(&mut self, direction: isize) {
        if self.offer.tab == Tab::Contract {
            return self.offer.contract_page(direction);
        }
        if !self.offer_ready() {
            return;
        }
        let height = self.offer.detail_area.height.max(2) as isize - 1;
        match self.offer.focus {
            Focus::Tree => {
                let height = self.offer.tree_area.height.max(2) as isize - 1;
                self.offer.move_selection(direction * height)
            }
            Focus::Detail => self.offer.scroll_by(direction * height),
        }
    }

    pub fn offer_jump(&mut self, to_end: bool) {
        if self.offer.tab == Tab::Contract {
            return self.offer.contract_jump(to_end);
        }
        if !self.offer_ready() {
            return;
        }
        match self.offer.focus {
            Focus::Tree => self.offer.move_selection(if to_end { isize::MAX / 2 } else { isize::MIN / 2 }),
            Focus::Detail => {
                self.offer.detail_scroll = if to_end { self.offer.max_scroll() } else { 0 }
            }
        }
    }

    /// →: open a folder; on a row that has nothing to open, read its detail.
    pub fn offer_right(&mut self) {
        if self.offer.tab == Tab::Contract {
            return self.offer.contract_right();
        }
        if !self.offer_ready() {
            return;
        }
        if self.offer.focus == Focus::Tree && !self.offer.set_open(true) {
            self.offer.focus = Focus::Detail;
            self.offer.detail_scroll = 0;
        }
    }

    /// ←: back from the detail, or close a folder, or go up to the folder of the row.
    pub fn offer_left(&mut self) {
        if self.offer.tab == Tab::Contract {
            return self.offer.contract_left();
        }
        if !self.offer_ready() {
            return;
        }
        if self.offer.focus == Focus::Detail {
            self.offer.focus = Focus::Tree;
        } else if !self.offer.set_open(false) {
            self.offer.select_parent();
        }
    }

    /// Enter: open or close a folder, or read the detail of an entry.
    pub fn offer_enter(&mut self) {
        if self.offer.tab == Tab::Contract {
            return self.offer.contract_enter();
        }
        if !self.offer_ready() {
            return;
        }
        if self.offer.focus == Focus::Detail {
            return self.offer_open_descriptor();
        }
        if !self.offer.toggle_folder() {
            self.offer.focus = Focus::Detail;
            self.offer.detail_scroll = 0;
        }
    }

    /// Enter in the detail pane: open the file of the selected row in the CONTRACT tab.
    /// The place of the row stays in the history.
    fn offer_open_descriptor(&mut self) {
        let narrow = self.offer.narrow;
        let target = self.offer.ready_model().and_then(|model| {
            let file = match self.offer.selected_row()? {
                Row::Entry { field, entry } => model.descriptors.find(&entries_of(model, field)[entry].id),
                Row::File { item, .. } => model.items[item].file,
                Row::Member { section, place, member } => accepted::members_of(model, section, place)
                    .get(member)
                    .and_then(|m| model.descriptors.find(&m.id)),
                Row::Field { field, .. } => {
                    let at = model
                        .proto
                        .message("Peer")
                        .and_then(|m| m.fields.iter().position(|f| f.name == FIELDS[field].0))?;
                    return Some(Target::Field("Peer".to_string(), at));
                }
                _ => None,
            };
            file.map(Target::File)
        });
        match target {
            Some(target) => self.offer.open_in_contract(target, true, narrow),
            None => self.status = "This row has no file in contract/".to_string(),
        }
    }

    /// Backspace: back from the detail to the tree on a narrow terminal, otherwise back
    /// along the history.
    pub fn offer_back(&mut self) {
        if self.offer.tab == Tab::Contract {
            return self.offer.contract_back();
        }
        if self.offer.focus == Focus::Detail && self.offer.narrow {
            self.offer.focus = Focus::Tree;
        } else if !self.offer.history_back() && self.offer.focus == Focus::Detail {
            self.offer.focus = Focus::Tree;
        }
    }

    pub fn offer_toggle_unused(&mut self) {
        if self.offer.tab == Tab::Contract || self.offer.ready_model().is_none() {
            return;
        }
        self.offer.only_unused = !self.offer.only_unused;
        self.offer.selected = 0;
        self.offer.tree_offset = 0;
        self.offer.detail_scroll = 0;
        self.offer.select_first();
        self.status = if self.offer.only_unused {
            "Only what the node does not use".to_string()
        } else {
            "Everything".to_string()
        };
    }

    pub fn offer_toggle_bibliography(&mut self) {
        if self.offer.tab == Tab::Contract {
            return self.offer.contract_toggle_closure();
        }
        if self.offer.tab != Tab::Announcement || self.offer.ready_model().is_none() {
            return;
        }
        self.offer.show_bibliography = !self.offer.show_bibliography;
        self.offer.jump_to_bibliography = self.offer.show_bibliography;
        if self.offer.show_bibliography {
            self.offer.focus = Focus::Detail;
        }
    }

    /// `c`: copy the full id of the selected descriptor.
    pub fn offer_copy_id(&mut self) {
        let id = if self.offer.tab == Tab::Contract {
            self.offer.contract_selected_id()
        } else {
            self.offer.selected_id()
        };
        match id {
            Some(id) => self.copy_to_clipboard(&id),
            None => self.status = "Select a descriptor to copy its id".to_string(),
        }
    }

    /// `u`, `i`, `l`, `L`, `d` and `m` belong to the CONTRACT tab. The other tabs ignore them.
    pub fn offer_contract_key(&mut self, key: char) {
        if self.offer.tab != Tab::Contract || self.offer.ready_model().is_none() {
            return;
        }
        match key {
            'u' => self.offer.contract_toggle_used_by(),
            'i' => self.offer.contract_toggle_full_id(),
            'l' => self.offer.contract_step_link(1),
            'L' => self.offer.contract_step_link(-1),
            'd' => self.offer.contract_select_sub(Sub::Descriptors),
            'm' => self.offer.contract_select_sub(Sub::Messages),
            _ => {}
        }
    }

    pub fn click_offer(&mut self, position: Position) {
        let tab = self.offer.tab_areas.iter().find(|(_, area)| area.contains(position)).map(|(t, _)| *t);
        if let Some(tab) = tab {
            self.offer.show_tab(tab);
            return;
        }
        if self.offer.tab == Tab::Contract {
            return self.offer.contract_click(position);
        }
        if self.offer.point_at(position) {
            if self.offer.focus == Focus::Tree {
                self.offer.toggle_folder();
            }
        } else if self.offer.detail_area.contains(position) {
            self.offer.focus = Focus::Detail;
        }
    }

    /// Select the row under the pointer, for the right-click menu.
    pub fn point_offer_at(&mut self, position: Position) -> bool {
        if self.offer.tab == Tab::Contract {
            return self.offer.contract_point_at(position);
        }
        self.offer.point_at(position)
    }

    /// The wheel acts on the pane under the pointer.
    pub fn scroll_offer_at(&mut self, column: u16, row: u16, direction: isize) {
        let position = Position::new(column, row);
        if self.offer.tab == Tab::Contract {
            if self.offer.detail_area.contains(position) {
                self.offer.scroll_by(direction * 3);
            } else if self.offer.tree_area.contains(position) {
                self.offer.contract_move_selection(direction);
            } else {
                self.offer.contract_move(direction);
            }
            return;
        }
        if self.offer.detail_area.contains(position) {
            self.offer.scroll_by(direction * 3);
        } else if self.offer.tree_area.contains(position) {
            self.offer.move_selection(direction);
        } else if self.offer.focus == Focus::Detail {
            self.offer.scroll_by(direction * 3);
        } else {
            self.offer.move_selection(direction);
        }
    }
}

impl OfferState {
    /// Show a tab. The rows of a tab are not the rows of another, so the selection starts
    /// again.
    fn show_tab(&mut self, tab: Tab) {
        if self.tab != tab {
            self.tab = tab;
            self.detail_scroll = 0;
            self.select_first();
        }
        self.focus = Focus::Tree;
    }

    pub fn set_loaded(&mut self, loaded: Loaded) {
        self.reset_contract(&loaded.model);
        // The rows and the files are new, so the places of the old ones mean nothing.
        self.history.clear();
        self.search = search::SearchState::default();
        self.loaded = Some(loaded);
        self.status = Status::Ready;
        self.detail_scroll = 0;
        self.select_first();
    }

    /// The model, if the page can draw the tree: the folder was found and the JSON read.
    pub fn ready_model(&self) -> Option<&ContractModel> {
        let loaded = self.loaded.as_ref()?;
        (loaded.looked.is_ok() && loaded.model.offer.is_some()).then_some(&loaded.model)
    }

    pub(super) fn selected_row(&self) -> Option<Row> {
        let model = self.ready_model()?;
        self.rows(model).get(self.selected).cloned()
    }

    /// Select the first row again, for a test that sets the tab by hand.
    #[cfg(test)]
    pub(crate) fn select_first_row(&mut self) {
        self.select_first();
    }

    fn select_first(&mut self) {
        let first = self
            .ready_model()
            .and_then(|model| self.rows(model).iter().position(Row::selectable));
        self.selected = first.unwrap_or(0);
        self.tree_offset = 0;
    }

    fn move_selection(&mut self, delta: isize) {
        let Some(model) = self.ready_model() else { return };
        let rows = self.rows(model);
        let selectable: Vec<usize> =
            rows.iter().enumerate().filter(|(_, r)| r.selectable()).map(|(i, _)| i).collect();
        if selectable.is_empty() {
            return;
        }
        let at = selectable.iter().position(|i| *i >= self.selected).unwrap_or(selectable.len() - 1);
        let target = (at as isize).saturating_add(delta).clamp(0, selectable.len() as isize - 1);
        let target = selectable[target as usize];
        if target != self.selected {
            self.selected = target;
            self.detail_scroll = 0;
        }
    }

    /// Select the folder row above the selected row.
    fn select_parent(&mut self) {
        let Some(model) = self.ready_model() else { return };
        let rows = self.rows(model);
        let parent = rows.iter().take(self.selected).rposition(|row| match rows.get(self.selected) {
            Some(Row::Entry { .. }) => matches!(row, Row::Field { .. }),
            Some(Row::File { .. }) => matches!(row, Row::Group { .. }),
            Some(Row::Member { place: Some(_), .. }) => matches!(row, Row::Place { .. }),
            Some(Row::Member { .. }) | Some(Row::Place { .. }) => matches!(row, Row::Section { .. }),
            _ => false,
        });
        if let Some(parent) = parent {
            self.selected = parent;
            self.detail_scroll = 0;
        }
    }

    /// Open or close the folder under the selection. False if the row is not a folder.
    fn toggle_folder(&mut self) -> bool {
        let key = match self.selected_row() {
            Some(Row::Field { field, .. }) => field_key(field),
            Some(Row::Group { field, .. }) if !self.only_unused => group_key(field),
            Some(Row::Group { .. }) => return true,
            Some(Row::Section { section, .. }) => accepted::section_key(section),
            Some(Row::Place { place, .. }) => {
                let model = self.ready_model();
                match model.and_then(|m| accepted::places(m).get(place).cloned()) {
                    Some(name) => accepted::place_key(&name),
                    None => return false,
                }
            }
            _ => return false,
        };
        if !self.toggled.remove(&key) {
            self.toggled.insert(key);
        }
        true
    }

    /// Open (`true`) or close (`false`) the folder under the selection. False if it is
    /// not a folder, or it already is in that state.
    fn set_open(&mut self, open: bool) -> bool {
        match self.selected_row() {
            Some(Row::Field { open: now, .. })
            | Some(Row::Group { open: now, .. })
            | Some(Row::Section { open: now, .. })
            | Some(Row::Place { open: now, .. }) => {
                if now != open {
                    self.toggle_folder();
                    return true;
                }
                // An open folder on →: the detail is next, so say "not handled".
                !open
            }
            _ => false,
        }
    }

    /// The full id of the selected descriptor, if the row has one.
    fn selected_id(&self) -> Option<String> {
        let model = self.ready_model()?;
        match self.selected_row()? {
            Row::Entry { field, entry } => Some(entries_of(model, field)[entry].id.clone()),
            Row::File { item, .. } => Some(model.items[item].id.clone()),
            Row::Member { section, place, member } => {
                accepted::members_of(model, section, place).get(member).map(|m| m.id.clone())
            }
            _ => None,
        }
    }

    /// Select the tree row at `position`. False if no row is there.
    fn point_at(&mut self, position: Position) -> bool {
        if self.tab == Tab::Contract || !self.tree_area.contains(position) {
            return false;
        }
        let Some(model) = self.ready_model() else { return false };
        let rows = self.rows(model);
        let at = self.tree_offset + (position.y - self.tree_area.y) as usize;
        if rows.get(at).map_or(false, Row::selectable) {
            self.selected = at;
            self.detail_scroll = 0;
            self.focus = Focus::Tree;
            true
        } else {
            false
        }
    }

    fn max_scroll(&self) -> usize {
        self.detail_lines.saturating_sub(self.detail_area.height as usize)
    }

    fn scroll_by(&mut self, delta: isize) {
        let next = (self.detail_scroll as isize).saturating_add(delta).max(0) as usize;
        self.detail_scroll = next.min(self.max_scroll());
    }
}

// ---------------------------------------------------------------------------
// Text helpers
// ---------------------------------------------------------------------------

/// `text` in lines of at most `width` columns, cut at spaces where it can.
pub(crate) fn wrap_text(text: &str, width: usize) -> Vec<String> {
    let width = width.max(1);
    let mut lines = Vec::new();
    for paragraph in text.split('\n') {
        let mut line = String::new();
        for word in paragraph.split(' ').filter(|w| !w.is_empty()) {
            let word_width = word.width();
            if !line.is_empty() && line.width() + 1 + word_width <= width {
                line.push(' ');
                line.push_str(word);
            } else if line.is_empty() && word_width <= width {
                line.push_str(word);
            } else {
                if !line.is_empty() {
                    lines.push(std::mem::take(&mut line));
                }
                if word_width <= width {
                    line.push_str(word);
                } else {
                    let mut pieces = split_to_width(word, width);
                    line = pieces.pop().unwrap_or_default();
                    lines.extend(pieces);
                }
            }
        }
        lines.push(line);
    }
    lines
}

/// `left` and `right` on one line of `width` columns, `right` flush to the edge.
pub(crate) fn spread(left: &str, right: &str, width: usize) -> (String, usize) {
    let room = width.saturating_sub(right.width() + 1);
    let left = truncate(left, room);
    let pad = width.saturating_sub(left.width() + right.width());
    (format!("{left}{}", " ".repeat(pad)), pad)
}

pub(crate) fn rule(title: &str, width: usize) -> Line<'static> {
    let title = format!(" {title} ");
    let side = width.saturating_sub(title.width());
    let text = format!("{}{title}{}", "─".repeat(side / 2), "─".repeat(side - side / 2));
    Line::from(Span::styled(truncate(&text, width), Style::default().fg(muted())))
}

pub(crate) fn plain_line(text: impl Into<String>) -> Line<'static> {
    Line::from(Span::styled(text.into(), Style::default().fg(text_colour())))
}

pub(crate) fn muted_line(text: impl Into<String>) -> Line<'static> {
    Line::from(Span::styled(text.into(), Style::default().fg(muted())))
}

pub(crate) fn paragraph_lines(text: &str, width: usize, style: Style) -> Vec<Line<'static>> {
    wrap_text(text, width).into_iter().map(|l| Line::from(Span::styled(l, style))).collect()
}

/// `key  value`, the value wrapped under its own column.
pub(crate) fn pair_lines(key: &str, value: &str, key_width: usize, width: usize) -> Vec<Line<'static>> {
    let key_width = key_width.min(width / 2);
    let room = width.saturating_sub(key_width + 2).max(1);
    let mut out = Vec::new();
    for (at, piece) in wrap_text(value, room).into_iter().enumerate() {
        let label = if at == 0 { truncate(key, key_width) } else { String::new() };
        out.push(Line::from(vec![
            Span::styled(format!("{label:<key_width$}  "), Style::default().fg(label_colour())),
            Span::styled(piece, Style::default().fg(text_colour())),
        ]));
    }
    out
}

fn json_text(value: &Value) -> String {
    match value {
        Value::String(text) => text.clone(),
        other => serde_json::to_string(other).unwrap_or_default(),
    }
}

/// The lines of `value`: a key and a value for each key of an object, or the value.
fn value_lines(value: &Value, width: usize) -> Vec<Line<'static>> {
    match value {
        Value::Object(map) if !map.is_empty() => {
            let key_width = map.keys().map(|k| k.width()).max().unwrap_or(0).min(22);
            map.iter().flat_map(|(k, v)| pair_lines(k, &json_text(v), key_width, width)).collect()
        }
        other => pair_lines("value", &json_text(other), 5, width),
    }
}

fn mark_of(state: State) -> (char, Color) {
    match state {
        State::Used => ('●', good()),
        State::Unknown => ('!', warn()),
        _ => ('○', muted()),
    }
}

// ---------------------------------------------------------------------------
// The detail pane
// ---------------------------------------------------------------------------

/// The text that the formal of a file shows: the bytes as text.
fn formal_lines(model: &ContractModel, file: usize, width: usize) -> Vec<Line<'static>> {
    let file = &model.descriptors.files[file];
    if file.is_document() {
        return vec![muted_line(format!("a document: {} bytes of raw data", file.formal.len()))];
    }
    let text = String::from_utf8_lossy(&file.formal);
    text.lines()
        .flat_map(|line| {
            wrap_text(line, width).into_iter().map(|l| plain_line(l)).collect::<Vec<_>>()
        })
        .collect()
}

/// The item of the model for an id that the code writes, if a file has the id.
fn item_of<'a>(model: &'a ContractModel, id: &str) -> Option<&'a Item> {
    let file = model.descriptors.find(id)?;
    model.items.iter().find(|item| item.file == Some(file))
}

/// The bibliography block of an entry. It returns the lines and the index of the first.
fn bibliography_lines(
    model: &ContractModel,
    item: Option<&Item>,
    expanded: bool,
    width: usize,
) -> Vec<Line<'static>> {
    let mut lines = vec![rule("BIBLIOGRAPHY OF THE ANNOUNCEMENT", width)];
    let all = model.announcement_bibliography();
    let size: usize = all.iter().filter_map(|(_, file)| *file).map(|f| model.descriptors.files[f].formal.len()).sum();
    lines.push(plain_line(format!(
        "Signed.Body.bibliography: {} entries · {} bytes",
        all.len(),
        size
    )));
    if let Some(item) = item {
        let needs: Vec<String> = model
            .closure(item)
            .iter()
            .map(|entry| rel_name(&model.descriptors.files[entry.file].rel).to_string())
            .collect();
        let hint = if expanded { "[b] hide" } else { "[b] show" };
        let text = if needs.is_empty() {
            format!("this entry needs: nothing   {hint}")
        } else {
            format!("this entry needs: {}   {hint}", needs.join(", "))
        };
        lines.extend(paragraph_lines(&text, width, Style::default().fg(text_colour())));
    } else {
        lines.push(muted_line(if expanded { "[b] hide" } else { "[b] show" }));
    }
    if expanded {
        if all.is_empty() {
            lines.push(muted_line("the announcement has no bibliography"));
        }
        for (id, file) in &all {
            match file {
                Some(file) => lines.extend(paragraph_lines(
                    &format!("→ {}", rel_name(&model.descriptors.files[*file].rel)),
                    width,
                    Style::default().fg(accent()),
                )),
                None => lines.extend(paragraph_lines(
                    &format!("! {} (no file has this id)", short_id(id)),
                    width,
                    Style::default().fg(warn()),
                )),
            }
        }
    }
    lines
}

/// The first line of a detail: a name, and at the right edge a mark and a word.
pub(crate) fn header_line(left: &str, mark: Option<(char, Color, &str)>, width: usize) -> Line<'static> {
    match mark {
        Some((symbol, colour, word)) => {
            let right = format!("{symbol} {word}");
            let (left, _) = spread(left, &right, width);
            Line::from(vec![
                Span::styled(left, Style::default().fg(text_colour()).bold()),
                Span::styled(right, Style::default().fg(colour).bold()),
            ])
        }
        None => Line::from(Span::styled(truncate(left, width), Style::default().fg(text_colour()).bold())),
    }
}

/// The title of the detail pane, and its lines. It reads only the model.
fn detail_for(
    state: &OfferState,
    model: &ContractModel,
    row: Option<&Row>,
    width: usize,
) -> (String, Vec<Line<'static>>, Option<usize>) {
    let offer = model.offer.as_ref();
    let header = |left: &str, mark: Option<(char, Color, &str)>| header_line(left, mark, width);
    let mut lines: Vec<Line<'static>> = Vec::new();
    match row {
        Some(Row::Field { field, count, .. }) => {
            let (name, folders) = FIELDS[*field];
            lines.push(header(&format!("Peer.{name}"), None));
            if let Some(f) = model.proto.message("Peer").and_then(|m| m.fields.iter().find(|f| f.name == name)) {
                let kind = format!(
                    "{}{} · field {}",
                    if f.repeated { "repeated " } else { "" },
                    f.type_name.rsplit('.').next().unwrap_or(&f.type_name),
                    f.number
                );
                lines.push(muted_line(truncate(&kind, width)));
                lines.push(rule("CONTRACT TEXT", width));
                let comment = f.comment.lines().map(str::trim).collect::<Vec<_>>().join(" ");
                lines.extend(paragraph_lines(&comment, width, Style::default().fg(text_colour())));
            }
            lines.push(rule("IN THIS NODE", width));
            lines.push(plain_line(format!(
                "the node announces {count} {}",
                if *count == 1 { "entry" } else { "entries" }
            )));
            let unused = unused_items(model, *field).len();
            let in_contract = model.items.iter().filter(|i| in_field(model, i, *field)).count();
            lines.extend(paragraph_lines(
                &format!("folder {}: {in_contract} files, {unused} not used", folders.join(", ")),
                width,
                Style::default().fg(muted()),
            ));
            (format!(" Peer.{name} "), lines, None)
        }
        Some(Row::Entry { field, entry }) => {
            let name = FIELDS[*field].0;
            let used = &entries_of(model, *field)[*entry];
            let label = entry_label(model, used);
            let file = model.descriptors.find(&used.id);
            let item = item_of(model, &used.id);
            let mark = if file.is_some() {
                ('●', good(), "EXPOSED")
            } else {
                ('!', warn(), "NO FILE")
            };
            lines.push(header(&format!("{name}[{entry}] · {label}"), Some(mark)));
            let prose = offer.map_or(false, |o| o.announcement.prose_sent);
            lines.push(plain_line(format!(
                "id {}   [c] copy   prose: {}",
                short_id(&used.id),
                if prose { "sent" } else { "not sent" }
            )));
            if !used.code.is_empty() {
                let code = match used.code.rsplit_once(':') {
                    Some((path, function)) => format!("{path} · {function}"),
                    None => used.code.clone(),
                };
                lines.extend(pair_lines("code", &code, 4, width));
            }
            if file.is_none() {
                lines.push(rule("NO FILE", width));
                lines.extend(paragraph_lines(
                    "The node uses this id. No file of contract/descriptors/ has it.",
                    width,
                    Style::default().fg(warn()),
                ));
                for missing in offer.iter().flat_map(|o| o.unknown.iter()).filter(|u| u.id == used.id) {
                    if let Some(reason) = &missing.reason {
                        lines.extend(pair_lines("reason", reason, 6, width));
                    }
                }
            }
            lines.push(rule("VALUE", width));
            match used.data.get("value") {
                Some(value) => lines.extend(value_lines(value, width)),
                None => lines.push(muted_line("no value")),
            }
            let extra = extra_keys(used);
            if !extra.is_empty() {
                let key_width = extra.keys().map(|k| k.width()).max().unwrap_or(0).min(22);
                for (key, value) in &extra {
                    lines.extend(pair_lines(key, &json_text(value), key_width, width));
                }
            }
            if let Some(file) = file {
                lines.push(rule("FORMAL", width));
                lines.extend(formal_lines(model, file, width));
            }
            let anchor = lines.len();
            lines.extend(bibliography_lines(model, item, state.show_bibliography, width));
            (format!(" Peer.{name} "), lines, Some(anchor))
        }
        Some(Row::File { field, item }) => {
            let item = &model.items[*item];
            let file = model.file(item);
            let state_word = match item.state {
                State::NotListed => "NOT LISTED",
                _ => "NOT USED",
            };
            let label = file.map_or_else(|| short_id(&item.id), |f| f.name().to_string());
            lines.push(header(&label, Some(('○', muted(), state_word))));
            lines.push(plain_line(format!("id {}   [c] copy", short_id(&item.id))));
            if let Some(file) = file {
                lines.extend(pair_lines("file", rel_name(&file.rel), 4, width));
            }
            lines.extend(pair_lines("place", &format!("Peer.{}", FIELDS[*field].0), 4, width));
            lines.push(rule("STATE", width));
            let text = match item.state {
                State::NotListed => {
                    "The file exists. The JSON of nodo offer --json does not list it, so the page does not call it used."
                }
                _ => "The file exists. No code of the node uses it.",
            };
            lines.extend(paragraph_lines(text, width, Style::default().fg(text_colour())));
            if let Some(file) = file {
                if !file.prose.trim().is_empty() {
                    lines.push(rule("PROSE", width));
                    lines.extend(paragraph_lines(&file.prose, width, Style::default().fg(text_colour())));
                }
            }
            let file_index = item.file;
            if let Some(file) = file_index {
                lines.push(rule("FORMAL", width));
                lines.extend(formal_lines(model, file, width));
            }
            let anchor = lines.len();
            lines.extend(bibliography_lines(model, Some(item), state.show_bibliography, width));
            (format!(" {label} "), lines, Some(anchor))
        }
        Some(Row::Group { field, count, .. }) => {
            let (name, folders) = FIELDS[*field];
            lines.push(header(&format!("in the contract, not used · {name}"), None));
            lines.extend(paragraph_lines(
                &format!("{count} files of {} that the node does not announce", folders.join(", ")),
                width,
                Style::default().fg(muted()),
            ));
            lines.push(rule("FILES", width));
            for at in unused_items(model, *field) {
                let item = &model.items[at];
                if let Some(file) = model.file(item) {
                    lines.push(Line::from(vec![
                        Span::styled("○ ", Style::default().fg(muted())),
                        Span::styled(truncate(file.name(), width.saturating_sub(2)), Style::default().fg(text_colour())),
                    ]));
                }
            }
            (format!(" not used · {name} "), lines, None)
        }
        Some(row @ (Row::Section { .. } | Row::Place { .. } | Row::Member { .. })) => {
            accepted::detail(model, row, width)
        }
        _ => (" OFFER ".to_string(), vec![muted_line("Nothing is selected.")], None),
    }
}

// ---------------------------------------------------------------------------
// Drawing
// ---------------------------------------------------------------------------

pub fn draw(frame: &mut Frame, app: &mut App, area: Rect) {
    let state = &mut app.offer;
    state.tab_areas.clear();
    state.contract.sub_areas.clear();
    state.tree_area = Rect::ZERO;
    state.detail_area = Rect::ZERO;
    let Some(loaded) = state.loaded.take() else {
        let text = if state.status == Status::NotLoaded {
            "Opening the page…"
        } else {
            "Reading the contract and running `nodo offer --json`…"
        };
        frame.render_widget(Paragraph::new(text).block(section_block(" OFFER ", muted())), area);
        return;
    };
    if loaded.looked.is_err() || loaded.model.offer.is_none() {
        draw_problem(frame, &loaded, state.status == Status::Loading, area);
    } else {
        draw_ready(frame, state, &loaded.model, area);
        if let Some(popup) = state.search.popup.as_mut() {
            search::draw_popup(frame, popup, area);
        }
    }
    state.loaded = Some(loaded);
}

/// The cause, and the places that were searched, as DOCS does.
fn draw_problem(frame: &mut Frame, loaded: &Loaded, reloading: bool, area: Rect) {
    let mut lines = vec![
        Line::from(Span::styled(
            "The OFFER page cannot show the node.",
            Style::default().fg(warn()).bold(),
        )),
        Line::from(""),
    ];
    if reloading {
        lines.push(Line::from(Span::styled("Reading again…", Style::default().fg(accent()))));
        lines.push(Line::from(""));
    }
    for problem in &loaded.model.problems {
        lines.push(Line::from(format!("Cause: {problem}")));
    }
    if let Err(looked) = &loaded.looked {
        lines.push(Line::from(""));
        if looked.is_empty() {
            lines.push(Line::from("No place was searched for contract/."));
        } else {
            lines.push(Line::from("Looked for contract/ in:"));
            for path in looked.iter().take(12) {
                lines.push(Line::from(Span::styled(
                    format!("  {}", path.display()),
                    Style::default().fg(muted()),
                )));
            }
        }
        lines.push(Line::from(format!("Set {CONTRACT_DIR_ENV} to the folder and press r.")));
    } else if loaded.model.offer.is_none() {
        lines.push(Line::from(""));
        lines.push(Line::from("The page needs the output of `nodo offer --json`. Run it in a shell to see why it fails."));
    }
    lines.push(Line::from(""));
    lines.push(Line::from(Span::styled("r  run again", Style::default().fg(accent()))));
    frame.render_widget(
        Paragraph::new(lines).block(section_block(" OFFER ", warn())).wrap(Wrap { trim: false }),
        area,
    );
}

fn draw_ready(frame: &mut Frame, state: &mut OfferState, model: &ContractModel, area: Rect) {
    if area.height < 3 {
        return;
    }
    let narrow = area.width < NARROW_WIDTH;
    state.narrow = narrow;
    // One line for the warning, if the folder and the binary disagree and there is room.
    let warning = model.proto_warning.as_ref().filter(|_| area.height >= 8);
    let rows = Layout::vertical([
        Constraint::Length(1),
        Constraint::Length(u16::from(warning.is_some())),
        Constraint::Min(0),
    ])
    .split(area);
    draw_tabs(frame, state, model, narrow, rows[0]);
    if let Some(text) = warning {
        let text = format!("! {text}");
        frame.render_widget(
            Paragraph::new(Span::styled(truncate(&text, area.width as usize), Style::default().fg(warn()))),
            rows[1],
        );
    }
    let body = rows[2];
    if state.tab == Tab::Contract {
        contract::draw(frame, state, model, body, narrow);
        return;
    }
    let all_rows = state.rows(model);
    if state.selected >= all_rows.len() || !all_rows[state.selected].selectable() {
        state.selected = all_rows.iter().position(Row::selectable).unwrap_or(0);
    }
    if narrow {
        match state.focus {
            Focus::Tree => draw_tree(frame, state, model, &all_rows, body),
            Focus::Detail => {
                let crumb = Layout::vertical([Constraint::Length(1), Constraint::Min(0)]).split(body);
                let text = breadcrumb(model, all_rows.get(state.selected));
                frame.render_widget(
                    Paragraph::new(Span::styled(truncate(&text, body.width as usize), Style::default().fg(muted()))),
                    crumb[0],
                );
                draw_detail(frame, state, model, &all_rows, crumb[1]);
            }
        }
        return;
    }
    // The names of the places are long, so ACCEPTED gives its tree more room.
    let tree_width = if state.tab == Tab::Accepted {
        (body.width * 2 / 5).clamp(30, 40)
    } else {
        (body.width * 3 / 10).clamp(24, 36)
    };
    let split = Layout::horizontal([Constraint::Length(tree_width), Constraint::Min(10)]).split(body);
    draw_tree(frame, state, model, &all_rows, split[0]);
    draw_detail(frame, state, model, &all_rows, split[1]);
}

fn breadcrumb(model: &ContractModel, row: Option<&Row>) -> String {
    match row {
        Some(Row::Field { field, .. }) => format!("Peer › {}", FIELDS[*field].0),
        Some(Row::Entry { field, entry }) => {
            format!("Peer › {} › {}", FIELDS[*field].0, entry_label(model, &entries_of(model, *field)[*entry]))
        }
        Some(Row::Group { field, .. }) => format!("not used › {}", FIELDS[*field].0),
        Some(row @ (Row::Section { .. } | Row::Place { .. } | Row::Member { .. })) => {
            accepted::breadcrumb(model, row)
        }
        Some(Row::File { item, .. }) => match model.file(&model.items[*item]) {
            Some(file) => rel_name(&file.rel).replace('/', " › "),
            None => "not used".to_string(),
        },
        _ => String::new(),
    }
}

fn draw_tabs(frame: &mut Frame, state: &mut OfferState, model: &ContractModel, narrow: bool, area: Rect) {
    let mut spans: Vec<Span> = Vec::new();
    let mut x = area.x;
    for tab in Tab::ALL {
        let title = if narrow { tab.short_title() } else { tab.title() };
        let selected = state.tab == tab;
        let text = if selected { format!(" ◆ {title} ") } else { format!(" {title} ") };
        let width = text.width() as u16;
        let style = if selected {
            Style::default().fg(accent()).bold()
        } else {
            Style::default().fg(muted())
        };
        state.tab_areas.push((tab, Rect::new(x, area.y, width.min(area.right().saturating_sub(x)), 1)));
        x = x.saturating_add(width);
        spans.push(Span::styled(text, style));
    }
    if state.tab == Tab::Contract {
        spans.extend(contract::sub_tab_spans(state, narrow, x, area));
    }
    let used: usize = spans.iter().map(|s| s.content.width()).sum();
    let right = (state.tab == Tab::Accepted)
        .then(|| "services that this node agrees to run".to_string())
        .or_else(|| model.offer.as_ref().filter(|_| state.tab == Tab::Announcement).map(|offer| {
        let announcement = &offer.announcement;
        let when = match (announcement.signed, announcement.ts) {
            (true, Some(ts)) => format!("signed ts {ts}"),
            (true, None) => "signed".to_string(),
            _ => "not signed".to_string(),
        };
        let count = announcement.uris.len();
        format!("{when} · {count} {}", if count == 1 { "address" } else { "addresses" })
    }));
    if let Some(right) = right {
        if !narrow && used + right.width() + 2 <= area.width as usize {
            let pad = area.width as usize - used - right.width();
            spans.push(Span::raw(" ".repeat(pad)));
            spans.push(Span::styled(right, Style::default().fg(muted())));
        }
    }
    frame.render_widget(Paragraph::new(Line::from(spans)), area);
}

fn draw_tree(frame: &mut Frame, state: &mut OfferState, model: &ContractModel, rows: &[Row], area: Rect) {
    let focused = state.focus == Focus::Tree;
    let colour = if focused { accent() } else { muted() };
    let title = if state.tab == Tab::Accepted { " Accepted " } else { " Peer · announced " };
    let block = section_block(title, colour);
    let mut inner = block.inner(area);
    frame.render_widget(block, area);
    if state.tab == Tab::Accepted {
        inner = accepted::draw_legend(frame, inner);
    }
    state.tree_area = inner;
    let height = inner.height as usize;
    if state.selected < state.tree_offset {
        state.tree_offset = state.selected;
    } else if height > 0 && state.selected >= state.tree_offset + height {
        state.tree_offset = state.selected + 1 - height;
    }
    state.tree_offset = state.tree_offset.min(rows.len().saturating_sub(height));
    let width = inner.width as usize;
    let lines: Vec<Line> = rows
        .iter()
        .enumerate()
        .skip(state.tree_offset)
        .take(height)
        .map(|(at, row)| tree_line(model, row, at == state.selected, focused, width))
        .collect();
    frame.render_widget(Paragraph::new(lines), inner);
}

fn tree_line(model: &ContractModel, row: &Row, selected: bool, focused: bool, width: usize) -> Line<'static> {
    let (left, right, mark): (String, String, Option<(char, Color)>) = match row {
        Row::Field { field, count, open } => (
            format!("{} {}", if *open { "▾" } else { "▸" }, FIELDS[*field].0),
            count.to_string(),
            None,
        ),
        Row::Entry { field, entry } => {
            let used = &entries_of(model, *field)[*entry];
            let state = if is_unknown(model, used) { State::Unknown } else { State::Used };
            let (symbol, colour) = mark_of(state);
            let pointer = if selected { "▶" } else { " " };
            (format!("  {pointer} {}", entry_label(model, used)), symbol.to_string(), Some((symbol, colour)))
        }
        Row::Rule => {
            // The long title does not fit the narrowest tree.
            let title = if width >= 28 { "in the contract, not used" } else { "contract, not used" };
            return rule(title, width);
        }
        Row::Group { field, count, open } => (
            format!("{} ○ {}", if *open { "▾" } else { "▸" }, FIELDS[*field].0),
            count.to_string(),
            None,
        ),
        Row::File { item, .. } => {
            let item = &model.items[*item];
            let name = model.file(item).map_or_else(|| short_id(&item.id), |f| f.name().to_string());
            let pointer = if selected { "▶" } else { " " };
            (format!("  {pointer} {name}"), "○".to_string(), Some(('○', muted())))
        }
        Row::Section { .. } | Row::Place { .. } | Row::Member { .. } => {
            accepted::tree_parts(model, row, selected)
        }
        Row::Note(text) => {
            let style = if text.starts_with('!') { Style::default().fg(warn()) } else { Style::default().fg(muted()) };
            return Line::from(Span::styled(truncate(text, width), style));
        }
    };
    row_line(left, right, mark, selected, focused, width)
}

/// One row of a tree: `left`, and `right` at the edge. `mark` colours `right`.
pub(crate) fn row_line(
    left: String,
    right: String,
    mark: Option<(char, Color)>,
    selected: bool,
    focused: bool,
    width: usize,
) -> Line<'static> {
    let (left, _) = spread(&left, &right, width.saturating_sub(right.width()));
    let base = if selected {
        if focused {
            selected_style()
        } else {
            Style::default().fg(accent()).bold()
        }
    } else {
        Style::default().fg(text_colour())
    };
    let right_style = match mark {
        Some((_, colour)) if !(selected && focused) => Style::default().fg(colour),
        _ if selected && focused => selected_style(),
        _ => Style::default().fg(muted()),
    };
    Line::from(vec![Span::styled(left, base), Span::styled(right, right_style)])
}

fn draw_detail(frame: &mut Frame, state: &mut OfferState, model: &ContractModel, rows: &[Row], area: Rect) {
    let focused = state.focus == Focus::Detail;
    let colour = if focused { accent() } else { muted() };
    let probe = section_block("", colour);
    let inner = probe.inner(area);
    state.detail_area = inner;
    let (title, lines, anchor) = detail_for(state, model, rows.get(state.selected), inner.width as usize);
    state.detail_lines = lines.len();
    if state.jump_to_bibliography {
        state.jump_to_bibliography = false;
        if let Some(anchor) = anchor {
            state.detail_scroll = anchor;
        }
    }
    state.detail_scroll = state.detail_scroll.min(state.max_scroll());
    let height = inner.height as usize;
    let total = lines.len();
    let scroll = state.detail_scroll;
    let shown: Vec<Line> = lines.into_iter().skip(scroll).take(height).collect();
    render_pane(frame, area, title, shown, total, scroll, height, colour);
}

/// The detail pane: the lines that fit, and the range of lines at the bottom edge.
#[allow(clippy::too_many_arguments)]
pub(crate) fn render_pane(
    frame: &mut Frame,
    area: Rect,
    title: String,
    shown: Vec<Line<'static>>,
    total: usize,
    scroll: usize,
    height: usize,
    colour: Color,
) {
    let mut block = section_block(title, colour);
    if total > height {
        let last = (scroll + height).min(total);
        block = block.title(
            ratatui::widgets::block::Title::from(Span::styled(
                format!(" {}–{last}/{total} ", scroll + 1),
                Style::default().fg(muted()),
            ))
            .position(ratatui::widgets::block::Position::Bottom)
            .alignment(Alignment::Right),
        );
    }
    frame.render_widget(Paragraph::new(shown).block(block), area);
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

/// What the tests of this page and the sweep of the sizes share.
#[cfg(test)]
pub(crate) mod fixture {
    use super::*;
    use crate::contract_model::Descriptors;

    pub(crate) const SAMPLE: &str = include_str!("../../../../tests/tui_fixtures/offer_sample.json");

    pub(crate) fn repo_root() -> PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..").canonicalize().unwrap()
    }

    pub(crate) fn copy_tree(from: &Path, to: &Path) {
        std::fs::create_dir_all(to).unwrap();
        for entry in std::fs::read_dir(from).unwrap().flatten() {
            let name = entry.file_name();
            if name == "documents" {
                // 150 MB of raw documents: hashing them in a debug build takes minutes.
                continue;
            }
            let target = to.join(&name);
            if entry.file_type().unwrap().is_dir() {
                copy_tree(&entry.path(), &target);
            } else {
                std::fs::copy(entry.path(), target).unwrap();
            }
        }
    }

    /// A copy of `contract/` without `descriptors/documents/`, made once. No test of
    /// this page needs a document, and the loader hashes every file.
    pub(crate) fn contract() -> PathBuf {
        static DIR: std::sync::OnceLock<PathBuf> = std::sync::OnceLock::new();
        DIR.get_or_init(|| {
            let dir = std::env::temp_dir().join(format!("nodo-tui-offer-{}", std::process::id())).join("contract");
            let _ = std::fs::remove_dir_all(dir.parent().unwrap());
            copy_tree(&repo_root().join("contract"), &dir);
            dir
        })
        .clone()
    }

    pub(crate) fn load_small(output: Result<String, String>) -> Loaded {
        let dir = contract();
        let model = ContractModel::load(Some(&dir), output);
        Loaded { looked: Ok(dir), model }
    }

    pub(crate) fn id_of(rel: &str) -> String {
        let descriptors = Descriptors::load(&contract().join("descriptors"));
        let at = descriptors.by_rel(rel).unwrap();
        descriptors.files[at].id.clone()
    }

    /// A JSON like the sample, with entries in `payment_contracts` and `promises`.
    pub(crate) fn json_with_entries() -> String {
        let mut value: Value = serde_json::from_str(SAMPLE).unwrap();
        let fields = &mut value["announcement"]["fields"];
        fields["payment_contracts"] = serde_json::json!([{
            "id": id_of("contracts/payment/bitcoin-p2wpkh.descriptor"),
            "value": {"mu_per_unit": 1000, "token_id": "BTC"},
            "code": "src/gateway/utils.py:_local_payment_contracts",
        }]);
        fields["promises"] = serde_json::json!([{
            "id": id_of("terms/promises/stop-notice.descriptor"),
            "value": 15,
            "code": "src/gateway/utils.py:_promises",
        }]);
        // The two files are now used, so they are not in `unused`.
        let used = [
            id_of("contracts/payment/bitcoin-p2wpkh.descriptor"),
            id_of("terms/promises/stop-notice.descriptor"),
        ];
        let unused = value["unused"].as_array_mut().unwrap();
        unused.retain(|u| !used.contains(&u["id"].as_str().unwrap().to_string()));
        value.to_string()
    }


    /// A model that is read one time: reading it hashes every file.
    pub(crate) fn sample_loaded() -> Loaded {
        static LOADED: std::sync::OnceLock<Loaded> = std::sync::OnceLock::new();
        LOADED.get_or_init(|| load_small(Ok(json_with_entries()))).clone()
    }
}


#[cfg(test)]
mod tests {
    use super::fixture::*;
    use super::*;
    use crate::handler::{handle_key_events, handle_mouse_events};
    use crossterm::event::{KeyCode, KeyEvent, KeyModifiers, MouseButton, MouseEvent, MouseEventKind};
    use ratatui::{backend::TestBackend, Terminal};

    pub(super) fn app_with(output: Result<String, String>) -> App {
        let mut app = App::default();
        app.tabs.select_page(Page::Offer);
        app.offer.set_loaded(load_small(output));
        app
    }

    pub(super) fn ready_app() -> App {
        let mut app = App::default();
        app.tabs.select_page(Page::Offer);
        app.offer.set_loaded(sample_loaded());
        app
    }

    pub(super) fn draw(app: &mut App, width: u16, height: u16) -> Vec<String> {
        let mut terminal = Terminal::new(TestBackend::new(width, height)).unwrap();
        terminal.draw(|frame| crate::ui::render(app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        (0..buffer.area.height)
            .map(|y| (0..buffer.area.width).map(|x| buffer.get(x, y).symbol()).collect())
            .collect()
    }

    pub(super) fn press(app: &mut App, code: KeyCode) {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        rt.block_on(handle_key_events(KeyEvent::new(code, KeyModifiers::NONE), app)).unwrap();
    }

    pub(super) fn click(app: &mut App, kind: MouseEventKind, column: u16, row: u16) {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        rt.block_on(handle_mouse_events(
            MouseEvent { kind, column, row, modifiers: KeyModifiers::NONE },
            app,
        ))
        .unwrap();
    }

    pub(super) fn text(screen: &[String]) -> String {
        screen.join("\n")
    }

    fn select(app: &mut App, wanted: impl Fn(&Row) -> bool) {
        let model = app.offer.ready_model().unwrap();
        let at = app.offer.rows(model).iter().position(wanted).expect("the row exists");
        app.offer.selected = at;
    }

    // -- layout --------------------------------------------------------------

    #[test]
    fn the_announcement_is_drawn_at_every_width() {
        for (width, height) in [(60u16, 30u16), (80, 30), (104, 30), (160, 30)] {
            let mut app = ready_app();
            let screen = draw(&mut app, width, height);
            let shown = text(&screen);
            assert!(shown.contains("payment_contracts"), "{width}: {shown}");
            assert!(shown.contains("promises"), "{width}: {shown}");
            assert!(shown.contains("contract, not used"), "{width}: {shown}");
            assert!(shown.contains("bitcoin-p2wpkh"), "{width}: {shown}");
            assert!(shown.contains('●'), "{width}: {shown}");
            if width < NARROW_WIDTH {
                assert!(shown.contains("ANN"), "{width}: {shown}");
                assert!(!shown.contains("ANNOUNCEMENT"), "{width}: {shown}");
                assert!(!shown.contains("IN THIS NODE"), "one pane at 60 columns: {shown}");
            } else {
                assert!(shown.contains("ANNOUNCEMENT"), "{width}: {shown}");
            }
        }
    }

    #[test]
    fn the_wide_layout_has_the_tree_and_the_detail() {
        let mut app = ready_app();
        select(&mut app, |row| matches!(row, Row::Entry { field: 0, .. }));
        let screen = draw(&mut app, 104, 40);
        let shown = text(&screen);
        println!("{}", screen.iter().map(|l| l.trim_end()).collect::<Vec<_>>().join("\n"));
        assert!(shown.contains("Peer · announced"), "{shown}");
        assert!(shown.contains("payment_contracts[0] · bitcoin-p2wpkh"), "{shown}");
        assert!(shown.contains("EXPOSED"), "{shown}");
        assert!(shown.contains("[c] copy"), "{shown}");
        assert!(shown.contains("src/gateway/utils.py · _local_payment_contracts"), "{shown}");
        assert!(shown.contains("mu_per_unit"), "{shown}");
        assert!(shown.contains("VALUE") && shown.contains("FORMAL"), "{shown}");
        // The line class is the id of the class descriptor (classes/payment-protocol).
        assert!(shown.contains("class=0e5751c026e5"), "{shown}");
        assert!(shown.contains("BIBLIOGRAPHY OF THE ANNOUNCEMENT"), "{shown}");
        assert!(shown.contains("signed ts 1796551709"), "{shown}");
        assert!(shown.contains("1 address"), "{shown}");
    }

    #[test]
    fn the_narrow_layout_shows_one_pane_and_a_breadcrumb() {
        let mut app = ready_app();
        select(&mut app, |row| matches!(row, Row::Entry { field: 6, .. }));
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.focus, Focus::Detail);
        let shown = text(&draw(&mut app, 60, 30));
        assert!(shown.contains("Peer › promises › stop-notice"), "{shown}");
        assert!(shown.contains("EXPOSED"), "{shown}");
        assert!(!shown.contains("Peer · announced"), "the tree is not drawn: {shown}");
        press(&mut app, KeyCode::Left);
        let shown = text(&draw(&mut app, 60, 30));
        assert!(shown.contains("Peer · announced"), "{shown}");
        assert!(!shown.contains("Peer › promises"), "{shown}");
    }

    #[test]
    fn a_short_terminal_does_not_panic() {
        for height in [10u16, 12, 14, 20] {
            for width in [40u16, 60, 80, 104] {
                let mut app = ready_app();
                let _ = draw(&mut app, width, height);
                press(&mut app, KeyCode::Tab);
                let _ = draw(&mut app, width, height);
            }
        }
    }

    #[test]
    fn the_unused_block_counts_the_files_by_field() {
        let mut app = ready_app();
        let screen = draw(&mut app, 104, 34);
        let shown = text(&screen);
        let line = screen.iter().find(|l| l.contains("○ limits")).unwrap_or_else(|| panic!("{shown}"));
        // limits/ has ten descriptor files and the JSON lists none of them as used.
        let files = std::fs::read_dir(contract().join("descriptors/limits"))
            .unwrap()
            .flatten()
            .filter(|e| e.file_name().to_string_lossy().ends_with(".descriptor"))
            .count();
        assert!(line.contains(&files.to_string()), "{line}");
        // Both used files are in no block of unused files.
        assert!(!shown.contains("○ payment_contracts"), "{shown}");
    }

    // -- states and data -----------------------------------------------------

    #[test]
    fn a_state_follows_the_json_and_the_files() {
        let app = ready_app();
        let model = app.offer.ready_model().unwrap();
        let rows = app.offer.rows(model);
        let entries: Vec<&Row> = rows.iter().filter(|r| matches!(r, Row::Entry { .. })).collect();
        // payment_contracts, resources (the sample has one, with no file) and promises.
        assert_eq!(entries.len(), 3);
        let resources = rows
            .iter()
            .find(|r| matches!(r, Row::Entry { field: 3, .. }))
            .expect("the resources entry");
        let Row::Entry { field, entry } = resources else { unreachable!() };
        assert!(is_unknown(model, &entries_of(model, *field)[*entry]), "no file has the empty formal");
        let screen = text(&draw(&mut { ready_app() }, 104, 34));
        assert!(screen.contains('!'), "{screen}");
    }

    #[test]
    fn the_page_never_shows_a_descriptor_as_used_when_the_json_does_not_list_it() {
        let app = ready_app();
        let model = app.offer.ready_model().unwrap();
        let offer = model.offer.as_ref().unwrap();
        let rows = app.offer.rows(model);
        let mut used_rows = 0;
        for row in &rows {
            if let Row::Entry { field, entry } = row {
                used_rows += 1;
                let id = &entries_of(model, *field)[*entry].id;
                assert!(offer.mentioned.contains(id), "{id} is a used row and the JSON does not name it");
            }
            // A file row is an unused file, never a used one.
            if let Row::File { item, .. } = row {
                assert!(matches!(model.items[*item].state, State::NotUsed | State::NotListed));
            }
        }
        assert_eq!(used_rows, 3);

        // With a JSON that lists nothing, no row is used and the screen has no ●.
        let mut empty: Value = serde_json::from_str(SAMPLE).unwrap();
        for list in empty["announcement"]["fields"].as_object_mut().unwrap().values_mut() {
            *list = serde_json::json!([]);
        }
        empty["unknown"] = serde_json::json!([]);
        let mut app = app_with(Ok(empty.to_string()));
        let model = app.offer.ready_model().unwrap();
        assert!(!app.offer.rows(model).iter().any(|r| matches!(r, Row::Entry { .. })));
        let shown = text(&draw(&mut app, 104, 34));
        assert!(!shown.contains('●'), "{shown}");
        assert!(shown.contains("○"), "{shown}");
    }

    #[test]
    fn a_file_that_the_json_does_not_name_is_not_shown_as_used() {
        // The JSON has no `unused` list: the page cannot say that a file is used.
        let mut value: Value = serde_json::from_str(SAMPLE).unwrap();
        value["unused"] = serde_json::json!([]);
        for list in value["announcement"]["fields"].as_object_mut().unwrap().values_mut() {
            *list = serde_json::json!([]);
        }
        value["announcement"]["bibliography"] = serde_json::json!([]);
        value["services"] = serde_json::json!({});
        value["unknown"] = serde_json::json!([]);
        let mut app = app_with(Ok(value.to_string()));
        let shown = text(&draw(&mut app, 104, 34));
        assert!(!shown.contains('●'), "{shown}");
        assert!(shown.contains("○ limits"), "{shown}");
    }

    #[test]
    fn only_unused_hides_what_the_node_uses() {
        let mut app = ready_app();
        let before = text(&draw(&mut app, 104, 80));
        assert!(before.contains("bitcoin-p2wpkh"));
        press(&mut app, KeyCode::Char('o'));
        assert!(app.offer.only_unused);
        let shown = text(&draw(&mut app, 104, 80));
        assert!(!shown.contains("bitcoin-p2wpkh"), "{shown}");
        assert!(!shown.contains("stop-notice\n"), "{shown}");
        // The ids that the node uses with no file stay: they are an error.
        assert!(shown.contains("resources"), "{shown}");
        assert!(shown.contains("tunnel-open"), "the unused folders are open: {shown}");
        press(&mut app, KeyCode::Char('o'));
        assert!(!app.offer.only_unused);
    }

    // -- keys ----------------------------------------------------------------

    #[test]
    fn the_digits_one_to_three_pick_a_tab_and_the_rest_pick_a_group() {
        let mut app = ready_app();
        press(&mut app, KeyCode::Char('2'));
        assert_eq!(app.offer.tab, Tab::Accepted);
        let shown = text(&draw(&mut app, 104, 30));
        assert!(shown.contains("Accepted"), "{shown}");
        press(&mut app, KeyCode::Char('3'));
        assert_eq!(app.offer.tab, Tab::Contract);
        assert!(text(&draw(&mut app, 104, 30)).contains("Descriptors"));
        press(&mut app, KeyCode::Char('1'));
        assert_eq!(app.offer.tab, Tab::Announcement);
        assert_eq!(app.page(), Page::Offer, "the digits did not change the group");
        press(&mut app, KeyCode::Char('4'));
        assert_ne!(app.page(), Page::Offer, "4 is still a group");
    }

    #[test]
    fn tab_moves_between_the_panes() {
        let mut app = ready_app();
        assert_eq!(app.offer.focus, Focus::Tree);
        press(&mut app, KeyCode::Tab);
        assert_eq!(app.offer.focus, Focus::Detail);
        assert_eq!(app.page(), Page::Offer, "Tab does not leave the page");
        press(&mut app, KeyCode::Tab);
        assert_eq!(app.offer.focus, Focus::Tree);
    }

    #[test]
    fn the_arrows_move_open_and_close() {
        let mut app = ready_app();
        let _ = draw(&mut app, 104, 34);
        // The first row is `payment_contracts`, open, with one entry.
        let model = app.offer.ready_model().unwrap();
        assert!(matches!(app.offer.rows(model)[app.offer.selected], Row::Field { field: 0, open: true, .. }));
        press(&mut app, KeyCode::Down);
        let model = app.offer.ready_model().unwrap();
        assert!(matches!(app.offer.rows(model)[app.offer.selected], Row::Entry { field: 0, .. }));
        press(&mut app, KeyCode::Left);
        let model = app.offer.ready_model().unwrap();
        assert!(
            matches!(app.offer.rows(model)[app.offer.selected], Row::Field { field: 0, .. }),
            "← on an entry goes up to its field"
        );
        press(&mut app, KeyCode::Left);
        let model = app.offer.ready_model().unwrap();
        assert!(matches!(app.offer.rows(model)[app.offer.selected], Row::Field { open: false, .. }));
        assert!(!text(&draw(&mut app, 104, 34)).contains("bitcoin-p2wpkh"));
        press(&mut app, KeyCode::Enter);
        assert!(text(&draw(&mut app, 104, 34)).contains("bitcoin-p2wpkh"));
        // An empty field has no entry: Enter opens it and → only reads its detail.
        press(&mut app, KeyCode::Down);
        press(&mut app, KeyCode::Down);
        press(&mut app, KeyCode::Right);
        assert_eq!(app.offer.focus, Focus::Tree, "→ opened the field");
    }

    #[test]
    fn the_detail_scrolls_and_stops_at_both_ends() {
        let mut app = ready_app();
        select(&mut app, |row| matches!(row, Row::Entry { field: 0, .. }));
        let _ = draw(&mut app, 104, 20);
        press(&mut app, KeyCode::Tab);
        press(&mut app, KeyCode::Up);
        assert_eq!(app.offer.detail_scroll, 0);
        press(&mut app, KeyCode::PageDown);
        assert!(app.offer.detail_scroll > 0);
        press(&mut app, KeyCode::End);
        let end = app.offer.detail_scroll;
        press(&mut app, KeyCode::Down);
        assert_eq!(app.offer.detail_scroll, end);
        press(&mut app, KeyCode::Home);
        assert_eq!(app.offer.detail_scroll, 0);
    }

    #[test]
    fn b_shows_the_bibliography_of_the_announcement() {
        let mut app = ready_app();
        select(&mut app, |row| matches!(row, Row::Entry { field: 0, .. }));
        let shown = text(&draw(&mut app, 104, 60));
        assert!(shown.contains("[b] show"), "{shown}");
        assert!(shown.contains("Signed.Body.bibliography: 7 entries"), "{shown}");
        press(&mut app, KeyCode::Char('b'));
        assert!(app.offer.show_bibliography);
        let shown = text(&draw(&mut app, 104, 60));
        assert!(shown.contains("[b] hide"), "{shown}");
        assert!(shown.contains("→ concepts/core"), "an id of the announcement as its file: {shown}");
        press(&mut app, KeyCode::Char('b'));
        assert!(!app.offer.show_bibliography);
    }

    #[test]
    fn c_copies_the_id_of_the_selected_descriptor() {
        let mut app = ready_app();
        press(&mut app, KeyCode::Char('c'));
        assert!(app.status.contains("Select a descriptor"), "{}", app.status);
        select(&mut app, |row| matches!(row, Row::Entry { field: 0, .. }));
        press(&mut app, KeyCode::Char('c'));
        assert!(app.status.starts_with("Copied "), "{}", app.status);
    }

    #[test]
    fn the_mouse_picks_a_tab_a_row_and_scrolls() {
        let mut app = ready_app();
        let screen = draw(&mut app, 104, 34);
        let row = screen.iter().position(|l| l.contains("bitcoin-p2wpkh")).unwrap() as u16;
        let x = app.offer.tree_area.x + 6;
        click(&mut app, MouseEventKind::Down(MouseButton::Left), x, row);
        let model = app.offer.ready_model().unwrap();
        assert!(matches!(app.offer.rows(model)[app.offer.selected], Row::Entry { field: 0, .. }));
        let (_, area) = app.offer.tab_areas[1];
        click(&mut app, MouseEventKind::Down(MouseButton::Left), area.x + 1, area.y);
        assert_eq!(app.offer.tab, Tab::Accepted);
        click(&mut app, MouseEventKind::ScrollDown, 50, 10);
        let _ = draw(&mut app, 104, 34);
    }

    #[test]
    fn right_click_offers_the_page_actions() {
        let mut app = ready_app();
        let screen = draw(&mut app, 104, 34);
        let row = screen.iter().position(|l| l.contains("bitcoin-p2wpkh")).unwrap() as u16;
        let x = app.offer.tree_area.x + 6;
        click(&mut app, MouseEventKind::Down(MouseButton::Right), x, row);
        assert_eq!(app.input_mode, crate::app::InputMode::ContextMenu);
        let shown = text(&draw(&mut app, 104, 34));
        assert!(shown.contains("Copy the id"), "{shown}");
    }

    #[test]
    fn the_footer_documents_every_key_and_drops_whole_hints_when_narrow() {
        let controls = crate::ui::page_controls(Page::Offer);
        for key in ["\u{2191}/\u{2193} move", "\u{23ce} open", "Tab pane", "1-3 tab", "c copy id", "b bibliography", "o only unused", "r refresh"] {
            assert!(controls.contains(key), "{key:?} missing from: {controls}");
        }
        let fitted = crate::layout_util::fit_hints(controls, "  \u{2022}  ", 40);
        assert!(fitted.ends_with('…'), "{fitted}");
        assert!(fitted.starts_with("\u{2191}/\u{2193} move"), "{fitted}");
        assert!(fitted.width() <= 40);
        let mut app = ready_app();
        let footer = draw(&mut app, 60, 30);
        let last = footer[footer.len() - 2].clone();
        assert!(last.contains("move"), "{last}");
    }

    // -- errors --------------------------------------------------------------

    #[test]
    fn a_missing_contract_folder_says_where_it_looked() {
        let mut loaded = Loaded::default();
        loaded.looked = Err(vec![PathBuf::from("/nowhere/contract"), PathBuf::from("/other/contract")]);
        loaded.model = ContractModel::load(None, Ok(SAMPLE.to_string()));
        let mut app = App::default();
        app.tabs.select_page(Page::Offer);
        app.offer.set_loaded(loaded);
        for width in [60u16, 104] {
            let shown = text(&draw(&mut app, width, 30));
            assert!(shown.contains("cannot show the node"), "{shown}");
            assert!(shown.contains("/nowhere/contract"), "{shown}");
            assert!(shown.contains("/other/contract"), "{shown}");
            assert!(shown.contains(CONTRACT_DIR_ENV), "{shown}");
            assert!(!shown.contains("payment_contracts"), "no tree without the files: {shown}");
        }
        // The keys do not panic on an error screen.
        for code in [KeyCode::Down, KeyCode::Up, KeyCode::Enter, KeyCode::Right, KeyCode::Left, KeyCode::Char('o'), KeyCode::Char('b'), KeyCode::Char('c'), KeyCode::PageDown, KeyCode::End] {
            press(&mut app, code);
        }
    }

    #[test]
    fn a_failed_command_shows_the_cause() {
        let mut app = app_with(Err("`nodo offer --json` failed: no such table".to_string()));
        for width in [60u16, 104] {
            let shown = text(&draw(&mut app, width, 30));
            assert!(shown.contains("cannot show the node"), "{shown}");
            assert!(shown.contains("no such table"), "{shown}");
            assert!(shown.contains("nodo offer --json"), "{shown}");
        }
    }

    #[test]
    fn a_json_that_is_not_json_shows_the_cause() {
        let mut app = app_with(Ok("this is not json".to_string()));
        let shown = text(&draw(&mut app, 104, 30));
        assert!(shown.contains("not JSON"), "{shown}");
        let mut app = app_with(Ok(SAMPLE.replace("\"schema\": 1", "\"schema\": 2")));
        let shown = text(&draw(&mut app, 104, 30));
        assert!(shown.contains("schema 2"), "{shown}");
    }

    #[test]
    fn the_page_waits_without_a_result() {
        let mut app = App::default();
        app.tabs.select_page(Page::Offer);
        assert!(text(&draw(&mut app, 104, 30)).contains("Opening the page"));
        app.offer.status = Status::Loading;
        assert!(text(&draw(&mut app, 104, 30)).contains("Reading the contract"));
        for code in [KeyCode::Down, KeyCode::Enter, KeyCode::Char('o'), KeyCode::Char('2')] {
            // `sync_offer` starts the task, so a runtime must exist.
            let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
            rt.block_on(async {
                handle_key_events(KeyEvent::new(code, KeyModifiers::NONE), &mut app).await.unwrap()
            });
        }
    }

    #[tokio::test]
    async fn opening_the_page_and_r_start_one_task_in_the_background() {
        // The task finds `contract/` through this variable: the small copy, not the
        // repository, which has 150 MB of documents.
        std::env::set_var(CONTRACT_DIR_ENV, contract());
        let mut app = App::default();
        app.tabs.select_page(Page::Offer);
        assert_eq!(app.offer.status, Status::NotLoaded);
        app.sync_offer();
        assert_eq!(app.offer.status, Status::Loading);
        assert!(app.offer.task.is_some());
        // Drawing does not read anything and does not wait.
        assert!(text(&draw(&mut app, 104, 30)).contains("Reading the contract"));
        for _ in 0..600 {
            app.poll_offer_task().await;
            if app.offer.status == Status::Ready {
                break;
            }
            tokio::time::sleep(Duration::from_millis(50)).await;
        }
        assert_eq!(app.offer.status, Status::Ready, "the task returned");
        assert!(app.offer.task.is_none());
        // `r` starts it again, once.
        handle_key_events(KeyEvent::new(KeyCode::Char('r'), KeyModifiers::NONE), &mut app).await.unwrap();
        assert_eq!(app.offer.status, Status::Loading);
        assert!(app.offer.task.is_some());
        handle_key_events(KeyEvent::new(KeyCode::Char('r'), KeyModifiers::NONE), &mut app).await.unwrap();
        assert!(app.status.contains("Already"), "{}", app.status);
        if let Some(task) = app.offer.task.take() {
            task.abort();
        }
    }

    #[test]
    fn the_page_does_not_change_any_file() {
        // The state has no path to write to: it holds the result of a read. This test
        // pins the loader: it returns the model and touches nothing else.
        let before = std::fs::metadata(contract().join("descriptors/INDEX.md")).unwrap().modified().unwrap();
        let _ = load_small(Ok(SAMPLE.to_string()));
        let after = std::fs::metadata(contract().join("descriptors/INDEX.md")).unwrap().modified().unwrap();
        assert_eq!(before, after);
    }

    #[test]
    fn every_field_folder_is_a_folder_of_the_contract() {
        for (name, folders) in FIELDS {
            for folder in folders {
                assert!(
                    contract().join("descriptors").join(folder).is_dir(),
                    "{name}: {folder} is not a folder of contract/descriptors"
                );
            }
        }
    }

    #[test]
    fn wrap_text_never_makes_a_line_wider_than_the_width() {
        for width in [1usize, 5, 20] {
            for line in wrap_text("a very long_word_without_spaces_inside and 東京 text\nnext", width) {
                assert!(line.width() <= width.max(2), "{line:?} at {width}");
            }
        }
    }
}
