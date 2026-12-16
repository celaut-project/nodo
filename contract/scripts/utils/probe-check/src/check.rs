//! The test of the probe on a descriptor and on the graph under it (rules 3.11 and 3.12 of
//! `contract/descriptors/REASON.md`).
//!
//! The check goes in the graph from the first descriptor, one visit for each descriptor, and
//! it makes an alert for each term that does not resolve (`terms`), for each id that has no
//! descriptor, for each cycle, and for each leaf that is not the stone.

use crate::blake2b::HASH_TYPE;
use crate::formal::{self, Class, Kind};
use crate::store::{Entry, Store};
use std::cell::RefCell;
use std::collections::{HashMap, HashSet};
use std::rc::Rc;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Alert {
    /// `unknown-word`, `unknown-name`, `bad-line`, `missing-descriptor`,
    /// `unknown-hash-type`, `cycle`, `leaf-not-stone` or `document-without-stone`.
    pub kind: &'static str,
    /// The id of the descriptor that the alert is about.
    pub descriptor: String,
    pub path: String,
    pub term: String,
    /// The first line of the formal with the term, from 1 (0: no line).
    pub line: usize,
    pub key: String,
    /// How many times the term is in the formal.
    pub count: usize,
    pub message: String,
}

/// The words of the stones. Only the stone can make a word known by itself. A lexicon (see
/// `Checker`) can make more words known, for the formals whose bibliography holds it.
pub struct Vocabulary {
    pub words: HashSet<String>,
}

#[derive(Debug, Default)]
pub struct Report {
    /// What the user asked to check: a path, or an id.
    pub target: String,
    /// How many descriptors the check started from.
    pub roots: usize,
    pub visited: usize,
    pub documents: usize,
    pub stones: usize,
    pub alerts: Vec<Alert>,
}

/// What the check needs from one descriptor to find the words of the lexicons: the ids that
/// it names, and the words that it defines when it is a lexicon.
struct Node {
    ids: Vec<String>,
    words: HashSet<String>,
}

pub struct Checker<'a> {
    pub store: &'a Store,
    pub vocabulary: &'a Vocabulary,
    pub stones: &'a HashSet<String>,
    /// The ids of the class descriptors of a lexicon. A descriptor is a lexicon when its line
    /// `class=` names one of them.
    pub lexicons: &'a HashSet<String>,
    tokens: RefCell<HashMap<String, HashSet<u64>>>,
    nodes: RefCell<HashMap<String, Rc<Node>>>,
}

fn fnv(b: &[u8]) -> u64 {
    let mut h: u64 = 0xcbf29ce484222325;
    for &c in b {
        h = (h ^ c as u64).wrapping_mul(0x100000001b3);
    }
    h
}

/// The hashes of the runs of ASCII letters, digits and `_` of some bytes.
pub fn token_hashes(data: &[u8]) -> HashSet<u64> {
    let mut out = HashSet::new();
    let mut start = None;
    for (i, &b) in data.iter().enumerate() {
        let w = b.is_ascii_alphanumeric() || b == b'_';
        match (w, start) {
            (true, None) => start = Some(i),
            (false, Some(s)) => {
                out.insert(fnv(&data[s..i]));
                start = None;
            }
            _ => {}
        }
    }
    if let Some(s) = start {
        out.insert(fnv(&data[s..]));
    }
    out
}

impl<'a> Checker<'a> {
    pub fn new(
        store: &'a Store,
        vocabulary: &'a Vocabulary,
        stones: &'a HashSet<String>,
        lexicons: &'a HashSet<String>,
    ) -> Self {
        Checker {
            store,
            vocabulary,
            stones,
            lexicons,
            tokens: RefCell::new(HashMap::new()),
            nodes: RefCell::new(HashMap::new()),
        }
    }

    /// True if the stone, or a word of `extra` (the words of the lexicons in the bibliography),
    /// has the word in one of its base forms.
    fn in_vocabulary(&self, word: &str, extra: &HashSet<String>) -> bool {
        formal::base_forms(word)
            .iter()
            .any(|w| self.vocabulary.words.contains(w) || extra.contains(w))
    }

    fn node(&self, e: &Entry) -> Rc<Node> {
        if let Some(n) = self.nodes.borrow().get(&e.id) {
            return n.clone();
        }
        let f = formal::parse(&e.formal);
        let mut ids: Vec<String> = Vec::new();
        for t in &f.terms {
            if t.kind == Kind::Id && !ids.contains(&t.text) {
                ids.push(t.text.clone());
            }
        }
        let is_lexicon = f.class.as_ref().is_some_and(|c| self.lexicons.contains(c));
        let words = if is_lexicon {
            lexicon_words(&e.formal)
        } else {
            HashSet::new()
        };
        let n = Rc::new(Node { ids, words });
        self.nodes.borrow_mut().insert(e.id.clone(), n.clone());
        n
    }

    /// The words that the lexicons of the bibliography of `e` define: the lexicons that the
    /// graph reaches from `e`, and `e` itself when it is a lexicon. The graph stops at a stone
    /// and at a document (its bytes are not a formal).
    fn lexicon_vocabulary(&self, e: &Entry) -> HashSet<String> {
        let mut words = HashSet::new();
        if self.lexicons.is_empty() {
            return words;
        }
        let mut seen: HashSet<String> = HashSet::new();
        let mut todo: Vec<String> = vec![e.id.clone()];
        while let Some(id) = todo.pop() {
            if self.stones.contains(&id) || !seen.insert(id.clone()) {
                continue;
            }
            let Some(entry) = self.store.get(&id) else {
                continue;
            };
            if entry.is_document {
                continue;
            }
            let n = self.node(entry);
            words.extend(n.words.iter().cloned());
            todo.extend(n.ids.iter().cloned());
        }
        words
    }

    /// True if a document (or a formal) that the descriptor names has the token.
    fn defined_by(&self, sources: &[&Entry], part: &str) -> bool {
        let h = fnv(part.as_bytes());
        let mut cache = self.tokens.borrow_mut();
        sources.iter().any(|e| {
            cache
                .entry(e.id.clone())
                .or_insert_with(|| token_hashes(&e.formal))
                .contains(&h)
        })
    }

    /// The alerts for the terms of one descriptor, and the ids that it names (in order).
    fn terms(&self, e: &Entry) -> (Vec<Alert>, Vec<String>) {
        let f = formal::parse(&e.formal);
        let mut ids: Vec<String> = Vec::new();
        for t in &f.terms {
            if t.kind == Kind::Id && !ids.contains(&t.text) {
                ids.push(t.text.clone());
            }
        }
        let sources: Vec<&Entry> = ids.iter().filter_map(|i| self.store.get(i)).collect();
        // The lines `line.<key>` of the class descriptor that this formal names (rule 3.3).
        let class_lines: HashSet<String> = f
            .class
            .as_ref()
            .and_then(|c| self.store.get(c))
            .map(|c| class_line_keys(&c.formal))
            .unwrap_or_default();
        let is_class_descriptor = f.class.is_none()
            && !f.keys.is_empty()
            && f.keys
                .iter()
                .all(|k| matches!(k.as_str(), "name" | "place" | "refs") || k.starts_with("line."));
        let lexicon_words = self.lexicon_vocabulary(e);
        let mut alerts: Vec<Alert> = Vec::new();
        let mut seen: HashMap<(&'static str, String), usize> = HashMap::new();
        let mut add =
            |kind: &'static str, term: &str, line: usize, key: &str, message: String| match seen
                .get(&(kind, term.to_string()))
            {
                Some(&i) => alerts[i].count += 1,
                None => {
                    seen.insert((kind, term.to_string()), alerts.len());
                    alerts.push(Alert {
                        kind,
                        descriptor: e.id.clone(),
                        path: e.path.clone(),
                        term: term.to_string(),
                        line,
                        key: key.to_string(),
                        count: 1,
                        message,
                    });
                }
            };
        for t in &f.terms {
            // A key that a class descriptor defines, or a reserved key, is not read as words.
            if t.in_key
                && (t.key == "class"
                    || class_lines.contains(&t.key)
                    || (is_class_descriptor
                        && (matches!(t.key.as_str(), "name" | "place" | "refs")
                            || t.key.starts_with("line."))))
            {
                continue;
            }
            match &t.kind {
                Kind::Number | Kind::Id => {}
                Kind::BadLine => add(
                    "bad-line",
                    &t.text,
                    t.line,
                    &t.key,
                    "the line is not `key=value` (rule 3.1)".into(),
                ),
                Kind::Word(w) => {
                    if !self.in_vocabulary(w, &lexicon_words) {
                        add(
                            "unknown-word",
                            &t.text,
                            t.line,
                            &t.key,
                            "the word is not in the stone, and no lexicon of the bibliography defines it"
                                .into(),
                        );
                    }
                }
                Kind::Name(parts) => {
                    let undefined: Vec<&String> = parts
                        .iter()
                        .filter(|p| {
                            !(f.defined.contains(*p)
                                || (classify_is_number(p))
                                || self.defined_by(&sources, p)
                                || (matches!(formal::classify(p), Class::Word(_))
                                    && self.in_vocabulary(&p.to_ascii_lowercase(), &lexicon_words)))
                        })
                        .collect();
                    if !undefined.is_empty() {
                        add(
                            "unknown-name",
                            &t.text,
                            t.line,
                            &t.key,
                            "no document of the formal, no `refs` line defines this name".into(),
                        );
                    }
                }
            }
        }
        (alerts, ids)
    }

    /// Check `root` and the graph under it.
    pub fn run(&self, root: &str) -> Report {
        self.run_many(root, &[root.to_string()])
    }

    /// Check each descriptor of `roots` and the graph under it. A descriptor is visited one
    /// time, also when many roots reach it, and a stone is not read as a formal.
    pub fn run_many(&self, target: &str, roots: &[String]) -> Report {
        let mut report = Report {
            target: target.to_string(),
            roots: roots.len(),
            ..Report::default()
        };
        let mut state: HashMap<String, bool> = HashMap::new(); // id -> finished
        let mut stack: Vec<String> = Vec::new();
        for root in roots {
            if self.stones.contains(root) || state.contains_key(root) {
                continue;
            }
            self.visit(root, &mut state, &mut stack, &mut report);
        }
        report
    }

    fn visit(
        &self,
        id: &str,
        state: &mut HashMap<String, bool>,
        stack: &mut Vec<String>,
        r: &mut Report,
    ) {
        let Some(e) = self.store.get(id) else { return };
        state.insert(id.to_string(), false);
        stack.push(id.to_string());
        r.visited += 1;
        if e.is_document {
            // The bytes of a document are not read as a formal (rule 3.13), so the document
            // is the end of its branch, and it must name a stone in its bibliography: the
            // id of a stone is in its bytes.
            r.documents += 1;
            if !self
                .stones
                .iter()
                .any(|s| contains(&e.formal, s.as_bytes()))
            {
                r.alerts.push(self.alert_of(
                    e,
                    "document-without-stone",
                    "",
                    "the document does not name a stone: its bytes have no id of a stone".into(),
                ));
            }
        } else {
            let (alerts, ids) = self.terms(e);
            r.alerts.extend(alerts);
            let mut leaf = true;
            for next in &ids {
                leaf = false;
                if self.stones.contains(next) {
                    if !state.contains_key(next) {
                        state.insert(next.clone(), true);
                        r.stones += 1;
                    }
                    continue;
                }
                let (typ, _) = next.split_once(':').unwrap_or((next, ""));
                if typ != HASH_TYPE {
                    r.alerts.push(self.alert_of(e, "unknown-hash-type", next, format!(
                        "the type of the hash is not the one of nodo ({}): the check cannot find the descriptor", HASH_TYPE)));
                    continue;
                }
                if self.store.get(next).is_none() {
                    r.alerts.push(self.alert_of(
                        e,
                        "missing-descriptor",
                        next,
                        "no descriptor of the folder has this id".into(),
                    ));
                    continue;
                }
                match state.get(next) {
                    Some(true) => {}
                    Some(false) => {
                        let from = stack.iter().position(|s| s == next).unwrap_or(0);
                        let mut path: Vec<String> =
                            stack[from..].iter().map(|s| self.label(s)).collect();
                        path.push(self.label(next));
                        r.alerts.push(self.alert_of(
                            e,
                            "cycle",
                            next,
                            format!("cycle: {}", path.join(" -> ")),
                        ));
                    }
                    None => self.visit(next, state, stack, r),
                }
            }
            if leaf {
                r.alerts.push(self.alert_of(
                    e,
                    "leaf-not-stone",
                    "",
                    "the branch ends here, and this descriptor is not a stone".into(),
                ));
            }
        }
        stack.pop();
        state.insert(id.to_string(), true);
    }

    fn label(&self, id: &str) -> String {
        self.store
            .get(id)
            .map(|e| e.path.clone())
            .unwrap_or_else(|| id.to_string())
    }

    fn alert_of(&self, e: &Entry, kind: &'static str, term: &str, message: String) -> Alert {
        Alert {
            kind,
            descriptor: e.id.clone(),
            path: e.path.clone(),
            term: term.to_string(),
            line: if term.is_empty() {
                0
            } else {
                self.line_of(e, term)
            },
            key: String::new(),
            count: 1,
            message,
        }
    }

    /// The first line of the formal that has `text`, or 0.
    fn line_of(&self, e: &Entry, text: &str) -> usize {
        let t = text.as_bytes();
        e.formal
            .split(|&b| b == b'\n')
            .position(|l| l.windows(t.len()).any(|w| w == t))
            .map(|i| i + 1)
            .unwrap_or(0)
    }
}

/// The `X` of each line `line.X=...` of a class descriptor.
fn class_line_keys(formal: &[u8]) -> HashSet<String> {
    formal
        .split(|&b| b == b'\n')
        .filter_map(|l| {
            let eq = l.iter().position(|&b| b == b'=')?;
            let k = String::from_utf8_lossy(&l[..eq]).into_owned();
            k.strip_prefix("line.").map(str::to_string)
        })
        .collect()
}

/// The words that a lexicon formal defines: each line `word=definition` with a key that is
/// one word and a value that is not empty. The keys `class`, `name` and `refs` are reserved
/// (rule 3.3 and rule 3.13): they define no word.
fn lexicon_words(formal: &[u8]) -> HashSet<String> {
    let mut out = HashSet::new();
    for l in formal.split(|&b| b == b'\n') {
        let Some(eq) = l.iter().position(|&b| b == b'=') else {
            continue;
        };
        let key = String::from_utf8_lossy(&l[..eq]).into_owned();
        if matches!(key.as_str(), "class" | "name" | "refs")
            || l[eq + 1..].iter().all(|b| b.is_ascii_whitespace())
        {
            continue;
        }
        if let Class::Word(w) = formal::classify(&key) {
            out.insert(w);
        }
    }
    out
}

fn contains(data: &[u8], needle: &[u8]) -> bool {
    !needle.is_empty() && data.windows(needle.len()).any(|w| w == needle)
}

fn classify_is_number(p: &str) -> bool {
    formal::classify(p) == Class::Number
}
