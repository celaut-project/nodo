//! The names that a schema file (`celaut.proto`) defines: message, enum, service, RPC and
//! oneof names, and the names of fields and of enum values. The words of the comments and
//! the keywords (`message`, `repeated`, `string`) are not names that the schema defines.

use std::collections::HashSet;

enum Tok {
    Ident(String),
    Number,
    Punct(u8),
}

/// The tokens of the file, without the comments; a string literal is one `Number`.
fn tokens(data: &[u8]) -> Vec<Tok> {
    let n = data.len();
    let mut out = Vec::new();
    let mut i = 0;
    while i < n {
        let c = data[i];
        if c == b'/' && i + 1 < n && data[i + 1] == b'/' {
            while i < n && data[i] != b'\n' {
                i += 1;
            }
        } else if c == b'/' && i + 1 < n && data[i + 1] == b'*' {
            i += 2;
            while i + 1 < n && !(data[i] == b'*' && data[i + 1] == b'/') {
                i += 1;
            }
            i += 2;
        } else if c == b'"' || c == b'\'' {
            i += 1;
            while i < n && data[i] != c {
                i += if data[i] == b'\\' { 2 } else { 1 };
            }
            i += 1;
            out.push(Tok::Number);
        } else if c.is_ascii_alphabetic() || c == b'_' {
            let s = i;
            while i < n && (data[i].is_ascii_alphanumeric() || data[i] == b'_') {
                i += 1;
            }
            out.push(Tok::Ident(
                String::from_utf8_lossy(&data[s..i]).into_owned(),
            ));
        } else if c.is_ascii_digit() {
            while i < n && (data[i].is_ascii_alphanumeric() || data[i] == b'.') {
                i += 1;
            }
            out.push(Tok::Number);
        } else {
            if !c.is_ascii_whitespace() {
                out.push(Tok::Punct(c));
            }
            i += 1;
        }
    }
    out
}

/// The names that the file defines.
pub fn names_of(data: &[u8]) -> HashSet<String> {
    let t = tokens(data);
    let mut out = HashSet::new();
    for (i, tok) in t.iter().enumerate() {
        let Tok::Ident(w) = tok else { continue };
        // `message Name`, `enum Name`, `service Name`, `rpc Name`, `oneof name`.
        if matches!(w.as_str(), "message" | "enum" | "service" | "rpc" | "oneof") {
            if let Some(Tok::Ident(name)) = t.get(i + 1) {
                out.insert(name.clone());
            }
        }
        // `type name = 3;` and `NAME = 0;`
        if let (Some(Tok::Punct(b'=')), Some(Tok::Number)) = (t.get(i + 1), t.get(i + 2)) {
            out.insert(w.clone());
        }
    }
    out
}
