//! The ACCEPTED tab of the OFFER page: the services that the node agrees to run, by place
//! of the service (issue #700, design 2).
//!
//! The node does not announce this list. Only the operator sees it here. The data is the
//! `services` of `nodo offer --json` (what the code uses) joined by id with the files of
//! `contract/descriptors/` (what exists). This file builds the rows of the tree and the
//! lines of the detail. The tree and the detail pane are the ones of the ANNOUNCEMENT
//! tab: `offer.rs` draws them.

use super::*;

/// The places of a list of settings, each with the folder of `contract/descriptors/policies/`
/// that holds its files (`contract/descriptors/policies/REASON.md`: "The folder gives the
/// place"). The name is the place as `src/utils/policies.py` writes it, and as `nodo offer
/// --json` lists it in `places`. A place that is not here but is in the JSON is shown with
/// no folder. The test `every_policy_folder_has_a_place` fails when a folder has no place.
pub const PLACES: [(&str, &str); 10] = [
    ("api.slot", "api_slot"),
    ("filesystem.root", "filesystem_root"),
    ("filesystem.directory", "filesystem_entry"),
    ("init", "container_init"),
    ("device", "device"),
    ("network", "network"),
    ("configuration", "configuration"),
    ("tunnel_request", "tunnel_request"),
    ("recursion_guard", "recursion_guard"),
    ("balance_statement_request", "balance_statement_request"),
];

const POLICIES: &str = "policies";

/// The rule of the settings. The text is the one of the issue.
const RULE: &str = "Rule: a service with a setting that this node does not use is refused, and the answer gives the descriptor of the setting.";

/// A group of rows in the tree.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Section {
    Settings,
    Architectures,
    Devices,
    PaymentProtocols,
    Ledgers,
}

impl Section {
    pub const ALL: [Section; 5] = [
        Section::Settings,
        Section::Architectures,
        Section::Devices,
        Section::PaymentProtocols,
        Section::Ledgers,
    ];

    fn title(self) -> &'static str {
        match self {
            Section::Settings => "Service settings",
            Section::Architectures => "Architectures",
            Section::Devices => "Devices",
            Section::PaymentProtocols => "Payment protocols",
            Section::Ledgers => "Ledgers",
        }
    }

    /// The key of the list in `services` of the JSON.
    fn list(self) -> &'static str {
        match self {
            Section::Settings => "settings",
            Section::Architectures => "architectures",
            Section::Devices => "devices",
            Section::PaymentProtocols => "payment_protocols",
            Section::Ledgers => "ledgers",
        }
    }

    /// The folder of `contract/descriptors/` that holds the files of the section. The
    /// settings have one folder for each place.
    fn folder(self) -> Option<&'static str> {
        match self {
            Section::Settings => None,
            Section::Architectures => Some("architectures"),
            Section::Devices => Some("architectures/devices"),
            Section::PaymentProtocols => Some("contracts/payment"),
            Section::Ledgers => Some("ledgers"),
        }
    }
}

pub fn section_key(section: Section) -> String {
    format!("a:{}", section.list())
}

pub fn place_key(place: &str) -> String {
    format!("p:{place}")
}

/// The places of the tree: the ones of [`PLACES`], then the places that only the JSON names,
/// sorted.
pub fn places(model: &ContractModel) -> Vec<String> {
    let mut names: Vec<String> = PLACES.iter().map(|(place, _)| place.to_string()).collect();
    let mut extra: Vec<String> = settings(model)
        .iter()
        .flat_map(|entry| places_of(entry))
        .filter(|place| !names.contains(place))
        .collect();
    extra.sort();
    extra.dedup();
    names.extend(extra);
    names
}

fn folder_of_place(place: &str) -> Option<&'static str> {
    PLACES.iter().find(|(name, _)| *name == place).map(|(_, folder)| *folder)
}

fn places_of(entry: &UsedEntry) -> Vec<String> {
    match entry.data.get("places") {
        Some(Value::Array(items)) => items.iter().filter_map(|i| i.as_str().map(str::to_string)).collect(),
        _ => Vec::new(),
    }
}

fn list_of<'a>(model: &'a ContractModel, section: Section) -> &'a [UsedEntry] {
    model
        .offer
        .as_ref()
        .and_then(|offer| offer.services.iter().find(|list| list.name == section.list()))
        .map(|list| list.entries.as_slice())
        .unwrap_or(&[])
}

fn settings(model: &ContractModel) -> &[UsedEntry] {
    list_of(model, Section::Settings)
}

/// One descriptor of a section or of a place: a file of the contract, an entry that the
/// code uses, or both.
#[derive(Debug, Clone)]
pub struct Member {
    /// The id of the file, or the id that the code writes when no file has it.
    pub id: String,
    /// The index in `Descriptors::files`.
    pub file: Option<usize>,
    /// `Used`, `NotUsed`, `NotListed` or `Unknown`.
    pub state: State,
    /// The entry of the JSON, when the code uses the descriptor here.
    pub entry: Option<UsedEntry>,
    pub name: String,
}

impl Member {
    /// The node does not use it here, or no file has it.
    fn is_open_to_report(&self) -> bool {
        self.state != State::Used
    }
}

fn folder_of_file(rel: &str) -> &str {
    rel.rsplit_once('/').map_or("", |(folder, _)| folder)
}

/// The id of the entry names the same formal as the file.
fn names_file(model: &ContractModel, entry: &UsedEntry, file: usize) -> bool {
    model.descriptors.find(&entry.id).map_or(false, |found| {
        model.descriptors.files[found].id == model.descriptors.files[file].id
    })
}

/// The members of a section, or of a place of the settings. The files of the folder come
/// first, in the order of the files. An entry that no file of the folder has comes after
/// them.
///
/// A file is used only if an entry of the JSON has its id (and, for a setting, lists the
/// place). The page never calls a file used for any other reason.
pub fn members_of(model: &ContractModel, section: Section, place: Option<usize>) -> Vec<Member> {
    let place_name = place.and_then(|at| places(model).get(at).cloned());
    let entries: Vec<&UsedEntry> = list_of(model, section)
        .iter()
        .filter(|entry| match &place_name {
            Some(name) => places_of(entry).contains(name),
            None => true,
        })
        .collect();
    let folder = match &place_name {
        Some(name) => folder_of_place(name).map(|f| format!("{POLICIES}/{f}")),
        None => section.folder().map(str::to_string),
    };
    let mut out: Vec<Member> = Vec::new();
    let mut matched = vec![false; entries.len()];
    if let Some(folder) = folder {
        for (at, file) in model.descriptors.files.iter().enumerate() {
            if folder_of_file(&file.rel) != folder {
                continue;
            }
            let hit = entries.iter().position(|entry| names_file(model, entry, at));
            let state = match hit {
                Some(_) => State::Used,
                None => match model.items.iter().find(|item| item.file == Some(at)).map(|i| i.state) {
                    Some(State::NotListed) => State::NotListed,
                    _ => State::NotUsed,
                },
            };
            if let Some(hit) = hit {
                matched[hit] = true;
            }
            out.push(Member {
                id: file.id.clone(),
                file: Some(at),
                state,
                entry: hit.map(|hit| entries[hit].clone()),
                name: file.name().to_string(),
            });
        }
    }
    for (at, entry) in entries.iter().enumerate() {
        if matched[at] {
            continue;
        }
        let file = model.descriptors.find(&entry.id);
        if let Some(file) = file {
            // The file is in another folder, or an entry of the same id came first.
            if out.iter().any(|m| m.id == model.descriptors.files[file].id) {
                continue;
            }
        }
        let name = entry.data.get("name").and_then(Value::as_str).map(str::to_string);
        out.push(Member {
            id: file.map_or_else(|| entry.id.clone(), |f| model.descriptors.files[f].id.clone()),
            file,
            state: if file.is_some() { State::Used } else { State::Unknown },
            entry: Some((*entry).clone()),
            name: match (file, name) {
                (Some(file), _) => model.descriptors.files[file].name().to_string(),
                (None, Some(name)) => name,
                (None, None) => short_id(&entry.id),
            },
        });
    }
    out
}

/// Used, existing and unknown: the files with an entry, the files, and the entries that
/// no file has.
fn count(members: &[Member]) -> (usize, usize, usize) {
    let used = members.iter().filter(|m| m.state == State::Used).count();
    let unknown = members.iter().filter(|m| m.state == State::Unknown).count();
    (used, members.len() - unknown, unknown)
}

/// `3/3`, with a `!` after it when an entry has no file.
fn count_text(used: usize, existing: usize, unknown: usize) -> String {
    let base = if existing == 0 && used == 0 { "0".to_string() } else { format!("{used}/{existing}") };
    if unknown > 0 {
        format!("{base} !")
    } else {
        base
    }
}

impl OfferState {
    /// The rows of the tab. It reads only the model that the task returned.
    pub(super) fn accepted_rows(&self, model: &ContractModel) -> Vec<Row> {
        let mut rows = Vec::new();
        let place_names = places(model);
        for section in Section::ALL {
            let mut children: Vec<Row> = Vec::new();
            let (mut used, mut existing, mut unknown) = (0, 0, 0);
            if section == Section::Settings {
                for place in 0..place_names.len() {
                    let members = members_of(model, section, Some(place));
                    let (u, e, k) = count(&members);
                    if members.is_empty() {
                        continue;
                    }
                    // The counts cover every place. The filter only hides rows.
                    used += u;
                    existing += e;
                    unknown += k;
                    if self.only_unused && !members.iter().any(Member::is_open_to_report) {
                        continue;
                    }
                    let open = self.only_unused || self.is_open(&place_key(&place_names[place]), false);
                    children.push(Row::Place { place, used: u, existing: e, unknown: k, open });
                    if open {
                        children.extend(members.iter().enumerate().filter(|(_, m)| !self.only_unused || m.is_open_to_report()).map(
                            |(member, _)| Row::Member { section, place: Some(place), member },
                        ));
                    }
                }
            } else {
                let members = members_of(model, section, None);
                (used, existing, unknown) = count(&members);
                children.extend(members.iter().enumerate().filter(|(_, m)| !self.only_unused || m.is_open_to_report()).map(
                    |(member, _)| Row::Member { section, place: None, member },
                ));
            }
            if self.only_unused && children.is_empty() {
                continue;
            }
            let open = self.only_unused || self.is_open(&section_key(section), existing + unknown > 0);
            rows.push(Row::Section { section, used, existing, unknown, open });
            if open {
                rows.extend(children);
            }
        }
        if let Some(offer) = &model.offer {
            if offer.services.is_empty() {
                rows.push(Row::Note("the JSON lists no services".to_string()));
            }
        }
        for problem in model.problems.iter().take(3) {
            rows.push(Row::Note(format!("! {problem}")));
        }
        rows
    }
}

// ---------------------------------------------------------------------------
// The tree
// ---------------------------------------------------------------------------

/// The left text, the right text and the mark of the right text, for a row of the tree.
pub fn tree_parts(model: &ContractModel, row: &Row, selected: bool) -> (String, String, Option<(char, Color)>) {
    let arrow = |open: bool| if open { "▾" } else { "▸" };
    match row {
        Row::Section { section, used, existing, unknown, open } => {
            (format!("{} {}", arrow(*open), section.title()), count_text(*used, *existing, *unknown), None)
        }
        Row::Place { place, used, existing, unknown, open } => {
            let name = places(model).get(*place).cloned().unwrap_or_default();
            (format!("  {} {name}", arrow(*open)), count_text(*used, *existing, *unknown), None)
        }
        Row::Member { section, place, member } => {
            let members = members_of(model, *section, *place);
            let Some(found) = members.get(*member) else { return (String::new(), String::new(), None) };
            let (symbol, colour) = mark_of(found.state);
            let pointer = if selected { "▶" } else { " " };
            let indent = if place.is_some() { "    " } else { "  " };
            (format!("{indent}{pointer} {}", found.name), symbol.to_string(), Some((symbol, colour)))
        }
        _ => (String::new(), String::new(), None),
    }
}

/// The legend under the tree. It returns the area that is left for the rows.
pub fn draw_legend(frame: &mut Frame, inner: Rect) -> Rect {
    if inner.height < 8 {
        return inner;
    }
    let parts = Layout::vertical([Constraint::Min(0), Constraint::Length(3)]).split(inner);
    let line = |symbol: &str, colour: Color, text: &str| {
        Line::from(vec![
            Span::styled(format!("{symbol} "), Style::default().fg(colour)),
            Span::styled(truncate(text, (inner.width as usize).saturating_sub(2)), Style::default().fg(muted())),
        ])
    };
    frame.render_widget(
        Paragraph::new(vec![
            line("●", good(), "used"),
            line("○", muted(), "exists, not used"),
            line("!", warn(), "used, no file in contract"),
        ]),
        parts[1],
    );
    parts[0]
}

pub fn breadcrumb(model: &ContractModel, row: &Row) -> String {
    match row {
        Row::Section { section, .. } => format!("Accepted › {}", section.title()),
        Row::Place { place, .. } => {
            format!("Accepted › settings › {}", places(model).get(*place).cloned().unwrap_or_default())
        }
        Row::Member { section, place, member } => {
            let name = members_of(model, *section, *place).get(*member).map(|m| m.name.clone()).unwrap_or_default();
            match place.and_then(|at| places(model).get(at).cloned()) {
                Some(place) => format!("Accepted › settings › {place} › {name}"),
                None => format!("Accepted › {} › {name}", section.title()),
            }
        }
        _ => String::new(),
    }
}

// ---------------------------------------------------------------------------
// The detail
// ---------------------------------------------------------------------------

/// The first line of the prose of a file, or nothing.
fn first_line(prose: &str) -> String {
    prose.lines().map(str::trim).find(|line| !line.is_empty()).unwrap_or("").to_string()
}

fn code_text(code: &str) -> String {
    match code.rsplit_once(':') {
        Some((path, function)) => format!("{path} · {function}"),
        None => code.to_string(),
    }
}

/// The values and the default of a setting, as the JSON gives them: a key and a text.
fn value_pairs(entry: &UsedEntry) -> Vec<(&'static str, String)> {
    let mut parts = Vec::new();
    if let Some(Value::Array(values)) = entry.data.get("values") {
        parts.push(("values", values.iter().map(json_text).collect::<Vec<_>>().join(", ")));
    }
    if let Some(default) = entry.data.get("default") {
        parts.push(("default", json_text(default)));
    }
    parts
}

/// The same on one line, for a list.
fn values_text(entry: &UsedEntry) -> String {
    value_pairs(entry).iter().map(|(key, text)| format!("{key}: {text}")).collect::<Vec<_>>().join("   ")
}

/// A mark, a name and a text. The text wraps under the name.
fn member_lines(member: &Member, text: &str, width: usize) -> Vec<Line<'static>> {
    let (symbol, colour) = mark_of(member.state);
    let full = if text.is_empty() { member.name.clone() } else { format!("{}   {text}", member.name) };
    wrap_text(&full, width.saturating_sub(2).max(1))
        .into_iter()
        .enumerate()
        .map(|(at, piece)| {
            let lead = if at == 0 { format!("{symbol} ") } else { "  ".to_string() };
            Line::from(vec![
                Span::styled(lead, Style::default().fg(colour)),
                Span::styled(piece, Style::default().fg(text_colour())),
            ])
        })
        .collect()
}

/// What a member says about itself on one line.
fn member_text(model: &ContractModel, member: &Member) -> String {
    match (&member.entry, member.state) {
        (Some(entry), State::Used) => values_text(entry),
        (_, State::Unknown) => "no file in contract/".to_string(),
        _ => member.file.map(|f| first_line(&model.descriptors.files[f].prose)).unwrap_or_default(),
    }
}

fn codes_of(members: &[Member]) -> Vec<String> {
    let mut codes: Vec<String> = members
        .iter()
        .filter_map(|m| m.entry.as_ref())
        .map(|entry| code_text(&entry.code))
        .filter(|code| !code.is_empty())
        .collect();
    codes.sort();
    codes.dedup();
    codes
}

/// The title of the detail pane, its lines, and no anchor.
pub fn detail(model: &ContractModel, row: &Row, width: usize) -> (String, Vec<Line<'static>>, Option<usize>) {
    let mut lines: Vec<Line<'static>> = Vec::new();
    match row {
        Row::Section { section, used, existing, unknown, .. } => {
            lines.push(header_line(
                &format!("{} · {used} of {existing} used", section.title()),
                None,
                width,
            ));
            if *unknown > 0 {
                lines.extend(paragraph_lines(
                    &format!("! {unknown} used with no file in contract/"),
                    width,
                    Style::default().fg(warn()),
                ));
            }
            if *section == Section::Settings {
                lines.push(rule("PLACES", width));
                for (at, name) in places(model).iter().enumerate() {
                    let members = members_of(model, *section, Some(at));
                    if members.is_empty() {
                        continue;
                    }
                    let (u, e, k) = count(&members);
                    lines.extend(pair_lines(name, &format!("{} used", count_text(u, e, k)), 26, width));
                }
                lines.push(rule("RULE", width));
                lines.extend(paragraph_lines(RULE, width, Style::default().fg(text_colour())));
            } else {
                lines.push(rule("DESCRIPTORS", width));
                for member in members_of(model, *section, None) {
                    lines.extend(member_lines(&member, "", width));
                }
                if let Some(folder) = section.folder() {
                    lines.extend(paragraph_lines(
                        &format!("folder {folder}"),
                        width,
                        Style::default().fg(muted()),
                    ));
                }
            }
            (format!(" {} ", section.title()), lines, None)
        }
        Row::Place { place, used, existing, unknown, .. } => {
            let name = places(model).get(*place).cloned().unwrap_or_default();
            let members = members_of(model, Section::Settings, Some(*place));
            lines.push(header_line(&format!("{name} · {used} of {existing} used"), None, width));
            match folder_of_place(&name) {
                Some(folder) => lines.push(muted_line(truncate(&format!("folder {POLICIES}/{folder}"), width))),
                None => lines.push(muted_line("no folder in the table of places")),
            }
            for code in codes_of(&members) {
                lines.extend(pair_lines("code", &code, 4, width));
            }
            let used_members: Vec<&Member> = members.iter().filter(|m| m.state == State::Used).collect();
            if !used_members.is_empty() {
                lines.push(rule("USED", width));
                for member in used_members {
                    lines.extend(member_lines(member, &member_text(model, member), width));
                }
            }
            let unknown_members: Vec<&Member> = members.iter().filter(|m| m.state == State::Unknown).collect();
            if *unknown > 0 {
                lines.push(rule("USED, NO FILE", width));
                for member in unknown_members {
                    lines.extend(member_lines(member, &member_text(model, member), width));
                }
            }
            let unused: Vec<&Member> =
                members.iter().filter(|m| matches!(m.state, State::NotUsed | State::NotListed)).collect();
            if !unused.is_empty() {
                lines.push(rule("NOT USED", width));
                lines.extend(paragraph_lines(
                    "the node refuses a service that has one",
                    width,
                    Style::default().fg(muted()),
                ));
                for member in unused {
                    lines.extend(member_lines(member, &member_text(model, member), width));
                }
            }
            lines.push(rule("RULE", width));
            lines.extend(paragraph_lines(RULE, width, Style::default().fg(text_colour())));
            lines.push(muted_line("[Enter] open the descriptor   [o] only unused"));
            (format!(" {name} "), lines, None)
        }
        Row::Member { section, place, member } => {
            let members = members_of(model, *section, *place);
            let Some(found) = members.get(*member) else {
                return (" ACCEPTED ".to_string(), vec![muted_line("Nothing is selected.")], None);
            };
            let place_name = place.and_then(|at| places(model).get(at).cloned());
            let word = match found.state {
                State::Used => "USED",
                State::Unknown => "NO FILE",
                State::NotListed => "NOT LISTED",
                _ => "NOT USED",
            };
            let (symbol, colour) = mark_of(found.state);
            let title = match &place_name {
                Some(place) => format!("{} · {place}", found.name),
                None => found.name.clone(),
            };
            lines.push(header_line(&title, Some((symbol, colour, word)), width));
            lines.push(plain_line(format!("id {}   [c] copy", short_id(&found.id))));
            if let Some(file) = found.file {
                lines.extend(pair_lines("file", rel_name(&model.descriptors.files[file].rel), 7, width));
            }
            if let Some(entry) = &found.entry {
                if !entry.code.is_empty() {
                    lines.extend(pair_lines("code", &code_text(&entry.code), 7, width));
                }
                let places = places_of(entry);
                if !places.is_empty() {
                    lines.extend(pair_lines("places", &places.join(", "), 7, width));
                }
                for (key, text) in value_pairs(entry) {
                    lines.extend(pair_lines(key, &text, 7, width));
                }
            }
            lines.push(rule("STATE", width));
            let (text, style) = match (found.state, *section) {
                (State::Used, _) => ("The node uses it. A service that has it can run here.", text_colour()),
                (State::Unknown, _) => {
                    ("The node uses this id. No file of contract/descriptors/ has it.", warn())
                }
                (State::NotListed, _) => (
                    "The file exists. The JSON of nodo offer --json does not list it, so the page does not call it used.",
                    text_colour(),
                ),
                (_, Section::Settings) => (
                    "The file exists. The node does not use it. A service that has this setting is refused, and the answer gives this descriptor.",
                    text_colour(),
                ),
                _ => ("The file exists. The node does not use it.", text_colour()),
            };
            lines.extend(paragraph_lines(text, width, Style::default().fg(style)));
            if let Some(file) = found.file {
                let file_ref = &model.descriptors.files[file];
                if !file_ref.prose.trim().is_empty() {
                    lines.push(rule("PROSE", width));
                    lines.extend(paragraph_lines(&file_ref.prose, width, Style::default().fg(text_colour())));
                }
                lines.push(rule("FORMAL", width));
                lines.extend(formal_lines(model, file, width));
            }
            let title = format!(" {} ", found.name);
            (title, lines, None)
        }
        _ => (" ACCEPTED ".to_string(), vec![muted_line("Nothing is selected.")], None),
    }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::super::fixture::*;
    use super::super::tests::{app_with, click, draw, press, ready_app, text};
    use super::*;
    use crossterm::event::{KeyCode, MouseButton, MouseEventKind};

    fn accepted_app() -> App {
        let mut app = ready_app();
        press(&mut app, KeyCode::Char('2'));
        assert_eq!(app.offer.tab, Tab::Accepted);
        app
    }

    fn files_in(folder: &str) -> usize {
        std::fs::read_dir(contract().join("descriptors").join(folder))
            .unwrap()
            .flatten()
            .filter(|e| e.file_name().to_string_lossy().ends_with(".descriptor"))
            .count()
    }

    fn place_index(model: &ContractModel, name: &str) -> usize {
        places(model).iter().position(|p| p == name).unwrap()
    }

    fn select(app: &mut App, wanted: impl Fn(&Row) -> bool) {
        let model = app.offer.ready_model().unwrap();
        app.offer.selected = app.offer.rows(model).iter().position(wanted).expect("the row exists");
    }

    #[test]
    fn every_policy_folder_has_a_place() {
        let policies = contract().join("descriptors").join(POLICIES);
        for entry in std::fs::read_dir(&policies).unwrap().flatten() {
            if entry.file_type().unwrap().is_dir() {
                let folder = entry.file_name().to_string_lossy().to_string();
                assert!(
                    PLACES.iter().any(|(_, f)| *f == folder),
                    "policies/{folder} has no place in PLACES"
                );
            }
        }
        for (place, folder) in PLACES {
            assert!(policies.join(folder).is_dir(), "{place}: policies/{folder} does not exist");
        }
    }

    #[test]
    fn the_counts_are_used_of_existing() {
        let app = ready_app();
        let model = app.offer.ready_model().unwrap();
        // The sample lists access, wake and tunnel_auth for api.slot: all three files.
        let slot = members_of(model, Section::Settings, Some(place_index(model, "api.slot")));
        assert_eq!(count(&slot), (3, 3, 0));
        assert_eq!(count(&slot), (3, files_in("policies/api_slot"), 0));
        // init has three files and the sample lists one (notice).
        let init = members_of(model, Section::Settings, Some(place_index(model, "init")));
        assert_eq!(count(&init), (1, 3, 0));
        let names: Vec<(&str, State)> = init.iter().map(|m| (m.name.as_str(), m.state)).collect();
        assert!(names.contains(&("notice", State::Used)), "{names:?}");
        assert!(names.contains(&("config-file", State::NotUsed)), "{names:?}");
        // device, network and configuration: no setting is used.
        for (place, folder) in [("device", "device"), ("network", "network"), ("configuration", "configuration")] {
            let members = members_of(model, Section::Settings, Some(place_index(model, place)));
            assert_eq!(count(&members), (0, files_in(&format!("policies/{folder}")), 0), "{place}");
        }
        // A setting that has three places counts once in each folder.
        for place in ["tunnel_request", "recursion_guard", "balance_statement_request"] {
            let members = members_of(model, Section::Settings, Some(place_index(model, place)));
            assert!(members.iter().any(|m| m.name == "remaining-hops" && m.state == State::Used), "{place}");
        }
        // Payment protocols and ledgers: the entries of the JSON that a file has.
        for section in [Section::PaymentProtocols, Section::Ledgers, Section::Architectures] {
            let members = members_of(model, section, None);
            // The sample lists one ledger twice: a file counts once.
            let mut listed: Vec<&UsedEntry> = list_of(model, section).iter().collect();
            listed.dedup_by_key(|e| e.id.clone());
            listed.sort_by_key(|e| e.id.clone());
            listed.dedup_by_key(|e| e.id.clone());
            let with_file = listed.iter().filter(|e| model.descriptors.find(&e.id).is_some()).count();
            let (used, existing, unknown) = count(&members);
            assert_eq!(used, with_file, "{section:?}");
            assert_eq!(unknown, listed.len() - with_file, "{section:?}");
            assert_eq!(existing, files_in(section.folder().unwrap()) + with_file.saturating_sub(used), "{section:?}");
        }
        // The architecture entry of the sample has an empty formal: no file has it.
        let architectures = members_of(model, Section::Architectures, None);
        assert_eq!(architectures.iter().filter(|m| m.state == State::Unknown).count(), 1);
    }

    #[test]
    fn the_section_row_sums_its_places() {
        let mut app = accepted_app();
        let model = app.offer.ready_model().unwrap();
        let rows = app.offer.rows(model);
        let Some(Row::Section { used, existing, .. }) = rows.iter().find(|r| matches!(r, Row::Section { section: Section::Settings, .. })) else {
            panic!("no settings row")
        };
        let mut sum = (0, 0);
        for place in 0..places(model).len() {
            let (u, e, _) = count(&members_of(model, Section::Settings, Some(place)));
            sum = (sum.0 + u, sum.1 + e);
        }
        assert_eq!((*used, *existing), sum);
        let _ = draw(&mut app, 104, 40);
    }

    #[test]
    fn the_tab_is_drawn_at_every_width() {
        for (width, height) in [(60u16, 34u16), (80, 34), (104, 34), (160, 34)] {
            let mut app = accepted_app();
            let screen = draw(&mut app, width, height);
            let shown = text(&screen);
            assert!(shown.contains("Service settings"), "{width}: {shown}");
            assert!(shown.contains("api.slot"), "{width}: {shown}");
            assert!(shown.contains("3/3"), "{width}: {shown}");
            assert!(shown.contains("1/3"), "{width}: {shown}");
            assert!(shown.contains("Architectures"), "{width}: {shown}");
            assert!(shown.contains("exists, not used"), "the legend at {width}: {shown}");
            assert!(shown.contains("used, no file in contract"), "{width}: {shown}");
            if width < NARROW_WIDTH {
                assert!(shown.contains("ACC"), "{width}: {shown}");
                assert!(!shown.contains("ACCEPTED "), "{width}: {shown}");
                assert!(!shown.contains("RULE"), "one pane at {width}: {shown}");
            } else {
                assert!(shown.contains("ACCEPTED"), "{width}: {shown}");
                assert!(shown.contains("Rule: a service with a setting"), "{width}: {shown}");
                assert!(shown.contains("services that this node agrees to run") || width < 100, "{width}: {shown}");
            }
        }
    }

    #[test]
    fn the_wide_layout_shows_the_place_in_the_detail() {
        let mut app = accepted_app();
        select(&mut app, |row| matches!(row, Row::Place { place: 3, .. }));
        let screen = draw(&mut app, 104, 40);
        println!("{}", screen.iter().map(|l| l.trim_end()).collect::<Vec<_>>().join("\n"));
        let shown = text(&screen);
        assert!(shown.contains("init · 1 of 3 used"), "{shown}");
        assert!(shown.contains("config-file"), "{shown}");
        assert!(shown.contains("guest-kernel"), "{shown}");
        assert!(shown.contains("the node refuses a service that has one"), "{shown}");
        assert!(shown.contains("the answer gives the descriptor of the setting"), "{shown}");
        assert!(shown.contains("folder policies/container_init"), "{shown}");
    }

    #[test]
    fn the_detail_of_a_used_setting_has_values_and_default_and_code() {
        let mut app = accepted_app();
        let model = app.offer.ready_model().unwrap();
        let slot = place_index(model, "api.slot");
        select(&mut app, |row| matches!(row, Row::Place { place, .. } if *place == slot));
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("api.slot · 3 of 3 used"), "{shown}");
        assert!(shown.contains("access"), "{shown}");
        assert!(shown.contains("values: "), "{shown}");
        assert!(shown.contains("default: "), "{shown}");
        assert!(shown.contains("src/utils/policies.py"), "{shown}");
    }

    #[test]
    fn enter_opens_a_place_and_then_the_descriptor() {
        let mut app = accepted_app();
        let model = app.offer.ready_model().unwrap();
        let slot = place_index(model, "api.slot");
        select(&mut app, |row| matches!(row, Row::Place { place, .. } if *place == slot));
        let before = text(&draw(&mut app, 104, 40));
        assert!(!before.contains("tunnel_auth\n"), "{before}");
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.focus, Focus::Tree, "Enter on a place opens it");
        let model = app.offer.ready_model().unwrap();
        assert!(matches!(app.offer.rows(model)[app.offer.selected], Row::Place { open: true, .. }));
        press(&mut app, KeyCode::Down);
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.focus, Focus::Detail, "Enter on a setting opens its descriptor");
        let shown = text(&draw(&mut app, 104, 60));
        assert!(shown.contains("USED"), "{shown}");
        assert!(shown.contains("FORMAL"), "{shown}");
        // The line class is the id of the class descriptor (classes/setting).
        assert!(shown.contains("class=0e5751c026e5"), "{shown}");
        assert!(shown.contains("places"), "{shown}");
        // At 60 columns the descriptor is the one pane.
        let shown = text(&draw(&mut app, 60, 40));
        assert!(shown.contains("Accepted › settings › api.slot"), "{shown}");
        press(&mut app, KeyCode::Backspace);
        assert_eq!(app.offer.focus, Focus::Tree);
    }

    #[test]
    fn an_unused_setting_says_that_a_service_with_it_is_refused() {
        let mut app = accepted_app();
        let model = app.offer.ready_model().unwrap();
        let init = place_index(model, "init");
        let wanted = members_of(model, Section::Settings, Some(init))
            .iter()
            .position(|m| m.name == "config-file")
            .unwrap();
        select(&mut app, |row| matches!(row, Row::Place { place, .. } if *place == init));
        press(&mut app, KeyCode::Enter);
        select(&mut app, |row| {
            matches!(row, Row::Member { place: Some(p), member, .. } if *p == init && *member == wanted)
        });
        let shown = text(&draw(&mut app, 104, 60));
        assert!(shown.contains("NOT USED"), "{shown}");
        assert!(shown.contains("is refused, and the answer gives this descriptor"), "{shown}");
        press(&mut app, KeyCode::Char('c'));
        assert!(app.status.starts_with("Copied "), "{}", app.status);
    }

    #[test]
    fn o_shows_only_what_the_node_does_not_use() {
        let mut app = accepted_app();
        press(&mut app, KeyCode::Char('o'));
        assert!(app.offer.only_unused);
        let model = app.offer.ready_model().unwrap();
        for row in app.offer.rows(model) {
            if let Row::Member { section, place, member } = row {
                let state = members_of(model, section, place)[member].state;
                assert_ne!(state, State::Used);
            }
        }
        let shown = text(&draw(&mut app, 104, 80));
        assert!(shown.contains("config-file"), "{shown}");
        assert!(shown.contains("guest-kernel"), "{shown}");
        assert!(!shown.contains("tunnel_auth"), "a used setting is hidden: {shown}");
        // The unused files of the ledgers are shown. The used ones are not.
        assert!(shown.contains("Ledgers"), "{shown}");
        press(&mut app, KeyCode::Char('o'));
        assert!(!app.offer.only_unused);
    }

    #[test]
    fn the_counts_do_not_change_with_the_o_filter() {
        let mut app = accepted_app();
        let model = app.offer.ready_model().unwrap().clone();
        let sections = |app: &App| -> Vec<(String, usize, usize, usize)> {
            app.offer
                .accepted_rows(&model)
                .into_iter()
                .filter_map(|row| match row {
                    Row::Section { section, used, existing, unknown, .. } => {
                        Some((section_key(section), used, existing, unknown))
                    }
                    _ => None,
                })
                .collect()
        };
        let all = sections(&app);
        app.offer.only_unused = true;
        let filtered = sections(&app);
        assert!(!filtered.is_empty());
        for entry in &filtered {
            assert!(all.contains(entry), "{entry:?} differs from {all:?}");
        }
    }

    #[test]
    fn a_file_that_the_json_does_not_list_is_not_shown_as_used() {
        let mut value: Value = serde_json::from_str(SAMPLE).unwrap();
        value["services"] = serde_json::json!({});
        value["unused"] = serde_json::json!([]);
        value["unknown"] = serde_json::json!([]);
        let mut app = app_with(Ok(value.to_string()));
        press(&mut app, KeyCode::Char('2'));
        for width in [60u16, 104] {
            let shown = text(&draw(&mut app, width, 40));
            assert!(shown.contains("the JSON lists no services"), "{width}: {shown}");
        }
        let model = app.offer.ready_model().unwrap();
        for row in app.offer.rows(model) {
            if let Row::Member { section, place, member } = row {
                assert_ne!(members_of(model, section, place)[member].state, State::Used);
            }
        }
        let model = app.offer.ready_model().unwrap();
        for place in 0..places(model).len() {
            for member in members_of(model, Section::Settings, Some(place)) {
                assert_ne!(member.state, State::Used);
            }
        }
    }

    #[test]
    fn an_entry_with_no_file_is_marked() {
        let mut value: Value = serde_json::from_str(SAMPLE).unwrap();
        value["services"]["settings"].as_array_mut().unwrap().push(serde_json::json!({
            "id": "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0000000000000000000000000000000000000000000000000000000000000000",
            "name": "ghost",
            "places": ["api.slot", "future.place"],
            "code": "src/utils/policies.py:1",
        }));
        let mut app = app_with(Ok(value.to_string()));
        press(&mut app, KeyCode::Char('2'));
        let model = app.offer.ready_model().unwrap();
        assert!(places(model).contains(&"future.place".to_string()), "a place that only the JSON names");
        let slot = members_of(model, Section::Settings, Some(place_index(model, "api.slot")));
        assert_eq!(count(&slot), (3, 3, 1));
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("3/3 !"), "{shown}");
        press(&mut app, KeyCode::Char('o'));
        let shown = text(&draw(&mut app, 104, 60));
        assert!(shown.contains("ghost"), "the unknown entry stays in the unused view: {shown}");
        assert!(shown.contains("future.place"), "{shown}");
    }

    #[test]
    fn a_short_terminal_and_every_key_do_not_panic() {
        for height in [6u16, 10, 12, 20] {
            for width in [40u16, 60, 80, 104, 160] {
                let mut app = accepted_app();
                let _ = draw(&mut app, width, height);
                for code in [
                    KeyCode::Down, KeyCode::Enter, KeyCode::Right, KeyCode::Tab, KeyCode::PageDown, KeyCode::End,
                    KeyCode::Home, KeyCode::Tab, KeyCode::Left, KeyCode::Char('o'), KeyCode::Char('c'),
                    KeyCode::Char('b'), KeyCode::Up, KeyCode::Backspace,
                ] {
                    press(&mut app, code);
                    let _ = draw(&mut app, width, height);
                }
            }
        }
    }

    #[test]
    fn the_mouse_selects_a_row_and_a_click_opens_a_place() {
        let mut app = accepted_app();
        let screen = draw(&mut app, 104, 40);
        let row = screen.iter().position(|l| l.contains("filesystem.root")).unwrap() as u16;
        let x = app.offer.tree_area.x + 6;
        click(&mut app, MouseEventKind::Down(MouseButton::Left), x, row);
        let model = app.offer.ready_model().unwrap();
        assert!(matches!(app.offer.rows(model)[app.offer.selected], Row::Place { place: 1, open: true, .. }));
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("read_mode"), "{shown}");
        // Back to ANNOUNCEMENT and again to ACCEPTED: the selection starts at the first row.
        let (_, area) = app.offer.tab_areas[0];
        click(&mut app, MouseEventKind::Down(MouseButton::Left), area.x + 1, area.y);
        assert_eq!(app.offer.tab, Tab::Announcement);
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("Peer · announced"), "{shown}");
    }
}
