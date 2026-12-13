//! A small decoder of the stone (`contract/descriptors/documents/stone.descriptor`).
//!
//! The stone has two parts: raw bytes (a staircase of bits, the bytes 0 to 255, numbers in
//! the varint encoding), then facts in protobuf: a sequence of field 1 (`Stone.fact`), each
//! one a `Term`. A term is a number (field 3), a sequence of bytes (field 4), or a symbol
//! (field 1) with its arguments (field 2, terms).
//!
//! The decoder does not use `contract/scripts/stone.py`. It needs only the bytes. It finds
//! the start of the facts in the bytes (`find_facts`) and takes the words from the facts
//! `means(word, x)`.

use std::collections::HashSet;

/// The number of the symbol `means` in the first version of the stone. It is the default
/// only: when the stone has the fact `means(base, id(stone()))`, the decoder gets the number
/// from that fact.
pub const MEANS_DEFAULT: u128 = 47;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Term {
    Number(u128),
    Bytes(Vec<u8>),
    Symbol(u128, Vec<Term>),
}

struct Field<'a> {
    number: u64,
    wire: u8,
    value: u128,
    bytes: &'a [u8],
}

fn varint(data: &[u8], pos: &mut usize) -> Option<u128> {
    let mut v: u128 = 0;
    for i in 0..19 {
        let b = *data.get(*pos)?;
        *pos += 1;
        v |= ((b & 0x7f) as u128) << (7 * i);
        if b & 0x80 == 0 {
            return Some(v);
        }
    }
    None
}

/// The fields of the top level of a message of protobuf, or `None` if the bytes are not one.
fn fields(data: &[u8]) -> Option<Vec<Field<'_>>> {
    let mut out = Vec::new();
    let mut pos = 0;
    while pos < data.len() {
        let key = varint(data, &mut pos)?;
        let (number, wire) = ((key >> 3) as u64, (key & 7) as u8);
        if number == 0 {
            return None;
        }
        match wire {
            0 => {
                let value = varint(data, &mut pos)?;
                out.push(Field {
                    number,
                    wire,
                    value,
                    bytes: &[],
                });
            }
            2 => {
                let len = usize::try_from(varint(data, &mut pos)?).ok()?;
                let end = pos.checked_add(len)?;
                let bytes = data.get(pos..end)?;
                pos = end;
                out.push(Field {
                    number,
                    wire,
                    value: 0,
                    bytes,
                });
            }
            _ => return None,
        }
    }
    Some(out)
}

fn term(data: &[u8], depth: usize) -> Option<Term> {
    if depth > 64 {
        return None;
    }
    let fs = fields(data)?;
    let mut symbol = None;
    let mut args = Vec::new();
    let mut other = None;
    for f in &fs {
        match (f.number, f.wire) {
            (1, 0) if symbol.is_none() => symbol = Some(f.value),
            (2, 2) => args.push(term(f.bytes, depth + 1)?),
            (3, 0) if other.is_none() => other = Some(Term::Number(f.value)),
            (4, 2) if other.is_none() => other = Some(Term::Bytes(f.bytes.to_vec())),
            _ => return None,
        }
    }
    match (symbol, other) {
        (Some(s), None) => Some(Term::Symbol(s, args)),
        (None, Some(t)) if args.is_empty() => Some(t),
        _ => None,
    }
}

/// The facts of `data`, if all of `data` is a sequence of facts (field 1, wire type 2).
fn facts_of(data: &[u8]) -> Option<Vec<Term>> {
    let fs = fields(data)?;
    if fs.is_empty() {
        return None;
    }
    fs.iter()
        .map(|f| {
            if (f.number, f.wire) == (1, 2) {
                term(f.bytes, 0)
            } else {
                None
            }
        })
        .collect()
}

/// Finds the start of the facts. No mark shows the end of the raw bytes, so the decoder
/// tries each offset, from the first, and takes the first one from which all the bytes to
/// the end are facts. The raw bytes never pass this test: their first bytes are the key of
/// no field (field 0).
pub fn find_facts(stone: &[u8]) -> Result<(usize, Vec<Term>), String> {
    for start in 0..stone.len() {
        if let Some(facts) = facts_of(&stone[start..]) {
            return Ok((start, facts));
        }
    }
    Err("no part of the bytes is a sequence of facts".to_string())
}

/// The words that the facts teach: the text of the first argument of each fact
/// `means(word, x)`, in lowercase.
pub fn words(facts: &[Term]) -> HashSet<String> {
    let means = base_symbols(facts)
        .map(|(m, _, _)| m)
        .unwrap_or(MEANS_DEFAULT);
    let mut out = HashSet::new();
    for f in facts {
        if let Term::Symbol(s, args) = f {
            if *s == means && args.len() == 2 {
                if let Term::Bytes(w) = &args[0] {
                    if let Ok(w) = std::str::from_utf8(w) {
                        out.insert(w.to_ascii_lowercase());
                    }
                }
            }
        }
    }
    out
}

/// The numbers of the symbols `means`, `id` and `stone`, from the fact
/// `means(base, id(stone()))`: the form of the fact gives them.
fn base_symbols(facts: &[Term]) -> Option<(u128, u128, u128)> {
    for f in facts.iter().rev() {
        if let Term::Symbol(m, a) = f {
            if let [Term::Bytes(k), Term::Symbol(i, b)] = a.as_slice() {
                if k == b"base" {
                    if let [Term::Symbol(s, c)] = b.as_slice() {
                        if c.is_empty() {
                            return Some((*m, *i, *s));
                        }
                    }
                }
            }
        }
    }
    None
}

/// The vocabulary of the bytes of a stone.
pub fn vocabulary(stone: &[u8]) -> Result<HashSet<String>, String> {
    let (_, facts) = find_facts(stone)?;
    let w = words(&facts);
    if w.is_empty() {
        return Err("the stone has no fact means(word, x) with a word".to_string());
    }
    Ok(w)
}
