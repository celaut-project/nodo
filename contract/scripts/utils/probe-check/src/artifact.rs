//! The check of an artifact from the wire: a serialized `Service`, `Signed` (with its
//! `Body`) or `Payment`, or a JSON file with the same shape. It applies the rules of
//! validation of `contract/celaut.proto` (see `FormalPart`): each formal is in normal form,
//! each reference is in range of the bibliography, and the graph of the references has no
//! cycle. The module has no dependency: it has its own small decoder of protobuf and of JSON.

use crate::check::{Alert, Report};

/// One part of a formal, as read from the wire.
#[derive(Debug, Clone, PartialEq)]
pub enum Part {
    Text(Vec<u8>),
    Ref(u64),
    /// A part with no text and no reference.
    Empty,
}

/// A descriptor of a bibliography. Only the formal matters for the check.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Entry {
    pub formal: Vec<Part>,
}

/// The type of the message in a protobuf file.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Kind {
    /// `Service`: the bibliography is the field 8.
    Service,
    /// `Signed`: the field 1 is the bytes of a `Body`, and the field 5 of the `Body` is the
    /// bibliography.
    Signed,
    /// `Signed.Body`: the bibliography is the field 5.
    Body,
    /// `Payment`: the bibliography is the field 5.
    Payment,
}

impl Kind {
    pub fn parse(s: &str) -> Option<Kind> {
        match s {
            "service" => Some(Kind::Service),
            "signed" => Some(Kind::Signed),
            "body" => Some(Kind::Body),
            "payment" => Some(Kind::Payment),
            _ => None,
        }
    }
}

// ---- Protobuf.

struct Reader<'a> {
    data: &'a [u8],
    pos: usize,
}

enum Value<'a> {
    Varint(u64),
    Bytes(&'a [u8]),
    Fixed,
}

impl<'a> Reader<'a> {
    fn varint(&mut self) -> Result<u64, String> {
        let mut n: u64 = 0;
        for i in 0..10 {
            let b = *self
                .data
                .get(self.pos)
                .ok_or("the message ends inside a varint")?;
            self.pos += 1;
            n |= ((b & 0x7f) as u64) << (7 * i);
            if b & 0x80 == 0 {
                return Ok(n);
            }
        }
        Err("a varint is too long".into())
    }

    /// The next field: its number and its value. `None` at the end.
    fn next(&mut self) -> Result<Option<(u64, Value<'a>)>, String> {
        if self.pos >= self.data.len() {
            return Ok(None);
        }
        let key = self.varint()?;
        let number = key >> 3;
        let value = match key & 7 {
            0 => Value::Varint(self.varint()?),
            1 | 5 => {
                let n = if key & 7 == 1 { 8 } else { 4 };
                if self.data.len() - self.pos < n {
                    return Err("the message ends inside a fixed field".into());
                }
                self.pos += n;
                Value::Fixed
            }
            2 => {
                let n = self.varint()? as usize;
                if n > self.data.len() - self.pos {
                    return Err("a field is longer than the message".into());
                }
                let b = &self.data[self.pos..self.pos + n];
                self.pos += n;
                Value::Bytes(b)
            }
            w => return Err(format!("unsupported wire type {}", w)),
        };
        Ok(Some((number, value)))
    }
}

fn decode_part(data: &[u8]) -> Result<Part, String> {
    let mut r = Reader { data, pos: 0 };
    let mut part = Part::Empty;
    while let Some((n, v)) = r.next()? {
        match (n, v) {
            (1, Value::Bytes(b)) => part = Part::Text(b.to_vec()),
            (2, Value::Varint(x)) => part = Part::Ref(x),
            _ => {}
        }
    }
    Ok(part)
}

fn decode_entry(data: &[u8]) -> Result<Entry, String> {
    let mut r = Reader { data, pos: 0 };
    let mut e = Entry::default();
    while let Some((n, v)) = r.next()? {
        if let (3, Value::Bytes(b)) = (n, v) {
            e.formal.push(decode_part(b)?);
        }
    }
    Ok(e)
}

/// The descriptors of the field `field` of a message.
fn entries_of(data: &[u8], field: u64) -> Result<Vec<Entry>, String> {
    let mut r = Reader { data, pos: 0 };
    let mut out = Vec::new();
    while let Some((n, v)) = r.next()? {
        if let (true, Value::Bytes(b)) = (n == field, v) {
            out.push(decode_entry(b)?);
        }
    }
    Ok(out)
}

/// The bibliography of a serialized message of the given kind.
pub fn from_protobuf(data: &[u8], kind: Kind) -> Result<Vec<Entry>, String> {
    match kind {
        Kind::Service => entries_of(data, 8),
        Kind::Body => entries_of(data, 5),
        Kind::Payment => entries_of(data, 5),
        Kind::Signed => {
            let mut r = Reader { data, pos: 0 };
            while let Some((n, v)) = r.next()? {
                if let (1, Value::Bytes(b)) = (n, v) {
                    return entries_of(b, 5);
                }
            }
            Ok(Vec::new())
        }
    }
}

// ---- JSON: {"bibliography":[{"formal":[{"text":"..."}|{"ref":N}]}]}

#[derive(Debug, Clone, PartialEq)]
enum Json {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<Json>),
    Obj(Vec<(String, Json)>),
}

struct JsonParser<'a> {
    s: &'a [u8],
    pos: usize,
}

impl<'a> JsonParser<'a> {
    fn ws(&mut self) {
        while self.pos < self.s.len() && self.s[self.pos].is_ascii_whitespace() {
            self.pos += 1;
        }
    }

    fn eat(&mut self, c: u8) -> Result<(), String> {
        self.ws();
        if self.s.get(self.pos) == Some(&c) {
            self.pos += 1;
            Ok(())
        } else {
            Err(format!(
                "JSON: expected '{}' at byte {}",
                c as char, self.pos
            ))
        }
    }

    fn word(&mut self, w: &str, v: Json) -> Result<Json, String> {
        if self.s[self.pos..].starts_with(w.as_bytes()) {
            self.pos += w.len();
            Ok(v)
        } else {
            Err(format!("JSON: bad value at byte {}", self.pos))
        }
    }

    fn hex4(&mut self) -> Result<u32, String> {
        let h = self
            .s
            .get(self.pos..self.pos + 4)
            .and_then(|b| std::str::from_utf8(b).ok())
            .and_then(|t| u32::from_str_radix(t, 16).ok())
            .ok_or("JSON: bad \\u escape")?;
        self.pos += 4;
        Ok(h)
    }

    fn string(&mut self) -> Result<String, String> {
        self.eat(b'"')?;
        let mut out: Vec<u8> = Vec::new();
        loop {
            let c = *self
                .s
                .get(self.pos)
                .ok_or("JSON: the string does not end")?;
            self.pos += 1;
            match c {
                b'"' => break,
                b'\\' => {
                    let e = *self.s.get(self.pos).ok_or("JSON: bad escape")?;
                    self.pos += 1;
                    let ch = match e {
                        b'"' => '"',
                        b'\\' => '\\',
                        b'/' => '/',
                        b'b' => '\u{8}',
                        b'f' => '\u{c}',
                        b'n' => '\n',
                        b'r' => '\r',
                        b't' => '\t',
                        b'u' => {
                            let mut cp = self.hex4()?;
                            if (0xd800..0xdc00).contains(&cp) {
                                if !self.s[self.pos..].starts_with(b"\\u") {
                                    return Err("JSON: lone surrogate".into());
                                }
                                self.pos += 2;
                                let lo = self.hex4()?;
                                if !(0xdc00..0xe000).contains(&lo) {
                                    return Err("JSON: bad surrogate pair".into());
                                }
                                cp = 0x10000 + ((cp - 0xd800) << 10) + (lo - 0xdc00);
                            }
                            char::from_u32(cp).ok_or("JSON: bad code point")?
                        }
                        _ => return Err("JSON: unknown escape".into()),
                    };
                    let mut buf = [0u8; 4];
                    out.extend(ch.encode_utf8(&mut buf).as_bytes());
                }
                _ => out.push(c),
            }
        }
        String::from_utf8(out).map_err(|_| "JSON: the string is not UTF-8".to_string())
    }

    fn value(&mut self) -> Result<Json, String> {
        self.ws();
        match self.s.get(self.pos).copied() {
            Some(b'{') => {
                self.pos += 1;
                let mut items = Vec::new();
                self.ws();
                if self.s.get(self.pos) == Some(&b'}') {
                    self.pos += 1;
                    return Ok(Json::Obj(items));
                }
                loop {
                    let k = self.string()?;
                    self.eat(b':')?;
                    items.push((k, self.value()?));
                    self.ws();
                    match self.s.get(self.pos) {
                        Some(b',') => self.pos += 1,
                        Some(b'}') => {
                            self.pos += 1;
                            return Ok(Json::Obj(items));
                        }
                        _ => return Err(format!("JSON: bad object at byte {}", self.pos)),
                    }
                }
            }
            Some(b'[') => {
                self.pos += 1;
                let mut items = Vec::new();
                self.ws();
                if self.s.get(self.pos) == Some(&b']') {
                    self.pos += 1;
                    return Ok(Json::Arr(items));
                }
                loop {
                    items.push(self.value()?);
                    self.ws();
                    match self.s.get(self.pos) {
                        Some(b',') => self.pos += 1,
                        Some(b']') => {
                            self.pos += 1;
                            return Ok(Json::Arr(items));
                        }
                        _ => return Err(format!("JSON: bad array at byte {}", self.pos)),
                    }
                }
            }
            Some(b'"') => Ok(Json::Str(self.string()?)),
            Some(b't') => self.word("true", Json::Bool(true)),
            Some(b'f') => self.word("false", Json::Bool(false)),
            Some(b'n') => self.word("null", Json::Null),
            Some(c) if c == b'-' || c.is_ascii_digit() => {
                let start = self.pos;
                while self.pos < self.s.len()
                    && matches!(
                        self.s[self.pos],
                        b'-' | b'+' | b'.' | b'e' | b'E' | b'0'..=b'9'
                    )
                {
                    self.pos += 1;
                }
                let t = std::str::from_utf8(&self.s[start..self.pos]).unwrap_or("");
                t.parse::<f64>()
                    .map(Json::Num)
                    .map_err(|_| format!("JSON: bad number at byte {}", start))
            }
            _ => Err(format!("JSON: bad value at byte {}", self.pos)),
        }
    }
}

fn field<'a>(o: &'a [(String, Json)], name: &str) -> Option<&'a Json> {
    o.iter().find(|(k, _)| k == name).map(|(_, v)| v)
}

/// The bibliography of a JSON file `{"bibliography":[{"formal":[{"text":"..."}|{"ref":N}]}]}`.
pub fn from_json(data: &[u8]) -> Result<Vec<Entry>, String> {
    let mut p = JsonParser { s: data, pos: 0 };
    let root = p.value()?;
    p.ws();
    if p.pos != data.len() {
        return Err("JSON: text after the value".into());
    }
    let Json::Obj(root) = root else {
        return Err("JSON: the root is not an object".into());
    };
    let Some(Json::Arr(bib)) = field(&root, "bibliography") else {
        return Err("JSON: no array \"bibliography\"".into());
    };
    let mut out = Vec::new();
    for (i, d) in bib.iter().enumerate() {
        let Json::Obj(d) = d else {
            return Err(format!("JSON: bibliography[{}] is not an object", i));
        };
        let mut e = Entry::default();
        match field(d, "formal") {
            None | Some(Json::Null) => {}
            Some(Json::Arr(parts)) => {
                for part in parts {
                    let Json::Obj(o) = part else {
                        return Err(format!(
                            "JSON: a part of bibliography[{}] is not an object",
                            i
                        ));
                    };
                    e.formal.push(match (field(o, "text"), field(o, "ref")) {
                        (Some(Json::Str(s)), None) => Part::Text(s.as_bytes().to_vec()),
                        (None, Some(Json::Num(n))) if *n >= 0.0 && n.fract() == 0.0 => {
                            Part::Ref(*n as u64)
                        }
                        (None, None) => Part::Empty,
                        _ => return Err(format!("JSON: a bad part in bibliography[{}]", i)),
                    });
                }
            }
            Some(_) => {
                return Err(format!(
                    "JSON: \"formal\" of bibliography[{}] is not an array",
                    i
                ))
            }
        }
        out.push(e);
    }
    Ok(out)
}

/// Reads a file: JSON if the first byte that is not a space is `{`, else protobuf.
pub fn read(data: &[u8], kind: Kind) -> Result<Vec<Entry>, String> {
    match data.iter().find(|b| !b.is_ascii_whitespace()) {
        Some(b'{') => from_json(data),
        _ => from_protobuf(data, kind),
    }
}

// ---- The rules.

fn alert(kind: &'static str, target: &str, i: usize, message: String) -> Alert {
    Alert {
        kind,
        descriptor: format!("bibliography[{}]", i),
        path: target.to_string(),
        term: String::new(),
        line: 0,
        key: String::new(),
        count: 1,
        message,
    }
}

/// Checks a bibliography: normal form, range of the references, and cycles.
pub fn check(target: &str, bib: &[Entry]) -> Report {
    let mut alerts = Vec::new();
    // Normal form, and the edges of the graph (only the references in range).
    let mut edges: Vec<Vec<usize>> = vec![Vec::new(); bib.len()];
    for (i, e) in bib.iter().enumerate() {
        let mut prev_text = false;
        for (k, p) in e.formal.iter().enumerate() {
            match p {
                Part::Text(t) => {
                    if t.is_empty() {
                        alerts.push(alert(
                            "empty-text",
                            target,
                            i,
                            format!("part {} is an empty text", k),
                        ));
                    }
                    if prev_text {
                        alerts.push(alert(
                            "text-after-text",
                            target,
                            i,
                            format!("parts {} and {} are two texts in a row", k - 1, k),
                        ));
                    }
                    prev_text = true;
                }
                Part::Ref(n) => {
                    prev_text = false;
                    if *n >= bib.len() as u64 {
                        alerts.push(alert(
                            "ref-out-of-range",
                            target,
                            i,
                            format!(
                                "part {} is the reference {}, and the bibliography has {} entries",
                                k,
                                n,
                                bib.len()
                            ),
                        ));
                    } else {
                        edges[i].push(*n as usize);
                    }
                }
                Part::Empty => {
                    prev_text = false;
                    alerts.push(alert(
                        "empty-part",
                        target,
                        i,
                        format!("part {} has no text and no reference", k),
                    ));
                }
            }
        }
    }
    // Cycles: a depth-first search with an explicit stack.
    let mut state = vec![0u8; bib.len()]; // 0 new, 1 on the path, 2 done
    for start in 0..bib.len() {
        if state[start] != 0 {
            continue;
        }
        let mut path: Vec<(usize, usize)> = vec![(start, 0)];
        state[start] = 1;
        while let Some(&(node, next)) = path.last() {
            if next < edges[node].len() {
                path.last_mut().unwrap().1 += 1;
                let to = edges[node][next];
                match state[to] {
                    0 => {
                        state[to] = 1;
                        path.push((to, 0));
                    }
                    1 => {
                        let from = path.iter().position(|(n, _)| *n == to).unwrap_or(0);
                        let mut names: Vec<String> =
                            path[from..].iter().map(|(n, _)| n.to_string()).collect();
                        names.push(to.to_string());
                        alerts.push(alert(
                            "cycle",
                            target,
                            to,
                            format!("cycle: {}", names.join(" -> ")),
                        ));
                    }
                    _ => {}
                }
            } else {
                state[node] = 2;
                path.pop();
            }
        }
    }
    alerts.sort_by_key(|a| index_of(&a.descriptor));
    Report {
        target: target.to_string(),
        roots: bib.len(),
        visited: bib.len(),
        documents: 0,
        stones: 0,
        alerts,
    }
}

fn index_of(d: &str) -> usize {
    d.trim_start_matches("bibliography[")
        .trim_end_matches(']')
        .parse()
        .unwrap_or(0)
}
