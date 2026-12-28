//! The data of the OFFER page (issue #700). It has no screen.
//!
//! Three sources, joined by id:
//!
//! * `nodo offer --json`: which descriptors the node **uses**, and where in the code.
//!   Python is the authority. This module never guesses what the node does.
//! * `contract/descriptors/**/*.descriptor`: the tags, the prose and the formal of each
//!   descriptor. [`parse_descriptor`] and [`Descriptors::bibliography`] are a port of
//!   `src/utils/descriptor_file.py`. A test runs the Python code and compares.
//! * `contract/celaut.proto`: the messages and the fields, with their comments. The
//!   build writes a `FileDescriptorSet` with source info (`build.rs`, `celaut_doc.binpb`
//!   in `OUT_DIR`). The binary embeds it, so it holds the comments of the proto it was
//!   built from and needs no other file of the installation for them.
//!
//! The state of a descriptor is [`State::Used`] (the code uses it), [`State::NotUsed`]
//! (a file has it and no code uses it) or [`State::Unknown`] (the code uses its id and
//! no file has it: an error of the code).
//!
//! The model reads files and runs a command only in [`ContractModel::load`] and
//! [`run_offer_command`]. A frame must not call them.

use crate::document::{self, DocumentFormal, ScanError, Scanned};
use blake2::digest::consts::U32;
use blake2::{Blake2b, Digest};
use prost::Message;
use serde_json::{Map, Value};
use sha2::Sha256;
use std::collections::{HashMap, HashSet};
use std::fmt::Write as _;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, PoisonError, Weak};
use std::time::SystemTime;

// ---------------------------------------------------------------------------
// Finding the folder
// ---------------------------------------------------------------------------

/// Points the page at a `contract/` folder explicitly, for an installation laid out in
/// a way none of the guesses in [`locate_contract_dir`] finds.
pub const CONTRACT_DIR_ENV: &str = "NODO_CONTRACT_DIR";

/// The file that tells a `contract/` folder from a folder with the same name.
const CONTRACT_MARK: &str = "descriptors/INDEX.md";

/// Where `contract/` is, or every place that was looked in.
///
/// In order: `$NODO_CONTRACT_DIR` (taken at its word, as `$NODO_DOCS_DIR` is); the
/// installation root (`Paths::root`); then upward from the running binary, then from
/// the working directory. A prebuilt binary has the root of the CI checkout compiled
/// in, not the root of this node. It runs from `<root>/src/commands/tui/target/release/`,
/// so the upward walk finds `<root>/contract`. The upward walks only accept a folder that
/// holds `descriptors/INDEX.md`.
pub fn locate_contract_dir(
    explicit: Option<PathBuf>,
    compiled_root: &Path,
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
    let mut candidates = vec![compiled_root.join("contract")];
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

/// [`locate_contract_dir`] with this process's own environment.
pub fn discover_contract_dir(compiled_root: &Path) -> Result<PathBuf, Vec<PathBuf>> {
    locate_contract_dir(
        std::env::var_os(CONTRACT_DIR_ENV)
            .filter(|value| !value.is_empty())
            .map(PathBuf::from),
        compiled_root,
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
    haystack.windows(needle.len()).position(|window| window == needle)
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
fn parse_head(head: &[u8], empty_formal: bool) -> Result<(Vec<String>, String), DescriptorFileError> {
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
fn read_document(path: &Path) -> Result<(Vec<String>, String, Scanned), DescriptorFileError> {
    let scanned = document::scan(path).map_err(|error| {
        DescriptorFileError(match error {
            ScanError::Read(e) => format!("cannot read the file: {e}"),
            ScanError::NoNewline => "the file must end with a newline".to_string(),
            ScanError::NoTags => "the first line must start with 'tags:'".to_string(),
            ScanError::NoMarker => "the file has no line '=== formal'".to_string(),
        })
    })?;
    let (tags, prose) = parse_head(&scanned.head, scanned.formal.is_empty())?;
    Ok((tags, prose, scanned))
}

/// The formal of a file. The text of a descriptor is in memory. The bytes of a document
/// stay in its file.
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
            Formal::Document(document) => document.len(),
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

    /// The bytes that name other files: the text, or the id at the end of a document.
    fn naming(&self) -> &[u8] {
        match self {
            Formal::Text(bytes) => bytes,
            Formal::Document(document) => document_trailer(document.tail()).unwrap_or(&[]),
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

pub(crate) fn blake2b_256(data: &[u8]) -> String {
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
fn algorithms() -> [(String, fn(&[u8]) -> String); 2] {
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

fn walk(dir: &Path, base: &Path, out: &mut Vec<PathBuf>, depth: usize) {
    // `os.walk` of the Python side does not follow a link to a folder: no loop is possible.
    // The limit is only a second guard.
    if depth > 12 {
        return;
    }
    let Ok(entries) = std::fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        let path = entry.path();
        let Ok(kind) = entry.file_type() else { continue };
        if kind.is_dir() {
            walk(&path, base, out, depth + 1);
        } else if path.file_name().and_then(|n| n.to_str()).map_or(false, |n| n.ends_with(SUFFIX)) {
            out.push(path);
        }
    }
}

/// The path, the size and the time of each file that a load reads.
type Stamp = (PathBuf, u64, Option<SystemTime>);

fn stamps(root: &Path) -> Vec<Stamp> {
    let mut paths = Vec::new();
    walk(root, root, &mut paths, 0);
    let rules: HashSet<PathBuf> = paths
        .iter()
        .filter_map(|path| Some(path.parent()?.join(FOLDER_RULES)))
        .collect();
    paths.extend(rules);
    paths.sort();
    paths
        .into_iter()
        .filter_map(|path| {
            let metadata = std::fs::metadata(&path).ok()?;
            let modified = metadata.modified().ok();
            Some((path, metadata.len(), modified))
        })
        .collect()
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
        walk(root, root, &mut paths, 0);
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
                        (parsed.tags, parsed.prose, Formal::Text(parsed.formal), digests)
                    })
            };
            match read {
                Ok((tags, prose, formal, digests)) => {
                    let folder = path.parent().map(Path::to_path_buf).unwrap_or_default();
                    let class = if folder == root {
                        None
                    } else {
                        classes.entry(folder.clone()).or_insert_with(|| folder_class(&folder)).clone()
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

    /// The files under `root`, shared with each caller that holds them. A file that was
    /// added, removed or written since that load gives a new load.
    pub fn shared(root: &Path) -> Arc<Descriptors> {
        type Held = (PathBuf, Vec<Stamp>, Weak<Descriptors>);
        static HELD: Mutex<Vec<Held>> = Mutex::new(Vec::new());
        // The lock stays during the load: two tasks do not read the folder twice.
        let mut held = HELD.lock().unwrap_or_else(PoisonError::into_inner);
        let now = stamps(root);
        held.retain(|(_, _, files)| files.strong_count() > 0);
        for (path, then, files) in held.iter() {
            if path == root && *then == now {
                if let Some(files) = files.upgrade() {
                    return files;
                }
            }
        }
        held.retain(|(path, _, _)| path != root);
        let files = Arc::new(Descriptors::load(root));
        held.push((root.to_path_buf(), now, Arc::downgrade(&files)));
        files
    }

    /// Builds the table of digests.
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
    let id = &formal[formal.len().checked_sub(129)?..];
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
// The local hash of a file
// ---------------------------------------------------------------------------

/// The name of the file of each ledger (`ergo-mainnet`), by its local hash: the column
/// `contract_instance.formal` holds that hash (`ledger_key` of `src/utils/ledger_descriptors.py`).
///
/// It reads the files of `ledgers/` and the files that they name, and no other file.
/// `INDEX.md` gives the path of an id. A ledger that cannot be read has no name.
pub fn ledger_names(contract_dir: &Path) -> HashMap<String, String> {
    let root = contract_dir.join("descriptors");
    let index = std::fs::read_to_string(root.join("INDEX.md")).unwrap_or_default();
    // | [`rel`](rel) | tags | `id` |
    let paths: HashMap<&str, &str> = index
        .lines()
        .filter_map(|line| {
            let rel = line.strip_prefix("| [`")?.split('`').next()?;
            Some((line.rsplit('`').nth(1)?, rel))
        })
        .collect();
    let mut hashes = HashMap::new();
    paths
        .iter()
        .filter_map(|(id, rel)| {
            let name = rel.strip_prefix("ledgers/")?.strip_suffix(SUFFIX)?;
            let hash = local_hash(id, &root, &paths, &mut hashes, 0)?;
            Some((hex(&hash), name.to_string()))
        })
        .collect()
}

/// The local hash of the file with the id `id`: `local_hash` of `src/utils/formal_parts.py`,
/// with the files as the bibliography. It is the blake2b-256 of the parts: `T`, the length
/// (8 bytes, the most significant byte first) and the bytes of a text; `R` and the local
/// hash of the file that a reference names. `None` when an id has no file.
fn local_hash(
    id: &str,
    root: &Path,
    paths: &HashMap<&str, &str>,
    hashes: &mut HashMap<String, Vec<u8>>,
    depth: usize,
) -> Option<Vec<u8>> {
    if let Some(hash) = hashes.get(id) {
        return Some(hash.clone());
    }
    // The files have no cycle. The limit is only a second guard.
    if depth > 64 {
        return None;
    }
    let rel = *paths.get(id)?;
    let mut digest = Blake2b::<U32>::new();
    let parts = if is_document(rel) {
        // The bytes of a document are one text, and then its stone if it names one.
        let (_, _, scanned) = read_document(&root.join(rel)).ok()?;
        let stone = document_trailer(scanned.formal.tail())
            .map(|stone| String::from_utf8_lossy(stone).into_owned());
        let text = scanned.formal.len() - stone.as_ref().map_or(0, String::len);
        // A formal that is only an id has no text part (`to_parts` of `formal_parts.py`).
        if text > 0 {
            digest.update(b"T");
            digest.update((text as u64).to_be_bytes());
            scanned.formal.each_chunk(text, |chunk| digest.update(chunk)).ok()?;
        }
        stone.map(AuthoringPart::Id).into_iter().collect()
    } else {
        formal_parts(&parse_descriptor(&std::fs::read(root.join(rel)).ok()?).ok()?.formal)
    };
    if parts.iter().any(|part| matches!(part, AuthoringPart::Id(id) if !paths.contains_key(id.as_str()))) {
        return None;
    }
    for part in parts {
        match part {
            AuthoringPart::Text(text) => {
                digest.update(b"T");
                digest.update((text.len() as u64).to_be_bytes());
                digest.update(&text);
            }
            AuthoringPart::Id(id) => {
                digest.update(b"R");
                digest.update(local_hash(&id, root, paths, hashes, depth + 1)?);
            }
        }
    }
    let hash = digest.finalize().to_vec();
    hashes.insert(id.to_string(), hash.clone());
    Some(hash)
}

// ---------------------------------------------------------------------------
// The messages of celaut.proto
// ---------------------------------------------------------------------------

/// The `FileDescriptorSet` of `celaut.proto` with its source info (see `build.rs`).
static CELAUT_DOC: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/celaut_doc.binpb"));

/// The sha256 of the `celaut.proto` that this binary compiled (`build.rs`).
const COMPILED_PROTO_SHA256: &str = env!("NODO_PROTO_SHA256");

/// A warning if the `celaut.proto` in `contract_dir` is not the proto that this binary
/// compiled. The messages and the comments of the page come from the compiled proto, so
/// a different file on disk means that the page and the folder disagree. It reads a
/// file, so a frame must not call it.
pub fn proto_warning(contract_dir: &Path) -> Option<String> {
    proto_warning_against(contract_dir, COMPILED_PROTO_SHA256)
}

fn proto_warning_against(contract_dir: &Path, compiled: &str) -> Option<String> {
    let path = contract_dir.join("celaut.proto");
    match std::fs::read(&path) {
        Err(error) => Some(format!(
            "{} cannot be read ({error}). The page shows the proto that this binary compiled.",
            path.display()
        )),
        Ok(bytes) => {
            let found = sha256(&bytes);
            (found != compiled).then(|| {
                format!(
                    "{} is not the proto that this binary compiled (sha256 {}… and {}…). The messages and comments on this page come from the binary.",
                    path.display(),
                    &found[..12],
                    &compiled[..12.min(compiled.len())]
                )
            })
        }
    }
}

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
        self.messages.iter().filter(move |m| !nested.contains(m.full_name.as_str()))
    }

    /// The messages and the fields of the proto that this binary was built with.
    pub fn embedded() -> Result<ProtoDoc, String> {
        ProtoDoc::decode_set(CELAUT_DOC)
    }

    /// The messages and the fields of the bytes of a `FileDescriptorSet` with source info.
    pub fn decode_set(bytes: &[u8]) -> Result<ProtoDoc, String> {
        use prost_types::FileDescriptorSet;
        let set = FileDescriptorSet::decode(bytes).map_err(|e| format!("celaut_doc.binpb: {e}"))?;
        let mut doc = ProtoDoc::default();
        // Only the file that holds the contract: `buffer.proto` is a dependency.
        for file in set.file.iter().filter(|f| f.name().ends_with("celaut.proto")) {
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
    let Some(info) = &file.source_code_info else { return out };
    for location in &info.location {
        let leading = location.leading_comments();
        let text = if leading.trim().is_empty() { location.trailing_comments() } else { leading };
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
    field.r#type().as_str_name().trim_start_matches("TYPE_").to_lowercase()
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
        if nested.options.as_ref().map_or(false, |o| o.map_entry()) {
            let key = nested.field.iter().find(|f| f.number() == 1).map(|f| type_of(f, &no_maps));
            let value = nested.field.iter().find(|f| f.number() == 2).map(|f| type_of(f, &no_maps));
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
            field.oneof_index.and_then(|i| message.oneof_decl.get(i as usize)).map(|o| o.name().to_string())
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
        if nested.options.as_ref().map_or(false, |o| o.map_entry()) {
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

// ---------------------------------------------------------------------------
// The JSON of `nodo offer --json`
// ---------------------------------------------------------------------------

/// The version of the schema that this reader knows.
pub const OFFER_SCHEMA: u64 = 1;

/// The lists of the announcement and of the services, in the order of `offer.py`. A list
/// that this reader does not know follows them, sorted by name.
const ANNOUNCED_ORDER: [&str; 7] =
    ["payment_contracts", "rates", "limits", "resources", "devices", "conditions", "promises"];
const SERVICES_ORDER: [&str; 5] =
    ["settings", "architectures", "devices", "payment_protocols", "ledgers"];

/// One descriptor that the code uses.
#[derive(Debug, Clone, PartialEq)]
pub struct UsedEntry {
    /// `<type>:<digest>` of the formal.
    pub id: String,
    /// The place of the code, `<file>:<name>`.
    pub code: String,
    /// The whole entry as the command wrote it: `value`, `name`, `places`, `values`...
    pub data: Value,
}

/// A list of entries: `payment_contracts` of the announcement, `settings` of the services.
#[derive(Debug, Clone, PartialEq)]
pub struct EntryList {
    pub name: String,
    pub entries: Vec<UsedEntry>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Announcement {
    pub signed: bool,
    pub ts: Option<u64>,
    pub digest: Option<String>,
    pub uris: Vec<Value>,
    pub fields: Vec<EntryList>,
    /// `Signed.Body.bibliography`: the ids of the descriptors that the entries need.
    pub bibliography: Vec<String>,
    /// A part that the command could not read.
    pub errors: Vec<String>,
}

/// An id that the code uses and no file has.
#[derive(Debug, Clone, PartialEq)]
pub struct UnknownId {
    pub id: String,
    /// The list that uses it, for example `announcement.resources`.
    pub place: String,
    pub reason: Option<String>,
}

/// A file that the command says no code uses.
#[derive(Debug, Clone, PartialEq)]
pub struct UnusedFile {
    pub id: String,
    pub file: String,
}

/// The document of `nodo offer --json`.
#[derive(Debug, Clone, PartialEq)]
pub struct Offer {
    pub generated_at: Option<u64>,
    pub announcement: Announcement,
    pub services: Vec<EntryList>,
    pub unused: Vec<UnusedFile>,
    pub unknown: Vec<UnknownId>,
    /// Every string value of the JSON, at any depth. A nested id is in this set.
    pub mentioned: HashSet<String>,
}

fn collect_strings(value: &Value, out: &mut HashSet<String>) {
    match value {
        Value::String(text) => {
            out.insert(text.clone());
        }
        Value::Array(items) => items.iter().for_each(|i| collect_strings(i, out)),
        Value::Object(map) => map.values().for_each(|v| collect_strings(v, out)),
        _ => {}
    }
}

fn text_of(value: Option<&Value>) -> Option<String> {
    value.and_then(Value::as_str).map(str::to_string)
}

fn lists_of(object: Option<&Value>, order: &[&str]) -> Vec<EntryList> {
    let Some(Value::Object(map)) = object else { return Vec::new() };
    let mut names: Vec<&String> = map.keys().collect();
    names.sort_by_key(|name| {
        (order.iter().position(|o| o == &name.as_str()).unwrap_or(order.len()), name.to_string())
    });
    names
        .into_iter()
        .filter_map(|name| {
            let Value::Array(items) = &map[name] else { return None };
            let entries = items
                .iter()
                .filter_map(|item| {
                    let id = item.get("id")?.as_str()?.to_string();
                    Some(UsedEntry {
                        id,
                        code: text_of(item.get("code")).unwrap_or_default(),
                        data: item.clone(),
                    })
                })
                .collect();
            Some(EntryList { name: name.clone(), entries })
        })
        .collect()
}

fn strings_of(value: Option<&Value>) -> Vec<String> {
    match value {
        Some(Value::Array(items)) => items.iter().filter_map(|i| i.as_str().map(str::to_string)).collect(),
        _ => Vec::new(),
    }
}

impl Offer {
    /// Reads the output of `nodo offer --json`.
    ///
    /// The output is one JSON document. If a line of text comes before it, the last line
    /// that starts with `{` is the document. A schema that is not [`OFFER_SCHEMA`] is an
    /// error: the reader does not guess what the fields mean.
    pub fn parse(text: &str) -> Result<Offer, String> {
        let root: Result<Value, serde_json::Error> = serde_json::from_str(text.trim()).or_else(|first| {
            let line = text.lines().rev().find(|l| l.trim_start().starts_with('{'));
            match line {
                Some(line) => serde_json::from_str(line.trim()),
                None => Err(first),
            }
        });
        let root = root.map_err(|e| format!("the output of `nodo offer --json` is not JSON: {e}"))?;
        let schema = root.get("schema").and_then(Value::as_u64);
        if schema != Some(OFFER_SCHEMA) {
            return Err(format!(
                "`nodo offer --json` has schema {}; this page reads schema {OFFER_SCHEMA}",
                schema.map_or("none".to_string(), |s| s.to_string())
            ));
        }
        let announcement = root.get("announcement").unwrap_or(&Value::Null);
        let unused = match root.get("unused") {
            Some(Value::Array(items)) => items
                .iter()
                .filter_map(|i| {
                    Some(UnusedFile { id: text_of(i.get("id"))?, file: text_of(i.get("file"))? })
                })
                .collect(),
            _ => Vec::new(),
        };
        let unknown = match root.get("unknown") {
            Some(Value::Array(items)) => items
                .iter()
                .filter_map(|i| {
                    Some(UnknownId {
                        id: text_of(i.get("id"))?,
                        place: text_of(i.get("where")).unwrap_or_default(),
                        reason: text_of(i.get("reason")),
                    })
                })
                .collect(),
            _ => Vec::new(),
        };
        let mut mentioned = HashSet::new();
        collect_strings(&root, &mut mentioned);
        Ok(Offer {
            mentioned,
            generated_at: root.get("generated_at").and_then(Value::as_u64),
            announcement: Announcement {
                signed: announcement.get("signed").and_then(Value::as_bool).unwrap_or(false),
                ts: announcement.get("ts").and_then(Value::as_u64),
                digest: text_of(announcement.get("digest")),
                uris: match announcement.get("uris") {
                    Some(Value::Array(items)) => items.clone(),
                    _ => Vec::new(),
                },
                fields: lists_of(announcement.get("fields"), &ANNOUNCED_ORDER),
                bibliography: strings_of(announcement.get("bibliography")),
                errors: strings_of(announcement.get("errors")),
            },
            services: lists_of(root.get("services"), &SERVICES_ORDER),
            unused,
            unknown,
        })
    }
}

/// Runs `nodo offer --json` and returns its output. Call it when the page opens and when
/// the operator presses `r`, never in a frame.
pub async fn run_offer_command() -> Result<String, String> {
    let output = tokio::process::Command::new("nodo")
        .args(["offer", "--json"])
        .kill_on_drop(true)
        .output()
        .await
        .map_err(|e| format!("cannot run `nodo offer --json`: {e}"))?;
    if !output.status.success() {
        let error = String::from_utf8_lossy(&output.stderr);
        let line = error.lines().rev().find(|l| !l.trim().is_empty()).unwrap_or("no message");
        return Err(format!("`nodo offer --json` failed: {line}"));
    }
    Ok(String::from_utf8_lossy(&output.stdout).into_owned())
}

// ---------------------------------------------------------------------------
// The join
// ---------------------------------------------------------------------------

/// The state of a descriptor.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum State {
    /// The code uses it, and a file has it.
    Used,
    /// A file has it, and no code uses it.
    NotUsed,
    /// The code uses its id, and no file has it.
    Unknown,
    /// No offer is loaded, so the command cannot say if the code uses the file.
    NoOffer,
    /// An offer is loaded, and its JSON does not name the file in any place. The file
    /// can be newer than the command that made the JSON.
    NotListed,
}

/// A place of the code that uses a descriptor.
#[derive(Debug, Clone, PartialEq)]
pub struct Use {
    /// The list: `announcement.payment_contracts`, `services.settings`.
    pub place: String,
    pub entry: UsedEntry,
}

/// A descriptor of the contract, or an id of the code that has no file.
#[derive(Debug, Clone)]
pub struct Item {
    /// The id as the code writes it, or the id of the file with blake2b-256.
    pub id: String,
    /// The index in [`Descriptors::files`].
    pub file: Option<usize>,
    pub state: State,
    /// The top-level entries that use it. It is empty when only a nested id uses the
    /// descriptor (for example a quantity of a value), or when no code uses it.
    pub uses: Vec<Use>,
    /// The command counts it as used (or unknown), and no top-level entry has its id.
    pub nested: bool,
}

/// What the page shows, with no screen.
#[derive(Debug, Clone, Default)]
pub struct ContractModel {
    /// The folder `contract/`, if it was found.
    pub contract_dir: Option<PathBuf>,
    pub offer: Option<Offer>,
    pub descriptors: Arc<Descriptors>,
    pub proto: ProtoDoc,
    /// First the descriptors that the code uses, then each file that it does not use.
    pub items: Vec<Item>,
    /// Why a part is missing: the command failed, a folder was not found. Each is one line.
    pub problems: Vec<String>,
    /// Set if `contract/celaut.proto` is not the proto that the binary compiled.
    pub proto_warning: Option<String>,
}

impl ContractModel {
    /// Reads the files of `contract_dir` and joins them with the output of
    /// `nodo offer --json` (`offer_output`: the text, or the error of the command).
    pub fn load(contract_dir: Option<&Path>, offer_output: Result<String, String>) -> ContractModel {
        let mut problems = Vec::new();
        let descriptors = match contract_dir {
            Some(dir) => Descriptors::shared(&dir.join("descriptors")),
            None => {
                problems.push(format!(
                    "contract/ not found: set {CONTRACT_DIR_ENV} to the folder of the contract"
                ));
                Arc::default()
            }
        };
        for (rel, reason) in &descriptors.errors {
            problems.push(format!("{rel}: {reason}"));
        }
        let proto = match ProtoDoc::embedded() {
            Ok(doc) => doc,
            Err(e) => {
                problems.push(e);
                ProtoDoc::default()
            }
        };
        let offer = match offer_output.and_then(|text| Offer::parse(&text)) {
            Ok(offer) => Some(offer),
            Err(e) => {
                problems.push(e);
                None
            }
        };
        let items = join(offer.as_ref(), &descriptors);
        ContractModel {
            contract_dir: contract_dir.map(Path::to_path_buf),
            offer,
            descriptors,
            proto,
            items,
            problems,
            proto_warning: contract_dir.and_then(proto_warning),
        }
    }

    /// The file of an item.
    pub fn file(&self, item: &Item) -> Option<&DescriptorFile> {
        item.file.map(|at| &self.descriptors.files[at])
    }

    /// The item with the id `id`, as the code or the file writes it.
    pub fn item(&self, id: &str) -> Option<&Item> {
        self.items.iter().find(|item| item.id == id)
    }

    /// The bibliography that a writer puts in a message with the formal of the item:
    /// the closure of the ids that its formal names. A document names none. An id that no
    /// file has is left out. An item with no file has none.
    pub fn closure(&self, item: &Item) -> Vec<BibliographyEntry> {
        match self.file(item) {
            Some(file) if !file.is_document() => self
                .descriptors
                .bibliography(&[file.formal.text()], false)
                .unwrap_or_default(),
            _ => Vec::new(),
        }
    }

    /// The ids of `Signed.Body.bibliography`, each with its file if one has it.
    pub fn announcement_bibliography(&self) -> Vec<(String, Option<usize>)> {
        self.offer
            .as_ref()
            .map(|offer| {
                offer
                    .announcement
                    .bibliography
                    .iter()
                    .map(|id| (id.clone(), self.descriptors.find(id)))
                    .collect()
            })
            .unwrap_or_default()
    }

    /// The number of items in each state: used, not used, unknown. An item with no offer
    /// is in none of them.
    pub fn counts(&self) -> (usize, usize, usize) {
        let count = |state| self.items.iter().filter(|i| i.state == state).count();
        (count(State::Used), count(State::NotUsed), count(State::Unknown))
    }
}

/// Joins the entries that the code uses with the files, by id. An id can be in a list of
/// another algorithm than blake2b-256; the file is found by [`Descriptors::find`].
fn join(offer: Option<&Offer>, descriptors: &Descriptors) -> Vec<Item> {
    let mut items: Vec<Item> = Vec::new();
    // The key of an item: the index of its file, or its id when it has no file.
    let mut by_file: HashMap<usize, usize> = HashMap::new();
    let mut by_id: HashMap<String, usize> = HashMap::new();
    if let Some(offer) = offer {
        let lists = offer
            .announcement
            .fields
            .iter()
            .map(|l| ("announcement", l))
            .chain(offer.services.iter().map(|l| ("services", l)));
        for (section, list) in lists {
            for entry in &list.entries {
                let file = descriptors.find(&entry.id);
                let at = match file {
                    Some(f) => by_file.get(&f).copied(),
                    None => by_id.get(&entry.id).copied(),
                };
                let at = at.unwrap_or_else(|| {
                    items.push(Item {
                        id: file.map_or_else(|| entry.id.clone(), |f| descriptors.files[f].id.clone()),
                        file,
                        state: if file.is_some() { State::Used } else { State::Unknown },
                        uses: Vec::new(),
                        nested: false,
                    });
                    match file {
                        Some(f) => by_file.insert(f, items.len() - 1),
                        None => by_id.insert(entry.id.clone(), items.len() - 1),
                    };
                    items.len() - 1
                });
                items[at].uses.push(Use { place: format!("{section}.{}", list.name), entry: entry.clone() });
            }
        }
    }
    // The command is the authority on used and not used. It also counts the ids that are
    // nested in a value, in a ledger or in a resource. The model does not scan them.
    if let Some(offer) = offer {
        for missing in &offer.unknown {
            if descriptors.find(&missing.id).is_none() && !by_id.contains_key(&missing.id) {
                items.push(Item {
                    id: missing.id.clone(),
                    file: None,
                    state: State::Unknown,
                    uses: Vec::new(),
                    nested: true,
                });
                by_id.insert(missing.id.clone(), items.len() - 1);
            }
        }
    }
    // The command lists one file for each id. Other files can have the same formal, so the
    // state follows the id of the file and not the index of the first file.
    let unused_ids: HashSet<&str> = offer
        .map(|o| o.unused.iter().map(|u| u.id.as_str()).collect())
        .unwrap_or_default();
    let unused: HashSet<usize> = offer
        .map(|o| o.unused.iter().filter_map(|u| descriptors.find(&u.id)).collect())
        .unwrap_or_default();
    for (at, file) in descriptors.files.iter().enumerate() {
        if by_file.contains_key(&at) {
            continue;
        }
        let (state, nested) = match offer {
            None => (State::NoOffer, false),
            Some(_) if unused.contains(&at) || unused_ids.contains(file.id.as_str()) => {
                (State::NotUsed, false)
            }
            Some(offer) => {
                // Used only if the JSON names the id, with any algorithm, in a nested place.
                let listed = algorithms()
                    .iter()
                    .zip(&file.digests)
                    .any(|((typ, _), digest)| offer.mentioned.contains(&format!("{typ}:{digest}")));
                if listed {
                    (State::Used, true)
                } else {
                    (State::NotListed, false)
                }
            }
        };
        items.push(Item { id: file.id.clone(), file: Some(at), state, uses: Vec::new(), nested });
    }
    items
}

/// A summary of an entry value for a list: the JSON of the value, or nothing.
pub fn value_text(entry: &UsedEntry) -> String {
    match entry.data.get("value") {
        Some(value) => serde_json::to_string(value).unwrap_or_default(),
        None => String::new(),
    }
}

/// The keys of an entry other than `id`, `code` and `value`, for example `name` and
/// `places` of a setting.
pub fn extra_keys(entry: &UsedEntry) -> Map<String, Value> {
    match &entry.data {
        Value::Object(map) => map
            .iter()
            .filter(|(key, _)| !["id", "code", "value"].contains(&key.as_str()))
            .map(|(k, v)| (k.clone(), v.clone()))
            .collect(),
        _ => Map::new(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::process::Command;

    fn repo_root() -> PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..").canonicalize().unwrap()
    }

    fn descriptors() -> Descriptors {
        Descriptors::load(&repo_root().join("contract/descriptors"))
    }

    const SAMPLE: &str = include_str!("../../../../tests/tui_fixtures/offer_sample.json");

    #[test]
    fn the_proto_of_the_repository_is_the_one_that_the_binary_compiled() {
        assert_eq!(proto_warning(&repo_root().join("contract")), None);
    }

    #[test]
    fn a_different_proto_on_disk_gives_a_warning() {
        let dir = std::env::temp_dir().join(format!("nodo-proto-warning-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let proto = std::fs::read(repo_root().join("contract/celaut.proto")).unwrap();
        std::fs::write(dir.join("celaut.proto"), [proto.as_slice(), b"\n// changed\n"].concat()).unwrap();
        let warning = proto_warning(&dir).expect("a changed proto warns");
        assert!(warning.contains("not the proto that this binary compiled"), "{warning}");
        // A missing file warns too, and does not panic.
        std::fs::remove_file(dir.join("celaut.proto")).unwrap();
        assert!(proto_warning(&dir).expect("a missing proto warns").contains("cannot be read"));
        // The hash is the sha256 of the bytes.
        assert_eq!(proto_warning_against(&repo_root().join("contract"), &sha256(&proto)), None);
        let _ = std::fs::remove_dir_all(&dir);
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
        assert_eq!(formal_parts(b"k=v"), vec![AuthoringPart::Text(b"k=v".to_vec())]);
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
        let root = repo_root().join("contract/descriptors");
        let index = std::fs::read_to_string(root.join("INDEX.md")).unwrap();
        let begin = index.find("<!-- BEGIN GENERATED").expect("the index has a generated part");
        let end = index.find("<!-- END GENERATED").expect("the index has a generated part");
        let mut expected: Vec<(String, String)> = Vec::new();
        for line in index[begin..end].lines() {
            // | [`rel`](rel) | tags | `id` |
            let Some(rest) = line.strip_prefix("| [`") else { continue };
            let rel = rest.split('`').next().unwrap().to_string();
            let id = line.rsplit('`').nth(1).unwrap().to_string();
            expected.push((rel, id));
        }
        assert!(expected.len() > 100, "the index has the rows of the files");
        let files = descriptors();
        assert!(files.errors.is_empty(), "{:?}", files.errors);
        let computed: Vec<(String, String)> =
            files.files.iter().map(|f| (f.rel.clone(), f.id.clone())).collect();
        assert_eq!(computed, expected);
    }

    #[test]
    fn the_name_of_a_ledger_is_found_by_the_key_that_python_writes() {
        // The keys of `src/utils/ledger_descriptors.py`, from the Python code.
        let Some(python) = python() else { return };
        let script = "import json\nfrom src.utils import descriptor_file as d\n\
            print(json.dumps({d.file_hash(r): r[8:-11] for r in d.files() if r[:8] == 'ledgers/'}))";
        let output = Command::new(python)
            .args(["-c", script])
            .current_dir(repo_root())
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .output()
            .unwrap();
        if !output.status.success() {
            // The interpreter has no protobuf: there is nothing to compare with.
            return;
        }
        let expected: HashMap<String, String> = serde_json::from_slice(&output.stdout).unwrap();
        assert!(expected.len() >= 5, "{expected:?}");
        assert_eq!(ledger_names(&repo_root().join("contract")), expected);
    }

    /// An empty folder of descriptors for one test.
    fn scratch(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("nodo-descriptors-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(dir.join("documents")).unwrap();
        dir
    }

    #[test]
    fn a_document_stays_in_its_file() {
        let root = repo_root().join("contract/descriptors");
        let files = descriptors();
        let mut documents = 0;
        for file in files.files.iter().filter(|f| f.is_document()) {
            let Formal::Document(document) = &file.formal else { panic!("{} is in memory", file.rel) };
            let parsed = parse_descriptor(&std::fs::read(root.join(&file.rel)).unwrap()).unwrap();
            assert_eq!(document.len(), parsed.formal.len(), "{}", file.rel);
            assert_eq!(file.digests, [blake2b_256(&parsed.formal), sha256(&parsed.formal)]);
            assert_eq!((&file.tags, &file.prose), (&parsed.tags, &parsed.prose));
            assert_eq!(document_trailer(document.tail()), document_trailer(&parsed.formal));
            documents += 1;
        }
        assert!(documents > 0);
    }

    #[test]
    fn a_broken_document_gives_the_reason_of_a_broken_file() {
        let dir = scratch("broken");
        for (at, data) in [
            &b""[..],
            b"tags: x\n=== formal\nk=v",
            b"x\n=== formal\nk=v\n",
            b"tags: x\nk=v\n",
            b"tags: x\r\n=== formal\nk=v\n",
            b"tags: x\n=== formal\n\n",
            b"tags: x\n=== formal\n",
            b"tags: \xff\n=== formal\nk=v\n",
        ]
        .into_iter()
        .enumerate()
        {
            let path = dir.join(format!("documents/{at}.descriptor"));
            std::fs::write(&path, data).unwrap();
            let whole = parse_descriptor(data).unwrap_err();
            assert_eq!(read_document(&path).err(), Some(whole), "{data:?}");
        }
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn the_local_hash_of_a_document_is_the_one_of_its_parts() {
        let dir = scratch("local-hash");
        let (stone_id, named_id) = (formal_id(b"stone"), formal_id(b"named"));
        let body = "x".repeat(200_000);
        std::fs::write(dir.join("documents/stone.descriptor"), "tags: s\n=== formal\nstone\n").unwrap();
        std::fs::write(dir.join("documents/a.descriptor"), format!("tags: a\n=== formal\n{body}{stone_id}\n")).unwrap();
        let paths: HashMap<&str, &str> = [
            (stone_id.as_str(), "documents/stone.descriptor"),
            (named_id.as_str(), "documents/a.descriptor"),
        ]
        .into();
        let part = |text: &[u8]| [&b"T"[..], &(text.len() as u64).to_be_bytes(), text].concat();
        let stone = Blake2b::<U32>::digest(part(b"stone"));
        let expected = Blake2b::<U32>::digest([part(body.as_bytes()), b"R".to_vec(), stone.to_vec()].concat());
        let got = local_hash(&named_id, &dir, &paths, &mut HashMap::new(), 0);
        assert_eq!(got, Some(expected.to_vec()));
        std::fs::remove_dir_all(dir).unwrap();
    }

    /// A new line after the id is a byte of the document (rule 3.13), so the document
    /// does not end with an id: it is one text, as for `to_parts` of `formal_parts.py`.
    #[test]
    fn a_new_line_after_the_id_is_a_part_of_the_document() {
        let dir = scratch("local-hash-line");
        let (stone_id, named_id) = (formal_id(b"stone"), formal_id(b"named"));
        std::fs::write(dir.join("documents/stone.descriptor"), "tags: s\n=== formal\nstone\n").unwrap();
        std::fs::write(dir.join("documents/a.descriptor"), format!("tags: a\n=== formal\nbody{stone_id}\n\n")).unwrap();
        let paths: HashMap<&str, &str> = [
            (stone_id.as_str(), "documents/stone.descriptor"),
            (named_id.as_str(), "documents/a.descriptor"),
        ]
        .into();
        let formal = format!("body{stone_id}\n");
        let expected = Blake2b::<U32>::digest(
            [&b"T"[..], &(formal.len() as u64).to_be_bytes(), formal.as_bytes()].concat(),
        );
        let got = local_hash(&named_id, &dir, &paths, &mut HashMap::new(), 0);
        assert_eq!(got, Some(expected.to_vec()));
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_document_that_is_only_an_id_has_no_text_part() {
        let dir = scratch("local-hash-id");
        let (stone_id, named_id) = (formal_id(b"stone"), formal_id(b"named"));
        std::fs::write(dir.join("documents/stone.descriptor"), "tags: s\n=== formal\nstone\n").unwrap();
        std::fs::write(dir.join("documents/a.descriptor"), format!("tags: a\n=== formal\n{stone_id}\n")).unwrap();
        let paths: HashMap<&str, &str> = [
            (stone_id.as_str(), "documents/stone.descriptor"),
            (named_id.as_str(), "documents/a.descriptor"),
        ]
        .into();
        let stone = Blake2b::<U32>::digest([&b"T"[..], &5u64.to_be_bytes(), b"stone"].concat());
        let expected = Blake2b::<U32>::digest([&b"R"[..], &stone].concat());
        let got = local_hash(&named_id, &dir, &paths, &mut HashMap::new(), 0);
        assert_eq!(got, Some(expected.to_vec()));
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn the_index_is_shared_until_a_file_changes() {
        let dir = scratch("shared");
        std::fs::write(dir.join("documents/a.descriptor"), "tags: a\n=== formal\nbytes\n").unwrap();
        let first = Descriptors::shared(&dir);
        assert!(Arc::ptr_eq(&first, &Descriptors::shared(&dir)));
        std::fs::write(dir.join("documents/a.descriptor"), "tags: a\n=== formal\nother bytes\n").unwrap();
        let second = Descriptors::shared(&dir);
        assert!(!Arc::ptr_eq(&first, &second));
        assert_eq!(second.files[0].formal.len(), 11);
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn the_two_pages_of_the_tui_read_one_index() {
        let root = repo_root();
        let page = crate::message_view::load_contract(&root);
        let model = ContractModel::load(Some(&root.join("contract")), Ok(SAMPLE.to_string()));
        assert!(Arc::ptr_eq(&page.descriptors, &model.descriptors));
    }

    #[test]
    fn the_second_algorithm_finds_a_file_too() {
        let files = descriptors();
        let file = &files.files[0];
        let sha_id = format!("{}:{}", sha256(b""), sha256(file.formal.text()));
        assert_eq!(files.find(&sha_id), Some(0));
        assert_eq!(files.find(&file.id), Some(0));
        assert_eq!(files.find(&format!("{}:{}", "0".repeat(64), "0".repeat(64))), None);
        assert_eq!(files.find("no-colon"), None);
    }

    /// The Python interpreter for the parity test, or `None`. `bibliography` needs only
    /// the standard library, so the system `python3` is enough. `NODO_TEST_PYTHON` names
    /// another one.
    fn python() -> Option<String> {
        let name = std::env::var("NODO_TEST_PYTHON").unwrap_or_else(|_| "python3".to_string());
        Command::new(&name).arg("--version").output().ok().filter(|o| o.status.success())?;
        Some(name)
    }

    #[test]
    fn the_closure_equals_the_bibliography_of_the_python_reader() {
        let Some(python) = python() else {
            eprintln!("python3 not found: the parity of the closure was not checked");
            return;
        };
        let files = descriptors();
        // Every file that names an id has a closure that is not empty. Take the ones with
        // the largest closures, and three that name another descriptor directly.
        let mut with_closure: Vec<(usize, usize)> = files
            .files
            .iter()
            .enumerate()
            .filter(|(_, f)| !f.is_document())
            .map(|(at, f)| (at, files.bibliography(&[f.formal.text()], false).unwrap().len()))
            .filter(|(_, n)| *n > 0)
            .collect();
        assert!(with_closure.len() >= 3, "the contract has descriptors with a closure");
        with_closure.sort_by_key(|(at, n)| (std::cmp::Reverse(*n), *at));
        let mut chosen: Vec<usize> = with_closure.iter().take(4).map(|(at, _)| *at).collect();
        chosen.extend(with_closure.iter().rev().take(3).map(|(at, _)| *at));
        chosen.sort();
        chosen.dedup();

        let script = r#"
import json, os, sys
sys.path.insert(0, sys.argv[1])
from src.utils import descriptor_file as d
root = os.path.join(sys.argv[1], "contract", "descriptors")
out = {}
for rel in sys.argv[2:]:
    formal = d.read(os.path.join(root, rel)).formal
    out[rel] = [list(e) for e in d.bibliography([formal], root, strict=False)]
print(json.dumps(out))
"#;
        let mut command = Command::new(&python);
        command.arg("-c").arg(script).arg(repo_root());
        for at in &chosen {
            command.arg(&files.files[*at].rel);
        }
        let output = command.output().expect("python runs");
        assert!(
            output.status.success(),
            "the Python reader failed: {}",
            String::from_utf8_lossy(&output.stderr)
        );
        let python_side: Value = serde_json::from_slice(&output.stdout).unwrap();
        for at in chosen {
            let file = &files.files[at];
            let rust_side: Vec<(String, String)> = files
                .bibliography(&[file.formal.text()], false)
                .unwrap()
                .into_iter()
                .map(|e| (e.id, files.files[e.file].rel.clone()))
                .collect();
            let expected: Vec<(String, String)> = python_side[&file.rel]
                .as_array()
                .unwrap()
                .iter()
                .map(|e| (e[0].as_str().unwrap().to_string(), e[1].as_str().unwrap().to_string()))
                .collect();
            assert_eq!(rust_side, expected, "the closure of {}", file.rel);
        }
    }

    #[test]
    fn a_closure_is_in_post_order_and_a_missing_id_is_strict() {
        let files = descriptors();
        let stranger = format!("k={}:{}\n", "1".repeat(64), "2".repeat(64));
        assert_eq!(
            files.bibliography(&[stranger.as_bytes()], true),
            Err(format!("{}:{}", "1".repeat(64), "2".repeat(64)))
        );
        assert_eq!(files.bibliography(&[stranger.as_bytes()], false), Ok(Vec::new()));
        for file in files.files.iter().filter(|f| !f.is_document()) {
            // A post-order: a file comes after each file that it names, and the documents
            // are in the closure.
            let closure = files.bibliography(&[file.formal.text()], false).unwrap();
            let place: HashMap<usize, usize> =
                closure.iter().enumerate().map(|(i, e)| (e.file, i)).collect();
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
    fn the_contract_folder_is_found_from_the_binary_and_the_override() {
        let root = repo_root();
        let nowhere = PathBuf::from("/nonexistent/ci/checkout");
        let contract = root.join("contract");
        let binary = root.join("src/commands/tui/target/release/tui");
        assert_eq!(locate_contract_dir(None, &root, None, None), Ok(contract.clone()));
        assert_eq!(locate_contract_dir(None, &nowhere, Some(binary), None), Ok(contract.clone()));
        assert_eq!(locate_contract_dir(None, &nowhere, None, Some(root.clone())), Ok(contract.clone()));
        // The explicit folder wins, and needs no index.
        let explicit = std::env::temp_dir();
        assert_eq!(locate_contract_dir(Some(explicit.clone()), &root, None, None), Ok(explicit));
        let looked = locate_contract_dir(Some(PathBuf::from("/nonexistent/x")), &nowhere, None, None)
            .unwrap_err();
        assert_eq!(looked[0], PathBuf::from("/nonexistent/x"));
        assert!(looked.contains(&nowhere.join("contract")));
    }

    #[test]
    fn the_proto_has_its_messages_fields_and_comments() {
        let doc = ProtoDoc::embedded().unwrap();
        let peer = doc.message("celaut.Peer").expect("celaut.Peer is in the proto");
        assert!(!peer.comment.is_empty(), "Peer has a comment");
        assert!(!peer.fields.is_empty());
        assert!(peer.fields.iter().any(|f| f.name == "payment_contracts" && f.repeated));
        let proto = std::fs::read_to_string(repo_root().join("contract/celaut.proto")).unwrap();
        for field in peer.fields.iter().filter(|f| !f.comment.is_empty()).take(3) {
            let first = field.comment.lines().next().unwrap();
            assert!(proto.contains(first), "the comment of {} is in the proto", field.name);
        }
        // A nested message has its full name and its holder lists it.
        let body = doc.message("celaut.Signed.Body").expect("a nested message");
        assert!(body.fields.iter().any(|f| f.name == "bibliography"));
        assert!(doc.message("celaut.Signed").unwrap().nested.contains(&"celaut.Signed.Body".to_string()));
        assert!(doc.top_level().all(|m| !m.full_name["celaut.".len()..].contains('.')));
        // Each message of the proto file is in the model.
        let declared = proto.lines().filter(|l| l.starts_with("message ")).count();
        assert!(doc.top_level().count() >= declared);
    }

    #[test]
    fn the_sample_of_the_real_command_is_read() {
        let offer = Offer::parse(SAMPLE).unwrap();
        assert_eq!(offer.announcement.fields.len(), 7);
        assert_eq!(offer.announcement.fields[0].name, "payment_contracts");
        assert_eq!(
            offer.services.iter().map(|l| l.name.as_str()).collect::<Vec<_>>(),
            SERVICES_ORDER
        );
        assert!(offer.announcement.signed);
        assert_eq!(offer.announcement.errors.len(), 1);
        assert_eq!(offer.unknown.len(), 1);
        assert_eq!(offer.unknown[0].place, "announcement.resources");
        assert_eq!(offer.unknown[0].reason.as_deref(), Some("the formal is empty"));
        assert!(!offer.unused.is_empty());
        // Log lines before the document do not matter. Another schema does.
        let noisy = format!("Generated a thing\n{}\n", SAMPLE.trim());
        assert_eq!(Offer::parse(&noisy).unwrap(), offer);
        assert!(Offer::parse(&SAMPLE.replace("\"schema\": 1", "\"schema\": 2")).unwrap_err().contains("schema 2"));
        assert!(Offer::parse("not json").is_err());
    }

    #[test]
    fn files_with_one_formal_have_one_state() {
        let dir = std::env::temp_dir().join(format!("nodo-contract-model-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let folder = dir.join("descriptors/policies");
        std::fs::create_dir_all(&folder).unwrap();
        for name in ["a", "b", "c"] {
            std::fs::write(folder.join(format!("{name}.descriptor")), "tags: x\n=== formal\nk=v\n").unwrap();
        }
        std::fs::write(folder.join("broken.descriptor"), "tags: x\n=== formal\n").unwrap();
        let id = formal_id(b"k=v");
        let json = format!(
            r#"{{"schema": {OFFER_SCHEMA}, "unused": [{{"id": "{id}", "file": "policies/a.descriptor"}}]}}"#
        );
        let model = ContractModel::load(Some(&dir), Ok(json));
        let states: Vec<State> = model.items.iter().filter(|i| i.file.is_some()).map(|i| i.state).collect();
        let _ = std::fs::remove_dir_all(&dir);
        // The broken file is a problem line and not a panic.
        assert!(model.problems.iter().any(|p| p.contains("broken.descriptor")), "{:?}", model.problems);
        assert_eq!(states, vec![State::NotUsed; 3]);
    }

    #[test]
    fn the_sample_joins_with_the_files_by_id() {
        let contract = repo_root().join("contract");
        let model = ContractModel::load(Some(&contract), Ok(SAMPLE.to_string()));
        let offer = model.offer.as_ref().expect("the sample is read");
        assert!(model.problems.is_empty(), "{:?}", model.problems);

        // The id that no file has is unknown, with the place that uses it.
        let unknown: Vec<&Item> = model.items.iter().filter(|i| i.state == State::Unknown).collect();
        assert_eq!(unknown.len(), 1, "one id, used by two lists");
        assert_eq!(unknown[0].uses.len(), 2);
        assert!(unknown.iter().all(|i| i.file.is_none()));
        assert!(offer.unknown.iter().all(|u| model.item(&u.id).map(|i| i.state) == Some(State::Unknown)));

        // Each id of a list is a used item with its file, and each use is kept.
        let settings = offer.services.iter().find(|l| l.name == "settings").unwrap();
        assert!(!settings.entries.is_empty());
        for entry in &settings.entries {
            let item = model.item(&entry.id).expect("the setting is an item");
            assert_eq!(item.state, State::Used);
            let file = model.file(item).expect("a used item has a file");
            assert_eq!(item.id, file.id);
            assert!(item.uses.iter().any(|u| u.place == "services.settings" && u.entry == *entry));
        }

        // An item is in one state only. A file is in one item only.
        let mut files = HashSet::new();
        for item in &model.items {
            if let Some(file) = item.file {
                assert!(files.insert(file), "{} is in two items", item.id);
            }
            // No top-level entry uses an item that is not used, or that only a nested id uses.
            if item.state == State::NotUsed {
                assert!(item.uses.is_empty() && !item.nested);
            }
            assert_eq!(item.uses.is_empty(), item.nested || item.state == State::NotUsed);
        }
        assert_eq!(files.len(), model.descriptors.files.len(), "each file is an item");
        let (used, not_used, unknown_count) = model.counts();
        assert_eq!(used + not_used, model.descriptors.files.len());
        assert_eq!(unknown_count, offer.unknown.len());

        // Both ways: a file is not used in the model if and only if the command lists it as
        // unused. The contract can grow after the sample was made: a file that the sample
        // does not know is skipped. A file that the sample knows is in `unused` or it is used.
        let unused_ids: HashSet<&str> = offer.unused.iter().map(|u| u.id.as_str()).collect();
        let known = |id: &str| SAMPLE.contains(id);
        let mut checked = 0;
        for item in model.items.iter().filter(|i| i.file.is_some()) {
            if !known(&item.id) {
                continue;
            }
            checked += 1;
            assert_eq!(
                item.state == State::NotUsed,
                unused_ids.contains(item.id.as_str()),
                "{}",
                model.file(item).unwrap().rel
            );
            if item.state != State::NotUsed {
                assert_eq!(item.state, State::Used);
            }
        }
        // Every used item has an entry, or its id is in the JSON.
        for item in model.items.iter().filter(|i| i.state == State::Used) {
            let file = model.file(item).unwrap();
            let named = algorithms().iter().any(|(typ, hash)| {
                offer.mentioned.contains(&format!("{typ}:{}", hash(file.formal.text())))
            });
            assert!(!item.uses.is_empty() || named, "{} is used and the JSON lacks it", file.rel);
        }
        assert!(checked > 100, "the sample knows most files: {checked}");
        // A used descriptor that no top-level entry names: the quantities of the values.
        for name in ["cpu", "memory", "disk"] {
            let file = model
                .descriptors
                .files
                .iter()
                .position(|f| f.rel.ends_with(&format!("quantities/resources/{name}.descriptor")))
                .expect("the quantity has a file");
            if !known(&model.descriptors.files[file].id) {
                continue;
            }
            let item = model.items.iter().find(|i| i.file == Some(file)).unwrap();
            assert_eq!((item.state, item.nested, item.uses.is_empty()), (State::Used, true, true), "{name}");
        }
        // A nested id with no file is unknown, and it has no top-level use.
        let extra = format!("{{\"id\": \"blake2b-256:{}\", \"where\": \"announcement.resources[0].value\"}}", "ab".repeat(32));
        let text = SAMPLE.replacen("\"unknown\": [", &format!("\"unknown\": [{extra},"), 1);
        assert_ne!(text, SAMPLE, "the sample has an unknown list");
        let model = ContractModel::load(Some(&contract), Ok(text));
        let nested: Vec<&Item> = model.items.iter().filter(|i| i.state == State::Unknown && i.nested).collect();
        assert_eq!(nested.len(), 1);
        assert!(nested[0].file.is_none() && nested[0].uses.is_empty());
        // The bibliography of the announcement resolves to files.
        let bibliography = model.announcement_bibliography();
        assert_eq!(bibliography.len(), offer.announcement.bibliography.len());
        // The entry of a resource holds the values of the node, so no file has its formal.
        // Each other entry has a file.
        let without_file = bibliography.iter().filter(|(_, file)| file.is_none()).count();
        assert!(without_file <= 1, "{bibliography:?}");
        assert!(bibliography.len() > without_file);
    }

    #[test]
    fn a_file_that_the_json_does_not_name_is_not_used() {
        let source = repo_root().join("contract");
        let dir = std::env::temp_dir().join(format!("nodo-contract-extra-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        copy_tree(&source, &dir);
        let extra = dir.join("descriptors/terms/promises/zz-extra-new.descriptor");
        std::fs::write(&extra, b"tags: extra\n\nText.\n=== formal\nkind=a-new-file-after-the-json\n").unwrap();
        let model = ContractModel::load(Some(&dir), Ok(SAMPLE.to_string()));
        let _ = std::fs::remove_dir_all(&dir);
        let at = model
            .descriptors
            .files
            .iter()
            .position(|f| f.rel.ends_with("zz-extra-new.descriptor"))
            .expect("the extra file is read");
        let item = model.items.iter().find(|i| i.file == Some(at)).unwrap();
        assert_eq!(item.state, State::NotListed);
        assert!(item.uses.is_empty());
    }

    fn copy_tree(from: &Path, to: &Path) {
        for entry in std::fs::read_dir(from).unwrap() {
            let entry = entry.unwrap();
            let target = to.join(entry.file_name());
            if entry.file_type().unwrap().is_dir() {
                std::fs::create_dir_all(&target).unwrap();
                copy_tree(&entry.path(), &target);
            } else {
                std::fs::copy(entry.path(), &target).unwrap();
            }
        }
    }

    #[test]
    fn a_failed_command_leaves_the_files_and_names_the_problem() {
        let contract = repo_root().join("contract");
        let model = ContractModel::load(Some(&contract), Err("cannot run `nodo offer --json`: x".into()));
        assert!(model.offer.is_none());
        assert_eq!(model.problems.len(), 1);
        // With no offer, the state of a file is not known: it is not shown as not used.
        assert_eq!(model.counts(), (0, 0, 0));
        assert!(model.items.iter().all(|i| i.state == State::NoOffer));
        assert_eq!(model.items.len(), model.descriptors.files.len());
        assert!(!model.proto.messages.is_empty());

        let model = ContractModel::load(None, Ok(SAMPLE.to_string()));
        assert!(model.problems.iter().any(|p| p.contains(CONTRACT_DIR_ENV)));
        // With no files, the ids of the code have no file.
        assert!(model.items.iter().all(|i| i.state == State::Unknown));
    }
}
