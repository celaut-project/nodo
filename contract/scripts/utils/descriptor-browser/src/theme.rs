//! Colours and text helpers.
//!
//! Copied from the TUI: the `dark` theme of `src/commands/tui/src/theme.rs`, the colour
//! functions and `section_block` and `selected_style` of `ui.rs`, and `truncate` and
//! `cell_width` of `docs.rs`. The theme is a constant: there is no config.

use ratatui::style::{Color, Style, Stylize};
use ratatui::text::Span;
use ratatui::widgets::Block;
use unicode_width::{UnicodeWidthChar, UnicodeWidthStr};

pub const ACCENT: Color = Color::Cyan;
pub const MUTED: Color = Color::DarkGray;
pub const LABEL: Color = Color::Gray;
pub const GOOD: Color = Color::Green;
pub const WARN: Color = Color::Yellow;
pub const TEXT: Color = Color::White;
pub const INVERSE_TEXT: Color = Color::Black;

/// A bordered block with a bold coloured title (`section_block` of the TUI).
pub fn section_block(title: impl Into<String>, color: Color) -> Block<'static> {
    Block::bordered()
        .title(Span::styled(
            title.into(),
            Style::default().fg(color).bold(),
        ))
        .border_style(Style::default().fg(color))
}

/// The style of the selected row (`selected_style` of the TUI).
pub fn selected_style() -> Style {
    Style::default().fg(INVERSE_TEXT).bg(ACCENT).bold()
}

fn cell_width(c: char) -> usize {
    if c == '\u{FE0F}' {
        1
    } else {
        c.width().unwrap_or(0)
    }
}

/// Cut `text` to `width` columns. A cut text ends with `…` (`truncate` of the TUI).
pub fn truncate(text: &str, width: usize) -> String {
    if text.width() <= width {
        return text.to_string();
    }
    let mut out = String::new();
    let mut used = 0;
    for c in text.chars() {
        let w = cell_width(c);
        if used + w + 1 > width {
            break;
        }
        out.push(c);
        used += w;
    }
    out.push('…');
    out
}
