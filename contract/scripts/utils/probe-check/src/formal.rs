//! How to cut a formal into terms (rules 3.1, 3.11, 3.13 and 3.14 of
//! `contract/descriptors/REASON.md`).
//!
//! A formal is lines `key=value`. The key and the value are cut into runs of ASCII letters,
//! digits and `_`. Each run, or each chain of runs joined by `.`, is one term:
//!
//! - an **id**: `<type>:<digest>`, two runs of 64 digits of base 16 with `:` between them;
//! - a **number**: only digits, `0x` and digits of base 16, or a run of 16 digits of base 16
//!   or more (a digest, or a value that identifies a thing with no name);
//! - a **word**: only letters, in lowercase, or with a capital first letter;
//! - a **name**: any other run (`CMainParams`, `PCI_VENDOR_ID`, `x86`, `EDX`), or a chain
//!   (`Quantity.descriptor`).
//!
//! Other characters (spaces, `-`, `,`, `=`, brackets, bytes that are not ASCII) only
//! separate terms. The value of the line `name` is not cut: it is a label, and it
//! defines nothing (rule 3.3). In the line `refs` (rule 3.13), the public names are
//! defined by the line itself; only the ids are terms.

use std::collections::HashSet;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Kind {
    /// A word, in lowercase.
    Word(String),
    /// A name, cut into the parts of the chain.
    Name(Vec<String>),
    Number,
    Id,
    /// A line that is not `key=value`.
    BadLine,
}

#[derive(Debug, Clone)]
pub struct Term {
    pub kind: Kind,
    /// The text of the term as the formal has it.
    pub text: String,
    /// The number of the line of the formal, from 1.
    pub line: usize,
    pub key: String,
    /// True for a term of the key of the line, false for a term of the value.
    pub in_key: bool,
}

pub struct Formal {
    pub terms: Vec<Term>,
    /// The keys of the lines, in order (one entry for each line `key=value`).
    pub keys: Vec<String>,
    /// The id that the line `class=` names, if it has one.
    pub class: Option<String>,
    /// The names that the line `refs` defines, and their parts.
    pub defined: HashSet<String>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Class {
    Number,
    Word(String),
    Name,
}

fn is_word_byte(b: u8) -> bool {
    b.is_ascii_alphanumeric() || b == b'_'
}

fn is_hex(b: u8) -> bool {
    matches!(b, b'0'..=b'9' | b'a'..=b'f')
}

pub fn classify(part: &str) -> Class {
    let b = part.as_bytes();
    if b.iter().all(|c| c.is_ascii_digit()) {
        return Class::Number;
    }
    if b.len() > 2
        && (b.starts_with(b"0x") || b.starts_with(b"0X"))
        && b[2..].iter().all(|c| c.is_ascii_hexdigit())
    {
        return Class::Number;
    }
    if b.len() >= 16 && b.iter().all(|&c| is_hex(c)) {
        return Class::Number;
    }
    if b.iter().all(|c| c.is_ascii_alphabetic()) {
        let lower = b.iter().all(|c| c.is_ascii_lowercase());
        let capital = b[0].is_ascii_uppercase() && b[1..].iter().all(|c| c.is_ascii_lowercase());
        if lower || capital || b.len() == 1 {
            return Class::Word(part.to_ascii_lowercase());
        }
    }
    Class::Name
}

enum Tok {
    Id(String),
    Chain(Vec<String>),
}

/// The ids and the chains of a text, in order, with the bytes that are not terms removed.
fn scan(text: &[u8]) -> Vec<Tok> {
    let n = text.len();
    let run = |i: usize| {
        let mut j = i;
        while j < n && is_word_byte(text[j]) {
            j += 1;
        }
        j
    };
    let mut out = Vec::new();
    let mut i = 0;
    while i < n {
        if !is_word_byte(text[i]) {
            // A possessive ('s) is not a word of its own.
            if text[i] == b'\''
                && i + 1 < n
                && text[i + 1] == b's'
                && !(i + 2 < n && is_word_byte(text[i + 2]))
            {
                i += 2;
            } else {
                i += 1;
            }
            continue;
        }
        let j = run(i);
        if j - i == 64 && text[i..j].iter().all(|&c| is_hex(c)) && j < n && text[j] == b':' {
            let k = run(j + 1);
            if k - (j + 1) == 64 && text[j + 1..k].iter().all(|&c| is_hex(c)) {
                out.push(Tok::Id(String::from_utf8_lossy(&text[i..k]).into_owned()));
                i = k;
                continue;
            }
        }
        let mut parts = vec![String::from_utf8_lossy(&text[i..j]).into_owned()];
        let mut end = j;
        while end + 1 < n && text[end] == b'.' && is_word_byte(text[end + 1]) {
            let k = run(end + 1);
            parts.push(String::from_utf8_lossy(&text[end + 1..k]).into_owned());
            end = k;
        }
        out.push(Tok::Chain(parts));
        i = end;
    }
    out
}

fn push_chain(out: &mut Vec<Term>, parts: Vec<String>, line: usize, key: &str, in_key: bool) {
    let text = parts.join(".");
    let kind = if parts.len() == 1 {
        match classify(&parts[0]) {
            Class::Number => Kind::Number,
            Class::Word(w) => Kind::Word(w),
            Class::Name => Kind::Name(parts),
        }
    } else if parts.iter().all(|p| classify(p) == Class::Number) {
        Kind::Number
    } else {
        Kind::Name(parts)
    };
    out.push(Term {
        kind,
        text,
        line,
        key: key.to_string(),
        in_key,
    });
}

pub fn parse(formal: &[u8]) -> Formal {
    let mut terms = Vec::new();
    let mut defined = HashSet::new();
    let mut keys = Vec::new();
    let mut class = None;
    for (n, raw) in formal.split(|&b| b == b'\n').enumerate() {
        let line = n + 1;
        let Some(eq) = raw.iter().position(|&b| b == b'=') else {
            terms.push(Term {
                kind: Kind::BadLine,
                text: String::from_utf8_lossy(raw).into_owned(),
                line,
                key: String::new(),
                in_key: false,
            });
            continue;
        };
        let (key_bytes, value) = (&raw[..eq], &raw[eq + 1..]);
        let key = String::from_utf8_lossy(key_bytes).into_owned();
        keys.push(key.clone());
        // The key: each part of it is one term.
        for tok in scan(key_bytes) {
            if let Tok::Chain(parts) = tok {
                for p in parts
                    .iter()
                    .flat_map(|p| p.split('_'))
                    .filter(|p| !p.is_empty())
                {
                    push_chain(&mut terms, vec![p.to_string()], line, &key, true);
                }
            }
        }
        if key == "name" {
            continue;
        }
        if key == "refs" {
            for entry in String::from_utf8_lossy(value).split(';') {
                let entry = entry.trim();
                let (name, ids) = match entry.rfind(" is ") {
                    Some(at) => (&entry[..at], &entry[at + 4..]),
                    None => ("", entry),
                };
                if !name.is_empty() {
                    defined.insert(name.to_string());
                }
                for tok in scan(name.as_bytes()) {
                    if let Tok::Chain(parts) = tok {
                        defined.extend(parts);
                    }
                }
                for tok in scan(ids.as_bytes()) {
                    if let Tok::Id(id) = tok {
                        terms.push(Term {
                            kind: Kind::Id,
                            text: id,
                            line,
                            key: key.clone(),
                            in_key: false,
                        });
                    }
                }
            }
            continue;
        }
        for tok in scan(value) {
            match tok {
                Tok::Id(id) => {
                    if key == "class" && class.is_none() {
                        class = Some(id.clone());
                    }
                    terms.push(Term {
                        kind: Kind::Id,
                        text: id,
                        line,
                        key: key.clone(),
                        in_key: false,
                    });
                }
                Tok::Chain(parts) => push_chain(&mut terms, parts, line, &key, false),
            }
        }
    }
    Formal {
        terms,
        keys,
        class,
        defined,
    }
}

/// The base forms that a word can have: the word itself, then the word with an ending of
/// the grammar removed (`bits`, `ordered`, `sorting`, `larger`, `mostly`).
pub fn base_forms(w: &str) -> Vec<String> {
    let mut out = vec![w.to_string()];
    let mut add = |s: String| {
        if s.len() >= 2 && !out.contains(&s) {
            out.push(s);
        }
    };
    let undouble = |s: &str| -> Option<String> {
        let b = s.as_bytes();
        (b.len() >= 3 && b[b.len() - 1] == b[b.len() - 2]).then(|| s[..s.len() - 1].to_string())
    };
    if let Some(s) = w.strip_suffix("ies") {
        add(format!("{}y", s));
    }
    for suffix in ["es", "s"] {
        if let Some(s) = w.strip_suffix(suffix) {
            if !s.ends_with('s') || suffix == "es" {
                add(s.to_string());
            }
        }
    }
    for suffix in ["ing", "ed", "er", "est", "ly"] {
        if let Some(s) = w.strip_suffix(suffix) {
            add(s.to_string());
            add(format!("{}e", s));
            if let Some(u) = undouble(s) {
                add(u);
            }
        }
    }
    if let Some(s) = w.strip_suffix('d') {
        add(s.to_string());
    }
    if let Some(s) = w.strip_suffix("ier").or_else(|| w.strip_suffix("ied")) {
        add(format!("{}y", s));
    }
    out
}
