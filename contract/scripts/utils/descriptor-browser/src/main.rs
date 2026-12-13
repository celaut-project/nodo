//! `descriptor-browser`: a terminal browser for `contract/descriptors`.
//!
//! It needs no node, no config and no database. See README.md.

mod app;
#[cfg(test)]
mod tests;
mod theme;
mod view;

use app::Browser;
use crossterm::event::{self, DisableMouseCapture, EnableMouseCapture, Event};
use crossterm::terminal::{
    disable_raw_mode, enable_raw_mode, EnterAlternateScreen, LeaveAlternateScreen,
};
use crossterm::ExecutableCommand;
use descriptor_browser::{locate_contract_dir, Descriptors};
use ratatui::backend::CrosstermBackend;
use ratatui::Terminal;
use std::io::{stdout, IsTerminal};
use std::path::PathBuf;

const USAGE: &str = "\
descriptor-browser [PATH]

Browse the descriptor files of the celaut contract in the terminal.

PATH  the contract folder (the one that holds descriptors/). A descriptors
      folder is also accepted. Default: the folder that NODO_CONTRACT_DIR
      names, then a contract/ folder above the working folder.

Keys: Up/Down move, Tab change pane, Enter open or follow a reference,
n/N select a reference, Backspace go back, b bibliography, / filter,
e errors, r reload, q quit.
";

/// The `descriptors/` folder for a path that the user gave.
fn descriptors_dir(path: PathBuf) -> PathBuf {
    let inner = path.join("descriptors");
    if inner.is_dir() {
        inner
    } else {
        path
    }
}

fn run() -> Result<(), String> {
    let mut path: Option<PathBuf> = None;
    for arg in std::env::args().skip(1) {
        match arg.as_str() {
            "--help" | "-h" => {
                print!("{USAGE}");
                return Ok(());
            }
            flag if flag.starts_with('-') => {
                return Err(format!("unknown option {flag}\n\n{USAGE}"))
            }
            _ if path.is_some() => return Err(format!("only one path is allowed\n\n{USAGE}")),
            _ => path = Some(PathBuf::from(arg)),
        }
    }
    if let Some(given) = &path {
        if !given.is_dir() {
            return Err(format!("{} is not a folder", given.display()));
        }
    }
    let explicit = path.or_else(|| {
        std::env::var_os(descriptor_browser::CONTRACT_DIR_ENV)
            .filter(|v| !v.is_empty())
            .map(PathBuf::from)
    });
    let contract = locate_contract_dir(
        explicit,
        std::env::current_exe().ok(),
        std::env::current_dir().ok(),
    )
    .map_err(|looked| {
        let list: Vec<String> = looked
            .iter()
            .map(|p| format!("  {}", p.display()))
            .collect();
        format!("no contract folder found. Looked in:\n{}", list.join("\n"))
    })?;
    let root = descriptors_dir(contract);
    let desc = Descriptors::load(&root);
    if desc.files.is_empty() && desc.errors.is_empty() {
        return Err(format!("no *.descriptor file under {}", root.display()));
    }
    if !stdout().is_terminal() {
        return Err("stdout is not a terminal".into());
    }
    let mut browser = Browser::new(root, desc);
    event_loop(&mut browser).map_err(|e| format!("terminal error: {e}"))
}

fn event_loop(browser: &mut Browser) -> std::io::Result<()> {
    enable_raw_mode()?;
    stdout().execute(EnterAlternateScreen)?;
    stdout().execute(EnableMouseCapture)?;
    // Leave the alternate screen if the program panics.
    let hook = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        let _ = disable_raw_mode();
        let _ = stdout().execute(DisableMouseCapture);
        let _ = stdout().execute(LeaveAlternateScreen);
        hook(info);
    }));
    let mut terminal = Terminal::new(CrosstermBackend::new(stdout()))?;
    let result = (|| {
        while !browser.quit {
            terminal.draw(|frame| view::draw(frame, browser))?;
            match event::read()? {
                Event::Key(key) => browser.key(key),
                Event::Mouse(mouse) => browser.mouse(mouse),
                _ => {}
            }
        }
        Ok(())
    })();
    disable_raw_mode()?;
    stdout().execute(DisableMouseCapture)?;
    stdout().execute(LeaveAlternateScreen)?;
    result
}

fn main() {
    if let Err(message) = run() {
        eprintln!("descriptor-browser: {message}");
        std::process::exit(2);
    }
}
