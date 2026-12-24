//! The state of the browser and its keys. It has no drawing code.
//!
//! The TUI keeps this kind of state in `OfferState` (`src/commands/tui/src/offer.rs`):
//! a selected row, a focus, a scroll, a history for "back". The shapes here follow it.
//! The code is new: the TUI state is tied to `App` and to `nodo offer --json`.

use crossterm::event::{
    KeyCode, KeyEvent, KeyEventKind, KeyModifiers, MouseButton, MouseEvent, MouseEventKind,
};
use descriptor_browser::{references, DescriptorFile, Descriptors};
use std::collections::{HashMap, HashSet};
use std::path::PathBuf;

/// Which pane has the keys.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Focus {
    List,
    Detail,
}

/// What the detail pane shows.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    /// Tags, prose, references and formal of the selected file.
    Detail,
    /// The closure of the files that the selected file names.
    Bibliography,
    /// The files that do not follow the format.
    Errors,
}

/// One row of the list.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Row {
    Folder {
        path: String,
        depth: usize,
        count: usize,
        open: bool,
        class: Option<String>,
    },
    File {
        idx: usize,
        depth: usize,
    },
}

/// An id named by the selected file, and the file that has it (if any).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Link {
    pub id: String,
    pub file: Option<usize>,
}

/// How many bytes of a document the detail pane shows.
pub const PREVIEW_BYTES: usize = 2048;

pub struct Browser {
    /// The `descriptors/` folder.
    pub root: PathBuf,
    pub desc: Descriptors,
    /// Lower case text of each file, for the filter.
    haystacks: Vec<String>,
    /// The indexes of the files, in tree order.
    order: Vec<usize>,
    closed: HashSet<String>,
    pub filter: String,
    pub editing: bool,
    pub rows: Vec<Row>,
    pub selected: usize,
    pub list_offset: usize,
    pub focus: Focus,
    pub mode: Mode,
    pub scroll: usize,
    pub link_sel: usize,
    /// True when the next draw must show the selected link.
    pub follow_link: bool,
    history: Vec<usize>,
    pub status: String,
    pub quit: bool,
    /// Set by the draw code: the inner height of each pane.
    pub list_height: usize,
    pub detail_height: usize,
    /// Set by the draw code: the inner area of the detail pane as (x, y, width, height).
    pub detail_area: (u16, u16, u16, u16),
    /// Set by the draw code: the line of the detail text that holds each link, in order.
    pub link_rows: Vec<usize>,
}

/// The bytes of a file that name other files. For a document it is the id of the stone at
/// its end: the rest of a document is not a formal.
pub fn own_formal(file: &DescriptorFile) -> &[u8] {
    if file.is_document() {
        trailer(file.formal.end()).unwrap_or(&[])
    } else {
        file.formal.text()
    }
}

/// The id at the end of a document: the reference to its stone (rule 3.13), read by its
/// fixed length.
pub fn trailer(formal: &[u8]) -> Option<&[u8]> {
    let id = &formal[formal.len().checked_sub(129)?..];
    let hex = |b: &u8| b.is_ascii_digit() || (b'a'..=b'f').contains(b);
    (id[64] == b':' && id[..64].iter().all(hex) && id[65..].iter().all(hex)).then_some(id)
}

fn haystack(file: &DescriptorFile) -> String {
    // A document can be very big: only its start is searched.
    let start = file.formal.start();
    let cut = if file.is_document() {
        &start[..start.len().min(PREVIEW_BYTES * 2)]
    } else {
        start
    };
    format!(
        "{}\n{}\n{}\n{}\n{}",
        file.rel,
        file.id,
        file.tags.join(" "),
        file.prose,
        String::from_utf8_lossy(cut)
    )
    .to_lowercase()
}

fn tree_key(rel: &str) -> Vec<String> {
    // Sub-folders before the files of a folder.
    let mut parts: Vec<String> = rel.split('/').map(str::to_string).collect();
    if let Some(last) = parts.pop() {
        parts.push(format!("\u{10ffff}{last}"));
    }
    parts
}

impl Browser {
    pub fn new(root: PathBuf, desc: Descriptors) -> Browser {
        let mut order: Vec<usize> = (0..desc.files.len()).collect();
        order.sort_by_key(|at| tree_key(&desc.files[*at].rel));
        let haystacks = desc.files.iter().map(haystack).collect();
        let mut browser = Browser {
            root,
            desc,
            haystacks,
            order,
            closed: HashSet::new(),
            filter: String::new(),
            editing: false,
            rows: Vec::new(),
            selected: 0,
            list_offset: 0,
            focus: Focus::List,
            mode: Mode::Detail,
            scroll: 0,
            link_sel: 0,
            follow_link: false,
            detail_area: (0, 0, 0, 0),
            link_rows: Vec::new(),
            history: Vec::new(),
            status: String::new(),
            quit: false,
            list_height: 20,
            detail_height: 20,
        };
        browser.rows = browser.build_rows();
        browser
    }

    /// Reads the folder again. The filter stays.
    pub fn reload(&mut self) {
        let keep = self
            .current_file()
            .map(|at| self.desc.files[at].rel.clone());
        let fresh = Browser::new(self.root.clone(), Descriptors::load(&self.root));
        self.desc = fresh.desc;
        self.haystacks = fresh.haystacks;
        self.order = fresh.order;
        self.history.clear();
        self.rows = self.build_rows();
        self.selected = 0;
        if let Some(at) = keep.and_then(|rel| self.desc.by_rel(&rel)) {
            self.select_file(at);
        }
        self.status = format!(
            "reloaded: {} files, {} with errors",
            self.desc.files.len(),
            self.desc.errors.len()
        );
    }

    fn matches(&self, at: usize) -> bool {
        let query = self.filter.to_lowercase();
        query
            .split_whitespace()
            .all(|word| self.haystacks[at].contains(word))
    }

    fn build_rows(&self) -> Vec<Row> {
        if !self.filter.trim().is_empty() {
            return self
                .order
                .iter()
                .copied()
                .filter(|at| self.matches(*at))
                .map(|idx| Row::File { idx, depth: 0 })
                .collect();
        }
        let mut counts: HashMap<String, usize> = HashMap::new();
        for file in &self.desc.files {
            let segs: Vec<&str> = file.rel.split('/').collect();
            for end in 1..segs.len() {
                *counts.entry(segs[..end].join("/")).or_default() += 1;
            }
        }
        let mut emitted = HashSet::new();
        let mut rows = Vec::new();
        for &idx in &self.order {
            let file = &self.desc.files[idx];
            let segs: Vec<&str> = file.rel.split('/').collect();
            let dirs = &segs[..segs.len() - 1];
            let mut hidden = false;
            for depth in 0..dirs.len() {
                let path = dirs[..=depth].join("/");
                let open = !self.closed.contains(&path);
                if emitted.insert(path.clone()) {
                    rows.push(Row::Folder {
                        count: counts.get(&path).copied().unwrap_or(0),
                        class: file.class.clone(),
                        path,
                        depth,
                        open,
                    });
                }
                if !open {
                    hidden = true;
                    break;
                }
            }
            if !hidden {
                rows.push(Row::File {
                    idx,
                    depth: dirs.len(),
                });
            }
        }
        rows
    }

    /// The file of the selected row.
    pub fn current_file(&self) -> Option<usize> {
        match self.rows.get(self.selected)? {
            Row::File { idx, .. } => Some(*idx),
            Row::Folder { .. } => None,
        }
    }

    /// The ids that the selected file names (or its bibliography, in that mode).
    pub fn links(&self) -> Vec<Link> {
        let Some(at) = self.current_file() else {
            return Vec::new();
        };
        let own = own_formal(&self.desc.files[at]);
        if self.mode == Mode::Bibliography {
            let entries = self
                .desc
                .bibliography(&[own], false)
                .unwrap_or_default();
            return entries
                .into_iter()
                .map(|e| Link {
                    id: e.id,
                    file: Some(e.file),
                })
                .collect();
        }
        references(own)
            .into_iter()
            .map(|id| Link {
                file: self.desc.find(&id),
                id,
            })
            .collect()
    }

    fn reset_detail(&mut self) {
        self.scroll = 0;
        self.link_sel = 0;
        self.follow_link = false;
    }

    /// Selects the row of a file. It opens its folders and clears a filter that hides it.
    pub fn select_file(&mut self, at: usize) {
        let rel = &self.desc.files[at].rel;
        let segs: Vec<&str> = rel.split('/').collect();
        for end in 1..segs.len() {
            self.closed.remove(&segs[..end].join("/"));
        }
        if !self.matches(at) {
            self.filter.clear();
        }
        self.rows = self.build_rows();
        self.selected = self
            .rows
            .iter()
            .position(|row| matches!(row, Row::File { idx, .. } if *idx == at))
            .unwrap_or(0);
        self.reset_detail();
    }

    fn move_selection(&mut self, delta: isize) {
        if self.rows.is_empty() {
            return;
        }
        let last = self.rows.len() as isize - 1;
        let next = (self.selected as isize + delta).clamp(0, last) as usize;
        if next != self.selected {
            self.selected = next;
            self.reset_detail();
        }
    }

    fn step_link(&mut self, delta: isize) {
        let count = self.links().len();
        if count == 0 {
            self.status = "no reference to select".into();
            return;
        }
        self.link_sel = (self.link_sel as isize + delta).rem_euclid(count as isize) as usize;
        self.follow_link = true;
    }

    /// The mouse. A click on a link of the detail pane selects it (Enter then follows it).
    /// The wheel scrolls the detail pane when the pointer is over it.
    pub fn mouse(&mut self, event: MouseEvent) {
        let (x, y, w, h) = self.detail_area;
        let inside = event.column >= x
            && event.column < x.saturating_add(w)
            && event.row >= y
            && event.row < y.saturating_add(h);
        if !inside {
            return;
        }
        match event.kind {
            MouseEventKind::Down(MouseButton::Left) => {
                let line = self.scroll + (event.row - y) as usize;
                if let Some(at) = self.link_rows.iter().position(|row| *row == line) {
                    self.link_sel = at;
                    self.focus = Focus::Detail;
                    self.status.clear();
                }
            }
            MouseEventKind::ScrollUp => self.scroll_by(-3),
            MouseEventKind::ScrollDown => self.scroll_by(3),
            _ => {}
        }
    }

    /// Goes to the file of the selected link.
    pub fn follow(&mut self) {
        let links = self.links();
        let Some(link) = links.get(self.link_sel) else {
            self.status = "no reference to follow".into();
            return;
        };
        let Some(target) = link.file else {
            self.status = format!("no file has the id {}", link.id);
            return;
        };
        if let Some(from) = self.current_file() {
            self.history.push(from);
        }
        self.mode = Mode::Detail;
        self.select_file(target);
        self.status = format!("followed to {}", self.desc.files[target].rel_name());
    }

    pub fn back(&mut self) {
        match self.history.pop() {
            Some(at) => {
                self.mode = Mode::Detail;
                self.select_file(at);
            }
            None => self.status = "nothing to go back to".into(),
        }
    }

    fn toggle_folder(&mut self, open: bool) {
        let Some(Row::Folder { path, .. }) = self.rows.get(self.selected).cloned() else {
            return;
        };
        if open {
            self.closed.remove(&path);
        } else {
            self.closed.insert(path.clone());
        }
        self.rows = self.build_rows();
        self.selected = self
            .rows
            .iter()
            .position(|row| matches!(row, Row::Folder { path: p, .. } if *p == path))
            .unwrap_or(0);
    }

    fn go_parent(&mut self) {
        let depth = match self.rows.get(self.selected) {
            Some(Row::File { depth, .. }) | Some(Row::Folder { depth, .. }) => *depth,
            None => return,
        };
        if depth == 0 {
            return;
        }
        let parent = (0..self.selected)
            .rev()
            .find(|at| matches!(&self.rows[*at], Row::Folder { depth: d, .. } if *d + 1 == depth));
        if let Some(at) = parent {
            self.selected = at;
            self.reset_detail();
        }
    }

    /// The number of lines the detail pane would need is only known to the draw code:
    /// it sets `scroll` with a limit. Here a big step is enough.
    fn scroll_by(&mut self, delta: isize) {
        self.scroll = (self.scroll as isize + delta).max(0) as usize;
    }

    /// Up or Down in the detail pane. While the selected reference is on the screen, the
    /// arrows move the selection (down: to the next reference, up: to the previous one).
    /// At the last reference (going down), at the first one (going up), or when the
    /// selected reference is out of the screen, they scroll the page by one line. So the
    /// page starts to move when the selection has no more to do.
    fn detail_step(&mut self, delta: isize) {
        let count = self.links().len();
        let visible = self.link_rows.get(self.link_sel).is_some_and(|row| {
            *row >= self.scroll && *row < self.scroll + self.detail_height.max(1)
        });
        if visible {
            if delta > 0 && self.link_sel + 1 < count {
                self.link_sel += 1;
                self.follow_link = true;
                return;
            }
            if delta < 0 && self.link_sel > 0 {
                self.link_sel -= 1;
                self.follow_link = true;
                return;
            }
        }
        self.scroll_by(delta);
    }

    fn page(&self) -> isize {
        let height = if self.focus == Focus::List {
            self.list_height
        } else {
            self.detail_height
        };
        height.saturating_sub(1).max(1) as isize
    }

    /// Handles one key.
    pub fn key(&mut self, key: KeyEvent) {
        if key.kind == KeyEventKind::Release {
            return;
        }
        self.status.clear();
        if key.modifiers.contains(KeyModifiers::CONTROL) && key.code == KeyCode::Char('c') {
            self.quit = true;
            return;
        }
        if self.editing {
            self.edit_key(key.code);
            return;
        }
        let code = key.code;
        let vertical = |s: &mut Browser, delta: isize| {
            if s.focus == Focus::List {
                s.move_selection(delta);
            } else if s.mode == Mode::Bibliography {
                s.step_link(delta.signum());
            } else {
                s.detail_step(delta);
            }
        };
        match code {
            KeyCode::Char('q') => self.quit = true,
            KeyCode::Char('/') => {
                self.editing = true;
                self.focus = Focus::List;
            }
            KeyCode::Esc => {
                if self.mode != Mode::Detail {
                    self.mode = Mode::Detail;
                    self.reset_detail();
                } else if self.focus == Focus::Detail {
                    self.focus = Focus::List;
                } else if !self.filter.is_empty() {
                    self.set_filter(String::new());
                }
            }
            KeyCode::Up | KeyCode::Char('k') => vertical(self, -1),
            KeyCode::Down | KeyCode::Char('j') => vertical(self, 1),
            KeyCode::PageUp => {
                let page = self.page();
                if self.focus == Focus::List {
                    self.move_selection(-page);
                } else {
                    self.scroll_by(-page);
                }
            }
            KeyCode::PageDown => {
                let page = self.page();
                if self.focus == Focus::List {
                    self.move_selection(page);
                } else {
                    self.scroll_by(page);
                }
            }
            KeyCode::Home | KeyCode::Char('g') => {
                if self.focus == Focus::List {
                    self.move_selection(-(self.rows.len() as isize));
                } else {
                    self.scroll = 0;
                }
            }
            KeyCode::End | KeyCode::Char('G') => {
                if self.focus == Focus::List {
                    self.move_selection(self.rows.len() as isize);
                } else {
                    self.scroll = usize::MAX / 2;
                }
            }
            KeyCode::Tab => {
                self.focus = match self.focus {
                    Focus::List => Focus::Detail,
                    Focus::Detail => Focus::List,
                }
            }
            KeyCode::Right | KeyCode::Char('l') | KeyCode::Enter => match self.focus {
                Focus::List => match self.rows.get(self.selected) {
                    Some(Row::Folder { open, .. }) => {
                        let open = !*open;
                        self.toggle_folder(open);
                    }
                    Some(Row::File { .. }) => self.focus = Focus::Detail,
                    None => {}
                },
                Focus::Detail if code == KeyCode::Enter => self.follow(),
                Focus::Detail => {}
            },
            KeyCode::Left | KeyCode::Char('h') => match self.focus {
                Focus::Detail => self.focus = Focus::List,
                Focus::List => match self.rows.get(self.selected) {
                    Some(Row::Folder { open: true, .. }) => self.toggle_folder(false),
                    _ => self.go_parent(),
                },
            },
            KeyCode::Char('f') => self.follow(),
            KeyCode::Char('n') => self.step_link(1),
            KeyCode::Char('N') | KeyCode::Char('p') => self.step_link(-1),
            KeyCode::Backspace => self.back(),
            KeyCode::Char('b') => {
                self.mode = if self.mode == Mode::Bibliography {
                    Mode::Detail
                } else {
                    Mode::Bibliography
                };
                self.reset_detail();
            }
            KeyCode::Char('e') => {
                self.mode = if self.mode == Mode::Errors {
                    Mode::Detail
                } else {
                    Mode::Errors
                };
                self.reset_detail();
            }
            KeyCode::Char('r') => self.reload(),
            _ => {}
        }
    }

    fn set_filter(&mut self, text: String) {
        let keep = self.current_file();
        self.filter = text;
        self.rows = self.build_rows();
        self.selected = keep
            .and_then(|at| {
                self.rows
                    .iter()
                    .position(|row| matches!(row, Row::File { idx, .. } if *idx == at))
            })
            .unwrap_or(0);
        self.reset_detail();
    }

    fn edit_key(&mut self, code: KeyCode) {
        match code {
            KeyCode::Enter => self.editing = false,
            KeyCode::Esc => {
                self.editing = false;
                self.set_filter(String::new());
            }
            KeyCode::Backspace => {
                let mut text = self.filter.clone();
                text.pop();
                self.set_filter(text);
            }
            KeyCode::Char(c) => {
                let mut text = self.filter.clone();
                text.push(c);
                self.set_filter(text);
            }
            _ => {}
        }
    }
}
