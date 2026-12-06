//! The data of the message view (issue #701), with no screen.
//!
//! `nodo inspect <service> --message --json` writes one JSON document (schema 1, see
//! `src/commands/service_message.py`). Python is the authority: it makes the message, the
//! state of each descriptor, the bibliography and the verdict. This file only reads that
//! JSON and puts it in a tree. It repeats none of the rules of Python.
//!
//! The tree is generic. The fields of each message come from `celaut.proto` (name,
//! number, comment, as `contract_model.rs` decodes them) and the values come from the
//! JSON. A field that the proto gets later appears with no change in this file. A key
//! that the JSON has and the proto does not have appears too, marked as unknown.
//!
//! A `bytes` field of the JSON is `{size_bytes, sha256}`. The tree shows it as a blob
//! and never as content.

use crate::contract_model::{ProtoDoc, ProtoField, ProtoMessage};
use serde_json::{Map, Value};
use std::collections::HashMap;

/// The schema of the JSON that this reader knows.
pub const SCHEMA: i64 = 1;

/// The message at the top of the tree.
pub const ROOT_MESSAGE: &str = "celaut.Service";

const DESCRIPTOR: &str = "celaut.Descriptor";
const POLICY: &str = "celaut.Policy";

/// A level of the tree that is open when the operator did nothing: the root and its
/// fields.
const OPEN_DEPTH: usize = 2;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Format {
    Current,
    Old,
}

/// What the JSON says about a descriptor for this node.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum NodeState {
    /// The code of this node uses it.
    Used,
    /// A file of the contract has it, and no code uses it.
    Unused,
    /// No file of the contract has it.
    Unknown,
    /// A state that this reader does not know. It is not shown as used.
    Other(String),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NodeInfo {
    pub state: NodeState,
    pub code: Option<String>,
    pub file: Option<String>,
    pub reason: Option<String>,
}

/// One `Descriptor` or `Policy` of the message.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Place {
    pub path: String,
    pub kind: String,
    pub id: String,
    /// The index of its entry in `Service.bibliography`.
    pub in_bibliography: Option<usize>,
    /// The state for this node. `None` if the JSON does not give one.
    pub node: Option<NodeInfo>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BibEntry {
    pub index: usize,
    pub id: String,
    pub size_bytes: u64,
    pub named_by: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Missing {
    pub id: String,
    pub named_by: Vec<String>,
    pub file: Option<String>,
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Bibliography {
    pub size_bytes: u64,
    pub entries: Vec<BibEntry>,
    pub missing: Vec<Missing>,
    /// `None` if the JSON does not say.
    pub self_contained: Option<bool>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Check {
    pub check: String,
    pub path: String,
    /// `None` if the node could not judge.
    pub ok: Option<bool>,
    pub message: String,
    pub code: Option<String>,
    pub descriptor_id: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Reason {
    pub path: String,
    pub descriptor_id: Option<String>,
    pub message: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Verdict {
    pub runs: bool,
    pub reasons: Vec<Reason>,
    pub checks: Vec<Check>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OldFormat {
    pub reason: String,
    pub paths: Vec<String>,
}

/// The document of `nodo inspect <service> --message --json`.
#[derive(Debug, Clone, PartialEq)]
pub struct ServiceMessage {
    pub service_id: String,
    pub format: Format,
    pub message: Value,
    pub places: Vec<Place>,
    pub bibliography: Bibliography,
    /// `None` if the command did not compute it (an old format).
    pub verdict: Option<Verdict>,
    pub errors: Vec<String>,
    pub old_format: Option<OldFormat>,
}

// ---------------------------------------------------------------------------
// Reading the JSON
// ---------------------------------------------------------------------------

fn text(value: &Value, key: &str) -> Option<String> {
    value.get(key).and_then(Value::as_str).map(str::to_string)
}

fn texts(value: &Value, key: &str) -> Vec<String> {
    value
        .get(key)
        .and_then(Value::as_array)
        .map(|list| list.iter().filter_map(|item| item.as_str().map(str::to_string)).collect())
        .unwrap_or_default()
}

fn list<'a>(value: &'a Value, key: &str) -> &'a [Value] {
    value.get(key).and_then(Value::as_array).map(Vec::as_slice).unwrap_or(&[])
}

fn parse_node(value: &Value) -> NodeInfo {
    let state = match value.get("state").and_then(Value::as_str) {
        Some("used") => NodeState::Used,
        Some("unused") => NodeState::Unused,
        Some("unknown") => NodeState::Unknown,
        Some(other) => NodeState::Other(other.to_string()),
        None => NodeState::Other("no state".to_string()),
    };
    NodeInfo { state, code: text(value, "code"), file: text(value, "file"), reason: text(value, "reason") }
}

fn parse_place(value: &Value) -> Option<Place> {
    Some(Place {
        path: text(value, "path")?,
        kind: text(value, "kind").unwrap_or_default(),
        id: text(value, "id").unwrap_or_default(),
        in_bibliography: value.get("in_bibliography").and_then(Value::as_u64).map(|n| n as usize),
        node: value.get("node").filter(|node| node.is_object()).map(parse_node),
    })
}

fn parse_bibliography(value: &Value) -> Bibliography {
    let entries = list(value, "entries")
        .iter()
        .enumerate()
        .map(|(at, entry)| BibEntry {
            index: entry.get("index").and_then(Value::as_u64).map_or(at, |n| n as usize),
            id: text(entry, "id").unwrap_or_default(),
            size_bytes: entry.get("size_bytes").and_then(Value::as_u64).unwrap_or(0),
            named_by: texts(entry, "named_by"),
        })
        .collect();
    let missing: Vec<Missing> = list(value, "missing")
        .iter()
        .map(|entry| Missing {
            id: text(entry, "id").unwrap_or_default(),
            named_by: texts(entry, "named_by"),
            file: text(entry, "file"),
        })
        .collect();
    Bibliography {
        size_bytes: value.get("size_bytes").and_then(Value::as_u64).unwrap_or(0),
        entries,
        self_contained: value.get("self_contained").and_then(Value::as_bool),
        missing,
    }
}

fn parse_verdict(value: &Value) -> Option<Verdict> {
    if !value.is_object() {
        return None;
    }
    Some(Verdict {
        // A verdict that does not say `runs: true` is not a yes.
        runs: value.get("runs").and_then(Value::as_bool) == Some(true),
        reasons: list(value, "reasons")
            .iter()
            .map(|reason| Reason {
                path: text(reason, "path").unwrap_or_default(),
                descriptor_id: text(reason, "descriptor_id"),
                message: text(reason, "message").unwrap_or_default(),
            })
            .collect(),
        checks: list(value, "checks")
            .iter()
            .map(|check| Check {
                check: text(check, "check").unwrap_or_default(),
                path: text(check, "path").unwrap_or_default(),
                ok: check.get("ok").and_then(Value::as_bool),
                message: text(check, "message").unwrap_or_default(),
                code: text(check, "code"),
                descriptor_id: text(check, "descriptor_id"),
            })
            .collect(),
    })
}

/// The JSON object in the output of the command: the whole text, or else its last line
/// that starts with `{`.
fn json_object(output: &str) -> Result<Value, String> {
    let whole = serde_json::from_str::<Value>(output.trim());
    let value = match whole {
        Ok(value) => value,
        Err(error) => {
            let line = output.lines().rev().find(|line| line.trim_start().starts_with('{'));
            match line.map(serde_json::from_str::<Value>) {
                Some(Ok(value)) => value,
                _ => return Err(format!("the output is not JSON: {error}")),
            }
        }
    };
    if value.is_object() {
        Ok(value)
    } else {
        Err("the output is a JSON value but not an object".to_string())
    }
}

/// Reads the output of `nodo inspect <service> --message --json`. An unknown key and a
/// missing optional key are not errors. A document that is not schema 1, or that has no
/// message, is.
pub fn parse(output: &str) -> Result<ServiceMessage, String> {
    let value = json_object(output)?;
    if let Some(error) = value.get("error").and_then(Value::as_str) {
        return Err(error.to_string());
    }
    match value.get("schema").and_then(Value::as_i64) {
        Some(SCHEMA) => {}
        Some(other) => {
            return Err(format!("this JSON is schema {other}, and this console reads schema {SCHEMA}"));
        }
        None => {
            return Err(
                "this JSON has no schema: it is not the output of nodo inspect --message --json".to_string()
            );
        }
    }
    let message = match value.get("message") {
        Some(message) if message.is_object() => message.clone(),
        _ => return Err("this JSON has no message".to_string()),
    };
    Ok(ServiceMessage {
        service_id: text(&value, "service_id").unwrap_or_default(),
        format: if text(&value, "format").as_deref() == Some("old") { Format::Old } else { Format::Current },
        message,
        places: list(&value, "descriptors").iter().filter_map(parse_place).collect(),
        bibliography: value.get("bibliography").map(parse_bibliography).unwrap_or_default(),
        verdict: value.get("verdict").and_then(parse_verdict),
        errors: texts(&value, "errors"),
        old_format: value.get("old_format").filter(|old| old.is_object()).map(|old| OldFormat {
            reason: text(old, "reason").unwrap_or_default(),
            paths: texts(old, "paths"),
        }),
    })
}

impl ServiceMessage {
    /// The descriptor or policy that the JSON lists at `path`.
    pub fn place(&self, path: &str) -> Option<&Place> {
        self.places.iter().find(|place| place.path == path)
    }

    /// The architecture tags of the service, for the header.
    pub fn architecture(&self) -> Option<String> {
        let tags = self.message.pointer("/container/architecture/tags")?.as_array()?;
        tags.first().and_then(Value::as_str).map(str::to_string)
    }

    /// The entry `index` of `Service.bibliography`, if the message has it.
    pub fn bibliography_entry(&self, index: usize) -> Option<&Value> {
        self.message.get("bibliography")?.as_array()?.get(index)
    }
}

// ---------------------------------------------------------------------------
// The tree
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// A message that is set.
    Message,
    Descriptor,
    Policy,
    List,
    Map,
    /// `{size_bytes, sha256}`: never shown as content.
    Bytes,
    Scalar,
    /// A field of the proto that the message does not set.
    Unset,
}

impl Kind {
    pub fn has_children(self) -> bool {
        matches!(self, Kind::Message | Kind::Descriptor | Kind::Policy | Kind::List | Kind::Map)
    }
}

/// One row of the tree.
#[derive(Debug, Clone)]
pub struct Row<'a> {
    /// `api.slot[0].policies[1]`. The root has the empty path. A path is the path that
    /// the JSON of `descriptors` uses.
    pub path: String,
    pub parent: String,
    pub depth: usize,
    /// The name of the field, or `[1]` for an entry of a list, or `['key']` for a map.
    pub label: String,
    /// The first tag of a descriptor or a policy, to tell an entry from another.
    pub hint: Option<String>,
    pub kind: Kind,
    /// The type as the proto writes it, or what the JSON shows if the proto does not
    /// know the field.
    pub type_name: String,
    pub field: Option<&'a ProtoField>,
    /// The proto message of the value, if the proto has it.
    pub message: Option<&'a ProtoMessage>,
    /// False if the proto has no field with this name.
    pub known: bool,
    pub value: Option<&'a Value>,
    /// `Some` for a row with children: is it open.
    pub open: Option<bool>,
    /// The number of entries of a list or a map, or of fields of a message.
    pub count: Option<usize>,
    pub place: Option<&'a Place>,
}

/// The type of a value as the proto declares it.
#[derive(Debug, Clone)]
enum Ty {
    Message(String),
    Map(Box<Ty>),
    Scalar(String),
}

impl Ty {
    fn of(type_name: &str, proto: &ProtoDoc) -> Ty {
        if let Some(inner) = type_name.strip_prefix("map<").and_then(|rest| rest.strip_suffix('>')) {
            let value = inner.split_once(", ").map_or(inner, |(_, value)| value);
            return Ty::Map(Box::new(Ty::of(value, proto)));
        }
        if proto.message(type_name).is_some() {
            Ty::Message(type_name.to_string())
        } else {
            Ty::Scalar(type_name.to_string())
        }
    }

    fn name(&self) -> String {
        match self {
            Ty::Message(name) | Ty::Scalar(name) => bare(name).to_string(),
            Ty::Map(value) => format!("map<{}>", value.name()),
        }
    }
}

/// `celaut.Policy` as `Policy`.
pub fn bare(full_name: &str) -> &str {
    full_name.strip_prefix("celaut.").unwrap_or(full_name)
}

/// True for the JSON of a `bytes` field: its size and the hash of its content.
pub fn is_blob(value: &Value) -> bool {
    match value {
        Value::Object(map) => {
            map.len() == 2
                && map.get("size_bytes").map_or(false, Value::is_number)
                && map.get("sha256").map_or(false, Value::is_string)
        }
        _ => false,
    }
}

/// The size of a blob, in bytes.
pub fn blob_size(value: &Value) -> u64 {
    value.get("size_bytes").and_then(Value::as_u64).unwrap_or(0)
}

fn join(parent: &str, name: &str) -> String {
    if parent.is_empty() {
        name.to_string()
    } else if name.starts_with('[') {
        format!("{parent}{name}")
    } else {
        format!("{parent}.{name}")
    }
}

/// A scalar of the JSON as one line of text.
pub fn scalar_text(value: &Value) -> String {
    let raw = match value {
        Value::String(text) => text.clone(),
        other => serde_json::to_string(other).unwrap_or_default(),
    };
    raw.chars().map(|c| if c.is_control() { ' ' } else { c }).collect()
}

fn first_tag(value: &Value, policy: bool) -> Option<String> {
    let descriptor = if policy { value.get("descriptor")? } else { value };
    descriptor.get("tags")?.as_array()?.first()?.as_str().map(str::to_string)
}

struct Builder<'a> {
    proto: &'a ProtoDoc,
    places: HashMap<&'a str, &'a Place>,
    open: &'a HashMap<String, bool>,
    expand_all: bool,
    rows: Vec<Row<'a>>,
}

impl<'a> Builder<'a> {
    fn is_open(&self, path: &str, depth: usize) -> bool {
        self.expand_all || self.open.get(path).copied().unwrap_or(depth < OPEN_DEPTH)
    }

    fn push(&mut self, row: Row<'a>) -> usize {
        self.rows.push(row);
        self.rows.len() - 1
    }

    #[allow(clippy::too_many_arguments)]
    fn blank(
        &self,
        label: String,
        path: String,
        parent: &str,
        depth: usize,
        kind: Kind,
        field: Option<&'a ProtoField>,
        value: Option<&'a Value>,
        type_name: String,
    ) -> Row<'a> {
        // Python gives the descriptor of a Policy the path of the Policy.
        let place = self.places.get(path.as_str()).copied().or_else(|| {
            let own = kind == Kind::Descriptor && path.strip_suffix(".descriptor") == Some(parent);
            own.then(|| self.places.get(parent).copied()).flatten().filter(|place| place.kind == "Policy")
        });
        Row {
            place,
            path,
            parent: parent.to_string(),
            depth,
            label,
            hint: None,
            kind,
            type_name,
            field,
            message: None,
            known: true,
            value,
            open: None,
            count: None,
        }
    }

    /// The fields of a message: first the fields of the proto, in its order, then the keys
    /// of the JSON that the proto does not have.
    fn message_fields(&mut self, name: Option<&str>, object: &'a Map<String, Value>, path: &str, depth: usize) {
        let message = name.and_then(|name| self.proto.message(name));
        if let Some(message) = message {
            for field in &message.fields {
                self.field(field, path, depth, object.get(&field.name));
            }
        }
        for (key, value) in object {
            let known = message.map_or(false, |m| m.fields.iter().any(|f| &f.name == key));
            if !known {
                self.value(key.clone(), join(path, key), path, depth, Some(value), &Ty::Scalar(String::new()), None, false);
            }
        }
    }

    fn field(&mut self, field: &'a ProtoField, parent: &str, depth: usize, value: Option<&'a Value>) {
        let ty = Ty::of(&field.type_name, self.proto);
        let path = join(parent, &field.name);
        match (&ty, value) {
            (Ty::Map(inner), Some(Value::Object(map))) => {
                let mut row = self.blank(field.name.clone(), path.clone(), parent, depth, Kind::Map, Some(field), value, ty.name());
                let open = self.is_open(&path, depth);
                row.open = Some(open);
                row.count = Some(map.len());
                self.push(row);
                if open {
                    for (key, item) in map {
                        let label = format!("['{key}']");
                        self.value(label.clone(), join(&path, &label), &path, depth + 1, Some(item), inner, Some(field), true);
                    }
                }
            }
            (Ty::Map(_), None) => {
                let mut row = self.blank(field.name.clone(), path, parent, depth, Kind::Unset, Some(field), None, ty.name());
                row.count = Some(0);
                self.push(row);
            }
            (_, Some(Value::Array(items))) if field.repeated => {
                let mut row = self.blank(field.name.clone(), path.clone(), parent, depth, Kind::List, Some(field), value, ty.name());
                let open = self.is_open(&path, depth);
                row.open = Some(open);
                row.count = Some(items.len());
                self.push(row);
                if open {
                    for (at, item) in items.iter().enumerate() {
                        let label = format!("[{at}]");
                        self.value(label.clone(), join(&path, &label), &path, depth + 1, Some(item), &ty, Some(field), true);
                    }
                }
            }
            (_, None) if field.repeated => {
                let mut row = self.blank(field.name.clone(), path, parent, depth, Kind::Unset, Some(field), None, ty.name());
                row.count = Some(0);
                self.push(row);
            }
            _ => self.value(field.name.clone(), path, parent, depth, value, &ty, Some(field), true),
        }
    }

    /// One value, with its children if it has some. `ty` is what the proto says. The JSON
    /// decides what is shown: a value that does not fit the type is shown as it is.
    #[allow(clippy::too_many_arguments)]
    fn value(
        &mut self,
        label: String,
        path: String,
        parent: &str,
        depth: usize,
        value: Option<&'a Value>,
        ty: &Ty,
        field: Option<&'a ProtoField>,
        known: bool,
    ) {
        let Some(json) = value else {
            let row = self.blank(label, path, parent, depth, Kind::Unset, field, None, ty.name());
            self.push(row);
            return;
        };
        let open = self.is_open(&path, depth);
        match (ty, json) {
            (Ty::Message(name), Value::Object(object)) => {
                let kind = match name.as_str() {
                    DESCRIPTOR => Kind::Descriptor,
                    POLICY => Kind::Policy,
                    _ => Kind::Message,
                };
                let mut row = self.blank(label, path.clone(), parent, depth, kind, field, value, ty.name());
                row.message = self.proto.message(name);
                row.known = known;
                row.open = Some(open);
                row.count = Some(object.len());
                if kind != Kind::Message {
                    row.hint = first_tag(json, kind == Kind::Policy);
                }
                self.push(row);
                if open {
                    self.message_fields(Some(name), object, &path, depth + 1);
                }
            }
            (_, json) if is_blob(json) => {
                let mut row = self.blank(label, path, parent, depth, Kind::Bytes, field, value, "bytes".to_string());
                row.known = known;
                self.push(row);
            }
            (_, Value::Object(object)) => {
                // The proto does not say what this is: show the keys of the JSON.
                let type_name = if ty.name().is_empty() { "object".to_string() } else { ty.name() };
                let mut row = self.blank(label, path.clone(), parent, depth, Kind::Message, field, value, type_name);
                row.known = known;
                row.open = Some(open);
                row.count = Some(object.len());
                self.push(row);
                if open {
                    self.message_fields(None, object, &path, depth + 1);
                }
            }
            (_, Value::Array(items)) => {
                let mut row = self.blank(label, path.clone(), parent, depth, Kind::List, field, value, "list".to_string());
                row.known = known;
                row.open = Some(open);
                row.count = Some(items.len());
                self.push(row);
                if open {
                    for (at, item) in items.iter().enumerate() {
                        let label = format!("[{at}]");
                        self.value(label.clone(), join(&path, &label), &path, depth + 1, Some(item), &Ty::Scalar(String::new()), field, known);
                    }
                }
            }
            (_, scalar) => {
                let type_name = match ty.name() {
                    name if name.is_empty() => match scalar {
                        Value::String(_) => "string",
                        Value::Number(_) => "number",
                        Value::Bool(_) => "bool",
                        _ => "value",
                    }
                    .to_string(),
                    name => name,
                };
                let mut row = self.blank(label, path, parent, depth, Kind::Scalar, field, value, type_name);
                row.known = known;
                self.push(row);
            }
        }
    }
}

/// The rows of the tree. A closed node has no children in the list. `open` holds the
/// nodes that the operator opened or closed against the default. With `expand_all` every
/// node is open: the search uses it to look at the whole message.
pub fn rows<'a>(
    message: &'a ServiceMessage,
    proto: &'a ProtoDoc,
    open: &'a HashMap<String, bool>,
    expand_all: bool,
) -> Vec<Row<'a>> {
    let places = message.places.iter().map(|place| (place.path.as_str(), place)).collect();
    let mut builder = Builder { proto, places, open, expand_all, rows: Vec::new() };
    let Some(object) = message.message.as_object() else { return Vec::new() };
    let mut root = builder.blank(
        bare(ROOT_MESSAGE).to_string(),
        String::new(),
        "",
        0,
        Kind::Message,
        None,
        Some(&message.message),
        bare(ROOT_MESSAGE).to_string(),
    );
    root.message = proto.message(ROOT_MESSAGE);
    root.open = Some(builder.is_open("", 0));
    root.count = Some(object.len());
    let open_root = root.open == Some(true);
    builder.push(root);
    if open_root {
        builder.message_fields(Some(ROOT_MESSAGE), object, "", 1);
    }
    builder.rows
}

/// The paths of the rows that match `query`: in the path, the name or the comment of the
/// field, or in the comment of its message. The search is not case sensitive. `all` is
/// the tree with every node open.
pub fn search(all: &[Row], query: &str) -> Vec<String> {
    let needle = query.trim().to_lowercase();
    if needle.is_empty() {
        return Vec::new();
    }
    all.iter()
        .filter(|row| {
            let in_text = |text: &str| text.to_lowercase().contains(&needle);
            in_text(&row.path)
                || in_text(&row.label)
                || row.hint.as_deref().map_or(false, in_text)
                || row.field.map_or(false, |field| in_text(&field.name) || in_text(&field.comment))
                || row.message.map_or(false, |message| in_text(&message.comment))
        })
        .map(|row| row.path.clone())
        .collect()
}

/// The paths above `path`, nearest first, up to and including the root.
pub fn ancestors(all: &[Row], path: &str) -> Vec<String> {
    let parents: HashMap<&str, &str> = all.iter().map(|row| (row.path.as_str(), row.parent.as_str())).collect();
    let mut out = Vec::new();
    let mut at = path;
    while let Some(parent) = parents.get(at) {
        if at.is_empty() {
            break;
        }
        out.push(parent.to_string());
        at = parent;
    }
    out
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use serde_json::json;

    pub(crate) const RUNS: &str = include_str!("fixtures/message_runs.json");
    pub(crate) const REFUSED: &str = include_str!("fixtures/message_refused.json");
    pub(crate) const MISSING: &str = include_str!("fixtures/message_missing.json");
    pub(crate) const OLD: &str = include_str!("fixtures/message_old.json");

    fn proto() -> ProtoDoc {
        ProtoDoc::embedded().unwrap()
    }

    fn paths(rows: &[Row]) -> Vec<String> {
        rows.iter().map(|row| row.path.clone()).collect()
    }

    #[test]
    fn the_four_samples_parse() {
        for sample in [RUNS, REFUSED, MISSING, OLD] {
            let message = parse(sample).unwrap();
            assert_eq!(message.message["api"]["slot"][0]["port"], 8332);
        }
        let runs = parse(RUNS).unwrap();
        assert_eq!(runs.format, Format::Current);
        assert!(runs.verdict.as_ref().unwrap().runs);
        let refused = parse(REFUSED).unwrap();
        assert!(!refused.verdict.as_ref().unwrap().runs);
        assert!(refused.verdict.unwrap().reasons.len() >= 2);
        let missing = parse(MISSING).unwrap();
        assert_eq!(missing.bibliography.self_contained, Some(false));
        assert!(!missing.bibliography.missing.is_empty());
        let old = parse(OLD).unwrap();
        assert_eq!(old.format, Format::Old);
        assert!(old.verdict.is_none());
        assert_eq!(old.old_format.unwrap().paths, vec!["api.slot[0].policies[0]".to_string()]);
    }

    #[test]
    fn a_json_that_is_not_schema_1_is_reported() {
        let error = parse(r#"{"schema": 2, "message": {}}"#).unwrap_err();
        assert!(error.contains("schema 2"), "{error}");
        let error = parse(r#"{"message": {}}"#).unwrap_err();
        assert!(error.contains("no schema"), "{error}");
        let error = parse(r#"{"schema": 1}"#).unwrap_err();
        assert!(error.contains("no message"), "{error}");
        let error = parse("not json at all").unwrap_err();
        assert!(error.contains("not JSON"), "{error}");
        let error = parse(r#"[1, 2]"#).unwrap_err();
        assert!(error.contains("not an object"), "{error}");
        let error = parse(r#"{"error": "Service 'x' is not on the local registry."}"#).unwrap_err();
        assert!(error.contains("not on the local registry"), "{error}");
    }

    #[test]
    fn unknown_fields_and_missing_optional_fields_are_tolerated() {
        let text = r#"{"schema": 1, "message": {"api": {}}, "a_new_key": [1],
            "descriptors": [{"path": "x", "node": {"state": "surprising"}}]}"#;
        let message = parse(text).unwrap();
        assert_eq!(message.format, Format::Current);
        assert!(message.verdict.is_none());
        assert!(message.bibliography.entries.is_empty());
        assert_eq!(message.bibliography.self_contained, None, "the JSON does not say");
        assert_eq!(message.places[0].node.as_ref().unwrap().state, NodeState::Other("surprising".to_string()));
    }

    #[test]
    fn the_output_can_have_lines_before_the_json() {
        let text = format!("a warning line\n{}\n", json!({"schema": 1, "message": {}}));
        assert!(parse(&text).is_ok());
    }

    #[test]
    fn a_verdict_that_does_not_say_runs_is_not_a_yes() {
        let message = parse(r#"{"schema": 1, "message": {}, "verdict": {"reasons": []}}"#).unwrap();
        assert!(!message.verdict.unwrap().runs);
    }

    #[test]
    fn the_tree_follows_the_fields_of_the_proto_in_order() {
        let proto = proto();
        let message = parse(RUNS).unwrap();
        let open = HashMap::new();
        let rows = rows(&message, &proto, &open, false);
        assert_eq!(rows[0].label, "Service");
        let service = proto.message(ROOT_MESSAGE).unwrap();
        let top: Vec<&str> = rows.iter().filter(|r| r.depth == 1).map(|r| r.label.as_str()).collect();
        let wanted: Vec<&str> = service.fields.iter().map(|f| f.name.as_str()).collect();
        assert_eq!(top, wanted, "each field of Service, in the order of the proto");
        let container = rows.iter().find(|r| r.path == "container").unwrap();
        assert_eq!(container.kind, Kind::Message);
        assert_eq!(container.open, Some(true));
        assert!(container.field.unwrap().number > 0);
        // The fields of Container are open by default and their children are closed.
        assert!(rows.iter().any(|r| r.path == "container.architecture"));
        assert!(!rows.iter().any(|r| r.path.starts_with("container.architecture.")));
    }

    #[test]
    fn a_descriptor_and_a_policy_have_their_kind_their_place_and_their_tag() {
        let proto = proto();
        let message = parse(RUNS).unwrap();
        let open = HashMap::from([("api.slot".to_string(), true), ("api.slot[0]".to_string(), true),
            ("api.slot[0].policies".to_string(), true)]);
        let rows = rows(&message, &proto, &open, false);
        let policy = rows.iter().find(|r| r.path == "api.slot[0].policies[0]").unwrap();
        assert_eq!(policy.kind, Kind::Policy);
        assert_eq!(policy.hint.as_deref(), Some("wake"));
        assert_eq!(policy.place.unwrap().kind, "Policy");
        let architecture = rows.iter().find(|r| r.path == "container.architecture").unwrap();
        assert_eq!(architecture.kind, Kind::Descriptor);
        assert_eq!(architecture.hint.as_deref(), Some("linux-amd64"));
    }

    #[test]
    fn a_bytes_field_is_a_blob_and_never_content() {
        let proto = proto();
        let message = parse(RUNS).unwrap();
        let open = HashMap::new();
        let rows = rows(&message, &proto, &open, true);
        let filesystem = rows.iter().find(|r| r.path == "container.filesystem").unwrap();
        assert_eq!(filesystem.kind, Kind::Bytes);
        assert_eq!(blob_size(filesystem.value.unwrap()), 22800);
        assert!(!rows.iter().any(|r| r.path.starts_with("container.filesystem.")));
    }

    #[test]
    fn a_field_added_to_the_proto_appears_with_no_change_in_the_code() {
        let mut proto = proto();
        let container = proto.messages.iter_mut().find(|m| m.full_name == "celaut.Service.Container").unwrap();
        container.fields.push(ProtoField {
            name: "a_future_field".to_string(),
            number: 4242,
            type_name: "string".to_string(),
            repeated: false,
            oneof: None,
            comment: "Added to the proto after this console was built.".to_string(),
        });
        let mut message = parse(RUNS).unwrap();
        message.message["container"]["a_future_field"] = json!("hello");
        let open = HashMap::new();
        let rows = rows(&message, &proto, &open, false);
        let row = rows.iter().find(|r| r.path == "container.a_future_field").expect("the new field is a node");
        assert!(row.known);
        assert_eq!(row.field.unwrap().number, 4242);
        assert!(row.field.unwrap().comment.contains("Added to the proto"));
        assert_eq!(scalar_text(row.value.unwrap()), "hello");
        // A field of the proto that the message does not set is a node too.
        message.message["container"].as_object_mut().unwrap().remove("a_future_field");
        let rows = super::rows(&message, &proto, &open, false);
        let row = rows.iter().find(|r| r.path == "container.a_future_field").unwrap();
        assert_eq!(row.kind, Kind::Unset);
    }

    #[test]
    fn a_key_that_the_proto_does_not_have_appears_as_unknown() {
        let proto = proto();
        let mut message = parse(RUNS).unwrap();
        message.message["container"]["not_in_the_proto"] = json!({"inner": 7, "list": [1, 2]});
        let open = HashMap::new();
        let all = rows(&message, &proto, &open, true);
        let row = all.iter().find(|r| r.path == "container.not_in_the_proto").unwrap();
        assert!(!row.known);
        assert_eq!(row.kind, Kind::Message);
        assert!(all.iter().any(|r| r.path == "container.not_in_the_proto.inner" && !r.known));
        assert!(all.iter().any(|r| r.path == "container.not_in_the_proto.list[1]"));
    }

    #[test]
    fn without_the_proto_every_key_is_unknown_and_none_is_lost() {
        let message = parse(RUNS).unwrap();
        let proto = ProtoDoc::default();
        let open = HashMap::new();
        let all = rows(&message, &proto, &open, true);
        assert!(all.iter().any(|r| r.path == "api.slot[0].port" && !r.known));
        assert!(all.iter().any(|r| r.path == "container.architecture.formal"));
    }

    #[test]
    fn a_closed_node_has_no_children_and_the_search_sees_through_it() {
        let proto = proto();
        let message = parse(RUNS).unwrap();
        let open = HashMap::new();
        let shown = rows(&message, &proto, &open, false);
        let all = rows(&message, &proto, &open, true);
        assert!(all.len() > shown.len());
        let hits = search(&all, "policies[0]");
        assert!(hits.contains(&"api.slot[0].policies[0]".to_string()), "{hits:?}");
        assert!(!paths(&shown).contains(&"api.slot[0].policies[0]".to_string()));
        let above = ancestors(&all, "api.slot[0].policies[0]");
        assert_eq!(above, vec!["api.slot[0].policies", "api.slot[0]", "api.slot", "api", ""]);
    }

    #[test]
    fn the_search_reads_names_and_comments() {
        let proto = proto();
        let message = parse(RUNS).unwrap();
        let open = HashMap::new();
        let all = rows(&message, &proto, &open, true);
        assert!(search(&all, "").is_empty());
        assert!(search(&all, "PORT").contains(&"api.slot[0].port".to_string()));
        // A word of a comment of the contract.
        let word = "settings of the slot";
        assert!(search(&all, word).contains(&"api.slot[0].policies".to_string()));
        assert!(search(&all, "zzzqqq no such text").is_empty());
    }
}
