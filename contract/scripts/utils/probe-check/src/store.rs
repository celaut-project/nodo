//! The descriptor files of a folder (see `contract/descriptors/REASON.md`, section 2).
//!
//! A file holds one `celaut.Descriptor`: a `tags:` line, the prose, and the formal after the
//! first line `=== formal`. The formal is the bytes after that line, up to the end of the
//! file, without the last newline. Only these bytes give the id of the descriptor.

use crate::blake2b;
use std::borrow::Cow;
use std::collections::HashMap;
use std::fs::{self, File};
use std::io::{self, Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

pub const SUFFIX: &str = ".descriptor";
const MARKER: &[u8] = b"\n=== formal\n";
/// A folder with this name holds documents (rule 3.13).
pub const DOCUMENTS: &str = "documents";
/// The bytes that one read takes from the file of a document.
const CHUNK: usize = 64 * 1024;

pub struct Entry {
    pub id: String,
    /// The path relative to the folder, with `/`.
    pub path: String,
    formal: Formal,
    pub is_document: bool,
}

/// The formal of an entry. The bytes of a document stay in its file.
enum Formal {
    Held(Vec<u8>),
    File { path: PathBuf, start: u64, len: u64 },
}

impl Entry {
    /// The bytes of the formal. For a document it reads the file.
    pub fn bytes(&self) -> io::Result<Cow<'_, [u8]>> {
        match &self.formal {
            Formal::Held(bytes) => Ok(Cow::Borrowed(bytes)),
            Formal::File { path, start, len } => {
                let mut bytes = vec![0; *len as usize];
                let mut file = File::open(path)?;
                file.seek(SeekFrom::Start(*start))?;
                file.read_exact(&mut bytes)?;
                Ok(Cow::Owned(bytes))
            }
        }
    }

    /// The text of a formal of `key=value` lines. A document has none.
    pub fn text(&self) -> &[u8] {
        match &self.formal {
            Formal::Held(bytes) => bytes,
            Formal::File { .. } => &[],
        }
    }

    /// True if the formal has one of `needles`. A document is read one chunk at a time.
    pub fn contains_any(&self, needles: &[&[u8]]) -> io::Result<bool> {
        let has = |bytes: &[u8]| {
            needles
                .iter()
                .any(|n| !n.is_empty() && bytes.windows(n.len()).any(|w| w == *n))
        };
        let (path, start, len) = match &self.formal {
            Formal::Held(bytes) => return Ok(has(bytes)),
            Formal::File { path, start, len } => (path, *start, *len),
        };
        // The end of a chunk stays for the next one: a needle can cross two chunks.
        let overlap = needles.iter().map(|n| n.len()).max().unwrap_or(0);
        let mut file = File::open(path)?;
        file.seek(SeekFrom::Start(start))?;
        let mut file = file.take(len);
        let mut window = Vec::new();
        let mut chunk = vec![0; CHUNK];
        loop {
            let read = file.read(&mut chunk)?;
            if read == 0 {
                return Ok(false);
            }
            window.extend_from_slice(&chunk[..read]);
            if has(&window) {
                return Ok(true);
            }
            window.drain(..window.len().saturating_sub(overlap));
        }
    }
}

#[derive(Default)]
pub struct Store {
    pub entries: Vec<Entry>,
    by_id: HashMap<String, usize>,
    /// The files that are not a descriptor, with the reason.
    pub skipped: Vec<(String, String)>,
}

/// The formal of the bytes of a descriptor file.
pub fn parse(data: &[u8]) -> Result<Vec<u8>, String> {
    if !data.ends_with(b"\n") {
        return Err("the file must end with a newline".into());
    }
    if !data.starts_with(b"tags:") {
        return Err("the first line must start with 'tags:'".into());
    }
    let at = data
        .windows(MARKER.len())
        .position(|w| w == MARKER)
        .ok_or("the file has no line '=== formal'")?;
    let start = at + MARKER.len();
    let formal = &data[start..start.max(data.len() - 1)];
    if formal.is_empty() {
        return Err("the formal is empty".into());
    }
    Ok(formal.to_vec())
}

/// The id and the place of the formal of the file of a document. The inner error is the
/// reason why the file is not a descriptor, as `parse` gives it.
fn scan(path: &Path) -> io::Result<Result<(String, Formal), String>> {
    let file = File::open(path)?;
    let file_len = file.metadata()?.len();
    scan_open(path, file, file_len)
}

/// [`scan`] of an open file, with the length that its metadata gave.
fn scan_open(
    path: &Path,
    mut file: File,
    file_len: u64,
) -> io::Result<Result<(String, Formal), String>> {
    let mut last = [0u8];
    if file_len > 0 {
        file.seek(SeekFrom::Start(file_len - 1))?;
        file.read_exact(&mut last)?;
    }
    if last != *b"\n" {
        return Ok(Err("the file must end with a newline".into()));
    }
    let mut first = [0u8; 5];
    file.seek(SeekFrom::Start(0))?;
    if file_len < 5 || file.read_exact(&mut first).is_err() || &first != b"tags:" {
        return Ok(Err("the first line must start with 'tags:'".into()));
    }
    // Find the marker: keep the end of each chunk for the next one.
    file.seek(SeekFrom::Start(0))?;
    let mut window: Vec<u8> = Vec::new();
    let mut chunk = vec![0; CHUNK];
    let mut base = 0u64;
    let start = loop {
        let read = file.read(&mut chunk)?;
        if read == 0 {
            return Ok(Err("the file has no line '=== formal'".into()));
        }
        window.extend_from_slice(&chunk[..read]);
        if let Some(at) = window.windows(MARKER.len()).position(|w| w == MARKER) {
            break base + (at + MARKER.len()) as u64;
        }
        let keep = window.len().min(MARKER.len() - 1);
        base += (window.len() - keep) as u64;
        window.drain(..window.len() - keep);
    };
    // The formal ends before the last newline of the file.
    // A file that grew after its length was read can have the marker after that length.
    let len = file_len
        .checked_sub(start)
        .ok_or_else(|| io::Error::other("the file changed on disk"))?
        .saturating_sub(1);
    if len == 0 {
        return Ok(Err("the formal is empty".into()));
    }
    file.seek(SeekFrom::Start(start))?;
    let mut hasher = blake2b::Hasher::default();
    let mut left = len;
    while left > 0 {
        let size = left.min(CHUNK as u64) as usize;
        file.read_exact(&mut chunk[..size])?;
        hasher.update(&chunk[..size]);
        left -= size as u64;
    }
    let id = format!("{}:{}", blake2b::HASH_TYPE, blake2b::hex(&hasher.finish()));
    let formal = Formal::File {
        path: path.to_path_buf(),
        start,
        len,
    };
    Ok(Ok((id, formal)))
}

fn walk(dir: &Path, out: &mut Vec<PathBuf>) -> std::io::Result<()> {
    let mut names: Vec<_> = fs::read_dir(dir)?.collect::<Result<_, _>>()?;
    names.sort_by_key(|e| e.file_name());
    for e in names {
        let p = e.path();
        if p.is_dir() {
            walk(&p, out)?;
        } else if p.to_string_lossy().ends_with(SUFFIX) {
            out.push(p);
        }
    }
    Ok(())
}

impl Store {
    pub fn load(dir: &Path) -> Result<Store, String> {
        let mut files = Vec::new();
        walk(dir, &mut files)
            .map_err(|e| format!("cannot read the folder {}: {}", dir.display(), e))?;
        let mut s = Store::default();
        for p in files {
            let rel = p.strip_prefix(dir).unwrap_or(&p);
            let path = rel
                .components()
                .map(|c| c.as_os_str().to_string_lossy().into_owned())
                .collect::<Vec<_>>()
                .join("/");
            let is_document = path.split('/').next() == Some(DOCUMENTS);
            let cannot = |e: io::Error| format!("cannot read {}: {}", p.display(), e);
            let read = if is_document {
                scan(&p).map_err(cannot)?
            } else {
                let data = fs::read(&p).map_err(cannot)?;
                parse(&data).map(|formal| (blake2b::id(&formal), Formal::Held(formal)))
            };
            match read {
                Ok((id, formal)) => s.insert(id, path, formal, is_document),
                Err(why) => s.skipped.push((path, why)),
            }
        }
        Ok(s)
    }

    /// Add a descriptor with a given id. `load` uses it with the id of the bytes; a test can
    /// use it with an id that no bytes give, to make a cycle (no real cycle of hashes exists).
    pub fn add(&mut self, id: String, path: String, formal: Vec<u8>, is_document: bool) {
        self.insert(id, path, Formal::Held(formal), is_document);
    }

    fn insert(&mut self, id: String, path: String, formal: Formal, is_document: bool) {
        // The same formal in two files is one descriptor: the first file wins.
        self.by_id.entry(id.clone()).or_insert(self.entries.len());
        self.entries.push(Entry {
            id,
            path,
            formal,
            is_document,
        });
    }

    pub fn get(&self, id: &str) -> Option<&Entry> {
        self.by_id.get(id).map(|&i| &self.entries[i])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_file_that_grew_after_its_length_was_read_is_an_error() {
        let path = std::env::temp_dir().join(format!("probe-check-grown-{}", std::process::id()));
        fs::write(&path, "tags: t\n=== formal\nx\n").unwrap();
        // The length of the file before its formal was written.
        let error = scan_open(&path, File::open(&path).unwrap(), 8).err();
        let error = error.expect("the scan did not fail");
        assert!(error.to_string().contains("changed"), "{error}");
        fs::remove_file(path).unwrap();
    }
}
