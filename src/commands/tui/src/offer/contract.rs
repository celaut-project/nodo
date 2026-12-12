//! The CONTRACT tab of the OFFER page: the descriptors, the documents and the messages of
//! the contract (issue #700, designs 3, 4 and 5).
//!
//! * DESCRIPTORS: the folders of `contract/descriptors/` as a tree, and for each file its
//!   id, its folder, its place in the Peer, its prose, its formal (each id of the formal
//!   is a link `→ folder/name`), its bibliography and the files that name it.
//! * A document (folder `documents/`) has raw bytes. The page shows its size and its
//!   first lines with numbers. `Enter` pages the whole text.
//! * MESSAGES: the messages and the fields of `celaut.proto` with the comment of the
//!   contract. A field lists the descriptors that its place takes, with their state.
//!
//! The table [`FIELD_FOLDERS`] says which folders of `contract/descriptors/` a field of the
//! proto takes. A test fails when a folder has no place in the table.
//!
//! No frame reads a file or runs a command. The links between the files are computed
//! when the task returns ([`ContractState::new`]).

use super::*;
use crate::contract_model::{references, value_text, ProtoField, ProtoMessage};
use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet, HashMap};

// ---------------------------------------------------------------------------
// The table: field -> folders
// ---------------------------------------------------------------------------

/// The folders of `contract/descriptors/` that a field of `celaut.proto` takes. The field
/// is `Message.field`, with the nested messages in the name and with no package. The rows
/// are the table of section 4 of `contract/descriptors/REASON.md`: that file says which
/// folder a place takes.
pub const FIELD_FOLDERS: &[(&str, &[&str])] = &[
    ("Service.Container.architecture", &["architectures"]),
    ("Peer.resources", &["architectures"]),
    ("Device.architecture", &["architectures/devices"]),
    ("Peer.devices", &["architectures/devices"]),
    ("ArchitectureResources.architecture", &["architectures"]),
    ("Service.Container.Resources.at_init", &["quantities/resources"]),
    ("Service.Container.Resources.at_most", &["quantities/resources"]),
    ("ArchitectureResources.resources", &["quantities/resources"]),
    ("ModifyServiceSystemResourcesInput.resources", &["quantities/resources"]),
    ("DeviceChange.Attach.resources", &["quantities/resources"]),
    ("DeviceChange.Resize.resources", &["quantities/resources"]),
    ("InstanceState.resources", &["quantities/resources"]),
    ("StartReceipt.reserved", &["quantities/resources"]),
    ("ConfigurationFile.initial_resources", &["quantities/resources"]),
    ("Service.Container.Resources.benchmarks", &["quantities/benchmarks"]),
    ("ArchitectureResources.benchmarks", &["quantities/benchmarks"]),
    ("Service.Container.Init.policies", &["policies/container_init"]),
    ("Service.Container.Filesystem.policies", &["policies/filesystem_root"]),
    ("Service.Container.Filesystem.ItemBranch.policies", &["policies/filesystem_entry"]),
    ("Service.Api.Slot.policies", &["policies/api_slot"]),
    ("Service.Network.policies", &["policies/network"]),
    ("Device.policies", &["policies/device"]),
    ("Configuration.policies", &["policies/configuration"]),
    ("BalanceMovement.kind", &["balance_movements"]),
    ("TunnelRequest.policies", &["policies/tunnel_request"]),
    ("BalanceStatementRequest.policies", &["policies/balance_statement_request"]),
    ("RecursionGuard.policies", &["policies/recursion_guard"]),
    ("ArchitectureResources.facts", &["facts/architecture_resources"]),
    ("StartReceipt.facts", &["facts/start_receipt"]),
    ("Uri.facts", &["facts/uri"]),
    ("Peer.conditions", &["terms/conditions"]),
    ("EstimatedCost.conditions", &["terms/conditions"]),
    ("Peer.promises", &["terms/promises"]),
    ("EstimatedCost.promises", &["terms/promises"]),
    ("Peer.payment_contracts", &["contracts/payment"]),
    ("Peer.rates", &["prices/node"]),
    ("Service.Api.Slot.rates", &["prices/service"]),
    ("Peer.limits", &["limits"]),
    ("Service.Network.domain", &["networks"]),
    ("Service.Workload.Dependency.sources", &["dependency_sources"]),
    ("Layer.protocol", &["protocols/address"]),
    ("Service.Network.protocol", &["protocols/address"]),
    ("Service.Container.node_protocol", &["protocols/node_gateway"]),
    ("Contract.protocol", &["contracts/payment"]),
    ("Contract.ledger", &["ledgers"]),
    ("Signed.Body.scheme", &["signatures/schemes"]),
    ("ReputationOpinion.type", &["opinion_types"]),
    ("FaultEvidence.reason", &["fault_reasons"]),
    ("Service.schema", &["schemas"]),
    ("Signed.Body.context", &["schemas"]),
    ("Service.Container.environment_variables", &["environment_formats"]),
    ("PoWRequired.descriptor", &["proof_of_work"]),
];

/// The folders that have no place in the proto. A descriptor of such a folder is only in
/// the formal of another descriptor, by its id (or a node uses it with no field). The
/// rows are the rows of REASON.md that say "no place".
pub const NO_PLACE: &[&str] = &["classes", "concepts", "documents", "contracts/reputation"];

/// The folders that the field `field` takes.
pub fn folders_of(field: &str) -> &'static [&'static str] {
    FIELD_FOLDERS.iter().find(|(name, _)| *name == field).map_or(&[], |(_, folders)| *folders)
}

/// The fields that take the folder.
pub fn fields_of(folder: &str) -> Vec<&'static str> {
    FIELD_FOLDERS.iter().filter(|(_, folders)| folders.contains(&folder)).map(|(name, _)| *name).collect()
}

/// A folder has a place when a field takes it, or the table says that it has none.
pub fn has_place(folder: &str) -> bool {
    NO_PLACE.contains(&folder) || FIELD_FOLDERS.iter().any(|(_, folders)| folders.contains(&folder))
}

/// The folders of `folders` that the table does not know. The tests use it.
#[cfg(test)]
pub fn folders_without_place<'a>(folders: impl IntoIterator<Item = &'a str>) -> Vec<&'a str> {
    folders.into_iter().filter(|folder| !has_place(folder)).collect()
}

// ---------------------------------------------------------------------------
// The state
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Sub {
    #[default]
    Descriptors,
    Messages,
}

/// Something that a link, a row or the history points at.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Target {
    /// A folder of `contract/descriptors/`, as a path: `terms/promises`.
    Folder(String),
    /// A file: an index in `Descriptors::files`.
    File(usize),
    /// A message, with no package: `Service.Api`.
    Message(String),
    /// A field of a message: the message and the index of the field.
    Field(String, usize),
}

/// A place of the detail text that a key brings into view.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Anchor {
    Bibliography,
    UsedBy,
}

/// What the files say about each other. It is computed one time, when the task returns.
#[derive(Debug, Default)]
struct Index {
    /// For each file: the files that its formal names, in the order of their first id.
    refs: Vec<Vec<usize>>,
    /// For each file: the files whose formal names it.
    used_by: Vec<Vec<usize>>,
    /// For each file: its state.
    state: Vec<State>,
    /// For each file: its item in `ContractModel::items`.
    item: Vec<Option<usize>>,
}

impl Index {
    fn build(model: &ContractModel) -> Index {
        let files = &model.descriptors.files;
        let mut index = Index {
            refs: vec![Vec::new(); files.len()],
            used_by: vec![Vec::new(); files.len()],
            state: vec![State::NoOffer; files.len()],
            item: vec![None; files.len()],
        };
        for (at, file) in files.iter().enumerate() {
            // The formal of a document is raw bytes: it names no descriptor.
            if file.is_document() {
                continue;
            }
            for id in references(&file.formal) {
                if let Some(target) = model.descriptors.find(&id) {
                    if target != at && !index.refs[at].contains(&target) {
                        index.refs[at].push(target);
                        index.used_by[target].push(at);
                    }
                }
            }
        }
        for (at, item) in model.items.iter().enumerate() {
            if let Some(file) = item.file {
                index.state[file] = item.state;
                index.item[file] = Some(at);
            }
        }
        index
    }
}

/// The selection and the offset of one tree.
#[derive(Debug, Default, Clone, Copy)]
struct View {
    selected: usize,
    offset: usize,
}

/// Everything that the tab remembers.
#[derive(Debug, Default)]
pub struct ContractState {
    pub sub: Sub,
    index: Index,
    desc: View,
    msg: View,
    /// Folders and messages that the operator opened or closed against their default.
    toggled: HashSet<String>,
    /// The link of the detail text that Enter follows.
    link: usize,
    /// Scroll to the link when the next frame is drawn.
    reveal_link: bool,
    show_full_id: bool,
    show_closure: bool,
    show_used_by: bool,
    jump: Option<Anchor>,
    /// The detail pane pages the text of a document.
    pub paging: bool,
    /// The number of lines of the documents that were drawn.
    line_counts: RefCell<HashMap<usize, usize>>,
    /// Where the sub-views were drawn last frame, for the mouse.
    pub sub_areas: Vec<(Sub, Rect)>,
}

impl ContractState {
    pub fn new(model: &ContractModel) -> ContractState {
        ContractState { index: Index::build(model), ..ContractState::default() }
    }

    fn view(&self) -> &View {
        match self.sub {
            Sub::Descriptors => &self.desc,
            Sub::Messages => &self.msg,
        }
    }

    fn view_mut(&mut self) -> &mut View {
        match self.sub {
            Sub::Descriptors => &mut self.desc,
            Sub::Messages => &mut self.msg,
        }
    }

    fn state_of(&self, file: usize) -> State {
        self.index.state.get(file).copied().unwrap_or(State::NoOffer)
    }

    fn is_open(&self, key: &str) -> bool {
        // The Peer is what the node announces, so it starts open.
        let default = key == "m:Peer";
        default != self.toggled.contains(key)
    }

    fn set_open(&mut self, key: String, open: bool) {
        if self.is_open(&key) != open {
            if !self.toggled.remove(&key) {
                self.toggled.insert(key);
            }
        }
    }

    /// The number of lines of a document. It counts one time for each document.
    fn lines_of(&self, model: &ContractModel, file: usize) -> usize {
        *self
            .line_counts
            .borrow_mut()
            .entry(file)
            .or_insert_with(|| count_lines(&model.descriptors.files[file].formal))
    }
}

fn count_lines(bytes: &[u8]) -> usize {
    if bytes.is_empty() {
        return 0;
    }
    let newlines = bytes.iter().filter(|b| **b == b'\n').count();
    newlines + usize::from(!bytes.ends_with(b"\n"))
}

// ---------------------------------------------------------------------------
// The rows of the trees
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DescRow {
    Folder { path: String, depth: usize, count: usize, open: bool },
    File { file: usize, depth: usize },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MsgRow {
    Message { name: String, depth: usize, count: usize, open: bool },
    Field { message: String, field: usize, depth: usize },
}

fn folder_of(model: &ContractModel, file: usize) -> &str {
    let rel = &model.descriptors.files[file].rel;
    rel.rsplit_once('/').map_or("", |(folder, _)| folder)
}

/// `a/b/c` as `a`, `a/b`: the folders above it.
fn folder_ancestors(path: &str) -> Vec<String> {
    let parts: Vec<&str> = path.split('/').filter(|p| !p.is_empty()).collect();
    (1..parts.len()).map(|n| parts[..n].join("/")).collect()
}

/// `A.B.C` as `A`, `A.B`.
fn message_ancestors(name: &str) -> Vec<String> {
    let parts: Vec<&str> = name.split('.').collect();
    (1..parts.len()).map(|n| parts[..n].join(".")).collect()
}

fn desc_key(path: &str) -> String {
    format!("d:{path}")
}

fn msg_key(name: &str) -> String {
    format!("m:{name}")
}

/// The name of a message of the proto with no package.
fn bare(full_name: &str) -> &str {
    full_name.strip_prefix("celaut.").unwrap_or(full_name)
}

fn message_of<'a>(model: &'a ContractModel, name: &str) -> Option<&'a ProtoMessage> {
    model.proto.messages.iter().find(|m| bare(&m.full_name) == name)
}

fn desc_rows(c: &ContractState, model: &ContractModel) -> Vec<DescRow> {
    let mut subfolders: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    let mut files: BTreeMap<String, Vec<usize>> = BTreeMap::new();
    for at in 0..model.descriptors.files.len() {
        let folder = folder_of(model, at).to_string();
        let mut chain = folder_ancestors(&folder);
        if !folder.is_empty() {
            chain.push(folder.clone());
        }
        let mut parent = String::new();
        for path in chain {
            subfolders.entry(parent.clone()).or_default().insert(path.clone());
            parent = path;
        }
        files.entry(folder).or_default().push(at);
    }
    fn count(path: &str, subfolders: &BTreeMap<String, BTreeSet<String>>, files: &BTreeMap<String, Vec<usize>>) -> usize {
        files.get(path).map_or(0, Vec::len)
            + subfolders
                .get(path)
                .map_or(0, |subs| subs.iter().map(|sub| count(sub, subfolders, files)).sum())
    }
    fn walk(
        c: &ContractState,
        path: &str,
        depth: usize,
        subfolders: &BTreeMap<String, BTreeSet<String>>,
        files: &BTreeMap<String, Vec<usize>>,
        rows: &mut Vec<DescRow>,
    ) {
        for sub in subfolders.get(path).into_iter().flatten() {
            let open = c.is_open(&desc_key(sub));
            rows.push(DescRow::Folder {
                path: sub.clone(),
                depth,
                count: count(sub, subfolders, files),
                open,
            });
            if open {
                walk(c, sub, depth + 1, subfolders, files, rows);
            }
        }
        for file in files.get(path).into_iter().flatten() {
            rows.push(DescRow::File { file: *file, depth });
        }
    }
    let mut rows = Vec::new();
    walk(c, "", 0, &subfolders, &files, &mut rows);
    rows
}

fn msg_rows(c: &ContractState, model: &ContractModel) -> Vec<MsgRow> {
    fn walk(c: &ContractState, model: &ContractModel, message: &ProtoMessage, depth: usize, rows: &mut Vec<MsgRow>) {
        let name = bare(&message.full_name).to_string();
        let open = c.is_open(&msg_key(&name));
        rows.push(MsgRow::Message { name: name.clone(), depth, count: message.fields.len(), open });
        if !open {
            return;
        }
        for field in 0..message.fields.len() {
            rows.push(MsgRow::Field { message: name.clone(), field, depth: depth + 1 });
        }
        for nested in &message.nested {
            if let Some(child) = message_of(model, bare(nested)) {
                walk(c, model, child, depth + 1, rows);
            }
        }
    }
    let mut rows = Vec::new();
    for message in model.proto.top_level() {
        walk(c, model, message, 0, &mut rows);
    }
    rows
}

fn row_count(c: &ContractState, model: &ContractModel) -> usize {
    match c.sub {
        Sub::Descriptors => desc_rows(c, model).len(),
        Sub::Messages => msg_rows(c, model).len(),
    }
}

/// What the selected row is.
/// What the CONTRACT tab has selected. The tests of the search use it.
#[cfg(test)]
pub(super) fn current_target(state: &OfferState, model: &ContractModel) -> Option<Target> {
    current(&state.contract, model)
}

fn current(c: &ContractState, model: &ContractModel) -> Option<Target> {
    match c.sub {
        Sub::Descriptors => match desc_rows(c, model).get(c.desc.selected)? {
            DescRow::Folder { path, .. } => Some(Target::Folder(path.clone())),
            DescRow::File { file, .. } => Some(Target::File(*file)),
        },
        Sub::Messages => match msg_rows(c, model).get(c.msg.selected)? {
            MsgRow::Message { name, .. } => Some(Target::Message(name.clone())),
            MsgRow::Field { message, field, .. } => Some(Target::Field(message.clone(), *field)),
        },
    }
}

/// The target of a place of the table, `Peer.promises`.
fn field_target(model: &ContractModel, path: &str) -> Option<Target> {
    let (message, field) = path.rsplit_once('.')?;
    let at = message_of(model, message)?.fields.iter().position(|f| f.name == field)?;
    Some(Target::Field(message.to_string(), at))
}

// ---------------------------------------------------------------------------
// The detail text
// ---------------------------------------------------------------------------

/// A piece of a line, with a style, and perhaps a target.
#[derive(Clone)]
struct Seg {
    text: String,
    style: Style,
    link: Option<Target>,
}

fn seg(text: impl Into<String>, style: Style) -> Seg {
    Seg { text: text.into(), style, link: None }
}

fn link_seg(text: impl Into<String>, target: Target) -> Seg {
    Seg { text: text.into(), style: Style::default().fg(accent()), link: Some(target) }
}

fn plain_style() -> Style {
    Style::default().fg(text_colour())
}

fn muted_style() -> Style {
    Style::default().fg(muted())
}

/// The pieces of a line cut at the spaces. A link is one piece, and a piece that touches
/// a link stays with it.
fn words_of(segs: Vec<Seg>) -> Vec<Vec<Seg>> {
    let mut words: Vec<Vec<Seg>> = Vec::new();
    let mut word: Vec<Seg> = Vec::new();
    for piece in segs {
        if piece.link.is_some() {
            word.push(piece);
            continue;
        }
        let mut buffer = String::new();
        for c in piece.text.chars() {
            if c == ' ' || c == '\t' {
                if !buffer.is_empty() {
                    word.push(seg(std::mem::take(&mut buffer), piece.style));
                }
                if !word.is_empty() {
                    words.push(std::mem::take(&mut word));
                }
            } else {
                buffer.push(c);
            }
        }
        if !buffer.is_empty() {
            word.push(seg(buffer, piece.style));
        }
    }
    if !word.is_empty() {
        words.push(word);
    }
    words
}

fn word_width(word: &[Seg]) -> usize {
    word.iter().map(|s| s.text.width()).sum()
}

/// A word that is wider than `room`: a link is shortened, other text is cut in pieces.
fn fit_word(word: Vec<Seg>, room: usize) -> Vec<Vec<Seg>> {
    let total = word_width(&word);
    if total <= room {
        return vec![word];
    }
    if word.iter().any(|s| s.link.is_some()) {
        let others = total - word.iter().filter(|s| s.link.is_some()).map(|s| s.text.width()).sum::<usize>();
        let word = word
            .into_iter()
            .map(|mut s| {
                if s.link.is_some() {
                    s.text = truncate(&s.text, room.saturating_sub(others).max(2));
                }
                s
            })
            .collect();
        return vec![word];
    }
    let style = word[0].style;
    let text: String = word.iter().map(|s| s.text.as_str()).collect();
    split_to_width(&text, room.max(1)).into_iter().map(|piece| vec![seg(piece, style)]).collect()
}

/// The lines of a detail pane, and the links that they hold.
struct Builder {
    width: usize,
    /// The link that Enter follows.
    cursor: usize,
    lines: Vec<Line<'static>>,
    /// Each link, with the index of its line.
    links: Vec<(Target, usize)>,
}

impl Builder {
    fn new(width: usize, cursor: usize) -> Builder {
        Builder { width: width.max(4), cursor, lines: Vec::new(), links: Vec::new() }
    }

    fn rule(&mut self, title: &str) {
        self.lines.push(rule(title, self.width));
    }

    fn push(&mut self, line: Line<'static>) {
        self.lines.push(line);
    }

    fn text(&mut self, text: &str, style: Style) {
        for line in wrap_text(text, self.width) {
            self.lines.push(Line::from(Span::styled(line, style)));
        }
    }

    /// Put a line together from its pieces. The lines after the first start with `indent`
    /// spaces.
    fn flow(&mut self, segs: Vec<Seg>, indent: usize) {
        let indent = indent.min(self.width / 2);
        let room = self.width - indent;
        let mut current: Vec<Seg> = Vec::new();
        let mut used = 0;
        let mut first = true;
        let words = words_of(segs);
        if words.is_empty() {
            self.lines.push(Line::from(""));
            return;
        }
        for word in words {
            for piece in fit_word(word, room.max(1)) {
                let width = word_width(&piece);
                let space = usize::from(!current.is_empty() && !(first && used == 0));
                let start = if first { 0 } else { indent };
                if !current.is_empty() && start + used + space + width > self.width {
                    self.flush(std::mem::take(&mut current), first, indent);
                    first = false;
                    used = 0;
                }
                if !current.is_empty() {
                    current.push(seg(" ", plain_style()));
                    used += 1;
                }
                used += width;
                current.extend(piece);
            }
        }
        self.flush(current, first, indent);
    }

    fn flush(&mut self, segs: Vec<Seg>, first: bool, indent: usize) {
        let mut spans: Vec<Span<'static>> = Vec::new();
        if !first {
            spans.push(Span::raw(" ".repeat(indent)));
        }
        let line_at = self.lines.len();
        for piece in segs {
            let style = match piece.link {
                Some(target) => {
                    let at = self.links.len();
                    self.links.push((target, line_at));
                    if at == self.cursor {
                        selected_style()
                    } else {
                        piece.style
                    }
                }
                None => piece.style,
            };
            spans.push(Span::styled(piece.text, style));
        }
        self.lines.push(Line::from(spans));
    }
}

/// What a detail pane shows.
struct Detail {
    title: String,
    lines: Vec<Line<'static>>,
    links: Vec<(Target, usize)>,
    /// The number of lines of the whole text. With `windowed`, `lines` holds only the
    /// lines that fit, and not the whole text.
    total: usize,
    windowed: bool,
    bibliography: usize,
    used_by: usize,
}

fn status_of(state: State) -> (char, Color, &'static str) {
    let (symbol, colour) = mark_of(state);
    let word = match state {
        State::Used => "USED",
        State::NotUsed => "NOT USED",
        State::Unknown => "NO FILE",
        State::NoOffer => "NO OFFER",
        State::NotListed => "NOT LISTED",
    };
    (symbol, colour, word)
}

fn is_id_at(bytes: &[u8], at: usize) -> bool {
    let id = &bytes[at..at + 129];
    let is_word = |b: u8| b.is_ascii_alphanumeric() || b == b'_';
    id[..64].iter().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
        && id[64] == b':'
        && id[65..].iter().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
        && (at == 0 || !is_word(bytes[at - 1]))
        && (at + 129 == bytes.len() || !is_word(bytes[at + 129]))
}

/// A line of a formal, with each id as a link `→ folder/name` to its file. An id that no
/// file has stays as a short id with `!`.
fn formal_segments(model: &ContractModel, line: &str) -> Vec<Seg> {
    let bytes = line.as_bytes();
    let mut out = Vec::new();
    let mut plain = 0;
    let mut at = 0;
    while at + 129 <= bytes.len() {
        if is_id_at(bytes, at) {
            out.push(seg(&line[plain..at], plain_style()));
            let id = &line[at..at + 129];
            match model.descriptors.find(id) {
                Some(file) => out.push(link_seg(
                    format!("→ {}", rel_name(&model.descriptors.files[file].rel)),
                    Target::File(file),
                )),
                None => out.push(seg(
                    format!("! {} (no file)", short_id(id)),
                    Style::default().fg(warn()),
                )),
            }
            at += 129;
            plain = at;
        } else {
            at += 1;
        }
    }
    out.push(seg(&line[plain..], plain_style()));
    out
}

/// The text of a line of a document: no control character, tabs as spaces.
fn clean_line(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes)
        .chars()
        .flat_map(|c| match c {
            '\t' => vec![' '; 4],
            c if c.is_control() => vec!['·'],
            c => vec![c],
        })
        .collect()
}

/// Lines `first..first + count` of a document, each with its number, cut to `width`.
fn document_lines(bytes: &[u8], first: usize, count: usize, total: usize, width: usize) -> Vec<Line<'static>> {
    let digits = total.to_string().len();
    let room = width.saturating_sub(digits + 2).max(1);
    bytes
        .split(|b| *b == b'\n')
        .enumerate()
        .skip(first)
        .take(count.min(total.saturating_sub(first)))
        .map(|(at, line)| {
            Line::from(vec![
                Span::styled(format!("{:>digits$}  ", at + 1), muted_style()),
                Span::styled(truncate(&clean_line(line), room), plain_style()),
            ])
        })
        .collect()
}

/// Text with lines that a writer broke by hand, as paragraphs. A blank line, and a line
/// that starts with `- `, start a paragraph. The other lines join the one before.
fn paragraphs(text: &str) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    let mut joined = false;
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() {
            out.push(String::new());
            joined = false;
        } else if joined && !line.starts_with("- ") {
            let last = out.last_mut().expect("a paragraph is open");
            last.push(' ');
            last.push_str(line);
        } else {
            out.push(line.to_string());
            joined = true;
        }
    }
    out
}

/// A text of the contract as paragraphs. An id in it is a link.
fn contract_text(b: &mut Builder, model: &ContractModel, text: &str) {
    for paragraph in paragraphs(text) {
        b.flow(formal_segments(model, &paragraph), 0);
    }
}

/// A marked file for a list: `● name`, the name is the link.
fn file_entry(c: &ContractState, model: &ContractModel, file: usize) -> Vec<Seg> {
    let (symbol, colour, _) = status_of(c.state_of(file));
    vec![
        seg(format!("{symbol} "), Style::default().fg(colour)),
        link_seg(model.descriptors.files[file].name().to_string(), Target::File(file)),
    ]
}

/// The links to the files of `files` in a list, one on each line.
fn file_list(b: &mut Builder, c: &ContractState, model: &ContractModel, files: &[usize]) {
    for file in files {
        let mut segs = vec![seg("  ", plain_style())];
        segs.extend(file_entry(c, model, *file));
        b.flow(segs, 4);
    }
}

fn used_count(c: &ContractState, files: impl IntoIterator<Item = usize>) -> usize {
    files.into_iter().filter(|f| c.state_of(*f) == State::Used).count()
}

/// The files of a folder, and of the folders under it.
fn files_under(model: &ContractModel, path: &str) -> Vec<usize> {
    (0..model.descriptors.files.len())
        .filter(|file| {
            let folder = folder_of(model, *file);
            folder == path || folder.strip_prefix(path).map_or(false, |rest| rest.starts_with('/'))
        })
        .collect()
}

fn files_in(model: &ContractModel, path: &str) -> Vec<usize> {
    (0..model.descriptors.files.len()).filter(|file| folder_of(model, *file) == path).collect()
}

/// The line "place" for a folder: the fields that take it, as links.
fn place_segments(model: &ContractModel, folder: &str) -> Vec<Seg> {
    let mut segs = vec![seg("place ", Style::default().fg(label_colour()))];
    let fields = fields_of(folder);
    if fields.is_empty() {
        let text = if NO_PLACE.contains(&folder) {
            "none: only in the formal of another descriptor"
        } else {
            "not in the table field → folders"
        };
        let style = if NO_PLACE.contains(&folder) { muted_style() } else { Style::default().fg(warn()) };
        segs.push(seg(text, style));
        return segs;
    }
    for (at, field) in fields.iter().enumerate() {
        if at > 0 {
            segs.push(seg(", ", plain_style()));
        }
        match field_target(model, field) {
            Some(target) => segs.push(link_seg(field.to_string(), target)),
            None => segs.push(seg(field.to_string(), plain_style())),
        }
    }
    segs
}

fn header(b: &mut Builder, left: &str, mark: Option<(char, Color, &str)>) {
    b.push(header_line(left, mark, b.width));
}

fn file_detail(c: &ContractState, model: &ContractModel, at: usize, b: &mut Builder) -> (usize, usize) {
    let file = &model.descriptors.files[at];
    let state = c.state_of(at);
    let (symbol, colour, word) = status_of(state);
    let tags: Vec<&str> = file.tags.iter().map(String::as_str).filter(|t| *t != file.name()).collect();
    let name = if tags.is_empty() { file.name().to_string() } else { format!("{} · {}", file.name(), tags.join(", ")) };
    let word = if file.is_document() { format!("DOCUMENT · {symbol} {word}") } else { word.to_string() };
    header(b, &name, Some((symbol, colour, &word)));
    if c.show_full_id {
        b.text(&format!("id {}", file.id), plain_style());
        b.text("[c] copy  [i] short id", muted_style());
    } else {
        b.text(&format!("id {}   [c] copy  [i] full id", short_id(&file.id)), plain_style());
    }
    let folder = folder_of(model, at).to_string();
    let mut segs = vec![seg("folder ", Style::default().fg(label_colour())), link_seg(folder.clone(), Target::Folder(folder.clone()))];
    if let Some(class) = &file.class {
        segs.push(seg(format!("   class {class}"), plain_style()));
    }
    if file.is_document() {
        segs.push(seg(format!("   {} bytes   names no descriptor", file.formal.len()), plain_style()));
    }
    b.flow(segs, 2);
    b.flow(place_segments(model, &folder), 2);
    if let Some(item) = c.index.item.get(at).copied().flatten().map(|i| &model.items[i]) {
        for used in &item.uses {
            let code = match used.entry.code.rsplit_once(':') {
                Some((path, function)) => format!("{path} · {function}"),
                None => used.entry.code.clone(),
            };
            b.flow(
                vec![
                    seg("node  ", Style::default().fg(label_colour())),
                    seg(format!("used at {} · {code}", used.place), plain_style()),
                ],
                6,
            );
        }
    }
    if !file.prose.trim().is_empty() {
        b.rule("PROSE");
        contract_text(b, model, &file.prose);
    }
    b.rule("FORMAL");
    if file.is_document() {
        let total = c.lines_of(model, at);
        b.text(
            &format!("The formal is the exact bytes of the document. {total} lines."),
            muted_style(),
        );
        for line in document_lines(&file.formal, 0, 8, total, b.width) {
            b.push(line);
        }
        if total > 8 {
            b.push(Line::from(Span::styled("…", muted_style())));
        }
    } else {
        for line in String::from_utf8_lossy(&file.formal).lines() {
            b.flow(formal_segments(model, line), 2);
        }
    }
    let used = &c.index.used_by[at];
    let mut bibliography = b.lines.len();
    if !file.is_document() {
        let refs = &c.index.refs[at];
        b.rule(&format!("BIBLIOGRAPHY ({})", refs.len()));
        bibliography = b.lines.len() - 1;
        if refs.is_empty() {
            b.text("This formal names no descriptor.", muted_style());
        }
        for target in refs {
            b.flow(vec![link_seg(format!("→ {}", rel_name(&model.descriptors.files[*target].rel)), Target::File(*target))], 2);
        }
        if c.show_closure {
            let closure = model.descriptors.bibliography(&[file.formal.as_slice()], true, false).unwrap_or_default();
            b.rule(&format!("CLOSURE ({} files)", closure.len()));
            for entry in &closure {
                b.flow(
                    vec![link_seg(
                        format!("→ {}", rel_name(&model.descriptors.files[entry.file].rel)),
                        Target::File(entry.file),
                    )],
                    2,
                );
            }
        }
        b.text(
            &format!(
                "[b] {} the closure   [u] used by ({})",
                if c.show_closure { "hide" } else { "open" },
                used.len()
            ),
            muted_style(),
        );
    }
    let used_by = b.lines.len();
    if file.is_document() || c.show_used_by {
        b.rule(&format!("USED BY ({})", used.len()));
        if used.is_empty() {
            b.text("No descriptor names this file.", muted_style());
        }
        for source in used {
            b.flow(vec![link_seg(format!("→ {}", rel_name(&model.descriptors.files[*source].rel)), Target::File(*source))], 2);
        }
    }
    if file.is_document() {
        b.text("[Enter] page the text   [u] used by", muted_style());
    }
    (bibliography, used_by)
}

fn folder_detail(c: &ContractState, model: &ContractModel, path: &str, b: &mut Builder) {
    let direct = files_in(model, path);
    let all = files_under(model, path);
    let used = used_count(c, all.iter().copied());
    header(b, path, Some(('●', if used > 0 { good() } else { muted() }, &format!("{used} of {} used", all.len()))));
    if let Some(class) = direct.first().and_then(|f| model.descriptors.files[*f].class.clone()) {
        b.text(&format!("class {class}"), plain_style());
    }
    if !direct.is_empty() || has_place(path) {
        b.flow(place_segments(model, path), 2);
    }
    let subfolders: BTreeSet<String> = all
        .iter()
        .map(|f| folder_of(model, *f).to_string())
        .filter(|folder| folder.len() > path.len() && folder.starts_with(path) && folder.as_bytes()[path.len()] == b'/')
        .map(|folder| {
            let rest = &folder[path.len() + 1..];
            format!("{path}/{}", rest.split('/').next().unwrap_or(rest))
        })
        .collect();
    if !subfolders.is_empty() {
        b.rule("FOLDERS");
        for sub in subfolders {
            let count = files_under(model, &sub).len();
            b.flow(vec![seg("▸ ", muted_style()), link_seg(sub.clone(), Target::Folder(sub)), seg(format!("  {count} files"), muted_style())], 4);
        }
    }
    if !direct.is_empty() {
        b.rule(&format!("FILES ({})", direct.len()));
        file_list(b, c, model, &direct);
    }
}

fn message_detail(c: &ContractState, model: &ContractModel, name: &str, b: &mut Builder) {
    let Some(message) = message_of(model, name) else { return };
    header(b, name, None);
    b.text(&format!("message · {} fields", message.fields.len()), muted_style());
    b.rule("CONTRACT TEXT");
    if message.comment.trim().is_empty() {
        b.text("The contract has no comment for this message.", muted_style());
    } else {
        contract_text(b, model, &message.comment);
    }
    if !message.fields.is_empty() {
        b.rule("FIELDS");
    }
    for (at, field) in message.fields.iter().enumerate() {
        let path = format!("{name}.{}", field.name);
        let folders = folders_of(&path);
        let used = used_count(c, folders.iter().flat_map(|folder| files_in(model, folder)));
        let mark = if folders.is_empty() {
            seg("  ", plain_style())
        } else if used > 0 {
            seg("● ", Style::default().fg(good()))
        } else {
            seg("○ ", muted_style())
        };
        let mut segs = vec![
            mark,
            link_seg(format!("{:>2} {}", field.number, field.name), Target::Field(name.to_string(), at)),
            seg("  ", plain_style()),
        ];
        segs.extend(type_segments(model, field));
        b.flow(segs, 6);
    }
    if !message.nested.is_empty() {
        b.rule("MESSAGES INSIDE");
        for nested in &message.nested {
            b.flow(vec![link_seg(bare(nested).to_string(), Target::Message(bare(nested).to_string()))], 2);
        }
    }
}

/// The type of a field as text. A message of the contract is a link.
fn type_segments(model: &ContractModel, field: &ProtoField) -> Vec<Seg> {
    let prefix = if field.repeated { "repeated " } else { "" };
    let shown = bare(&field.type_name).to_string();
    let mut segs = vec![seg(prefix, muted_style())];
    if message_of(model, &shown).is_some() {
        segs.push(link_seg(shown.clone(), Target::Message(shown)));
    } else {
        segs.push(seg(shown, muted_style()));
    }
    segs
}

fn field_detail(c: &ContractState, model: &ContractModel, name: &str, at: usize, b: &mut Builder) {
    let Some(field) = message_of(model, name).and_then(|m| m.fields.get(at)) else { return };
    let path = format!("{name}.{}", field.name);
    let folders = folders_of(&path);
    let files: Vec<usize> = folders.iter().flat_map(|folder| files_in(model, folder)).collect();
    let used = used_count(c, files.iter().copied());
    let mark = if folders.is_empty() {
        None
    } else if used > 0 {
        Some(('●', good(), format!("{used} now")))
    } else {
        Some(('○', muted(), "0 now".to_string()))
    };
    header(b, &path, mark.as_ref().map(|(s, c, w)| (*s, *c, w.as_str())));
    let mut segs = vec![seg(
        format!("field {} · ", field.number),
        muted_style(),
    )];
    segs.extend(type_segments(model, field));
    if let Some(oneof) = &field.oneof {
        segs.push(seg(format!("  oneof {oneof}"), muted_style()));
    }
    b.flow(segs, 2);
    b.text("[Enter] follow   [l] next link   [Backspace] back", muted_style());
    b.rule("CONTRACT TEXT");
    if field.comment.trim().is_empty() {
        b.text("The contract has no comment for this field.", muted_style());
    } else {
        contract_text(b, model, &field.comment);
    }
    b.rule("DESCRIPTORS THAT THIS PLACE TAKES");
    if folders.is_empty() {
        b.text("The table field → folders has no folder for this field.", muted_style());
    }
    for folder in folders {
        let in_folder = files_in(model, folder);
        b.flow(
            vec![
                link_seg((*folder).to_string(), Target::Folder((*folder).to_string())),
                seg(format!("   {} files", in_folder.len()), muted_style()),
            ],
            4,
        );
        file_list(b, c, model, &in_folder);
    }
    if let Some(list) = (name == "Peer").then(|| FIELDS.iter().position(|(n, _)| *n == field.name)).flatten() {
        b.rule("EXPOSED NOW");
        let entries = entries_of(model, list);
        if entries.is_empty() {
            b.text("The node announces no entry in this field.", muted_style());
        }
        for entry in entries {
            let target = model.descriptors.find(&entry.id).map(Target::File);
            let label = entry_label(model, entry);
            let mut segs = vec![match target {
                Some(target) => link_seg(label, target),
                None => seg(label, Style::default().fg(warn())),
            }];
            let value = value_text(entry);
            if !value.is_empty() {
                segs.push(seg(format!("  {value}"), plain_style()));
            }
            b.flow(segs, 4);
        }
    }
}

/// The detail pane for the selected row. `scroll` and `height` choose the lines of a
/// document that the pager shows.
fn build_detail(c: &ContractState, model: &ContractModel, width: usize, height: usize, scroll: usize) -> Detail {
    let mut b = Builder::new(width, c.link);
    let target = current(c, model);
    let mut title = " CONTRACT ".to_string();
    let mut bibliography = 0;
    let mut used_by = 0;
    match &target {
        Some(Target::File(at)) if c.paging && model.descriptors.files[*at].is_document() => {
            let file = &model.descriptors.files[*at];
            let total = c.lines_of(model, *at);
            let lines = document_lines(&file.formal, scroll, height, total, width);
            return Detail {
                title: format!(" {} · {} bytes ", rel_name(&file.rel), file.formal.len()),
                lines,
                links: Vec::new(),
                total,
                windowed: true,
                bibliography,
                used_by,
            };
        }
        Some(Target::File(at)) => {
            title = format!(" {} ", rel_name(&model.descriptors.files[*at].rel));
            (bibliography, used_by) = file_detail(c, model, *at, &mut b);
        }
        Some(Target::Folder(path)) => {
            title = format!(" {path} ");
            folder_detail(c, model, path, &mut b);
        }
        Some(Target::Message(name)) => {
            title = format!(" {name} ");
            message_detail(c, model, name, &mut b);
        }
        Some(Target::Field(name, at)) => {
            let field = message_of(model, name).and_then(|m| m.fields.get(*at)).map_or("", |f| f.name.as_str());
            title = format!(" {name}.{field} ");
            field_detail(c, model, name, *at, &mut b);
        }
        None => b.text("Nothing is selected.", muted_style()),
    }
    let total = b.lines.len();
    Detail { title, lines: b.lines, links: b.links, total, windowed: false, bibliography, used_by }
}

// ---------------------------------------------------------------------------
// The actions
// ---------------------------------------------------------------------------

impl OfferState {
    /// Run `f` with the model, if the page can draw. The model leaves the state while `f`
    /// runs, so `f` can change the state.
    fn with_model<R>(&mut self, f: impl FnOnce(&mut OfferState, &ContractModel) -> R) -> Option<R> {
        let loaded = self.loaded.take()?;
        let ready = loaded.looked.is_ok() && loaded.model.offer.is_some();
        let out = ready.then(|| f(self, &loaded.model));
        self.loaded = Some(loaded);
        out
    }

    /// The index of the selected row of the view that the tab shows.
    #[cfg(test)]
    pub(super) fn contract_selected_row(&self) -> usize {
        self.contract.view().selected
    }

    /// The tab state for a model that was just read.
    pub(super) fn reset_contract(&mut self, model: &ContractModel) {
        self.contract = ContractState::new(model);
    }

    fn contract_reset_view(&mut self) {
        self.contract.link = 0;
        self.contract.paging = false;
        self.contract.show_closure = false;
        self.contract.show_used_by = false;
        self.contract.show_full_id = false;
        self.detail_scroll = 0;
    }

    pub fn contract_select_sub(&mut self, sub: Sub) {
        if self.contract.sub != sub {
            self.contract.sub = sub;
            self.contract_reset_view();
        }
        self.focus = Focus::Tree;
        self.contract.paging = false;
    }

    pub(super) fn contract_move_selection(&mut self, delta: isize) {
        let moved = self.with_model(|state, model| {
            let count = row_count(&state.contract, model);
            if count == 0 {
                return false;
            }
            let view = state.contract.view_mut();
            let next = (view.selected as isize).saturating_add(delta).clamp(0, count as isize - 1) as usize;
            let changed = next != view.selected;
            view.selected = next;
            changed
        });
        if moved == Some(true) {
            self.contract_reset_view();
        }
    }

    pub fn contract_move(&mut self, delta: isize) {
        match self.focus {
            Focus::Tree => self.contract_move_selection(delta),
            Focus::Detail => self.scroll_by(delta),
        }
    }

    pub fn contract_page(&mut self, direction: isize) {
        match self.focus {
            Focus::Tree => {
                let height = self.tree_area.height.max(2) as isize - 1;
                self.contract_move_selection(direction * height)
            }
            Focus::Detail => {
                let height = self.detail_area.height.max(2) as isize - 1;
                self.scroll_by(direction * height)
            }
        }
    }

    pub fn contract_jump(&mut self, to_end: bool) {
        match self.focus {
            Focus::Tree => self.contract_move_selection(if to_end { isize::MAX / 2 } else { isize::MIN / 2 }),
            Focus::Detail => self.detail_scroll = if to_end { self.max_scroll() } else { 0 },
        }
    }

    /// Open the folder or the message under the selection. False if it is not one, or it
    /// is open already.
    fn contract_set_open(&mut self, open: bool) -> bool {
        self.with_model(|state, model| {
            let key = match current(&state.contract, model) {
                Some(Target::Folder(path)) => desc_key(&path),
                Some(Target::Message(name)) => msg_key(&name),
                _ => return false,
            };
            if state.contract.is_open(&key) == open {
                return false;
            }
            state.contract.set_open(key, open);
            true
        })
        .unwrap_or(false)
    }

    pub fn contract_right(&mut self) {
        if self.focus != Focus::Tree {
            return;
        }
        if self.contract_set_open(true) {
            return;
        }
        let is_folder = self
            .with_model(|state, model| {
                matches!(current(&state.contract, model), Some(Target::Folder(_) | Target::Message(_)))
            })
            .unwrap_or(false);
        if is_folder {
            self.contract_move_selection(1);
        } else {
            self.contract_enter();
        }
    }

    pub fn contract_left(&mut self) {
        if self.focus == Focus::Detail {
            self.contract.paging = false;
            self.focus = Focus::Tree;
            return;
        }
        if self.contract_set_open(false) {
            return;
        }
        self.with_model(|state, model| {
            let depth_of = |sub: Sub| -> Option<(Vec<usize>, usize)> {
                match sub {
                    Sub::Descriptors => {
                        let rows = desc_rows(&state.contract, model);
                        let depths: Vec<usize> = rows
                            .iter()
                            .map(|r| match r {
                                DescRow::Folder { depth, .. } | DescRow::File { depth, .. } => *depth,
                            })
                            .collect();
                        let is_folder: Vec<usize> = rows
                            .iter()
                            .enumerate()
                            .filter(|(_, r)| matches!(r, DescRow::Folder { .. }))
                            .map(|(at, _)| at)
                            .collect();
                        let selected = state.contract.desc.selected;
                        let depth = *depths.get(selected)?;
                        let parent = is_folder
                            .into_iter()
                            .rev()
                            .find(|at| *at < selected && depths[*at] + 1 == depth)?;
                        Some((vec![parent], 0))
                    }
                    Sub::Messages => {
                        let rows = msg_rows(&state.contract, model);
                        let depths: Vec<usize> = rows
                            .iter()
                            .map(|r| match r {
                                MsgRow::Message { depth, .. } | MsgRow::Field { depth, .. } => *depth,
                            })
                            .collect();
                        let selected = state.contract.msg.selected;
                        let depth = *depths.get(selected)?;
                        let parent = (0..selected).rev().find(|at| {
                            depths[*at] + 1 == depth && matches!(rows[*at], MsgRow::Message { .. })
                        })?;
                        Some((vec![parent], 0))
                    }
                }
            };
            if let Some((parent, _)) = depth_of(state.contract.sub) {
                state.contract.view_mut().selected = parent[0];
                state.contract.link = 0;
                state.detail_scroll = 0;
            }
        });
    }

    pub fn contract_enter(&mut self) {
        if self.focus == Focus::Detail {
            self.contract_follow();
            return;
        }
        if self.contract_set_open(true) {
            return;
        }
        let acted = self
            .with_model(|state, model| match current(&state.contract, model) {
                Some(Target::Folder(path)) => {
                    // The folder is open already: close it.
                    state.contract.set_open(desc_key(&path), false);
                    true
                }
                Some(Target::Message(name)) => {
                    state.contract.set_open(msg_key(&name), false);
                    true
                }
                Some(Target::File(at)) => {
                    state.contract.paging = model.descriptors.files[at].is_document();
                    false
                }
                _ => false,
            })
            .unwrap_or(true);
        if !acted {
            self.focus = Focus::Detail;
            self.detail_scroll = 0;
            self.contract.link = 0;
        }
    }

    /// Enter in the detail pane: follow the link that is marked.
    fn contract_follow(&mut self) {
        if self.contract.paging {
            return;
        }
        let width = self.detail_area.width as usize;
        self.with_model(|state, model| {
            let detail = build_detail(&state.contract, model, width, 0, 0);
            if let Some((target, _)) = detail.links.get(state.contract.link).cloned() {
                state.goto(model, target, true);
            }
        });
    }

    /// Backspace: leave the pager, or go back along the history. On a narrow terminal the
    /// detail pane is a page of its own, so Backspace goes back to the tree first.
    pub fn contract_back(&mut self) {
        if self.contract.paging || (self.narrow && self.focus == Focus::Detail) {
            self.contract.paging = false;
            self.focus = Focus::Tree;
            return;
        }
        if !self.history_back() && self.focus == Focus::Detail {
            self.focus = Focus::Tree;
        }
    }

    /// The place where the operator is now, as the history keeps it.
    fn spot_here(&self, model: &ContractModel) -> Option<Spot> {
        if self.tab == Tab::Contract {
            current(&self.contract, model).map(Spot::Contract)
        } else {
            Some(Spot::Rows { tab: self.tab, selected: self.selected, offset: self.tree_offset })
        }
    }

    fn push_history(&mut self, spot: Spot) {
        if self.history.last() != Some(&spot) {
            self.history.push(spot);
            if self.history.len() > HISTORY_LIMIT {
                self.history.remove(0);
            }
        }
    }

    /// Go back one place of the history. False if there is none.
    pub(super) fn history_back(&mut self) -> bool {
        let Some(spot) = self.history.pop() else { return false };
        match spot {
            Spot::Rows { tab, selected, offset } => {
                self.tab = tab;
                self.selected = selected;
                self.tree_offset = offset;
                self.detail_scroll = 0;
                self.focus = Focus::Tree;
            }
            Spot::Contract(target) => {
                self.tab = Tab::Contract;
                self.with_model(|state, model| state.goto(model, target, false));
                self.focus = Focus::Tree;
            }
        }
        true
    }

    /// Show `target` in the CONTRACT tab. With `push`, the place that the operator leaves
    /// goes into the history. On a narrow terminal the detail is shown, as it is the
    /// only pane that fits.
    pub(super) fn open_in_contract(&mut self, target: Target, push: bool, narrow: bool) {
        self.with_model(|state, model| {
            if push {
                if let Some(here) = state.spot_here(model) {
                    state.push_history(here);
                }
            }
            state.tab = Tab::Contract;
            state.goto(model, target, false);
        });
        self.focus = if narrow { Focus::Detail } else { Focus::Tree };
    }

    /// Select what `target` is, in the sub-view that holds it, with its folders open.
    fn goto(&mut self, model: &ContractModel, target: Target, push: bool) {
        if push {
            if let Some(now) = current(&self.contract, model) {
                if now != target {
                    self.push_history(Spot::Contract(now));
                }
            }
        }
        let c = &mut self.contract;
        match &target {
            Target::File(at) => {
                c.sub = Sub::Descriptors;
                let folder = folder_of(model, *at).to_string();
                for path in folder_ancestors(&folder).into_iter().chain((!folder.is_empty()).then_some(folder)) {
                    c.set_open(desc_key(&path), true);
                }
            }
            Target::Folder(path) => {
                c.sub = Sub::Descriptors;
                for ancestor in folder_ancestors(path).into_iter().chain(Some(path.clone())) {
                    c.set_open(desc_key(&ancestor), true);
                }
            }
            Target::Message(name) | Target::Field(name, _) => {
                c.sub = Sub::Messages;
                for ancestor in message_ancestors(name).into_iter().chain(Some(name.clone())) {
                    c.set_open(msg_key(&ancestor), true);
                }
            }
        }
        let at = match c.sub {
            Sub::Descriptors => desc_rows(c, model).iter().position(|row| match (row, &target) {
                (DescRow::File { file, .. }, Target::File(f)) => file == f,
                (DescRow::Folder { path, .. }, Target::Folder(p)) => path == p,
                _ => false,
            }),
            Sub::Messages => msg_rows(c, model).iter().position(|row| match (row, &target) {
                (MsgRow::Message { name, .. }, Target::Message(n)) => name == n,
                (MsgRow::Field { message, field, .. }, Target::Field(m, f)) => message == m && field == f,
                _ => false,
            }),
        };
        if let Some(at) = at {
            c.view_mut().selected = at;
        }
        self.contract_reset_view();
    }

    /// `l` and `L`: the next and the previous link of the detail text.
    pub fn contract_step_link(&mut self, direction: isize) {
        if self.contract.paging {
            return;
        }
        let width = self.detail_area.width as usize;
        self.with_model(|state, model| {
            let detail = build_detail(&state.contract, model, width, 0, 0);
            let count = detail.links.len();
            if count == 0 {
                return;
            }
            let next = (state.contract.link as isize + direction).rem_euclid(count as isize);
            state.contract.link = next as usize;
            state.contract.reveal_link = true;
            state.focus = Focus::Detail;
        });
    }

    /// `b`: show the closure of the bibliography of the selected file.
    pub fn contract_toggle_closure(&mut self) {
        self.with_model(|state, model| {
            if matches!(current(&state.contract, model), Some(Target::File(at)) if !model.descriptors.files[at].is_document())
            {
                state.contract.show_closure = !state.contract.show_closure;
                state.contract.jump = Some(Anchor::Bibliography);
                state.focus = Focus::Detail;
            }
        });
    }

    /// `u`: show the files that name the selected file.
    pub fn contract_toggle_used_by(&mut self) {
        self.with_model(|state, model| {
            if let Some(Target::File(at)) = current(&state.contract, model) {
                if !model.descriptors.files[at].is_document() {
                    state.contract.show_used_by = !state.contract.show_used_by;
                }
                state.contract.jump = Some(Anchor::UsedBy);
                state.focus = Focus::Detail;
            }
        });
    }

    /// `i`: the full id, or the short one.
    pub fn contract_toggle_full_id(&mut self) {
        self.contract.show_full_id = !self.contract.show_full_id;
    }

    /// The full id for `c`: the selected file, or the file under the link in MESSAGES.
    pub fn contract_selected_id(&mut self) -> Option<String> {
        let width = self.detail_area.width as usize;
        self.with_model(|state, model| {
            let file = match current(&state.contract, model)? {
                Target::File(at) => Some(at),
                _ => {
                    let detail = build_detail(&state.contract, model, width, 0, 0);
                    match detail.links.get(state.contract.link)? {
                        (Target::File(at), _) => Some(*at),
                        _ => None,
                    }
                }
            }?;
            Some(model.descriptors.files[file].id.clone())
        })
        .flatten()
    }

    /// The text above the detail pane when the terminal is narrow.
    pub(super) fn contract_breadcrumb(&self, model: &ContractModel) -> String {
        match current(&self.contract, model) {
            Some(Target::File(at)) => rel_name(&model.descriptors.files[at].rel).replace('/', " › "),
            Some(Target::Folder(path)) => path.replace('/', " › "),
            Some(Target::Message(name)) => name.replace('.', " › "),
            Some(Target::Field(name, at)) => {
                let field = message_of(model, &name).and_then(|m| m.fields.get(at)).map_or("", |f| f.name.as_str());
                format!("{} › {field}", name.replace('.', " › "))
            }
            None => String::new(),
        }
    }

    /// A click: a sub-view, a row, or a pane.
    pub fn contract_click(&mut self, position: Position) {
        let sub = self.contract.sub_areas.iter().find(|(_, area)| area.contains(position)).map(|(s, _)| *s);
        if let Some(sub) = sub {
            self.contract_select_sub(sub);
            return;
        }
        if self.contract_point_at(position) {
            self.contract_set_open_toggle();
        } else if self.detail_area.contains(position) {
            self.focus = Focus::Detail;
        }
    }

    fn contract_set_open_toggle(&mut self) {
        self.with_model(|state, model| {
            let key = match current(&state.contract, model) {
                Some(Target::Folder(path)) => desc_key(&path),
                Some(Target::Message(name)) => msg_key(&name),
                _ => return,
            };
            let open = state.contract.is_open(&key);
            state.contract.set_open(key, !open);
        });
    }

    /// Select the row at `position`. False if no row is there.
    pub fn contract_point_at(&mut self, position: Position) -> bool {
        if !self.tree_area.contains(position) {
            return false;
        }
        let area = self.tree_area;
        let hit = self.with_model(|state, model| {
            let at = state.contract.view().offset + (position.y - area.y) as usize;
            if at >= row_count(&state.contract, model) {
                return false;
            }
            state.contract.view_mut().selected = at;
            true
        });
        if hit == Some(true) {
            self.contract_reset_view();
            self.focus = Focus::Tree;
            true
        } else {
            false
        }
    }
}

// ---------------------------------------------------------------------------
// Drawing
// ---------------------------------------------------------------------------

/// The sub-views after the tabs, on the row of the tabs.
pub(super) fn sub_tab_spans(state: &mut OfferState, narrow: bool, x: u16, area: Rect) -> Vec<Span<'static>> {
    let mut spans = vec![Span::styled(" ▸", Style::default().fg(muted()))];
    let mut x = x.saturating_add(2);
    for (sub, title, short) in [(Sub::Descriptors, "DESCRIPTORS", "DESC"), (Sub::Messages, "MESSAGES", "MSG")] {
        let title = if narrow { short } else { title };
        let selected = state.contract.sub == sub;
        let text = if selected { format!(" ◆ {title}") } else { format!(" {title}") };
        let width = text.width() as u16;
        let style = if selected { Style::default().fg(accent()).bold() } else { Style::default().fg(muted()) };
        state
            .contract
            .sub_areas
            .push((sub, Rect::new(x, area.y, width.min(area.right().saturating_sub(x)), 1)));
        x = x.saturating_add(width);
        spans.push(Span::styled(text, style));
    }
    spans
}

pub(super) fn draw(frame: &mut Frame, state: &mut OfferState, model: &ContractModel, body: Rect, narrow: bool) {
    let count = row_count(&state.contract, model);
    let view = state.contract.view_mut();
    view.selected = view.selected.min(count.saturating_sub(1));
    if narrow {
        match state.focus {
            Focus::Tree => draw_tree(frame, state, model, body),
            Focus::Detail => {
                let split = Layout::vertical([Constraint::Length(1), Constraint::Min(0)]).split(body);
                let text = state.contract_breadcrumb(model);
                frame.render_widget(
                    Paragraph::new(Span::styled(truncate(&text, body.width as usize), muted_style())),
                    split[0],
                );
                draw_detail(frame, state, model, split[1]);
            }
        }
        return;
    }
    // The names of the fields are long, so MESSAGES gives its tree more room.
    let tree_width = match state.contract.sub {
        Sub::Descriptors => (body.width * 3 / 10).clamp(24, 36),
        Sub::Messages => (body.width * 2 / 5).clamp(28, 40),
    };
    let split = Layout::horizontal([Constraint::Length(tree_width), Constraint::Min(10)]).split(body);
    draw_tree(frame, state, model, split[0]);
    draw_detail(frame, state, model, split[1]);
}

fn draw_tree(frame: &mut Frame, state: &mut OfferState, model: &ContractModel, area: Rect) {
    let focused = state.focus == Focus::Tree;
    let colour = if focused { accent() } else { muted() };
    let title = match state.contract.sub {
        Sub::Descriptors => format!(" Descriptors · {} ", model.descriptors.files.len()),
        Sub::Messages => " Messages ".to_string(),
    };
    let block = section_block(title, colour);
    let inner = block.inner(area);
    frame.render_widget(block, area);
    state.tree_area = inner;
    let height = inner.height as usize;
    let width = inner.width as usize;
    let c = &mut state.contract;
    let sub = c.sub;
    let (lines_len, selected) = match sub {
        Sub::Descriptors => (desc_rows(c, model).len(), c.desc.selected),
        Sub::Messages => (msg_rows(c, model).len(), c.msg.selected),
    };
    let view = c.view_mut();
    if selected < view.offset {
        view.offset = selected;
    } else if height > 0 && selected >= view.offset + height {
        view.offset = selected + 1 - height;
    }
    view.offset = view.offset.min(lines_len.saturating_sub(height));
    let offset = view.offset;
    let lines: Vec<Line<'static>> = match sub {
        Sub::Descriptors => desc_rows(c, model)
            .iter()
            .enumerate()
            .skip(offset)
            .take(height)
            .map(|(at, row)| desc_line(c, model, row, at == selected, focused, width))
            .collect(),
        Sub::Messages => msg_rows(c, model)
            .iter()
            .enumerate()
            .skip(offset)
            .take(height)
            .map(|(at, row)| msg_line(c, model, row, at == selected, focused, width))
            .collect(),
    };
    if lines.is_empty() {
        let text = match sub {
            Sub::Descriptors => "contract/descriptors/ has no file.",
            Sub::Messages => "The binary has no messages of celaut.proto.",
        };
        frame.render_widget(Paragraph::new(Span::styled(text, muted_style())).wrap(Wrap { trim: false }), inner);
        return;
    }
    frame.render_widget(Paragraph::new(lines), inner);
}

fn desc_line(
    c: &ContractState,
    model: &ContractModel,
    row: &DescRow,
    selected: bool,
    focused: bool,
    width: usize,
) -> Line<'static> {
    match row {
        DescRow::Folder { path, depth, count, open } => {
            let name = path.rsplit('/').next().unwrap_or(path);
            row_line(
                format!("{}{} {name}", "  ".repeat(*depth), if *open { "▾" } else { "▸" }),
                count.to_string(),
                None,
                selected,
                focused,
                width,
            )
        }
        DescRow::File { file, depth } => {
            let (symbol, colour, _) = status_of(c.state_of(*file));
            let pointer = if selected { "▶" } else { " " };
            row_line(
                format!("{} {pointer} {}", "  ".repeat(*depth), model.descriptors.files[*file].name()),
                symbol.to_string(),
                Some((symbol, colour)),
                selected,
                focused,
                width,
            )
        }
    }
}

fn msg_line(
    c: &ContractState,
    model: &ContractModel,
    row: &MsgRow,
    selected: bool,
    focused: bool,
    width: usize,
) -> Line<'static> {
    match row {
        MsgRow::Message { name, depth, count, open } => {
            let short = name.rsplit('.').next().unwrap_or(name);
            row_line(
                format!("{}{} {short}", "  ".repeat(*depth), if *open { "▾" } else { "▸" }),
                count.to_string(),
                None,
                selected,
                focused,
                width,
            )
        }
        MsgRow::Field { message, field, depth } => {
            let Some(item) = message_of(model, message).and_then(|m| m.fields.get(*field)) else {
                return Line::from("");
            };
            let folders = folders_of(&format!("{message}.{}", item.name));
            let used = used_count(c, folders.iter().flat_map(|folder| files_in(model, folder)));
            let mark = if folders.is_empty() {
                None
            } else if used > 0 {
                Some(('●', good()))
            } else {
                Some(('○', muted()))
            };
            let pointer = if selected { "▶" } else { " " };
            let right = match mark {
                Some((symbol, _)) => format!("{} {symbol}", item.number),
                None => item.number.to_string(),
            };
            row_line(
                format!("{} {pointer} {}", "  ".repeat(*depth), item.name),
                right,
                mark,
                selected,
                focused,
                width,
            )
        }
    }
}

fn draw_detail(frame: &mut Frame, state: &mut OfferState, model: &ContractModel, area: Rect) {
    let focused = state.focus == Focus::Detail;
    let colour = if focused { accent() } else { muted() };
    let inner = section_block("", colour).inner(area);
    state.detail_area = inner;
    let height = inner.height as usize;
    let mut detail = build_detail(&state.contract, model, inner.width as usize, height, state.detail_scroll);
    state.detail_lines = detail.total;
    if let Some(anchor) = state.contract.jump.take() {
        state.detail_scroll = match anchor {
            Anchor::Bibliography => detail.bibliography,
            Anchor::UsedBy => detail.used_by,
        };
    }
    if std::mem::take(&mut state.contract.reveal_link) {
        if let Some((_, line)) = detail.links.get(state.contract.link) {
            if *line < state.detail_scroll {
                state.detail_scroll = *line;
            } else if height > 0 && *line >= state.detail_scroll + height {
                state.detail_scroll = *line + 1 - height;
            }
        }
    }
    let clamped = state.detail_scroll.min(state.max_scroll());
    if clamped != state.detail_scroll || detail.windowed {
        // A pager shows the window of the scroll that it was built with.
        state.detail_scroll = clamped;
        if detail.windowed {
            detail = build_detail(&state.contract, model, inner.width as usize, height, clamped);
        }
    }
    let scroll = state.detail_scroll;
    let shown: Vec<Line<'static>> = if detail.windowed {
        detail.lines
    } else {
        detail.lines.into_iter().skip(scroll).take(height).collect()
    };
    render_pane(frame, area, detail.title, shown, detail.total, scroll, height, colour);
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::super::fixture::*;
    use super::super::tests::{click, draw, press, ready_app, text};
    use super::*;
    use crate::contract_model::{folder_class, formal_id, Descriptors};
    use crossterm::event::{KeyCode, MouseButton, MouseEventKind};

    const WIDTHS: [(u16, u16); 4] = [(60, 40), (80, 40), (104, 40), (160, 40)];

    fn contract_app() -> App {
        let mut app = ready_app();
        press(&mut app, KeyCode::Char('3'));
        app
    }

    fn model(app: &App) -> &ContractModel {
        app.offer.ready_model().unwrap()
    }

    fn file_at(app: &App, rel: &str) -> usize {
        model(app).descriptors.by_rel(rel).unwrap_or_else(|| panic!("{rel} is not a file"))
    }

    /// Select a target, as a followed link does, and show the detail.
    fn select(app: &mut App, target: Target) {
        app.offer.with_model(|state, model| state.goto(model, target, false));
        app.offer.focus = Focus::Detail;
    }

    fn walk_dirs(dir: &Path, base: &Path, out: &mut Vec<String>) {
        for entry in std::fs::read_dir(dir).unwrap().flatten() {
            if entry.file_type().unwrap().is_dir() {
                let path = entry.path();
                out.push(path.strip_prefix(base).unwrap().to_string_lossy().into_owned());
                walk_dirs(&path, base, out);
            }
        }
    }

    // -- the table -----------------------------------------------------------

    /// The folders that need a place: the ones with a descriptor file, and the ones that
    /// give a class in their REASON.md. The test reads the folders of the repository, so
    /// it fails when someone adds a folder and does not add it to the table.
    fn folders_of_the_contract() -> Vec<String> {
        let root = repo_root().join("contract/descriptors");
        let mut dirs = Vec::new();
        walk_dirs(&root, &root, &mut dirs);
        dirs.sort();
        dirs.into_iter()
            .filter(|dir| {
                let path = root.join(dir);
                let has_file = std::fs::read_dir(&path)
                    .unwrap()
                    .flatten()
                    .any(|e| e.file_name().to_string_lossy().ends_with(".descriptor"));
                has_file || folder_class(&path).is_some()
            })
            .collect()
    }

    #[test]
    fn every_folder_of_the_contract_has_a_place_in_the_table() {
        let folders = folders_of_the_contract();
        assert!(folders.len() > 30, "the walk found the folders: {folders:?}");
        let missing = folders_without_place(folders.iter().map(String::as_str));
        assert!(
            missing.is_empty(),
            "these folders of contract/descriptors/ have no place in FIELD_FOLDERS or NO_PLACE: {missing:?}"
        );
    }

    #[test]
    fn a_folder_that_the_table_does_not_know_is_found() {
        assert_eq!(
            folders_without_place(["terms/promises", "made/up", "concepts", "terms/new-kind"]),
            vec!["made/up", "terms/new-kind"]
        );
    }

    #[test]
    fn every_folder_of_the_table_is_a_folder_of_the_contract() {
        let root = repo_root().join("contract/descriptors");
        for (field, folders) in FIELD_FOLDERS {
            for folder in *folders {
                assert!(root.join(folder).is_dir(), "{field} takes {folder}, which is not a folder");
            }
        }
        for folder in NO_PLACE {
            assert!(root.join(folder).is_dir(), "NO_PLACE has {folder}, which is not a folder");
            assert!(fields_of(folder).is_empty(), "{folder} has no place, and a field takes it");
        }
    }

    #[test]
    fn every_field_of_the_table_is_a_field_of_the_proto() {
        let app = contract_app();
        let model = model(&app);
        for (field, _) in FIELD_FOLDERS {
            assert!(field_target(model, field).is_some(), "{field} is not a field of celaut.proto");
        }
        let mut names: Vec<&str> = FIELD_FOLDERS.iter().map(|(name, _)| *name).collect();
        names.sort();
        let count = names.len();
        names.dedup();
        assert_eq!(names.len(), count, "a field is twice in the table");
    }

    #[test]
    fn the_announcement_fields_and_the_table_say_the_same() {
        for (name, folders) in FIELDS {
            assert_eq!(folders_of(&format!("Peer.{name}")), folders, "Peer.{name}");
        }
    }

    // -- the tab -------------------------------------------------------------

    #[test]
    fn the_tab_is_drawn_at_every_width() {
        for (width, height) in WIDTHS {
            let mut app = contract_app();
            let shown = text(&draw(&mut app, width, height));
            assert!(shown.contains("Descriptors · "), "{width}: {shown}");
            assert!(shown.contains("architectures"), "{width}: {shown}");
            assert!(shown.contains("terms"), "{width}: {shown}");
            let tabs = if width < 80 { "DESC" } else { "DESCRIPTORS" };
            assert!(shown.contains(tabs), "{width}: {shown}");
            press(&mut app, KeyCode::Char('m'));
            let shown = text(&draw(&mut app, width, height));
            assert!(shown.contains("Messages"), "{width}: {shown}");
            assert!(shown.contains("Peer"), "{width}: {shown}");
            assert!(shown.contains("payment_con"), "{width}: {shown}");
        }
    }

    #[test]
    fn the_wide_layout_has_two_panes_and_the_narrow_one_pane() {
        let mut app = contract_app();
        let wide = text(&draw(&mut app, 104, 40));
        assert!(wide.contains("Descriptors") && wide.contains("architectures/") || wide.contains("CONTRACT"), "{wide}");
        assert!(!app.offer.tree_area.is_empty() && !app.offer.detail_area.is_empty());
        let mut app = contract_app();
        let _ = draw(&mut app, 60, 40);
        assert!(!app.offer.tree_area.is_empty());
        assert!(app.offer.detail_area.is_empty(), "the tree is alone at 60 columns");
        press(&mut app, KeyCode::Tab);
        let _ = draw(&mut app, 60, 40);
        assert!(app.offer.tree_area.is_empty());
        assert!(!app.offer.detail_area.is_empty());
    }

    #[test]
    fn a_folder_opens_with_the_arrows_and_shows_its_files() {
        let mut app = contract_app();
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("▸ architectures"), "{shown}");
        press(&mut app, KeyCode::Right);
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("▾ architectures"), "{shown}");
        assert!(shown.contains("linux-amd64"), "{shown}");
        press(&mut app, KeyCode::Left);
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("▸ architectures"), "{shown}");
    }

    #[test]
    fn the_detail_of_a_file_has_every_part_of_design_three() {
        let mut app = contract_app();
        let at = file_at(&app, "terms/promises/stop-notice.descriptor");
        let id = model(&app).descriptors.files[at].id.clone();
        for (width, height) in WIDTHS {
            select(&mut app, Target::File(at));
            app.offer.detail_scroll = 0;
            let shown = text(&draw(&mut app, width, height));
            for part in ["stop-notice", "PROSE", "FORMAL", "folder terms/promises", "BIBLIOGRAPHY", "[c] copy", "Peer.promises"] {
                assert!(shown.contains(part), "{width}: {part} is missing:\n{shown}");
            }
            assert!(shown.contains(&short_id(&id)), "{width}: {shown}");
            // The line class is the id of the class descriptor: a link to its file.
            assert!(shown.contains("class=→ classes/promise"), "{width}: {shown}");
        }
    }

    // -- the links -----------------------------------------------------------

    /// A file whose formal names another file.
    fn linking_file(app: &App) -> (usize, usize) {
        let c = &app.offer.contract;
        let model = model(app);
        (0..model.descriptors.files.len())
            .find_map(|at| {
                let target = *c.index.refs[at].first()?;
                (!model.descriptors.files[target].is_document()).then_some((at, target))
            })
            .expect("a file names another")
    }

    #[test]
    fn an_id_in_a_formal_is_a_link_with_the_folder_and_the_name() {
        let mut app = contract_app();
        let (at, target) = linking_file(&app);
        let target_rel = rel_name(&model(&app).descriptors.files[target].rel).to_string();
        let target_id = model(&app).descriptors.files[target].id.clone();
        for (width, height) in WIDTHS {
            select(&mut app, Target::File(at));
            let shown = text(&draw(&mut app, width, 70.max(height)));
            let wanted = if width < 100 { truncate(&format!("→ {target_rel}"), width as usize - 8) } else { format!("→ {target_rel}") };
            assert!(
                shown.contains(wanted.trim_end_matches('…')),
                "{width}: the link {wanted:?} is missing:\n{shown}"
            );
            assert!(!shown.contains(&target_id), "{width}: the raw id is shown:\n{shown}");
        }
    }

    #[test]
    fn a_link_in_the_builder_is_numbered_in_the_order_of_the_text() {
        let app = contract_app();
        let (at, target) = linking_file(&app);
        let mut c = ContractState::new(model(&app));
        c.sub = Sub::Descriptors;
        let mut b = Builder::new(80, 0);
        file_detail(&c, model(&app), at, &mut b);
        assert!(b.links.iter().any(|(t, _)| *t == Target::File(target)), "{:?}", b.links);
        let lines: Vec<usize> = b.links.iter().map(|(_, line)| *line).collect();
        assert!(lines.windows(2).all(|w| w[0] <= w[1]), "{lines:?}");
    }

    #[test]
    fn enter_follows_a_link_and_backspace_goes_back() {
        let mut app = contract_app();
        let (at, target) = linking_file(&app);
        select(&mut app, Target::File(at));
        let _ = draw(&mut app, 104, 60);
        // Step to the link that goes to `target`: it is one of the links of the text.
        let width = app.offer.detail_area.width as usize;
        let links = app.offer.with_model(|state, model| build_detail(&state.contract, model, width, 0, 0).links).unwrap();
        let wanted = links.iter().position(|(t, _)| *t == Target::File(target)).unwrap();
        let mut guard = 0;
        while app.offer.contract.link != wanted && guard < 400 {
            press(&mut app, KeyCode::Char('l'));
            guard += 1;
        }
        assert_eq!(app.offer.contract.link, wanted);
        press(&mut app, KeyCode::Enter);
        let model = model(&app);
        assert_eq!(current(&app.offer.contract, model), Some(Target::File(target)));
        press(&mut app, KeyCode::Backspace);
        let model = self::model(&app);
        assert_eq!(current(&app.offer.contract, model), Some(Target::File(at)));
        assert!(app.offer.history.is_empty());
    }

    #[test]
    fn a_followed_link_opens_the_folders_of_its_file() {
        let mut app = contract_app();
        let at = file_at(&app, "terms/promises/stop-notice.descriptor");
        assert!(!text(&draw(&mut app, 104, 40)).contains("stop-notice\n"));
        select(&mut app, Target::File(at));
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("▾ promises"), "{shown}");
        assert!(shown.contains("▾ terms"), "{shown}");
    }

    #[test]
    fn the_link_marked_is_the_one_that_enter_follows_and_it_scrolls_into_view() {
        let mut app = contract_app();
        let (at, _) = linking_file(&app);
        select(&mut app, Target::File(at));
        let _ = draw(&mut app, 80, 20);
        press(&mut app, KeyCode::Char('L'));
        let last = app.offer.contract.link;
        let width = app.offer.detail_area.width as usize;
        let count = app.offer.with_model(|s, m| build_detail(&s.contract, m, width, 0, 0).links.len()).unwrap();
        assert_eq!(last, count - 1, "L from the first link wraps to the last");
        let shown = text(&draw(&mut app, 80, 20));
        assert!(shown.contains("→ "), "{shown}");
        press(&mut app, KeyCode::Char('l'));
        assert_eq!(app.offer.contract.link, 0);
    }

    #[test]
    fn an_id_that_no_file_has_is_not_a_link() {
        let app = contract_app();
        let model = model(&app);
        let ghost = format!("{}:{}", "a".repeat(64), "b".repeat(64));
        let segs = formal_segments(model, &format!("notice={ghost} end"));
        assert!(segs.iter().all(|s| s.link.is_none()));
        let joined: String = segs.iter().map(|s| s.text.as_str()).collect();
        assert!(joined.contains("(no file)") && joined.contains("end"), "{joined}");
        assert!(!joined.contains(&ghost));
    }

    #[test]
    fn b_opens_the_closure_and_u_shows_who_names_the_file() {
        let mut app = contract_app();
        let (at, target) = linking_file(&app);
        select(&mut app, Target::File(at));
        let shown = text(&draw(&mut app, 104, 80));
        assert!(shown.contains("[b] open the closure"), "{shown}");
        press(&mut app, KeyCode::Char('b'));
        let shown = text(&draw(&mut app, 104, 80));
        assert!(shown.contains("CLOSURE ("), "{shown}");
        assert!(shown.contains("[b] hide the closure"), "{shown}");
        press(&mut app, KeyCode::Char('b'));
        assert!(!text(&draw(&mut app, 104, 80)).contains("CLOSURE ("));
        // `u` on the target lists the file that names it.
        select(&mut app, Target::File(target));
        let source = rel_name(&model(&app).descriptors.files[at].rel).to_string();
        let shown = text(&draw(&mut app, 104, 80));
        assert!(!shown.contains("USED BY ("), "{shown}");
        press(&mut app, KeyCode::Char('u'));
        let shown = text(&draw(&mut app, 104, 80));
        assert!(shown.contains("USED BY ("), "{shown}");
        assert!(shown.contains(&format!("→ {source}")), "{shown}");
    }

    #[test]
    fn the_closure_is_the_one_of_the_model() {
        let app = contract_app();
        let (at, _) = linking_file(&app);
        let model = model(&app);
        let expected = model.descriptors.bibliography(&[model.descriptors.files[at].formal.as_slice()], true, false).unwrap().len();
        let mut c = ContractState::new(model);
        c.show_closure = true;
        let mut b = Builder::new(80, usize::MAX);
        file_detail(&c, model, at, &mut b);
        let text: Vec<String> = b.lines.iter().map(|l| l.spans.iter().map(|s| s.content.as_ref()).collect()).collect();
        assert!(text.iter().any(|l| l.contains(&format!("CLOSURE ({expected} files)"))), "{text:?}");
    }

    #[test]
    fn i_shows_the_full_id() {
        let mut app = contract_app();
        let at = file_at(&app, "terms/promises/stop-notice.descriptor");
        let id = model(&app).descriptors.files[at].id.clone();
        select(&mut app, Target::File(at));
        let shown = text(&draw(&mut app, 160, 40));
        assert!(!shown.contains(&id), "{shown}");
        press(&mut app, KeyCode::Char('i'));
        let shown = text(&draw(&mut app, 160, 40));
        // The id is longer than the pane, so it wraps: the lines hold all of it.
        assert!(shown.contains(&id[..100]), "{shown}");
        assert!(shown.contains(&id[id.len() - 6..]), "{shown}");
        press(&mut app, KeyCode::Char('i'));
        assert!(!text(&draw(&mut app, 160, 40)).contains(&id[..100]));
    }

    #[test]
    fn c_copies_the_id_of_the_file() {
        let mut app = contract_app();
        let at = file_at(&app, "terms/promises/stop-notice.descriptor");
        press(&mut app, KeyCode::Char('c'));
        assert!(app.status.contains("Select a descriptor"), "a folder has no id: {}", app.status);
        select(&mut app, Target::File(at));
        press(&mut app, KeyCode::Char('c'));
        assert!(app.status.starts_with("Copied "), "{}", app.status);
    }

    // -- the messages --------------------------------------------------------

    fn field_of(app: &App, message: &str, name: &str) -> Target {
        let model = model(app);
        let at = message_of(model, message).unwrap().fields.iter().position(|f| f.name == name).unwrap();
        Target::Field(message.to_string(), at)
    }

    #[test]
    fn a_field_lists_the_descriptors_of_its_place_with_their_state() {
        let mut app = contract_app();
        press(&mut app, KeyCode::Char('m'));
        let target = field_of(&app, "Peer", "promises");
        for (width, height) in WIDTHS {
            select(&mut app, target.clone());
            let shown = text(&draw(&mut app, width, 70.max(height)));
            for part in [
                "Peer.promises",
                "CONTRACT TEXT",
                "DESCRIPTORS THAT THIS PLACE TAKES",
                "terms/promises",
                "stop-notice",
                "EXPOSED NOW",
            ] {
                assert!(shown.contains(part), "{width}: {part} is missing:\n{shown}");
            }
            assert!(shown.contains("● stop-notice"), "{width}: the file that the node uses is marked:\n{shown}");
            assert!(shown.contains("○ "), "{width}: a file that it does not use is marked:\n{shown}");
        }
    }

    #[test]
    fn a_field_with_no_folder_says_so() {
        let mut app = contract_app();
        press(&mut app, KeyCode::Char('m'));
        let target = field_of(&app, "Peer", "ts");
        select(&mut app, target);
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("has no folder for this field"), "{shown}");
        assert!(!shown.contains("EXPOSED NOW"), "{shown}");
    }

    #[test]
    fn enter_follows_a_type_and_a_descriptor_and_backspace_goes_back() {
        let mut app = contract_app();
        press(&mut app, KeyCode::Char('m'));
        let field = field_of(&app, "Peer", "conditions");
        select(&mut app, field.clone());
        let _ = draw(&mut app, 104, 60);
        // The first link of a field is its type.
        press(&mut app, KeyCode::Enter);
        assert_eq!(current(&app.offer.contract, model(&app)), Some(Target::Message("Policy".to_string())));
        let shown = text(&draw(&mut app, 104, 60));
        assert!(shown.contains("message ·"), "{shown}");
        press(&mut app, KeyCode::Backspace);
        assert_eq!(current(&app.offer.contract, model(&app)), Some(field.clone()));
        // The second link is the folder of the place: it opens the DESCRIPTORS view.
        press(&mut app, KeyCode::Char('l'));
        let _ = draw(&mut app, 104, 60);
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.contract.sub, Sub::Descriptors);
        let now = current(&app.offer.contract, model(&app));
        assert!(matches!(now, Some(Target::Folder(ref path)) if path == "terms/conditions"), "{now:?}");
        press(&mut app, KeyCode::Backspace);
        assert_eq!(app.offer.contract.sub, Sub::Messages);
        assert_eq!(current(&app.offer.contract, model(&app)), Some(field));
    }

    #[test]
    fn a_descriptor_of_a_field_opens_in_the_descriptors_view() {
        let mut app = contract_app();
        press(&mut app, KeyCode::Char('m'));
        let target = field_of(&app, "Peer", "promises");
        select(&mut app, target);
        let _ = draw(&mut app, 160, 60);
        let at = file_at(&app, "terms/promises/stop-notice.descriptor");
        let width = app.offer.detail_area.width as usize;
        let links = app.offer.with_model(|s, m| build_detail(&s.contract, m, width, 0, 0).links).unwrap();
        app.offer.contract.link = links.iter().position(|(t, _)| *t == Target::File(at)).unwrap();
        press(&mut app, KeyCode::Enter);
        assert_eq!(app.offer.contract.sub, Sub::Descriptors);
        assert_eq!(current(&app.offer.contract, model(&app)), Some(Target::File(at)));
        let shown = text(&draw(&mut app, 160, 40));
        assert!(shown.contains("FORMAL"), "{shown}");
    }

    #[test]
    fn a_message_lists_its_fields_with_their_types_as_links() {
        let mut app = contract_app();
        press(&mut app, KeyCode::Char('m'));
        select(&mut app, Target::Message("Peer".to_string()));
        let shown = text(&draw(&mut app, 104, 60));
        assert!(shown.contains("message · 9 fields"), "{shown}");
        assert!(shown.contains("repeated Policy"), "{shown}");
        let width = app.offer.detail_area.width as usize;
        let links = app.offer.with_model(|s, m| build_detail(&s.contract, m, width, 0, 0).links).unwrap();
        assert!(links.iter().any(|(t, _)| *t == Target::Message("Policy".to_string())));
        assert!(links.iter().any(|(t, _)| matches!(t, Target::Field(m, _) if m == "Peer")));
    }

    #[test]
    fn the_peer_starts_open_and_a_nested_message_is_under_its_parent() {
        let mut app = contract_app();
        press(&mut app, KeyCode::Char('m'));
        let shown = text(&draw(&mut app, 104, 60));
        assert!(shown.contains("▾ Peer"), "{shown}");
        assert!(shown.contains("promises"), "{shown}");
        select(&mut app, Target::Message("Service.Container.Init".to_string()));
        let shown = text(&draw(&mut app, 104, 60));
        assert!(shown.contains("▾ Service"), "{shown}");
        assert!(shown.contains("▾ Container"), "{shown}");
        assert!(shown.contains("▾ Init"), "{shown}");
    }

    // -- documents -----------------------------------------------------------

    /// A copy of the contract with one document, and a concept that names it.
    fn contract_with_document() -> (PathBuf, usize) {
        static DIR: std::sync::OnceLock<PathBuf> = std::sync::OnceLock::new();
        let dir = DIR
            .get_or_init(|| {
                let dir = std::env::temp_dir()
                    .join(format!("nodo-tui-offer-doc-{}", std::process::id()))
                    .join("contract");
                let _ = std::fs::remove_dir_all(dir.parent().unwrap());
                copy_tree(&repo_root().join("contract"), &dir);
                let mut body = String::new();
                for n in 1..=40 {
                    body.push_str(&format!("line {n}\tof the\u{1}document\n"));
                }
                let body = body.trim_end_matches('\n').to_string();
                let documents = dir.join("descriptors/documents");
                std::fs::create_dir_all(&documents).unwrap();
                std::fs::write(
                    documents.join("sample.descriptor"),
                    format!("tags: sample.txt\nA sample document for the tests.\n=== formal\n{body}\n"),
                )
                .unwrap();
                let id = formal_id(body.as_bytes());
                std::fs::write(
                    dir.join("descriptors/concepts/names-the-sample.descriptor"),
                    format!("tags: names-the-sample\nA concept that names the sample document.\n=== formal\nclass=concept\nname=names-the-sample\nsource={id}\n"),
                )
                .unwrap();
                dir
            })
            .clone();
        let descriptors = Descriptors::load(&dir.join("descriptors"));
        let at = descriptors.by_rel("documents/sample.descriptor").expect("the sample document is a file");
        (dir, at)
    }

    fn app_with_document() -> (App, usize) {
        let (dir, at) = contract_with_document();
        let model = ContractModel::load(Some(&dir), Ok(json_with_entries()));
        let mut app = App::default();
        app.tabs.select_page(Page::Offer);
        app.offer.set_loaded(Loaded { looked: Ok(dir), model });
        press(&mut app, KeyCode::Char('3'));
        (app, at)
    }

    #[test]
    fn a_document_shows_its_size_its_first_lines_and_who_names_it() {
        let (mut app, at) = app_with_document();
        let bytes = model(&app).descriptors.files[at].formal.len();
        for (width, height) in WIDTHS {
            select(&mut app, Target::File(at));
            let shown = text(&draw(&mut app, width, 70));
            for part in ["DOCUMENT", &format!("{bytes} bytes"), "names no descriptor", "exact bytes of the document", " 1  line 1", " 8  line 8", "USED BY (1)", "→ concepts/names-the-sample", "[Enter] page the text"] {
                assert!(shown.contains(part), "{width}: {part} is missing:\n{shown}");
            }
            assert!(!shown.contains(" 9  line 9"), "{width}: only the first lines:\n{shown}");
            assert!(!shown.contains("class=concept"), "{width}: a document is not key=value:\n{shown}");
            assert!(!shown.contains('\u{1}'), "{width}: a control character is shown");
        }
    }

    #[test]
    fn enter_pages_the_text_of_a_document_and_backspace_leaves() {
        let (mut app, at) = app_with_document();
        app.offer.with_model(|state, model| state.goto(model, Target::File(at), false));
        app.offer.focus = Focus::Tree;
        press(&mut app, KeyCode::Enter);
        assert!(app.offer.contract.paging);
        assert_eq!(app.offer.focus, Focus::Detail);
        let shown = text(&draw(&mut app, 104, 20));
        assert!(shown.contains(" 1  line 1"), "{shown}");
        assert!(shown.contains("sample · ") || shown.contains("documents/sample"), "{shown}");
        assert!(!shown.contains("FORMAL"), "the pager shows only the text: {shown}");
        press(&mut app, KeyCode::PageDown);
        let shown = text(&draw(&mut app, 104, 20));
        assert!(!shown.contains(" 1  line 1"), "the page moved: {shown}");
        press(&mut app, KeyCode::End);
        let shown = text(&draw(&mut app, 104, 20));
        assert!(shown.contains("40  line 40"), "{shown}");
        press(&mut app, KeyCode::Home);
        let shown = text(&draw(&mut app, 104, 20));
        assert!(shown.contains(" 1  line 1"), "{shown}");
        press(&mut app, KeyCode::Backspace);
        assert!(!app.offer.contract.paging);
        assert_eq!(app.offer.focus, Focus::Tree);
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("USED BY (1)"), "{shown}");
    }

    #[test]
    fn the_pager_is_drawn_at_every_width() {
        let (mut app, at) = app_with_document();
        app.offer.with_model(|state, model| state.goto(model, Target::File(at), false));
        app.offer.focus = Focus::Tree;
        press(&mut app, KeyCode::Enter);
        for (width, height) in WIDTHS {
            let shown = text(&draw(&mut app, width, height));
            assert!(shown.contains(" 1  line 1"), "{width}: {shown}");
        }
    }

    // -- keys and mouse ------------------------------------------------------

    #[test]
    fn d_and_m_pick_the_view_and_the_mouse_does_too() {
        let mut app = contract_app();
        assert_eq!(app.offer.contract.sub, Sub::Descriptors);
        press(&mut app, KeyCode::Char('m'));
        assert_eq!(app.offer.contract.sub, Sub::Messages);
        press(&mut app, KeyCode::Char('d'));
        assert_eq!(app.offer.contract.sub, Sub::Descriptors);
        let _ = draw(&mut app, 104, 40);
        let (_, area) = app.offer.contract.sub_areas.iter().find(|(s, _)| *s == Sub::Messages).copied().unwrap();
        click(&mut app, MouseEventKind::Down(MouseButton::Left), area.x + 1, area.y);
        assert_eq!(app.offer.contract.sub, Sub::Messages);
    }

    #[test]
    fn the_mouse_picks_a_row_opens_a_folder_and_scrolls_the_detail() {
        let mut app = contract_app();
        let _ = draw(&mut app, 104, 40);
        let tree = app.offer.tree_area;
        click(&mut app, MouseEventKind::Down(MouseButton::Left), tree.x + 3, tree.y + 1);
        assert_eq!(app.offer.contract.desc.selected, 1);
        let shown = text(&draw(&mut app, 104, 40));
        assert!(shown.contains("▾ "), "the click opened the folder: {shown}");
        let detail = app.offer.detail_area;
        click(&mut app, MouseEventKind::Down(MouseButton::Left), detail.x + 2, detail.y + 1);
        assert_eq!(app.offer.focus, Focus::Detail);
    }

    #[test]
    fn the_wheel_moves_the_tree_under_the_pointer() {
        let mut app = contract_app();
        let _ = draw(&mut app, 104, 40);
        let tree = app.offer.tree_area;
        click(&mut app, MouseEventKind::ScrollDown, tree.x + 2, tree.y + 2);
        assert_eq!(app.offer.contract.desc.selected, 1);
        click(&mut app, MouseEventKind::ScrollUp, tree.x + 2, tree.y + 2);
        assert_eq!(app.offer.contract.desc.selected, 0);
    }

    #[test]
    fn the_wheel_over_the_tree_ignores_the_focus() {
        let mut app = contract_app();
        let _ = draw(&mut app, 104, 40);
        app.offer.focus = Focus::Detail;
        app.offer.detail_scroll = 2;
        let tree = app.offer.tree_area;
        click(&mut app, MouseEventKind::ScrollDown, tree.x + 2, tree.y + 2);
        assert_eq!(app.offer.contract.desc.selected, 1);
        // A new selection shows its detail from the top. The wheel did not scroll the detail.
        assert_eq!(app.offer.detail_scroll, 0);
    }

    #[test]
    fn a_short_terminal_does_not_panic_on_any_view() {
        let (mut app, at) = app_with_document();
        for (width, height) in [(40u16, 11u16), (60, 12), (80, 14), (104, 12)] {
            select(&mut app, Target::File(at));
            let _ = draw(&mut app, width, height);
            press(&mut app, KeyCode::Char('m'));
            let target = field_of(&app, "Peer", "promises");
        select(&mut app, target);
            let _ = draw(&mut app, width, height);
            press(&mut app, KeyCode::Char('d'));
        }
    }

    #[test]
    fn the_tab_reads_no_file_and_changes_none() {
        let before = std::fs::metadata(contract().join("descriptors/INDEX.md")).unwrap().modified().unwrap();
        let mut app = contract_app();
        let _ = draw(&mut app, 104, 40);
        press(&mut app, KeyCode::Char('m'));
        let _ = draw(&mut app, 104, 40);
        let after = std::fs::metadata(contract().join("descriptors/INDEX.md")).unwrap().modified().unwrap();
        assert_eq!(before, after);
    }

    #[test]
    fn the_state_of_a_file_follows_the_json() {
        let app = contract_app();
        let used = file_at(&app, "terms/promises/stop-notice.descriptor");
        let unused = file_at(&app, "terms/promises/device-wipe.descriptor");
        assert_eq!(app.offer.contract.state_of(used), State::Used);
        assert_eq!(app.offer.contract.state_of(unused), State::NotUsed);
    }

    #[test]
    fn count_lines_counts_like_a_reader() {
        assert_eq!(count_lines(b""), 0);
        assert_eq!(count_lines(b"a"), 1);
        assert_eq!(count_lines(b"a\n"), 1);
        assert_eq!(count_lines(b"a\nb"), 2);
        assert_eq!(count_lines(b"a\n\nb\n"), 3);
    }

    #[test]
    fn a_long_word_never_makes_a_line_wider_than_the_pane() {
        for width in [6usize, 20, 40] {
            let mut b = Builder::new(width, 0);
            let ghost = "x".repeat(70);
            b.flow(vec![seg(format!("name={ghost} and more words here"), plain_style())], 2);
            b.flow(vec![seg("key=", plain_style()), link_seg("→ a/very/long/folder/and/a/very/long/name", Target::Folder("a".into()))], 2);
            for line in &b.lines {
                let w: usize = line.spans.iter().map(|s| s.content.width()).sum();
                assert!(w <= width.max(4), "{w} > {width}: {line:?}");
            }
        }
    }
}
