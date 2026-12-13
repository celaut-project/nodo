//! The output: text, and JSON.

use crate::check::{Alert, Report, VocabularySource};
use std::collections::BTreeSet;

pub struct Context<'a> {
    pub vocabulary_source: VocabularySource,
    pub vocabulary_size: usize,
    /// The file of the words, when the vocabulary comes from a file.
    pub words_file: Option<&'a str>,
}

pub fn text(r: &Report, c: &Context) -> String {
    let mut out = String::new();
    out += &format!("checked: {} ({} descriptors)\n", r.target, r.roots);
    match c.vocabulary_source {
        VocabularySource::Stone => {
            out += &format!("vocabulary: {} words, from the facts of the stone\n", c.vocabulary_size)
        }
        VocabularySource::File => out += &format!(
            "vocabulary: {} words, from the file {}. The stone was not decoded, so this check is not a full test of the probe.\n",
            c.vocabulary_size,
            c.words_file.unwrap_or("?")
        ),
    }
    out += &format!(
        "visited: {} descriptors ({} documents, {} stones reached)\n",
        r.visited, r.documents, r.stones
    );
    let mut last = "";
    for a in &r.alerts {
        if a.descriptor != last {
            out += &format!("\n{} ({})\n", a.path, a.descriptor);
            last = &a.descriptor;
        }
        let at = if a.line > 0 {
            format!("line {}", a.line)
        } else {
            "no line".to_string()
        };
        let key = if a.key.is_empty() {
            String::new()
        } else {
            format!(" [{}]", a.key)
        };
        let many = if a.count > 1 {
            format!(" (x{})", a.count)
        } else {
            String::new()
        };
        let term = if a.term.is_empty() {
            String::new()
        } else {
            format!(" {:?}", a.term)
        };
        out += &format!(
            "  {}: {}{}{}{}: {}\n",
            a.kind, at, key, term, many, a.message
        );
    }
    let bad: BTreeSet<&str> = r.alerts.iter().map(|a| a.descriptor.as_str()).collect();
    out += &format!("\n{} alerts in {} descriptors\n", r.alerts.len(), bad.len());
    out
}

fn escape(s: &str) -> String {
    let mut o = String::from("\"");
    for ch in s.chars() {
        match ch {
            '"' => o += "\\\"",
            '\\' => o += "\\\\",
            '\n' => o += "\\n",
            '\r' => o += "\\r",
            '\t' => o += "\\t",
            c if (c as u32) < 0x20 => o += &format!("\\u{:04x}", c as u32),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

fn alert_json(a: &Alert) -> String {
    format!(
        "{{\"kind\":{},\"descriptor\":{},\"path\":{},\"term\":{},\"line\":{},\"key\":{},\"count\":{},\"message\":{}}}",
        escape(a.kind), escape(&a.descriptor), escape(&a.path), escape(&a.term), a.line,
        escape(&a.key), a.count, escape(&a.message)
    )
}

pub fn json(r: &Report, c: &Context) -> String {
    let source = match c.vocabulary_source {
        VocabularySource::Stone => "stone",
        VocabularySource::File => "file",
    };
    let alerts: Vec<String> = r.alerts.iter().map(alert_json).collect();
    format!(
        "{{\"path\":{},\"roots\":{},\"vocabulary\":{{\"source\":\"{}\",\"words\":{},\"full_test\":{}}},\"visited\":{},\"documents\":{},\"stones\":{},\"ok\":{},\"alerts\":[{}]}}\n",
        escape(&r.target), r.roots, source, c.vocabulary_size,
        c.vocabulary_source == VocabularySource::Stone,
        r.visited, r.documents, r.stones, r.alerts.is_empty(), alerts.join(",")
    )
}
