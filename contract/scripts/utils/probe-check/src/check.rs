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
    names: HashSet<String>,
}

pub struct Checker<'a> {
    pub store: &'a Store,
    pub vocabulary: &'a Vocabulary,
    pub stones: &'a HashSet<String>,
    /// The ids of the class descriptors of a lexicon. A descriptor is a lexicon when its line
    /// `class=` names one of them.
    pub lexicons: &'a HashSet<String>,
    nodes: RefCell<HashMap<String, Rc<Node>>>,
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
        let f = formal::parse(e.text());
        let mut ids: Vec<String> = Vec::new();
        for t in &f.terms {
            if t.kind == Kind::Id && !ids.contains(&t.text) {
                ids.push(t.text.clone());
            }
        }
        let is_lexicon = f.class.as_ref().is_some_and(|c| self.lexicons.contains(c));
        let (words, names) = if is_lexicon {
            let (w, n, _) = lexicon_entries(e.text());
            (w, n)
        } else {
            (HashSet::new(), HashSet::new())
        };
        let n = Rc::new(Node { ids, words, names });
        self.nodes.borrow_mut().insert(e.id.clone(), n.clone());
        n
    }

    /// The words and the names that the lexicons of the bibliography of `e` define: the
    /// lexicons that the graph reaches from `e` (the class included), and `e` itself when it
    /// is a lexicon. The graph stops at a stone and at a document (its bytes are not a formal).
    fn lexicon_vocabulary(&self, e: &Entry) -> (HashSet<String>, HashSet<String>) {
        let mut words = HashSet::new();
        let mut names = HashSet::new();
        if self.lexicons.is_empty() {
            return (words, names);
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
            names.extend(n.names.iter().cloned());
            todo.extend(n.ids.iter().cloned());
        }
        (words, names)
    }

    /// The alerts for the terms of one descriptor, and the ids that it names (in order).
    fn terms(&self, e: &Entry) -> (Vec<Alert>, Vec<String>) {
        let f = formal::parse(e.text());
        let mut ids: Vec<String> = Vec::new();
        for t in &f.terms {
            if t.kind == Kind::Id && !ids.contains(&t.text) {
                ids.push(t.text.clone());
            }
        }
        // The lines `line.<key>` of the class descriptor that this formal names (rule 3.3).
        let class_lines: HashSet<String> = f
            .class
            .as_ref()
            .and_then(|c| self.store.get(c))
            .and_then(|c| c.bytes().ok().map(|b| class_line_keys(&b)))
            .unwrap_or_default();
        let is_class_descriptor = f.class.is_none()
            && !f.keys.is_empty()
            && f.keys
                .iter()
                .all(|k| matches!(k.as_str(), "name" | "place" | "refs") || k.starts_with("line."));
        // The key of a line of a formal of a class must be defined (rule 3.3): by a line of the
        // class descriptor, or by a lexicon of the bibliography. A lexicon is free: each key is
        // an entry.
        let has_class = f.class.as_ref().and_then(|c| self.store.get(c)).is_some()
            && !f.class.as_ref().is_some_and(|c| self.lexicons.contains(c));
        let mut keys_alerted: HashSet<String> = HashSet::new();
        let (lexicon_words, lexicon_names) = self.lexicon_vocabulary(e);
        // The keys that `e` defines when it is a lexicon: they are not alerts in `e`.
        let own_keys: HashSet<String> =
            if f.class.as_ref().is_some_and(|c| self.lexicons.contains(c)) {
                lexicon_entries(e.text()).2
            } else {
                HashSet::new()
            };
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
            // A key that a lexicon defines as a name is not read as words or names in it.
            if t.in_key && own_keys.contains(&t.key) {
                continue;
            }
            // The whole key must be defined: by a line `line.<key>` of the class descriptor (a
            // line `line.fields` also defines the keys `fields.<name>`), or by a word or a name
            // of a lexicon of the bibliography.
            if t.in_key
                && has_class
                && !matches!(t.key.as_str(), "class" | "name" | "refs")
                && !key_defined(&t.key, &class_lines, &lexicon_names, &|w: &str| {
                    matches!(formal::classify(w), Class::Word(_))
                        && self.in_vocabulary(&w.to_ascii_lowercase(), &lexicon_words)
                })
                && keys_alerted.insert(t.key.clone())
            {
                add(
                    "undefined-key",
                    &t.key,
                    t.line,
                    &t.key,
                    "no line `line.<key>` of the class descriptor and no lexicon of the bibliography defines this key (rule 3.3)".into(),
                );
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
                                || lexicon_names.contains(*p)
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
                            "no `refs` line of the formal and no lexicon of the bibliography defines this name".into(),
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
            let stones: Vec<&[u8]> = self.stones.iter().map(|s| s.as_bytes()).collect();
            match e.contains_any(&stones) {
                Ok(true) => {}
                Ok(false) => r.alerts.push(self.alert_of(
                    e,
                    "document-without-stone",
                    "",
                    "the document does not name a stone: its bytes have no id of a stone".into(),
                )),
                Err(why) => r.alerts.push(self.alert_of(
                    e,
                    "unreadable-document",
                    "",
                    format!("the document cannot be read: {why}"),
                )),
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
        e.text()
            .split(|&b| b == b'\n')
            .position(|l| l.windows(t.len()).any(|w| w == t))
            .map(|i| i + 1)
            .unwrap_or(0)
    }
}

/// True when the key is defined: it is a line of the class descriptor, or it is
/// `<line>.<more>` for a line of it, or it is a name of a lexicon, or it is one word that the
/// vocabulary has (`word`). A key with points (`a.b.c`) is defined when each part is one of
/// these, as the parts of a chain in a lexicon (`lexicon_entries`).
fn key_defined(
    key: &str,
    class_lines: &HashSet<String>,
    names: &HashSet<String>,
    word: &dyn Fn(&str) -> bool,
) -> bool {
    let one = |k: &str| class_lines.contains(k) || names.contains(k) || word(k);
    if one(key)
        || class_lines.iter().any(|l| {
            key.strip_prefix(l.as_str())
                .is_some_and(|r| r.starts_with('.'))
        })
    {
        return true;
    }
    key.contains('.') && key.split('.').all(one)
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

/// The entries that a lexicon formal defines: each line `key=definition` with a value that is
/// not empty. A key that is one word defines the word. A key that is one name (CamelCase,
/// UPPER, `_` or `.`) defines the name, and each part of a chain (`a.b`) that is a name. The
/// keys `class`, `name` and `refs` are reserved (rule 3.3 and rule 3.13): they define nothing.
/// Returns the words, the names, and the keys that define a name.
fn lexicon_entries(formal: &[u8]) -> (HashSet<String>, HashSet<String>, HashSet<String>) {
    let (mut words, mut names, mut keys) = (HashSet::new(), HashSet::new(), HashSet::new());
    for l in formal.split(|&b| b == b'\n') {
        let Some(eq) = l.iter().position(|&b| b == b'=') else {
            continue;
        };
        let key = String::from_utf8_lossy(&l[..eq]).into_owned();
        if matches!(key.as_str(), "class" | "name" | "refs")
            || l[eq + 1..].iter().all(|b| b.is_ascii_whitespace())
            || key.is_empty()
            || !key
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'.')
        {
            continue;
        }
        let parts: Vec<&str> = key.split('.').collect();
        if parts.iter().any(|p| p.is_empty()) {
            continue;
        }
        if parts.len() == 1 {
            match formal::classify(&key) {
                Class::Word(w) => {
                    words.insert(w);
                }
                Class::Name => {
                    names.insert(key.clone());
                    keys.insert(key);
                }
                Class::Number => {}
            }
        } else {
            let mut any = false;
            for p in parts {
                if formal::classify(p) == Class::Name {
                    names.insert(p.to_string());
                    any = true;
                }
            }
            if any {
                keys.insert(key);
            }
        }
    }
    (words, names, keys)
}

fn classify_is_number(p: &str) -> bool {
    formal::classify(p) == Class::Number
}
