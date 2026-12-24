//! A descriptor file of a document (`contract/descriptors/documents/`), read in chunks.
//!
//! The formal of a document is the bytes of the document: some are tens of MB. This module
//! reads the file one chunk at a time. It keeps the digests, the number of lines, a mark
//! for each block of lines and the last bytes of the formal. A reader of the text reads
//! again only the lines that it shows.

use blake2::digest::consts::U32;
use blake2::{Blake2b, Digest};
use sha2::Sha256;
use std::fs::{File, Metadata};
use std::io::{self, BufRead, BufReader, Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::time::SystemTime;

/// The bytes that one read takes from the file.
const CHUNK: usize = 64 * 1024;
/// The lines between two marks.
const MARK_EVERY: usize = 256;
/// The last bytes of the formal that stay in memory: an id (129) and a newline.
const TAIL: usize = 130;
const MARKER: &[u8] = b"\n=== formal\n";

/// The formal of a document. The file holds its bytes, not memory.
#[derive(Debug, Clone)]
pub struct DocumentFormal {
    path: PathBuf,
    /// Where the formal starts in the file.
    start: u64,
    len: usize,
    tail: Vec<u8>,
    lines: usize,
    /// The offset in the formal of line `MARK_EVERY * at`.
    marks: Vec<u64>,
    modified: Option<SystemTime>,
    file_len: u64,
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

/// Calls `f` with the bytes `from..from + len` of the file, one chunk at a time.
fn each_chunk(file: &mut File, from: u64, len: u64, mut f: impl FnMut(&[u8])) -> io::Result<()> {
    file.seek(SeekFrom::Start(from))?;
    let mut chunk = vec![0; CHUNK];
    let mut left = len;
    while left > 0 {
        let size = left.min(CHUNK as u64) as usize;
        file.read_exact(&mut chunk[..size])?;
        f(&chunk[..size]);
        left -= size as u64;
    }
    Ok(())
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

fn modified(metadata: &Metadata) -> Option<SystemTime> {
    metadata.modified().ok()
}

/// Reads the file one time. An empty formal is not an error here: the caller checks it.
pub fn scan(path: &Path) -> Result<Scanned, ScanError> {
    let file = File::open(path)?;
    let metadata = file.metadata()?;
    scan_open(path, file, metadata.len(), modified(&metadata))
}

/// [`scan`] of an open file, with the length and the time that its metadata gave.
fn scan_open(
    path: &Path,
    mut file: File,
    file_len: u64,
    modified: Option<SystemTime>,
) -> Result<Scanned, ScanError> {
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
    let mut head = vec![0; at as usize];
    file.seek(SeekFrom::Start(0))?;
    file.read_exact(&mut head)?;

    // The formal ends before the last newline of the file. The marker can end the file.
    let start = at + MARKER.len() as u64;
    // A file that grew after its length was read can have the marker after that length.
    let len = file_len
        .checked_sub(start)
        .ok_or_else(|| io::Error::other("the file changed on disk"))?
        .saturating_sub(1);
    let mut blake2b = Blake2b::<U32>::new();
    let mut sha256 = Sha256::new();
    let mut tail: Vec<u8> = Vec::new();
    let mut marks = vec![0u64];
    let (mut offset, mut newlines, mut ends_line) = (0u64, 0usize, false);
    each_chunk(&mut file, start, len, |chunk| {
        blake2b.update(chunk);
        sha256.update(chunk);
        for (at, byte) in chunk.iter().enumerate() {
            if *byte == b'\n' {
                newlines += 1;
                if newlines % MARK_EVERY == 0 {
                    marks.push(offset + at as u64 + 1);
                }
            }
        }
        offset += chunk.len() as u64;
        ends_line = chunk.ends_with(b"\n");
        tail.extend_from_slice(&chunk[chunk.len().saturating_sub(TAIL)..]);
        tail.drain(..tail.len().saturating_sub(TAIL));
    })?;

    Ok(Scanned {
        head,
        formal: DocumentFormal {
            path: path.to_path_buf(),
            start,
            len: len as usize,
            tail,
            lines: newlines + usize::from(len > 0 && !ends_line),
            marks,
            modified,
            file_len,
        },
        blake2b: hex(&blake2b.finalize()),
        sha256: hex(&sha256.finalize()),
    })
}

impl DocumentFormal {
    /// The number of bytes of the formal.
    pub fn len(&self) -> usize {
        self.len
    }

    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    /// The number of lines, as a reader counts them.
    pub fn lines(&self) -> usize {
        self.lines
    }

    /// The last bytes of the formal: enough for the id of the stone (rule 3.13).
    pub fn tail(&self) -> &[u8] {
        &self.tail
    }

    /// The file, if it is the one that was scanned.
    fn open(&self) -> io::Result<File> {
        let file = File::open(&self.path)?;
        let metadata = file.metadata()?;
        if metadata.len() != self.file_len || modified(&metadata) != self.modified {
            return Err(io::Error::other("the file changed on disk"));
        }
        Ok(file)
    }

    /// Calls `f` with the first `len` bytes of the formal, one chunk at a time.
    pub fn each_chunk(&self, len: usize, f: impl FnMut(&[u8])) -> io::Result<()> {
        each_chunk(&mut self.open()?, self.start, len.min(self.len) as u64, f)
    }

    /// The lines `first..first + count`, without their newline. A line keeps at most `cap`
    /// bytes: the rest is read and dropped.
    pub fn window(&self, first: usize, count: usize, cap: usize) -> io::Result<Vec<Vec<u8>>> {
        let count = count.min(self.lines.saturating_sub(first));
        if count == 0 {
            return Ok(Vec::new());
        }
        let mark = (first / MARK_EVERY).min(self.marks.len() - 1);
        let mut file = self.open()?;
        file.seek(SeekFrom::Start(self.start + self.marks[mark]))?;
        let mut reader = BufReader::new(file.take(self.len as u64 - self.marks[mark]));
        let mut skip = first - mark * MARK_EVERY;
        let mut out = Vec::with_capacity(count);
        let mut line = Vec::new();
        while out.len() < count {
            let buffer = reader.fill_buf()?;
            if buffer.is_empty() {
                // The last line has no newline.
                out.push(std::mem::take(&mut line));
                break;
            }
            let newline = buffer.iter().position(|byte| *byte == b'\n');
            let part = &buffer[..newline.unwrap_or(buffer.len())];
            if skip == 0 {
                let room = cap.saturating_sub(line.len());
                line.extend_from_slice(&part[..part.len().min(room)]);
            }
            let used = part.len() + usize::from(newline.is_some());
            reader.consume(used);
            if newline.is_some() {
                if skip == 0 {
                    out.push(std::mem::take(&mut line));
                } else {
                    skip -= 1;
                }
            }
        }
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn file_with(name: &str, formal: &[u8]) -> PathBuf {
        let path =
            std::env::temp_dir().join(format!("nodo-document-{name}-{}", std::process::id()));
        std::fs::write(
            &path,
            [b"tags: t\n\nprose\n=== formal\n", formal, b"\n"].concat(),
        )
        .unwrap();
        path
    }

    /// The lines of a formal that is in memory, as a reader counts them.
    fn whole_lines(formal: &[u8]) -> Vec<Vec<u8>> {
        if formal.is_empty() {
            return Vec::new();
        }
        let body = formal.strip_suffix(b"\n").unwrap_or(formal);
        body.split(|byte| *byte == b'\n')
            .map(<[u8]>::to_vec)
            .collect()
    }

    #[test]
    fn a_scan_and_its_windows_equal_the_whole_read() {
        let mut many = Vec::new();
        for at in 0..3 * MARK_EVERY + 7 {
            many.extend_from_slice(format!("line {at}\n").as_bytes());
        }
        // A line longer than a chunk, the marker inside the formal, and empty lines.
        let long = [&vec![b'x'; CHUNK + 5][..], b"\n=== formal\n\n\nend"].concat();
        for (at, formal) in [&b"a"[..], b"a\n", b"a\n\nb", b"\n", &many, &long]
            .iter()
            .enumerate()
        {
            let path = file_with(&format!("scan{at}"), formal);
            let scanned = scan(&path).unwrap();
            let document = &scanned.formal;
            let expected = whole_lines(formal);
            assert_eq!(scanned.head, b"tags: t\n\nprose");
            assert_eq!(document.len(), formal.len());
            assert_eq!(document.lines(), expected.len());
            assert_eq!(scanned.blake2b, hex(&Blake2b::<U32>::digest(formal)));
            assert_eq!(scanned.sha256, hex(&Sha256::digest(formal)));
            assert_eq!(
                document.tail(),
                &formal[formal.len().saturating_sub(TAIL)..]
            );
            assert!(document.tail.capacity() < 4 * CHUNK);
            for first in [
                0,
                1,
                2,
                MARK_EVERY - 1,
                MARK_EVERY,
                2 * MARK_EVERY + 3,
                expected.len(),
            ] {
                let window = document.window(first, 5, usize::MAX).unwrap();
                let wanted: Vec<_> = expected.iter().skip(first).take(5).cloned().collect();
                assert_eq!(window, wanted, "case {at}, line {first}");
            }
            let mut read = Vec::new();
            document
                .each_chunk(usize::MAX, |chunk| read.extend_from_slice(chunk))
                .unwrap();
            assert_eq!(&read, formal);
            std::fs::remove_file(path).unwrap();
        }
    }

    #[test]
    fn a_file_that_grew_after_its_length_was_read_is_an_error() {
        let path = file_with("grown", b"x");
        // The length of the file before its formal was written.
        let error = scan_open(&path, File::open(&path).unwrap(), 8, None).err();
        let Some(ScanError::Read(error)) = error else {
            panic!("the scan did not fail")
        };
        assert!(error.to_string().contains("changed"), "{error}");
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn a_window_keeps_the_start_of_a_long_line_and_sees_a_changed_file() {
        let path = file_with("cap", &[&vec![b'y'; 3 * CHUNK][..], b"\nz"].concat());
        let document = scan(&path).unwrap().formal;
        assert_eq!(
            document.window(0, 2, 10).unwrap(),
            vec![vec![b'y'; 10], b"z".to_vec()]
        );
        std::fs::write(&path, b"tags: t\n=== formal\nshort\n").unwrap();
        assert!(document
            .window(0, 1, 10)
            .unwrap_err()
            .to_string()
            .contains("changed"));
        std::fs::remove_file(path).unwrap();
    }
}
