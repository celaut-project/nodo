//! The search popup of the OFFER page (issue #700, design 7).
//!
//! `/` searches the contract: the tags, the names, the ids and the prose of the
//! descriptors, and the names and the comments of the messages and fields of the proto.
//! `Tab` changes the filter: all, descr, proto or ids. A hex string of 8 characters or
//! more is the start of an id. `g` opens the same popup in the mode "go to id".
//!
//! The search reads the model that the page already holds. It reads no file and runs no
//! command. `Enter` opens the match in the CONTRACT tab and keeps the place that the
//! operator left, so Backspace comes back. `n` and `N` step through the matches.

use super::contract::Target;
use super::{rel_name, short_id};
use crate::app::{App, Page};
use crate::contract_model::ContractModel;
use crate::docs::truncate;
use crate::ui::{accent, label_colour, muted, section_block, selected_style, text_colour, warn};
use crossterm::event::{KeyCode, KeyEvent, KeyModifiers, MouseButton, MouseEvent, MouseEventKind};
use ratatui::layout::Position;
use ratatui::prelude::*;
use ratatui::widgets::{Clear, Paragraph};
use unicode_width::UnicodeWidthStr;

/// The popup lists at most this many matches.
pub const MAX_HITS: usize = 200;

/// An id prefix has at least this many characters.
pub const MIN_ID_PREFIX: usize = 8;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Filter {
    #[default]
    All,
    Descr,
    Proto,
    Ids,
}

impl Filter {
    pub const ALL: [Filter; 4] = [Filter::All, Filter::Descr, Filter::Proto, Filter::Ids];

    pub fn name(self) -> &'static str {
        match self {
            Filter::All => "all",
            Filter::Descr => "descr",
            Filter::Proto => "proto",
            Filter::Ids => "ids",
        }
    }

    fn next(self) -> Filter {
        let at = Filter::ALL.iter().position(|f| *f == self).unwrap_or(0);
        Filter::ALL[(at + 1) % Filter::ALL.len()]
    }

    /// What the filter searches, for the line under the matches.
    fn scope(self) -> &'static str {
        match self {
            Filter::All => "tags, names, ids, prose, proto comments",
            Filter::Descr => "tags, names, prose",
            Filter::Proto => "names and comments of the proto",
            Filter::Ids => "ids: 8 hex characters or more",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Mode {
    #[default]
    Search,
    /// `g`: the text is the start of an id, and nothing else.
    GoTo,
}

/// One match: what to open, and the words to show for it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Hit {
    pub target: Target,
    pub label: String,
    pub kind: &'static str,
    pub snippet: String,
}

#[derive(Debug, Default)]
pub struct Popup {
    pub mode: Mode,
    pub query: String,
    pub filter: Filter,
    pub hits: Vec<Hit>,
    pub selected: usize,
    offset: usize,
    /// Where the popup and its rows were drawn last frame, for the mouse.
    pub area: Rect,
    pub rows_area: Rect,
}

/// A search that the operator opened a match of. `n` and `N` step through its matches.
#[derive(Debug, Clone)]
pub struct Active {
    pub query: String,
    pub hits: Vec<Hit>,
    pub current: usize,
}

#[derive(Debug, Default)]
pub struct SearchState {
    pub popup: Option<Popup>,
    pub active: Option<Active>,
}

// ---------------------------------------------------------------------------
// The search
// ---------------------------------------------------------------------------

/// True if `text` is the start of an id: 8 characters or more of hex, and perhaps the
/// `:` between the two halves.
pub fn is_id_prefix(text: &str) -> bool {
    text.len() >= MIN_ID_PREFIX && text.bytes().all(|b| b.is_ascii_hexdigit() || b == b':')
}

fn bare(full_name: &str) -> &str {
    full_name.strip_prefix("celaut.").unwrap_or(full_name)
}

/// A short part of `text` around the first place where `needle` is. `needle` is in
/// lower case. White space is one space. The result has at most `width` characters.
pub fn excerpt(text: &str, needle: &str, width: usize) -> String {
    let flat: String = text.split_whitespace().collect::<Vec<_>>().join(" ");
    let lower = flat.to_ascii_lowercase();
    let chars: Vec<char> = flat.chars().collect();
    let at = lower.find(needle).map_or(0, |byte| lower[..byte].chars().count());
    let start = at.saturating_sub(width / 4);
    let end = (start + width).min(chars.len());
    let mut out: String = chars[start..end].iter().collect();
    if start > 0 {
        out.insert(0, '…');
    }
    if end < chars.len() {
        out.push('…');
    }
    out
}

fn has(text: &str, needle: &str) -> bool {
    text.to_ascii_lowercase().contains(needle)
}

/// The matches of `query` in the model, most direct first, at most [`MAX_HITS`]. The
/// search is a plain, case-insensitive text search; a query that is an id prefix also
/// finds the ids. An empty query has no match.
pub fn run(model: &ContractModel, query: &str, filter: Filter, mode: Mode) -> Vec<Hit> {
    let needle = query.trim().to_ascii_lowercase();
    let mut hits = Vec::new();
    if needle.is_empty() {
        return hits;
    }
    let ids = filter == Filter::Ids || mode == Mode::GoTo || (filter == Filter::All && is_id_prefix(&needle));
    if ids && is_id_prefix(&needle) {
        for (at, file) in model.descriptors.files.iter().enumerate() {
            let digest = file.id.split(':').nth(1).unwrap_or("");
            if file.id.starts_with(&needle) || digest.starts_with(&needle) {
                hits.push(Hit {
                    target: Target::File(at),
                    label: rel_name(&file.rel).to_string(),
                    kind: "id",
                    snippet: short_id(&file.id),
                });
            }
        }
    }
    if mode == Mode::GoTo || filter == Filter::Ids {
        hits.truncate(MAX_HITS);
        return hits;
    }
    if matches!(filter, Filter::All | Filter::Descr) {
        let already: Vec<Target> = hits.iter().map(|h| h.target.clone()).collect();
        for (at, file) in model.descriptors.files.iter().enumerate() {
            if already.contains(&Target::File(at)) {
                continue;
            }
            let tags = file.tags.join(", ");
            let found = if file.tags.iter().any(|tag| has(tag, &needle)) {
                Some(("tag", tags.clone()))
            } else if has(file.name(), &needle) {
                Some(("name", tags.clone()))
            } else if has(&file.prose, &needle) {
                Some(("prose", excerpt(&file.prose, &needle, 60)))
            } else {
                None
            };
            if let Some((kind, snippet)) = found {
                hits.push(Hit {
                    target: Target::File(at),
                    label: rel_name(&file.rel).to_string(),
                    kind,
                    snippet,
                });
            }
        }
    }
    if matches!(filter, Filter::All | Filter::Proto) {
        for message in &model.proto.messages {
            let name = bare(&message.full_name);
            if has(name, &needle) {
                hits.push(Hit {
                    target: Target::Message(name.to_string()),
                    label: name.to_string(),
                    kind: "message",
                    snippet: excerpt(&message.comment, &needle, 60),
                });
            } else if has(&message.comment, &needle) {
                hits.push(Hit {
                    target: Target::Message(name.to_string()),
                    label: name.to_string(),
                    kind: "comment",
                    snippet: excerpt(&message.comment, &needle, 60),
                });
            }
            for (field_at, field) in message.fields.iter().enumerate() {
                let by_name = has(&field.name, &needle);
                if by_name || has(&field.comment, &needle) {
                    let snippet = if by_name && !has(&field.comment, &needle) {
                        field.type_name.rsplit('.').next().unwrap_or(&field.type_name).to_string()
                    } else {
                        excerpt(&field.comment, &needle, 60)
                    };
                    hits.push(Hit {
                        target: Target::Field(name.to_string(), field_at),
                        label: format!("{name}.{}", field.name),
                        kind: "field",
                        snippet,
                    });
                }
            }
        }
    }
    hits.truncate(MAX_HITS);
    hits
}

impl Popup {
    fn new(mode: Mode, filter: Filter) -> Popup {
        Popup { mode, filter, ..Popup::default() }
    }

    fn search_again(&mut self, model: &ContractModel) {
        self.hits = run(model, &self.query, self.filter, self.mode);
        self.selected = 0;
        self.offset = 0;
    }

    fn move_selection(&mut self, delta: isize) {
        if self.hits.is_empty() {
            return;
        }
        let last = self.hits.len() as isize - 1;
        self.selected = (self.selected as isize).saturating_add(delta).clamp(0, last) as usize;
    }

    /// The line under the matches.
    fn summary(&self) -> String {
        let scope = match self.mode {
            Mode::GoTo => "go to id: 8 hex characters or more".to_string(),
            Mode::Search => self.filter.scope().to_string(),
        };
        let count = self.hits.len();
        if self.query.trim().is_empty() {
            return scope;
        }
        let count = if count >= MAX_HITS { format!("{MAX_HITS}+") } else { count.to_string() };
        format!("{count} {} · {scope}", if count == "1" { "match" } else { "matches" })
    }
}

// ---------------------------------------------------------------------------
// The actions
// ---------------------------------------------------------------------------

impl App {
    /// `/` and `g`: open the popup.
    pub fn offer_open_search(&mut self, mode: Mode) {
        if self.offer.ready_model().is_none() {
            self.status = "The page has no contract to search".to_string();
            return;
        }
        let filter = if mode == Mode::GoTo { Filter::Ids } else { Filter::All };
        let mut popup = Popup::new(mode, filter);
        // `/` starts from the last query, as DOCS does.
        if mode == Mode::Search {
            if let Some(active) = &self.offer.search.active {
                popup.query = active.query.clone();
            }
        }
        if let Some(model) = self.offer.ready_model() {
            popup.search_again(model);
        }
        self.offer.search.popup = Some(popup);
    }

    pub fn offer_search_open(&self) -> bool {
        self.page() == Page::Offer && self.offer.search.popup.is_some()
    }

    /// A key while the popup is open. The popup takes every key.
    pub fn offer_popup_key(&mut self, key: KeyEvent) {
        let Some(mut popup) = self.offer.search.popup.take() else { return };
        let mut keep = true;
        let mut redo = false;
        match (key.modifiers, key.code) {
            (KeyModifiers::CONTROL, KeyCode::Char('c')) => self.quit(),
            (_, KeyCode::Esc) => keep = false,
            (_, KeyCode::Enter) => {
                if popup.hits.is_empty() {
                    self.status = match popup.mode {
                        Mode::GoTo => "No descriptor has an id that starts so".to_string(),
                        Mode::Search => "No match".to_string(),
                    };
                } else {
                    keep = false;
                    self.offer_open_hit(&popup);
                }
            }
            (_, KeyCode::Tab) if popup.mode == Mode::Search => {
                popup.filter = popup.filter.next();
                redo = true;
            }
            (_, KeyCode::BackTab) if popup.mode == Mode::Search => {
                for _ in 0..Filter::ALL.len() - 1 {
                    popup.filter = popup.filter.next();
                }
                redo = true;
            }
            (_, KeyCode::Up) => popup.move_selection(-1),
            (_, KeyCode::Down) => popup.move_selection(1),
            (_, KeyCode::PageUp) => popup.move_selection(-(popup.rows_area.height.max(2) as isize - 1)),
            (_, KeyCode::PageDown) => popup.move_selection(popup.rows_area.height.max(2) as isize - 1),
            (_, KeyCode::Home) => popup.selected = 0,
            (_, KeyCode::End) => popup.selected = popup.hits.len().saturating_sub(1),
            (KeyModifiers::CONTROL, KeyCode::Char('u')) => {
                popup.query.clear();
                redo = true;
            }
            (_, KeyCode::Backspace) => {
                popup.query.pop();
                redo = true;
            }
            (modifiers, KeyCode::Char(character)) if !modifiers.contains(KeyModifiers::CONTROL) => {
                popup.query.push(character);
                redo = true;
            }
            _ => {}
        }
        if redo {
            if let Some(model) = self.offer.ready_model() {
                popup.search_again(model);
            }
        }
        if keep {
            self.offer.search.popup = Some(popup);
        }
    }

    /// The mouse while the popup is open: the wheel moves, a click on a match opens it,
    /// a click anywhere else closes the popup.
    pub fn offer_popup_mouse(&mut self, mouse: MouseEvent) {
        let Some(mut popup) = self.offer.search.popup.take() else { return };
        let position = Position::new(mouse.column, mouse.row);
        let mut keep = true;
        match mouse.kind {
            MouseEventKind::ScrollUp => popup.move_selection(-1),
            MouseEventKind::ScrollDown => popup.move_selection(1),
            MouseEventKind::Down(MouseButton::Left) => {
                if popup.rows_area.contains(position) {
                    let at = popup.offset + (position.y - popup.rows_area.y) as usize;
                    if at < popup.hits.len() {
                        popup.selected = at;
                        keep = false;
                        self.offer_open_hit(&popup);
                    }
                } else if !popup.area.contains(position) {
                    keep = false;
                }
            }
            _ => {}
        }
        if keep {
            self.offer.search.popup = Some(popup);
        }
    }

    /// Open the selected match of a popup that closes now.
    fn offer_open_hit(&mut self, popup: &Popup) {
        let Some(hit) = popup.hits.get(popup.selected).cloned() else { return };
        let narrow = self.offer.narrow;
        self.offer.open_in_contract(hit.target.clone(), true, narrow);
        if popup.mode == Mode::GoTo {
            self.offer.search.active = None;
            self.status = format!("Id {}", hit.snippet);
            return;
        }
        let total = popup.hits.len();
        let query = popup.query.trim().to_string();
        self.status = format!("\"{query}\": {}/{total} • n/N next/previous", popup.selected + 1);
        self.offer.search.active = Some(Active { query, hits: popup.hits.clone(), current: popup.selected });
    }

    /// `n` and `N`: the next and the previous match of the last search.
    pub fn offer_step_match(&mut self, delta: isize) {
        let Some(active) = self.offer.search.active.as_mut() else {
            self.status = "No search: / searches the contract".to_string();
            return;
        };
        let total = active.hits.len() as isize;
        if total == 0 {
            return;
        }
        active.current = (active.current as isize + delta).rem_euclid(total) as usize;
        let hit = active.hits[active.current].clone();
        let (query, current) = (active.query.clone(), active.current);
        let narrow = self.offer.narrow;
        // The first Enter kept the place that the operator left. A step does not add more.
        self.offer.open_in_contract(hit.target, false, narrow);
        self.status = format!("\"{query}\": {}/{total}", current + 1);
    }

    /// Whether Esc has a search to drop before it means "quit".
    pub fn offer_escape_pending(&self) -> bool {
        self.offer.search.active.is_some()
    }

    pub fn offer_escape(&mut self) {
        if self.offer.search.active.take().is_some() {
            self.status = "Search cleared".to_string();
        }
    }
}

// ---------------------------------------------------------------------------
// Drawing
// ---------------------------------------------------------------------------

/// Draw the popup over `area`, the page. It records where it is for the mouse.
pub fn draw_popup(frame: &mut Frame, popup: &mut Popup, area: Rect) {
    popup.area = Rect::ZERO;
    popup.rows_area = Rect::ZERO;
    if area.width < 20 || area.height < 5 {
        return;
    }
    let width = area.width.saturating_sub(2).min(78);
    let height = area.height.min(14);
    let rect = Rect::new(area.x + (area.width - width) / 2, area.y + 1.min(area.height - height), width, height);
    popup.area = rect;
    frame.render_widget(Clear, rect);
    let title = if popup.mode == Mode::GoTo { " Go to id " } else { " Search " };
    let block = section_block(title, accent());
    let inner = block.inner(rect);
    frame.render_widget(block, rect);
    let inner_width = inner.width as usize;
    if inner.height == 0 {
        return;
    }
    // The input, a rule, the matches, a rule, the count and the keys.
    let fixed = 5u16;
    let rows = inner.height.saturating_sub(fixed).max(1).min(inner.height.saturating_sub(2));
    let mark = if popup.mode == Mode::GoTo { "g" } else { "/" };
    let mut lines: Vec<Line> = vec![Line::from(vec![
        Span::styled(format!("{mark}  "), Style::default().fg(accent()).bold()),
        Span::styled(popup.query.clone(), Style::default().fg(text_colour())),
        Span::styled("▏", Style::default().fg(accent())),
    ])];
    let rule = "─".repeat(inner_width);
    if inner.height > 1 {
        lines.push(Line::from(Span::styled(rule.clone(), Style::default().fg(muted()))));
    }
    let rows_area = Rect::new(inner.x, inner.y + 2, inner.width, rows.min(inner.height.saturating_sub(2)));
    popup.rows_area = if inner.height > 2 { rows_area } else { Rect::ZERO };
    let rows = rows_area.height as usize;
    if rows > 0 {
        if popup.selected < popup.offset {
            popup.offset = popup.selected;
        } else if popup.selected >= popup.offset + rows {
            popup.offset = popup.selected + 1 - rows;
        }
        let label_width = (inner_width * 45 / 100).clamp(8, 38);
        let kind_width = 8usize;
        for at in popup.offset..(popup.offset + rows) {
            let Some(hit) = popup.hits.get(at) else {
                if at == 0 && !popup.query.trim().is_empty() {
                    lines.push(Line::from(Span::styled("no match", Style::default().fg(warn()))));
                } else {
                    lines.push(Line::from(""));
                }
                continue;
            };
            let selected = at == popup.selected;
            let pointer = if selected { "▶ " } else { "  " };
            let label = truncate(&hit.label, label_width);
            let pad = label_width.saturating_sub(label.width());
            let kind = format!("{:<kind_width$}", hit.kind);
            let room = inner_width.saturating_sub(2 + label_width + 1 + kind_width);
            let snippet = truncate(&hit.snippet, room);
            let (base, quiet) = if selected {
                (selected_style(), selected_style())
            } else {
                (Style::default().fg(text_colour()), Style::default().fg(muted()))
            };
            lines.push(Line::from(vec![
                Span::styled(format!("{pointer}{label}{} ", " ".repeat(pad)), base),
                Span::styled(kind, quiet),
                Span::styled(snippet, quiet),
            ]));
        }
    }
    let used = lines.len() as u16;
    if inner.height >= used + 3 {
        lines.push(Line::from(Span::styled(rule, Style::default().fg(muted()))));
    }
    if inner.height >= used + 1 {
        lines.push(Line::from(Span::styled(
            truncate(&popup.summary(), inner_width),
            Style::default().fg(label_colour()),
        )));
    }
    if inner.height >= used + 2 {
        let mut keys = vec![Span::styled("Enter open • Esc close", Style::default().fg(muted()))];
        if popup.mode == Mode::Search {
            keys.push(Span::styled(" • Tab filter ", Style::default().fg(muted())));
            for (at, filter) in Filter::ALL.iter().enumerate() {
                if at > 0 {
                    keys.push(Span::styled("|", Style::default().fg(muted())));
                }
                let style = if *filter == popup.filter {
                    Style::default().fg(accent()).bold()
                } else {
                    Style::default().fg(muted())
                };
                keys.push(Span::styled(filter.name(), style));
            }
        }
        lines.push(Line::from(keys));
    }
    frame.render_widget(Paragraph::new(lines), inner);
}

#[cfg(test)]
mod tests {
    use super::super::fixture::*;
    use super::super::tests::{click, draw, press, ready_app, text};
    use super::super::{accepted, Focus, Row, Tab};
    use super::*;
    use crossterm::event::{KeyCode, MouseButton, MouseEventKind};

    fn model(app: &App) -> &ContractModel {
        app.offer.ready_model().unwrap()
    }

    fn file_at(app: &App, rel: &str) -> usize {
        model(app).descriptors.by_rel(rel).unwrap()
    }

    fn type_text(app: &mut App, text: &str) {
        for character in text.chars() {
            press(app, KeyCode::Char(character));
        }
    }

    fn search_for(app: &mut App, query: &str) {
        press(app, KeyCode::Char('/'));
        type_text(app, query);
    }

    fn select_entry(app: &mut App, field: usize) {
        let model = app.offer.ready_model().unwrap();
        let at = app
            .offer
            .rows(model)
            .iter()
            .position(|row| matches!(row, Row::Entry { field: f, .. } if *f == field))
            .unwrap();
        app.offer.selected = at;
    }

    fn current_file(app: &App) -> Option<usize> {
        if app.offer.tab != Tab::Contract {
            return None;
        }
        match super::super::contract::current_target(&app.offer, app.offer.ready_model()?)? {
            Target::File(at) => Some(at),
            _ => None,
        }
    }

    // -- the search ----------------------------------------------------------

    #[test]
    fn an_empty_query_has_no_match() {
        let app = ready_app();
        assert!(run(model(&app), "", Filter::All, Mode::Search).is_empty());
        assert!(run(model(&app), "   ", Filter::All, Mode::Search).is_empty());
    }

    #[test]
    fn the_search_finds_tags_names_and_prose_of_descriptors() {
        let app = ready_app();
        let stop = file_at(&app, "terms/promises/stop-notice.descriptor");
        let hits = run(model(&app), "stop-notice", Filter::Descr, Mode::Search);
        assert!(hits.iter().any(|h| h.target == Target::File(stop)), "{hits:?}");
        assert!(hits.iter().all(|h| matches!(h.target, Target::File(_))));
        // Case does not matter.
        let upper = run(model(&app), "STOP-NOTICE", Filter::Descr, Mode::Search);
        assert_eq!(hits, upper);
        // A word of the prose.
        let file = &model(&app).descriptors.files[stop];
        let word = file.prose.split_whitespace().find(|w| w.len() > 6 && w.chars().all(char::is_alphabetic));
        if let Some(word) = word {
            let hits = run(model(&app), word, Filter::Descr, Mode::Search);
            assert!(hits.iter().any(|h| h.target == Target::File(stop)), "{word}");
        }
    }

    #[test]
    fn the_search_finds_messages_and_fields_of_the_proto() {
        let app = ready_app();
        let hits = run(model(&app), "promises", Filter::Proto, Mode::Search);
        assert!(!hits.is_empty());
        assert!(hits.iter().all(|h| matches!(h.target, Target::Message(_) | Target::Field(..))), "{hits:?}");
        let peer = model(&app).proto.message("celaut.Peer").or_else(|| model(&app).proto.message("Peer")).unwrap();
        let at = peer.fields.iter().position(|f| f.name == "promises").unwrap();
        assert!(hits.iter().any(|h| h.target == Target::Field("Peer".to_string(), at)), "{hits:?}");
        let all = run(model(&app), "promises", Filter::All, Mode::Search);
        assert!(all.len() >= hits.len());
    }

    #[test]
    fn an_id_prefix_of_eight_characters_finds_the_file() {
        let app = ready_app();
        let rel = "terms/promises/stop-notice.descriptor";
        let stop = file_at(&app, rel);
        let id = id_of(rel);
        let digest = id.split(':').nth(1).unwrap();
        for (filter, mode) in [(Filter::Ids, Mode::Search), (Filter::All, Mode::Search), (Filter::Ids, Mode::GoTo)] {
            let hits = run(model(&app), &digest[..8], filter, mode);
            assert_eq!(hits.first().map(|h| &h.target), Some(&Target::File(stop)), "{filter:?}");
            assert_eq!(hits[0].kind, "id");
        }
        // The whole id and the id with the type work too.
        assert_eq!(run(model(&app), &id, Filter::Ids, Mode::Search).len(), 1);
        // Seven characters are not an id prefix.
        assert!(run(model(&app), &digest[..7], Filter::Ids, Mode::Search).is_empty());
        assert!(!is_id_prefix(&digest[..7]));
        assert!(is_id_prefix(&digest[..8]));
        assert!(!is_id_prefix("zzzzzzzzzz"));
        // The filter "descr" does not search ids.
        assert!(run(model(&app), &digest[..8], Filter::Descr, Mode::Search).is_empty());
    }

    #[test]
    fn the_matches_have_a_limit() {
        let app = ready_app();
        // "e" is in nearly every text.
        assert!(run(model(&app), "e", Filter::All, Mode::Search).len() <= MAX_HITS);
    }

    #[test]
    fn an_excerpt_has_the_word_and_a_bounded_length() {
        let text = "A promise of the node: the seconds between the notice and a stop or a hibernation that the instance did not ask for.";
        let out = excerpt(text, "hibernation", 30);
        assert!(out.contains("hibernation"), "{out}");
        assert!(out.chars().count() <= 32, "{out}");
        assert!(out.starts_with('…'), "{out}");
        assert_eq!(excerpt("short", "short", 30), "short");
        assert_eq!(excerpt("a\n\n  b", "zzz", 30), "a b");
    }

    // -- the popup -----------------------------------------------------------

    #[test]
    fn slash_opens_the_popup_and_the_keys_stay_inside_it() {
        let mut app = ready_app();
        press(&mut app, KeyCode::Char('/'));
        assert!(app.offer_search_open());
        // `q` quits everywhere else. In the popup it is a letter.
        type_text(&mut app, "q2");
        assert!(app.offer.search.popup.as_ref().unwrap().query == "q2");
        assert_eq!(app.offer.tab, Tab::Announcement, "2 is a letter here, not a tab");
        press(&mut app, KeyCode::Backspace);
        press(&mut app, KeyCode::Backspace);
        press(&mut app, KeyCode::Esc);
        assert!(!app.offer_search_open());
        assert!(app.running, "Esc closed the popup and did not quit");
    }

    #[test]
    fn tab_changes_the_filter() {
        let mut app = ready_app();
        press(&mut app, KeyCode::Char('/'));
        let seen: Vec<Filter> = (0..5)
            .map(|_| {
                press(&mut app, KeyCode::Tab);
                app.offer.search.popup.as_ref().unwrap().filter
            })
            .collect();
        assert_eq!(seen, vec![Filter::Descr, Filter::Proto, Filter::Ids, Filter::All, Filter::Descr]);
        assert_eq!(app.offer.tab, Tab::Announcement, "Tab did not move the pane");
    }

    #[test]
    fn the_popup_shows_the_matches_and_the_keys_at_every_width() {
        for width in [60u16, 80, 104, 160] {
            let mut app = ready_app();
            search_for(&mut app, "stop-notice");
            let shown = text(&draw(&mut app, width, 30));
            assert!(shown.contains("Search"), "{width}: {shown}");
            assert!(shown.contains("stop-notice"), "{width}: {shown}");
            assert!(shown.contains("1 match"), "{width}: {shown}");
            assert!(shown.contains("Enter open"), "{width}: {shown}");
            assert!(shown.contains("descr"), "{width}: {shown}");
            let popup = app.offer.search.popup.as_ref().unwrap();
            assert!(popup.area.width <= width, "{width}");
            assert!(!popup.rows_area.is_empty(), "{width}");
        }
    }

    #[test]
    fn a_query_with_no_match_says_so() {
        let mut app = ready_app();
        search_for(&mut app, "zzzzqqqq");
        let shown = text(&draw(&mut app, 104, 30));
        assert!(shown.contains("no match"), "{shown}");
        press(&mut app, KeyCode::Enter);
        assert!(app.offer_search_open(), "Enter with no match keeps the popup");
        assert_eq!(app.status, "No match");
    }

    #[test]
    fn the_popup_is_small_terminal_safe() {
        for height in [5u16, 6, 8, 10, 12, 14, 20] {
            for width in [20u16, 40, 60, 80] {
                let mut app = ready_app();
                search_for(&mut app, "stop");
                let _ = draw(&mut app, width, height);
                press(&mut app, KeyCode::Down);
                press(&mut app, KeyCode::PageDown);
                press(&mut app, KeyCode::End);
                let _ = draw(&mut app, width, height);
            }
        }
    }

    #[test]
    fn enter_opens_the_match_in_the_contract_tab_and_backspace_comes_back() {
        let mut app = ready_app();
        let stop = file_at(&app, "terms/promises/stop-notice.descriptor");
        select_entry(&mut app, 6);
        let (selected, tab) = (app.offer.selected, app.offer.tab);
        search_for(&mut app, "stop-notice");
        press(&mut app, KeyCode::Enter);
        assert!(!app.offer_search_open());
        assert_eq!(app.offer.tab, Tab::Contract);
        assert_eq!(current_file(&app), Some(stop));
        let shown = text(&draw(&mut app, 104, 34));
        assert!(shown.contains("stop-notice"), "{shown}");
        assert_eq!(app.offer.history.len(), 1);
        press(&mut app, KeyCode::Backspace);
        assert_eq!((app.offer.tab, app.offer.selected), (tab, selected));
        assert!(app.offer.history.is_empty());
    }

    #[test]
    fn n_and_n_step_through_the_matches_and_wrap() {
        let mut app = ready_app();
        press(&mut app, KeyCode::Char('n'));
        assert!(app.status.starts_with("No search"), "{}", app.status);
        search_for(&mut app, "promises");
        let total = app.offer.search.popup.as_ref().unwrap().hits.len();
        assert!(total >= 2, "the search needs two matches for this test");
        press(&mut app, KeyCode::Enter);
        let active = app.offer.search.active.clone().unwrap();
        assert_eq!(active.current, 0);
        let history = app.offer.history.len();
        press(&mut app, KeyCode::Char('n'));
        assert_eq!(app.offer.search.active.as_ref().unwrap().current, 1);
        assert!(app.status.contains(&format!("2/{total}")), "{}", app.status);
        assert_eq!(app.offer.history.len(), history, "a step adds no place");
        press(&mut app, KeyCode::Char('N'));
        press(&mut app, KeyCode::Char('N'));
        assert_eq!(app.offer.search.active.as_ref().unwrap().current, total - 1, "N wraps");
        press(&mut app, KeyCode::Char('n'));
        assert_eq!(app.offer.search.active.as_ref().unwrap().current, 0, "n wraps");
    }

    #[test]
    fn esc_drops_the_search_before_it_quits() {
        let mut app = ready_app();
        search_for(&mut app, "stop-notice");
        press(&mut app, KeyCode::Enter);
        assert!(app.offer_escape_pending());
        press(&mut app, KeyCode::Esc);
        assert!(app.offer.search.active.is_none());
        assert!(app.running);
        press(&mut app, KeyCode::Char('n'));
        assert!(app.status.starts_with("No search"));
    }

    #[test]
    fn g_goes_to_an_id() {
        let mut app = ready_app();
        let rel = "terms/promises/stop-notice.descriptor";
        let stop = file_at(&app, rel);
        let id = id_of(rel);
        let digest = id.split(':').nth(1).unwrap().to_string();
        press(&mut app, KeyCode::Char('g'));
        assert_eq!(app.offer.search.popup.as_ref().unwrap().mode, Mode::GoTo);
        let shown = text(&draw(&mut app, 104, 30));
        assert!(shown.contains("Go to id"), "{shown}");
        // Tab does not change the filter of this mode.
        press(&mut app, KeyCode::Tab);
        assert_eq!(app.offer.search.popup.as_ref().unwrap().filter, Filter::Ids);
        type_text(&mut app, &digest[..8]);
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.tab, Tab::Contract);
        assert_eq!(current_file(&app), Some(stop));
        assert!(app.status.starts_with("Id "), "{}", app.status);
        // No match keeps the popup open.
        press(&mut app, KeyCode::Char('g'));
        type_text(&mut app, "ffffffff");
        press(&mut app, KeyCode::Enter);
        assert!(app.offer_search_open());
        assert!(app.status.contains("No descriptor"), "{}", app.status);
    }

    #[test]
    fn up_and_down_pick_the_match_and_enter_opens_that_one() {
        let mut app = ready_app();
        search_for(&mut app, "promises");
        press(&mut app, KeyCode::Down);
        let hit = app.offer.search.popup.as_ref().unwrap().hits[1].clone();
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.search.active.as_ref().unwrap().current, 1);
        let model = model(&app);
        let here = super::super::contract::current_target(&app.offer, model).unwrap();
        assert_eq!(here, hit.target);
    }

    // -- the history ---------------------------------------------------------

    #[test]
    fn enter_in_the_detail_opens_the_descriptor_and_backspace_goes_back_to_the_tab() {
        let mut app = ready_app();
        let bitcoin = file_at(&app, "contracts/payment/bitcoin-p2wpkh.descriptor");
        select_entry(&mut app, 0);
        let selected = app.offer.selected;
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.focus, Focus::Detail);
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.tab, Tab::Contract);
        assert_eq!(current_file(&app), Some(bitcoin));
        press(&mut app, KeyCode::Backspace);
        assert_eq!(app.offer.tab, Tab::Announcement);
        assert_eq!(app.offer.selected, selected);
        assert_eq!(app.offer.focus, Focus::Tree);
    }

    #[test]
    fn the_history_spans_the_three_tabs() {
        let mut app = ready_app();
        // 2: a setting of ACCEPTED.
        press(&mut app, KeyCode::Char('2'));
        let model_ref = app.offer.ready_model().unwrap();
        let slot = accepted::places(model_ref).iter().position(|p| p == "api.slot").unwrap();
        let at = app
            .offer
            .rows(model_ref)
            .iter()
            .position(|row| matches!(row, Row::Place { place, .. } if *place == slot))
            .unwrap();
        app.offer.selected = at;
        press(&mut app, KeyCode::Enter);
        press(&mut app, KeyCode::Down);
        let member = app.offer.selected;
        press(&mut app, KeyCode::Enter);
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.tab, Tab::Contract);
        // A search from the CONTRACT tab adds a place.
        search_for(&mut app, "promises");
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.history.len(), 2);
        // 1 and then a search from the ANNOUNCEMENT tab.
        press(&mut app, KeyCode::Backspace);
        assert_eq!(app.offer.tab, Tab::Contract);
        press(&mut app, KeyCode::Backspace);
        assert_eq!(app.offer.tab, Tab::Accepted);
        assert_eq!(app.offer.selected, member);
        assert!(app.offer.history.is_empty());
        // Backspace with no history does nothing.
        press(&mut app, KeyCode::Backspace);
        assert_eq!(app.offer.tab, Tab::Accepted);
    }

    #[test]
    fn a_followed_link_and_a_search_share_one_history() {
        let mut app = ready_app();
        let stop = file_at(&app, "terms/promises/stop-notice.descriptor");
        press(&mut app, KeyCode::Char('3'));
        search_for(&mut app, "stop-notice");
        press(&mut app, KeyCode::Enter);
        assert_eq!(current_file(&app), Some(stop));
        // The detail has a link: follow it.
        press(&mut app, KeyCode::Tab);
        press(&mut app, KeyCode::Enter);
        let after = current_file(&app);
        if after != Some(stop) {
            assert!(app.offer.history.len() >= 2);
            press(&mut app, KeyCode::Backspace);
            assert_eq!(current_file(&app), Some(stop));
        }
    }

    #[test]
    fn a_reload_forgets_the_history_and_the_search() {
        let mut app = ready_app();
        search_for(&mut app, "stop-notice");
        press(&mut app, KeyCode::Enter);
        assert!(!app.offer.history.is_empty());
        app.offer.set_loaded(sample_loaded());
        assert!(app.offer.history.is_empty());
        assert!(app.offer.search.active.is_none());
        assert!(!app.offer_search_open());
    }

    // -- the narrow layout ---------------------------------------------------

    #[test]
    fn at_60_columns_a_match_opens_as_one_pane_and_backspace_goes_to_the_tree_first() {
        let mut app = ready_app();
        let _ = draw(&mut app, 60, 30);
        search_for(&mut app, "stop-notice");
        let shown = text(&draw(&mut app, 60, 30));
        assert!(shown.contains("stop-notice"), "{shown}");
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.focus, Focus::Detail);
        let shown = text(&draw(&mut app, 60, 30));
        assert!(shown.contains("terms › promises › stop-notice"), "breadcrumb: {shown}");
        assert!(shown.contains("CON"), "{shown}");
        assert!(!shown.contains("CONTRACT"), "{shown}");
        assert!(!shown.contains("Descriptors ·"), "the tree is not drawn: {shown}");
        press(&mut app, KeyCode::Backspace);
        assert_eq!(app.offer.focus, Focus::Tree);
        assert_eq!(app.offer.tab, Tab::Contract);
        let shown = text(&draw(&mut app, 60, 30));
        assert!(shown.contains("Descriptors ·"), "{shown}");
        press(&mut app, KeyCode::Backspace);
        assert_eq!(app.offer.tab, Tab::Announcement, "the second Backspace goes back in the history");
    }

    #[test]
    fn the_left_arrow_goes_back_to_the_tree_on_every_tab() {
        for tab in ['1', '2', '3'] {
            let mut app = ready_app();
            let _ = draw(&mut app, 60, 30);
            press(&mut app, KeyCode::Char(tab));
            press(&mut app, KeyCode::Tab);
            assert_eq!(app.offer.focus, Focus::Detail);
            press(&mut app, KeyCode::Left);
            assert_eq!(app.offer.focus, Focus::Tree, "tab {tab}");
        }
    }

    // -- the mouse -----------------------------------------------------------

    #[test]
    fn a_click_on_a_match_opens_it_and_a_click_outside_closes_the_popup() {
        let mut app = ready_app();
        search_for(&mut app, "stop-notice");
        let _ = draw(&mut app, 104, 34);
        let rows = app.offer.search.popup.as_ref().unwrap().rows_area;
        click(&mut app, MouseEventKind::Down(MouseButton::Left), rows.x + 3, rows.y);
        assert!(!app.offer_search_open());
        assert_eq!(app.offer.tab, Tab::Contract);
        // Outside the popup.
        let mut app = ready_app();
        search_for(&mut app, "stop-notice");
        let _ = draw(&mut app, 104, 34);
        click(&mut app, MouseEventKind::Down(MouseButton::Left), 0, 33);
        assert!(!app.offer_search_open());
        assert_eq!(app.offer.tab, Tab::Announcement);
        // Inside it, on no match: the popup stays.
        let mut app = ready_app();
        search_for(&mut app, "stop-notice");
        let _ = draw(&mut app, 104, 34);
        let area = app.offer.search.popup.as_ref().unwrap().area;
        click(&mut app, MouseEventKind::Down(MouseButton::Left), area.x + 2, area.y);
        assert!(app.offer_search_open());
    }

    #[test]
    fn the_wheel_moves_the_selected_match() {
        let mut app = ready_app();
        search_for(&mut app, "promises");
        let _ = draw(&mut app, 104, 34);
        click(&mut app, MouseEventKind::ScrollDown, 50, 10);
        assert_eq!(app.offer.search.popup.as_ref().unwrap().selected, 1);
        click(&mut app, MouseEventKind::ScrollUp, 50, 10);
        assert_eq!(app.offer.search.popup.as_ref().unwrap().selected, 0);
        click(&mut app, MouseEventKind::ScrollUp, 50, 10);
        assert_eq!(app.offer.search.popup.as_ref().unwrap().selected, 0);
        assert_eq!(app.offer.tab, Tab::Announcement, "the page behind did not move");
    }

    #[test]
    fn the_wheel_and_the_click_work_at_every_width() {
        for width in [60u16, 80, 104, 160] {
            let mut app = ready_app();
            press(&mut app, KeyCode::Char('3'));
            let screen = draw(&mut app, width, 34);
            let tree = app.offer.tree_area;
            assert!(!tree.is_empty(), "{width}");
            let before = app.offer.contract_selected_row();
            click(&mut app, MouseEventKind::ScrollDown, tree.x + 1, tree.y + 1);
            click(&mut app, MouseEventKind::ScrollDown, tree.x + 1, tree.y + 1);
            assert!(app.offer.contract_selected_row() > before, "{width}: the wheel moved the tree");
            let _ = draw(&mut app, width, 34);
            let tree = app.offer.tree_area;
            click(&mut app, MouseEventKind::Down(MouseButton::Left), tree.x + 1, tree.y + 2);
            let _ = (screen, draw(&mut app, width, 34));
        }
    }

    // -- the warning ---------------------------------------------------------

    #[test]
    fn the_page_warns_if_the_proto_is_not_the_one_that_the_binary_compiled() {
        let mut loaded = sample_loaded();
        assert!(loaded.model.proto_warning.is_none(), "the repository and the build agree");
        let mut app = ready_app();
        let shown = text(&draw(&mut app, 104, 30));
        assert!(!shown.contains("! contract/celaut.proto"), "no warning when the hashes agree: {shown}");
        loaded.model.proto_warning = Some("contract/celaut.proto is not the proto that this binary compiled".to_string());
        app.offer.set_loaded(loaded);
        for width in [60u16, 80, 104, 160] {
            let shown = text(&draw(&mut app, width, 30));
            assert!(shown.contains("! contract/celaut.proto"), "{width}: {shown}");
            assert!(shown.contains("payment_contracts"), "{width}: the tree is still drawn: {shown}");
        }
    }
}
