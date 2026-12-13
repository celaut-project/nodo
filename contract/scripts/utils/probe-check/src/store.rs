//! The descriptor files of a folder (see `contract/descriptors/REASON.md`, section 2).
//!
//! A file holds one `celaut.Descriptor`: a `tags:` line, the prose, and the formal after the
//! first line `=== formal`. The formal is the bytes after that line, up to the end of the
//! file, without the last newline. Only these bytes give the id of the descriptor.

use crate::blake2b;
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

pub const SUFFIX: &str = ".descriptor";
const MARKER: &[u8] = b"\n=== formal\n";
/// A folder with this name holds documents (rule 3.13).
pub const DOCUMENTS: &str = "documents";

pub struct Entry {
    pub id: String,
    /// The path relative to the folder, with `/`.
    pub path: String,
    pub formal: Vec<u8>,
    pub is_document: bool,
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
    let formal = &data[at + MARKER.len()..data.len() - 1];
    if formal.is_empty() {
        return Err("the formal is empty".into());
    }
    Ok(formal.to_vec())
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
            let data = fs::read(&p).map_err(|e| format!("cannot read {}: {}", p.display(), e))?;
            match parse(&data) {
                Ok(formal) => {
                    let id = blake2b::id(&formal);
                    let is_document = path.split('/').next() == Some(DOCUMENTS);
                    s.add(id, path, formal, is_document);
                }
                Err(why) => s.skipped.push((path, why)),
            }
        }
        Ok(s)
    }

    /// Add a descriptor with a given id. `load` uses it with the id of the bytes; a test can
    /// use it with an id that no bytes give, to make a cycle (no real cycle of hashes exists).
    pub fn add(&mut self, id: String, path: String, formal: Vec<u8>, is_document: bool) {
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
