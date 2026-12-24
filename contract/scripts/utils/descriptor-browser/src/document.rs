//! A descriptor file of a document (`documents/`), read in chunks.
//!
//! The formal of a document is the bytes of the document: some are tens of MB. The browser
//! shows its start and its end only, so memory holds the digests, the length, the start and
//! the last bytes. It is a smaller copy of `document.rs` of the TUI.

use blake2::digest::consts::U32;
use blake2::{Blake2b, Digest};
use sha2::Sha256;
use std::fs::File;
use std::io::{self, Read, Seek, SeekFrom};
use std::path::Path;

/// The bytes that one read takes from the file.
const CHUNK: usize = 64 * 1024;
/// The first bytes of the formal that stay in memory: the preview and the filter.
pub const HEAD: usize = 4096;
/// The last bytes of the formal that stay in memory: an id (129) and a newline.
const TAIL: usize = 130;
const MARKER: &[u8] = b"\n=== formal\n";

/// The parts of the formal of a document that are in memory.
#[derive(Debug, Clone)]
pub struct DocumentFormal {
    pub len: usize,
    /// The first [`HEAD`] bytes.
    pub head: Vec<u8>,
    pub tail: Vec<u8>,
}

/// What one read of a document file gives.
pub struct Scanned {
    /// The bytes before the line `=== formal`: the tags and the prose.
    pub head: Vec<u8>,
    pub formal: DocumentFormal,
    /// Lowercase hexadecimal.
    pub blake2b: String,
    pub sha256: String,
}

/// Why a file cannot be scanned. The order of the checks is the one of `parse_descriptor`.
#[derive(Debug)]
pub enum ScanError {
    Read(io::Error),
    NoNewline,
    NoTags,
    NoMarker,
}

impl From<io::Error> for ScanError {
    fn from(error: io::Error) -> Self {
        ScanError::Read(error)
    }
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

/// Where the first `MARKER` of the file is.
fn find_marker(file: &mut File) -> io::Result<Option<u64>> {
    file.seek(SeekFrom::Start(0))?;
    let mut window: Vec<u8> = Vec::new();
    let mut chunk = vec![0; CHUNK];
    // The offset in the file of the first byte of `window`.
    let mut base = 0u64;
    loop {
        let read = file.read(&mut chunk)?;
        if read == 0 {
            return Ok(None);
        }
        window.extend_from_slice(&chunk[..read]);
        if let Some(at) = window.windows(MARKER.len()).position(|w| w == MARKER) {
            return Ok(Some(base + at as u64));
        }
        let keep = window.len().min(MARKER.len() - 1);
        base += (window.len() - keep) as u64;
        window.drain(..window.len() - keep);
    }
}

/// Reads the file one time. An empty formal is not an error here: the caller checks it.
pub fn scan(path: &Path) -> Result<Scanned, ScanError> {
    let file = File::open(path)?;
    let file_len = file.metadata()?.len();
    scan_open(file, file_len)
}

/// [`scan`] of an open file, with the length that its metadata gave.
fn scan_open(mut file: File, file_len: u64) -> Result<Scanned, ScanError> {
    let mut last = [0u8];
    if file_len > 0 {
        file.seek(SeekFrom::Start(file_len - 1))?;
        file.read_exact(&mut last)?;
    }
    if last != *b"\n" {
        return Err(ScanError::NoNewline);
    }
    let mut first = [0u8; 5];
    file.seek(SeekFrom::Start(0))?;
    if file_len < 5 || file.read_exact(&mut first).is_err() || &first != b"tags:" {
        return Err(ScanError::NoTags);
    }
    let Some(at) = find_marker(&mut file)? else {
        return Err(ScanError::NoMarker);
    };
    let mut before = vec![0; at as usize];
    file.seek(SeekFrom::Start(0))?;
    file.read_exact(&mut before)?;

    // The formal ends before the last newline of the file. The marker can end the file.
    let start = at + MARKER.len() as u64;
    // A file that grew after its length was read can have the marker after that length.
    let len = file_len
        .checked_sub(start)
        .ok_or_else(|| io::Error::other("the file changed on disk"))?
        .saturating_sub(1);
    file.seek(SeekFrom::Start(start))?;
    let mut blake2b = Blake2b::<U32>::new();
    let mut sha256 = Sha256::new();
    let (mut head, mut tail) = (Vec::new(), Vec::new());
    let mut chunk = vec![0; CHUNK];
    let mut left = len;
    while left > 0 {
        let size = left.min(CHUNK as u64) as usize;
        file.read_exact(&mut chunk[..size])?;
        let chunk = &chunk[..size];
        blake2b.update(chunk);
        sha256.update(chunk);
        head.extend_from_slice(&chunk[..size.min(HEAD - head.len())]);
        tail.extend_from_slice(&chunk[size.saturating_sub(TAIL)..]);
        tail.drain(..tail.len().saturating_sub(TAIL));
        left -= size as u64;
    }

    Ok(Scanned {
        head: before,
        formal: DocumentFormal {
            len: len as usize,
            head,
            tail,
        },
        blake2b: hex(&blake2b.finalize()),
        sha256: hex(&sha256.finalize()),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_file_that_grew_after_its_length_was_read_is_an_error() {
        let path = std::env::temp_dir().join(format!(
            "descriptor-browser-grown-{}",
            std::process::id()
        ));
        std::fs::write(&path, "tags: t\n=== formal\nx\n").unwrap();
        // The length of the file before its formal was written.
        let error = scan_open(File::open(&path).unwrap(), 8).err();
        let Some(ScanError::Read(error)) = error else {
            panic!("the scan did not fail")
        };
        assert!(error.to_string().contains("changed"), "{error}");
        std::fs::remove_file(path).unwrap();
    }
}
