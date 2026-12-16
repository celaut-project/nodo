//! The output: text, and JSON.

use crate::check::{Alert, Report};
use std::collections::BTreeSet;

pub struct Context<'a> {
    /// The number of words that the stones teach.
    pub vocabulary_size: usize,
    /// The ids of the stones that the check used.
    pub stones: &'a [String],
    /// The ids of the class descriptors of the lexicons that the check used.
    pub lexicons: &'a [String],
}

pub fn text(r: &Report, c: &Context) -> String {
    let mut out = String::new();
    out += &format!("checked: {} ({} descriptors)\n", r.target, r.roots);
    out += &format!(
        "vocabulary: {} words, from the facts of the stone\nstone: {}\nlexicon class: {}\n",
        c.vocabulary_size,
        c.stones.join(", "),
        if c.lexicons.is_empty() {
            "none".to_string()
        } else {
            c.lexicons.join(", ")
        }
    );
    out += &format!(
        "visited: {} descriptors ({} documents, {} stones reached)\n",
        r.visited, r.documents, r.stones
    );
    out += &alerts_text(r);
    out += &summary(r);
    out
}

/// The final line: how many alerts, in how many descriptors.
fn summary(r: &Report) -> String {
    let bad: BTreeSet<&str> = r.alerts.iter().map(|a| a.descriptor.as_str()).collect();
    format!("\n{} alerts in {} descriptors\n", r.alerts.len(), bad.len())
}

/// The lines of the alerts, grouped by descriptor.
fn alerts_text(r: &Report) -> String {
    let mut out = String::new();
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

fn id_list(ids: &[String]) -> String {
    let v: Vec<String> = ids.iter().map(|i| escape(i)).collect();
    format!("[{}]", v.join(","))
}

pub fn json(r: &Report, c: &Context) -> String {
    let alerts: Vec<String> = r.alerts.iter().map(alert_json).collect();
    format!(
        "{{\"path\":{},\"roots\":{},\"vocabulary\":{{\"words\":{},\"stones\":{},\"lexicon_classes\":{}}},\"visited\":{},\"documents\":{},\"stones\":{},\"ok\":{},\"alerts\":[{}]}}\n",
        escape(&r.target), r.roots, c.vocabulary_size, id_list(c.stones), id_list(c.lexicons),
        r.visited, r.documents, r.stones, r.alerts.is_empty(), alerts.join(",")
    )
}

/// The report of the check of an artifact from the wire (text).
pub fn artifact_text(r: &Report) -> String {
    let mut out = format!("checked: {} ({} bibliography entries)\n", r.target, r.roots);
    out += &alerts_text(r);
    out += &summary(r);
    out
}

/// The report of the check of an artifact from the wire (JSON).
pub fn artifact_json(r: &Report) -> String {
    let alerts: Vec<String> = r.alerts.iter().map(alert_json).collect();
    format!(
        "{{\"artifact\":{},\"entries\":{},\"ok\":{},\"alerts\":[{}]}}\n",
        escape(&r.target),
        r.roots,
        r.alerts.is_empty(),
        alerts.join(",")
    )
}
