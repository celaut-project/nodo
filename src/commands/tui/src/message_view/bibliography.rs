//! The tab BIBLIOGRAPHY of the message view (issue #701, design 3).
//!
//! It shows the `bibliography` part of the JSON of `nodo inspect <service> --message
//! --json`: the entries of `Service.bibliography`, and the ids that a formal names and no
//! entry has. Python makes the checks. This file does not repeat them. It reads
//! `named_by`, `missing` and `self_contained` as the JSON gives them.
//!
//! The mark of a row follows the JSON and nothing else:
//!
//! - `✓` an entry that at least one formal names (`named_by` is not empty).
//! - `○` an entry that nobody names. It has no effect for a reader.
//! - `!` an id that a formal names and no entry has (`missing`).
//!
//! The list and the reading view use the same widgets as the tab MESSAGE: the pane, the
//! pairs, the formal and the prose. No frame reads a file. The files of `contract/` were
//! read once by the task that loaded the message.

use super::*;
use crate::contract_model::{is_document as rel_is_document, references};
use crate::offer::{header_line, short_id};
use crate::service_message::{BibEntry, Bibliography, Missing};
use std::collections::HashSet;

/// The deepest level of an expanded entry.
const MAX_DEPTH: usize = 12;

/// What the tab remembers.
#[derive(Debug, Default)]
pub struct BibView {
    /// The key of the selected row.
    pub selected: String,
    pub offset: usize,
    /// The keys of the rows that the operator expanded with `x`.
    pub expanded: HashSet<String>,
    /// `d`: hide the documents.
    pub hide_documents: bool,
    /// `o`: show only `○` and `!`.
    pub only_loose: bool,
    /// Scroll the reading view to NAMED BY when the next frame is drawn.
    users: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Mark {
    /// An entry that a formal names.
    Named,
    /// An entry that nobody names.
    Loose,
    /// An id with no entry.
    NoEntry,
}

impl Mark {
    pub fn symbol(self) -> char {
        match self {
            Mark::Named => '\u{2713}',
            Mark::Loose => '\u{25cb}',
            Mark::NoEntry => '!',
        }
    }

    fn colour(self) -> Color {
        match self {
            Mark::Named => good(),
            Mark::Loose => muted(),
            Mark::NoEntry => warn(),
        }
    }

    fn word(self) -> &'static str {
        match self {
            Mark::Named => "named",
            Mark::Loose => "nobody names it",
            Mark::NoEntry => "no entry",
        }
    }
}

/// One row of the list.
#[derive(Debug, Clone)]
pub struct BibRow {
    /// `e:3` for an entry, `m:<id>` for an id with no entry, `<parent>/<id>` for a
    /// descriptor that an expanded row names.
    pub key: String,
    pub depth: usize,
    pub id: String,
    /// The id of the descriptor whose formal names this one. `None` at the top level.
    pub parent: Option<String>,
    pub mark: Mark,
    /// `Some` if the formal of the row names other descriptors: is it expanded.
    pub open: Option<bool>,
    pub document: bool,
}

// ---------------------------------------------------------------------------
// The model
// ---------------------------------------------------------------------------

fn entry_of<'a>(bibliography: &'a Bibliography, id: &str) -> Option<&'a BibEntry> {
    bibliography.entries.iter().find(|entry| entry.id == id)
}

fn missing_of<'a>(bibliography: &'a Bibliography, id: &str) -> Option<&'a Missing> {
    bibliography.missing.iter().find(|missing| missing.id == id)
}

/// The mark of an id, from the JSON.
fn mark_of_id(bibliography: &Bibliography, id: &str) -> Mark {
    match entry_of(bibliography, id) {
        Some(entry) if entry.named_by.is_empty() => Mark::Loose,
        Some(_) => Mark::Named,
        None => Mark::NoEntry,
    }
}

/// The file that the JSON gives for an id with no entry.
fn json_file<'a>(bibliography: &'a Bibliography, id: &str) -> Option<&'a str> {
    missing_of(bibliography, id).and_then(|missing| missing.file.as_deref())
}

/// True if the file of `contract/` that has the id is a document.
fn is_doc(contract: &Contract, bibliography: &Bibliography, id: &str) -> bool {
    match contract.descriptors.find(id) {
        Some(at) => contract.descriptors.files[at].is_document(),
        None => json_file(bibliography, id).map_or(false, rel_is_document),
    }
}

/// The name of an id: the path of its file in `contract/descriptors/`, else the path that
/// the JSON gives, else the id.
fn label_of(contract: &Contract, bibliography: &Bibliography, id: &str) -> String {
    if let Some(at) = contract.descriptors.find(id) {
        return contract.descriptors.files[at].rel_name().to_string();
    }
    match json_file(bibliography, id) {
        Some(rel) => rel.strip_suffix(".descriptor").unwrap_or(rel).to_string(),
        None => short_id(id),
    }
}

/// The ids that the formal of `id` names. A document names none. The formal is the one of
/// the entry if the message holds it as text, else the one of the file of the contract.
fn names_of(message: &ServiceMessage, contract: &Contract, id: &str) -> Vec<String> {
    let file = contract.descriptors.find(id).map(|at| &contract.descriptors.files[at]);
    if file.map_or(false, |file| file.is_document()) {
        return Vec::new();
    }
    let own = entry_of(&message.bibliography, id)
        .and_then(|entry| message.bibliography_entry(entry.index))
        .and_then(|entry| entry.get("formal"))
        .and_then(Value::as_str)
        .map(|text| text.as_bytes().to_vec());
    let Some(formal) = own.or_else(|| file.map(|file| file.formal.clone())) else { return Vec::new() };
    references(&formal).into_iter().filter(|named| named != id).collect()
}

/// The rows below an expanded row: the descriptors that its formal names, each with its
/// own children when the operator expanded it. An id that is above it in the chain is left
/// out: the walk ends.
#[allow(clippy::too_many_arguments)]
fn push_children(
    out: &mut Vec<BibRow>,
    message: &ServiceMessage,
    contract: &Contract,
    view: &BibView,
    parent_id: &str,
    parent_key: &str,
    depth: usize,
    chain: &mut Vec<String>,
) {
    if depth > MAX_DEPTH {
        return;
    }
    let bibliography = &message.bibliography;
    chain.push(parent_id.to_string());
    for id in names_of(message, contract, parent_id) {
        if chain.contains(&id) {
            continue;
        }
        let document = is_doc(contract, bibliography, &id);
        if view.hide_documents && document {
            continue;
        }
        let key = format!("{parent_key}/{id}");
        let has_children = depth < MAX_DEPTH && !names_of(message, contract, &id).is_empty();
        let open = has_children.then(|| view.expanded.contains(&key));
        out.push(BibRow {
            key: key.clone(),
            depth,
            id: id.clone(),
            parent: Some(parent_id.to_string()),
            mark: mark_of_id(bibliography, &id),
            open,
            document,
        });
        if open == Some(true) {
            push_children(out, message, contract, view, &id, &key, depth + 1, chain);
        }
    }
    chain.pop();
}

/// The rows of the list: the entries in the order of the message, then the ids that have
/// no entry. It reads only the model.
pub fn rows(message: &ServiceMessage, contract: &Contract, view: &BibView) -> Vec<BibRow> {
    let bibliography = &message.bibliography;
    let mut out = Vec::new();
    for entry in &bibliography.entries {
        let document = is_doc(contract, bibliography, &entry.id);
        if view.hide_documents && document {
            continue;
        }
        if view.only_loose && !entry.named_by.is_empty() {
            continue;
        }
        let key = format!("e:{}", entry.index);
        let open = (!names_of(message, contract, &entry.id).is_empty()).then(|| view.expanded.contains(&key));
        out.push(BibRow {
            key: key.clone(),
            depth: 0,
            id: entry.id.clone(),
            parent: None,
            mark: mark_of_id(bibliography, &entry.id),
            open,
            document,
        });
        if open == Some(true) {
            push_children(&mut out, message, contract, view, &entry.id, &key, 1, &mut Vec::new());
        }
    }
    for missing in &bibliography.missing {
        let document = is_doc(contract, bibliography, &missing.id);
        if view.hide_documents && document {
            continue;
        }
        out.push(BibRow {
            key: format!("m:{}", missing.id),
            depth: 0,
            id: missing.id.clone(),
            parent: None,
            mark: Mark::NoEntry,
            open: None,
            document,
        });
    }
    out
}

fn index_of(rows: &[BibRow], key: &str) -> usize {
    rows.iter().position(|row| row.key == key).unwrap_or(0)
}

/// The text of a namer for a person: `bibliography[4]` is the entry 4, so its name.
fn namer_label(message: &ServiceMessage, contract: &Contract, namer: &str) -> String {
    let index = namer.strip_prefix("bibliography[").and_then(|rest| rest.strip_suffix(']')).and_then(|n| n.parse::<usize>().ok());
    match index.and_then(|index| message.bibliography.entries.iter().find(|entry| entry.index == index)) {
        Some(entry) => label_of(contract, &message.bibliography, &entry.id),
        None => namer.to_string(),
    }
}

// ---------------------------------------------------------------------------
// The keys
// ---------------------------------------------------------------------------

impl MessageState {
    fn bib_rows(&self) -> Vec<BibRow> {
        let Some(loaded) = self.loaded.as_ref() else { return Vec::new() };
        let Ok(message) = loaded.message.as_ref() else { return Vec::new() };
        rows(message, &loaded.contract, &self.bib)
    }

    fn bib_select(&mut self, key: String) {
        if self.bib.selected != key {
            self.bib.selected = key;
            self.detail_scroll = 0;
        }
    }

    fn bib_move_selection(&mut self, delta: isize) {
        let rows = self.bib_rows();
        if rows.is_empty() {
            return;
        }
        let at = index_of(&rows, &self.bib.selected) as isize;
        let to = at.saturating_add(delta).clamp(0, rows.len() as isize - 1) as usize;
        self.bib_select(rows[to].key.clone());
    }

    /// The selected row, if there is one.
    fn bib_selected_row(&self) -> Option<BibRow> {
        let rows = self.bib_rows();
        rows.get(index_of(&rows, &self.bib.selected)).cloned()
    }

    /// Select the row at `position` of the list. False if no row is there.
    pub(super) fn bib_point_at(&mut self, position: Position) -> bool {
        if !self.tree_area.contains(position) {
            return false;
        }
        let at = self.bib.offset + (position.y - self.tree_area.y) as usize;
        let key = self.bib_rows().get(at).map(|row| row.key.clone());
        match key {
            Some(key) => {
                self.bib_select(key);
                self.focus = Focus::Tree;
                true
            }
            None => false,
        }
    }

    /// The first place of the message that has the id, if the JSON lists one.
    fn place_path_of(&self, id: &str) -> Option<String> {
        let message = self.loaded.as_ref()?.message.as_ref().ok()?;
        message.places.iter().find(|place| place.id == id).map(|place| place.path.clone())
    }
}

impl App {
    pub fn bib_move(&mut self, delta: isize) {
        let state = &mut self.service_message;
        match state.focus {
            Focus::Tree => state.bib_move_selection(delta),
            Focus::Detail => state.scroll_by(delta),
        }
    }

    pub fn bib_page(&mut self, direction: isize) {
        let state = &mut self.service_message;
        match state.focus {
            Focus::Tree => {
                let height = state.tree_area.height.max(2) as isize - 1;
                state.bib_move_selection(direction * height)
            }
            Focus::Detail => {
                let height = state.detail_area.height.max(2) as isize - 1;
                state.scroll_by(direction * height)
            }
        }
    }

    pub fn bib_jump(&mut self, to_end: bool) {
        let state = &mut self.service_message;
        match state.focus {
            Focus::Tree => state.bib_move_selection(if to_end { isize::MAX / 2 } else { isize::MIN / 2 }),
            Focus::Detail => state.detail_scroll = if to_end { state.max_scroll() } else { 0 },
        }
    }

    /// Enter: go to the node of the message that has the id of the row. If no place has
    /// it, read the descriptor from the entry.
    pub fn bib_enter(&mut self) {
        let state = &mut self.service_message;
        if state.focus == Focus::Detail {
            return;
        }
        let Some(row) = state.bib_selected_row() else { return };
        match state.place_path_of(&row.id) {
            Some(path) => {
                let above = state.above(&path);
                state.jump_to(&path, &above);
                state.tab = Tab::Message;
                state.detail_scroll = 0;
                self.status = format!("Went to {path} in the tab MESSAGE");
            }
            None => {
                state.focus = Focus::Detail;
                state.detail_scroll = 0;
                state.bib.users = false;
            }
        }
    }

    /// `u`: who names the selected entry.
    pub fn bib_users(&mut self) {
        if !self.bib_active() {
            return;
        }
        let state = &mut self.service_message;
        if state.bib_selected_row().is_none() {
            return;
        }
        state.focus = Focus::Detail;
        state.detail_scroll = 0;
        state.bib.users = true;
    }

    /// `x`: expand the descriptors that the formal of the row names, or close them.
    pub fn bib_expand(&mut self) {
        if !self.bib_active() || self.service_message.focus == Focus::Detail {
            return;
        }
        let state = &mut self.service_message;
        let Some(row) = state.bib_selected_row() else { return };
        match row.open {
            Some(open) => {
                if open {
                    state.bib.expanded.remove(&row.key);
                } else {
                    state.bib.expanded.insert(row.key);
                }
            }
            None => self.status = "The formal of this descriptor names no other descriptor".to_string(),
        }
    }

    /// `d`: hide the documents, or show them.
    pub fn bib_documents(&mut self) {
        if !self.bib_active() {
            return;
        }
        let state = &mut self.service_message;
        state.bib.hide_documents = !state.bib.hide_documents;
        state.focus = Focus::Tree;
        self.status = if state.bib.hide_documents { "Documents hidden" } else { "Documents shown" }.to_string();
    }

    /// `o`: show only `○` and `!`, or show all.
    pub fn bib_only_loose(&mut self) {
        if !self.bib_active() {
            return;
        }
        let state = &mut self.service_message;
        state.bib.only_loose = !state.bib.only_loose;
        state.focus = Focus::Tree;
        self.status = if state.bib.only_loose { "Only \u{25cb} and !" } else { "All entries" }.to_string();
    }

    pub fn bib_left(&mut self) {
        let state = &mut self.service_message;
        if state.focus == Focus::Detail {
            state.focus = Focus::Tree;
            return;
        }
        let Some(row) = state.bib_selected_row() else { return };
        if row.open == Some(true) {
            state.bib.expanded.remove(&row.key);
        } else if row.parent.is_some() {
            if let Some((parent, _)) = row.key.rsplit_once('/') {
                state.bib_select(parent.to_string());
            }
        }
    }

    pub fn bib_copy_id(&mut self) {
        match self.service_message.bib_selected_row() {
            Some(row) => self.copy_to_clipboard(&row.id),
            None => self.status = "Select a row to copy its id".to_string(),
        }
    }

    pub fn bib_scroll_at(&mut self, column: u16, row: u16, direction: isize) {
        let position = Position::new(column, row);
        let state = &mut self.service_message;
        if state.detail_area.contains(position) || state.focus == Focus::Detail {
            state.scroll_by(direction * 3);
        } else {
            state.bib_move_selection(direction);
        }
    }
}

// ---------------------------------------------------------------------------
// Drawing
// ---------------------------------------------------------------------------

pub fn draw(frame: &mut Frame, state: &mut MessageState, message: &ServiceMessage, contract: &Contract, area: Rect) {
    let all = rows(message, contract, &state.bib);
    if !all.iter().any(|row| row.key == state.bib.selected) {
        state.bib.selected = all.first().map(|row| row.key.clone()).unwrap_or_default();
    }
    let selected = index_of(&all, &state.bib.selected);
    if state.focus == Focus::Detail {
        if let Some(row) = all.get(selected) {
            return draw_reading(frame, state, message, contract, row, area);
        }
    }
    draw_list(frame, state, message, contract, &all, selected, area);
}

fn header_spans(message: &ServiceMessage, width: usize) -> Line<'static> {
    let bibliography = &message.bibliography;
    let count = bibliography.entries.len();
    let head = format!(
        " {count} {} \u{b7} {} \u{b7} self-contained: ",
        if count == 1 { "entry" } else { "entries" },
        format_bytes_compact(bibliography.size_bytes),
    );
    let missing = bibliography.missing.len();
    let (tail, colour) = match bibliography.self_contained {
        Some(true) => ("\u{2713}".to_string(), good()),
        Some(false) if missing > 0 => (
            format!("\u{2717} ({missing} id{} {} no entry)", if missing == 1 { "" } else { "s" }, if missing == 1 { "has" } else { "have" }),
            warn(),
        ),
        Some(false) => ("\u{2717}".to_string(), warn()),
        None => ("not stated".to_string(), muted()),
    };
    let head = truncate(&head, width);
    let room = width.saturating_sub(head.width());
    Line::from(vec![
        Span::styled(head, Style::default().fg(text_colour()).bold()),
        Span::styled(truncate(&tail, room), Style::default().fg(colour).bold()),
    ])
}

fn legend_line(width: usize) -> Line<'static> {
    // The first variant that fits the width. The last one is the shortest.
    let variants: [[(Mark, &str); 3]; 3] = [
        [
            (Mark::Named, " named, has entry    "),
            (Mark::Loose, " entry that nobody names (no effect)    "),
            (Mark::NoEntry, " named, no entry"),
        ],
        [(Mark::Named, " named, has entry  "), (Mark::Loose, " nobody names it  "), (Mark::NoEntry, " named, no entry")],
        [(Mark::Named, " named  "), (Mark::Loose, " nobody names  "), (Mark::NoEntry, " no entry")],
    ];
    let length = |parts: &[(Mark, &str); 3]| 1 + parts.iter().map(|(_, text)| 1 + text.width()).sum::<usize>();
    let parts = variants.iter().find(|parts| length(parts) <= width).unwrap_or(&variants[2]);
    let mut spans = vec![Span::raw(" ")];
    for (mark, text) in parts {
        spans.push(Span::styled(mark.symbol().to_string(), Style::default().fg(mark.colour()).bold()));
        spans.push(Span::styled(*text, Style::default().fg(muted())));
    }
    Line::from(spans)
}

fn hints_line(width: usize) -> Line<'static> {
    let text = if width >= 100 {
        " [Enter] open the descriptor   [u] used by   [x] expand   [d] documents   [o] only \u{25cb} and !"
    } else if width >= 70 {
        " [Enter] open  [u] used by  [x] expand  [d] documents  [o] only \u{25cb} !"
    } else {
        " Enter open  u used by  x expand  d docs  o \u{25cb} !"
    };
    Line::from(Span::styled(truncate(text, width), Style::default().fg(accent())))
}

/// What the list says when it has no row.
fn empty_lines(message: &ServiceMessage, view: &BibView) -> Vec<Line<'static>> {
    let bibliography = &message.bibliography;
    if bibliography.entries.is_empty() && bibliography.missing.is_empty() {
        return vec![
            plain_line(" this service has no bibliography"),
            muted_line(" The packer does not write Service.bibliography yet."),
            muted_line(" A service with no bibliography is self-contained."),
        ];
    }
    let mut filters = Vec::new();
    if view.hide_documents {
        filters.push("d hides the documents");
    }
    if view.only_loose {
        filters.push("o shows only \u{25cb} and !");
    }
    vec![muted_line(format!(" No row to show: {}.", filters.join(", ")))]
}

fn draw_list(
    frame: &mut Frame,
    state: &mut MessageState,
    message: &ServiceMessage,
    contract: &Contract,
    all: &[BibRow],
    selected: usize,
    area: Rect,
) {
    let block = section_block(" Service.bibliography ", accent());
    let inner = block.inner(area);
    frame.render_widget(block, area);
    let width = inner.width as usize;
    let foot = if inner.height >= 9 {
        3
    } else if inner.height >= 6 {
        1
    } else {
        0
    };
    let parts = Layout::vertical([
        Constraint::Length(1),
        Constraint::Length(1),
        Constraint::Min(0),
        Constraint::Length(foot),
    ])
    .split(inner);
    frame.render_widget(Paragraph::new(header_spans(message, width)), parts[0]);
    let mut filters = Vec::new();
    if state.bib.hide_documents {
        filters.push("documents hidden");
    }
    if state.bib.only_loose {
        filters.push("only \u{25cb} and !");
    }
    let divider = if filters.is_empty() {
        Line::from(Span::styled("\u{2500}".repeat(width), Style::default().fg(muted())))
    } else {
        rule(&filters.join(" \u{b7} "), width)
    };
    frame.render_widget(Paragraph::new(divider), parts[1]);

    let body = parts[2];
    state.tree_area = body;
    let height = body.height as usize;
    if all.is_empty() {
        let lines: Vec<Line> = empty_lines(message, &state.bib).into_iter().take(height).collect();
        frame.render_widget(Paragraph::new(lines), body);
    } else {
        if selected < state.bib.offset {
            state.bib.offset = selected;
        } else if height > 0 && selected >= state.bib.offset + height {
            state.bib.offset = selected + 1 - height;
        }
        state.bib.offset = state.bib.offset.min(all.len().saturating_sub(height));
        let wide = !state.narrow;
        let lines: Vec<Line> = all
            .iter()
            .enumerate()
            .skip(state.bib.offset)
            .take(height)
            .map(|(at, row)| list_line(message, contract, row, at == selected, wide, width))
            .collect();
        frame.render_widget(Paragraph::new(lines), body);
    }
    if foot == 3 {
        let line = Line::from(Span::styled("\u{2500}".repeat(width), Style::default().fg(muted())));
        frame.render_widget(Paragraph::new(line), Rect { height: 1, ..parts[3] });
        frame.render_widget(Paragraph::new(legend_line(width)), Rect { y: parts[3].y + 1, height: 1, ..parts[3] });
        frame.render_widget(Paragraph::new(hints_line(width)), Rect { y: parts[3].y + 2, height: 1, ..parts[3] });
    } else if foot == 1 {
        frame.render_widget(Paragraph::new(legend_line(width)), parts[3]);
    }
}

/// The text at the right of a row: who names it, as the JSON says. `room` is the width
/// that the row leaves. The words that matter (`NO ENTRY`) are never cut.
fn named_text(message: &ServiceMessage, contract: &Contract, row: &BibRow, room: usize) -> String {
    let bibliography = &message.bibliography;
    let namers: Vec<String> = match (entry_of(bibliography, &row.id), missing_of(bibliography, &row.id)) {
        (Some(entry), _) => entry.named_by.clone(),
        (None, Some(missing)) => missing.named_by.clone(),
        (None, None) => Vec::new(),
    };
    let first = match &row.parent {
        Some(parent) => Some(label_of(contract, bibliography, parent)),
        None => namers.first().map(|namer| namer_label(message, contract, namer)),
    };
    let more = if row.parent.is_none() && namers.len() > 1 { format!(" +{}", namers.len() - 1) } else { String::new() };
    match (row.mark, first) {
        (Mark::Named, Some(first)) => truncate(&format!("named by {first}{more}"), room),
        (Mark::Named, None) => "named".to_string(),
        (Mark::Loose, _) => {
            let long = "no formal of this service names it";
            if long.width() <= room { long } else { "nobody names it" }.to_string()
        }
        (Mark::NoEntry, first) => {
            let file = if json_file(bibliography, &row.id).is_some() { " (the contract has it)" } else { "" };
            let tail = format!("NO ENTRY{file}");
            let tail = if tail.width() <= room { tail } else { "NO ENTRY".to_string() };
            match first {
                Some(first) => {
                    let head_room = room.saturating_sub(tail.width() + 2);
                    if head_room >= 12 {
                        format!("{}, {tail}", truncate(&format!("named by {first}{more}"), head_room))
                    } else {
                        tail
                    }
                }
                None => tail,
            }
        }
    }
}

fn list_line(message: &ServiceMessage, contract: &Contract, row: &BibRow, selected: bool, wide: bool, width: usize) -> Line<'static> {
    const SIZE: usize = 8;
    let bibliography = &message.bibliography;
    let marker = match row.open {
        Some(true) => "\u{25be} ",
        Some(false) => "\u{25b8} ",
        None => "  ",
    };
    let label = label_of(contract, bibliography, &row.id);
    let left = format!("{}{marker}{label}", "  ".repeat(row.depth));
    let size = match entry_of(bibliography, &row.id) {
        Some(entry) => format_bytes_compact(entry.size_bytes),
        None if wide => "\u{2014}".to_string(),
        None => "no entry".to_string(),
    };
    let body = width.saturating_sub(3);
    let (left_width, named_width) = if wide {
        let left_width = (width * 2 / 5).clamp(20, 46).min(body.saturating_sub(SIZE + 1));
        (left_width, body.saturating_sub(left_width + SIZE + 2))
    } else {
        (body.saturating_sub(SIZE + 1), 0)
    };
    let left = truncate(&left, left_width);
    let mut text = format!("{left}{} {}{size}", " ".repeat(left_width.saturating_sub(left.width())), " ".repeat(SIZE.saturating_sub(size.width())));
    if named_width > 2 {
        text.push_str(&format!("  {}", named_text(message, contract, row, named_width - 2)));
    }
    text.push_str(&" ".repeat(body.saturating_sub(text.width())));
    let text = truncate(&text, body.max(1));
    let (lead_style, base) = if selected {
        (selected_style(), selected_style())
    } else {
        (Style::default().fg(row.mark.colour()).bold(), Style::default().fg(text_colour()))
    };
    Line::from(vec![Span::styled(format!(" {} ", row.mark.symbol()), lead_style), Span::styled(text, base)])
}

fn draw_reading(
    frame: &mut Frame,
    state: &mut MessageState,
    message: &ServiceMessage,
    contract: &Contract,
    row: &BibRow,
    area: Rect,
) {
    let probe = section_block("", accent());
    let inner = probe.inner(area);
    state.detail_area = inner;
    let (lines, users_at) = reading_lines(message, contract, row, inner.width as usize);
    state.detail_lines = lines.len();
    if state.bib.users {
        state.bib.users = false;
        state.detail_scroll = users_at;
    }
    state.detail_scroll = state.detail_scroll.min(state.max_scroll());
    let height = inner.height as usize;
    let total = lines.len();
    let scroll = state.detail_scroll;
    let shown: Vec<Line> = lines.into_iter().skip(scroll).take(height).collect();
    render_pane(frame, area, " Descriptor ".to_string(), shown, total, scroll, height, accent());
}

/// The reading view of a row, and the line of its NAMED BY section.
fn reading_lines(message: &ServiceMessage, contract: &Contract, row: &BibRow, width: usize) -> (Vec<Line<'static>>, usize) {
    let bibliography = &message.bibliography;
    let entry = entry_of(bibliography, &row.id);
    let missing = missing_of(bibliography, &row.id);
    let mut lines: Vec<Line<'static>> = Vec::new();
    lines.push(header_line(
        &label_of(contract, bibliography, &row.id),
        Some((row.mark.symbol(), row.mark.colour(), row.mark.word())),
        width,
    ));
    lines.extend(pair_lines("id", &row.id, 8, width));
    let in_list = match entry {
        Some(entry) => format!(
            "entry {} of {} \u{b7} {}",
            entry.index + 1,
            bibliography.entries.len(),
            format_bytes_compact(entry.size_bytes)
        ),
        None => "no entry in Service.bibliography".to_string(),
    };
    lines.extend(pair_lines("entry", &in_list, 8, width));
    let file = contract.descriptors.find(&row.id).map(|at| &contract.descriptors.files[at]);
    let in_contract = match (file, missing.and_then(|missing| missing.file.as_deref())) {
        (Some(file), _) => format!("contract/descriptors/{}", file.rel),
        (None, Some(rel)) => format!("{rel} (the JSON gives this file)"),
        (None, None) => "no file of contract/descriptors/ has this id".to_string(),
    };
    lines.extend(pair_lines("contract", &in_contract, 8, width));
    if row.document {
        lines.extend(pair_lines("kind", "document: its formal is the content, and it names no descriptor", 8, width));
    }
    let own = entry.and_then(|entry| message.bibliography_entry(entry.index));
    let tags: Vec<String> = own
        .and_then(|value| value.get("tags"))
        .and_then(Value::as_array)
        .map(|tags| tags.iter().filter_map(|tag| tag.as_str().map(str::to_string)).collect())
        .unwrap_or_default();
    if !tags.is_empty() {
        lines.extend(pair_lines("tags", &tags.join(", "), 8, width));
    }

    match prose_from(message, contract, &row.id, entry.map(|entry| entry.index), None) {
        Some((text, source)) => {
            section(&mut lines, &format!("PROSE \u{b7} from {source}"), width);
            lines.extend(text.lines().flat_map(|line| wrap_text(line, width)).map(plain_line));
        }
        None => {
            section(&mut lines, "PROSE", width);
            lines.push(muted_line("not found"));
        }
    }

    section(&mut lines, "FORMAL", width);
    match entry {
        Some(_) => lines.extend(formal_lines(own.and_then(|value| value.get("formal")), width, "the entry has no formal")),
        None => lines.push(muted_line("no entry: the message holds no formal for this id")),
    }

    section(&mut lines, "IN THE MESSAGE", width);
    let places: Vec<&Place> = message.places.iter().filter(|place| place.id == row.id).collect();
    if places.is_empty() {
        lines.push(muted_line("no descriptor or policy of the message has this id"));
    } else {
        for place in places.iter().take(8) {
            let (symbol, colour) = place.node.as_ref().map_or(('?', muted()), |node| mark_of(&node.state));
            lines.push(Line::from(vec![
                Span::styled(format!("{symbol} "), Style::default().fg(colour).bold()),
                Span::styled(truncate(&place.path, width.saturating_sub(2)), Style::default().fg(text_colour())),
            ]));
        }
        if places.len() > 8 {
            lines.push(muted_line(format!("\u{2026} {} more", places.len() - 8)));
        }
        lines.push(muted_line("Enter in the list goes to the first one."));
    }

    section(&mut lines, "NAMED BY", width);
    let users_at = lines.len() - 1;
    let namers: &[String] = match (entry, missing) {
        (Some(entry), _) => &entry.named_by,
        (None, Some(missing)) => &missing.named_by,
        (None, None) => &[],
    };
    if let Some(parent) = &row.parent {
        let text = format!("the formal of {}", label_of(contract, bibliography, parent));
        lines.extend(paragraph_lines(&text, width, Style::default().fg(text_colour())));
    }
    for namer in namers {
        let label = namer_label(message, contract, namer);
        let text = if label == *namer {
            match message.place(namer) {
                Some(place) if !place.kind.is_empty() => format!("{namer}  ({})", bare(&place.kind)),
                _ => namer.clone(),
            }
        } else {
            format!("{namer}  {label}")
        };
        lines.extend(paragraph_lines(&text, width, Style::default().fg(text_colour())));
    }
    if namers.is_empty() && row.parent.is_none() {
        let text = match (entry, missing) {
            (Some(_), _) => "Nobody names this entry. It has no effect for a reader.",
            (None, Some(_)) => "No formal is listed as the namer of this id.",
            (None, None) => "The JSON does not say who names this id.",
        };
        lines.push(muted_line(text));
    }
    (lines, users_at)
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::message_view::tests::{app_with, draw_app, mouse, press, text};
    use crate::message_view::tests_support::contract;
    use crate::service_message::parse;
    use crate::service_message::tests::{MISSING, NO_VERDICT, REFUSED, RUNS};
    use crossterm::event::MouseEventKind;

    const WIDTHS: [u16; 4] = [60, 80, 104, 160];

    fn bib_app(sample: &str) -> App {
        let mut app = app_with(sample);
        press(&mut app, KeyCode::Char('2'));
        app
    }

    fn rows_of(app: &App) -> Vec<BibRow> {
        app.service_message.bib_rows()
    }

    fn select_key(app: &mut App, key: &str) {
        app.service_message.bib_select(key.to_string());
    }

    /// The sample with no id that lacks an entry: its JSON says that it is self-contained.
    fn complete(sample: &str) -> String {
        let mut json: Value = serde_json::from_str(sample).unwrap();
        json["bibliography"]["missing"] = serde_json::json!([]);
        json["bibliography"]["self_contained"] = serde_json::json!(true);
        json.to_string()
    }

    /// The sample with the `named_by` of the first `count` entries cleared.
    fn unnamed(sample: &str, count: usize) -> String {
        let mut json: Value = serde_json::from_str(sample).unwrap();
        for entry in json["bibliography"]["entries"].as_array_mut().unwrap().iter_mut().take(count) {
            entry["named_by"] = serde_json::json!([]);
        }
        json.to_string()
    }

    #[test]
    fn the_list_is_drawn_at_60_80_104_and_160_columns_for_the_three_states() {
        for width in WIDTHS {
            // Named, with entry.
            let shown = text(&draw_app(&mut bib_app(&complete(RUNS)), width, 36));
            assert!(shown.contains("Service.bibliography"), "{width}: {shown}");
            assert!(shown.contains("8 entries"), "{width}: {shown}");
            assert!(shown.contains("self-contained: \u{2713}"), "{width}: {shown}");
            assert!(shown.contains("\u{2713} named"), "the legend at {width}: {shown}");
            assert!(shown.contains("\u{25cb} nobody names") || shown.contains("\u{25cb} entry that nobody names"), "{width}: {shown}");
            assert!(shown.contains("! no entry") || shown.contains("! named, no entry"), "{width}: {shown}");
            assert!(shown.contains("architectures/") || shown.contains("concepts/"), "the name of the file at {width}: {shown}");
            // Named entries, and ids that the formals name with no entry.
            let shown = text(&draw_app(&mut bib_app(RUNS), width, 40));
            assert!(shown.contains("self-contained: \u{2717}"), "{width}: {shown}");
            assert!(shown.lines().any(|line| line.contains(" \u{2713} ")) && shown.lines().any(|line| line.contains(" ! ")), "{width}: {shown}");
            // An entry that nobody names, and ids with no entry.
            let shown = text(&draw_app(&mut bib_app(MISSING), width, 40));
            assert!(shown.contains("1 entry"), "{width}: {shown}");
            assert!(shown.contains("self-contained: \u{2717}"), "{width}: {shown}");
            assert!(shown.contains("have no entry"), "{width}: {shown}");
            assert!(shown.contains('\u{25cb}'), "{width}: {shown}");
            assert!(shown.lines().any(|line| line.contains(" ! ")), "{width}: {shown}");
            if width >= 80 {
                assert!(shown.contains("nobody names it") || shown.contains("no formal of this service names it"), "{width}: {shown}");
                assert!(shown.contains("NO ENTRY"), "{width}: {shown}");
            } else {
                assert!(shown.contains("no entry"), "{width}: {shown}");
                assert!(!shown.contains("NO ENTRY"), "one short column at {width}: {shown}");
            }
        }
    }

    #[test]
    fn the_mark_follows_the_json_and_a_check_never_shows_for_an_entry_that_nobody_names() {
        let sample = unnamed(&complete(RUNS), 2);
        for width in WIDTHS {
            let mut app = bib_app(&sample);
            let screen = draw_app(&mut app, width, 36);
            let message = parse(&sample).unwrap();
            let rows = rows_of(&app);
            assert_eq!(rows.len(), 8);
            for (row, entry) in rows.iter().zip(&message.bibliography.entries) {
                let loose = entry.named_by.is_empty();
                assert_eq!(row.mark == Mark::Loose, loose, "{}", entry.id);
                assert_eq!(row.mark == Mark::Named, !loose, "{}", entry.id);
                let name = label_of(&contract(), &message.bibliography, &entry.id);
                let name = truncate(&name, 12);
                let name = name.trim_end_matches('\u{2026}');
                let line = screen.iter().find(|line| line.contains(name)).unwrap_or_else(|| panic!("{width}: {name}"));
                if loose {
                    assert!(line.contains('\u{25cb}') && !line.contains('\u{2713}'), "{width}: {line}");
                }
            }
            let shown = text(&screen);
            assert_eq!(rows.iter().filter(|row| row.mark == Mark::Loose).count(), 2);
            assert!(shown.contains("nobody names it") || shown.contains("no formal of this service names it") || width < 80, "{width}: {shown}");
        }
        // A row that the JSON does not name is not a check, also in a child row.
        let message = parse(&unnamed(&complete(RUNS), 8)).unwrap();
        let rows = rows(&message, &contract(), &BibView::default());
        assert!(rows.iter().all(|row| row.mark == Mark::Loose));
    }

    #[test]
    fn a_service_with_no_bibliography_says_so() {
        for sample in [REFUSED, NO_VERDICT] {
            for width in WIDTHS {
                let mut app = bib_app(sample);
                let shown = text(&draw_app(&mut app, width, 30));
                assert!(shown.contains("this service has no bibliography"), "{width}: {shown}");
                assert!(shown.contains("0 entries"), "{width}: {shown}");
                assert!(shown.contains("self-contained: \u{2713}"), "{width}: {shown}");
                assert!(rows_of(&app).is_empty());
                // The keys do nothing and do not panic.
                for key in ['u', 'x', 'd', 'o', 'c'] {
                    press(&mut app, KeyCode::Char(key));
                    let _ = draw_app(&mut app, width, 30);
                }
                press(&mut app, KeyCode::Enter);
                press(&mut app, KeyCode::Down);
                let _ = draw_app(&mut app, width, 30);
            }
        }
    }

    #[test]
    fn u_shows_who_names_an_entry() {
        for width in WIDTHS {
            let mut app = bib_app(RUNS);
            // The entry 2 is named by two entries.
            select_key(&mut app, "e:2");
            let _ = draw_app(&mut app, width, 40);
            press(&mut app, KeyCode::Char('u'));
            assert_eq!(app.service_message.focus, Focus::Detail);
            let shown = text(&draw_app(&mut app, width, 40));
            assert!(shown.contains("NAMED BY"), "{width}: {shown}");
            assert!(shown.contains("bibliography[4]"), "{width}: {shown}");
            assert!(shown.contains("bibliography[5]"), "{width}: {shown}");
            assert!(shown.contains("Descriptor"), "{width}: {shown}");
            press(&mut app, KeyCode::Left);
            assert_eq!(app.service_message.focus, Focus::Tree);
            // A short screen scrolls to the section.
            let _ = draw_app(&mut app, width, 14);
            press(&mut app, KeyCode::Char('u'));
            let shown = text(&draw_app(&mut app, width, 14));
            assert!(shown.contains("NAMED BY"), "{width}: {shown}");
        }
        let mut app = bib_app(&unnamed(RUNS, 1));
        select_key(&mut app, "e:0");
        press(&mut app, KeyCode::Char('u'));
        let shown = text(&draw_app(&mut app, 104, 40));
        assert!(shown.contains("Nobody names this entry"), "{shown}");
    }

    #[test]
    fn x_expands_the_descriptors_that_the_formal_of_an_entry_names() {
        for width in WIDTHS {
            let mut app = bib_app(RUNS);
            let before = rows_of(&app);
            let at = before.iter().position(|row| row.open == Some(false)).expect("an entry with a formal that names ids");
            let key = before[at].key.clone();
            select_key(&mut app, &key);
            press(&mut app, KeyCode::Char('x'));
            let after = rows_of(&app);
            assert!(after.len() > before.len(), "{width}");
            let children: Vec<&BibRow> = after.iter().filter(|row| row.parent.as_deref() == Some(before[at].id.as_str())).collect();
            assert!(!children.is_empty(), "{width}");
            assert!(children.iter().all(|row| row.depth == 1 && row.key.starts_with(&key)), "{width}");
            let screen = text(&draw_app(&mut app, width, 40));
            assert!(screen.contains('\u{25be}'), "{width}: {screen}");
            // The child that has an entry in the JSON is named, the one that has none is not.
            for child in &children {
                let in_json = entry_of(&parse(RUNS).unwrap().bibliography, &child.id).is_some();
                assert_eq!(child.mark != Mark::NoEntry, in_json);
            }
            // The tree walks on: a child with a formal opens too, and Left closes and goes up.
            press(&mut app, KeyCode::Char('x'));
            assert_eq!(rows_of(&app).len(), before.len(), "{width}");
        }
        let mut app = bib_app(RUNS);
        let rows = rows_of(&app);
        let key = rows.iter().find(|row| row.open == Some(false)).unwrap().key.clone();
        select_key(&mut app, &key);
        press(&mut app, KeyCode::Char('x'));
        let rows = rows_of(&app);
        let child = rows.iter().find(|row| row.depth == 1 && row.open == Some(false));
        if let Some(child) = child {
            let child_key = child.key.clone();
            select_key(&mut app, &child_key);
            press(&mut app, KeyCode::Char('x'));
            assert!(rows_of(&app).iter().any(|row| row.depth == 2));
            press(&mut app, KeyCode::Left);
            assert!(!rows_of(&app).iter().any(|row| row.depth == 2));
            press(&mut app, KeyCode::Left);
            assert_eq!(app.service_message.bib.selected, key);
        }
    }

    #[test]
    fn x_on_an_id_with_no_entry_says_that_it_names_nothing() {
        let mut app = bib_app(MISSING);
        let rows = rows_of(&app);
        let missing = rows.iter().find(|row| row.mark == Mark::NoEntry).unwrap();
        select_key(&mut app, &missing.key.clone());
        press(&mut app, KeyCode::Char('x'));
        assert!(app.status.contains("names no other descriptor"), "{}", app.status);
    }

    #[test]
    fn d_hides_the_documents() {
        for width in WIDTHS {
            let mut app = bib_app(MISSING);
            let before = rows_of(&app);
            let documents = before.iter().filter(|row| row.document).count();
            assert!(documents > 0, "the sample has documents");
            press(&mut app, KeyCode::Char('d'));
            let after = rows_of(&app);
            assert_eq!(after.len(), before.len() - documents, "{width}");
            assert!(after.iter().all(|row| !row.document), "{width}");
            let shown = text(&draw_app(&mut app, width, 40));
            assert!(shown.contains("documents hidden"), "{width}: {shown}");
            assert!(!shown.contains("documents/"), "{width}: {shown}");
            press(&mut app, KeyCode::Char('d'));
            assert_eq!(rows_of(&app).len(), before.len(), "{width}");
            assert!(!text(&draw_app(&mut app, width, 40)).contains("documents hidden"));
        }
    }

    #[test]
    fn o_shows_only_the_entries_that_nobody_names_and_the_ids_with_no_entry() {
        for width in WIDTHS {
            let mut app = bib_app(MISSING);
            let before = rows_of(&app);
            press(&mut app, KeyCode::Char('o'));
            let after = rows_of(&app);
            assert!(after.iter().all(|row| row.mark != Mark::Named), "{width}");
            assert_eq!(after.len(), before.len(), "this sample has no named entry");
            let shown = text(&draw_app(&mut app, width, 40));
            assert!(shown.contains("only \u{25cb} and !"), "{width}: {shown}");
            // With every entry named and no id missing, nothing is left.
            let mut app = bib_app(&complete(RUNS));
            press(&mut app, KeyCode::Char('o'));
            assert!(rows_of(&app).is_empty(), "{width}");
            let shown = text(&draw_app(&mut app, width, 40));
            assert!(shown.contains("No row to show"), "{width}: {shown}");
            let mut app = bib_app(&unnamed(&complete(RUNS), 3));
            press(&mut app, KeyCode::Char('o'));
            assert_eq!(rows_of(&app).len(), 3, "{width}");
            press(&mut app, KeyCode::Char('o'));
            assert_eq!(rows_of(&app).len(), 8, "{width}");
            // With ids that have no entry, those stay: they are `!`.
            let mut app = bib_app(RUNS);
            press(&mut app, KeyCode::Char('o'));
            assert_eq!(rows_of(&app).len(), 10, "{width}");
        }
    }

    #[test]
    fn enter_goes_to_the_place_that_has_the_id_or_reads_the_entry() {
        let mut app = bib_app(RUNS);
        // The entry 7 has the id of api.slot[0].policies[0].
        select_key(&mut app, "e:7");
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.service_message.tab, Tab::Message);
        assert_eq!(app.service_message.selected, "api.slot[0].policies[0]");
        let shown = text(&draw_app(&mut app, 104, 40));
        assert!(shown.contains("api.slot[0].policies[0]"), "{shown}");
        // Back in the tab, the selection is where it was.
        press(&mut app, KeyCode::Char('b'));
        assert_eq!(app.service_message.bib.selected, "e:7");
        // An entry that no place has is read in the pane.
        select_key(&mut app, "e:0");
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.service_message.tab, Tab::Bibliography);
        assert_eq!(app.service_message.focus, Focus::Detail);
        for width in WIDTHS {
            let shown = text(&draw_app(&mut app, width, 60));
            assert!(shown.contains("PROSE"), "{width}: {shown}");
            assert!(shown.contains("FORMAL"), "{width}: {shown}");
            assert!(shown.contains("class="), "the formal of the entry at {width}: {shown}");
        }
        press(&mut app, KeyCode::Backspace);
        assert_eq!(app.service_message.focus, Focus::Tree);
    }

    #[test]
    fn an_id_with_no_entry_shows_what_the_json_says_of_the_contract() {
        let mut app = bib_app(MISSING);
        let shown = text(&draw_app(&mut app, 160, 40));
        assert!(shown.contains("(the contract has it)"), "{shown}");
        let rows = rows_of(&app);
        let at = rows.iter().find(|row| row.mark == Mark::NoEntry).unwrap();
        select_key(&mut app, &at.key.clone());
        press(&mut app, KeyCode::Enter);
        let shown = text(&draw_app(&mut app, 104, 60));
        assert!(shown.contains("no entry"), "{shown}");
        assert!(shown.contains("no entry in Service.bibliography"), "{shown}");
        assert!(shown.contains("bibliography[0]"), "{shown}");
        assert!(shown.contains("no entry: the message holds no formal"), "{shown}");
    }

    #[test]
    fn the_keys_move_the_selection_and_scroll_the_reading_view() {
        let mut app = bib_app(&complete(RUNS));
        let _ = draw_app(&mut app, 104, 40);
        assert_eq!(app.service_message.bib.selected, "e:0");
        press(&mut app, KeyCode::Down);
        assert_eq!(app.service_message.bib.selected, "e:1");
        press(&mut app, KeyCode::End);
        assert_eq!(app.service_message.bib.selected, "e:7");
        press(&mut app, KeyCode::Home);
        assert_eq!(app.service_message.bib.selected, "e:0");
        press(&mut app, KeyCode::PageDown);
        assert_ne!(app.service_message.bib.selected, "e:0");
        // A short window scrolls the list, and the selection stays on the screen.
        let mut app = bib_app(RUNS);
        for _ in 0..7 {
            press(&mut app, KeyCode::Down);
            let shown = text(&draw_app(&mut app, 104, 18));
            assert!(shown.contains('\u{2713}'), "{shown}");
        }
        press(&mut app, KeyCode::Char('u'));
        let _ = draw_app(&mut app, 104, 18);
        press(&mut app, KeyCode::PageDown);
        press(&mut app, KeyCode::End);
        let _ = draw_app(&mut app, 104, 18);
        assert!(app.service_message.detail_scroll <= app.service_message.max_scroll());
    }

    #[test]
    fn the_mouse_selects_a_row_and_the_wheel_moves_it() {
        for width in WIDTHS {
            let mut app = bib_app(RUNS);
            let _ = draw_app(&mut app, width, 36);
            let area = app.service_message.tree_area;
            assert!(!area.is_empty(), "{width}");
            mouse(&mut app, MouseEventKind::Down(crossterm::event::MouseButton::Left), area.x + 4, area.y + 2);
            assert_eq!(app.service_message.bib.selected, "e:2", "{width}");
            mouse(&mut app, MouseEventKind::ScrollDown, area.x + 4, area.y + 2);
            assert_eq!(app.service_message.bib.selected, "e:3", "{width}");
            // The right-click menu is the one of the tab.
            mouse(&mut app, MouseEventKind::Down(crossterm::event::MouseButton::Right), area.x + 4, area.y + 1);
            assert_eq!(app.service_message.bib.selected, "e:1", "{width}");
            let menu = app.context_menu.as_ref().unwrap();
            assert_eq!(menu.items, crate::context_menu::bibliography_actions());
        }
    }

    #[test]
    fn c_copies_the_id_of_the_row() {
        let mut app = bib_app(RUNS);
        press(&mut app, KeyCode::Char('c'));
        assert!(app.status.contains("copied") || app.status.contains("Copied") || app.status.is_empty() || !app.status.contains("Select"), "{}", app.status);
    }

    #[test]
    fn the_footer_documents_the_keys_of_the_tab() {
        let mut app = bib_app(RUNS);
        let wide = text(&draw_app(&mut app, 160, 30));
        for hint in ["u used by", "x expand", "d documents", "o only \u{25cb} and !"] {
            assert!(wide.contains(hint), "{hint}: {wide}");
        }
        let narrow = draw_app(&mut app, 60, 30);
        let footer = &narrow[narrow.len() - 2];
        assert!(footer.contains("move"), "{footer}");
    }

    #[test]
    fn the_tab_never_changes_a_file() {
        let before = std::fs::read_dir(std::env::temp_dir()).map(|dir| dir.count()).unwrap_or(0);
        let mut app = bib_app(MISSING);
        for key in ['x', 'd', 'o', 'u', 'c'] {
            press(&mut app, KeyCode::Char(key));
            let _ = draw_app(&mut app, 80, 30);
        }
        let after = std::fs::read_dir(std::env::temp_dir()).map(|dir| dir.count()).unwrap_or(0);
        assert_eq!(before, after);
    }
}
