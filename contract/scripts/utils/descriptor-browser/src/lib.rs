//! Reads the descriptor files of the celaut contract. It needs no node.
//!
//! This is a copy of the data model of the TUI (`src/commands/tui/src/contract_model.rs`),
//! without the part that needs the node (`nodo offer --json`).
//!
//! * `contract/descriptors/**/*.descriptor`: the tags, the prose and the formal of each
//!   descriptor, the id of a descriptor, its references and the bibliography.
//! * `contract/celaut.proto`: the messages and the fields, with their comments. The
//!   build writes a `FileDescriptorSet` with source info (`build.rs`). The library
//!   embeds it.
//!
//! Only [`Descriptors::load`] and the functions that find the folder read files.

mod document;

pub use document::DocumentFormal;

use blake2::digest::consts::U32;
use blake2::{Blake2b, Digest};
use prost::Message;
use sha2::Sha256;
use std::collections::{HashMap, HashSet};
use std::fmt::Write as _;
use std::path::{Path, PathBuf};

// ---------------------------------------------------------------------------
// Finding the folder
// ---------------------------------------------------------------------------

/// Points the library at a `contract/` folder explicitly.
pub const CONTRACT_DIR_ENV: &str = "NODO_CONTRACT_DIR";

/// The file that tells a `contract/` folder from a folder with the same name.
const CONTRACT_MARK: &str = "descriptors/INDEX.md";

/// Where `contract/` is, or every place that was looked in.
///
/// In order: `explicit` (taken at its word); then upward from `executable`, then upward
/// from `working_dir`. The upward walks only accept a folder that holds
/// `descriptors/INDEX.md`.
pub fn locate_contract_dir(
    explicit: Option<PathBuf>,
    executable: Option<PathBuf>,
    working_dir: Option<PathBuf>,
) -> Result<PathBuf, Vec<PathBuf>> {
    let mut looked = Vec::new();
    if let Some(dir) = explicit {
        if dir.is_dir() {
            return Ok(dir);
        }
        looked.push(dir);
    }
    let mut candidates = Vec::new();
    for start in [executable, working_dir].into_iter().flatten() {
        candidates.extend(start.ancestors().map(|ancestor| ancestor.join("contract")));
    }
    for candidate in candidates {
        if looked.contains(&candidate) {
            continue;
        }
        if candidate.join(CONTRACT_MARK).is_file() {
            return Ok(candidate);
        }
        looked.push(candidate);
    }
    Err(looked)
}

/// [`locate_contract_dir`] with this process's own environment (`NODO_CONTRACT_DIR`).
pub fn discover_contract_dir() -> Result<PathBuf, Vec<PathBuf>> {
    locate_contract_dir(
        std::env::var_os(CONTRACT_DIR_ENV)
            .filter(|value| !value.is_empty())
            .map(PathBuf::from),
        std::env::current_exe().ok(),
        std::env::current_dir().ok(),
    )
}

// ---------------------------------------------------------------------------
// Descriptor files
// ---------------------------------------------------------------------------

const SUFFIX: &str = ".descriptor";
const TAGS_PREFIX: &[u8] = b"tags:";
const MARKER: &[u8] = b"\n=== formal\n";
const DOCUMENTS: &str = "documents";
const FOLDER_RULES: &str = "REASON.md";

/// The bytes of a file do not follow the format of a descriptor file.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DescriptorFileError(pub String);

impl std::fmt::Display for DescriptorFileError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

/// One descriptor file: what `descriptor_file.parse` returns.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ParsedDescriptor {
    pub tags: Vec<String>,
    pub prose: String,
    pub formal: Vec<u8>,
}

fn find_bytes(haystack: &[u8], needle: &[u8]) -> Option<usize> {
    haystack
        .windows(needle.len())
        .position(|window| window == needle)
}

/// The tags, the prose and the formal of the bytes of a descriptor file.
///
/// The formal is the bytes after the first line `=== formal`, up to the end of the
/// file, without the last newline. Only these bytes are the identity of the descriptor.
pub fn parse_descriptor(data: &[u8]) -> Result<ParsedDescriptor, DescriptorFileError> {
    let fail = |text: &str| Err(DescriptorFileError(text.to_string()));
    if !data.ends_with(b"\n") {
        return fail("the file must end with a newline");
    }
    if !data.starts_with(TAGS_PREFIX) {
        return fail("the first line must start with 'tags:'");
    }
    let Some(at) = find_bytes(data, MARKER) else {
        return fail("the file has no line '=== formal'");
    };
    // The marker can end at the last byte of the file: the formal is then empty.
    let formal = data[at + MARKER.len()..].strip_suffix(b"\n").unwrap_or(&[]);
    let (tags, prose) = parse_head(&data[..at], formal.is_empty())?;
    Ok(ParsedDescriptor {
        tags,
        prose,
        formal: formal.to_vec(),
    })
}

/// The tags and the prose of the bytes before the line `=== formal`.
fn parse_head(
    head: &[u8],
    empty_formal: bool,
) -> Result<(Vec<String>, String), DescriptorFileError> {
    let fail = |text: &str| Err(DescriptorFileError(text.to_string()));
    if head.contains(&b'\r') {
        return fail("the tags or the prose have a carriage return: use LF only");
    }
    if empty_formal {
        return fail("the formal is empty");
    }
    let text = match std::str::from_utf8(head) {
        Ok(text) => text,
        Err(e) => {
            return Err(DescriptorFileError(format!(
                "the tags and the prose are not UTF-8: {e}"
            )))
        }
    };
    let (first, prose) = text.split_once('\n').unwrap_or((text, ""));
    let tags = first[TAGS_PREFIX.len()..]
        .split(',')
        .map(str::trim)
        .filter(|tag| !tag.is_empty())
        .map(str::to_string)
        .collect();
    Ok((tags, prose.trim_matches('\n').to_string()))
}

/// The tags, the prose and the scan of the file of a document. The same checks as
/// [`parse_descriptor`], with the same messages.
fn read_document(
    path: &Path,
) -> Result<(Vec<String>, String, document::Scanned), DescriptorFileError> {
    use document::ScanError;
    let scanned = document::scan(path).map_err(|error| {
        DescriptorFileError(match error {
            ScanError::Read(e) => format!("cannot read the file: {e}"),
            ScanError::NoNewline => "the file must end with a newline".to_string(),
            ScanError::NoTags => "the first line must start with 'tags:'".to_string(),
            ScanError::NoMarker => "the file has no line '=== formal'".to_string(),
        })
    })?;
    let (tags, prose) = parse_head(&scanned.head, scanned.formal.len == 0)?;
    Ok((tags, prose, scanned))
}

/// The formal of a file. The text of a descriptor is in memory. Of a document, memory holds
/// the start and the end.
#[derive(Debug, Clone)]
pub enum Formal {
    Text(Vec<u8>),
    Document(DocumentFormal),
}

impl Formal {
    /// The number of bytes.
    pub fn len(&self) -> usize {
        match self {
            Formal::Text(bytes) => bytes.len(),
            Formal::Document(document) => document.len,
        }
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// The text of a formal of `key=value` lines. A document has none.
    pub fn text(&self) -> &[u8] {
        match self {
            Formal::Text(bytes) => bytes,
            Formal::Document(_) => &[],
        }
    }

    /// The first bytes that are in memory: all of a text, the start of a document.
    pub fn start(&self) -> &[u8] {
        match self {
            Formal::Text(bytes) => bytes,
            Formal::Document(document) => &document.head,
        }
    }

    /// The last bytes that are in memory: all of a text, the end of a document.
    pub fn end(&self) -> &[u8] {
        match self {
            Formal::Text(bytes) => bytes,
            Formal::Document(document) => &document.tail,
        }
    }

    /// The bytes that name other files: the text, or the id at the end of a document.
    fn naming(&self) -> &[u8] {
        match self {
            Formal::Text(bytes) => bytes,
            Formal::Document(document) => document_trailer(&document.tail).unwrap_or(&[]),
        }
    }
}

fn hex(bytes: &[u8]) -> String {
    let mut out = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        let _ = write!(out, "{byte:02x}");
    }
    out
}

fn blake2b_256(data: &[u8]) -> String {
    hex(&Blake2b::<U32>::digest(data))
}

fn sha256(data: &[u8]) -> String {
    hex(&Sha256::digest(data))
}

/// The type of the hash of an id: the digest of the empty input (REASON 6.3).
pub fn hash_type() -> String {
    blake2b_256(b"")
}

/// The id of a formal, `<type>:<digest>`, with blake2b-256: the algorithm that nodo uses.
pub fn formal_id(formal: &[u8]) -> String {
    format!("{}:{}", hash_type(), blake2b_256(formal))
}

/// The algorithms that the page can check, as `(type, function)`. The type is the digest
/// of the empty input. It is the same list as `ALGORITHMS` of `descriptor_file.py`.
type Algorithm = (String, fn(&[u8]) -> String);

fn algorithms() -> [Algorithm; 2] {
    [(blake2b_256(b""), blake2b_256), (sha256(b""), sha256)]
}

/// The ids in a formal of `key=value` lines, in the order of their first occurrence.
/// It is `references` of `descriptor_file.py`: `<64 hex>:<64 hex>` between two word
/// boundaries.
pub fn references(formal: &[u8]) -> Vec<String> {
    let is_word = |byte: u8| byte.is_ascii_alphanumeric() || byte == b'_';
    let is_hex = |byte: u8| matches!(byte, b'0'..=b'9' | b'a'..=b'f');
    let mut out: Vec<String> = Vec::new();
    let mut start = 0;
    // An id is 129 bytes. A candidate starts at a word boundary and ends at one.
    while start + 129 <= formal.len() {
        let id = &formal[start..start + 129];
        let starts_ok = start == 0 || !is_word(formal[start - 1]);
        let end_ok = start + 129 == formal.len() || !is_word(formal[start + 129]);
        let shape_ok = id[..64].iter().all(|b| is_hex(*b))
            && id[64] == b':'
            && id[65..].iter().all(|b| is_hex(*b));
        if starts_ok && end_ok && shape_ok {
            let text = String::from_utf8_lossy(id).into_owned();
            if !out.contains(&text) {
                out.push(text);
            }
            start += 129;
        } else {
            start += 1;
        }
    }
    out
}

/// One part of an authoring formal, as the wire holds it (`Descriptor.Part` in `celaut.proto`):
/// bytes of text, or an id that the wire replaces by a reference.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum AuthoringPart {
    Text(Vec<u8>),
    /// An id `<type>:<digest>`: the wire holds a reference in its place.
    Id(String),
}

/// The parts of the formal of a file that is not a document. Each id is an `Id` part. The
/// text around it stays text. The result is in normal form: no empty text, and no two
/// texts in a row. It is `to_parts` of `src/utils/formal_parts.py`.
pub fn formal_parts(formal: &[u8]) -> Vec<AuthoringPart> {
    let is_word = |byte: u8| byte.is_ascii_alphanumeric() || byte == b'_';
    let is_hex = |byte: u8| matches!(byte, b'0'..=b'9' | b'a'..=b'f');
    let mut parts: Vec<AuthoringPart> = Vec::new();
    let (mut start, mut last) = (0, 0);
    while start + 129 <= formal.len() {
        let id = &formal[start..start + 129];
        let starts_ok = start == 0 || !is_word(formal[start - 1]);
        let end_ok = start + 129 == formal.len() || !is_word(formal[start + 129]);
        let shape_ok = id[..64].iter().all(|b| is_hex(*b))
            && id[64] == b':'
            && id[65..].iter().all(|b| is_hex(*b));
        if starts_ok && end_ok && shape_ok {
            if last < start {
                parts.push(AuthoringPart::Text(formal[last..start].to_vec()));
            }
            parts.push(AuthoringPart::Id(String::from_utf8_lossy(id).into_owned()));
            start += 129;
            last = start;
        } else {
            start += 1;
        }
    }
    if last < formal.len() {
        parts.push(AuthoringPart::Text(formal[last..].to_vec()));
    }
    parts
}

/// The authoring text that the parts make: the bytes of each text, and each id as text.
/// It is the inverse of `formal_parts`.
pub fn authoring_text(parts: &[AuthoringPart]) -> Vec<u8> {
    let mut out = Vec::new();
    for part in parts {
        match part {
            AuthoringPart::Text(bytes) => out.extend_from_slice(bytes),
            AuthoringPart::Id(id) => out.extend_from_slice(id.as_bytes()),
        }
    }
    out
}

/// True if the file at `rel` is a document: its formal is the bytes of the document and
/// it names no descriptor.
pub fn is_document(rel: &str) -> bool {
    rel.split('/').next() == Some(DOCUMENTS)
}

/// One file of `contract/descriptors/`.
#[derive(Debug, Clone)]
pub struct DescriptorFile {
    /// The path from `contract/descriptors/`, with `/`: `terms/promises/x.descriptor`.
    pub rel: String,
    pub tags: Vec<String>,
    pub prose: String,
    pub formal: Formal,
    /// The digest of the formal with each algorithm of `algorithms`, in that order.
    digests: [String; 2],
    /// The id with blake2b-256 (`formal_id`).
    pub id: String,
    /// The class that `REASON.md` of the folder of the file gives, if it gives one.
    pub class: Option<String>,
}

impl DescriptorFile {
    pub fn is_document(&self) -> bool {
        is_document(&self.rel)
    }

    /// The path from `contract/descriptors/` without the suffix: `policies/api_slot/wake`.
    pub fn rel_name(&self) -> &str {
        self.rel.strip_suffix(SUFFIX).unwrap_or(&self.rel)
    }

    /// The name of the file without the suffix.
    pub fn name(&self) -> &str {
        let base = self.rel.rsplit('/').next().unwrap_or(&self.rel);
        base.strip_suffix(SUFFIX).unwrap_or(base)
    }
}

/// One entry of a bibliography: the first id that names the file, and the file.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BibliographyEntry {
    pub id: String,
    /// The index in [`Descriptors::files`].
    pub file: usize,
}

/// All the files of `contract/descriptors/`, sorted by path.
#[derive(Debug, Clone, Default)]
pub struct Descriptors {
    pub files: Vec<DescriptorFile>,
    /// The files that do not follow the format, with the reason.
    pub errors: Vec<(String, String)>,
    /// For each type of algorithm: the digest of a formal and the first file that has it.
    digests: HashMap<String, HashMap<String, usize>>,
}

fn walk(dir: &Path, out: &mut Vec<PathBuf>, depth: usize) {
    // `os.walk` of the Python side does not follow a link to a folder: no loop is possible.
    // The limit is only a second guard.
    if depth > 12 {
        return;
    }
    let Ok(entries) = std::fs::read_dir(dir) else {
        return;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        let Ok(kind) = entry.file_type() else {
            continue;
        };
        if kind.is_dir() {
            walk(&path, out, depth + 1);
        } else if path
            .file_name()
            .and_then(|n| n.to_str())
            .is_some_and(|n| n.ends_with(SUFFIX))
        {
            out.push(path);
        }
    }
}

pub fn folder_class(dir: &Path) -> Option<String> {
    let text = std::fs::read_to_string(dir.join(FOLDER_RULES)).ok()?;
    text.lines().find_map(|line| {
        let rest = line.strip_prefix("Class: `")?;
        let name = rest.strip_suffix("`.").or_else(|| rest.strip_suffix('`'))?;
        let valid = !name.is_empty() && name.bytes().all(|b| b.is_ascii_lowercase() || b == b'-');
        valid.then(|| name.to_string())
    })
}

impl Descriptors {
    /// Reads every `*.descriptor` under `root` (`contract/descriptors`).
    pub fn load(root: &Path) -> Descriptors {
        let mut paths = Vec::new();
        walk(root, &mut paths, 0);
        let mut entries: Vec<(String, PathBuf)> = paths
            .into_iter()
            .filter_map(|path| {
                let rel = path.strip_prefix(root).ok()?;
                let rel = rel
                    .components()
                    .map(|c| c.as_os_str().to_string_lossy().into_owned())
                    .collect::<Vec<_>>()
                    .join("/");
                Some((rel, path))
            })
            .collect();
        entries.sort();
        let mut classes: HashMap<PathBuf, Option<String>> = HashMap::new();
        let mut out = Descriptors::default();
        for (rel, path) in entries {
            let read = if is_document(&rel) {
                read_document(&path).map(|(tags, prose, scanned)| {
                    let digests = [scanned.blake2b, scanned.sha256];
                    (tags, prose, Formal::Document(scanned.formal), digests)
                })
            } else {
                std::fs::read(&path)
                    .map_err(|e| DescriptorFileError(format!("cannot read the file: {e}")))
                    .and_then(|data| parse_descriptor(&data))
                    .map(|parsed| {
                        let digests = algorithms().map(|(_, function)| function(&parsed.formal));
                        (
                            parsed.tags,
                            parsed.prose,
                            Formal::Text(parsed.formal),
                            digests,
                        )
                    })
            };
            match read {
                Ok((tags, prose, formal, digests)) => {
                    let folder = path.parent().map(Path::to_path_buf).unwrap_or_default();
                    let class = if folder == root {
                        None
                    } else {
                        classes
                            .entry(folder.clone())
                            .or_insert_with(|| folder_class(&folder))
                            .clone()
                    };
                    out.files.push(DescriptorFile {
                        id: format!("{}:{}", hash_type(), digests[0]),
                        rel,
                        tags,
                        prose,
                        formal,
                        digests,
                        class,
                    });
                }
                Err(e) => out.errors.push((rel, e.0)),
            }
        }
        out.index();
        out
    }

    /// Builds the table of digests. A file is hashed one time for each algorithm.
    fn index(&mut self) {
        self.digests.clear();
        for (algorithm, (typ, _)) in algorithms().into_iter().enumerate() {
            let table = self.digests.entry(typ).or_default();
            for (at, file) in self.files.iter().enumerate() {
                table.entry(file.digests[algorithm].clone()).or_insert(at);
            }
        }
    }

    /// The index of the file whose formal has the id `id`, or `None`. The id is
    /// `<type>:<digest>`. A type that is not a known algorithm has no file.
    pub fn find(&self, id: &str) -> Option<usize> {
        let (typ, digest) = id.split_once(':')?;
        self.digests.get(typ)?.get(digest).copied()
    }

    /// The file with the path `rel`.
    pub fn by_rel(&self, rel: &str) -> Option<usize> {
        self.files.iter().position(|file| file.rel == rel)
    }

    /// The full bibliography that nodo writes for a message whose descriptors have
    /// `formals` (REASON 2.9). It is `bibliography` of `descriptor_file.py`.
    ///
    /// It is the closure: each file whose id is in one of `formals`, or in the formal of
    /// a file of the closure. The formal of a document names the stone only (the id at its end).
    /// The result has one entry for each file, with the first id that names it. A reference
    /// must name an entry, so the result always holds the documents.
    ///
    /// The order is a post-order of the graph: a file comes after each file that it names.
    /// It visits the formals in the order of their bytes, and the ids of a formal in the
    /// order of their first use.
    ///
    /// With `strict`, an id that no file has is an error (the id). Without it, the id is
    /// left out.
    pub fn bibliography(
        &self,
        formals: &[&[u8]],
        strict: bool,
    ) -> Result<Vec<BibliographyEntry>, String> {
        // The ids that a file names, in the order of their first use.
        let ids_of = |at: usize| references(self.files[at].formal.naming());
        let mut sorted: Vec<&[u8]> = formals.to_vec();
        sorted.sort();
        sorted.dedup();
        let mut named: HashMap<usize, String> = HashMap::new();
        let mut roots: Vec<usize> = Vec::new();
        for formal in sorted {
            for id in references(formal) {
                match self.find(&id) {
                    Some(at) => {
                        named.entry(at).or_insert(id);
                        roots.push(at);
                    }
                    None if strict => return Err(id),
                    None => {}
                }
            }
        }
        // The children of a file: the distinct files that its ids name.
        let children = |at: usize| -> Result<Vec<usize>, String> {
            let mut out: Vec<usize> = Vec::new();
            for id in ids_of(at) {
                match self.find(&id) {
                    Some(child) => {
                        if !out.contains(&child) {
                            out.push(child);
                        }
                    }
                    None if strict => return Err(id),
                    None => {}
                }
            }
            Ok(out)
        };
        let mut order: Vec<usize> = Vec::new();
        let mut visited: HashSet<usize> = HashSet::new();
        for root in roots {
            if !visited.insert(root) {
                continue;
            }
            let mut path: Vec<(usize, std::vec::IntoIter<usize>)> =
                vec![(root, children(root)?.into_iter())];
            while let Some((node, iter)) = path.last_mut() {
                let node = *node;
                let mut next = None;
                for child in iter.by_ref() {
                    if visited.insert(child) {
                        next = Some(child);
                        break;
                    }
                }
                match next {
                    Some(child) => path.push((child, children(child)?.into_iter())),
                    None => {
                        order.push(node);
                        path.pop();
                    }
                }
            }
        }
        // `named` needs the first id for each file: walk the formals of the closure too.
        for &at in &order {
            for id in ids_of(at) {
                if let Some(child) = self.find(&id) {
                    named.entry(child).or_insert(id);
                }
            }
        }
        Ok(order
            .into_iter()
            .map(|at| BibliographyEntry {
                id: named.remove(&at).unwrap_or_default(),
                file: at,
            })
            .collect())
    }
}

/// The id at the end of a document: the reference to its stone, with no line of its own
/// (rule 3.13). It is read by its fixed length.
fn document_trailer(formal: &[u8]) -> Option<&[u8]> {
    let body = formal.strip_suffix(b"\n").unwrap_or(formal);
    let id = &body[body.len().checked_sub(129)?..];
    is_id(id).then_some(id)
}

/// Whether `bytes` is an id: 64 hexadecimal characters, `:`, 64 hexadecimal characters.
fn is_id(bytes: &[u8]) -> bool {
    bytes.len() == 129
        && bytes.iter().enumerate().all(|(i, b)| {
            if i == 64 {
                *b == b':'
            } else {
                b.is_ascii_digit() || (b'a'..=b'f').contains(b)
            }
        })
}

// ---------------------------------------------------------------------------
// The messages of celaut.proto
// ---------------------------------------------------------------------------

/// The `FileDescriptorSet` of `celaut.proto` with its source info (see `build.rs`).
static CELAUT_DOC: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/celaut_doc.binpb"));

/// A field of a message, with its comment.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProtoField {
    pub name: String,
    pub number: i32,
    /// The type as the proto writes it: `string`, `celaut.Descriptor`, `map<string, bytes>`.
    pub type_name: String,
    pub repeated: bool,
    /// The name of the `oneof` that holds the field, if any.
    pub oneof: Option<String>,
    pub comment: String,
}

/// A message, with its comment and its fields.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProtoMessage {
    /// With the package: `celaut.Peer`, `celaut.Signed.Body`.
    pub full_name: String,
    pub comment: String,
    pub fields: Vec<ProtoField>,
    /// The full names of the messages that this message holds.
    pub nested: Vec<String>,
}

/// A value of an enum.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProtoEnumValue {
    pub name: String,
    pub number: i32,
    pub comment: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProtoEnum {
    pub full_name: String,
    pub comment: String,
    pub values: Vec<ProtoEnumValue>,
}

/// The messages and the enums of `celaut.proto`, in the order of the file.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ProtoDoc {
    pub messages: Vec<ProtoMessage>,
    pub enums: Vec<ProtoEnum>,
}

impl ProtoDoc {
    pub fn message(&self, full_name: &str) -> Option<&ProtoMessage> {
        self.messages.iter().find(|m| m.full_name == full_name)
    }

    /// The messages that no other message holds, in the order of the file.
    pub fn top_level(&self) -> impl Iterator<Item = &ProtoMessage> {
        let nested: HashSet<&str> = self
            .messages
            .iter()
            .flat_map(|m| m.nested.iter().map(String::as_str))
            .collect();
        self.messages
            .iter()
            .filter(move |m| !nested.contains(m.full_name.as_str()))
    }

    /// The messages and the fields of the proto that this library was built with.
    pub fn embedded() -> Result<ProtoDoc, String> {
        ProtoDoc::decode_set(CELAUT_DOC)
    }

    /// The messages and the fields of the bytes of a `FileDescriptorSet` with source info.
    pub fn decode_set(bytes: &[u8]) -> Result<ProtoDoc, String> {
        use prost_types::FileDescriptorSet;
        let set = FileDescriptorSet::decode(bytes).map_err(|e| format!("celaut_doc.binpb: {e}"))?;
        let mut doc = ProtoDoc::default();
        // Only the file that holds the contract: `buffer.proto` is a dependency.
        for file in set
            .file
            .iter()
            .filter(|f| f.name().ends_with("celaut.proto"))
        {
            let comments = comments_of(file);
            let package = file.package().to_string();
            for (at, message) in file.message_type.iter().enumerate() {
                collect_message(&mut doc, message, &package, vec![4, at as i32], &comments);
            }
            for (at, en) in file.enum_type.iter().enumerate() {
                collect_enum(&mut doc, en, &package, vec![5, at as i32], &comments);
            }
        }
        Ok(doc)
    }
}

/// The comment of each place of a file, by its path in the `FileDescriptorProto`.
fn comments_of(file: &prost_types::FileDescriptorProto) -> HashMap<Vec<i32>, String> {
    let mut out = HashMap::new();
    let Some(info) = &file.source_code_info else {
        return out;
    };
    for location in &info.location {
        let leading = location.leading_comments();
        let text = if leading.trim().is_empty() {
            location.trailing_comments()
        } else {
            leading
        };
        if !text.trim().is_empty() {
            out.insert(location.path.clone(), clean_comment(text));
        }
    }
    out
}

/// A comment as the proto compiler gives it has one space before each line. Remove it.
fn clean_comment(text: &str) -> String {
    text.lines()
        .map(|line| line.strip_prefix(' ').unwrap_or(line).trim_end())
        .collect::<Vec<_>>()
        .join("\n")
        .trim_matches('\n')
        .to_string()
}

fn join_name(prefix: &str, name: &str) -> String {
    if prefix.is_empty() {
        name.to_string()
    } else {
        format!("{prefix}.{name}")
    }
}

fn type_of(
    field: &prost_types::FieldDescriptorProto,
    maps: &HashMap<String, (String, String)>,
) -> String {
    use prost_types::field_descriptor_proto::Type;
    if field.r#type() == Type::Message {
        let name = field.type_name().trim_start_matches('.');
        if let Some((key, value)) = maps.get(name) {
            return format!("map<{key}, {value}>");
        }
        return name.to_string();
    }
    if field.r#type() == Type::Enum {
        return field.type_name().trim_start_matches('.').to_string();
    }
    // `TYPE_STRING` is `string`.
    field
        .r#type()
        .as_str_name()
        .trim_start_matches("TYPE_")
        .to_lowercase()
}

fn collect_message(
    doc: &mut ProtoDoc,
    message: &prost_types::DescriptorProto,
    prefix: &str,
    path: Vec<i32>,
    comments: &HashMap<Vec<i32>, String>,
) {
    use prost_types::field_descriptor_proto::Label;
    let full_name = join_name(prefix, message.name());
    // A map field is a repeated field of a hidden message: show it as `map<K, V>`.
    let mut maps: HashMap<String, (String, String)> = HashMap::new();
    let no_maps = HashMap::new();
    for nested in &message.nested_type {
        if nested.options.as_ref().is_some_and(|o| o.map_entry()) {
            let key = nested
                .field
                .iter()
                .find(|f| f.number() == 1)
                .map(|f| type_of(f, &no_maps));
            let value = nested
                .field
                .iter()
                .find(|f| f.number() == 2)
                .map(|f| type_of(f, &no_maps));
            if let (Some(key), Some(value)) = (key, value) {
                maps.insert(join_name(&full_name, nested.name()), (key, value));
            }
        }
    }
    let mut fields = Vec::new();
    for (at, field) in message.field.iter().enumerate() {
        let mut field_path = path.clone();
        field_path.extend([2, at as i32]);
        let is_map = maps.contains_key(field.type_name().trim_start_matches('.'));
        let oneof = if field.proto3_optional() {
            None
        } else {
            field
                .oneof_index
                .and_then(|i| message.oneof_decl.get(i as usize))
                .map(|o| o.name().to_string())
        };
        fields.push(ProtoField {
            name: field.name().to_string(),
            number: field.number(),
            type_name: type_of(field, &maps),
            repeated: field.label() == Label::Repeated && !is_map,
            oneof,
            comment: comments.get(&field_path).cloned().unwrap_or_default(),
        });
    }
    let mut nested_names = Vec::new();
    let index = doc.messages.len();
    doc.messages.push(ProtoMessage {
        full_name: full_name.clone(),
        comment: comments.get(&path).cloned().unwrap_or_default(),
        fields,
        nested: Vec::new(),
    });
    for (at, nested) in message.nested_type.iter().enumerate() {
        if nested.options.as_ref().is_some_and(|o| o.map_entry()) {
            continue;
        }
        nested_names.push(join_name(&full_name, nested.name()));
        let mut nested_path = path.clone();
        nested_path.extend([3, at as i32]);
        collect_message(doc, nested, &full_name, nested_path, comments);
    }
    for (at, en) in message.enum_type.iter().enumerate() {
        let mut enum_path = path.clone();
        enum_path.extend([4, at as i32]);
        collect_enum(doc, en, &full_name, enum_path, comments);
    }
    doc.messages[index].nested = nested_names;
}

fn collect_enum(
    doc: &mut ProtoDoc,
    en: &prost_types::EnumDescriptorProto,
    prefix: &str,
    path: Vec<i32>,
    comments: &HashMap<Vec<i32>, String>,
) {
    let values = en
        .value
        .iter()
        .enumerate()
        .map(|(at, value)| {
            let mut value_path = path.clone();
            value_path.extend([2, at as i32]);
            ProtoEnumValue {
                name: value.name().to_string(),
                number: value.number(),
                comment: comments.get(&value_path).cloned().unwrap_or_default(),
            }
        })
        .collect();
    doc.enums.push(ProtoEnum {
        full_name: join_name(prefix, en.name()),
        comment: comments.get(&path).cloned().unwrap_or_default(),
        values,
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    fn contract() -> PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../..")
            .canonicalize()
            .unwrap()
    }

    fn descriptors() -> Descriptors {
        Descriptors::load(&contract().join("descriptors"))
    }

    #[test]
    fn the_empty_digest_is_the_type_of_the_hash() {
        assert_eq!(
            hash_type(),
            "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8"
        );
        assert_eq!(
            sha256(b""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        );
    }

    #[test]
    fn a_descriptor_file_is_parsed_like_the_python_reader() {
        let data = b"tags: a, b ,,c\n\nSome prose.\nMore.\n\n=== formal\nkey=value\nother=x\n";
        let parsed = parse_descriptor(data).unwrap();
        assert_eq!(parsed.tags, vec!["a", "b", "c"]);
        assert_eq!(parsed.prose, "Some prose.\nMore.");
        assert_eq!(parsed.formal, b"key=value\nother=x");
        // No prose.
        let parsed = parse_descriptor(b"tags: x\n=== formal\nk=v\n").unwrap();
        assert_eq!(parsed.prose, "");
        // The formal can hold any byte, and the first marker ends the head.
        let parsed = parse_descriptor(b"tags: x\n=== formal\n\xff\n=== formal\nz\n").unwrap();
        assert_eq!(parsed.formal, b"\xff\n=== formal\nz");
    }

    #[test]
    fn a_file_that_breaks_the_format_is_refused() {
        for (data, reason) in [
            (&b"tags: x\n=== formal\nk=v"[..], "newline"),
            (b"x\n=== formal\nk=v\n", "tags:"),
            (b"tags: x\nk=v\n", "=== formal"),
            (b"tags: x\r\n=== formal\nk=v\n", "carriage return"),
            (b"tags: x\n=== formal\n\n", "empty"),
            (b"tags: x\n=== formal\n", "empty"),
            (b"tags: \xff\n=== formal\nk=v\n", "UTF-8"),
        ] {
            let error = parse_descriptor(data).unwrap_err();
            assert!(error.0.contains(reason), "{data:?}: {error}");
        }
    }

    #[test]
    fn the_parts_of_a_formal_rebuild_its_text() {
        let a = format!("{}:{}", "a".repeat(64), "b".repeat(64));
        let formal = format!("class={a}\nname=x\nref={a}");
        let parts = formal_parts(formal.as_bytes());
        assert_eq!(
            parts,
            vec![
                AuthoringPart::Text(b"class=".to_vec()),
                AuthoringPart::Id(a.clone()),
                AuthoringPart::Text(b"\nname=x\nref=".to_vec()),
                AuthoringPart::Id(a.clone()),
            ]
        );
        assert_eq!(authoring_text(&parts), formal.as_bytes());
        // An id at each end gives no empty text, and a formal with no id is one text.
        let two = format!("{a}-{a}");
        assert_eq!(formal_parts(two.as_bytes()).len(), 3);
        assert_eq!(
            formal_parts(b"k=v"),
            vec![AuthoringPart::Text(b"k=v".to_vec())]
        );
        assert!(formal_parts(b"").is_empty());
    }

    #[test]
    fn references_keep_the_order_of_the_first_occurrence_and_need_word_boundaries() {
        let a = format!("{}:{}", "a".repeat(64), "b".repeat(64));
        let b = format!("{}:{}", "c".repeat(64), "d".repeat(64));
        let formal = format!("x={a}\ny={b},{a}\nz=_{b}\nw={b}f\n");
        assert_eq!(references(formal.as_bytes()), vec![a.clone(), b.clone()]);
        // A longer run of hex digits is not an id.
        assert!(references(format!("k={a}0").as_bytes()).is_empty());
    }

    #[test]
    fn the_ids_equal_the_generated_part_of_the_index() {
        let root = contract().join("descriptors");
        let index = std::fs::read_to_string(root.join("INDEX.md")).unwrap();
        let begin = index
            .find("<!-- BEGIN GENERATED")
            .expect("the index has a generated part");
        let end = index
            .find("<!-- END GENERATED")
            .expect("the index has a generated part");
        let mut expected: Vec<(String, String)> = Vec::new();
        for line in index[begin..end].lines() {
            // | [`rel`](rel) | tags | `id` |
            let Some(rest) = line.strip_prefix("| [`") else {
                continue;
            };
            let rel = rest.split('`').next().unwrap().to_string();
            let id = line.rsplit('`').nth(1).unwrap().to_string();
            expected.push((rel, id));
        }
        assert!(expected.len() > 100, "the index has the rows of the files");
        let files = descriptors();
        assert!(files.errors.is_empty(), "{:?}", files.errors);
        let computed: Vec<(String, String)> = files
            .files
            .iter()
            .map(|f| (f.rel.clone(), f.id.clone()))
            .collect();
        assert_eq!(computed, expected);
    }

    #[test]
    fn a_document_keeps_only_its_start_and_its_end_in_memory() {
        let root = contract().join("descriptors");
        let mut documents = 0;
        for file in descriptors().files.iter().filter(|f| f.is_document()) {
            let Formal::Document(document) = &file.formal else {
                panic!("{} is in memory", file.rel)
            };
            let parsed = parse_descriptor(&std::fs::read(root.join(&file.rel)).unwrap()).unwrap();
            let whole = &parsed.formal;
            assert_eq!(document.len, whole.len(), "{}", file.rel);
            assert_eq!(document.head, whole[..whole.len().min(document::HEAD)]);
            assert_eq!(document.tail, whole[whole.len().saturating_sub(130)..]);
            assert_eq!(file.digests, [blake2b_256(whole), sha256(whole)]);
            assert_eq!((&file.tags, &file.prose), (&parsed.tags, &parsed.prose));
            documents += 1;
        }
        assert!(documents > 0);
    }

    #[test]
    fn a_broken_document_gives_the_reason_of_a_broken_file() {
        let path =
            std::env::temp_dir().join(format!("descriptor-browser-broken-{}", std::process::id()));
        for data in [
            &b""[..],
            b"tags: x\n=== formal\nk=v",
            b"x\n=== formal\nk=v\n",
            b"tags: x\nk=v\n",
            b"tags: x\r\n=== formal\nk=v\n",
            b"tags: x\n=== formal\n\n",
            b"tags: x\n=== formal\n",
            b"tags: \xff\n=== formal\nk=v\n",
        ] {
            std::fs::write(&path, data).unwrap();
            let whole = parse_descriptor(data).unwrap_err();
            assert_eq!(read_document(&path).err(), Some(whole), "{data:?}");
        }
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn the_second_algorithm_finds_a_file_too() {
        let files = descriptors();
        let file = &files.files[0];
        let sha_id = format!("{}:{}", sha256(b""), sha256(file.formal.text()));
        assert_eq!(files.find(&sha_id), Some(0));
        assert_eq!(files.find(&file.id), Some(0));
        assert_eq!(
            files.find(&format!("{}:{}", "0".repeat(64), "0".repeat(64))),
            None
        );
        assert_eq!(files.find("no-colon"), None);
    }

    /// The Python interpreter for the parity test, or `None`. `bibliography` needs only
    /// the standard library, so the system `python3` is enough. `NODO_TEST_PYTHON` names
    #[test]
    fn a_closure_is_in_post_order_and_a_missing_id_is_strict() {
        let files = descriptors();
        let stranger = format!("k={}:{}\n", "1".repeat(64), "2".repeat(64));
        assert_eq!(
            files.bibliography(&[stranger.as_bytes()], true),
            Err(format!("{}:{}", "1".repeat(64), "2".repeat(64)))
        );
        assert_eq!(
            files.bibliography(&[stranger.as_bytes()], false),
            Ok(Vec::new())
        );
        for file in files.files.iter().filter(|f| !f.is_document()) {
            // A post-order: a file comes after each file that it names, and the documents
            // are in the closure.
            let closure = files.bibliography(&[file.formal.text()], false).unwrap();
            let place: HashMap<usize, usize> = closure
                .iter()
                .enumerate()
                .map(|(i, e)| (e.file, i))
                .collect();
            for (i, entry) in closure.iter().enumerate() {
                let named = &files.files[entry.file];
                let own = references(named.formal.naming());
                for id in own {
                    if let Some(at) = files.find(&id) {
                        assert!(place[&at] < i, "{} before {}", id, named.rel);
                    }
                }
            }
        }
    }

    #[test]
    fn the_proto_has_its_messages_fields_and_comments() {
        let doc = ProtoDoc::embedded().unwrap();
        let peer = doc
            .message("celaut.Peer")
            .expect("celaut.Peer is in the proto");
        assert!(!peer.comment.is_empty(), "Peer has a comment");
        assert!(!peer.fields.is_empty());
        assert!(peer
            .fields
            .iter()
            .any(|f| f.name == "payment_contracts" && f.repeated));
        let proto = std::fs::read_to_string(contract().join("celaut.proto")).unwrap();
        for field in peer.fields.iter().filter(|f| !f.comment.is_empty()).take(3) {
            let first = field.comment.lines().next().unwrap();
            assert!(
                proto.contains(first),
                "the comment of {} is in the proto",
                field.name
            );
        }
        // A nested message has its full name and its holder lists it.
        let body = doc.message("celaut.Signed.Body").expect("a nested message");
        assert!(body.fields.iter().any(|f| f.name == "bibliography"));
        assert!(doc
            .message("celaut.Signed")
            .unwrap()
            .nested
            .contains(&"celaut.Signed.Body".to_string()));
        assert!(doc
            .top_level()
            .all(|m| !m.full_name["celaut.".len()..].contains('.')));
        // Each message of the proto file is in the model.
        let declared = proto.lines().filter(|l| l.starts_with("message ")).count();
        assert!(doc.top_level().count() >= declared);
    }

    #[test]
    fn the_contract_folder_is_found_from_the_working_folder_and_the_override() {
        let contract = contract();
        let nowhere = PathBuf::from("/nonexistent/ci/checkout");
        let from = contract.join("descriptors");
        assert_eq!(
            locate_contract_dir(None, None, Some(from.clone())),
            Ok(contract.clone())
        );
        assert_eq!(
            locate_contract_dir(None, Some(from), Some(nowhere.clone())),
            Ok(contract.clone())
        );
        // The explicit folder wins, and needs no index.
        let explicit = std::env::temp_dir();
        assert_eq!(
            locate_contract_dir(Some(explicit.clone()), None, None),
            Ok(explicit)
        );
        let looked = locate_contract_dir(
            Some(PathBuf::from("/nonexistent/x")),
            None,
            Some(nowhere.clone()),
        )
        .unwrap_err();
        assert_eq!(looked[0], PathBuf::from("/nonexistent/x"));
        assert!(looked.contains(&nowhere.join("contract")));
    }

    #[test]
    fn every_id_of_a_descriptor_resolves_to_a_file() {
        let files = descriptors();
        let mut checked = 0;
        for file in files.files.iter().filter(|f| !f.is_document()) {
            for id in references(file.formal.text()) {
                assert!(
                    files.find(&id).is_some(),
                    "{} names {id}: no file has it",
                    file.rel
                );
                checked += 1;
            }
        }
        assert!(checked > 0);
    }

    #[test]
    fn the_class_of_a_folder_is_read() {
        let files = descriptors();
        assert!(files.files.iter().any(|f| f.class.is_some()));
        assert_eq!(folder_class(&contract()), None);
    }

    #[test]
    fn the_name_helpers_cut_the_suffix() {
        let files = descriptors();
        let file = &files.files[0];
        assert!(file.rel_name().len() + SUFFIX.len() == file.rel.len());
        assert!(file.rel.ends_with(&format!("{}{SUFFIX}", file.name())));
        assert_eq!(files.by_rel(&file.rel), Some(0));
    }
}
