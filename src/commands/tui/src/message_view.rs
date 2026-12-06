//! The message view of the SERVICES page (issue #701).
//!
//! `m` on SERVICES opens a full-screen view of one service. `Esc` goes back to the list.
//! The view runs `nodo inspect <service> --message --json` in the background and shows
//! what the JSON says (`service_message.rs`). It has three tabs:
//!
//! * MESSAGE: the whole `Service` message as a tree that follows `celaut.proto`, and a
//!   detail pane. This file draws it.
//! * BIBLIOGRAPHY: the entries of `Service.bibliography` (`message_view/bibliography.rs`).
//! * VERDICT: the answer of this node and each check of it (`message_view/verdict.rs`).
//!
//! The view keeps the JSON of each service that the operator opened, for the session. A
//! second `m` on the same service shows the kept data. `r` reads the command again. The
//! SERVICES list shows the verdict of the kept data, and `—` for a service that the
//! operator did not open.
//!
//! No frame reads a file or runs a command. [`App::open_service_message`] starts one
//! background task. The task runs the command and reads `contract/` (once for the
//! session). A frame only draws what the task returned. The view shows a descriptor as
//! used only if the JSON says `used`.

use crate::app::{format_bytes_compact, App, Page};
use crate::contract_model::{discover_contract_dir, Descriptors, ProtoDoc, CONTRACT_DIR_ENV};
use crate::docs::truncate;
use crate::offer::{muted_line, pair_lines, paragraph_lines, plain_line, render_pane, rule, wrap_text};
use crate::service_message::{
    ancestors, bare, blob_size, is_blob, parse, rows, scalar_text, search, Format, Kind, NodeState, Place, Row,
    ServiceMessage,
};
use crate::ui::{accent, good, muted, section_block, selected_style, text_colour, warn};
use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};
use ratatui::layout::Position;
use ratatui::prelude::*;
use ratatui::widgets::{Paragraph, Wrap};
use serde_json::Value;
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Duration;
use tokio::task::JoinHandle;
use unicode_width::UnicodeWidthStr;

mod bibliography;
mod verdict;

/// The longest time that the command can run.
const COMMAND_TIMEOUT: Duration = Duration::from_secs(60);

/// Below this width the view shows one pane at a time.
const NARROW_WIDTH: u16 = 80;

/// The detail pane shows at most this many lines of a formal.
const FORMAL_LINES: usize = 24;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Tab {
    #[default]
    Message,
    Bibliography,
    Verdict,
}

impl Tab {
    pub const ALL: [Tab; 3] = [Tab::Message, Tab::Bibliography, Tab::Verdict];

    fn title(self) -> &'static str {
        match self {
            Tab::Message => "MESSAGE",
            Tab::Bibliography => "BIBLIOGRAPHY",
            Tab::Verdict => "VERDICT",
        }
    }

    fn short_title(self) -> &'static str {
        match self {
            Tab::Message => "MSG",
            Tab::Bibliography => "BIB",
            Tab::Verdict => "VERDICT",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Focus {
    #[default]
    Tree,
    Detail,
}

/// The service that the view shows: what the SERVICES list knows about it.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ServiceRef {
    pub id: String,
    pub tag: String,
    pub size_bytes: u64,
}

/// The files of `contract/` and the proto. They are read once for the session.
#[derive(Debug)]
pub struct Contract {
    /// The folder `contract/`, or every place that was looked in.
    pub looked: Result<PathBuf, Vec<PathBuf>>,
    pub descriptors: Descriptors,
    pub proto: ProtoDoc,
    /// Why a part is missing. Each is one line.
    pub problems: Vec<String>,
}

impl Default for Contract {
    fn default() -> Self {
        Contract {
            looked: Err(Vec::new()),
            descriptors: Descriptors::default(),
            proto: ProtoDoc::default(),
            problems: Vec::new(),
        }
    }
}

/// Reads `contract/` and the proto. It reads files, so a frame must not call it.
pub fn load_contract(root: &Path) -> Contract {
    let mut problems = Vec::new();
    let looked = discover_contract_dir(root);
    let descriptors = match &looked {
        Ok(dir) => {
            let descriptors = Descriptors::load(&dir.join("descriptors"));
            for (rel, reason) in descriptors.errors.iter().take(3) {
                problems.push(format!("{rel}: {reason}"));
            }
            descriptors
        }
        Err(_) => {
            problems.push(format!("contract/ not found: set {CONTRACT_DIR_ENV} to the folder of the contract"));
            Descriptors::default()
        }
    };
    let proto = match ProtoDoc::embedded() {
        Ok(doc) => doc,
        Err(error) => {
            problems.push(error);
            ProtoDoc::default()
        }
    };
    Contract { looked, descriptors, proto, problems }
}

/// What the background task returns.
#[derive(Debug, Clone)]
pub struct Loaded {
    pub service_id: String,
    /// The JSON of the command, or the cause of its failure.
    pub message: Result<ServiceMessage, String>,
    pub contract: Arc<Contract>,
}

/// The search of the tree: the line that the operator types, and the last matches.
#[derive(Debug, Default)]
pub struct SearchState {
    /// `Some` while the operator types the query.
    pub typing: Option<String>,
    pub query: String,
    /// The paths of the matches, in the order of the tree.
    pub hits: Vec<String>,
    pub current: usize,
}

/// Everything the view remembers.
#[derive(Debug, Default)]
pub struct MessageState {
    pub open: bool,
    pub service: ServiceRef,
    pub task: Option<JoinHandle<Loaded>>,
    pub loaded: Option<Loaded>,
    /// The files of `contract/`, kept for the session.
    pub contract: Option<Arc<Contract>>,
    pub tab: Tab,
    pub focus: Focus,
    /// The path of the selected node.
    pub selected: String,
    pub tree_offset: usize,
    /// Nodes that the operator opened (`true`) or closed (`false`) against the default.
    pub open_nodes: HashMap<String, bool>,
    pub detail_scroll: usize,
    pub search: SearchState,
    /// The tab BIBLIOGRAPHY: the selection, the open entries and the two filters.
    pub bib: bibliography::BibView,
    /// The tab VERDICT: the selected check.
    pub verdict: verdict::VerdictView,
    /// The data of each service that the operator opened, by service id. Only a command
    /// that succeeded is kept. The SERVICES list reads its verdict column from here.
    pub kept: HashMap<String, Loaded>,
    /// The view was drawn with one pane at a time.
    pub narrow: bool,
    /// Where the tabs, the tree rows and the detail text were drawn last frame.
    pub tab_areas: Vec<(Tab, Rect)>,
    pub tree_area: Rect,
    pub detail_area: Rect,
    detail_lines: usize,
}

impl MessageState {
    /// The model and the tree rows, if the command succeeded.
    fn with_tree<R>(&self, f: impl FnOnce(&ServiceMessage, &[Row]) -> R) -> Option<R> {
        let loaded = self.loaded.as_ref()?;
        let message = loaded.message.as_ref().ok()?;
        let rows = rows(message, &loaded.contract.proto, &self.open_nodes, false);
        Some(f(message, &rows))
    }

    /// True if the command succeeded and the tree can be drawn.
    pub fn is_ready(&self) -> bool {
        self.loaded.as_ref().map_or(false, |loaded| loaded.message.is_ok())
    }

    fn reset_view(&mut self) {
        self.tab = Tab::Message;
        self.focus = Focus::Tree;
        self.selected = String::new();
        self.tree_offset = 0;
        self.open_nodes.clear();
        self.detail_scroll = 0;
        self.search = SearchState::default();
        self.bib = bibliography::BibView::default();
        self.verdict = verdict::VerdictView::default();
    }

    /// What the kept data says of the service `id`: `Some(true)` if this node runs it,
    /// `Some(false)` if not, `None` if the verdict was not computed.
    pub fn verdict_of(&self, id: &str) -> Option<bool> {
        let message = self.kept.get(id)?.message.as_ref().ok()?;
        message.verdict.as_ref().map(|verdict| verdict.runs)
    }

    /// The mark of the list: `✓`, `✗` or `—`.
    pub fn verdict_symbol(&self, id: &str) -> (char, Color) {
        match self.verdict_of(id) {
            Some(true) => ('\u{2713}', good()),
            Some(false) => ('\u{2717}', warn()),
            None => ('\u{2014}', muted()),
        }
    }

    fn selected_index(rows: &[Row], path: &str) -> usize {
        rows.iter().position(|row| row.path == path).unwrap_or(0)
    }

    fn select(&mut self, path: String) {
        if self.selected != path {
            self.selected = path;
            self.detail_scroll = 0;
        }
    }

    fn move_selection(&mut self, delta: isize) {
        let target = self.with_tree(|_, rows| {
            let at = Self::selected_index(rows, &self.selected) as isize;
            let to = at.saturating_add(delta).clamp(0, rows.len() as isize - 1).max(0) as usize;
            rows.get(to).map(|row| row.path.clone())
        });
        if let Some(Some(path)) = target {
            self.select(path);
        }
    }

    fn toggle(&mut self, path: &str, open: bool) {
        self.open_nodes.insert(path.to_string(), open);
    }

    /// The selected row: its path, whether it has children and whether they show, and its
    /// parent.
    fn selected_facts(&self) -> Option<(String, Option<bool>, String)> {
        self.with_tree(|_, rows| {
            let row = rows.get(Self::selected_index(rows, &self.selected))?;
            Some((row.path.clone(), row.open, row.parent.clone()))
        })
        .flatten()
    }

    /// Open the node under the selection. False if it has nothing to open.
    fn set_open(&mut self, open: bool) -> bool {
        match self.selected_facts() {
            Some((path, Some(now), _)) if now != open => {
                self.toggle(&path, open);
                true
            }
            _ => false,
        }
    }

    fn toggle_selected(&mut self) -> bool {
        match self.selected_facts() {
            Some((path, Some(now), _)) => {
                self.toggle(&path, !now);
                true
            }
            _ => false,
        }
    }

    fn select_parent(&mut self) {
        if let Some((path, _, parent)) = self.selected_facts() {
            if !path.is_empty() {
                self.select(parent);
            }
        }
    }

    fn max_scroll(&self) -> usize {
        self.detail_lines.saturating_sub(self.detail_area.height as usize)
    }

    fn scroll_by(&mut self, delta: isize) {
        let next = (self.detail_scroll as isize).saturating_add(delta).max(0) as usize;
        self.detail_scroll = next.min(self.max_scroll());
    }

    /// Select the row at `position` of the tree. False if no row is there.
    fn point_at(&mut self, position: Position) -> bool {
        if self.tab == Tab::Bibliography {
            return self.bib_point_at(position);
        }
        if self.tab == Tab::Verdict {
            return self.verdict_point_at(position);
        }
        if self.tab != Tab::Message || !self.tree_area.contains(position) {
            return false;
        }
        let at = self.tree_offset + (position.y - self.tree_area.y) as usize;
        let path = self.with_tree(|_, rows| rows.get(at).map(|row| row.path.clone())).flatten();
        match path {
            Some(path) => {
                self.select(path);
                self.focus = Focus::Tree;
                true
            }
            None => false,
        }
    }

    /// The full id of the selected descriptor or policy, if the JSON gives one.
    fn selected_id(&self) -> Option<String> {
        self.with_tree(|message, rows| {
            let row = rows.get(Self::selected_index(rows, &self.selected))?;
            let place = row.place.or_else(|| message.place(&row.path))?;
            (!place.id.is_empty()).then(|| place.id.clone())
        })
        .flatten()
    }

    /// Select the node `path`, and open the nodes above it.
    fn jump_to(&mut self, path: &str, above: &[String]) {
        for node in above {
            self.open_nodes.insert(node.clone(), true);
        }
        self.select(path.to_string());
        self.focus = Focus::Tree;
    }

    /// The paths of the matches of `query`, in the order of the message, with every node open.
    fn find(&self, query: &str) -> Vec<String> {
        let Some(loaded) = self.loaded.as_ref() else { return Vec::new() };
        let Ok(message) = loaded.message.as_ref() else { return Vec::new() };
        let all = rows(message, &loaded.contract.proto, &self.open_nodes, true);
        search(&all, query)
    }

    fn above(&self, path: &str) -> Vec<String> {
        let Some(loaded) = self.loaded.as_ref() else { return Vec::new() };
        let Ok(message) = loaded.message.as_ref() else { return Vec::new() };
        let all = rows(message, &loaded.contract.proto, &self.open_nodes, true);
        ancestors(&all, path)
    }

    fn go_to_match(&mut self, at: usize) {
        let Some(path) = self.search.hits.get(at).cloned() else { return };
        self.search.current = at;
        let above = self.above(&path);
        self.jump_to(&path, &above);
    }
}

// ---------------------------------------------------------------------------
// The command
// ---------------------------------------------------------------------------

/// The cause of a failed command: the `error` of its JSON, else the last line of its
/// error output.
pub fn command_error(stdout: &str, stderr: &str) -> String {
    let from_json = stdout
        .lines()
        .rev()
        .filter_map(|line| serde_json::from_str::<Value>(line.trim()).ok())
        .find_map(|value| value.get("error").and_then(Value::as_str).map(str::to_string));
    let last = |text: &str| text.lines().rev().find(|line| !line.trim().is_empty()).map(|l| l.trim().to_string());
    from_json.or_else(|| last(stderr)).or_else(|| last(stdout)).unwrap_or_else(|| "no message".to_string())
}

async fn run_command(id: &str) -> Result<String, String> {
    let output = tokio::process::Command::new("nodo")
        .args(["inspect", id, "--message", "--json"])
        .kill_on_drop(true)
        .output()
        .await
        .map_err(|e| format!("cannot run `nodo inspect --message --json`: {e}"))?;
    let stdout = String::from_utf8_lossy(&output.stdout).into_owned();
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!("`nodo inspect --message --json` failed: {}", command_error(&stdout, &stderr)));
    }
    Ok(stdout)
}

// ---------------------------------------------------------------------------
// The actions of the view
// ---------------------------------------------------------------------------

impl App {
    /// True while the full-screen view is on the screen.
    pub fn service_message_open(&self) -> bool {
        self.service_message.open && self.page() == Page::Services
    }

    /// `m` on SERVICES: open the view for the selected service. If the operator opened
    /// this service before, the view shows the kept data. Else the command runs in the
    /// background.
    pub fn open_service_message(&mut self) {
        self.start_service_message();
    }

    /// `r` in the view: run the command again for the service of the view.
    pub fn refresh_service_message(&mut self) {
        if !self.service_message.open || self.service_message.service.id.is_empty() {
            return;
        }
        let service = self.service_message.service.clone();
        self.service_message.kept.remove(&service.id);
        self.begin_message(service);
    }

    fn start_service_message(&mut self) {
        if self.page() != Page::Services {
            return;
        }
        let Some(service) = self.services.selected() else {
            self.status = "Select a service first".to_string();
            return;
        };
        let service = ServiceRef { id: service.id.clone(), tag: service.tag.clone(), size_bytes: service.size_bytes };
        if let Some(kept) = self.service_message.kept.get(&service.id).cloned() {
            if let Some(task) = self.service_message.task.take() {
                task.abort();
            }
            let state = &mut self.service_message;
            state.reset_view();
            state.open = true;
            state.service = service.clone();
            state.loaded = Some(kept);
            self.status = format!("Message of {} (kept, r reads it again)", short_service_id(&service.id));
            return;
        }
        self.begin_message(service);
    }

    /// Open the view for `service` and start the command.
    fn begin_message(&mut self, service: ServiceRef) {
        if let Some(task) = self.service_message.task.take() {
            task.abort();
        }
        self.status = format!("Running nodo inspect {} --message --json", short_service_id(&service.id));
        let state = &mut self.service_message;
        state.reset_view();
        state.loaded = None;
        state.open = true;
        let id = service.id.clone();
        state.service = service;
        let root = self.paths.root.clone();
        let cached = state.contract.clone();
        state.task = Some(tokio::spawn(async move {
            let command = async {
                match tokio::time::timeout(COMMAND_TIMEOUT, run_command(&id)).await {
                    Ok(output) => output,
                    Err(_) => Err(format!(
                        "`nodo inspect --message --json` did not finish in {} seconds",
                        COMMAND_TIMEOUT.as_secs()
                    )),
                }
            };
            let files = async {
                match cached {
                    Some(contract) => contract,
                    None => Arc::new(tokio::task::spawn_blocking(move || load_contract(&root)).await.unwrap_or_else(
                        |error| Contract {
                            problems: vec![format!("reading the contract failed: {error}")],
                            ..Contract::default()
                        },
                    )),
                }
            };
            let (output, contract) = tokio::join!(command, files);
            Loaded { service_id: id.clone(), message: output.and_then(|text| parse(&text)), contract }
        }));
    }

    /// Esc: back to the list.
    pub fn close_service_message(&mut self) {
        if let Some(task) = self.service_message.task.take() {
            task.abort();
        }
        self.service_message.open = false;
        self.service_message.loaded = None;
        self.status.clear();
    }

    /// Take the result of the task if it finished. Called on every tick.
    pub async fn poll_message_task(&mut self) {
        if !self.service_message.task.as_ref().map_or(false, |task| task.is_finished()) {
            return;
        }
        let Some(task) = self.service_message.task.take() else { return };
        let Ok(loaded) = task.await else {
            // The task was aborted: the view was closed or opened again.
            return;
        };
        self.status = match &loaded.message {
            Ok(message) => format!("Message of {}: {} descriptors", short_service_id(&loaded.service_id), message.places.len()),
            Err(_) => "nodo inspect --message --json failed".to_string(),
        };
        self.service_message.contract = Some(loaded.contract.clone());
        if loaded.message.is_ok() {
            self.service_message.kept.insert(loaded.service_id.clone(), loaded.clone());
        }
        self.service_message.loaded = Some(loaded);
        self.service_message.selected = String::new();
        self.service_message.tree_offset = 0;
    }

    /// A key while the view is open. True if the view used it. `q` and Ctrl+C are not
    /// used, so they still quit.
    pub fn message_key(&mut self, key: KeyEvent) -> bool {
        if self.service_message.search.typing.is_some() {
            // Ctrl+C is not text. The global handler quits.
            if key.modifiers.contains(KeyModifiers::CONTROL) && key.code == KeyCode::Char('c') {
                return false;
            }
            let query = self.service_message.search.typing.as_mut().expect("typing is set");
            match key.code {
                KeyCode::Esc => self.service_message.search.typing = None,
                KeyCode::Enter => self.message_run_search(),
                KeyCode::Backspace => {
                    query.pop();
                }
                KeyCode::Char(character) if !key.modifiers.contains(KeyModifiers::CONTROL) => query.push(character),
                _ => {}
            }
            return true;
        }
        if key.modifiers.contains(KeyModifiers::CONTROL) {
            return false;
        }
        match key.code {
            KeyCode::Esc => self.close_service_message(),
            KeyCode::Char('q') => return false,
            KeyCode::Up => self.message_move(-1),
            KeyCode::Down => self.message_move(1),
            KeyCode::PageUp => self.message_page(-1),
            KeyCode::PageDown => self.message_page(1),
            KeyCode::Home => self.message_jump(false),
            KeyCode::End => self.message_jump(true),
            KeyCode::Right => self.message_right(),
            KeyCode::Enter => self.message_enter(),
            KeyCode::Left | KeyCode::Backspace => self.message_left(),
            KeyCode::Tab => self.message_next_pane(),
            KeyCode::Char('1') => self.message_select_tab(Tab::Message),
            KeyCode::Char('2' | 'b') => self.message_select_tab(Tab::Bibliography),
            KeyCode::Char('3' | 'v') => self.message_select_tab(Tab::Verdict),
            KeyCode::Char('/') => self.message_open_search(),
            KeyCode::Char('n') => self.message_step_match(1),
            KeyCode::Char('N') => self.message_step_match(-1),
            KeyCode::Char('c') => self.message_copy_id(),
            KeyCode::Char('r') => self.refresh_service_message(),
            KeyCode::Char('u') => self.bib_users(),
            KeyCode::Char('x') => self.bib_expand(),
            KeyCode::Char('d') => self.bib_documents(),
            KeyCode::Char('o') => self.bib_only_loose(),
            _ => {}
        }
        true
    }

    /// True in the tab BIBLIOGRAPHY when the command succeeded.
    fn bib_active(&self) -> bool {
        self.service_message.tab == Tab::Bibliography && self.service_message.is_ready()
    }

    /// True in the tab VERDICT when the command succeeded.
    fn verdict_active(&self) -> bool {
        self.service_message.tab == Tab::Verdict && self.service_message.is_ready()
    }

    fn tree_active(&self) -> bool {
        self.service_message.tab == Tab::Message && self.service_message.is_ready()
    }

    pub fn message_select_tab(&mut self, tab: Tab) {
        let state = &mut self.service_message;
        if state.tab != tab {
            state.tab = tab;
            state.detail_scroll = 0;
        }
        state.focus = Focus::Tree;
    }

    pub fn message_move(&mut self, delta: isize) {
        if self.bib_active() {
            return self.bib_move(delta);
        }
        if self.verdict_active() {
            return self.verdict_move(delta);
        }
        if !self.tree_active() {
            return;
        }
        match self.service_message.focus {
            Focus::Tree => self.service_message.move_selection(delta),
            Focus::Detail => self.service_message.scroll_by(delta),
        }
    }

    pub fn message_page(&mut self, direction: isize) {
        if self.bib_active() {
            return self.bib_page(direction);
        }
        if self.verdict_active() {
            return self.verdict_page(direction);
        }
        if !self.tree_active() {
            return;
        }
        let state = &mut self.service_message;
        match state.focus {
            Focus::Tree => {
                let height = state.tree_area.height.max(2) as isize - 1;
                state.move_selection(direction * height)
            }
            Focus::Detail => {
                let height = state.detail_area.height.max(2) as isize - 1;
                state.scroll_by(direction * height)
            }
        }
    }

    pub fn message_jump(&mut self, to_end: bool) {
        if self.bib_active() {
            return self.bib_jump(to_end);
        }
        if self.verdict_active() {
            return self.verdict_jump(to_end);
        }
        if !self.tree_active() {
            return;
        }
        let state = &mut self.service_message;
        match state.focus {
            Focus::Tree => state.move_selection(if to_end { isize::MAX / 2 } else { isize::MIN / 2 }),
            Focus::Detail => state.detail_scroll = if to_end { state.max_scroll() } else { 0 },
        }
    }

    /// →: open a node. On a node that has nothing to open, read its detail.
    pub fn message_right(&mut self) {
        if self.bib_active() {
            return self.bib_enter();
        }
        if self.verdict_active() {
            return self.verdict_enter();
        }
        if !self.tree_active() {
            return;
        }
        let state = &mut self.service_message;
        if state.focus == Focus::Tree && !state.set_open(true) {
            state.focus = Focus::Detail;
            state.detail_scroll = 0;
        }
    }

    /// Enter: open or close a node, or read the detail of a node with no children.
    pub fn message_enter(&mut self) {
        if self.bib_active() {
            return self.bib_enter();
        }
        if self.verdict_active() {
            return self.verdict_enter();
        }
        if !self.tree_active() {
            return;
        }
        let state = &mut self.service_message;
        if state.focus == Focus::Tree && !state.toggle_selected() {
            state.focus = Focus::Detail;
            state.detail_scroll = 0;
        }
    }

    /// ← and Backspace: back from the detail, or close a node, or go up to its parent.
    pub fn message_left(&mut self) {
        if self.bib_active() {
            return self.bib_left();
        }
        if self.verdict_active() {
            return;
        }
        if !self.tree_active() {
            return;
        }
        let state = &mut self.service_message;
        if state.focus == Focus::Detail {
            state.focus = Focus::Tree;
        } else if !state.set_open(false) {
            state.select_parent();
        }
    }

    /// Tab: the other pane in the tab MESSAGE, the next tab in the others.
    pub fn message_next_pane(&mut self) {
        let state = &mut self.service_message;
        if state.tab == Tab::Message {
            if state.is_ready() {
                state.focus = if state.focus == Focus::Tree { Focus::Detail } else { Focus::Tree };
            }
            return;
        }
        let at = Tab::ALL.iter().position(|tab| *tab == state.tab).unwrap_or(0);
        self.message_select_tab(Tab::ALL[(at + 1) % Tab::ALL.len()]);
    }

    pub fn message_open_search(&mut self) {
        if self.tree_active() {
            self.service_message.search.typing = Some(String::new());
        }
    }

    fn message_run_search(&mut self) {
        let state = &mut self.service_message;
        let query = state.search.typing.take().unwrap_or_default();
        let hits = state.find(&query);
        state.search.query = query.clone();
        state.search.hits = hits;
        state.search.current = 0;
        if query.trim().is_empty() {
            return;
        }
        if state.search.hits.is_empty() {
            self.status = format!("No match for \"{}\"", query.trim());
        } else {
            let count = state.search.hits.len();
            state.go_to_match(0);
            self.status = format!("Match 1 of {count} for \"{}\"", query.trim());
        }
    }

    /// `n` and `N`: the next and the previous match of the last search.
    pub fn message_step_match(&mut self, delta: isize) {
        if !self.tree_active() {
            return;
        }
        let state = &mut self.service_message;
        let count = state.search.hits.len();
        if count == 0 {
            self.status = if state.search.query.is_empty() {
                "Press / to search the message".to_string()
            } else {
                format!("No match for \"{}\"", state.search.query.trim())
            };
            return;
        }
        let at = (state.search.current as isize + delta).rem_euclid(count as isize) as usize;
        state.go_to_match(at);
        self.status = format!("Match {} of {count} for \"{}\"", at + 1, state.search.query.trim());
    }

    /// `c`: copy the full id of the selected descriptor or policy.
    pub fn message_copy_id(&mut self) {
        if self.bib_active() {
            return self.bib_copy_id();
        }
        if self.verdict_active() {
            return self.verdict_copy_id();
        }
        if !self.tree_active() {
            return;
        }
        match self.service_message.selected_id() {
            Some(id) => self.copy_to_clipboard(&id),
            None => self.status = "Select a descriptor or a policy to copy its id".to_string(),
        }
    }

    /// A left click: a tab, a row of the tree, or the detail pane. A click on the rows of
    /// tabs of the console goes to the console and closes the view.
    pub fn click_message(&mut self, column: u16, row: u16) {
        let position = Position::new(column, row);
        if self.tabs_area.contains(position) || self.page_tabs_area.contains(position) {
            self.close_service_message();
            self.click_at(column, row);
            return;
        }
        let tab = self.service_message.tab_areas.iter().find(|(_, area)| area.contains(position)).map(|(t, _)| *t);
        if let Some(tab) = tab {
            self.message_select_tab(tab);
            return;
        }
        let state = &mut self.service_message;
        if state.point_at(position) {
            if state.tab == Tab::Message {
                state.toggle_selected();
            }
        } else if state.detail_area.contains(position) {
            state.focus = Focus::Detail;
        }
    }

    /// Select the row under the pointer, for the right-click menu.
    pub fn point_message_at(&mut self, position: Position) -> bool {
        self.service_message.point_at(position)
    }

    /// The wheel acts on the pane under the pointer.
    pub fn scroll_message_at(&mut self, column: u16, row: u16, direction: isize) {
        if self.bib_active() {
            return self.bib_scroll_at(column, row, direction);
        }
        if self.verdict_active() {
            return self.verdict_move(direction);
        }
        if !self.tree_active() {
            return;
        }
        let position = Position::new(column, row);
        let state = &mut self.service_message;
        if state.detail_area.contains(position) {
            state.scroll_by(direction * 3);
        } else if state.tree_area.contains(position) {
            state.move_selection(direction);
        } else if state.focus == Focus::Detail {
            state.scroll_by(direction * 3);
        } else {
            state.move_selection(direction);
        }
    }
}

/// `3f9a1c…e07b`
pub fn short_service_id(id: &str) -> String {
    let chars: Vec<char> = id.chars().collect();
    if chars.len() <= 14 {
        return id.to_string();
    }
    format!("{}…{}", chars[..6].iter().collect::<String>(), chars[chars.len() - 4..].iter().collect::<String>())
}

/// The hints of the footer while the view is open. The most used keys come first: a
/// narrow terminal drops hints from the end.
pub fn controls(state: &MessageState) -> String {
    let sep = "  \u{2022}  ";
    let parts: &[&str] = if state.tab == Tab::Bibliography && state.focus == Focus::Detail {
        &["\u{2190}/\u{232b} list", "\u{2191}/\u{2193} scroll", "u used by", "c copy id", "Esc back", "q quit"]
    } else if state.tab == Tab::Bibliography {
        &[
            "\u{2191}/\u{2193} move",
            "\u{23ce} open",
            "u used by",
            "x expand",
            "d documents",
            "o only \u{25cb} and !",
            "c copy id",
            "r read again",
            "v verdict",
            "Tab tab",
            "1-3 tab",
            "Esc back",
            "q quit",
        ]
    } else if state.tab == Tab::Verdict {
        &["\u{2191}/\u{2193} move", "\u{23ce} go to the field", "c copy id", "r read again", "Tab tab", "1-3 tab", "Esc back", "q quit"]
    } else if state.tab != Tab::Message {
        &["Tab tab", "1-3 tab", "Esc back", "q quit"]
    } else if state.narrow && state.focus == Focus::Detail {
        &["\u{2190}/\u{232b} tree", "b biblio", "v verdict", "Esc back", "q quit"]
    } else if let Some(_) = state.search.typing {
        &["type to search", "\u{23ce} search", "Esc cancel"]
    } else {
        &[
            "\u{2191}/\u{2193} move",
            "\u{2192}/\u{23ce} open",
            "\u{2190} close",
            "Esc back",
            "Tab pane",
            "/ search",
            "n/N match",
            "c copy id",
            "r read again",
            "b bibliography",
            "v verdict",
            "1-3 tab",
            "q quit",
        ]
    };
    parts.join(sep)
}

// ---------------------------------------------------------------------------
// Drawing
// ---------------------------------------------------------------------------

fn mark_of(state: &NodeState) -> (char, Color) {
    match state {
        NodeState::Used => ('\u{25cf}', good()),
        NodeState::Unused => ('\u{25cb}', muted()),
        NodeState::Unknown => ('!', warn()),
        NodeState::Other(_) => ('?', warn()),
    }
}

fn verdict_mark(message: &ServiceMessage) -> (char, Color) {
    match &message.verdict {
        None => ('\u{2014}', muted()),
        Some(verdict) if verdict.runs => ('\u{2713}', good()),
        Some(_) => ('\u{2717}', warn()),
    }
}

pub fn draw(frame: &mut Frame, app: &mut App, area: Rect) {
    let state = &mut app.service_message;
    state.tab_areas.clear();
    state.tree_area = Rect::ZERO;
    state.detail_area = Rect::ZERO;
    if area.height < 4 {
        return;
    }
    let loaded = state.loaded.take();
    let ready = loaded.as_ref().and_then(|loaded| loaded.message.as_ref().ok());
    let banner = ready
        .filter(|message| message.format == Format::Old && area.height >= 9)
        .map(|message| old_format_banner(message));
    let rows = Layout::vertical([
        Constraint::Length(1),
        Constraint::Length(1),
        Constraint::Length(u16::from(banner.is_some())),
        Constraint::Min(0),
    ])
    .split(area);
    state.narrow = area.width < NARROW_WIDTH;
    draw_header(frame, state, ready, rows[0]);
    draw_tabs(frame, state, ready, rows[1]);
    if let Some(text) = banner {
        frame.render_widget(
            Paragraph::new(Span::styled(truncate(&text, area.width as usize), Style::default().fg(warn()).bold())),
            rows[2],
        );
    }
    let body = rows[3];
    match &loaded {
        None => draw_waiting(frame, state, body),
        Some(loaded) => match &loaded.message {
            Err(cause) => draw_problem(frame, loaded, cause, body),
            Ok(message) => match state.tab {
                Tab::Message => draw_message(frame, state, message, &loaded.contract, body),
                Tab::Bibliography => bibliography::draw(frame, state, message, &loaded.contract, body),
                Tab::Verdict => verdict::draw(frame, state, message, &loaded.contract, body),
            },
        },
    }
    state.loaded = loaded;
}

fn old_format_banner(message: &ServiceMessage) -> String {
    let reason = message.old_format.as_ref().map(|old| old.reason.as_str()).unwrap_or("");
    let places = message.old_format.as_ref().map_or(0, |old| old.paths.len());
    format!("OLD FORMAT: {reason} ({places} place{}). Below is what the command could read.", if places == 1 { "" } else { "s" })
}

fn draw_header(frame: &mut Frame, state: &MessageState, message: Option<&ServiceMessage>, area: Rect) {
    let width = area.width as usize;
    if let Some(query) = &state.search.typing {
        let text = format!(" / {query}\u{258f}   (\u{23ce} search, Esc cancel)");
        frame.render_widget(
            Paragraph::new(Span::styled(truncate(&text, width), Style::default().fg(accent()).bold())),
            area,
        );
        return;
    }
    let mut parts = vec![format!("Service {}", short_service_id(&state.service.id))];
    if !state.service.tag.trim().is_empty() {
        parts.push(state.service.tag.clone());
    }
    if let Some(architecture) = message.and_then(ServiceMessage::architecture) {
        parts.push(architecture);
    }
    if state.service.size_bytes > 0 {
        parts.push(format_bytes_compact(state.service.size_bytes));
    }
    let mut spans = vec![Span::styled(truncate(&format!(" {}", parts.join(" \u{b7} ")), width), Style::default().fg(text_colour()).bold())];
    if message.map_or(false, |m| m.format == Format::Old) && width >= 50 {
        let used = spans[0].content.width();
        let tag = " old format ";
        if used + tag.len() < width {
            spans.push(Span::raw(" ".repeat(width - used - tag.len())));
            spans.push(Span::styled(tag, Style::default().fg(warn()).bold()));
        }
    }
    frame.render_widget(Paragraph::new(Line::from(spans)), area);
}

fn draw_tabs(frame: &mut Frame, state: &mut MessageState, message: Option<&ServiceMessage>, area: Rect) {
    let narrow = state.narrow;
    let mut spans: Vec<Span> = Vec::new();
    let mut x = area.x;
    for tab in Tab::ALL {
        let title = if narrow { tab.short_title() } else { tab.title() };
        let mut label = title.to_string();
        let mut mark: Option<(char, Color)> = None;
        if let Some(message) = message {
            match tab {
                Tab::Bibliography => label = format!("{label} {}", message.bibliography.entries.len()),
                Tab::Verdict => mark = Some(verdict_mark(message)),
                Tab::Message => {}
            }
        }
        let selected = state.tab == tab;
        let lead = if selected { " \u{25c6} " } else { "   " };
        let text = format!("{lead}{label}{}", mark.map_or(String::new(), |(c, _)| format!(" {c}")));
        let width = text.width() as u16;
        let style = if selected { Style::default().fg(accent()).bold() } else { Style::default().fg(muted()) };
        state.tab_areas.push((tab, Rect::new(x, area.y, width.min(area.right().saturating_sub(x)), 1)));
        x = x.saturating_add(width);
        match mark {
            Some((symbol, colour)) => {
                spans.push(Span::styled(format!("{lead}{label} "), style));
                spans.push(Span::styled(symbol.to_string(), Style::default().fg(colour).bold()));
            }
            None => spans.push(Span::styled(text, style)),
        }
    }
    frame.render_widget(Paragraph::new(Line::from(spans)), area);
}

fn draw_waiting(frame: &mut Frame, state: &MessageState, area: Rect) {
    let text = format!(
        "Running `nodo inspect {} --message --json` and reading contract/\u{2026}",
        short_service_id(&state.service.id)
    );
    frame.render_widget(
        Paragraph::new(Span::styled(text, Style::default().fg(accent()))).block(section_block(" Service message ", muted())).wrap(Wrap { trim: false }),
        area,
    );
}

/// The cause, as DOCS and OFFER show it.
fn draw_problem(frame: &mut Frame, loaded: &Loaded, cause: &str, area: Rect) {
    let mut lines = vec![
        Line::from(Span::styled("The message of this service cannot be shown.", Style::default().fg(warn()).bold())),
        Line::from(""),
        Line::from(format!("Cause: {cause}")),
    ];
    for problem in &loaded.contract.problems {
        lines.push(Line::from(Span::styled(format!("Also: {problem}"), Style::default().fg(muted()))));
    }
    lines.push(Line::from(""));
    lines.push(Line::from(format!(
        "Run `nodo inspect {} --message --json` in a shell to see why it fails.",
        short_service_id(&loaded.service_id)
    )));
    lines.push(Line::from(""));
    lines.push(Line::from(Span::styled("Esc  back to the list", Style::default().fg(accent()))));
    frame.render_widget(
        Paragraph::new(lines).block(section_block(" Service message ", warn())).wrap(Wrap { trim: false }),
        area,
    );
}

fn draw_message(frame: &mut Frame, state: &mut MessageState, message: &ServiceMessage, contract: &Contract, area: Rect) {
    let open = state.open_nodes.clone();
    let all = rows(message, &contract.proto, &open, false);
    if !all.iter().any(|row| row.path == state.selected) {
        state.selected = all.first().map(|row| row.path.clone()).unwrap_or_default();
    }
    let selected = MessageState::selected_index(&all, &state.selected);
    if state.narrow {
        match state.focus {
            Focus::Tree => draw_tree(frame, state, &all, selected, area),
            Focus::Detail => {
                let split = Layout::vertical([Constraint::Length(1), Constraint::Min(0)]).split(area);
                let crumb = breadcrumb(&state.selected);
                frame.render_widget(
                    Paragraph::new(Span::styled(truncate(&crumb, area.width as usize), Style::default().fg(muted()))),
                    split[0],
                );
                draw_detail(frame, state, message, contract, all.get(selected), split[1]);
            }
        }
        return;
    }
    let tree_width = (area.width * 3 / 10).clamp(24, 36);
    let split = Layout::horizontal([Constraint::Length(tree_width), Constraint::Min(10)]).split(area);
    draw_tree(frame, state, &all, selected, split[0]);
    draw_detail(frame, state, message, contract, all.get(selected), split[1]);
}

/// `Service › api › slot[0] › policies[1]`
fn breadcrumb(path: &str) -> String {
    let mut parts = vec!["Service".to_string()];
    parts.extend(path.split('.').filter(|part| !part.is_empty()).map(str::to_string));
    parts.join(" \u{203a} ")
}

fn draw_tree(frame: &mut Frame, state: &mut MessageState, rows: &[Row], selected: usize, area: Rect) {
    let focused = state.focus == Focus::Tree;
    let colour = if focused { accent() } else { muted() };
    let block = section_block(" Service message ", colour);
    let inner = block.inner(area);
    frame.render_widget(block, area);
    state.tree_area = inner;
    let height = inner.height as usize;
    if selected < state.tree_offset {
        state.tree_offset = selected;
    } else if height > 0 && selected >= state.tree_offset + height {
        state.tree_offset = selected + 1 - height;
    }
    state.tree_offset = state.tree_offset.min(rows.len().saturating_sub(height));
    let width = inner.width as usize;
    let lines: Vec<Line> = rows
        .iter()
        .enumerate()
        .skip(state.tree_offset)
        .take(height)
        .map(|(at, row)| tree_line(row, at == selected, focused, width))
        .collect();
    frame.render_widget(Paragraph::new(lines), inner);
}

/// The text at the right edge of a row, and the mark that colours it.
fn right_of(row: &Row) -> (String, Option<(char, Color)>) {
    let mark = row.place.and_then(|place| place.node.as_ref()).map(|node| mark_of(&node.state));
    match row.kind {
        Kind::Descriptor | Kind::Policy => match mark {
            Some((symbol, colour)) => (symbol.to_string(), Some((symbol, colour))),
            None => (String::new(), None),
        },
        Kind::List | Kind::Map => (row.count.unwrap_or(0).to_string(), None),
        Kind::Bytes => {
            let size = row.value.map_or(0, blob_size);
            (format!("blob {}", format_bytes_compact(size)), None)
        }
        Kind::Scalar => (row.value.map(scalar_text).unwrap_or_default(), None),
        Kind::Unset => (if row.count == Some(0) { "0".to_string() } else { "\u{2014}".to_string() }, None),
        Kind::Message => (String::new(), None),
    }
}

fn tree_line(row: &Row, selected: bool, focused: bool, width: usize) -> Line<'static> {
    let marker = match row.open {
        Some(true) => "\u{25be} ",
        Some(false) => "\u{25b8} ",
        None => "  ",
    };
    let unknown = if row.known { "" } else { "? " };
    let hint = row.hint.as_ref().map_or(String::new(), |hint| format!(" {hint}"));
    let left = format!("{}{marker}{unknown}{}{hint}", "  ".repeat(row.depth.saturating_sub(1)), row.label);
    let (right, mark) = right_of(row);
    // The value takes the room that the name leaves, and at least a third of the row.
    let room = width.saturating_sub(left.width() + 2).max(width / 3);
    let right = truncate(&right, room);
    let left = truncate(&left, width.saturating_sub(right.width() + usize::from(!right.is_empty())));
    let pad = " ".repeat(width.saturating_sub(left.width() + right.width()));
    let base = if selected && focused {
        selected_style()
    } else if selected {
        Style::default().fg(accent()).bold()
    } else if row.kind == Kind::Unset {
        Style::default().fg(muted())
    } else {
        Style::default().fg(text_colour())
    };
    let right_style = match mark {
        Some((_, colour)) if !(selected && focused) => Style::default().fg(colour),
        _ if selected && focused => selected_style(),
        _ => Style::default().fg(muted()),
    };
    Line::from(vec![Span::styled(format!("{left}{pad}"), base), Span::styled(right, right_style)])
}

fn draw_detail(
    frame: &mut Frame,
    state: &mut MessageState,
    message: &ServiceMessage,
    contract: &Contract,
    row: Option<&Row>,
    area: Rect,
) {
    let focused = state.focus == Focus::Detail;
    let colour = if focused { accent() } else { muted() };
    let probe = section_block("", colour);
    let inner = probe.inner(area);
    state.detail_area = inner;
    let lines = row.map_or_else(Vec::new, |row| detail_lines(message, contract, row, inner.width as usize));
    state.detail_lines = lines.len();
    state.detail_scroll = state.detail_scroll.min(state.max_scroll());
    let height = inner.height as usize;
    let total = lines.len();
    let scroll = state.detail_scroll;
    let shown: Vec<Line> = lines.into_iter().skip(scroll).take(height).collect();
    render_pane(frame, area, " Detail ".to_string(), shown, total, scroll, height, colour);
}

// ---------------------------------------------------------------------------
// The detail pane
// ---------------------------------------------------------------------------

/// The prose of a descriptor and where it comes from: the entry of the bibliography, else
/// the file of `contract/descriptors/` that has the id, else the descriptor of the message.
fn prose_of(message: &ServiceMessage, contract: &Contract, place: &Place, own: Option<&Value>) -> Option<(String, String)> {
    prose_from(message, contract, &place.id, place.in_bibliography, own)
}

/// The same for an id, the index of its entry (if it has one) and the descriptor of the
/// message (if the message holds one). The tab BIBLIOGRAPHY uses it too.
fn prose_from(
    message: &ServiceMessage,
    contract: &Contract,
    id: &str,
    in_bibliography: Option<usize>,
    own: Option<&Value>,
) -> Option<(String, String)> {
    let non_empty = |text: &str| (!text.trim().is_empty()).then(|| text.to_string());
    if let Some(index) = in_bibliography {
        let prose = message.bibliography_entry(index).and_then(|entry| entry.get("prose")).and_then(Value::as_str);
        if let Some(text) = prose.and_then(non_empty) {
            return Some((text, format!("the bibliography, entry {}", index + 1)));
        }
    }
    if let Some(file) = contract.descriptors.find(id).map(|at| &contract.descriptors.files[at]) {
        if let Some(text) = non_empty(&file.prose) {
            return Some((text, format!("contract/descriptors/{}", file.rel)));
        }
    }
    own.and_then(|descriptor| descriptor.get("prose")).and_then(Value::as_str).and_then(non_empty).map(|text| (text, "the message itself".to_string()))
}

/// The descriptor object of a `Descriptor` or `Policy` row.
fn descriptor_of<'a>(row: &Row<'a>) -> Option<&'a Value> {
    let value = row.value?;
    match row.kind {
        Kind::Policy => value.get("descriptor"),
        Kind::Descriptor => Some(value),
        _ => None,
    }
}

fn section(lines: &mut Vec<Line<'static>>, title: &str, width: usize) {
    lines.push(Line::from(""));
    lines.push(rule(title, width));
}

fn detail_lines(message: &ServiceMessage, contract: &Contract, row: &Row, width: usize) -> Vec<Line<'static>> {
    let mut lines: Vec<Line<'static>> = Vec::new();
    let name = if row.path.is_empty() { "Service".to_string() } else { row.path.clone() };
    let name = match &row.hint {
        Some(hint) => format!("{name} \u{b7} {hint}"),
        None => name,
    };
    let number = row.field.map(|field| format!(" \u{b7} field {}", field.number)).unwrap_or_default();
    let right = format!("{}{number}", bare(&row.type_name));
    let (head, _) = crate::offer::spread(&name, &right, width);
    lines.push(Line::from(vec![
        Span::styled(head, Style::default().fg(text_colour()).bold()),
        Span::styled(right, Style::default().fg(muted())),
    ]));
    if let Some(field) = row.field {
        let kind = format!(
            "{}{}",
            if field.repeated { "repeated " } else { "" },
            bare(&field.type_name)
        );
        let oneof = field.oneof.as_ref().map_or(String::new(), |name| format!(" \u{b7} oneof {name}"));
        lines.push(muted_line(truncate(&format!("celaut.proto: {kind}{oneof}"), width)));
    }

    // The contract text.
    section(&mut lines, "CONTRACT TEXT", width);
    let comment = match (row.field, row.message) {
        (Some(field), _) if !field.comment.trim().is_empty() => Some(field.comment.clone()),
        (None, Some(proto)) if !proto.comment.trim().is_empty() => Some(proto.comment.clone()),
        _ => None,
    };
    match comment {
        Some(text) => {
            lines.extend(paragraph_lines(&text.lines().map(str::trim).collect::<Vec<_>>().join(" "), width, Style::default().fg(text_colour())))
        }
        None if !row.known => lines.extend(paragraph_lines(
            "This key is not in the celaut.proto that this console was built with. It is shown as the JSON gives it.",
            width,
            Style::default().fg(warn()),
        )),
        None => lines.push(muted_line("celaut.proto has no comment here")),
    }

    // The value.
    section(&mut lines, "VALUE", width);
    match row.kind {
        Kind::Scalar => {
            let text = row.value.map(|v| match v {
                Value::String(text) => text.clone(),
                other => other.to_string(),
            });
            lines.extend(paragraph_lines(text.as_deref().unwrap_or(""), width, Style::default().fg(text_colour())));
        }
        Kind::Bytes => lines.extend(blob_lines(row.value, width)),
        Kind::List | Kind::Map => lines.push(plain_line(format!("{} entries", row.count.unwrap_or(0)))),
        Kind::Message | Kind::Descriptor | Kind::Policy => {
            lines.push(plain_line(format!("{} \u{b7} {} fields set", bare(&row.type_name), row.count.unwrap_or(0))))
        }
        Kind::Unset => lines.push(muted_line("not set in this message")),
    }
    if row.kind == Kind::Policy {
        match row.value.and_then(|value| value.get("value")) {
            Some(value) if is_blob(value) => lines.extend(blob_lines(Some(value), width)),
            Some(value) => lines.extend(pair_lines("value", &scalar_text(value), 5, width)),
            None => lines.push(muted_line("the policy has no value")),
        }
    }

    // The descriptor.
    if matches!(row.kind, Kind::Descriptor | Kind::Policy) {
        descriptor_lines(&mut lines, message, contract, row, width);
    }

    if message.old_format.as_ref().map_or(false, |old| old.paths.contains(&row.path)) {
        section(&mut lines, "OLD FORMAT", width);
        lines.extend(paragraph_lines(
            "This policy has no formal. The command does not read the old format with an adapter.",
            width,
            Style::default().fg(warn()),
        ));
    }
    if row.path.is_empty() {
        root_lines(&mut lines, message, contract, width);
    }
    lines
}

fn blob_lines(value: Option<&Value>, width: usize) -> Vec<Line<'static>> {
    let Some(value) = value else { return vec![muted_line("no value")] };
    let hash = value.get("sha256").and_then(Value::as_str).unwrap_or("");
    let mut lines = vec![plain_line(format!("bytes \u{b7} {} bytes", blob_size(value)))];
    lines.extend(pair_lines("sha256", hash, 6, width));
    lines.push(muted_line("The content is never shown."));
    lines
}

/// The formal of a descriptor: a blob as its size and hash, a text as its first lines.
fn formal_lines(formal: Option<&Value>, width: usize, none: &str) -> Vec<Line<'static>> {
    let mut lines = Vec::new();
    match formal {
        Some(formal) if is_blob(formal) => lines.extend(blob_lines(Some(formal), width)),
        Some(Value::String(formal)) => {
            let all: Vec<String> = formal.lines().flat_map(|line| wrap_text(line, width)).collect();
            let total = all.len();
            lines.extend(all.into_iter().take(FORMAL_LINES).map(plain_line));
            if total > FORMAL_LINES {
                lines.push(muted_line(format!("\u{2026} {} more lines", total - FORMAL_LINES)));
            }
        }
        _ => lines.push(muted_line(none.to_string())),
    }
    lines
}

fn descriptor_lines(lines: &mut Vec<Line<'static>>, message: &ServiceMessage, contract: &Contract, row: &Row, width: usize) {
    section(lines, "DESCRIPTOR", width);
    let own = descriptor_of(row);
    let place = row.place;
    match place {
        Some(place) => {
            lines.extend(pair_lines("id", &place.id, 4, width));
            let entries = message.bibliography.entries.len();
            let text = match place.in_bibliography {
                Some(index) => format!("\u{2713} entry {} of {entries}", index + 1),
                None => "\u{2717} no entry in Service.bibliography".to_string(),
            };
            lines.extend(pair_lines("in bibliography", &text, 15, width));
        }
        None => lines.push(muted_line("the JSON gives no id for this path")),
    }
    let tags: Vec<String> = own
        .and_then(|descriptor| descriptor.get("tags"))
        .and_then(Value::as_array)
        .map(|tags| tags.iter().filter_map(|tag| tag.as_str().map(str::to_string)).collect())
        .unwrap_or_default();
    if !tags.is_empty() {
        lines.extend(pair_lines("tags", &tags.join(", "), 4, width));
    }
    lines.extend(formal_lines(own.and_then(|descriptor| descriptor.get("formal")), width, "the message has no formal here"));

    // The prose.
    match place.and_then(|place| prose_of(message, contract, place, own)) {
        Some((text, source)) => {
            section(lines, &format!("PROSE \u{b7} from {source}"), width);
            lines.extend(text.lines().flat_map(|line| wrap_text(line, width)).map(plain_line));
        }
        None => {
            section(lines, "PROSE", width);
            lines.push(muted_line("not found"));
        }
    }

    // The state for this node.
    section(lines, "THIS NODE", width);
    match place.and_then(|place| place.node.as_ref()) {
        Some(node) => {
            let (symbol, colour) = mark_of(&node.state);
            let words = match &node.state {
                NodeState::Used => "used by this node".to_string(),
                NodeState::Unused => "in the contract, and this node does not use it".to_string(),
                NodeState::Unknown => "this node does not know it".to_string(),
                NodeState::Other(state) => format!("state '{state}' is not known to this console"),
            };
            lines.push(Line::from(vec![
                Span::styled(format!("{symbol} "), Style::default().fg(colour).bold()),
                Span::styled(words, Style::default().fg(colour)),
            ]));
            if let Some(code) = &node.code {
                lines.extend(pair_lines("code", code, 4, width));
            }
            if let Some(file) = &node.file {
                lines.extend(pair_lines("file", file, 4, width));
            }
            if let Some(reason) = &node.reason {
                lines.extend(pair_lines("reason", reason, 6, width));
            }
        }
        None => lines.push(muted_line("the JSON gives no state for this descriptor")),
    }
}

fn root_lines(lines: &mut Vec<Line<'static>>, message: &ServiceMessage, contract: &Contract, width: usize) {
    section(lines, "SERVICE", width);
    lines.extend(pair_lines("id", &message.service_id, 6, width));
    lines.extend(pair_lines(
        "format",
        if message.format == Format::Old { "old" } else { "current" },
        6,
        width,
    ));
    lines.extend(pair_lines(
        "descriptors",
        &format!("{} in the message, {} in the bibliography", message.places.len(), message.bibliography.entries.len()),
        6,
        width,
    ));
    if message.bibliography.entries.is_empty() {
        lines.push(muted_line("The bibliography is empty."));
    }
    if let Some(old) = &message.old_format {
        section(lines, "OLD FORMAT", width);
        lines.extend(paragraph_lines(&format!("{}.", old.reason), width, Style::default().fg(warn())));
        for path in &old.paths {
            lines.push(plain_line(format!("  {path}")));
        }
    }
    let notes: Vec<String> = message.errors.iter().cloned().chain(contract.problems.iter().cloned()).collect();
    if !notes.is_empty() {
        section(lines, "NOTES", width);
        for note in notes {
            lines.extend(paragraph_lines(&format!("! {note}"), width, Style::default().fg(warn())));
        }
    }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

/// What the tests of this view and the sweep of the sizes share.
#[cfg(test)]
pub(crate) mod tests_support {
    use super::*;
    use crate::offer::fixture;

    pub(crate) fn contract() -> Arc<Contract> {
        static CONTRACT: std::sync::OnceLock<Arc<Contract>> = std::sync::OnceLock::new();
        CONTRACT
            .get_or_init(|| {
                let dir = fixture::contract();
                Arc::new(Contract {
                    looked: Ok(dir.clone()),
                    descriptors: Descriptors::load(&dir.join("descriptors")),
                    proto: ProtoDoc::embedded().unwrap(),
                    problems: Vec::new(),
                })
            })
            .clone()
    }

    pub(crate) fn loaded(output: &str) -> Loaded {
        let message = parse(output);
        let id = message.as_ref().map(|m| m.service_id.clone()).unwrap_or_else(|_| "3f9a1c".to_string());
        Loaded { service_id: id, message, contract: contract() }
    }

}

#[cfg(test)]
pub(crate) mod tests {
    use super::tests_support::{contract, loaded};
    use super::*;
    use crate::app::Service;
    use crate::handler::{handle_key_events, handle_mouse_events};
    use crate::service_message::tests::{MISSING, OLD, REFUSED, RUNS};
    use crossterm::event::{MouseButton, MouseEvent, MouseEventKind};
    use ratatui::{backend::TestBackend, Terminal};

    pub(crate) fn app_with(output: &str) -> App {
        let mut app = App::default();
        app.tabs.select_page(Page::Services);
        app.services = crate::app::StatefulList::with_items(vec![Service {
            id: "3f9a1ce0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e07b".to_string(),
            tag: "bitcoind-28.1".to_string(),
            size_bytes: 412 << 20,
            total_size_bytes: None,
        }]);
        app.services.next();
        let state = &mut app.service_message;
        state.open = true;
        state.service = ServiceRef {
            id: "3f9a1ce0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e0e07b".to_string(),
            tag: "bitcoind-28.1".to_string(),
            size_bytes: 412 << 20,
        };
        state.loaded = Some(loaded(output));
        app
    }

    pub(crate) fn draw_app(app: &mut App, width: u16, height: u16) -> Vec<String> {
        let mut terminal = Terminal::new(TestBackend::new(width, height)).unwrap();
        terminal.draw(|frame| crate::ui::render(app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        (0..buffer.area.height)
            .map(|y| (0..buffer.area.width).map(|x| buffer.get(x, y).symbol()).collect())
            .collect()
    }

    pub(crate) fn text(screen: &[String]) -> String {
        screen.join("\n")
    }

    pub(crate) fn press(app: &mut App, code: KeyCode) {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        rt.block_on(handle_key_events(KeyEvent::new(code, KeyModifiers::NONE), app)).unwrap();
    }

    fn type_text(app: &mut App, text: &str) {
        for character in text.chars() {
            press(app, KeyCode::Char(character));
        }
    }

    pub(crate) fn mouse(app: &mut App, kind: MouseEventKind, column: u16, row: u16) {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        rt.block_on(handle_mouse_events(MouseEvent { kind, column, row, modifiers: KeyModifiers::NONE }, app)).unwrap();
    }

    fn select(app: &mut App, path: &str) {
        let above = app.service_message.above(path);
        app.service_message.jump_to(path, &above);
    }

    // -- the layout ----------------------------------------------------------

    #[test]
    fn the_view_is_drawn_at_60_80_104_and_160_columns() {
        for width in [60u16, 80, 104, 160] {
            let mut app = app_with(RUNS);
            let screen = draw_app(&mut app, width, 34);
            let shown = text(&screen);
            assert!(shown.contains("Service 3f9a1c"), "{width}: {shown}");
            assert!(shown.contains("bitcoind-28.1"), "{width}: {shown}");
            assert!(shown.contains("linux-amd64"), "{width}: {shown}");
            assert!(shown.contains("Service message"), "{width}: {shown}");
            assert!(shown.contains("container"), "{width}: {shown}");
            assert!(shown.contains("bibliography"), "{width}: {shown}");
            assert!(shown.contains('\u{2713}'), "the verdict mark: {shown}");
            if width < NARROW_WIDTH {
                assert!(shown.contains("MSG") && shown.contains("BIB"), "{width}: {shown}");
                assert!(!shown.contains("MESSAGE"), "{width}: {shown}");
                assert!(!shown.contains("CONTRACT TEXT"), "one pane at {width}: {shown}");
            } else {
                assert!(shown.contains("MESSAGE") && shown.contains("BIBLIOGRAPHY"), "{width}: {shown}");
                assert!(shown.contains("CONTRACT TEXT"), "{width}: {shown}");
            }
        }
    }

    #[test]
    fn the_tabs_show_the_count_and_the_mark_of_the_verdict() {
        let mut app = app_with(RUNS);
        let shown = text(&draw_app(&mut app, 104, 30));
        assert!(shown.contains("BIBLIOGRAPHY 8"), "{shown}");
        assert!(shown.contains("VERDICT \u{2713}"), "{shown}");
        let mut app = app_with(REFUSED);
        let shown = text(&draw_app(&mut app, 104, 30));
        assert!(shown.contains("VERDICT \u{2717}"), "{shown}");
        let mut app = app_with(OLD);
        let shown = text(&draw_app(&mut app, 104, 30));
        assert!(shown.contains("VERDICT \u{2014}"), "{shown}");
    }

    #[test]
    fn the_wide_layout_has_the_tree_and_the_detail_of_a_policy() {
        let mut app = app_with(RUNS);
        select(&mut app, "api.slot[0].policies[0]");
        let screen = draw_app(&mut app, 104, 44);
        println!("{}", screen.iter().map(|l| l.trim_end()).collect::<Vec<_>>().join("\n"));
        let shown = text(&screen);
        assert!(shown.contains("api.slot[0].policies[0] \u{b7} wake"), "{shown}");
        assert!(shown.contains("Policy \u{b7} field 3"), "{shown}");
        assert!(shown.contains("CONTRACT TEXT"), "{shown}");
        assert!(shown.contains("settings of the slot"), "the comment of the contract: {shown}");
        assert!(shown.contains("DESCRIPTOR") && shown.contains("THIS NODE"), "{shown}");
        assert!(shown.contains("in bibliography"), "{shown}");
        assert!(shown.contains("\u{2713} entry 8 of 8"), "{shown}");
        assert!(shown.contains("on_tunnel"), "the value of the policy: {shown}");
        assert!(shown.contains("used by this node"), "{shown}");
        assert!(shown.contains("src/utils/policies.py"), "the code of the JSON: {shown}");
        assert!(shown.contains("class=setting"), "the formal: {shown}");
    }

    #[test]
    fn the_narrow_layout_shows_one_pane_and_a_breadcrumb() {
        let mut app = app_with(RUNS);
        select(&mut app, "api.slot[0].port");
        press(&mut app, KeyCode::Right);
        assert_eq!(app.service_message.focus, Focus::Detail, "a node with nothing to open shows its detail");
        let screen = draw_app(&mut app, 60, 34);
        println!("{}", screen.iter().map(|l| l.trim_end()).collect::<Vec<_>>().join("\n"));
        let shown = text(&screen);
        assert!(shown.contains("Service \u{203a} api \u{203a} slot[0] \u{203a} port"), "{shown}");
        assert!(shown.contains("8332"), "{shown}");
        assert!(shown.contains("CONTRACT TEXT"), "{shown}");
        assert!(!shown.contains("Service message"), "the tree is not drawn: {shown}");
        assert!(shown.contains("\u{232b} tree"), "the footer: {shown}");
        press(&mut app, KeyCode::Left);
        assert_eq!(app.service_message.focus, Focus::Tree);
        let shown = text(&draw_app(&mut app, 60, 34));
        assert!(shown.contains("Service message"), "{shown}");
        assert!(!shown.contains("CONTRACT TEXT"), "{shown}");
        press(&mut app, KeyCode::Right);
        press(&mut app, KeyCode::Backspace);
        assert_eq!(app.service_message.focus, Focus::Tree, "Backspace goes back as well");
        // A node with children opens first, and the second press shows its detail.
        select(&mut app, "api.slot[0].policies[0]");
        press(&mut app, KeyCode::Right);
        assert_eq!(app.service_message.focus, Focus::Tree);
        press(&mut app, KeyCode::Right);
        assert_eq!(app.service_message.focus, Focus::Detail);
    }

    #[test]
    fn a_short_terminal_does_not_panic() {
        for height in [11u16, 12, 14, 20] {
            for width in [40u16, 60, 80, 104] {
                for tab in Tab::ALL {
                    let mut app = app_with(OLD);
                    app.service_message.tab = tab;
                    let _ = draw_app(&mut app, width, height);
                    press(&mut app, KeyCode::Right);
                    let _ = draw_app(&mut app, width, height);
                }
            }
        }
    }

    // -- the content of the tree ---------------------------------------------

    #[test]
    fn a_bytes_field_is_a_blob_on_the_screen_and_never_content() {
        let mut app = app_with(RUNS);
        select(&mut app, "container.filesystem");
        let shown = text(&draw_app(&mut app, 104, 40));
        assert!(shown.contains("blob 22K"), "the tree: {shown}");
        assert!(shown.contains("sha256"), "{shown}");
        assert!(shown.contains("The content is never shown."), "{shown}");
        assert!(!shown.contains("filesystem-content"), "{shown}");
    }

    #[test]
    fn a_text_value_that_the_json_holds_as_a_string_is_shown_and_a_blob_is_not() {
        let mut app = app_with(RUNS);
        let mut message = parse(RUNS).unwrap();
        message.message["container"]["filesystem"] = serde_json::json!({"size_bytes": 3, "sha256": "ab"});
        message.message["container"]["a_new_key"] = serde_json::json!("plain text");
        app.service_message.loaded = Some(Loaded { service_id: "x".into(), message: Ok(message), contract: contract() });
        select(&mut app, "container.a_new_key");
        let shown = text(&draw_app(&mut app, 104, 40));
        assert!(shown.contains("plain text"), "{shown}");
        assert!(shown.contains("? a_new_key"), "an unknown key is marked: {shown}");
        assert!(shown.contains("not in the celaut.proto"), "{shown}");
    }

    #[test]
    fn a_field_that_the_message_does_not_set_is_a_row_with_its_comment() {
        let mut app = app_with(RUNS);
        select(&mut app, "api.payment_contracts");
        let shown = text(&draw_app(&mut app, 104, 40));
        assert!(shown.contains("payment_contracts"), "{shown}");
        assert!(shown.contains("not set in this message") || shown.contains("0 entries"), "{shown}");
        assert!(shown.contains("payment contracts that the service accepts"), "{shown}");
    }

    #[test]
    fn the_state_marks_follow_the_json() {
        let mut app = app_with(RUNS);
        select(&mut app, "api.slot[0].policies[0]");
        let shown = text(&draw_app(&mut app, 104, 40));
        let line = shown.lines().find(|l| l.contains("[0] wake")).unwrap_or_else(|| panic!("{shown}"));
        assert!(line.contains('\u{25cf}'), "used: {line}");
        // The architecture file exists and the node does not use it: the mark is a circle.
        let line = shown.lines().find(|l| l.contains("architecture")).unwrap_or_else(|| panic!("{shown}"));
        assert!(line.contains('\u{25cb}'), "unused: {line}");
        // A policy of the refused service is unknown to the node.
        let mut app = app_with(REFUSED);
        select(&mut app, "container.init.policies[0]");
        let shown = text(&draw_app(&mut app, 104, 40));
        let line = shown.lines().find(|l| l.contains("[0] made-up")).unwrap_or_else(|| panic!("{shown}"));
        assert!(line.contains('!'), "unknown: {line}");
        select(&mut app, "container.init.policies[0]");
        let shown = text(&draw_app(&mut app, 104, 44));
        assert!(shown.contains("this node does not know it"), "{shown}");
        assert!(shown.contains("no file of the contract has this id"), "{shown}");
    }

    #[test]
    fn a_descriptor_is_never_shown_as_used_if_the_json_does_not_say_used() {
        // The JSON gives no node state, an unknown state, and a state that no reader knows.
        for node in [None, Some(serde_json::json!({"state": "unknown"})), Some(serde_json::json!({"state": "unused"})),
            Some(serde_json::json!({"state": "in use"})), Some(serde_json::json!({}))]
        {
            let mut message = parse(RUNS).unwrap();
            let mut json: Value = serde_json::from_str(RUNS).unwrap();
            for place in json["descriptors"].as_array_mut().unwrap() {
                match &node {
                    Some(node) => place["node"] = node.clone(),
                    None => {
                        place.as_object_mut().unwrap().remove("node");
                    }
                }
            }
            message = parse(&json.to_string()).unwrap_or(message);
            let mut app = app_with(RUNS);
            app.service_message.loaded = Some(Loaded { service_id: "x".into(), message: Ok(message), contract: contract() });
            select(&mut app, "api.slot[0].policies[0]");
            let screen = draw_app(&mut app, 104, 44);
            let shown = text(&screen);
            assert!(!shown.contains('\u{25cf}'), "{node:?} shows a used mark: {shown}");
            assert!(!shown.contains("used by this node"), "{node:?}: {shown}");
        }
    }

    #[test]
    fn the_prose_comes_from_the_bibliography_then_the_contract_then_not_found() {
        let contract = contract();
        // A descriptor with an entry in the bibliography that has prose.
        let message = parse(RUNS).unwrap();
        let place = message.place("api.slot[0].policies[0]").unwrap();
        let (text, source) = prose_of(&message, &contract, place, None).unwrap();
        assert!(source.starts_with("the bibliography"), "{source}");
        assert!(!text.is_empty());
        // No entry: the file of contract/descriptors/ that has the id.
        let mut no_entry = message.clone();
        no_entry.places.iter_mut().for_each(|p| p.in_bibliography = None);
        let place = no_entry.place("api.slot[0].policies[0]").unwrap();
        let (_, source) = prose_of(&no_entry, &contract, place, None).unwrap();
        assert!(source.starts_with("contract/descriptors/"), "{source}");
        // Neither: not found.
        let mut app = app_with(REFUSED);
        select(&mut app, "container.init.policies[0]");
        let mut message = parse(REFUSED).unwrap();
        message.message["container"]["init"]["policies"][0]["descriptor"]["prose"] = Value::Null;
        app.service_message.loaded = Some(Loaded { service_id: "x".into(), message: Ok(message), contract: contract.clone() });
        let shown = text_of(&mut app);
        assert!(shown.contains("not found"), "{shown}");
        // The prose of the descriptor of the message is the last resource.
        let mut with_own = parse(REFUSED).unwrap();
        with_own.message["container"]["init"]["policies"][0]["descriptor"]["prose"] = serde_json::json!("My own words.");
        let place = with_own.places.iter().find(|p| p.path == "container.init.policies[0]").unwrap().clone();
        let own = with_own.message.pointer("/container/init/policies/0/descriptor").unwrap();
        let (text, source) = prose_of(&with_own, &contract, &place, Some(own)).unwrap();
        assert_eq!((text.as_str(), source.as_str()), ("My own words.", "the message itself"));
    }

    #[test]
    fn the_descriptor_of_a_policy_is_joined_with_the_place_of_the_policy() {
        let mut app = app_with(RUNS);
        select(&mut app, "api.slot[0].policies[0].descriptor");
        assert_eq!(app.service_message.selected, "api.slot[0].policies[0].descriptor");
        let shown = text_of(&mut app);
        let message = parse(RUNS).unwrap();
        let place = message.place("api.slot[0].policies[0]").unwrap();
        let short = &place.id[..12.min(place.id.len())];
        assert!(shown.contains(short), "{shown}");
        assert!(!shown.contains("the JSON gives no id"), "{shown}");
        assert!(!shown.contains("the JSON gives no state"), "{shown}");
        assert!(!shown.contains("not found"), "{shown}");
        assert!(shown.contains(&format!("entry {} of", place.in_bibliography.unwrap() + 1)), "{shown}");
        assert!(shown.contains("used by this node"), "{shown}");
        // The row has the place of the policy, and the id can be copied.
        assert_eq!(app.service_message.selected_id().as_deref(), Some(place.id.as_str()));
        // The mark is `used` only if the JSON says used.
        let mut json: Value = serde_json::from_str(RUNS).unwrap();
        for place in json["descriptors"].as_array_mut().unwrap() {
            place["node"] = serde_json::json!({"state": "unknown"});
        }
        let mut app = app_with(&json.to_string());
        select(&mut app, "api.slot[0].policies[0].descriptor");
        let shown = text_of(&mut app);
        assert!(!shown.contains("used by this node"), "{shown}");
        assert!(!shown.contains('\u{25cf}'), "{shown}");
    }

    fn text_of(app: &mut App) -> String {
        text(&draw_app(app, 104, 50))
    }

    #[test]
    fn an_old_format_service_says_so_and_shows_what_the_command_could_read() {
        for width in [60u16, 104] {
            let mut app = app_with(OLD);
            let shown = text(&draw_app(&mut app, width, 34));
            assert!(shown.contains("OLD FORMAT"), "{width}: {shown}");
            assert!(shown.contains("a policy has no formal"), "{width}: {shown}");
            assert!(shown.contains("slot"), "the message is still read: {shown}");
        }
        let mut app = app_with(OLD);
        select(&mut app, "api.slot[0].policies[0]");
        let shown = text(&draw_app(&mut app, 104, 50));
        assert!(shown.contains("OLD FORMAT"), "{shown}");
        assert!(shown.contains("has no formal"), "{shown}");
        let mut app = app_with(OLD);
        let shown = text(&draw_app(&mut app, 104, 50));
        assert!(shown.contains("old format"), "the header: {shown}");
        assert!(shown.contains("api.slot[0].policies[0]"), "the paths in the detail of the root: {shown}");
    }

    #[test]
    fn a_missing_entry_is_a_descriptor_without_a_bibliography_entry() {
        let mut app = app_with(MISSING);
        select(&mut app, "api.slot[0].policies[0]");
        let shown = text(&draw_app(&mut app, 104, 50));
        assert!(shown.contains("no entry in Service.bibliography"), "{shown}");
    }

    // -- the tabs ------------------------------------------------------------

    #[test]
    fn the_tabs_change_with_the_keys() {
        let mut app = app_with(RUNS);
        press(&mut app, KeyCode::Char('2'));
        assert_eq!(app.service_message.tab, Tab::Bibliography);
        let shown = text(&draw_app(&mut app, 104, 30));
        assert!(shown.contains("8 entries"), "{shown}");
        press(&mut app, KeyCode::Char('3'));
        assert_eq!(app.service_message.tab, Tab::Verdict);
        let shown = text(&draw_app(&mut app, 60, 30));
        assert!(shown.contains("Verdict of this node"), "{shown}");
        assert!(!shown.contains("Not yet"), "{shown}");
        press(&mut app, KeyCode::Char('1'));
        assert_eq!(app.service_message.tab, Tab::Message);
        press(&mut app, KeyCode::Char('b'));
        assert_eq!(app.service_message.tab, Tab::Bibliography);
        press(&mut app, KeyCode::Char('v'));
        assert_eq!(app.service_message.tab, Tab::Verdict);
        // Tab changes the tab where there is one pane, and the pane in the tab MESSAGE.
        press(&mut app, KeyCode::Tab);
        assert_eq!(app.service_message.tab, Tab::Message);
        press(&mut app, KeyCode::Tab);
        assert_eq!(app.service_message.focus, Focus::Detail);
        press(&mut app, KeyCode::Tab);
        assert_eq!(app.service_message.focus, Focus::Tree);
    }

    // -- the keys ------------------------------------------------------------

    #[test]
    fn the_arrows_open_close_and_move() {
        let mut app = app_with(RUNS);
        assert_eq!(app.service_message.selected, "");
        press(&mut app, KeyCode::Down);
        assert_eq!(app.service_message.selected, "schema", "the fields come in the order of the proto");
        select(&mut app, "container");
        press(&mut app, KeyCode::Down);
        assert_eq!(app.service_message.selected, "container.architecture");
        press(&mut app, KeyCode::Right);
        let shown = text(&draw_app(&mut app, 104, 40));
        assert!(shown.contains("formal"), "the node is open: {shown}");
        press(&mut app, KeyCode::Down);
        assert_eq!(app.service_message.selected, "container.architecture.tags");
        press(&mut app, KeyCode::Left);
        assert_eq!(app.service_message.selected, "container.architecture", "Left goes to the parent");
        press(&mut app, KeyCode::Left);
        let _ = draw_app(&mut app, 104, 40);
        let shown_tags = app.service_message.with_tree(|_, rows| rows.iter().any(|r| r.path == "container.architecture.tags"));
        assert_eq!(shown_tags, Some(false), "the node is closed");
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.service_message.open_nodes.get("container.architecture"), Some(&true));
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.service_message.open_nodes.get("container.architecture"), Some(&false));
        press(&mut app, KeyCode::End);
        let last = app.service_message.selected.clone();
        assert_ne!(last, "container.architecture");
        press(&mut app, KeyCode::Home);
        assert_eq!(app.service_message.selected, "");
        press(&mut app, KeyCode::PageDown);
        assert!(!app.service_message.selected.is_empty());
        press(&mut app, KeyCode::PageUp);
        assert_eq!(app.service_message.selected, "");
    }

    #[test]
    fn the_arrows_scroll_the_detail_when_it_has_the_focus() {
        let mut app = app_with(RUNS);
        select(&mut app, "container.architecture");
        let _ = draw_app(&mut app, 104, 24);
        press(&mut app, KeyCode::Tab);
        assert_eq!(app.service_message.focus, Focus::Detail);
        press(&mut app, KeyCode::Down);
        press(&mut app, KeyCode::Down);
        assert_eq!(app.service_message.detail_scroll, 2);
        assert_eq!(app.service_message.selected, "container.architecture");
        press(&mut app, KeyCode::End);
        let end = app.service_message.detail_scroll;
        assert!(end > 2);
        press(&mut app, KeyCode::Home);
        assert_eq!(app.service_message.detail_scroll, 0);
        let _ = draw_app(&mut app, 104, 24);
    }

    #[test]
    fn ctrl_c_quits_while_the_search_is_typed() {
        let mut app = app_with(RUNS);
        press(&mut app, KeyCode::Char('/'));
        assert!(app.service_message.search.typing.is_some());
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        rt.block_on(handle_key_events(KeyEvent::new(KeyCode::Char('c'), KeyModifiers::CONTROL), &mut app)).unwrap();
        assert!(!app.running);
    }

    #[test]
    fn the_search_finds_in_paths_names_and_comments_and_n_steps() {
        let mut app = app_with(RUNS);
        press(&mut app, KeyCode::Char('/'));
        assert!(app.service_message.search.typing.is_some());
        let shown = text(&draw_app(&mut app, 104, 30));
        assert!(shown.contains("Esc cancel"), "{shown}");
        type_text(&mut app, "policies");
        press(&mut app, KeyCode::Enter);
        assert!(app.service_message.search.typing.is_none());
        let hits = app.service_message.search.hits.clone();
        assert!(hits.len() >= 2, "{hits:?}");
        assert_eq!(app.service_message.selected, hits[0]);
        press(&mut app, KeyCode::Char('n'));
        assert_eq!(app.service_message.selected, hits[1]);
        press(&mut app, KeyCode::Char('N'));
        press(&mut app, KeyCode::Char('N'));
        assert_eq!(app.service_message.selected, *hits.last().unwrap(), "N wraps");
        // The match is on screen, so its ancestors are open.
        let shown = text(&draw_app(&mut app, 104, 40));
        assert!(shown.contains("policies"), "{shown}");
        // A comment of the contract.
        press(&mut app, KeyCode::Char('/'));
        type_text(&mut app, "settings of the slot");
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.service_message.selected, "api.slot[0].policies");
        // No match says so.
        press(&mut app, KeyCode::Char('/'));
        type_text(&mut app, "zzzqqq");
        press(&mut app, KeyCode::Enter);
        assert!(app.status.contains("No match"), "{}", app.status);
        // Esc cancels the typing and keeps the view open.
        press(&mut app, KeyCode::Char('/'));
        type_text(&mut app, "q");
        press(&mut app, KeyCode::Esc);
        assert!(app.service_message.open && app.service_message.search.typing.is_none());
    }

    #[test]
    fn c_copies_the_id_of_a_descriptor_and_says_so_on_the_others() {
        let mut app = app_with(RUNS);
        select(&mut app, "api.slot[0].policies[0]");
        press(&mut app, KeyCode::Char('c'));
        assert!(app.status.starts_with("Copied"), "{}", app.status);
        assert!(app.status.contains("0e5751c0"), "{}", app.status);
        select(&mut app, "api");
        press(&mut app, KeyCode::Char('c'));
        assert!(app.status.contains("Select a descriptor"), "{}", app.status);
    }

    // -- opening and closing -------------------------------------------------

    fn services_app() -> App {
        let mut app = App::default();
        app.tabs.select_page(Page::Services);
        app.services = crate::app::StatefulList::with_items(vec![Service {
            id: "3f9a1c".to_string() + &"e0".repeat(29) + "7b",
            tag: "bitcoind-28.1".to_string(),
            size_bytes: 4096,
            total_size_bytes: None,
        }]);
        app
    }

    #[test]
    fn m_opens_the_view_for_the_selected_service_and_esc_goes_back() {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        let _guard = rt.enter();
        let mut app = services_app();
        // No service is selected: nothing opens.
        press_in(&rt, &mut app, KeyCode::Char('m'));
        assert!(!app.service_message.open);
        assert!(app.status.contains("Select a service"), "{}", app.status);
        app.services.next();
        press_in(&rt, &mut app, KeyCode::Char('m'));
        assert!(app.service_message.open);
        assert!(app.service_message.task.is_some(), "the command runs in the background");
        assert!(app.service_message.loaded.is_none());
        assert_eq!(app.service_message.service.tag, "bitcoind-28.1");
        // The frame shows a wait message and runs nothing.
        let shown = text(&draw_app(&mut app, 104, 24));
        assert!(shown.contains("Running `nodo inspect 3f9a1c"), "{shown}");
        assert!(shown.contains("MESSAGE"), "{shown}");
        // Esc goes back to the list and stops the task.
        press_in(&rt, &mut app, KeyCode::Esc);
        assert!(!app.service_message.open);
        assert!(app.service_message.task.is_none());
        assert!(app.running, "Esc did not quit");
        let shown = text(&draw_app(&mut app, 104, 24));
        assert!(shown.contains("SERVICES"), "{shown}");
        assert!(!shown.contains("Running `nodo inspect"), "{shown}");
        // The key m on another page does nothing here.
        app.tabs.select_page(Page::Peers);
        press_in(&rt, &mut app, KeyCode::Char('m'));
        assert!(!app.service_message.open);
    }

    fn press_in(rt: &tokio::runtime::Runtime, app: &mut App, code: KeyCode) {
        rt.block_on(handle_key_events(KeyEvent::new(code, KeyModifiers::NONE), app)).unwrap();
    }

    #[test]
    fn the_key_i_still_opens_the_summary_and_the_view_takes_its_own_keys() {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        let _guard = rt.enter();
        let mut app = services_app();
        app.services.next();
        press_in(&rt, &mut app, KeyCode::Char('i'));
        assert!(app.command_task.is_some(), "i runs nodo inspect, as before");
        assert!(!app.service_message.open);
        if let Some(task) = app.command_task.take() {
            task.abort();
        }
        // In the view, `i` is not the summary.
        let mut app = app_with(RUNS);
        press_in(&rt, &mut app, KeyCode::Char('i'));
        assert!(app.command_task.is_none());
        // q still quits, and the keys of the pages behind do not act.
        press_in(&rt, &mut app, KeyCode::Char('e'));
        assert!(app.pending_action.is_none());
        press_in(&rt, &mut app, KeyCode::Char('q'));
        assert!(!app.running);
    }

    #[test]
    fn a_task_that_finished_fills_the_view() {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        let _guard = rt.enter();
        let mut app = services_app();
        app.services.next();
        app.open_service_message();
        if let Some(task) = app.service_message.task.take() {
            task.abort();
        }
        let loaded = loaded(RUNS);
        app.service_message.task = Some(tokio::spawn(async move { loaded }));
        rt.block_on(async {
            for _ in 0..50 {
                app.poll_message_task().await;
                if app.service_message.loaded.is_some() {
                    break;
                }
                tokio::time::sleep(Duration::from_millis(10)).await;
            }
        });
        assert!(app.service_message.is_ready());
        assert!(app.service_message.contract.is_some(), "the files of contract/ are kept for the session");
        assert!(app.status.contains("descriptors"), "{}", app.status);
    }

    // -- the errors ----------------------------------------------------------

    #[test]
    fn a_failed_command_shows_the_cause_and_does_not_panic() {
        for cause in ["`nodo inspect --message --json` failed: Service 'x' is not on the local registry.",
            "cannot run `nodo inspect --message --json`: No such file or directory"]
        {
            for width in [40u16, 60, 104, 160] {
                let mut app = app_with(RUNS);
                app.service_message.loaded = Some(Loaded {
                    service_id: "3f9a1c".into(),
                    message: Err(cause.to_string()),
                    contract: contract(),
                });
                let shown = text(&draw_app(&mut app, width, 24));
                assert!(shown.contains("The message of this service"), "{width}: {shown}");
                assert!(shown.contains("Cause:"), "{width}: {shown}");
                assert!(shown.contains("Esc"), "{width}: {shown}");
                if width >= 104 {
                    assert!(shown.contains(cause), "{shown}");
                }
                // Every key is safe.
                for code in [KeyCode::Down, KeyCode::Right, KeyCode::Enter, KeyCode::Tab, KeyCode::Char('/'),
                    KeyCode::Char('c'), KeyCode::Char('n'), KeyCode::End, KeyCode::PageDown]
                {
                    press(&mut app, code);
                }
                let _ = draw_app(&mut app, width, 24);
            }
        }
    }

    #[test]
    fn a_json_that_is_not_schema_1_shows_the_cause() {
        let mut app = app_with(r#"{"schema": 2, "message": {}}"#);
        let shown = text(&draw_app(&mut app, 104, 24));
        assert!(shown.contains("schema 2"), "{shown}");
        assert!(shown.contains("cannot be shown"), "{shown}");
    }

    #[test]
    fn a_missing_contract_folder_does_not_hide_the_message() {
        let mut app = app_with(RUNS);
        let bare = Arc::new(Contract {
            looked: Err(vec![PathBuf::from("/nowhere")]),
            descriptors: Descriptors::default(),
            proto: ProtoDoc::embedded().unwrap(),
            problems: vec!["contract/ not found: set NODO_CONTRACT_DIR to the folder of the contract".to_string()],
        });
        let mut message = parse(RUNS).unwrap();
        message.places.iter_mut().for_each(|p| p.in_bibliography = None);
        message.message["api"]["slot"][0]["policies"][0]["descriptor"]["prose"] = Value::Null;
        app.service_message.loaded = Some(Loaded { service_id: "x".into(), message: Ok(message), contract: bare });
        select(&mut app, "api.slot[0].policies[0]");
        let shown = text(&draw_app(&mut app, 104, 50));
        assert!(shown.contains("not found"), "the prose: {shown}");
        select(&mut app, "");
        let shown = text(&draw_app(&mut app, 104, 50));
        assert!(shown.contains("contract/ not found"), "{shown}");
    }

    #[test]
    fn the_cause_of_a_failed_command_is_the_error_of_its_json_or_its_last_line() {
        assert_eq!(command_error("{\"error\": \"no such service\"}\n", ""), "no such service");
        assert_eq!(command_error("", "trace\nValueError: bad\n"), "ValueError: bad");
        assert_eq!(command_error("only stdout\n", "  \n"), "only stdout");
        assert_eq!(command_error("", ""), "no message");
    }

    // -- the mouse -----------------------------------------------------------

    #[test]
    fn the_wheel_acts_on_the_pane_under_the_pointer() {
        let mut app = app_with(RUNS);
        let _ = draw_app(&mut app, 104, 24);
        let tree = app.service_message.tree_area;
        let detail = app.service_message.detail_area;
        assert!(!tree.is_empty() && !detail.is_empty());
        mouse(&mut app, MouseEventKind::ScrollDown, tree.x + 2, tree.y + 2);
        assert_eq!(app.service_message.selected, "schema");
        mouse(&mut app, MouseEventKind::ScrollUp, tree.x + 2, tree.y + 2);
        assert_eq!(app.service_message.selected, "");
        select(&mut app, "container.architecture");
        let _ = draw_app(&mut app, 104, 24);
        mouse(&mut app, MouseEventKind::ScrollDown, detail.x + 2, detail.y + 2);
        assert_eq!(app.service_message.detail_scroll, 3);
        assert_eq!(app.service_message.selected, "container.architecture");
        // The wheel does not move the list of services behind the view.
        assert!(app.services.state.selected().is_some());
    }

    #[test]
    fn a_click_picks_a_tab_a_row_or_the_detail() {
        let mut app = app_with(RUNS);
        let _ = draw_app(&mut app, 104, 30);
        let (_, bibliography) = *app.service_message.tab_areas.iter().find(|(t, _)| *t == Tab::Bibliography).unwrap();
        mouse(&mut app, MouseEventKind::Down(MouseButton::Left), bibliography.x + 2, bibliography.y);
        assert_eq!(app.service_message.tab, Tab::Bibliography);
        let (_, message) = *app.service_message.tab_areas.iter().find(|(t, _)| *t == Tab::Message).unwrap();
        mouse(&mut app, MouseEventKind::Down(MouseButton::Left), message.x + 2, message.y);
        assert_eq!(app.service_message.tab, Tab::Message);
        let _ = draw_app(&mut app, 104, 30);
        let tree = app.service_message.tree_area;
        // The fourth row is `container`: a click selects it and closes it.
        let before = app.service_message.open_nodes.clone();
        mouse(&mut app, MouseEventKind::Down(MouseButton::Left), tree.x + 3, tree.y + 3);
        assert_eq!(app.service_message.selected, "container");
        assert_ne!(app.service_message.open_nodes, before);
        assert_eq!(app.service_message.open_nodes.get("container"), Some(&false));
        let detail = app.service_message.detail_area;
        mouse(&mut app, MouseEventKind::Down(MouseButton::Left), detail.x + 2, detail.y + 1);
        assert_eq!(app.service_message.focus, Focus::Detail);
        // A click on the tabs of the console leaves the view.
        mouse(&mut app, MouseEventKind::Down(MouseButton::Left), 2, 1);
        assert!(!app.service_message.open);
    }

    #[test]
    fn a_click_works_at_every_width() {
        for width in [60u16, 80, 104, 160] {
            let mut app = app_with(RUNS);
            let _ = draw_app(&mut app, width, 30);
            let tree = app.service_message.tree_area;
            mouse(&mut app, MouseEventKind::Down(MouseButton::Left), tree.x + 3, tree.y + 3);
            assert_eq!(app.service_message.selected, "container", "{width}");
        }
    }

    #[test]
    fn a_right_click_opens_the_menu_of_the_view_and_its_keys_are_in_the_footer() {
        let mut app = app_with(RUNS);
        let _ = draw_app(&mut app, 104, 30);
        let tree = app.service_message.tree_area;
        mouse(&mut app, MouseEventKind::Down(MouseButton::Right), tree.x + 3, tree.y + 3);
        assert_eq!(app.input_mode, crate::app::InputMode::ContextMenu);
        assert_eq!(app.service_message.selected, "container");
        let menu = app.context_menu.as_ref().unwrap();
        assert_eq!(menu.items, crate::context_menu::message_actions());
        let shown = text(&draw_app(&mut app, 104, 30));
        assert!(shown.contains("Copy the id"), "{shown}");
        // The first entry is Enter: it opens the node.
        mouse(&mut app, MouseEventKind::Down(MouseButton::Left), 0, 0);
        assert_eq!(app.input_mode, crate::app::InputMode::Normal);
        assert!(app.service_message.open, "a click outside the menu only closes it");
    }

    #[test]
    fn the_footer_of_the_view_fits_the_width_and_drops_whole_hints() {
        for width in [40u16, 60, 80, 104, 160] {
            let mut app = app_with(RUNS);
            let screen = draw_app(&mut app, width, 30);
            let footer = &screen[screen.len() - 2];
            assert!(footer.contains("move") || width < 20, "{width}: {footer}");
            if width >= 80 {
                assert!(footer.contains("Esc back"), "{width}: {footer}");
            }
            assert!(!footer.contains("m message"), "{footer}");
        }
        let mut app = services_app();
        app.services.next();
        let footer = text(&draw_app(&mut app, 160, 30));
        assert!(footer.contains("m message"), "the footer of SERVICES shows m: {footer}");
    }
}
