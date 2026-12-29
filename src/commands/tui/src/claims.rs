//! The CLAIMS page: the claims of synonym and of subset between descriptors.
//!
//! The node keeps three tables: the claims, the claims that each proof of a derived claim
//! needs (the basis), and the sources of each claim. The page shows the three with the same
//! columns as `nodo claims list`.
//!
//! The page reads them with `nodo claims list --json`, as a child process off the UI
//! thread, like `ledger.rs`. It marks and removes a `root` claim with
//! `nodo claims accept` and `nodo claims remove`. The page never writes the tables:
//! the cascade of the basis is in Python.

use crate::app::{App, InputMode, Page, PendingAction};
use crate::layout_util::Column;
use crate::ledger::{field_text, parse_object, run_json, step};
use crate::ui::{
    accent, bad, fitted_table, muted, section_block, selected_style, text_colour, warn, TextCell,
};
use ratatui::prelude::*;
use ratatui::widgets::{Paragraph, Table, TableState, Wrap};
use serde_json::Value;
use std::time::{Duration, Instant};
use tokio::task::JoinHandle;

/// How often the tables are re-read while the page is on screen.
const REFRESH: Duration = Duration::from_secs(30);

/// The kinds of a claim, as the node writes them.
pub const KINDS: [&str; 3] = ["equal", "remote_subset", "local_subset"];

/// The source that the operator gives, as the node writes it.
pub const OPERATOR: &str = "operator";

/// One row of `descriptor_claim`.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Claim {
    pub remote_id: String,
    pub local_id: String,
    pub kind: String,
    pub trust: String,
    pub reputation: Option<f64>,
    pub updated_at: String,
}

/// One row of `descriptor_claim_basis`: a claim, one of its proofs, and one pair that
/// this proof needs.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Basis {
    pub claim_remote_id: String,
    pub claim_local_id: String,
    pub claim_kind: String,
    pub proof: String,
    pub pair_remote_id: String,
    pub pair_local_id: String,
    pub pair_kind: String,
}

/// One row of `descriptor_claim_source`.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Source {
    pub remote_id: String,
    pub local_id: String,
    pub kind: String,
    pub source: String,
    pub note: String,
    pub created_at: String,
}

/// The three tables, as `nodo claims list --json` reports them.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Tables {
    pub claims: Vec<Claim>,
    pub basis: Vec<Basis>,
    pub sources: Vec<Source>,
}

fn rows<'a>(value: &'a Value, name: &str) -> Result<&'a Vec<Value>, String> {
    value
        .get(name)
        .and_then(Value::as_array)
        .ok_or_else(|| format!("nodo claims list returned no `{name}` list"))
}

/// Parse `nodo claims list --json`.
pub fn parse_tables(output: &str) -> Result<Tables, String> {
    let value = parse_object(output)?;
    let claims = rows(&value, "claims")?
        .iter()
        .map(|row| Claim {
            remote_id: field_text(row, "remote_id"),
            local_id: field_text(row, "local_id"),
            kind: field_text(row, "kind"),
            trust: field_text(row, "trust"),
            reputation: row.get("reputation").and_then(Value::as_f64),
            updated_at: field_text(row, "updated_at"),
        })
        .collect();
    let basis = rows(&value, "basis")?
        .iter()
        .map(|row| Basis {
            claim_remote_id: field_text(row, "claim_remote_id"),
            claim_local_id: field_text(row, "claim_local_id"),
            claim_kind: field_text(row, "claim_kind"),
            proof: field_text(row, "proof"),
            pair_remote_id: field_text(row, "pair_remote_id"),
            pair_local_id: field_text(row, "pair_local_id"),
            pair_kind: field_text(row, "pair_kind"),
        })
        .collect();
    let sources = rows(&value, "sources")?
        .iter()
        .map(|row| Source {
            remote_id: field_text(row, "remote_id"),
            local_id: field_text(row, "local_id"),
            kind: field_text(row, "kind"),
            source: field_text(row, "source"),
            note: field_text(row, "note"),
            created_at: field_text(row, "created_at"),
        })
        .collect();
    Ok(Tables { claims, basis, sources })
}

/// The arguments of `nodo claims accept` for one typed line.
///
/// The line is `<remote_id> <local_id> <kind> [note]`. The note is the rest of the
/// line and is optional.
pub fn accept_args(line: &str) -> Result<Vec<String>, String> {
    let usage = "Type: <remote_id> <local_id> <kind> [note]";
    let mut words = line.trim().splitn(4, char::is_whitespace);
    let (Some(remote), Some(local), Some(kind)) = (words.next(), words.next(), words.next())
    else {
        return Err(usage.to_string());
    };
    if remote.is_empty() || local.is_empty() {
        return Err(usage.to_string());
    }
    if !KINDS.contains(&kind) {
        return Err(format!("The kind is one of: {}", KINDS.join(", ")));
    }
    let mut args = ["claims", "accept", remote, local, "--kind", kind, "--json"]
        .map(String::from)
        .to_vec();
    if let Some(note) = words.next().map(str::trim).filter(|note| !note.is_empty()) {
        args.extend(["--note".to_string(), note.to_string()]);
    }
    Ok(args)
}

/// The arguments of `nodo claims remove` for one claim.
pub fn remove_args(claim: &Claim) -> Vec<String> {
    ["claims", "remove", &claim.remote_id, &claim.local_id, "--kind", &claim.kind, "--json"]
        .map(String::from)
        .to_vec()
}

/// The status line after `nodo claims accept` or `nodo claims remove`.
///
/// Both print one JSON object with `--json`, and its `error` is on stdout.
pub fn outcome_status(label: &str, success: bool, stdout: &str, stderr: &str) -> String {
    let document = crate::app::report_line(stdout)
        .and_then(|line| serde_json::from_str::<Value>(line).ok());
    let error = document
        .as_ref()
        .and_then(|doc| doc.get("error"))
        .and_then(Value::as_str)
        .map(ToString::to_string);
    if !success || error.is_some() {
        let reason = error
            .or_else(|| {
                stderr.lines().map(str::trim).find(|l| !l.is_empty()).map(ToString::to_string)
            })
            .unwrap_or_else(|| "no reason given".to_string());
        return format!("{label} failed: {reason}");
    }
    let stays = document.as_ref().and_then(|doc| doc.get("claim")).is_some_and(Value::is_object)
        && document.as_ref().and_then(|doc| doc.get("removed")).is_some();
    if stays {
        format!("{label} completed: the claim stays, it has another source")
    } else {
        format!("{label} completed")
    }
}

/// A short form of an id `<type>:<digest>`: the type and the start of the digest.
pub fn short_id(id: &str) -> String {
    match id.split_once(':') {
        Some((kind, digest)) => {
            let head: String = digest.chars().take(8).collect();
            format!("{kind}:{head}")
        }
        None => id.chars().take(12).collect(),
    }
}

/// The names of the sources of one claim, in table order.
pub fn sources_of<'a>(tables: &'a Tables, claim: &Claim) -> Vec<&'a Source> {
    tables
        .sources
        .iter()
        .filter(|s| {
            s.remote_id == claim.remote_id && s.local_id == claim.local_id && s.kind == claim.kind
        })
        .collect()
}

/// Whether the claim has an `operator` source: the only one that the operator removes.
pub fn has_operator_source(tables: &Tables, claim: &Claim) -> bool {
    sources_of(tables, claim).iter().any(|s| s.source == OPERATOR)
}

/// What the CLAIMS page holds: the three tables, the read error and the read in flight.
#[derive(Default)]
pub struct ClaimsState {
    pub tables: Tables,
    pub error: String,
    pub loaded: bool,
    /// The cursor of the claims table.
    pub table: TableState,
    pub(crate) last_refresh: Option<Instant>,
    task: Option<JoinHandle<Result<Tables, String>>>,
}

impl std::fmt::Debug for ClaimsState {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ClaimsState")
            .field("claims", &self.tables.claims.len())
            .field("basis", &self.tables.basis.len())
            .field("sources", &self.tables.sources.len())
            .finish()
    }
}

impl ClaimsState {
    /// The claim under the cursor.
    pub fn selected_claim(&self) -> Option<&Claim> {
        self.table.selected().and_then(|index| self.tables.claims.get(index))
    }

    pub(crate) fn set_tables(&mut self, tables: Tables) {
        let keep = self
            .selected_claim()
            .map(|c| (c.remote_id.clone(), c.local_id.clone(), c.kind.clone()));
        self.tables = tables;
        let index = keep
            .and_then(|(remote, local, kind)| {
                self.tables
                    .claims
                    .iter()
                    .position(|c| c.remote_id == remote && c.local_id == local && c.kind == kind)
            })
            .or(if self.tables.claims.is_empty() { None } else { Some(0) });
        self.table.select(index);
    }
}

impl App {
    /// ↑/↓ on CLAIMS: the cursor of the claims table.
    pub fn claims_move(&mut self, delta: i32) {
        let len = self.claims.tables.claims.len();
        step(&mut self.claims.table, len, delta);
    }

    /// `a` on CLAIMS: ask for the ids and the kind of a claim to mark as `root`.
    pub fn open_accept_claim(&mut self) {
        if self.page() != Page::Claims {
            return;
        }
        if self.command_running() {
            self.status = "Busy: a command is already running".to_string();
            return;
        }
        self.input_title =
            "Mark as root: <remote_id> <local_id> <kind: equal|remote_subset|local_subset> [note]"
                .to_string();
        self.input_mode = InputMode::NewClaim;
        self.input.clear();
        self.edit_kind = crate::app::EditKind::Text;
    }

    /// Enter in the prompt of `a`: run `nodo claims accept`.
    pub(crate) fn submit_accept_claim(&mut self) {
        match accept_args(&self.input) {
            Ok(args) => {
                self.close_input();
                self.claims.last_refresh = None;
                self.spawn_command(
                    crate::app::CommandKind::Claims,
                    "Mark claim as root".to_string(),
                    args,
                );
            }
            Err(message) => self.status = message,
        }
    }

    /// `d` on CLAIMS: confirm, then `nodo claims remove` for the selected claim.
    pub fn open_remove_claim_confirm(&mut self) {
        if self.page() != Page::Claims {
            return;
        }
        if self.command_running() {
            self.status = "Busy: a command is already running".to_string();
            return;
        }
        let Some(claim) = self.claims.selected_claim().cloned() else {
            self.status = "Select a claim first".to_string();
            return;
        };
        if !has_operator_source(&self.claims.tables, &claim) {
            self.status = "The claim has no operator source. Nothing to remove.".to_string();
            return;
        }
        let label = format!(
            "{} {} {}",
            short_id(&claim.remote_id),
            claim.kind,
            short_id(&claim.local_id)
        );
        self.input_mode = InputMode::Confirm;
        self.input_title = format!(
            "Remove the operator source of {label}? Claims that need it go too. (y/N)"
        );
        self.pending_action = Some(PendingAction::RemoveClaim { claim: Box::new(claim), label });
    }

    /// Collect a finished read and start one when due. Called on every tick; only reads
    /// while the CLAIMS page is on screen. `force` is the `r` key.
    pub(crate) async fn refresh_claims(&mut self, force: bool) {
        if self.claims.task.as_ref().is_some_and(|t| t.is_finished()) {
            let task = self.claims.task.take().unwrap();
            match task.await {
                Ok(Ok(tables)) => {
                    self.claims.error.clear();
                    self.claims.set_tables(tables);
                }
                Ok(Err(error)) => self.claims.error = error,
                Err(error) => self.claims.error = format!("Claims read failed: {error}"),
            }
            self.claims.loaded = true;
        }
        if self.page() != Page::Claims {
            return;
        }
        let due = self.claims.last_refresh.map_or(true, |at| at.elapsed() >= REFRESH);
        if self.claims.task.is_none() && (force || due) {
            self.claims.last_refresh = Some(Instant::now());
            self.claims.task = Some(tokio::spawn(async {
                let args = ["claims", "list", "--json"].map(String::from).to_vec();
                parse_tables(&run_json(args, "nodo claims list").await?)
            }));
        }
    }
}

// --- Drawing ---------------------------------------------------------------

const CLAIM_COLUMNS: [Column; 6] = [
    Column::new("Remote", Constraint::Length(17), 12, 0),
    Column::new("Kind", Constraint::Length(14), 8, 1),
    Column::new("Local", Constraint::Length(17), 12, 2),
    Column::new("Trust", Constraint::Length(11), 7, 3),
    Column::new("Reputation", Constraint::Length(10), 10, 5),
    Column::new("Updated", Constraint::Min(16), 10, 4),
];

const BASIS_COLUMNS: [Column; 7] = [
    Column::new("Claim remote", Constraint::Length(17), 12, 0),
    Column::new("Kind", Constraint::Length(14), 8, 1),
    Column::new("Claim local", Constraint::Length(17), 12, 2),
    Column::new("Proof", Constraint::Length(8), 6, 3),
    Column::new("Pair remote", Constraint::Length(17), 12, 4),
    Column::new("Pair kind", Constraint::Length(14), 9, 5),
    Column::new("Pair local", Constraint::Min(17), 12, 6),
];

const SOURCE_COLUMNS: [Column; 6] = [
    Column::new("Remote", Constraint::Length(17), 12, 0),
    Column::new("Kind", Constraint::Length(14), 8, 1),
    Column::new("Local", Constraint::Length(17), 12, 2),
    Column::new("Source", Constraint::Length(11), 8, 3),
    Column::new("Created", Constraint::Length(19), 10, 5),
    Column::new("Note", Constraint::Min(8), 4, 4),
];

fn claim_row(claim: &Claim) -> (Vec<TextCell>, Style) {
    let style = if claim.trust == "root" {
        Style::default().fg(warn())
    } else {
        Style::default()
    };
    let reputation = claim.reputation.map(|r| format!("{r:.3}")).unwrap_or_default();
    let cells = vec![
        short_id(&claim.remote_id).into(),
        claim.kind.clone().into(),
        short_id(&claim.local_id).into(),
        claim.trust.clone().into(),
        reputation.into(),
        claim.updated_at.clone().into(),
    ];
    (cells, style)
}

fn basis_row(row: &Basis) -> (Vec<TextCell>, Style) {
    let cells = vec![
        short_id(&row.claim_remote_id).into(),
        row.claim_kind.clone().into(),
        short_id(&row.claim_local_id).into(),
        row.proof.chars().take(8).collect::<String>().into(),
        short_id(&row.pair_remote_id).into(),
        row.pair_kind.clone().into(),
        short_id(&row.pair_local_id).into(),
    ];
    (cells, Style::default())
}

fn source_row(row: &Source) -> (Vec<TextCell>, Style) {
    let cells = vec![
        short_id(&row.remote_id).into(),
        row.kind.clone().into(),
        short_id(&row.local_id).into(),
        row.source.clone().into(),
        row.created_at.clone().into(),
        row.note.clone().into(),
    ];
    (cells, Style::default())
}

/// The detail card of the selected claim: its full ids and its sources.
pub fn claim_detail(tables: &Tables, claim: Option<&Claim>) -> Vec<Line<'static>> {
    let Some(claim) = claim else {
        return vec![Line::from(Span::styled(
            "Select a claim to read its ids and sources.",
            Style::default().fg(muted()),
        ))];
    };
    let names: Vec<&str> = sources_of(tables, claim).iter().map(|s| s.source.as_str()).collect();
    let sources = if names.is_empty() { "none".to_string() } else { names.join(", ") };
    vec![
        Line::from(Span::styled(
            format!("{} {}", claim.kind, claim.trust),
            Style::default().fg(text_colour()),
        )),
        Line::from(Span::styled(format!("remote {}", claim.remote_id), Style::default().fg(text_colour()))),
        Line::from(Span::styled(format!("local  {}", claim.local_id), Style::default().fg(text_colour()))),
        Line::from(Span::styled(format!("sources {sources}"), Style::default().fg(muted()))),
    ]
}

fn note(text: String, colour: Color) -> Paragraph<'static> {
    Paragraph::new(Span::styled(text, Style::default().fg(colour))).wrap(Wrap { trim: true })
}

/// What an empty or failed block says instead of rows.
fn empty_text(error: &str, loaded: bool, empty: &str) -> (String, Color) {
    if !error.is_empty() {
        (format!("Cannot read the claims: {error}"), bad())
    } else if !loaded {
        ("Reading the claims\u{2026}".to_string(), muted())
    } else {
        (empty.to_string(), muted())
    }
}

/// One block that holds a table, or the reason that it holds none.
fn draw_block(
    frame: &mut Frame,
    title: String,
    state: (&str, bool),
    empty: &str,
    table: Option<(Table<'static>, &mut TableState)>,
    area: Rect,
) {
    let block = section_block(title, accent());
    match table {
        None => {
            let inner = block.inner(area);
            frame.render_widget(block, area);
            let (text, colour) = empty_text(state.0, state.1, empty);
            frame.render_widget(note(text, colour), inner);
        }
        Some((table, cursor)) => {
            let table = table.block(block).highlight_style(selected_style()).highlight_symbol("\u{25b8} ");
            frame.render_stateful_widget(table, area, cursor);
        }
    }
}

/// The CLAIMS page: the claims, the detail of the selected one, the basis and the
/// sources. Shows `nodo claims list --json`.
pub fn draw(frame: &mut Frame, app: &mut App, area: Rect) {
    if area.width == 0 || area.height == 0 {
        return;
    }
    let state = &mut app.claims;
    let mut basis_cursor = TableState::default();
    let mut source_cursor = TableState::default();
    let detail = claim_detail(&state.tables, state.selected_claim());
    let heights = crate::layout_util::allocate_heights(
        area.height,
        &[
            (5, state.tables.claims.len() as u16 + 4),
            (3, detail.len() as u16 + 2),
            (4, state.tables.basis.len() as u16 + 4),
            (4, state.tables.sources.len() as u16 + 4),
        ],
        &[0, 3, 2, 1],
    );
    let parts = crate::layout_util::stack(area, &heights);
    if parts[0].height > 0 {
        let title = format!(" CLAIMS \u{2022} {} ", state.tables.claims.len());
        let table = if state.tables.claims.is_empty() {
            None
        } else {
            let rows = state.tables.claims.iter().map(claim_row).collect();
            let (table, _) = fitted_table(&CLAIM_COLUMNS, rows, parts[0], state.table.selected().is_some());
            Some((table, &mut state.table))
        };
        let (error, loaded) = (state.error.clone(), state.loaded);
        draw_block(
            frame,
            title,
            (&error, loaded),
            "No claim is stored. Press a to mark one as root.",
            table,
            parts[0],
        );
    }
    if parts[1].height > 0 {
        let block = section_block(" SELECTED CLAIM ", muted());
        frame.render_widget(Paragraph::new(detail).block(block).wrap(Wrap { trim: true }), parts[1]);
    }
    if parts[2].height > 0 {
        let title = format!(" BASIS \u{2022} {} ", state.tables.basis.len());
        let table = if state.tables.basis.is_empty() {
            None
        } else {
            let rows = state.tables.basis.iter().map(basis_row).collect();
            let (table, _) = fitted_table(&BASIS_COLUMNS, rows, parts[2], false);
            Some((table, &mut basis_cursor))
        };
        let (error, loaded) = (state.error.clone(), state.loaded);
        draw_block(frame, title, (&error, loaded), "No derived claim needs another claim.", table, parts[2]);
    }
    if parts[3].height > 0 {
        let title = format!(" SOURCES \u{2022} {} ", state.tables.sources.len());
        let table = if state.tables.sources.is_empty() {
            None
        } else {
            let rows = state.tables.sources.iter().map(source_row).collect();
            let (table, _) = fitted_table(&SOURCE_COLUMNS, rows, parts[3], false);
            Some((table, &mut source_cursor))
        };
        let (error, loaded) = (state.error.clone(), state.loaded);
        draw_block(frame, title, (&error, loaded), "No source is stored.", table, parts[3]);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ROOT: &str = "sha256:aaaaaaaabbbbbbbbccccccccdddddddd";
    const LOCAL: &str = "sha256:11111111222222223333333344444444";
    const OTHER: &str = "sha256:99999999888888887777777766666666";

    fn listing() -> String {
        format!(
            r#"{{"claims":[
{{"remote_id":"{ROOT}","local_id":"{LOCAL}","kind":"equal","trust":"root","reputation":null,"updated_at":"2026-12-20 10:00:00"}},
{{"remote_id":"{OTHER}","local_id":"{LOCAL}","kind":"local_subset","trust":"derived","reputation":0.5,"updated_at":"2026-12-20 11:00:00"}}],
"basis":[{{"claim_remote_id":"{OTHER}","claim_local_id":"{LOCAL}","claim_kind":"local_subset","proof":"0f1e2d3c","pair_remote_id":"{ROOT}","pair_local_id":"{LOCAL}","pair_kind":"equal"}}],
"sources":[
{{"remote_id":"{ROOT}","local_id":"{LOCAL}","kind":"equal","source":"operator","note":"same bytes","created_at":"2026-12-20 10:00:00"}},
{{"remote_id":"{ROOT}","local_id":"{LOCAL}","kind":"equal","source":"opinion","note":null,"created_at":"2026-12-20 10:30:00"}},
{{"remote_id":"{OTHER}","local_id":"{LOCAL}","kind":"local_subset","source":"derivation","note":null,"created_at":"2026-12-20 11:00:00"}}]}}"#
        )
    }

    #[test]
    fn the_three_tables_parse_with_nulls() {
        let tables = parse_tables(&listing()).unwrap();
        assert_eq!(tables.claims.len(), 2);
        assert_eq!(tables.basis.len(), 1);
        assert_eq!(tables.sources.len(), 3);
        assert_eq!(tables.claims[0].reputation, None);
        assert_eq!(tables.claims[1].reputation, Some(0.5));
        assert_eq!(tables.basis[0].proof, "0f1e2d3c");
        assert_eq!(tables.basis[0].pair_kind, "equal");
        assert_eq!(tables.sources[0].note, "same bytes");
        assert_eq!(tables.sources[1].note, "");
    }

    #[test]
    fn errors_and_empty_tables_are_told_apart() {
        assert_eq!(parse_tables(r#"{"error":"no database"}"#).unwrap_err(), "no database");
        assert!(parse_tables("").is_err());
        assert!(parse_tables(r#"{"claims":[],"basis":[]}"#).is_err());
        let empty = parse_tables(r#"{"claims":[],"basis":[],"sources":[]}"#).unwrap();
        assert_eq!(empty, Tables::default());
    }

    #[test]
    fn a_typed_line_gives_the_accept_command() {
        let args = accept_args(&format!("{ROOT} {LOCAL} equal")).unwrap();
        assert_eq!(
            args,
            ["claims", "accept", ROOT, LOCAL, "--kind", "equal", "--json"].map(String::from)
        );
        let args = accept_args(&format!("  {ROOT} {LOCAL} local_subset  I read both files ")).unwrap();
        assert_eq!(args[5], "local_subset");
        assert_eq!(args[7..], ["--note".to_string(), "I read both files".to_string()]);
    }

    #[test]
    fn a_wrong_line_is_refused_before_any_command_runs() {
        assert!(accept_args("").is_err());
        assert!(accept_args(&format!("{ROOT} {LOCAL}")).is_err());
        let error = accept_args(&format!("{ROOT} {LOCAL} same")).unwrap_err();
        assert!(error.contains("equal, remote_subset, local_subset"), "{error}");
    }

    #[test]
    fn the_remove_command_names_the_three_columns_of_the_key() {
        let claim = parse_tables(&listing()).unwrap().claims.remove(0);
        assert_eq!(
            remove_args(&claim),
            ["claims", "remove", ROOT, LOCAL, "--kind", "equal", "--json"].map(String::from)
        );
    }

    #[test]
    fn only_a_claim_with_an_operator_source_can_be_removed() {
        let tables = parse_tables(&listing()).unwrap();
        assert!(has_operator_source(&tables, &tables.claims[0]));
        assert!(!has_operator_source(&tables, &tables.claims[1]));
        assert_eq!(sources_of(&tables, &tables.claims[0]).len(), 2);
    }

    #[test]
    fn the_status_reads_the_error_from_stdout() {
        let failed = outcome_status("Mark claim as root", false, r#"{"error":"no such id"}"#, "");
        assert_eq!(failed, "Mark claim as root failed: no such id");
        let refused = outcome_status("Mark claim as root", true, r#"{"error":"two formals"}"#, "");
        assert!(refused.contains("failed: two formals"), "{refused}");
        let done = outcome_status("Remove claim", true, r#"{"removed":true,"claim":null}"#, "");
        assert_eq!(done, "Remove claim completed");
        let stays = outcome_status("Remove claim", true, r#"{"removed":true,"claim":{"trust":"reputation"}}"#, "");
        assert!(stays.contains("the claim stays"), "{stays}");
    }

    #[test]
    fn an_id_is_cut_to_its_type_and_the_start_of_its_digest() {
        assert_eq!(short_id(ROOT), "sha256:aaaaaaaa");
        assert_eq!(short_id("plain-text-id-here"), "plain-text-i");
    }

    #[test]
    fn the_cursor_follows_a_claim_across_a_re_read() {
        let mut state = ClaimsState::default();
        let tables = parse_tables(&listing()).unwrap();
        state.set_tables(tables.clone());
        assert_eq!(state.table.selected(), Some(0));
        state.table.select(Some(1));
        let mut reordered = tables;
        reordered.claims.reverse();
        state.set_tables(reordered);
        assert_eq!(state.table.selected(), Some(0), "the derived claim is first now");
        state.set_tables(Tables::default());
        assert_eq!(state.table.selected(), None);
    }

    #[test]
    fn the_page_draws_every_state_at_small_and_normal_sizes() {
        for (width, height) in [(40u16, 11u16), (60, 14), (80, 24), (120, 40)] {
            let mut app = crate::responsive_sweep::on_page(Page::Claims);
            let shown = |app: &mut App| {
                crate::responsive_sweep::text(&crate::responsive_sweep::draw(app, width, height))
            };
            app.claims.error = "no database".into();
            assert!(shown(&mut app).contains("Cannot read"), "{width}x{height}");
            app.claims.error.clear();
            app.claims.loaded = true;
            assert!(shown(&mut app).contains("No claim is stored"), "{width}x{height}");
            app.claims.set_tables(parse_tables(&listing()).unwrap());
            let text = shown(&mut app);
            assert!(text.contains("sha256:aaaa"), "{width}x{height}\n{text}");
            if height >= 24 {
                assert!(text.contains("root"), "{width}x{height}\n{text}");
                assert!(text.contains("operator"), "{width}x{height}\n{text}");
                assert!(text.contains("SOURCES"), "{width}x{height}\n{text}");
            }
        }
    }

    #[test]
    fn a_mark_and_a_removal_ask_through_the_same_modals_as_the_other_pages() {
        let mut app = crate::responsive_sweep::on_page(Page::Claims);
        app.open_accept_claim();
        assert_eq!(app.input_mode, InputMode::NewClaim);
        app.input = "only-one-word".into();
        app.submit_accept_claim();
        assert_eq!(app.input_mode, InputMode::NewClaim, "a wrong line keeps the prompt open");
        app.close_input();

        app.open_remove_claim_confirm();
        assert_eq!(app.input_mode, InputMode::Normal, "nothing is selected");
        app.claims.set_tables(parse_tables(&listing()).unwrap());
        app.claims.table.select(Some(1));
        app.open_remove_claim_confirm();
        assert_eq!(app.input_mode, InputMode::Normal, "a derived claim has no operator source");
        app.claims.table.select(Some(0));
        app.open_remove_claim_confirm();
        assert_eq!(app.input_mode, InputMode::Confirm);
        let action = app.pending_action.clone().expect("a pending removal");
        let (label, args) = crate::app::pending_command(action).unwrap();
        assert!(label.starts_with("Remove claim"), "{label}");
        assert_eq!(args[..2], ["claims".to_string(), "remove".to_string()]);
    }
}
