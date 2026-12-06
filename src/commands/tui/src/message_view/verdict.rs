//! The tab VERDICT of the message view (issue #701, design 4).
//!
//! It shows the `verdict` part of the JSON of `nodo inspect <service> --message --json`:
//! the answer "this node would run this service?", and each check of the node with its
//! path and its message. Python makes the checks (`policies.check_list`, the checks of
//! architecture, devices and network). This file repeats none of them. It never shows a
//! `✓` that the JSON does not state.
//!
//! A check has three states, as the JSON gives them in `ok`:
//!
//! - `✓` the node accepts this part of the service (`ok` is true).
//! - `✗` the node refuses it (`ok` is false). If the JSON names the descriptor of the
//!   setting, the line below gives its id and what `contract/descriptors/` says of it.
//! - `—` the node could not judge (`ok` is null). The message says why.
//!
//! `Enter` on a check goes to its field in the tab MESSAGE. No frame reads a file: the
//! files of `contract/` were read once by the task that loaded the message.

use super::*;
use crate::offer::short_id;
use crate::service_message::Check;

/// What the tab remembers.
#[derive(Debug, Default)]
pub struct VerdictView {
    /// The index of the selected check.
    pub selected: usize,
    /// The first line of the list that shows.
    pub offset: usize,
    /// The line where each check starts, as drawn last frame.
    starts: Vec<usize>,
}

/// The mark of a check, as its `ok` says.
pub fn check_mark(check: &Check) -> (char, Color) {
    match check.ok {
        Some(true) => ('\u{2713}', good()),
        Some(false) => ('\u{2717}', warn()),
        None => ('\u{2014}', muted()),
    }
}

/// What this tab knows about the descriptor of a refused setting.
struct Setting {
    /// `policies/api_slot/wake`, if a file of `contract/descriptors/` has the id.
    file: Option<String>,
    /// The state for this node, only if the JSON lists the descriptor.
    state: Option<NodeState>,
}

fn setting_of(message: &ServiceMessage, contract: &Contract, id: &str) -> Setting {
    let file = contract.descriptors.find(id).map(|at| contract.descriptors.files[at].rel_name().to_string());
    let state = message.places.iter().find(|place| place.id == id).and_then(|place| place.node.as_ref()).map(|node| node.state.clone());
    Setting { file, state }
}

/// The text after the file name: what the node does with the descriptor. A descriptor is
/// `used` only if the JSON says so.
fn setting_words(setting: &Setting) -> (char, Color, &'static str) {
    match (&setting.file, &setting.state) {
        (_, Some(NodeState::Used)) => ('\u{25cf}', good(), "used"),
        (Some(_), _) => ('\u{25cb}', muted(), "exists, not used"),
        (None, _) => ('!', warn(), "no file"),
    }
}

fn reasons_text(count: usize) -> String {
    format!("{count} reason{}", if count == 1 { "" } else { "s" })
}

/// The answer line: the question on the left, the answer on the right.
fn answer_line(message: &ServiceMessage, width: usize) -> Line<'static> {
    let question = "This node would run this service?";
    let (answer, colour) = match &message.verdict {
        None => ("\u{2014} not computed".to_string(), muted()),
        Some(verdict) if verdict.runs => {
            let skipped = verdict.checks.iter().filter(|check| check.ok.is_none()).count();
            let tail = if skipped > 0 { format!(" \u{2014} {skipped} check{} not made", if skipped == 1 { "" } else { "s" }) } else { String::new() };
            (format!("\u{2713} YES{tail}"), good())
        }
        Some(verdict) => (format!("\u{2717} NO \u{2014} {}", reasons_text(verdict.reasons.len())), warn()),
    };
    let (left, _) = crate::offer::spread(&format!(" {question}"), &answer, width);
    Line::from(vec![Span::styled(left, Style::default().fg(text_colour()).bold()), Span::styled(answer, Style::default().fg(colour).bold())])
}

/// The lines of one check. The first line has the mark, the name and the path.
fn check_lines(message: &ServiceMessage, contract: &Contract, check: &Check, width: usize) -> Vec<Line<'static>> {
    let (mark, colour) = check_mark(check);
    let name = if check.check.is_empty() { "check".to_string() } else { check.check.clone() };
    let name = truncate(&name, 14.max(width / 5));
    let head = format!(" {mark} {name:<14} ");
    let used = head.width();
    let mut lines = vec![Line::from(vec![
        Span::styled(" ", Style::default()),
        Span::styled(mark.to_string(), Style::default().fg(colour).bold()),
        Span::styled(format!(" {name:<14} "), Style::default().fg(text_colour()).bold()),
        Span::styled(truncate(&check.path, width.saturating_sub(used)), Style::default().fg(accent())),
    ])];
    let indent = "     ";
    let room = width.saturating_sub(indent.width()).max(8);
    let text = match check.ok {
        None => format!("not made: {}", check.message),
        _ => check.message.clone(),
    };
    let style = match check.ok {
        Some(true) | None => Style::default().fg(muted()),
        Some(false) => Style::default().fg(text_colour()),
    };
    for piece in wrap_text(&text, room) {
        lines.push(Line::from(vec![Span::raw(indent), Span::styled(piece, style)]));
    }
    if width >= NARROW_WIDTH as usize {
        if let Some(code) = &check.code {
            lines.push(Line::from(vec![Span::raw(indent), Span::styled(truncate(&format!("({code})"), room), Style::default().fg(muted()))]));
        }
    }
    if check.ok == Some(false) {
        if let Some(id) = check.descriptor_id.as_deref().filter(|id| !id.is_empty()) {
            let setting = setting_of(message, contract, id);
            let (symbol, colour, words) = setting_words(&setting);
            lines.push(Line::from(vec![
                Span::raw(indent),
                Span::styled(format!("descriptor {}", short_id(id)), Style::default().fg(muted())),
            ]));
            let target = setting.file.as_ref().map_or_else(String::new, |file| format!("\u{2192} {file}  "));
            let tail = format!("({symbol} {words})");
            let target = truncate(&target, room.saturating_sub(tail.width()));
            lines.push(Line::from(vec![
                Span::raw(indent),
                Span::styled(target, Style::default().fg(text_colour())),
                Span::styled(tail, Style::default().fg(colour)),
            ]));
        }
    }
    lines
}

/// Why the verdict is missing, as the JSON says it. One line each.
fn not_computed_lines(message: &ServiceMessage, width: usize) -> Vec<Line<'static>> {
    let mut lines = vec![Line::from(Span::styled(" not computed", Style::default().fg(warn()).bold()))];
    let room = width.saturating_sub(2).max(8);
    let why = match (&message.old_format, message.format) {
        (Some(old), _) => format!("This service is in the old format: {}. The command does not read the old format, so it makes no verdict.", old.reason),
        (None, Format::Old) => "This service is in the old format. The command does not read the old format, so it makes no verdict.".to_string(),
        (None, _) => "The command gave no verdict for this service.".to_string(),
    };
    for piece in wrap_text(&why, room) {
        lines.push(plain_line(format!(" {piece}")));
    }
    for error in &message.errors {
        for piece in wrap_text(&format!("The command says: {error}"), room) {
            lines.push(muted_line(format!(" {piece}")));
        }
    }
    lines
}

fn footer_lines(width: usize) -> Vec<Line<'static>> {
    let room = width.saturating_sub(1).max(8);
    let mut lines = vec![Line::from(Span::styled("\u{2500}".repeat(width), Style::default().fg(muted())))];
    let rule_text = "The node refuses a service with a setting that it does not use, and the answer gives the descriptor of the setting (REASON 3.7).";
    for piece in wrap_text(rule_text, room) {
        lines.push(plain_line(format!(" {piece}")));
    }
    for piece in wrap_text("Source: nodo inspect <service> --message --json (policies.check_list)", room) {
        lines.push(muted_line(format!(" {piece}")));
    }
    let hints = if width >= 70 {
        " [Enter] go to the field   [c] copy id   [r] read again   [Tab] tab"
    } else {
        " Enter go to field  c copy  r again  Tab tab"
    };
    lines.push(Line::from(Span::styled(truncate(hints, width), Style::default().fg(accent()))));
    lines
}

// ---------------------------------------------------------------------------
// The model
// ---------------------------------------------------------------------------

impl MessageState {
    fn checks(&self) -> Vec<Check> {
        self.loaded
            .as_ref()
            .and_then(|loaded| loaded.message.as_ref().ok())
            .and_then(|message| message.verdict.as_ref())
            .map(|verdict| verdict.checks.clone())
            .unwrap_or_default()
    }

    fn verdict_selected_check(&self) -> Option<Check> {
        self.checks().into_iter().nth(self.verdict.selected)
    }

    fn verdict_select(&mut self, at: isize) {
        let count = self.checks().len() as isize;
        self.verdict.selected = at.clamp(0, (count - 1).max(0)) as usize;
    }

    /// The nodes above `path`, if the tree has a node at `path`.
    fn above_if_present(&self, path: &str) -> Option<Vec<String>> {
        let loaded = self.loaded.as_ref()?;
        let message = loaded.message.as_ref().ok()?;
        let all = rows(message, &loaded.contract.proto, &self.open_nodes, true);
        all.iter().any(|row| row.path == path).then(|| ancestors(&all, path))
    }

    /// Select the check under `position`.
    pub(super) fn verdict_point_at(&mut self, position: Position) -> bool {
        if !self.tree_area.contains(position) {
            return false;
        }
        let line = self.verdict.offset + (position.y - self.tree_area.y) as usize;
        let at = self.verdict.starts.iter().rposition(|start| *start <= line);
        match at {
            Some(at) if line < self.verdict_end(at) => {
                self.verdict.selected = at;
                true
            }
            _ => false,
        }
    }

    fn verdict_end(&self, at: usize) -> usize {
        self.verdict.starts.get(at + 1).copied().unwrap_or(usize::MAX)
    }
}

impl App {
    pub fn verdict_move(&mut self, delta: isize) {
        let state = &mut self.service_message;
        state.verdict_select(state.verdict.selected as isize + delta);
    }

    pub fn verdict_page(&mut self, direction: isize) {
        let height = self.service_message.tree_area.height.max(2) as isize / 3;
        self.verdict_move(direction * height.max(1));
    }

    pub fn verdict_jump(&mut self, to_end: bool) {
        let state = &mut self.service_message;
        state.verdict_select(if to_end { isize::MAX / 2 } else { 0 });
    }

    /// Enter: go to the field of the check in the tab MESSAGE. If the tree has no node at
    /// the path, say so.
    pub fn verdict_enter(&mut self) {
        let state = &mut self.service_message;
        let Some(check) = state.verdict_selected_check() else { return };
        match state.above_if_present(&check.path) {
            Some(above) => {
                state.jump_to(&check.path, &above);
                state.tab = Tab::Message;
                state.detail_scroll = 0;
                self.status = format!("Went to {} in the tab MESSAGE", check.path);
            }
            None => self.status = format!("No node for {} in the message tree", check.path),
        }
    }

    /// `c`: copy the id of the descriptor that the selected check names.
    pub fn verdict_copy_id(&mut self) {
        match self.service_message.verdict_selected_check().and_then(|check| check.descriptor_id) {
            Some(id) if !id.is_empty() => self.copy_to_clipboard(&id),
            _ => self.status = "This check names no descriptor".to_string(),
        }
    }
}

// ---------------------------------------------------------------------------
// Drawing
// ---------------------------------------------------------------------------

pub fn draw(frame: &mut Frame, state: &mut MessageState, message: &ServiceMessage, contract: &Contract, area: Rect) {
    let block = section_block(" Verdict of this node ", accent());
    let inner = block.inner(area);
    frame.render_widget(block, area);
    let width = inner.width as usize;
    let foot = footer_lines(width);
    let foot_height = if inner.height as usize >= foot.len() + 8 {
        foot.len()
    } else if inner.height >= 6 {
        1
    } else {
        0
    };
    let parts = Layout::vertical([
        Constraint::Length(1),
        Constraint::Length(1),
        Constraint::Min(0),
        Constraint::Length(foot_height as u16),
    ])
    .split(inner);
    frame.render_widget(Paragraph::new(answer_line(message, width)), parts[0]);
    frame.render_widget(Paragraph::new(Line::from(Span::styled("\u{2500}".repeat(width), Style::default().fg(muted())))), parts[1]);
    let body = parts[2];
    state.tree_area = body;
    let height = body.height as usize;
    match &message.verdict {
        None => {
            state.verdict.starts.clear();
            state.verdict.offset = 0;
            let lines: Vec<Line> = not_computed_lines(message, width).into_iter().take(height).collect();
            frame.render_widget(Paragraph::new(lines), body);
        }
        Some(verdict) => {
            let count = verdict.checks.len();
            state.verdict.selected = state.verdict.selected.min(count.saturating_sub(1));
            let mut all: Vec<Line> = Vec::new();
            let mut starts = Vec::new();
            let mut spans_of_selected = (0, 0);
            for (at, check) in verdict.checks.iter().enumerate() {
                starts.push(all.len());
                let mut lines = check_lines(message, contract, check, width);
                if at == state.verdict.selected {
                    spans_of_selected = (all.len(), all.len() + lines.len());
                    for line in lines.iter_mut() {
                        let used = line.width();
                        line.spans.push(Span::raw(" ".repeat(width.saturating_sub(used))));
                        *line = std::mem::take(line).style(selected_style());
                    }
                }
                all.extend(lines);
            }
            if count == 0 {
                all.push(muted_line(" The verdict has no check."));
            }
            let (first, last) = spans_of_selected;
            if first < state.verdict.offset {
                state.verdict.offset = first;
            } else if height > 0 && last > state.verdict.offset + height {
                state.verdict.offset = (last - height).min(first);
            }
            state.verdict.offset = state.verdict.offset.min(all.len().saturating_sub(height));
            state.verdict.starts = starts;
            let shown: Vec<Line> = all.into_iter().skip(state.verdict.offset).take(height).collect();
            frame.render_widget(Paragraph::new(shown), body);
        }
    }
    if foot_height == foot.len() {
        frame.render_widget(Paragraph::new(foot), parts[3]);
    } else if foot_height == 1 {
        frame.render_widget(Paragraph::new(footer_lines(width).pop().unwrap_or_default()), parts[3]);
    }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::app::Service;
    use crate::handler::handle_key_events;
    use crate::message_view::tests::{app_with, draw_app, mouse, press, text};
    use crate::message_view::tests_support::loaded;
    use crate::service_message::tests::{MISSING, OLD, REFUSED, RUNS};
    use crossterm::event::MouseEventKind;

    const WIDTHS: [u16; 4] = [60, 80, 104, 160];

    fn verdict_app(sample: &str) -> App {
        let mut app = app_with(sample);
        press(&mut app, KeyCode::Char('3'));
        app
    }

    /// The sample with its verdict replaced.
    fn with_verdict(sample: &str, verdict: Value) -> String {
        let mut json: Value = serde_json::from_str(sample).unwrap();
        json["verdict"] = verdict;
        json.to_string()
    }

    /// The lines of the list, without the borders.
    fn body(screen: &[String]) -> String {
        text(screen)
    }

    #[test]
    fn the_three_states_of_a_check_are_drawn_at_60_80_104_and_160_columns() {
        for width in WIDTHS {
            let shown = body(&draw_app(&mut verdict_app(REFUSED), width, 44));
            assert!(shown.contains("Verdict of this node"), "{width}: {shown}");
            assert!(shown.contains("\u{2717} NO \u{2014} 2 reasons"), "{width}: {shown}");
            assert!(shown.lines().any(|line| line.contains(" \u{2713} ") && line.contains("slot")), "a check that passes at {width}: {shown}");
            assert!(shown.lines().any(|line| line.contains(" \u{2717} ") && line.contains("architecture")), "a refusal at {width}: {shown}");
            assert!(shown.lines().any(|line| line.contains(" \u{2014} ") && line.contains("filesystem")), "a check not made at {width}: {shown}");
            assert!(shown.contains("not made: the tree is not stored here"), "the reason at {width}: {shown}");
            assert!(shown.contains("container.init.policies[0]"), "the path at {width}: {shown}");
            assert!(shown.contains("does not know"), "the message at {width}: {shown}");
            assert!(shown.contains("descriptor 0e5751c0"), "the id at {width}: {shown}");
            assert!(shown.contains("no file"), "a setting with no file at {width}: {shown}");
            assert!(shown.contains("REASON 3.7"), "the rule at {width}: {shown}");
            assert!(shown.contains("policies.check_list") && shown.contains("Source: nodo inspect"), "the source at {width}: {shown}");
        }
    }

    #[test]
    fn a_service_that_runs_says_yes_and_counts_the_checks_that_were_not_made() {
        for width in WIDTHS {
            let shown = body(&draw_app(&mut verdict_app(RUNS), width, 44));
            assert!(shown.contains("\u{2713} YES"), "{width}: {shown}");
            assert!(shown.contains("1 check not made"), "{width}: {shown}");
            assert!(!shown.contains("\u{2717}"), "no refusal at {width}: {shown}");
        }
    }

    #[test]
    fn the_answer_counts_one_reason_in_the_singular() {
        let shown = body(&draw_app(&mut verdict_app(MISSING), 104, 44));
        assert!(shown.contains("\u{2717} NO \u{2014} 1 reason"), "{shown}");
        assert!(!shown.contains("1 reasons"), "{shown}");
    }

    #[test]
    fn a_refused_setting_names_its_file_when_the_contract_has_it_and_says_not_used() {
        // The descriptor of the refused policy is a file of the fixture contract.
        let json: Value = serde_json::from_str(MISSING).unwrap();
        let id = json["verdict"]["checks"].as_array().unwrap().iter().find_map(|c| c.get("descriptor_id")).unwrap().as_str().unwrap().to_string();
        let mut app = verdict_app(MISSING);
        let contract = app.service_message.loaded.as_ref().unwrap().contract.clone();
        let file = contract.descriptors.find(&id).map(|at| contract.descriptors.files[at].rel_name().to_string());
        let shown = body(&draw_app(&mut app, 104, 44));
        match file {
            Some(file) => {
                assert!(shown.contains(&format!("\u{2192} {file}")), "{shown}");
                assert!(shown.contains("(\u{25cb} exists, not used)"), "{shown}");
            }
            None => assert!(shown.contains("(! no file)"), "{shown}"),
        }
    }

    #[test]
    fn a_descriptor_is_shown_as_used_only_when_the_json_says_so() {
        let mut json: Value = serde_json::from_str(REFUSED).unwrap();
        let id = json["verdict"]["checks"][1]["descriptor_id"].as_str().unwrap().to_string();
        for place in json["descriptors"].as_array_mut().unwrap() {
            place["id"] = Value::String(id.clone());
            place["node"] = serde_json::json!({"state": "used"});
        }
        let shown = body(&draw_app(&mut verdict_app(&json.to_string()), 104, 44));
        assert!(shown.contains("(\u{25cf} used)"), "{shown}");
        let shown = body(&draw_app(&mut verdict_app(REFUSED), 104, 44));
        assert!(!shown.contains("(\u{25cf} used)"), "{shown}");
    }

    #[test]
    fn a_verdict_check_is_never_a_tick_when_the_json_does_not_say_ok() {
        let sample = with_verdict(
            RUNS,
            serde_json::json!({"runs": false, "reasons": [], "checks": [
                {"check": "a", "path": "container.architecture", "ok": null, "message": "m1"},
                {"check": "b", "path": "network", "ok": false, "message": "m2"}]}),
        );
        let shown = body(&draw_app(&mut verdict_app(&sample), 104, 44));
        // The tick shows in the header of the tabs only if the JSON says that it runs.
        assert!(!shown.contains('\u{2713}'), "{shown}");
        assert!(shown.contains("0 reasons"), "{shown}");
    }

    #[test]
    fn a_verdict_that_was_not_computed_says_why() {
        for width in WIDTHS {
            let shown = body(&draw_app(&mut verdict_app(OLD), width, 40));
            assert!(shown.contains("not computed"), "{width}: {shown}");
            assert!(shown.contains("old format"), "{width}: {shown}");
            assert!(shown.contains("a policy has no formal"), "{width}: {shown}");
            assert!(!shown.contains("YES"), "{width}: {shown}");
        }
        let sample = with_verdict(RUNS, Value::Null);
        let shown = body(&draw_app(&mut verdict_app(&sample), 104, 40));
        assert!(shown.contains("not computed"), "{shown}");
        assert!(shown.contains("The command gave no verdict"), "{shown}");
    }

    #[test]
    fn enter_goes_to_the_field_of_the_check() {
        let mut app = verdict_app(REFUSED);
        press(&mut app, KeyCode::Down);
        assert_eq!(app.service_message.verdict.selected, 1);
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.service_message.tab, Tab::Message);
        assert_eq!(app.service_message.selected, "container.init.policies[0]");
        assert!(app.status.contains("Went to container.init.policies[0]"), "{}", app.status);
        let shown = text(&draw_app(&mut app, 104, 50));
        assert!(shown.contains("made-up"), "{shown}");
    }

    #[test]
    fn enter_on_a_path_with_no_node_says_so_in_the_status_line() {
        let sample = with_verdict(
            RUNS,
            serde_json::json!({"runs": false, "reasons": [], "checks": [
                {"check": "x", "path": "nowhere.at.all", "ok": false, "message": "m"}]}),
        );
        let mut app = verdict_app(&sample);
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.service_message.tab, Tab::Verdict);
        assert!(app.status.contains("No node for nowhere.at.all"), "{}", app.status);
    }

    #[test]
    fn the_keys_and_the_mouse_move_the_selection() {
        let mut app = verdict_app(REFUSED);
        draw_app(&mut app, 104, 44);
        press(&mut app, KeyCode::End);
        assert_eq!(app.service_message.verdict.selected, 4);
        press(&mut app, KeyCode::Home);
        assert_eq!(app.service_message.verdict.selected, 0);
        press(&mut app, KeyCode::PageDown);
        assert!(app.service_message.verdict.selected > 0);
        press(&mut app, KeyCode::Home);
        // A click on the line of the third check selects it.
        let area = app.service_message.tree_area;
        let starts = app.service_message.verdict.starts.clone();
        mouse(&mut app, MouseEventKind::Down(crossterm::event::MouseButton::Left), area.x + 4, area.y + starts[2] as u16);
        assert_eq!(app.service_message.verdict.selected, 2);
        mouse(&mut app, MouseEventKind::ScrollDown, area.x + 4, area.y + 1);
        assert_eq!(app.service_message.verdict.selected, 3);
        // The selection stays inside the list.
        for _ in 0..20 {
            press(&mut app, KeyCode::Down);
        }
        assert_eq!(app.service_message.verdict.selected, 4);
    }

    #[test]
    fn a_long_list_scrolls_to_keep_the_selection_on_the_screen() {
        let mut app = verdict_app(REFUSED);
        for _ in 0..4 {
            press(&mut app, KeyCode::Down);
        }
        let shown = text(&draw_app(&mut app, 60, 16));
        assert!(shown.contains("network"), "the last check at 60x16: {shown}");
    }

    #[test]
    fn c_copies_the_id_of_the_descriptor_of_the_check() {
        let mut app = verdict_app(REFUSED);
        press(&mut app, KeyCode::Char('c'));
        assert!(app.status.contains("names no descriptor"), "{}", app.status);
        press(&mut app, KeyCode::Down);
        press(&mut app, KeyCode::Char('c'));
        assert!(app.status.starts_with("Copied"), "{}", app.status);
        assert!(app.status.contains("0e5751c0"), "{}", app.status);
    }

    #[test]
    fn the_footer_and_the_menu_document_the_keys_of_the_tab() {
        let app = verdict_app(REFUSED);
        let footer = crate::message_view::controls(&app.service_message);
        for hint in ["go to the field", "r read again", "Esc back"] {
            assert!(footer.contains(hint), "{footer}");
        }
        for item in crate::context_menu::verdict_actions() {
            assert!(matches!(item.key, KeyCode::Enter | KeyCode::Tab | KeyCode::Esc | KeyCode::Char('c' | 'r' | '1')));
        }
    }

    // -- the column of the list ----------------------------------------------

    fn list_app() -> App {
        let mut app = App::default();
        app.tabs.select_page(Page::Services);
        let service = |n: u8, tag: &str| Service {
            id: format!("{:02x}", n).repeat(32),
            tag: tag.to_string(),
            size_bytes: 4096,
            total_size_bytes: None,
        };
        app.services = crate::app::StatefulList::with_items(vec![service(1, "runs"), service(2, "refused"), service(3, "never-opened")]);
        app.services.next();
        app
    }

    /// Finish the task of the view with the JSON `sample`, as if the command had run.
    fn finish_with(rt: &tokio::runtime::Runtime, app: &mut App, sample: &str) {
        let mut result = loaded(sample);
        result.service_id = app.service_message.service.id.clone();
        if let Some(task) = app.service_message.task.take() {
            task.abort();
        }
        rt.block_on(async {
            app.service_message.task = Some(tokio::spawn(async move { result }));
            while !app.service_message.task.as_ref().unwrap().is_finished() {
                tokio::task::yield_now().await;
            }
            app.poll_message_task().await;
        });
    }

    fn row_with(screen: &[String], tag: &str) -> String {
        screen.iter().find(|line| line.contains(tag)).cloned().unwrap_or_default()
    }

    #[test]
    fn the_column_of_the_list_shows_the_tick_the_cross_and_the_dash_and_only_m_fills_it() {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        let _guard = rt.enter();
        let key = |rt: &tokio::runtime::Runtime, app: &mut App, code| rt.block_on(handle_key_events(KeyEvent::new(code, KeyModifiers::NONE), app)).unwrap();
        let mut app = list_app();
        // Nothing was opened: the column says "not computed" for every service, and the
        // frames run no command.
        for width in [80u16, 104, 160] {
            let screen = draw_app(&mut app, width, 24);
            assert!(text(&screen).contains("Runs"), "the header at {width}: {}", text(&screen));
            for tag in ["runs", "refused", "never-opened"] {
                assert!(row_with(&screen, tag).contains('\u{2014}'), "{tag} at {width}: {}", text(&screen));
            }
        }
        assert!(app.service_message.task.is_none() && app.service_message.kept.is_empty());
        assert!(text(&draw_app(&mut app, 104, 24)).contains("This node runs it: \u{2014}"));

        // m on the first service computes its verdict, and no other.
        key(&rt, &mut app, KeyCode::Char('m'));
        assert!(app.service_message.task.is_some());
        finish_with(&rt, &mut app, RUNS);
        assert_eq!(app.service_message.kept.len(), 1);
        key(&rt, &mut app, KeyCode::Esc);
        let screen = draw_app(&mut app, 104, 24);
        assert!(row_with(&screen, "runs").contains('\u{2713}'), "{}", text(&screen));
        assert!(row_with(&screen, "refused").contains('\u{2014}'), "{}", text(&screen));
        assert!(row_with(&screen, "never-opened").contains('\u{2014}'), "{}", text(&screen));
        assert!(text(&screen).contains("This node runs it: \u{2713}"), "{}", text(&screen));

        // A service that the node refuses shows the cross.
        app.services.next();
        key(&rt, &mut app, KeyCode::Char('m'));
        finish_with(&rt, &mut app, REFUSED);
        key(&rt, &mut app, KeyCode::Esc);
        let screen = draw_app(&mut app, 104, 24);
        assert!(row_with(&screen, "refused").contains('\u{2717}'), "{}", text(&screen));
        assert!(row_with(&screen, "runs").contains('\u{2713}'), "{}", text(&screen));
        assert!(text(&screen).contains("This node runs it: \u{2717}"), "{}", text(&screen));

        // A service in the old format has no verdict: the column stays on the dash.
        app.services.next();
        key(&rt, &mut app, KeyCode::Char('m'));
        finish_with(&rt, &mut app, OLD);
        key(&rt, &mut app, KeyCode::Esc);
        let screen = draw_app(&mut app, 104, 24);
        assert!(row_with(&screen, "never-opened").contains('\u{2014}'), "{}", text(&screen));
        assert_eq!(app.service_message.kept.len(), 3);
    }

    #[test]
    fn a_second_m_reuses_the_kept_data_and_r_reads_the_command_again() {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        let _guard = rt.enter();
        let key = |rt: &tokio::runtime::Runtime, app: &mut App, code| rt.block_on(handle_key_events(KeyEvent::new(code, KeyModifiers::NONE), app)).unwrap();
        let mut app = list_app();
        key(&rt, &mut app, KeyCode::Char('m'));
        finish_with(&rt, &mut app, RUNS);
        key(&rt, &mut app, KeyCode::Esc);
        // The second m starts no command.
        key(&rt, &mut app, KeyCode::Char('m'));
        assert!(app.service_message.open);
        assert!(app.service_message.task.is_none(), "the kept data was used");
        assert!(app.service_message.is_ready());
        assert!(text(&draw_app(&mut app, 104, 30)).contains("Service message"));
        // r runs the command again and drops the kept verdict until it ends.
        key(&rt, &mut app, KeyCode::Char('r'));
        assert!(app.service_message.task.is_some());
        assert!(app.service_message.loaded.is_none());
        assert!(app.service_message.kept.is_empty());
        finish_with(&rt, &mut app, REFUSED);
        assert_eq!(app.service_message.verdict_of(&app.service_message.service.id.clone()), Some(false));
        // A command that fails keeps nothing.
        key(&rt, &mut app, KeyCode::Char('r'));
        if let Some(task) = app.service_message.task.take() {
            task.abort();
        }
        assert!(app.service_message.kept.is_empty());
    }

    #[test]
    fn the_column_is_part_of_the_services_table_at_every_width_when_it_fits() {
        for width in [40u16, 60, 80, 104, 160] {
            let mut app = list_app();
            let screen = draw_app(&mut app, width, 24);
            let header = row_with(&screen, "Tag");
            assert!(header.contains("Runs"), "the column fits at {width}: {header}");
            assert!(header.contains("Tag"), "{width}: {header}");
        }
    }

    /// Every file under `dir` with its bytes.
    fn snapshot(dir: &std::path::Path, into: &mut Vec<(std::path::PathBuf, Vec<u8>)>) {
        let mut entries: Vec<_> = std::fs::read_dir(dir).unwrap().filter_map(Result::ok).collect();
        entries.sort_by_key(|entry| entry.path());
        for entry in entries {
            let path = entry.path();
            if path.is_dir() {
                snapshot(&path, into);
            } else {
                into.push((path.clone(), std::fs::read(&path).unwrap_or_default()));
            }
        }
    }

    #[test]
    fn the_view_changes_no_file() {
        let dir = crate::offer::fixture::contract();
        let mut before = Vec::new();
        snapshot(&dir, &mut before);
        let mut app = verdict_app(REFUSED);
        for width in WIDTHS {
            draw_app(&mut app, width, 40);
        }
        for key in [KeyCode::Down, KeyCode::Enter, KeyCode::Char('v'), KeyCode::Char('c'), KeyCode::Char('b'), KeyCode::Char('1')] {
            press(&mut app, key);
        }
        let mut after = Vec::new();
        snapshot(&dir, &mut after);
        assert_eq!(before, after);
    }
}
