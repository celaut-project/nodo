//! Drawing. Each function takes the `Browser` state and a `Frame`: there is no `App`.
//!
//! The layout follows the OFFER page of the TUI (`src/commands/tui/src/offer.rs`): a tree
//! on the left, a detail pane on the right, bordered panes, the focused border in the
//! accent colour. The text builders are new.

use crate::app::{trailer, Browser, Focus, Link, Mode, Row, PREVIEW_BYTES};
use crate::theme::*;
use descriptor_browser::{authoring_text, formal_parts, AuthoringPart, DescriptorFile};
use ratatui::layout::{Constraint, Layout, Rect};
use ratatui::style::{Style, Stylize};
use ratatui::text::{Line, Span};
use ratatui::widgets::Paragraph;
use ratatui::Frame;

pub const HELP: &str = "arrows move  Tab pane  Enter open/follow  n/N/click link  Bksp back  b biblio  / filter  e errors  r reload  q quit";

fn short_id(id: &str) -> String {
    match id.split_once(':') {
        Some((kind, digest)) => format!(
            "{}:{}",
            &kind[..kind.len().min(6)],
            &digest[..digest.len().min(12)]
        ),
        None => id.chars().take(20).collect(),
    }
}

pub fn draw(frame: &mut Frame, app: &mut Browser) {
    let area = frame.size();
    let [header, body, footer] = Layout::vertical([
        Constraint::Length(1),
        Constraint::Min(3),
        Constraint::Length(1),
    ])
    .areas(area);
    draw_header(frame, app, header);
    // The detail pane has 90% of the width when it has the keys: a formal is easier to read.
    let split = if app.focus == Focus::Detail {
        [10, 90]
    } else {
        [40, 60]
    };
    let [left, right] = Layout::horizontal(split.map(Constraint::Percentage)).areas(body);
    draw_list(frame, app, left);
    draw_detail(frame, app, right);
    draw_footer(frame, app, footer);
}

fn draw_header(frame: &mut Frame, app: &Browser, area: Rect) {
    let mut spans = vec![
        Span::styled(" descriptor-browser ", Style::default().fg(ACCENT).bold()),
        Span::styled(
            format!(
                "{}  {} files, {} errors",
                app.root.display(),
                app.desc.files.len(),
                app.desc.errors.len()
            ),
            Style::default().fg(MUTED),
        ),
    ];
    if !app.filter.is_empty() {
        spans.push(Span::styled(
            format!("  filter: {}", app.filter),
            Style::default().fg(WARN),
        ));
    }
    frame.render_widget(Paragraph::new(Line::from(spans)), area);
}

fn draw_footer(frame: &mut Frame, app: &Browser, area: Rect) {
    let width = area.width as usize;
    let line = if app.editing {
        Line::from(vec![
            Span::styled("/", Style::default().fg(ACCENT).bold()),
            Span::styled(app.filter.clone(), Style::default().fg(TEXT)),
            Span::styled("_", Style::default().fg(ACCENT)),
            Span::styled("   Enter keep  Esc clear", Style::default().fg(MUTED)),
        ])
    } else if !app.status.is_empty() {
        Line::styled(truncate(&app.status, width), Style::default().fg(WARN))
    } else {
        Line::styled(truncate(HELP, width), Style::default().fg(MUTED))
    };
    frame.render_widget(Paragraph::new(line), area);
}

fn pane_color(app: &Browser, pane: Focus) -> ratatui::style::Color {
    if app.focus == pane {
        ACCENT
    } else {
        MUTED
    }
}

fn row_line(app: &Browser, row: &Row, width: usize, selected: bool) -> Line<'static> {
    let (indent, mut text, style) = match row {
        Row::Folder {
            path,
            depth,
            count,
            open,
            class,
        } => {
            let name = path.rsplit('/').next().unwrap_or(path);
            let class = class
                .as_ref()
                .map(|c| format!(" [{c}]"))
                .unwrap_or_default();
            (
                *depth,
                format!("{} {name}/ ({count}){class}", if *open { "▾" } else { "▸" }),
                Style::default().fg(LABEL).bold(),
            )
        }
        Row::File { idx, depth } => {
            let file = &app.desc.files[*idx];
            let name = if app.filter.trim().is_empty() {
                file.name().to_string()
            } else {
                file.rel_name().to_string()
            };
            let mark = if file.is_document() { " [doc]" } else { "" };
            (*depth, format!("{name}{mark}"), Style::default().fg(TEXT))
        }
    };
    text = format!("{}{}", "  ".repeat(indent), text);
    let text = truncate(&text, width);
    if selected {
        let style = if app.focus == Focus::List {
            selected_style()
        } else {
            Style::default().fg(ACCENT).bold().reversed()
        };
        Line::styled(text, style)
    } else {
        Line::styled(text, style)
    }
}

fn draw_list(frame: &mut Frame, app: &mut Browser, area: Rect) {
    let title = if app.filter.trim().is_empty() {
        format!("DESCRIPTORS ({})", app.desc.files.len())
    } else {
        format!("MATCHES ({})", app.rows.len())
    };
    let block = section_block(title, pane_color(app, Focus::List));
    let inner = block.inner(area);
    frame.render_widget(block, area);
    app.list_height = inner.height as usize;
    let height = app.list_height.max(1);
    if app.selected < app.list_offset {
        app.list_offset = app.selected;
    } else if app.selected >= app.list_offset + height {
        app.list_offset = app.selected + 1 - height;
    }
    let lines: Vec<Line> = if app.rows.is_empty() {
        vec![Line::styled(
            if app.desc.files.is_empty() {
                "No descriptor files."
            } else {
                "No file matches the filter."
            },
            Style::default().fg(WARN),
        )]
    } else {
        app.rows
            .iter()
            .enumerate()
            .skip(app.list_offset)
            .take(height)
            .map(|(at, row)| row_line(app, row, inner.width as usize, at == app.selected))
            .collect()
    };
    frame.render_widget(Paragraph::new(lines), inner);
}

fn draw_detail(frame: &mut Frame, app: &mut Browser, area: Rect) {
    let (lines, link_line, link_rows) = detail_layout(app);
    let title = match app.mode {
        Mode::Detail => "DETAIL".to_string(),
        Mode::Bibliography => format!("BIBLIOGRAPHY ({})", app.links().len()),
        Mode::Errors => format!("ERRORS ({})", app.desc.errors.len()),
    };
    let block = section_block(title, pane_color(app, Focus::Detail));
    let inner = block.inner(area);
    frame.render_widget(block, area);
    app.detail_height = inner.height as usize;
    app.detail_area = (inner.x, inner.y, inner.width, inner.height);
    app.link_rows = link_rows;
    let height = app.detail_height.max(1);
    if app.follow_link {
        if let Some(at) = link_line {
            if at < app.scroll {
                app.scroll = at;
            } else if at >= app.scroll + height {
                app.scroll = at + 1 - height;
            }
        }
        app.follow_link = false;
    }
    app.scroll = app.scroll.min(lines.len().saturating_sub(height));
    let width = inner.width as usize;
    let shown: Vec<Line> = lines
        .into_iter()
        .skip(app.scroll)
        .take(height)
        .map(|line| clip(line, width))
        .collect();
    frame.render_widget(Paragraph::new(shown), inner);
}

/// Cuts a line to `width` columns, span by span.
fn clip(line: Line<'static>, width: usize) -> Line<'static> {
    let mut left = width;
    let mut spans = Vec::new();
    for span in line.spans {
        if left == 0 {
            break;
        }
        let text = truncate(&span.content, left);
        left = left.saturating_sub(unicode_width::UnicodeWidthStr::width(text.as_str()));
        spans.push(Span::styled(text, span.style));
    }
    Line::from(spans)
}

fn heading(text: String) -> Line<'static> {
    Line::styled(text, Style::default().fg(ACCENT).bold())
}

fn labelled(label: &str, value: String) -> Line<'static> {
    Line::from(vec![
        Span::styled(format!("{label}: "), Style::default().fg(LABEL)),
        Span::styled(value, Style::default().fg(TEXT)),
    ])
}

/// A text for a line: a control character shows as a dot. `\r` ends a line.
fn clean(text: &str) -> String {
    text.replace("\r\n", "\n")
        .replace('\r', "\n")
        .chars()
        .map(|c| {
            if c.is_control() && c != '\n' && c != '\t' {
                '·'
            } else {
                c
            }
        })
        .map(|c| if c == '\t' { ' ' } else { c })
        .collect()
}

fn numbered(text: &str, out: &mut Vec<Line<'static>>) {
    let rows: Vec<&str> = clean_lines(text);
    let width = rows.len().to_string().len();
    for (at, row) in rows.iter().enumerate() {
        out.push(Line::from(vec![
            Span::styled(format!("{:>width$} │ ", at + 1), Style::default().fg(MUTED)),
            Span::styled((*row).to_string(), Style::default().fg(TEXT)),
        ]));
    }
}

fn clean_lines(text: &str) -> Vec<&str> {
    // `text` is already clean: it only has `\n` as a break.
    if text.is_empty() {
        Vec::new()
    } else {
        text.strip_suffix('\n')
            .unwrap_or(text)
            .split('\n')
            .collect()
    }
}

/// The first bytes of a document as text, if it is text.
pub fn preview(bytes: &[u8]) -> Option<String> {
    let head = &bytes[..bytes.len().min(PREVIEW_BYTES)];
    let text = match std::str::from_utf8(head) {
        Ok(text) => text,
        // A cut inside a character at the end is fine.
        Err(e) if e.error_len().is_none() => std::str::from_utf8(&head[..e.valid_up_to()]).ok()?,
        Err(_) => return None,
    };
    if text.contains('\0') {
        return None;
    }
    Some(clean(text))
}

fn hex_dump(bytes: &[u8], out: &mut Vec<Line<'static>>) {
    for (at, chunk) in bytes[..bytes.len().min(256)].chunks(16).enumerate() {
        let hex: Vec<String> = chunk.iter().map(|b| format!("{b:02x}")).collect();
        let text: String = chunk
            .iter()
            .map(|b| {
                if (0x20..0x7f).contains(b) {
                    *b as char
                } else {
                    '.'
                }
            })
            .collect();
        out.push(Line::styled(
            format!("{:06x}  {:<47}  {}", at * 16, hex.join(" "), text),
            Style::default().fg(TEXT),
        ));
    }
}

fn link_lines(
    app: &Browser,
    links: &[Link],
    out: &mut Vec<Line<'static>>,
    rows: &mut Vec<usize>,
) -> Option<usize> {
    let mut selected_line = None;
    for (at, link) in links.iter().enumerate() {
        let chosen = at == app.link_sel;
        if chosen {
            selected_line = Some(out.len());
        }
        rows.push(out.len());
        let marker = if chosen { "> " } else { "  " };
        let (name, style) = match link.file {
            Some(file) => (
                app.desc.files[file].rel_name().to_string(),
                Style::default().fg(GOOD),
            ),
            None => (
                "(no file in this folder)".to_string(),
                Style::default().fg(WARN),
            ),
        };
        let mut style = style;
        if chosen {
            style = style.bold().reversed();
        }
        out.push(Line::from(vec![
            Span::styled(
                format!("{marker}{:>2} ", at + 1),
                Style::default().fg(ACCENT),
            ),
            Span::styled(name, style),
            Span::styled(
                format!("  {}", short_id(&link.id)),
                Style::default().fg(MUTED),
            ),
        ]));
    }
    selected_line
}

/// The lines of the detail pane, the line of the selected link, and the line of each link.
pub fn detail_layout(app: &Browser) -> (Vec<Line<'static>>, Option<usize>, Vec<usize>) {
    let mut rows = Vec::new();
    let mut out: Vec<Line<'static>> = Vec::new();
    if app.mode == Mode::Errors {
        if app.desc.errors.is_empty() {
            out.push(Line::styled(
                "No file has a format error.",
                Style::default().fg(GOOD),
            ));
        }
        for (rel, reason) in &app.desc.errors {
            out.push(Line::styled(rel.clone(), Style::default().fg(WARN).bold()));
            out.push(Line::styled(
                format!("  {reason}"),
                Style::default().fg(TEXT),
            ));
        }
        return (out, None, rows);
    }
    let Some(at) = app.current_file() else {
        return (folder_lines(app), None, rows);
    };
    let file = &app.desc.files[at];
    out.push(heading(file.rel.clone()));
    out.push(labelled("id", file.id.clone()));
    if let Some(class) = &file.class {
        out.push(labelled("class", class.clone()));
    }
    if file.is_document() {
        out.push(labelled("document", format!("{} bytes", file.formal.len())));
    }
    out.push(labelled(
        "tags",
        if file.tags.is_empty() {
            "(none)".into()
        } else {
            file.tags.join(", ")
        },
    ));
    out.push(Line::raw(""));
    let links = app.links();
    let mut link_line = None;
    if app.mode == Mode::Bibliography {
        out.push(heading(format!(
            "bibliography: {} files (closure, sorted by formal)",
            links.len()
        )));
        if links.is_empty() {
            out.push(Line::styled(
                "  (the file names no other file)",
                Style::default().fg(MUTED),
            ));
        }
        link_line = link_lines(app, &links, &mut out, &mut rows);
        return (out, link_line, rows);
    }
    if !file.prose.trim().is_empty() {
        for row in clean(&file.prose).lines() {
            out.push(Line::styled(row.to_string(), Style::default().fg(TEXT)));
        }
        out.push(Line::raw(""));
    }
    if file.is_document() {
        document_lines(file, &mut out);
        out.push(Line::raw(""));
    }
    out.push(heading(format!(
        "references ({}): n/N select, Enter follow",
        links.len()
    )));
    if links.is_empty() {
        out.push(Line::styled("  (none)", Style::default().fg(MUTED)));
    } else {
        link_line = link_lines(app, &links, &mut out, &mut rows);
    }
    if !file.is_document() {
        out.push(Line::raw(""));
        // The wire holds the formal as parts. The text that the reader sees is rebuilt
        // from them: each id is a reference on the wire, and here it is the id again.
        let parts = formal_parts(file.formal.text());
        let rebuilt = authoring_text(&parts);
        let refs = parts.iter().filter(|p| matches!(p, AuthoringPart::Id(_))).count();
        let text = clean(&String::from_utf8_lossy(&rebuilt));
        out.push(heading(format!(
            "formal ({} bytes, {} lines, {} parts, {} references)",
            rebuilt.len(),
            clean_lines(&text).len(),
            parts.len(),
            refs
        )));
        numbered(&text, &mut out);
    }
    (out, link_line, rows)
}

fn document_lines(file: &DescriptorFile, out: &mut Vec<Line<'static>>) {
    let shown = file.formal.len().min(PREVIEW_BYTES);
    match preview(file.formal.start()) {
        Some(text) => {
            out.push(heading(format!(
                "first {shown} of {} bytes, as text",
                file.formal.len()
            )));
            numbered(&text, out);
        }
        None => {
            out.push(heading(format!(
                "first {} of {} bytes, not text (hex)",
                file.formal.len().min(256),
                file.formal.len()
            )));
            hex_dump(file.formal.start(), out);
        }
    }
    out.push(Line::raw(""));
    match trailer(file.formal.end()) {
        Some(line) => {
            out.push(heading("stone".into()));
            out.push(Line::styled(
                String::from_utf8_lossy(line).into_owned(),
                Style::default().fg(TEXT),
            ));
        }
        None => out.push(Line::styled(
            "no id of a stone at the end",
            Style::default().fg(MUTED),
        )),
    }
}

fn folder_lines(app: &Browser) -> Vec<Line<'static>> {
    let mut out = Vec::new();
    let Some(Row::Folder {
        path, count, class, ..
    }) = app.rows.get(app.selected)
    else {
        out.push(Line::styled(
            "Nothing selected.",
            Style::default().fg(MUTED),
        ));
        return out;
    };
    out.push(heading(format!("{path}/")));
    out.push(labelled("files", count.to_string()));
    out.push(labelled(
        "class",
        class.clone().unwrap_or_else(|| "(none)".into()),
    ));
    out.push(Line::raw(""));
    match std::fs::read_to_string(app.root.join(path).join("REASON.md")) {
        Ok(text) => {
            out.push(heading("REASON.md of the folder".into()));
            for row in clean(&text).lines() {
                out.push(Line::styled(row.to_string(), Style::default().fg(TEXT)));
            }
        }
        Err(_) => out.push(Line::styled(
            "The folder has no REASON.md.",
            Style::default().fg(MUTED),
        )),
    }
    out
}
