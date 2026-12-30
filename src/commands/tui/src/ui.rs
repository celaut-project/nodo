use crate::app::{
    cpu_breakdown, format_bytes, format_bytes_compact, format_rate_compact, memory_breakdown,
    percent, segment_token, shorten, unix_now, App, DashboardStats, DemandByHour,
    ConfigEntry, DonationWallet, EditKind, InputMode, Instance, Money, Page,
    LedgerEarnings, PaymentRow, PriceEntry, ReputationEvent, ReputationTotals, Service,
    ServiceDetail,
};
#[cfg(test)]
use crate::app::PageGroup;
use crate::cell::{self, CellRow, Group, Lever, LeverStatus, Organelle};
use crate::layout_util::{display_width, fit_hints, truncate_ellipsis};
use crate::schedule;
use ratatui::{prelude::*, widgets::*};
use std::collections::{HashMap, HashSet};
use tui_tree_widget::{Tree, TreeItem};

// Every colour drawn in this file comes from `crate::theme` (issue #395).
//
// Functions rather than constants because the theme is chosen at startup from
// config/env/flag, and a `const` cannot be.

/// Selected tabs, focused borders, the node's own identity.
#[inline]
pub(crate) fn accent() -> Color {
    crate::theme::current().accent
}

/// Borders, dividers and help text: there to be read past rather than read.
#[inline]
pub(crate) fn muted() -> Color {
    crate::theme::current().muted
}

/// The name beside a value. Legible, unlike `muted`.
#[inline]
pub(crate) fn label_colour() -> Color {
    crate::theme::current().label
}

/// Working, healthy, running, local.
#[inline]
pub(crate) fn good() -> Color {
    crate::theme::current().good
}

/// Worth a look, not yet a problem.
#[inline]
pub(crate) fn warn() -> Color {
    crate::theme::current().warn
}

/// For the things that cost the operator something: a payment nobody acknowledged,
/// a deposit that was refused, a penalty. `warn` already means "look at this later".
#[inline]
pub(crate) fn bad() -> Color {
    crate::theme::current().bad
}

/// Ordinary text: a value, as opposed to the label beside it.
#[inline]
pub(crate) fn text_colour() -> Color {
    crate::theme::current().text
}

/// Text drawn *on* an accent or warning background, where `text` would be
/// unreadable.
#[inline]
fn inverse_text() -> Color {
    crate::theme::current().inverse_text
}

/// The background a popup paints over whatever it covers.
#[inline]
pub(crate) fn popup_background() -> Color {
    crate::theme::current().popup_background
}

/// The whole frame's background, painted before anything else.
#[inline]
fn background() -> Color {
    crate::theme::current().background
}

/// One of four hues for things that sit side by side and have to be told apart.
/// Indexed rather than named because the difference between them IS the meaning:
/// a field called "the colour of the donations card" would need a sibling for every
/// widget ever added.
#[inline]
fn series(index: usize) -> Color {
    crate::theme::current().series[index % 4]
}

pub fn render(app: &mut App, frame: &mut Frame) {
    // The frame's own background, before anything else. Without it every cell no
    // widget happens to cover keeps the terminal's colour, and a theme that cannot
    // set the background is a theme showing through to somebody else's palette.
    frame.render_widget(
        Block::default().style(Style::default().bg(background())),
        frame.size(),
    );

    // Remembered for the mouse: a click has only the coordinates, so the hit test needs
    // where things ended up this frame. Cleared here so a page without a table (or the
    // instances tree) cannot inherit the previous page's rows.
    app.tabs_area = Rect::ZERO;
    app.page_tabs_area = Rect::ZERO;
    app.list_area = Rect::ZERO;
    // Recomputed by whichever page draws a copyable id column/id line this frame
    // (issue: click-to-copy full IDs); every other page leaves both empty.
    app.id_column_x = None;
    app.id_copy_areas.clear();
    app.chat_card_buttons.clear();
    app.chat_attach_area = Rect::ZERO;
    app.chat_send_area = Rect::ZERO;
    app.peers_refresh_area = Rect::ZERO;
    app.peers_invite_area = Rect::ZERO;
    app.profile_button_area = Rect::ZERO;

    // Below the smallest size the pages are laid out for, say so instead of drawing
    // a tab bar squeezed to nothing over a table of one-character columns (issue
    // #453). The mouse is ignored while it shows -- whatever a page last recorded
    // for its hit tests is not on screen -- and the keys keep working, so `q` still
    // quits and the next resize redraws the page.
    app.too_small = crate::layout_util::too_small(frame.size());
    if app.too_small {
        crate::layout_util::draw_too_small(
            frame,
            frame.size(),
            Style::default().fg(text_colour()),
            Style::default().fg(warn()),
        );
        return;
    }

    // The page row only exists for a group that has more than one page. A row
    // holding a single already-selected title says nothing and costs the page below
    // it a line, so OVERVIEW, EARNINGS and LOGS get their space back.
    let page_row = if app.tabs.group().pages().len() > 1 { 1 } else { 0 };
    // The page takes what the tab rows and the footer leave, never the reverse: a
    // `Min` here larger than what is left let the solver take rows from the tab bar
    // instead, and the group titles were the first thing to vanish on a short
    // terminal. `too_small` above guarantees the page at least one table row.
    let layout = Layout::vertical([
        Constraint::Length(3),
        Constraint::Length(page_row),
        Constraint::Min(0),
        Constraint::Length(2),
    ])
    .split(frame.size());
    app.tabs_area = layout[0];
    app.page_tabs_area = if page_row > 0 { layout[1] } else { Rect::ZERO };

    draw_tabs(frame, app, layout[0]);
    if page_row > 0 {
        draw_page_tabs(frame, app, layout[1]);
    }
    match app.page() {
        Page::Overview => draw_overview(frame, app, layout[2]),
        Page::Instances => draw_instances(frame, app, layout[2]),
        Page::Tunnels => crate::tunnels::draw(frame, app, layout[2]),
        Page::Dead => crate::dead::draw(frame, app, layout[2]),
        Page::Packs => crate::packs::draw(frame, app, layout[2]),
        Page::Services if app.service_message.open => {
            crate::message_view::draw(frame, app, layout[2])
        }
        Page::Services => draw_services(frame, app, layout[2]),
        Page::Peers => crate::peers::draw(frame, app, layout[2]),
        Page::Clients => crate::clients::draw(frame, app, layout[2]),
        Page::Chat => crate::chat::draw(frame, app, layout[2]),
        Page::Earnings => draw_earnings(frame, app, layout[2]),
        Page::Ledger => crate::ledger::draw(frame, app, layout[2]),
        Page::Receipts => crate::receipts::draw(frame, app, layout[2]),
        Page::Claims => crate::claims::draw(frame, app, layout[2]),
        Page::Cell => draw_cell(frame, app, layout[2]),
        Page::Pricing => draw_pricing(frame, app, layout[2]),
        Page::Schedule => draw_schedule(frame, app, layout[2]),
        Page::Energy => draw_energy(frame, app, layout[2]),
        Page::Config => draw_config(frame, app, layout[2]),
        Page::Logs => draw_logs(frame, app, layout[2]),
        Page::Docs => crate::docs::draw(frame, app, layout[2]),
        Page::Offer => crate::offer::draw(frame, app, layout[2]),
    }
    draw_footer(frame, app, layout[3]);

    match app.input_mode {
        InputMode::Normal => {}
        InputMode::Confirm => draw_confirm_popup(frame, app),
        // The list of changes of a profile chosen in the deck stays in the deck's own
        // style. Every other confirmation, and the list on a terminal too small for
        // the deck, is the plain popup.
        InputMode::ConfirmWrites => {
            let deck = app.deck_confirm.and_then(|_| {
                crate::profile_deck_ui::layout(frame.size(), cell::profiles().len(), false)
            });
            match deck {
                Some(layout) => {
                    let zones = crate::profile_deck_ui::draw_confirm(frame, app, &layout);
                    app.deck_confirm_zones = Some(zones);
                }
                None => {
                    app.deck_confirm_zones = None;
                    draw_details_popup(frame, app)
                }
            }
        }
        InputMode::AcceptKya | InputMode::Details => draw_details_popup(frame, app),
        // The deck on a terminal big enough for it, the plain list otherwise.
        InputMode::PickProfile => {
            match crate::profile_deck_ui::layout(
                frame.size(),
                cell::profiles().len(),
                app.profile_first_run,
            ) {
                Some(layout) => {
                    crate::profile_deck_ui::draw(frame, app, &layout);
                    app.deck_zones = Some(layout);
                }
                None => {
                    app.deck_zones = None;
                    draw_profile_popup(frame, app)
                }
            }
        }
        InputMode::PickLeverKey => draw_lever_key_popup(frame, app),
        InputMode::EditAssets => draw_assets_popup(frame, app),
        InputMode::AddAsset => draw_asset_form_popup(frame, app),
        InputMode::ExecuteEnvs => crate::env_form::draw(frame, app),
        InputMode::PickChatPeer => crate::chat::draw_peer_picker(frame, app),
        InputMode::PickChatService => crate::chat::draw_service_picker(frame, app),
        InputMode::ContextMenu => crate::context_menu::draw(frame, app),
        // Drawn inline by `chat::draw` as part of the conversation pane, not as a
        // centered popup -- the docked compose box is the whole point (issue: TUI
        // chat/peers/clients redesign).
        InputMode::ComposeChatMessage => {}
        InputMode::Connect
        | InputMode::EditConfig
        | InputMode::AddConfigItem
        | InputMode::FilterConfig
        | InputMode::FilterLogs
        | InputMode::CreditClient
        | InputMode::AddCustomUnit
        | InputMode::NewChatTopic
        | InputMode::SearchDocs
        | InputMode::GetService
        | InputMode::NewTunnel
        | InputMode::NewClaim
        | InputMode::NewPack => draw_input_popup(frame, app),
    }
}

/// The top row: the five groups, one of which is open (issue #395).
///
/// Twelve tabs in one row was twelve titles to read, with the last cut off at 80
/// columns. Groups became the primary row and their pages the secondary one.
///
/// Labelled by the group rather than by its first page: a group named `INSTANCES`
/// would send somebody looking for CLIENTS past a label about instances.
fn draw_tabs(frame: &mut Frame, app: &App, area: Rect) {
    // The same choice of full or short titles the click hit test makes (issue #453).
    let row = crate::app::TabRow::groups(area.width);
    let titles = row
        .titles
        .iter()
        .map(|title| Line::from(*title))
        .collect::<Vec<_>>();
    let tabs = Tabs::new(titles)
        .block(Block::bordered().title(header_title(app, area.width)))
        .select(app.tabs.group().index())
        .style(Style::default().fg(muted()))
        .highlight_style(Style::default().fg(accent()).bold())
        .padding(row.pad(), row.pad())
        .divider(crate::app::TAB_DIVIDER);
    frame.render_widget(tabs, area);
}

/// The title on the tab bar's top border, on every page: whether the node is up and
/// how many peers, clients and instances it has. Said once, here, so no page has to
/// repeat it -- the Overview's cards break the figures down instead.
///
/// Segments are added in priority order while they fit, so a narrow terminal loses
/// the tail rather than a half-cut word. The tagline is the first thing to go.
fn header_title(app: &App, width: u16) -> Line<'static> {
    let health = service_health(&app.node_info.service_status);
    let count = |n: usize, one: &str, many: &str| format!("{n} {}", if n == 1 { one } else { many });
    let segments: Vec<Vec<Span<'static>>> = vec![
        vec![
            Span::styled(format!("{} ", health.glyph()), Style::default().fg(health.colour())),
            Span::styled(
                nonempty(&app.node_info.service_status, "checking…").to_uppercase(),
                Style::default().fg(health.colour()).bold(),
            ),
        ],
        vec![Span::styled(count(app.peers.items.len(), "peer", "peers"), Style::default().fg(text_colour()))],
        vec![Span::styled(
            count(app.clients.items.len(), "client", "clients"),
            Style::default().fg(text_colour()),
        )],
        vec![Span::styled(
            count(app.instances.items.len(), "instance", "instances"),
            Style::default().fg(text_colour()),
        )],
    ];
    const NAME: &str = " NODO ";
    const TAGLINE: &str = " operations console";
    const DIVIDER: &str = " │ ";
    // The two corners, and a space after the last segment so it does not run into
    // the border's line.
    let room = (width as usize).saturating_sub(3);
    let mut used = NAME.chars().count() + 1;
    let mut body: Vec<Span<'static>> = Vec::new();
    for (index, segment) in segments.into_iter().enumerate() {
        let segment_width: usize = segment.iter().map(|span| span.content.chars().count()).sum();
        let gap = if index == 0 { 0 } else { DIVIDER.chars().count() };
        if used + gap + segment_width > room {
            break;
        }
        if index > 0 {
            body.push(Span::styled(DIVIDER, Style::default().fg(muted())));
        }
        body.extend(segment);
        used += gap + segment_width;
    }
    let mut spans = vec![Span::styled(NAME, Style::default().fg(inverse_text()).bg(accent()).bold())];
    if used + TAGLINE.chars().count() + DIVIDER.chars().count() <= room {
        spans.push(Span::styled(TAGLINE, Style::default().fg(muted())));
        spans.push(Span::styled(DIVIDER, Style::default().fg(muted())));
    } else {
        spans.push(Span::raw(" "));
    }
    spans.extend(body);
    spans.push(Span::raw(" "));
    Line::from(spans)
}

/// The second row: the pages inside the open group, and only those.
///
/// Drawn only when the group holds more than one. `render` decides that and gives
/// this function no space otherwise, so the two cannot disagree about whether the
/// row exists.
///
/// Borderless rather than boxed: a second box would read as a second thing to
/// navigate rather than as the inside of the first.
fn draw_page_tabs(frame: &mut Frame, app: &App, area: Rect) {
    let group = app.tabs.group();
    let pages = group.pages();
    let selected = pages
        .iter()
        .position(|page| *page == app.page())
        .unwrap_or(0);
    let row = crate::app::TabRow::pages(group, area.width);
    let titles = row
        .titles
        .iter()
        .map(|title| Line::from(*title))
        .collect::<Vec<_>>();
    let tabs = Tabs::new(titles)
        .select(selected)
        .style(Style::default().fg(muted()))
        .highlight_style(Style::default().fg(text_colour()).bold().underlined())
        .padding(row.pad(), row.pad())
        .divider(crate::app::TAB_DIVIDER);
    frame.render_widget(tabs, area);
}

fn draw_overview(frame: &mut Frame, app: &App, area: Rect) {
    // The banner takes its rows off the top of the page and gives them back the
    // moment the condition is fixed, rather than reserving space for an alert that
    // is usually absent. A permanently empty strip above the cards would be a strip
    // the eye stops reading, which is precisely the failure being fixed.
    let banner_height = alert_banner_height(app, area.width);
    let area = if banner_height > 0 {
        let split =
            Layout::vertical([Constraint::Length(banner_height), Constraint::Min(0)]).split(area);
        draw_alert_banner(frame, app, split[0]);
        split[1]
    } else {
        area
    };
    if area.width >= OVERVIEW_GRID_WIDTH && area.height >= OVERVIEW_GRID_HEIGHT {
        draw_overview_grid(frame, app, area);
    } else {
        draw_overview_flow(frame, app, area);
    }
}

/// The Overview's cards, in the order they give way on a small terminal: who and
/// where this node is first, what it is running and holding next, the money and
/// the machine after that, and the one-line summaries of other pages last -- each of
/// those is a tab away.
///
/// No card for the node's state or its peer, client and instance counts: the
/// header carries those on every page, and a second copy here would be a second
/// place to disagree.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum OverviewCard {
    Node,
    Workload,
    Storage,
    Wallets,
    HostCapacity,
    NodeResources,
    PeerResources,
    Earnings,
    Schedule,
    Energy,
}

impl OverviewCard {
    const ALL: [OverviewCard; 10] = [
        OverviewCard::Node,
        OverviewCard::Workload,
        OverviewCard::Storage,
        OverviewCard::Wallets,
        OverviewCard::HostCapacity,
        OverviewCard::NodeResources,
        OverviewCard::PeerResources,
        OverviewCard::Earnings,
        OverviewCard::Schedule,
        OverviewCard::Energy,
    ];

    /// Rows the card needs to show everything it has to say right now, borders
    /// included. Measured from the same lines the card draws where those vary, so
    /// the flowing layout neither pads a short card nor clips a long one.
    fn height(self, app: &App) -> u16 {
        // A box's two borders; a summary's heading.
        let boxed = |lines: usize| lines as u16 + 2;
        let summary = |lines: usize| lines as u16 + 1;
        match self {
            OverviewCard::Node => 7,
            OverviewCard::Workload => 5,
            OverviewCard::Storage => 6,
            OverviewCard::HostCapacity => 9,
            OverviewCard::Wallets => boxed(wallets_lines(app).len()),
            OverviewCard::NodeResources => boxed(node_resources_lines(app).len()),
            OverviewCard::PeerResources => boxed(peer_resources_lines(app).len()),
            OverviewCard::Earnings => summary(earnings_summary_lines(app, u16::MAX).len()),
            OverviewCard::Schedule => summary(schedule_summary_lines(app).len()),
            OverviewCard::Energy => summary(energy_summary_lines(app, u16::MAX).len()),
        }
    }
}

/// The smallest page area the Overview's fixed grid is drawn in: the rows of
/// [`draw_overview_grid`], 7 + 9 + 3, which is what an 80×24 terminal leaves it.
/// Anything smaller flows instead, rather than having the grid clip its cards.
const OVERVIEW_GRID_WIDTH: u16 = 80;
const OVERVIEW_GRID_HEIGHT: u16 = 19;
/// The narrowest a card is drawn in the flowing layout: a metric label and a short
/// value.
const OVERVIEW_CARD_WIDTH: u16 = 26;

fn draw_overview_card(frame: &mut Frame, app: &App, card: OverviewCard, area: Rect) {
    match card {
        OverviewCard::Node => draw_card_as(frame, area, CardKind::Primary, "NODE", node_lines(app), accent()),
        OverviewCard::Workload => draw_card(
            frame,
            area,
            "WORKLOAD",
            vec![
                metric_line_right(
                    "Memory now",
                    format_bytes(app.stats.instance_memory_current),
                    area.width.saturating_sub(2),
                ),
                // Against what the instances reserved, not the host: this is how full
                // their own limits are. HOST CAPACITY has the host.
                meter_line(
                    app.stats.instance_memory_current,
                    app.stats.instance_memory_reserved,
                    area.width.saturating_sub(2),
                ),
                metric_line(
                    "Reserved",
                    format!(
                        "{} RAM / {} disk",
                        format_bytes(app.stats.instance_memory_reserved),
                        format_bytes(app.stats.instance_disk_reserved)
                    ),
                ),
            ],
            series(0),
        ),
        OverviewCard::Storage => draw_card(
            frame,
            area,
            "STORAGE",
            vec![
                metric_line_right(
                    "Host disk",
                    format!(
                        "{}% of {}",
                        percent(app.stats.disk_used, app.stats.disk_total),
                        format_bytes_compact(app.stats.disk_total)
                    ),
                    area.width.saturating_sub(2),
                ),
                meter_line(
                    app.stats.disk_used,
                    app.stats.disk_total,
                    area.width.saturating_sub(2),
                ),
                metric_line_right("Nodo data", format_bytes(app.stats.storage_bytes), area.width.saturating_sub(2)),
                metric_line_right("Services", app.services.items.len().to_string(), area.width.saturating_sub(2)),
            ],
            series(1),
        ),
        OverviewCard::Wallets => draw_ergo(frame, app, area),
        OverviewCard::HostCapacity => draw_health(frame, app, area),
        OverviewCard::NodeResources => draw_card(
            frame,
            area,
            "NODE · ANNOUNCED",
            node_resources_lines(app),
            series(0),
        ),
        OverviewCard::PeerResources => draw_card(
            frame,
            area,
            "TOTAL · UPPER BOUND",
            peer_resources_lines(app),
            series(1),
        ),
        // Each panel summarises a page that is otherwise a whole tab away, reading the
        // same state that page reads. Nothing here fetches: a summary with its own data
        // path can disagree with the page it summarises.
        OverviewCard::Earnings => draw_card_as(
            frame,
            area,
            CardKind::Summary,
            "EARNINGS",
            earnings_summary_lines(app, area.width.saturating_sub(2)),
            series(2),
        ),
        OverviewCard::Schedule => draw_card_as(
            frame,
            area,
            CardKind::Summary,
            "SCHEDULE",
            schedule_summary_lines(app),
            series(0),
        ),
        OverviewCard::Energy => draw_card_as(
            frame,
            area,
            CardKind::Summary,
            "ENERGY",
            energy_summary_lines(app, area.width.saturating_sub(2)),
            warn(),
        ),
    }
}

/// The NODE card: who and where this node is, which build, and what it draws. Its
/// state is not here: the header has it on every page.
fn node_lines(app: &App) -> Vec<Line<'static>> {
    let mut lines = Vec::new();
    lines.push(metric_line("Address", nonempty(&app.node_info.address, "—")));
    // Who this node *is* on the network, beside where it is. Every opinion it
    // publishes and every opinion published about it is keyed by this string, so it
    // is what an operator has to hand a peer to be vouched for -- and the screen
    // they leave open was the one place it could not be read. Shortened head-and-tail
    // by `shorten`, which is what makes an id comparable at a glance; `nodo info`
    // prints it whole.
    lines.push(metric_line(
        "Node id",
        shorten(nonempty(&app.node_info.node_id, "no identity yet"), 18),
    ));
    lines.push(metric_line("Version", shorten(nonempty(&app.node_info.version, "—"), 18)));
    lines.push(metric_line("Power", node_power_line(&app.node_energy)));
    lines.push(metric_line("Elec.", node_cost_line(&app.node_energy)));
    lines
}

/// Four cards across, three, then three: the Overview as it is drawn on a terminal
/// of at least 80×24.
fn draw_overview_grid(frame: &mut Frame, app: &App, area: Rect) {
    let rows = Layout::vertical([
        // NODE's five lines, the tallest of the top row, plus the card's own border.
        Constraint::Length(7),
        // HOST CAPACITY's CPU (title, bar, percentages) and RAM (the same, plus a
        // bytes line) breakdowns, plus the card's own border.
        Constraint::Length(9),
        // The summaries' heading and at least two lines; whatever is left over.
        Constraint::Min(3),
    ])
    .split(area);
    let top = Layout::horizontal([
        Constraint::Percentage(25),
        Constraint::Percentage(25),
        Constraint::Percentage(25),
        Constraint::Percentage(25),
    ])
    .split(rows[0]);
    // Wallets and host capacity, then everything this node can reach, itself and its
    // peers (issue #455) -- the machine this node is beside the machines it reaches.
    let thirds = [Constraint::Percentage(34), Constraint::Percentage(33), Constraint::Percentage(33)];
    let middle = Layout::horizontal(thirds).split(rows[1]);
    let summaries = Layout::horizontal(thirds).split(rows[2]);
    // In `OverviewCard::ALL` order. This node's own announcement closes the top row,
    // above the total it is part of, so the row of summaries holds only summaries.
    let areas = [
        top[0], top[1], top[2], middle[0], middle[1], top[3], middle[2],
        summaries[0], summaries[1], summaries[2],
    ];
    for (card, area) in OverviewCard::ALL.into_iter().zip(areas) {
        draw_overview_card(frame, app, card, area);
    }
}

/// The Overview on a terminal too small for the grid (issue #453): as many cards
/// across as are at least [`OVERVIEW_CARD_WIDTH`] wide, in [`OverviewCard::ALL`]
/// order, row after row while they fit. What does not fit is counted on the last
/// line rather than drawn as a stack of empty borders.
fn draw_overview_flow(frame: &mut Frame, app: &App, area: Rect) {
    const MIN_CARD_HEIGHT: u16 = 3;
    let across = (area.width / OVERVIEW_CARD_WIDTH).clamp(1, 4) as usize;
    let rows: Vec<&[OverviewCard]> = OverviewCard::ALL.chunks(across).collect();
    let mut y = area.y;
    let mut drawn = 0;
    for (index, row) in rows.iter().enumerate() {
        let left = area.bottom() - y;
        let last = index + 1 == rows.len();
        // A line for the "more" note under this row, unless it is the last one.
        let reserve = if last { 0 } else { 1 };
        let want = row.iter().map(|card| card.height(app)).max().unwrap_or(MIN_CARD_HEIGHT);
        let height = want.min(left.saturating_sub(reserve));
        if height < MIN_CARD_HEIGHT {
            break;
        }
        let row_area = Rect { x: area.x, y, width: area.width, height };
        let cells = Layout::horizontal(vec![Constraint::Ratio(1, across as u32); across]).split(row_area);
        for (card, cell) in row.iter().zip(cells.iter()) {
            draw_overview_card(frame, app, *card, *cell);
        }
        drawn += row.len();
        y += height;
    }
    let hidden = OverviewCard::ALL.len() - drawn;
    if hidden > 0 && y < area.bottom() {
        let note = format!("+{hidden} more card{} on a larger terminal", if hidden == 1 { "" } else { "s" });
        frame.render_widget(
            Paragraph::new(Span::styled(
                truncate_ellipsis(&note, area.width as usize),
                Style::default().fg(muted()),
            ))
            .alignment(Alignment::Center),
            Rect { x: area.x, y, width: area.width, height: 1 },
        );
    }
}

/// What this node announces it can run (issue #455): its own `Peer.resources`, as
/// `nodo resources --json` reports it -- the ceilings its peers read, one line per
/// architecture. An announcement, not the live machine: HOST CAPACITY is that.
fn node_resources_lines(app: &App) -> Vec<Line<'static>> {
    use crate::peer_resources::{format_cores, short_arch, Announced};
    let note = |text: &str, colour: Color| Line::from(Span::styled(text.to_string(), Style::default().fg(colour)));
    let own = &app.own_resources;
    let mut lines = Vec::new();
    match &own.announced {
        None if own.error.is_empty() => lines.push(note("reading…", muted())),
        None => {}
        Some(Announced::Undeclared) => lines.push(note("Announces none.", warn())),
        Some(Announced::Unreadable) => lines.push(note("Unreadable.", warn())),
        Some(Announced::Declared(offers)) => {
            let unstated = || "?".to_string();
            for offer in offers {
                lines.push(Line::from(vec![
                    Span::styled(format!("{:<6}", short_arch(&offer.arch)), Style::default().fg(label_colour())),
                    Span::styled(
                        format!(
                            "{}c {} {}",
                            offer.millicores.map(format_cores).unwrap_or_else(unstated),
                            offer.mem_bytes.map(format_bytes_compact).unwrap_or_else(unstated),
                            offer.disk_bytes.map(format_bytes_compact).unwrap_or_else(unstated),
                        ),
                        Style::default().fg(text_colour()).bold(),
                    ),
                ]));
            }
            // Peers holding a request to a benchmark skip an architecture with no
            // score for it, so an unmeasured one is worth saying.
            let unscored: Vec<&str> = offers
                .iter()
                .filter(|offer| offer.benchmark.is_empty())
                .map(|offer| short_arch(&offer.arch))
                .collect();
            if !unscored.is_empty() {
                lines.push(note(&format!("No scores: {}", unscored.join(", ")), warn()));
            }
        }
    }
    if !own.error.is_empty() {
        lines.push(note(&own.error, bad()));
    }
    lines
}

/// The optimistic upper bound on what this node can reach (issue #455): its own
/// announced ceilings plus every peer's, summed, one line per architecture. The
/// peers are the list the PEERS page draws, and this node's share is what the
/// NODE · ANNOUNCED card shows, so neither can disagree with the total.
///
/// Announcements only. This node's live machine is HOST CAPACITY; adding it here
/// would mix a measurement with announcements. Benchmarks are left out: they are
/// per-core rates, which do not add up -- the peer's detail card shows them.
fn peer_resources_lines(app: &App) -> Vec<Line<'static>> {
    use crate::peer_resources::{aggregate_with_own, format_cores, short_arch};
    let own_id = app.node_info.node_id.as_str();
    let total = aggregate_with_own(
        app.own_resources.announced.as_ref(),
        app.peers
            .items
            .iter()
            // A node never registers itself, but if one ever did, counting its own
            // machine as a peer's would double it.
            .filter(|peer| own_id.is_empty() || peer.id != own_id)
            .map(|peer| &peer.resources),
    );
    let note = |text: String, colour: Color| Line::from(Span::styled(text, Style::default().fg(colour)));
    let mut lines = Vec::new();
    // Most important first, since a short card clips from the bottom: the totals,
    // then who said nothing, then what the figures are. "Upper bound" is in the
    // card's title, so it is never the line that gets clipped.
    for (arch, row) in &total.per_arch {
        lines.push(Line::from(vec![
            Span::styled(format!("{:<6}", short_arch(arch)), Style::default().fg(label_colour())),
            Span::styled(
                format!(
                    "{}c {} {}",
                    format_cores(row.millicores),
                    format_bytes_compact(row.mem_bytes),
                    format_bytes_compact(row.disk_bytes),
                ),
                Style::default().fg(text_colour()).bold(),
            ),
            Span::styled(
                format!(
                    " ×{}{}",
                    row.peers,
                    // Some peer left a limit unstated: that column is short by it.
                    if row.partial > 0 { "*" } else { "" }
                ),
                Style::default().fg(muted()),
            ),
        ]));
    }
    if total.per_arch.is_empty() {
        lines.push(note(
            if total.peers() == 0 { "No peers yet." } else { "No peer announced resources." }.to_string(),
            muted(),
        ));
    }
    if !total.own_included {
        // Not read yet, or this node announces nothing: what is left is peers only.
        lines.push(note("This node not included.".to_string(), warn()));
    }
    let mut silent = Vec::new();
    if total.undeclared > 0 {
        silent.push(format!("{} undeclared", total.undeclared));
    }
    if total.unreadable > 0 {
        silent.push(format!("{} unreadable", total.unreadable));
    }
    if !silent.is_empty() {
        lines.push(note(silent.join(", "), warn()));
    }
    if !total.per_arch.is_empty() {
        lines.push(note("cores RAM disk ×nodes".to_string(), muted()));
        if total.per_arch.values().any(|row| row.partial > 0) {
            lines.push(note("* a limit left unstated".to_string(), muted()));
        }
        lines.push(note("maxima, not free capacity".to_string(), muted()));
    }
    lines
}

/// The EARNINGS page in five lines: what came in, over the windows that fit.
///
/// Summed across payment networks, which the page itself does not do: there the
/// total would be money the operator cannot spend as one sum, but here the question
/// is "is this node earning at all". The network count is named so the figure is not
/// read as a single balance.
fn earnings_summary_lines(app: &App, width: u16) -> Vec<Line<'static>> {
    if app.earnings.is_empty() {
        return vec![
            Line::from(Span::styled(
                "Nothing paid in yet.",
                Style::default().fg(muted()),
            )),
            Line::from(Span::styled(
                "Zero earned is a measurement, not a gap.",
                Style::default().fg(muted()),
            )),
        ];
    }

    let sum = |pick: fn(&LedgerEarnings) -> u128| -> u128 {
        app.earnings.iter().map(pick).sum()
    };
    let mut lines = vec![
        metric_line_right("Last day", app.money.format_raw(&sum(|e| e.day).to_string()), width),
        metric_line_right("Last week", app.money.format_raw(&sum(|e| e.week).to_string()), width),
        metric_line_right("Last month", app.money.format_raw(&sum(|e| e.month).to_string()), width),
        metric_line_right("All time", app.money.format_raw(&sum(|e| e.total).to_string()), width),
    ];

    // Named rather than folded into the totals: a network that keeps refusing
    // deposits is the operator's problem to see. It is money a client tried to pay
    // and this node could not validate, so nothing arrived for it.
    let refused = sum(|e| e.refused);
    if refused > 0 {
        lines.push(Line::from(vec![
            Span::styled(format!("{:<12}", "Refused"), Style::default().fg(label_colour())),
            Span::styled(
                app.money.format_raw(&refused.to_string()),
                Style::default().fg(bad()).bold(),
            ),
        ]));
    } else {
        lines.push(Line::from(Span::styled(
            format!(
                "across {} payment network{}",
                app.earnings.len(),
                if app.earnings.len() == 1 { "" } else { "s" }
            ),
            Style::default().fg(muted()),
        )));
    }
    lines
}

/// The SCHEDULE page in four lines: open or closed now, and when that changes.
///
/// Reads `schedule()`, the draft when one is being edited, so this agrees with the
/// SCHEDULE page rather than with disk. An unapplied edit is named: a summary that
/// quietly previewed one would report a schedule the node is not enforcing.
fn schedule_summary_lines(app: &App) -> Vec<Line<'static>> {
    let schedule = app.schedule();
    let now = app.now_minute;

    if !schedule.enabled {
        return vec![
            status_line("Hours", Health::Ok, "not enforced"),
            Line::from(Span::styled(
                "This node takes work at any hour.",
                Style::default().fg(muted()),
            )),
        ];
    }

    let open = schedule.contains(now);
    let mut lines = vec![status_line(
        "Right now",
        if open { Health::Ok } else { Health::Bad },
        if open { "OPEN" } else { "CLOSED" },
    )];

    lines.push(match schedule.minutes_until_flip(now) {
        Some(minutes) => metric_line(
            if open { "Closes in" } else { "Opens in" },
            format_duration_minutes(minutes),
        ),
        // `always_open` and a schedule with no usable window both land here, and they
        // are different facts. A window list that refuses every hour is a node that
        // takes no work at all, which is worth saying plainly rather than leaving as
        // a blank where a countdown belongs.
        None if open => metric_line("Closes in", "never — open all day"),
        None => metric_line("Opens in", "never — no hours set"),
    });

    let open_minutes: u32 = schedule
        .windows
        .iter()
        .map(|window| window.open_minutes() as u32)
        .sum();
    lines.push(metric_line(
        "Open for",
        format!(
            "{} a day · {} window{}",
            format_duration_minutes(open_minutes.min(u16::MAX as u32) as u16),
            schedule.windows.len(),
            if schedule.windows.len() == 1 { "" } else { "s" }
        ),
    ));
    lines.push(metric_line("At closing", schedule.on_close.as_str()));

    if app.schedule_is_dirty() {
        lines.push(Line::from(Span::styled(
            "unapplied edit — shown, not enforced",
            Style::default().fg(warn()),
        )));
    }
    lines
}

/// The ENERGY page in four lines: the draw, what it costs, and where it came from.
///
/// The source gets its own line because it is the difference between a reading and a
/// guess: `model` is an estimate from coefficients nobody may have measured, and a
/// `floor` misses whatever the counter does not cover. Neither is the machine's
/// consumption, and the number alone would present one as the other.
fn energy_summary_lines(app: &App, width: u16) -> Vec<Line<'static>> {
    let energy = &app.node_energy;
    if energy.watts.is_none() {
        return vec![
            Line::from(vec![
                Span::styled(format!("{:<12}", "Power"), Style::default().fg(label_colour())),
                Span::styled("unmeasured", Style::default().fg(muted()).bold()),
            ]),
            Line::from(Span::styled(
                "No sample yet, and none is guessed.",
                Style::default().fg(muted()),
            )),
            Line::from(Span::styled(
                "See the ENERGY page.",
                Style::default().fg(muted()),
            )),
        ];
    }

    let mut lines = vec![
        metric_line_right("Power", format_watts(energy.watts), width),
        metric_line_right("Electricity", node_cost_line(energy), width),
    ];

    // Today's total and the window's worst hour -- what a glance at this card is
    // for, next to the full trend on the ENERGY page itself (issue #442).
    let series = &app.energy_series;
    if !series.is_empty() {
        let today = if energy.price_per_kwh > 0.0 {
            let currency = if energy.currency.is_empty() {
                "USD"
            } else {
                energy.currency.as_str()
            };
            format!(
                "{:.2} kWh · {:.2} {currency}",
                series.today_kwh(),
                series.today_cost()
            )
        } else {
            format!("{:.2} kWh", series.today_kwh())
        };
        lines.push(metric_line_right("Today", today, width));
        // The 48h peak, and the last day or so of hourly peaks beside it when the card
        // is wide enough to hold a row of them: the shape, not just the worst point.
        let peak = format_watts(Some(series.peak_watts_over(48)));
        let room = (width as usize).saturating_sub(12 + peak.chars().count() + 2);
        let hourly: Vec<f64> = series.buckets.iter().map(|bucket| bucket.peak_watts).collect();
        let spark = if room >= 6 { sparkline(&hourly, room.min(24)) } else { String::new() };
        lines.push(if spark.is_empty() {
            metric_line_right("Peak 48h", peak, width)
        } else {
            Line::from(vec![
                Span::styled(format!("{:<12}", "Peak 48h"), Style::default().fg(label_colour())),
                Span::styled(peak, Style::default().fg(text_colour()).bold()),
                Span::raw("  "),
                Span::styled(spark, Style::default().fg(warn())),
            ])
        });
    }

    // The same qualifier `node_power_line` puts on the NODE card, on its own line
    // here because there is room for it to be read rather than skimmed past.
    let source = if energy.backend.is_empty() {
        "measured".to_string()
    } else if energy.backend == "model" {
        "model estimate — not measured".to_string()
    } else if energy.is_floor {
        format!("{} — a floor, not the whole machine", energy.backend)
    } else {
        energy.backend.clone()
    };
    // A guess or a partial count wears the warning glyph; a real reading is plain.
    lines.push(if energy.backend == "model" || energy.is_floor {
        Line::from(vec![
            Span::styled(format!("{} ", Health::Warn.glyph()), Style::default().fg(warn())),
            Span::styled(source, Style::default().fg(warn())),
        ])
    } else {
        Line::from(Span::styled(source, Style::default().fg(muted())))
    });

    if energy.price_per_kwh <= 0.0 {
        // Zero is the honest default rather than a missing value: a cost computed
        // from somebody else's tariff is a number nobody can act on.
        lines.push(Line::from(Span::styled(
            "no tariff set — watts only",
            Style::default().fg(muted()),
        )));
    }
    lines
}

/// Minutes as something a person reads: `45m`, `2h 30m`, `8h`.
///
/// Not `150 minutes`: these are countdowns, and reading one should not need
/// division.
fn format_duration_minutes(minutes: u16) -> String {
    let hours = minutes / 60;
    let rest = minutes % 60;
    match (hours, rest) {
        (0, minutes) => format!("{minutes}m"),
        (hours, 0) => format!("{hours}h"),
        (hours, minutes) => format!("{hours}h {minutes}m"),
    }
}

/// How many rows the ACTION REQUIRED banner needs; zero when nothing is wrong, so a
/// healthy OVERVIEW is exactly the page it was without it.
///
/// `width` is needed because these messages wrap. Measured rather than assumed: a
/// fixed row per alert silently truncated the second one.
fn alert_banner_height(app: &App, width: u16) -> u16 {
    if app.alerts.is_empty() {
        return 0;
    }
    let rows: usize = app
        .alerts
        .iter()
        .map(|alert| alert_banner_lines(&alert.summary, width).len())
        .sum();
    rows as u16 + 2
}

/// One alert's message, split into the lines it will actually occupy.
///
/// The single place that decides this, so `alert_banner_height` and
/// `draw_alert_banner` cannot disagree — they already did once, and the second
/// alert was silently cut off.
///
/// The badge occupies its full padded width on the first line, two columns more
/// than the word inside it.
fn alert_banner_lines(summary: &str, width: u16) -> Vec<String> {
    let inner = width.saturating_sub(2).max(1) as usize;
    let badge = ACTION_REQUIRED_TAG.chars().count();
    let first_width = inner.saturating_sub(badge).max(1);

    // Wrap the first line against the width left beside the badge, then the rest
    // against the full width, since continuation lines carry no badge.
    let all = wrapped(summary, first_width);
    let Some(first) = all.first().cloned() else {
        return vec![String::new()];
    };
    let rest = summary
        .strip_prefix(first.as_str())
        .map(str::trim_start)
        .unwrap_or("");
    let mut lines = vec![first];
    if !rest.is_empty() {
        lines.extend(wrapped(rest, inner));
    }
    lines
}

/// The tag that marks a line the operator has to act on. Matches `ACTION_REQUIRED`
/// in `src/utils/operator_alerts.py`, so the TUI and `nodo info` say the same words.
const ACTION_REQUIRED_TAG: &str = " ACTION REQUIRED ";

/// The things the operator has to act on, at the top of the first page they see.
///
/// Both conditions were already detected and written to `storage/app.log`, which
/// nobody opens until something is visibly broken. Drawn above everything, and gone
/// the moment they are fixed.
///
/// One line each: the full instructions are long and already in `.gateway_notice`
/// and `nodo info`.
fn draw_alert_banner(frame: &mut Frame, app: &App, area: Rect) {
    // Wrapped here rather than by `Paragraph::wrap`, so the lines drawn are exactly
    // the lines `alert_banner_height` counted. Letting the widget wrap independently
    // is what silently dropped the second alert: the box was sized for one row each
    // and the paragraph produced more.
    let mut lines: Vec<Line> = Vec::new();
    for alert in app.alerts.iter() {
        for (index, line) in alert_banner_lines(&alert.summary, area.width)
            .into_iter()
            .enumerate()
        {
            // The badge is drawn only where it actually is — on the first line of
            // each message. A continuation line that repeated the colour would read
            // as a second alert.
            if index == 0 {
                lines.push(Line::from(vec![
                    Span::styled(
                        ACTION_REQUIRED_TAG,
                        Style::default().fg(inverse_text()).bg(bad()).bold(),
                    ),
                    Span::styled(line, Style::default().fg(text_colour()).bold()),
                ]));
            } else {
                lines.push(Line::from(Span::styled(
                    line,
                    Style::default().fg(text_colour()).bold(),
                )));
            }
        }
    }
    frame.render_widget(
        Paragraph::new(lines).block(
            Block::bordered()
                .title(Span::styled(
                    " THIS NODE NEEDS YOU ",
                    Style::default().fg(bad()).bold(),
                ))
                .border_style(Style::default().fg(bad())),
        ),
        area,
    );
}

/// How much weight a card carries on the Overview.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum CardKind {
    /// What the operator opens the page to see: a rounded box in the accent colour.
    Primary,
    /// Supporting figures: the plain muted box every other page uses.
    Secondary,
    /// A one-glance summary of a page that is a tab away. No box, so it reads as a
    /// pointer rather than a place, and it gets the two border rows back.
    Summary,
}

pub(crate) fn draw_card<'a>(frame: &mut Frame, area: Rect, title: &str, lines: Vec<Line<'a>>, color: Color) {
    draw_card_as(frame, area, CardKind::Secondary, title, lines, color);
}

pub(crate) fn draw_card_as<'a>(
    frame: &mut Frame,
    area: Rect,
    kind: CardKind,
    title: &str,
    lines: Vec<Line<'a>>,
    color: Color,
) {
    match kind {
        CardKind::Primary | CardKind::Secondary => {
            let primary = kind == CardKind::Primary;
            let block = Block::bordered()
                .border_type(if primary { BorderType::Rounded } else { BorderType::Plain })
                .title(Span::styled(
                    format!(" {title} "),
                    Style::default().fg(color).bold(),
                ))
                .border_style(Style::default().fg(if primary { accent() } else { muted() }));
            let lines = fit_lines(lines, area.width.saturating_sub(2));
            frame.render_widget(Paragraph::new(lines).block(block), area);
        }
        CardKind::Summary => {
            if area.height == 0 {
                return;
            }
            let heading = format!("─ {title} ");
            let rule = "─".repeat((area.width as usize).saturating_sub(heading.chars().count() + 1));
            let split = Layout::vertical([Constraint::Length(1), Constraint::Min(0)]).split(area);
            frame.render_widget(
                Paragraph::new(Line::from(vec![
                    Span::styled(heading, Style::default().fg(color).bold()),
                    Span::styled(rule, Style::default().fg(muted())),
                ])),
                split[0],
            );
            // One column in from each edge, where a box's border would have been, so
            // two summaries side by side do not run into each other.
            let body = Rect { x: split[1].x + 1, width: split[1].width.saturating_sub(2), ..split[1] };
            frame.render_widget(Paragraph::new(fit_lines(lines, body.width)), body);
        }
    }
}

/// `lines` cut to `width` columns each, ending in `…` where anything was cut, so a
/// card too narrow for a value says so instead of ending mid-word as if that were
/// the whole of it. Styles are kept; only the span holding the cut is shortened.
fn fit_lines(lines: Vec<Line<'_>>, width: u16) -> Vec<Line<'_>> {
    let width = width as usize;
    lines
        .into_iter()
        .map(|mut line| {
            if line.width() <= width {
                return line;
            }
            let mut used = 0;
            let mut kept = Vec::new();
            for span in line.spans.drain(..) {
                let span_width = display_width(&span.content);
                if used + span_width < width {
                    used += span_width;
                    kept.push(span);
                    continue;
                }
                // This span holds the cut: what fits of it, then the ellipsis. The
                // ellipsis is appended first so a span that fills the line exactly,
                // with more after it, still shows that something was cut.
                let cut = truncate_ellipsis(&format!("{}…", span.content), width - used);
                kept.push(Span::styled(cut, span.style));
                break;
            }
            line.spans = kept;
            line
        })
        .collect()
}

pub(crate) fn metric_line(label: &str, value: impl Into<String>) -> Line<'static> {
    Line::from(vec![
        Span::styled(format!("{label:<12}"), Style::default().fg(label_colour())),
        Span::styled(value.into(), Style::default().fg(text_colour()).bold()),
    ])
}

/// Like [`metric_line`], with the value pushed to the right edge of `width` columns
/// so a column of figures lines up on its last digit and can be compared by eye.
/// Falls back to the left-aligned form when label and value do not both fit.
pub(crate) fn metric_line_right(label: &str, value: impl Into<String>, width: u16) -> Line<'static> {
    let value = value.into();
    let label_width = label.chars().count().max(12);
    let value_width = value.chars().count();
    let width = width as usize;
    if label_width + value_width > width {
        return metric_line(label, value);
    }
    Line::from(vec![
        Span::styled(format!("{label:<label_width$}"), Style::default().fg(label_colour())),
        Span::raw(" ".repeat(width - label_width - value_width)),
        Span::styled(value, Style::default().fg(text_colour()).bold()),
    ])
}

/// The last `width` readings as one row of block glyphs, scaled to their own maximum.
/// A zero reading is the lowest block rather than a gap, so the row never looks
/// broken; no readings at all is an empty string.
fn sparkline(values: &[f64], width: usize) -> String {
    const BLOCKS: [char; 8] = ['▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'];
    let tail = &values[values.len().saturating_sub(width)..];
    let peak = tail.iter().copied().fold(0.0_f64, f64::max);
    tail.iter()
        .map(|&value| {
            if peak <= 0.0 || !value.is_finite() {
                BLOCKS[0]
            } else {
                BLOCKS[((value / peak) * 7.0).round().clamp(0.0, 7.0) as usize]
            }
        })
        .collect()
}

/// The colour a load reads in: calm below 70%, worth a look to 90%, trouble past it.
fn load_colour(percent: u64) -> Color {
    match percent {
        0..=69 => good(),
        70..=89 => warn(),
        _ => bad(),
    }
}

/// A one-line meter `width` cells wide: `used` of `total`, in eighths of a cell so a
/// 2% change still moves it, coloured by [`load_colour`]. The unfilled part is the
/// same `░` the host-capacity bars use.
///
/// A zero `total` draws an empty track in `muted`: no capacity is known, and a
/// coloured fill would claim a reading nobody took.
fn meter_line(used: u64, total: u64, width: u16) -> Line<'static> {
    const PARTIAL: [&str; 8] = ["", "▏", "▎", "▍", "▌", "▋", "▊", "▉"];
    let width = width as u64;
    if total == 0 || width == 0 {
        return Line::from(Span::styled(
            "░".repeat(width as usize),
            Style::default().fg(muted()),
        ));
    }
    let eighths = (used.min(total) as u128 * width as u128 * 8 / total as u128) as u64;
    let (full, rest) = ((eighths / 8) as usize, (eighths % 8) as usize);
    let track = width as usize - full - usize::from(rest > 0);
    let fill = Style::default().fg(load_colour(percent(used, total)));
    Line::from(vec![
        Span::styled("█".repeat(full), fill),
        Span::styled(PARTIAL[rest], fill),
        Span::styled("░".repeat(track), Style::default().fg(muted())),
    ])
}

/// How a status reads, as a glyph and a colour.
///
/// The glyph differs as well as the colour: `mono` has one colour for everything,
/// and "running" must not look like "not running" there.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Health {
    Ok,
    Warn,
    Bad,
    Unknown,
}

impl Health {
    pub(crate) fn glyph(self) -> &'static str {
        match self {
            Health::Ok => "●",
            Health::Warn => "▲",
            Health::Bad => "✕",
            Health::Unknown => "○",
        }
    }

    pub(crate) fn colour(self) -> Color {
        match self {
            Health::Ok => good(),
            Health::Warn => warn(),
            Health::Bad => bad(),
            Health::Unknown => muted(),
        }
    }
}

/// A labelled status: the name, then a coloured glyph and the word.
pub(crate) fn status_line(label: &str, health: Health, text: impl Into<String>) -> Line<'static> {
    Line::from(vec![
        Span::styled(format!("{label:<12}"), Style::default().fg(label_colour())),
        Span::styled(format!("{} ", health.glyph()), Style::default().fg(health.colour())),
        Span::styled(text.into(), Style::default().fg(health.colour()).bold()),
    ])
}

/// What `nodo info` reports as the service state, as a [`Health`].
fn service_health(status: &str) -> Health {
    match status {
        "running" => Health::Ok,
        "not running" => Health::Bad,
        _ => Health::Unknown,
    }
}

/// One block per payment system this node offers, and never a total.
///
/// Two payment systems are two balances on different chains in different money, and
/// only one can pay any given peer: a sum would name a figure the operator cannot
/// spend, and picking one would hide the other.
fn draw_ergo(frame: &mut Frame, app: &App, area: Rect) {
    draw_card_as(frame, area, CardKind::Primary, "WALLETS", wallets_lines(app), series(2));
}

/// The WALLETS card's lines, apart from drawing them so the Overview's flowing
/// layout can size the card to them.
fn wallets_lines(app: &App) -> Vec<Line<'static>> {
    let mut lines: Vec<Line<'static>> = Vec::new();

    if app.node_info.wallets.is_empty() {
        lines.push(Line::from(Span::styled(
            "No payment system configured, so nobody can pay this node.",
            Style::default().fg(warn()),
        )));
    }

    for wallet in &app.node_info.wallets {
        let balance = format_wallet_balance(wallet.balance, &wallet.unit);
        let name = if wallet.ledger.is_empty() {
            "Wallet".to_string()
        } else {
            wallet.ledger.to_uppercase()
        };
        lines.push(Line::from(vec![
            Span::styled(format!("{name:<9}"), Style::default().fg(label_colour())),
            Span::styled(balance, Style::default().fg(series(2)).bold()),
        ]));
        lines.push(Line::from(Span::styled(
            format!(
                "  at   {}",
                shorten(nonempty(&wallet.address, "not configured"), 28)
            ),
            Style::default().fg(text_colour()),
        )));
        // Only when there is one: a contract that sweeps nowhere is the default, and a
        // "not configured" line per contract would be most of the card.
        if !wallet.cold_address.is_empty() {
            lines.push(Line::from(Span::styled(
                format!("  cold {}", shorten(&wallet.cold_address, 28)),
                Style::default().fg(text_colour()),
            )));
        }
    }

    lines.push(Line::from(Span::styled(
        format!(
            "Proof    {}",
            shorten(nonempty(&app.node_info.reputation_proof, "not registered"), 28)
        ),
        Style::default().fg(text_colour()),
    )));
    lines.push(Line::from(Span::styled(
        nonempty(
            &app.node_info.error,
            "On-chain, not node balances • every 60s",
        )
        .to_string(),
        Style::default().fg(if app.node_info.error.is_empty() {
            muted()
        } else {
            warn()
        }),
    )));
    lines
}

/// A balance with the unit the chain reported, or a dash when it could not be read.
///
/// The unit comes off the wire rather than being assumed: this card is no longer
/// Ergo's, and a hard-coded "ERG" beside a Bitcoin balance would be a lie about money.
fn format_wallet_balance(balance: Option<f64>, unit: &str) -> String {
    match balance {
        Some(amount) if unit.is_empty() => format!("{amount}"),
        Some(amount) => format!("{amount} {unit}"),
        None => "—".to_string(),
    }
}

fn draw_health(frame: &mut Frame, app: &App, area: Rect) {
    let block = Block::bordered()
        .title(Span::styled(
            " HOST CAPACITY ",
            Style::default().fg(warn()).bold(),
        ))
        .border_type(BorderType::Rounded)
        .border_style(Style::default().fg(accent()));
    let inner = block.inner(area);
    frame.render_widget(block, area);
    // CPU gets a title line of its own (the way a bare `Gauge` block already put
    // "CPU" above its bar) plus its bar and the three groups' percentages. RAM gets
    // the same three rows plus a fourth spelling out what each group actually is in
    // bytes -- kept because, unlike CPU's percentages, that figure says something the
    // row above it does not.
    let rows = Layout::vertical([Constraint::Length(1); 7]).split(inner);
    draw_cpu_breakdown(frame, rows[0], rows[1], rows[2], &app.stats);
    draw_memory_breakdown(frame, rows[3], rows[4], rows[5], rows[6], &app.stats);
}

/// The colour each breakdown bar's three groups are drawn in -- daemon, instances,
/// host -- reused between the bar itself and its legend, and between CPU and RAM, so
/// "daemon" means the same colour on both bars.
fn breakdown_colours() -> (Color, Color, Color) {
    (warn(), accent(), series(1))
}

/// One coloured run per group's share of `bar_width`, in group order, with whatever
/// is left of `total` drawn as the unfilled track -- the bar body both breakdowns
/// share. Widths are accumulated cumulatively (rather than scaled independently) so
/// the three runs plus the gap always add up to exactly `bar_width`, with any
/// rounding loss landing on the last group instead of opening a gap between runs.
fn draw_breakdown_bar(
    frame: &mut Frame,
    bar_area: Rect,
    groups: [u64; 3],
    total: u64,
    colours: (Color, Color, Color),
) {
    let bar_width = bar_area.width;
    let total = total.max(1);
    let mut used_so_far = 0u64;
    let mut width_so_far = 0u16;
    let mut segment = |amount: u64| -> u16 {
        used_so_far = used_so_far.saturating_add(amount).min(total);
        let width_now = ((used_so_far * bar_width as u64) / total).min(bar_width as u64) as u16;
        let width = width_now.saturating_sub(width_so_far);
        width_so_far = width_now;
        width
    };
    let widths = [segment(groups[0]), segment(groups[1]), segment(groups[2])];
    let free_w = bar_width.saturating_sub(width_so_far);

    frame.render_widget(
        Paragraph::new(Line::from(vec![
            Span::styled("█".repeat(widths[0] as usize), Style::default().fg(colours.0)),
            Span::styled("█".repeat(widths[1] as usize), Style::default().fg(colours.1)),
            Span::styled("█".repeat(widths[2] as usize), Style::default().fg(colours.2)),
            Span::styled("░".repeat(free_w as usize), Style::default().fg(muted())),
        ])),
        bar_area,
    );
}

/// CPU as OVERVIEW draws it, the same three-group shape `draw_memory_breakdown` uses
/// for RAM: the daemon's own cgroup, what running instances are using, and everything
/// else on the host, each a share of `cpu_percent` (already averaged across every
/// core). Whatever the bar leaves unfilled is host CPU that is simply idle.
fn draw_cpu_breakdown(
    frame: &mut Frame,
    title_area: Rect,
    bar_area: Rect,
    percent_area: Rect,
    stats: &DashboardStats,
) {
    let breakdown = cpu_breakdown(stats);
    let (daemon_colour, instances_colour, host_colour) = breakdown_colours();

    frame.render_widget(
        Paragraph::new(Span::styled("CPU", Style::default().fg(muted()))),
        title_area,
    );
    draw_breakdown_bar(
        frame,
        bar_area,
        [breakdown.daemon, breakdown.instances, breakdown.host_other],
        breakdown.total,
        (daemon_colour, instances_colour, host_colour),
    );
    frame.render_widget(
        // Cut with an ellipsis on a narrow card rather than mid-label.
        Paragraph::new(fit_lines(vec![Line::from(vec![
            Span::styled("Daemon ", Style::default().fg(muted())),
            Span::styled(
                format!("{}%", breakdown.daemon_percent()),
                Style::default().fg(daemon_colour).bold(),
            ),
            Span::styled("  Instances ", Style::default().fg(muted())),
            Span::styled(
                format!("{}%", breakdown.instances_percent()),
                Style::default().fg(instances_colour).bold(),
            ),
            Span::styled("  Host ", Style::default().fg(muted())),
            Span::styled(
                format!("{}%", breakdown.host_other_percent()),
                Style::default().fg(host_colour).bold(),
            ),
        ])], percent_area.width)),
        percent_area,
    );
}

/// RAM as OVERVIEW draws it: a title line, then one row of coloured blocks over
/// `memory_total`'s width -- daemon, then instances' reservations, then everything
/// else the host has resident -- followed by their percentages and, in bytes, what
/// each figure actually is. Whatever the bar leaves unfilled is free, exactly as the
/// gauge it replaced also left unfilled.
fn draw_memory_breakdown(
    frame: &mut Frame,
    title_area: Rect,
    bar_area: Rect,
    percent_area: Rect,
    bytes_area: Rect,
    stats: &DashboardStats,
) {
    let breakdown = memory_breakdown(stats);
    let (daemon_colour, instances_colour, host_colour) = breakdown_colours();

    frame.render_widget(
        Paragraph::new(Span::styled("RAM", Style::default().fg(muted()))),
        title_area,
    );
    draw_breakdown_bar(
        frame,
        bar_area,
        [breakdown.daemon, breakdown.instances_reserved, breakdown.host_other],
        breakdown.total,
        (daemon_colour, instances_colour, host_colour),
    );
    frame.render_widget(
        // Cut with an ellipsis on a narrow card rather than mid-label.
        Paragraph::new(fit_lines(vec![Line::from(vec![
            Span::styled("Daemon ", Style::default().fg(muted())),
            Span::styled(
                format!("{}%", breakdown.daemon_percent()),
                Style::default().fg(daemon_colour).bold(),
            ),
            Span::styled("  Instances ", Style::default().fg(muted())),
            Span::styled(
                format!("{}%", breakdown.instances_percent()),
                Style::default().fg(instances_colour).bold(),
            ),
            Span::styled("  Host ", Style::default().fg(muted())),
            Span::styled(
                format!("{}%", breakdown.host_other_percent()),
                Style::default().fg(host_colour).bold(),
            ),
        ])], percent_area.width)),
        percent_area,
    );
    frame.render_widget(
        Paragraph::new(truncate_ellipsis(
            &format!(
                "{} · {} · {} of {}",
                format_bytes(breakdown.daemon),
                format_bytes(breakdown.instances_reserved),
                format_bytes(breakdown.host_other),
                format_bytes(breakdown.total),
            ),
            bytes_area.width as usize,
        ))
        .style(Style::default().fg(muted())),
        bytes_area,
    );
}

/// The HOST CAPACITY panel's RAM bar: three groups of host memory rather than the one
/// gauge it replaced (the daemon's own cgroup, what running instances have reserved,
/// and everything else on the host).
#[cfg(test)]
mod ram_breakdown {
    use super::render;
    use crate::app::{App, Page};
    use ratatui::backend::TestBackend;
    use ratatui::Terminal;

    fn overview_screen(app: &mut App) -> String {
        app.tabs.select_page(Page::Overview);
        let mut terminal = Terminal::new(TestBackend::new(150, 30)).unwrap();
        terminal.draw(|frame| render(app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        (0..buffer.area.height)
            .map(|row| {
                (0..buffer.area.width)
                    .map(|column| buffer.get(column, row).symbol())
                    .collect::<String>()
            })
            .collect::<Vec<_>>()
            .join("\n")
    }

    /// A node with a daemon reading, running instances holding a reservation, and the
    /// rest of the host in between: OVERVIEW names all three groups rather than just
    /// the combined "used of total" the single RAM gauge used to print.
    #[test]
    fn the_three_groups_are_named_on_screen() {
        let mut app = App::new();
        app.stats.memory_total = 10_000;
        app.stats.memory_used = 8_000;
        app.stats.daemon_memory_used = 500;
        app.stats.instance_memory_reserved = 2_500;

        let screen = overview_screen(&mut app);

        for label in ["Daemon", "Instances", "Host"] {
            assert!(screen.contains(label), "no {label} group on screen:\n{screen}");
        }
        // 500/10_000, 2_500/10_000 and (8_000-500-2_500)/10_000.
        assert!(screen.contains("5%"), "{screen}");
        assert!(screen.contains("25%"), "{screen}");
        assert!(screen.contains("50%"), "{screen}");
    }

    /// The bar itself, not just its legend: three distinctly coloured runs of filled
    /// cells in reservation order (daemon, then instances, then the rest of the
    /// host), because a legend nobody can line up against the bar it describes is not
    /// much of a bar chart.
    #[test]
    fn the_bar_draws_three_differently_coloured_segments_in_order() {
        let mut app = App::new();
        app.stats.memory_total = 10_000;
        app.stats.memory_used = 8_000;
        app.stats.daemon_memory_used = 500;
        app.stats.instance_memory_reserved = 2_500;
        app.tabs.select_page(Page::Overview);
        let mut terminal = Terminal::new(TestBackend::new(150, 30)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        // The RAM bar is the row right below its own "RAM" title line -- found by
        // "RAM" followed by nothing but padding up to the card's right border, since
        // the bar no longer carries an inline label (RAM's title now sits on its own
        // line, the way CPU's already did). A plain `contains("RAM")` would also match
        // the WORKLOAD card's "Reserved ... RAM / ..." line, which has more text after
        // "RAM" than padding.
        let title_row = (0..buffer.area.height)
            .find(|row| {
                let line: String = (0..buffer.area.width)
                    .map(|column| buffer.get(column, *row).symbol())
                    .collect();
                line.find("RAM")
                    .map(|start| line[start + 3..].trim_start().starts_with('│'))
                    .unwrap_or(false)
            })
            .expect("a RAM title row");
        let row = title_row + 1;
        let colours: Vec<_> = (0..buffer.area.width)
            .filter(|column| buffer.get(*column, row).symbol() == "█")
            .map(|column| buffer.get(column, row).style().fg)
            .collect();
        assert!(!colours.is_empty(), "no filled cell on the bar row");

        let mut runs: Vec<_> = vec![colours[0]];
        for colour in &colours[1..] {
            if runs.last() != Some(colour) {
                runs.push(*colour);
            }
        }
        assert_eq!(
            runs.len(),
            3,
            "expected three coloured segments, drew {}:\n{colours:?}",
            runs.len()
        );
    }
}

/// The HOST CAPACITY panel's CPU bar: the same three-group shape as `ram_breakdown`,
/// with a title line of its own above the bar rather than folded into it (issue: CPU
/// already put its label on its own line via `Gauge`'s block; RAM's bar and this one
/// now match it).
#[cfg(test)]
mod cpu_breakdown_ui {
    use super::render;
    use crate::app::{App, Page};
    use ratatui::backend::TestBackend;
    use ratatui::Terminal;

    /// A daemon and some instances each using a slice of a core, and the rest of the
    /// host-wide reading is everyone else: the same three named groups RAM already
    /// gets, rather than the single unlabelled percentage the old CPU gauge drew.
    #[test]
    fn the_three_groups_are_named_on_screen() {
        let mut app = App::new();
        app.stats.cpu_percent = 52;
        app.stats.cpu_cores = 4;
        app.stats.daemon_cpu_percent = 4.0;
        app.stats.instance_cpu_percent = 200.0;
        app.tabs.select_page(Page::Overview);

        let mut terminal = Terminal::new(TestBackend::new(150, 30)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        let screen: String = (0..buffer.area.height)
            .map(|row| {
                (0..buffer.area.width)
                    .map(|column| buffer.get(column, row).symbol())
                    .collect::<String>()
            })
            .collect::<Vec<_>>()
            .join("\n");

        for label in ["Daemon", "Instances", "Host"] {
            assert!(screen.contains(label), "no {label} group on screen:\n{screen}");
        }
        // 4/4=1% daemon, 200/4=50% instances, 52-1-50=1% host.
        assert!(screen.contains("1%"), "{screen}");
        assert!(screen.contains("50%"), "{screen}");
    }

    /// The bar sits on its own line directly below the "CPU" title, the same shape
    /// RAM's bar now has, and still draws three distinctly coloured runs rather than
    /// the single hue the old `Gauge`-based bar drew.
    #[test]
    fn the_bar_is_its_own_line_below_the_title_and_draws_three_segments() {
        let mut app = App::new();
        // Wide enough shares (20% / 40% / 20%) that none rounds away to a zero-width
        // run on the bar -- unlike the first test's 1% daemon and host groups, which
        // exist for the legend but are too thin to ask a rendered bar to show.
        app.stats.cpu_percent = 80;
        app.stats.cpu_cores = 2;
        app.stats.daemon_cpu_percent = 40.0;
        app.stats.instance_cpu_percent = 80.0;
        app.tabs.select_page(Page::Overview);

        let mut terminal = Terminal::new(TestBackend::new(150, 30)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        // Found the same way `ram_breakdown` finds RAM's: "CPU" followed by nothing
        // but padding up to the card's border, so this doesn't match some other line
        // that happens to mention CPU.
        let title_row = (0..buffer.area.height)
            .find(|row| {
                let line: String = (0..buffer.area.width)
                    .map(|column| buffer.get(column, *row).symbol())
                    .collect();
                line.find("CPU")
                    .map(|start| line[start + 3..].trim_start().starts_with('│'))
                    .unwrap_or(false)
            })
            .expect("a CPU title row");
        let row = title_row + 1;
        let colours: Vec<_> = (0..buffer.area.width)
            .filter(|column| buffer.get(*column, row).symbol() == "█")
            .map(|column| buffer.get(column, row).style().fg)
            .collect();
        assert!(!colours.is_empty(), "no filled cell on the bar row");

        let mut runs: Vec<_> = vec![colours[0]];
        for colour in &colours[1..] {
            if runs.last() != Some(colour) {
                runs.push(*colour);
            }
        }
        assert_eq!(
            runs.len(),
            3,
            "expected three coloured segments, drew {}:\n{colours:?}",
            runs.len()
        );
    }
}

/// The INSTANCES table's columns, most important first by `priority` (issue #453).
///
/// What identifies the instance (name, id) and what it is doing to the machine
/// (service, CPU, time left, RAM) outlast who asked for it and what it is worth;
/// the virtualizer, the network rates and the burn rate go first, because the card
/// below repeats every one of them in full.
pub(crate) const INSTANCE_COLUMNS: [crate::layout_util::Column; 13] = {
    use crate::layout_util::Column;
    [
        Column::new("Name", Constraint::Length(14), 6, 0),
        Column::new("Location", Constraint::Length(12), 5, 6),
        Column::new("Instance", Constraint::Length(16), 8, 1),
        Column::new("Service", Constraint::Length(14), 7, 2),
        Column::new("Client", Constraint::Length(17), 7, 7),
        Column::new("Up", Constraint::Length(8), 4, 9),
        Column::new("Left", Constraint::Length(9), 5, 4),
        Column::new("VM", Constraint::Length(6), 3, 12),
        Column::new("CPU%", Constraint::Length(6), 4, 3),
        Column::new("RAM now/max", Constraint::Length(13), 9, 5),
        Column::new("Net ↓/↑ per s", Constraint::Length(13), 9, 10),
        Column::new("Balance", Constraint::Length(12), 8, 8),
        Column::new("Burn/h", Constraint::Min(10), 7, 11),
    ]
};

/// A table above the card describing its selected row, when the terminal may be too
/// short for both (issue #453).
///
/// The table comes first: it is how a row gets selected at all, and a card that
/// squeezed it off the screen would describe a row nobody can change. It keeps
/// `table_want` rows (border, header and a few rows) before the card grows; the
/// card gets up to `card_want` and only appears at all with room for one line
/// between its borders. Whatever is left after the card goes back to the table.
pub(crate) fn list_and_card(area: Rect, table_want: u16, card_want: u16) -> [Rect; 2] {
    const TABLE_MIN: u16 = 5;
    const CARD_MIN: u16 = 3;
    let heights = crate::layout_util::allocate_heights(
        area.height,
        &[(TABLE_MIN, table_want), (CARD_MIN, card_want)],
        &[0, 1],
    );
    let card = heights[1];
    let rects = crate::layout_util::stack(area, &[area.height - card, card]);
    [rects[0], rects[1]]
}

fn draw_instances(frame: &mut Frame, app: &mut App, area: Rect) {
    if app.instances_grouped {
        draw_instances_tree(frame, app, area);
        return;
    }
    // 18 = 16 detail lines + the block's two border rows. The card carries the figures
    // the row has no width for: the endpoint, the disk allocation, the vCPU allowance
    // the CPU% is measured against, the cumulative disk/net totals, the burn rate, the
    // attributed watts (issue #258), who requested the instance, what its balance
    // is worth in time, and the tunnels that reach it.
    //
    // Below the card, the selected instance's tunnels as a table of their own -- one
    // row per tunnel, the relationship `nodo tunnels --instance <id>` prints -- and
    // only when there is one: the card's Tunnels line says "none" otherwise.
    let (reaching, instance_label) = match app.instances.selected() {
        Some(instance) => (
            crate::tunnels::reaching(&app.tunnels.items, &instance.id, &instance.name)
                .into_iter()
                .cloned()
                .collect::<Vec<_>>(),
            if instance.name.trim().is_empty() { instance.id.clone() } else { instance.name.clone() },
        ),
        None => (Vec::new(), String::new()),
    };
    let tunnels_want = crate::tunnels::instance_tunnels_height(reaching.len());
    let (layout, tunnels_area) = if tunnels_want == 0 {
        (list_and_card(area, 8, 18), Rect::default())
    } else {
        // The table and the card keep their minimums first; the relationship table
        // takes what is left, up to a row per tunnel.
        let heights = crate::layout_util::allocate_heights(
            area.height,
            &[(5, 8), (3, 18), (3, tunnels_want)],
            &[0, 1, 2],
        );
        let rects = crate::layout_util::stack(
            area,
            &[area.height - heights[1] - heights[2], heights[1], heights[2]],
        );
        ([rects[0], rects[1]], rects[2])
    };
    if tunnels_area.height > 0 {
        crate::tunnels::draw_instance_tunnels(frame, &reaching, &instance_label, tunnels_area);
    }
    let rows = app
        .instances
        .items
        .iter()
        .map(|instance| {
            let location = if instance.is_local() {
                "local".to_string()
            } else {
                shorten(&instance.location, 14)
            };
            let location_style = if instance.is_local() {
                Style::default().fg(good())
            } else {
                Style::default().fg(warn())
            };
            let cells: Vec<TextCell> = vec![
                instance.name.clone().into(),
                TextCell::from(location).style(location_style),
                shorten(&instance.id, 18).into(),
                instance.service.clone().into(),
                // Whose work this is. `father_id` on its own is an opaque string that
                // could be a client, a parent instance or a dev launch -- the page
                // grouped by it and never said which.
                TextCell::from(instance.client.short())
                    .style(Style::default().fg(client_colour(&instance.client))),
                format_duration_compact(instance.age_secs).into(),
                // What the balance beside it is worth in time, which is the form the
                // question is actually asked in: "does this need topping up today".
                TextCell::from(format_duration_compact(instance.remaining_secs()))
                    .style(Style::default().fg(remaining_colour(instance))),
                instance.virtualizer.clone().into(),
                TextCell::from(format_cpu_percent(instance.usage.cpu_percent))
                    .style(Style::default().fg(cpu_load_color(instance))),
                // Used against allocated in one cell: two columns made the operator do the
                // division, which is the whole question being asked of this page.
                format!(
                    "{} / {}",
                    instance
                        .usage
                        .memory_current
                        .map(format_bytes_compact)
                        .unwrap_or_else(|| "—".to_string()),
                    format_bytes_compact(instance.memory_limit)
                )
                .into(),
                format!(
                    "{} / {}",
                    format_rate_compact(instance.usage.net_rx_rate),
                    format_rate_compact(instance.usage.net_tx_rate)
                )
                .into(),
                app.money.format_raw(&instance.balance).into(),
                format_burn_rate(instance.mu_per_hour, &app.money).into(),
            ];
            (cells, Style::default())
        })
        .collect();
    let local_count = app.instances.items.iter().filter(|i| i.is_local()).count();
    let remote_count = app.instances.items.len() - local_count;
    // `IP` moved off the table and onto the card. It is the one column here nobody
    // scans -- an endpoint is copied, not compared -- and the three columns that
    // replaced it each answer a question the page could not answer at all: whose
    // work this is, how long it has been running, and how long it can keep running.
    let (table, _) = fitted_table(
        &INSTANCE_COLUMNS,
        rows,
        layout[0],
        app.instances.state.selected().is_some(),
    );
    let table = table
        .block(section_block(
            format!(
                " INSTANCES • {} local • {} remote ",
                local_count, remote_count
            ),
            series(0),
        ))
        .highlight_style(selected_style())
        .highlight_symbol("▸ ");
    app.list_area = layout[0];
    frame.render_stateful_widget(table, layout[0], &mut app.instances.state);

    let money = &app.money;
    let detail = if let Some(instance) = app.instances.selected() {
        let mut lines = vec![
            metric_line("Instance", instance.id.clone()),
            metric_line(
                "Location",
                if instance.is_local() {
                    "local".to_string()
                } else {
                    format!("remote • peer {}", instance.location)
                },
            ),
            metric_line("Service", instance.service.clone()),
            metric_line("State", state_detail(instance)),
            // Spelled out rather than shortened: the card is where an operator
            // finds out *what kind* of requester this is, which the table's narrow
            // cell can only hint at.
            metric_line("Requested by", instance.client.detail()),
            metric_line("Started", started_detail(instance)),
            metric_line("Endpoint", nonempty(&instance.ip, "—")),
            metric_line("CPU", cpu_detail(instance)),
            metric_line(
                "RAM",
                format!(
                    "{} / {}",
                    instance
                        .usage
                        .memory_current
                        .map(format_bytes)
                        .unwrap_or_else(|| "—".to_string()),
                    format_bytes(instance.memory_limit)
                ),
            ),
            metric_line(
                "Disk",
                format!(
                    "read {} • wrote {} • {} allocated",
                    optional_bytes(instance.usage.disk_read_bytes),
                    optional_bytes(instance.usage.disk_write_bytes),
                    format_bytes(instance.disk_limit)
                ),
            ),
            metric_line("Net", net_detail(instance)),
            metric_line("Balance", money.format_raw(&instance.balance)),
            metric_line("Burn", burn_detail(instance, money)),
            metric_line("Energy", energy_detail(instance)),
        ];
        // What the node said about closing time when it launched this instance (#344).
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|elapsed| elapsed.as_secs() as i64)
            .unwrap_or(0);
        if let Some(closing) = closing_detail(instance, now) {
            lines.insert(4, metric_line("Closing", closing));
        }
        // `observe` attaches to a local process, so it is only offered for local
        // instances. Full id, so the line can be copied as-is.
        if instance.is_local() {
            lines.push(metric_line(
                "Live view",
                format!("nodo observe {}", instance.id),
            ));
        }
        // The way in from here that does not need a port of its own; `t` opens one.
        lines.push(metric_line(
            "Tunnels",
            crate::tunnels::instance_summary(&app.tunnels.items, &instance.id, &instance.name),
        ));
        lines
    } else {
        vec![Line::from(Span::styled(
            "Select an instance to inspect its complete identity and allocation.",
            Style::default().fg(muted()),
        ))]
    };
    draw_card(
        frame,
        layout[1],
        "SELECTED INSTANCE",
        detail,
        series(0),
    );
}

/// The `State` line: whether the VM runs, and how often the node started it again on
/// its own disk (issue #594). The count is what makes a crash loop visible: between two
/// turns the instance is back with the same id and address, and nothing else changes.
fn state_detail(instance: &Instance) -> String {
    if !instance.is_local() {
        return match instance.revive.suspended {
            Some(_) => "suspended on the peer • not charged until it runs again".to_string(),
            None => "the owning peer's to report".to_string(),
        };
    }
    let revive = &instance.revive;
    let state = match revive.suspended.as_deref() {
        None => "running".to_string(),
        Some("") => "suspended • VM stopped, disk kept".to_string(),
        Some("hibernated_by_window") => {
            "hibernated by the activity window • VM stopped, disk kept, wakes when it opens"
                .to_string()
        }
        Some(reason) => format!("suspended ({reason}) • VM stopped, disk kept"),
    };
    if revive.count == 0 {
        return state;
    }
    let last = match (&revive.last_reason, revive.last_age_secs) {
        (Some(reason), Some(secs)) => format!(
            ", last after {reason} {} ago",
            format_duration_compact(Some(secs as f64))
        ),
        (Some(reason), None) => format!(", last after {reason}"),
        (None, Some(secs)) => format!(", last {} ago", format_duration_compact(Some(secs as f64))),
        (None, None) => String::new(),
    };
    format!("{state} • revived {}×{last}", revive.count)
}

/// The `Closing` line (issue #344): what this node told the client about closing time at
/// launch, and how long is left to the close it announced. `None` for a remote instance
/// and for a row that holds no value.
///
/// Neither figure is a promise of a long life: the node can stop for a cause that is not
/// in its schedule. A window that put the instance down before the announced close is
/// shown as a broken commitment; the node logs it and never blocks the operator.
fn closing_detail(instance: &Instance, now: i64) -> Option<String> {
    if !instance.is_local() {
        return None;
    }
    let revive = &instance.revive;
    if revive.on_close.is_none() && revive.closes_at.is_none() {
        return None;
    }
    let action = revive.on_close.as_deref().unwrap_or("refuse");
    let mut text = match revive.closes_at.filter(|at| *at > 0) {
        None => format!("{action} • no close scheduled"),
        Some(at) if at <= now => format!("{action} • the announced close has passed"),
        Some(at) => format!(
            "{action} • closes in {}",
            format_duration_compact(Some((at - now) as f64))
        ),
    };
    let closed_early = matches!(
        (revive.suspended.as_deref(), revive.closes_at, revive.suspended_epoch),
        (Some("hibernated_by_window"), Some(at), Some(stopped))
            if at > 0 && stopped < at - CLOSING_CLOCK_SKEW_SECS
    );
    if closed_early {
        text.push_str(" • closed before the announced close");
    }
    Some(text)
}

/// The difference between two clocks that is not a broken commitment, in seconds.
const CLOSING_CLOCK_SKEW_SECS: i64 = 120;

/// The `Started` line: how long the instance has been up, and what is left of its
/// balance at the rate it is burning.
///
/// The two belong on one line because neither answers the operator's question
/// alone. "Up 3 days" says nothing about whether it is about to stop, and "2h left"
/// says nothing about whether that is normal for this instance.
///
/// The remaining figure is explicitly a projection at the *current* rate. The tick
/// prices reserved resources at present scarcity, so it moves when prices move or
/// when the instance is resized -- it answers "if nothing changes, how long", which
/// is the question asked before topping a balance up, and not a promise.
fn started_detail(instance: &Instance) -> String {
    let up = match instance.age_secs {
        Some(_) => format!("up {}", format_duration_compact(instance.age_secs)),
        // Every instance that predates the `launched_at` column. Named, so the
        // blank is a missing record rather than a broken field.
        None => "up — (started before this node recorded launch times)".to_string(),
    };
    match instance.remaining_secs() {
        Some(secs) => format!(
            "{up} • {} left at the current burn rate",
            format_duration_compact(Some(secs))
        ),
        None if !instance.is_local() => {
            format!("{up} • lifetime is the owning peer's to report")
        }
        // No rate yet, or a rate of zero. Both mean the balance is not being spent,
        // which is not a duration -- and "forever" would be a claim about prices
        // that have not been charged yet.
        None => format!("{up} • nothing charged yet, so no lifetime to project"),
    }
}

/// A duration for a table cell, at the coarsest unit that still says something.
///
/// `—` for `None`, which here means the fact was never recorded (an instance from
/// before `launched_at` existed) or has no answer (a remaining lifetime against no
/// burn rate). Never `0`: that is a real reading -- an instance whose balance is
/// already spent -- and it must not be what "unknown" looks like.
pub(crate) fn format_duration_compact(secs: Option<f64>) -> String {
    let Some(secs) = secs.filter(|secs| secs.is_finite() && *secs >= 0.0) else {
        return "—".to_string();
    };
    // Past a month the exact figure stops being a decision an operator makes today,
    // and a five-digit hour count is just noise in a narrow column.
    if secs >= 86_400.0 * 30.0 {
        return "30d+".to_string();
    }
    let total = secs.round() as u64;
    match total {
        0..=59 => format!("{total}s"),
        60..=3599 => format!("{}m", total / 60),
        3600..=86_399 => format!("{}h {:02}m", total / 3600, (total % 3600) / 60),
        _ => format!("{}d {}h", total / 86_400, (total % 86_400) / 3600),
    }
}

/// Colour for the `Left` cell: the point of the column is noticing an instance that
/// is about to stop, so the threshold is when an operator would have to act today.
///
/// Muted when there is no answer, so an unknown never reads as urgent.
fn remaining_colour(instance: &Instance) -> Color {
    match instance.remaining_secs() {
        None => muted(),
        Some(secs) if secs < 3600.0 => bad(),
        Some(secs) if secs < 86_400.0 => warn(),
        Some(_) => good(),
    }
}

/// Colour for the `Client` cell. A requester this node no longer knows is the one
/// worth picking out: it is an instance still holding resources and still burning a
/// balance for somebody who is not there to be billed or asked.
fn client_colour(client: &crate::app::InstanceClient) -> Color {
    match client {
        crate::app::InstanceClient::Client(_) => good(),
        crate::app::InstanceClient::Instance(_) => muted(),
        crate::app::InstanceClient::Dev(_) => accent(),
        crate::app::InstanceClient::Unknown(_) => warn(),
        crate::app::InstanceClient::None => muted(),
    }
}

/// A CPU reading for a table cell. `—` covers both "no cgroup to read" (delegated or
/// stopped) and "only one sample so far", which are equally not-a-measurement; a `0%`
/// there would claim the instance is idle.
fn format_cpu_percent(cpu_percent: Option<f64>) -> String {
    match cpu_percent {
        Some(value) if value.is_finite() => format!("{value:.0}%"),
        _ => "—".to_string(),
    }
}

/// Colour for the CPU cell: muted when there is no reading, and a warning once the
/// instance is within a tenth of its whole vCPU allowance — the point at which the
/// figure stops being informational and starts meaning "this one is throttling".
fn cpu_load_color(instance: &Instance) -> Color {
    match (instance.usage.cpu_percent, instance.cpu_allowance_percent()) {
        (None, _) => muted(),
        (Some(used), Some(allowance)) if allowance > 0.0 && used >= allowance * 0.9 => warn(),
        _ => good(),
    }
}

/// The CPU line for the detail card: what the instance is using, next to the allowance
/// that makes the number legible. `observe` reports cumulative core time, so `180%` is
/// unremarkable on a 2-vCPU guest and impossible on a 1-vCPU one — without the
/// allowance beside it the percentage cannot be judged.
fn cpu_detail(instance: &Instance) -> String {
    let used = format_cpu_percent(instance.usage.cpu_percent);
    match instance.cpu_allowance_percent() {
        Some(allowance) => format!(
            "{used} of {allowance:.0}% allowance ({:.2} vCPU)",
            instance.vcpus.unwrap_or(0.0)
        ),
        None => format!("{used} • no vCPU quota recorded"),
    }
}

/// The network line for the detail card: current rates plus the totals they accumulate
/// into. Orientation is the host tap's (see `InstanceUsage`), so `↓` is traffic the
/// host took *from* the VM.
fn net_detail(instance: &Instance) -> String {
    let rate = |value: Option<f64>| match value {
        Some(value) if value.is_finite() && value >= 0.0 => {
            format!("{}/s", format_bytes(value.round() as u64))
        }
        _ => "—".to_string(),
    };
    format!(
        "↓ {} ↑ {} • total {} / {}",
        rate(instance.usage.net_rx_rate),
        rate(instance.usage.net_tx_rate),
        optional_bytes(instance.usage.net_rx_bytes),
        optional_bytes(instance.usage.net_tx_bytes)
    )
}

fn optional_bytes(bytes: Option<u64>) -> String {
    bytes.map(format_bytes).unwrap_or_else(|| "—".to_string())
}

/// The `Burn/h` table cell: an hourly spend rate in the display unit, or `—` when the
/// instance has never been charged (a `0` there would claim it is free, not unknown).
/// A rate only needs formatting, not a second unit system, so it reuses `format_mu`.
fn format_burn_rate(mu_per_hour: Option<f64>, money: &Money) -> String {
    match mu_per_hour {
        Some(rate) if rate.is_finite() && rate >= 0.0 => money.format_mu(rate.round() as u64),
        _ => "—".to_string(),
    }
}

/// A power reading, in whole watts once there are enough of them for the decimals to
/// be noise. `—` covers "no sample" and "nothing to measure it with" alike; a `0 W`
/// there would claim the machine is drawing nothing.
fn format_watts(watts: Option<f64>) -> String {
    match watts {
        Some(value) if value.is_finite() && value >= 0.0 => {
            if value < 10.0 {
                format!("{value:.2} W")
            } else {
                format!("{value:.0} W")
            }
        }
        _ => "—".to_string(),
    }
}

/// The energy line for the detail card: what this guest drew, and how much of the
/// node's own figure that is. The share is against the whole machine, so two guests'
/// percentages plus the host's unattributed rest come to 100 — a guest using a
/// twentieth of one core reads as a twentieth of one core, not as the whole node.
fn energy_detail(instance: &Instance) -> String {
    match (instance.energy_watts, instance.energy_share) {
        (Some(watts), Some(share)) if watts.is_finite() && share.is_finite() => {
            format!(
                "{} · {:.0}% of node • CPU-share of measured draw",
                format_watts(Some(watts)),
                (share * 100.0).clamp(0.0, 100.0)
            )
        }
        _ => "— • no samples yet".to_string(),
    }
}

/// The NODE card's power line: the figure, and which source stands behind it.
///
/// Named rather than described: a package counter, a rail and a plug at the wall
/// measure different things, and `floor` says the number is short of the machine.
/// A combined source arrives already named for its parts (`rapl+nvml`).
fn node_power_line(energy: &crate::app::NodeEnergy) -> String {
    match energy.watts {
        Some(watts) if watts.is_finite() && watts >= 0.0 => {
            let kind = if energy.backend.is_empty() {
                "measured".to_string()
            } else if energy.backend == "model" {
                "model estimate".to_string()
            } else if energy.is_floor {
                format!("{} floor", energy.backend)
            } else {
                energy.backend.clone()
            };
            format!("{} · {}", format_watts(Some(watts)), kind)
        }
        _ => "—".to_string(),
    }
}

fn node_cost_line(energy: &crate::app::NodeEnergy) -> String {
    match energy.watts {
        Some(watts)
            if watts.is_finite() && watts >= 0.0 && energy.price_per_kwh > 0.0 =>
        {
            let per_hour = (watts / 1000.0) * energy.price_per_kwh;
            let currency = if energy.currency.is_empty() {
                "USD"
            } else {
                energy.currency.as_str()
            };
            format!("{per_hour:.4} {currency}/h")
        }
        Some(_) => "— • no tariff".to_string(),
        None => "—".to_string(),
    }
}

/// The burn line for the detail card: per-minute and per-hour, with the sample count
/// and age -- a rate from two stale samples must not read like a fresh one.
///
/// Prices *reserved* resources at current scarcity, so it is cost at present prices
/// rather than measured usage (#245), and the label says so.
fn burn_detail(instance: &Instance, money: &Money) -> String {
    match (instance.mu_per_minute, instance.mu_per_hour) {
        (Some(per_minute), Some(per_hour)) => {
            let samples = instance.consumption_samples.unwrap_or(0);
            let age = instance
                .consumption_age_secs
                .map(format_age_secs)
                .unwrap_or_else(|| "—".to_string());
            format!(
                "{} /min • {} /h • {} sample{} averaged, updated {} ago • reserved-resource cost at current prices",
                money.format_mu(per_minute.round().max(0.0) as u64),
                money.format_mu(per_hour.round().max(0.0) as u64),
                samples,
                if samples == 1 { "" } else { "s" },
                age,
            )
        }
        // No maintenance tick has charged this instance yet (or it is delegated).
        _ => "— • no samples yet".to_string(),
    }
}

/// A compact "how long ago" for the burn-rate average: seconds under a minute and a
/// half, then minutes, then hours, so an operator can tell a fresh figure from a stale one.
fn format_age_secs(secs: f64) -> String {
    let secs = secs.max(0.0);
    if secs < 90.0 {
        format!("{:.0}s", secs)
    } else if secs < 5400.0 {
        format!("{:.0}m", secs / 60.0)
    } else {
        format!("{:.1}h", secs / 3600.0)
    }
}

/// Render instances as a dependency tree grouped by `father_id`, porting the
/// Python `list_instances(groupable=True)` builder from commands/instances.py.
fn draw_instances_tree(frame: &mut Frame, app: &App, area: Rect) {
    let items = &app.instances.items;
    let inst_map: HashMap<&str, &Instance> = items
        .iter()
        .filter(|instance| !instance.id.is_empty())
        .map(|instance| (instance.id.as_str(), instance))
        .collect();

    // Group children under their parent; a father_id that is empty, "None", or
    // not present locally makes the node a root (mirrors the Python logic).
    let mut children: HashMap<&str, Vec<&str>> = HashMap::new();
    let mut has_parent: HashSet<&str> = HashSet::new();
    for instance in items.iter().filter(|instance| !instance.id.is_empty()) {
        let father = instance.father_id.as_str();
        if !father.is_empty() && father != "None" && inst_map.contains_key(father) {
            children.entry(father).or_default().push(instance.id.as_str());
            has_parent.insert(instance.id.as_str());
        }
    }
    let roots: Vec<&str> = items
        .iter()
        .filter(|instance| !instance.id.is_empty())
        .map(|instance| instance.id.as_str())
        .filter(|id| !has_parent.contains(id))
        .collect();

    // A root is only a root because its father is not another instance here. When that
    // father is one of our clients, say so: without it an instance a client started is
    // indistinguishable from one with no parent at all. Reuses the already-loaded
    // clients list (refreshed every sweep), so this costs no query.
    let client_ids: HashSet<&str> = app
        .clients
        .items
        .iter()
        .map(|client| client.id.as_str())
        .collect();

    let mut lines: Vec<Line> = Vec::new();
    let mut printed: HashSet<&str> = HashSet::new();
    for root in &roots {
        build_tree_lines(
            &app.money,
            root,
            0,
            &inst_map,
            &children,
            &client_ids,
            &mut printed,
            &mut lines,
        );
    }
    if lines.is_empty() {
        lines.push(Line::from(Span::styled(
            "No instances to display.",
            Style::default().fg(muted()),
        )));
    }

    frame.render_widget(
        Paragraph::new(lines)
            .block(section_block(
                format!(
                    " INSTANCE DEPENDENCY TREE • {} nodes • g toggles flat view ",
                    inst_map.len()
                ),
                series(0),
            ))
            .wrap(Wrap { trim: false }),
        area,
    );
}

// Eight, counting the recursion's own bookkeeping (`printed`, `lines`). A context
// struct to carry them would be more code than the function it serves.
#[allow(clippy::too_many_arguments)]
fn build_tree_lines<'a>(
    money: &Money,
    node_id: &'a str,
    depth: usize,
    inst_map: &HashMap<&'a str, &'a Instance>,
    children: &HashMap<&'a str, Vec<&'a str>>,
    client_ids: &HashSet<&str>,
    printed: &mut HashSet<&'a str>,
    lines: &mut Vec<Line<'static>>,
) {
    if printed.contains(node_id) {
        return;
    }
    printed.insert(node_id);
    let Some(instance) = inst_map.get(node_id) else {
        return;
    };

    let indent = "    ".repeat(depth);
    let marker = if depth == 0 { "● " } else { "└─ " };
    let label = if instance.name.is_empty() {
        shorten(&instance.id, 20)
    } else {
        instance.name.clone()
    };
    let location = if instance.is_local() {
        "local".to_string()
    } else {
        format!("peer {}", shorten(&instance.location, 12))
    };
    let mut spans = vec![
        Span::raw(format!("{indent}{marker}")),
        Span::styled(label, Style::default().fg(text_colour()).bold()),
        Span::styled(format!("  [{}]", instance.service), Style::default().fg(muted())),
        Span::styled(
            format!("  {location}"),
            Style::default().fg(if instance.is_local() { good() } else { warn() }),
        ),
        Span::styled(
            format!("  balance {}", money.format_raw(&instance.balance)),
            Style::default().fg(accent()),
        ),
    ];
    // Only roots can have a father this tree does not already show: a child is nested
    // here precisely because its father is another instance above it.
    if depth == 0 {
        if let Some(parent) = external_parent_label(instance, client_ids) {
            spans.push(parent);
        }
    }
    lines.push(Line::from(spans));

    if let Some(kids) = children.get(node_id) {
        for kid in kids {
            build_tree_lines(
                money,
                kid,
                depth + 1,
                inst_map,
                children,
                client_ids,
                printed,
                lines,
            );
        }
    }
}

/// Who started an instance whose father is not another instance on this node. `None`
/// when it has no father, or one this node runs (the tree already nests those).
///
/// Mirrors the `internal_service`/`client`/`unknown` split in
/// `src/commands/instances.py`.
fn external_parent_label(instance: &Instance, client_ids: &HashSet<&str>) -> Option<Span<'static>> {
    let father = instance.father_id.as_str();
    if father.is_empty() || father == "None" {
        return None;
    }
    Some(if client_ids.contains(father) {
        Span::styled(
            format!("  ← client {}", shorten(father, 20)),
            Style::default().fg(series(1)),
        )
    } else {
        // A father that is neither a local instance nor a known client: the row still
        // says where it came from, rather than reading as "started by nobody".
        Span::styled(
            format!("  ← {} (unknown)", shorten(father, 20)),
            Style::default().fg(muted()),
        )
    })
}

/// The SERVICES table's columns (issue #453): the tag an operator recognises and the
/// id they would paste outlast the two sizes, and the size a transfer costs outlasts
/// the one the local disk does.
///
/// The last column is the verdict of this node (issue #701): `✓` it runs the service,
/// `✗` it does not, `—` the operator did not open the message of the service yet. The
/// two sizes give way before it, because it answers "can I run this?". It is the first
/// column to give way after the sizes, and it shows only when it fits.
pub(crate) const SERVICE_COLUMNS: [crate::layout_util::Column; 5] = {
    use crate::layout_util::Column;
    [
        Column::new("Tag", Constraint::Length(28), 8, 0),
        Column::new("Content ID", Constraint::Min(38), 12, 1),
        Column::new("Stored here", Constraint::Length(13), 7, 4),
        Column::new("With blocks", Constraint::Length(14), 7, 3),
        Column::new("Runs", Constraint::Length(5), 4, 2),
    ]
};

fn draw_services(frame: &mut Frame, app: &mut App, area: Rect) {
    // The card grows with the selected service's reputation history, and yields to the
    // table when the terminal is short, like the peer and client cards.
    let runs = app.services.selected().and_then(|service| app.service_message.verdict_of(&service.id));
    let card = service_detail_lines(app.services.selected(), app.service_detail.as_ref(), runs);
    let layout = list_and_card(area, 8, (card.len() as u16 + 2).max(5));
    let rows = app
        .services
        .items
        .iter()
        .map(|service| {
            let cells: Vec<TextCell> = vec![
                service.tag.clone().into(),
                service.id.clone().into(),
                format_bytes(service.size_bytes).into(),
                TextCell::from(format_total_size(service))
                    .style(Style::default().fg(total_size_colour(service))),
                {
                    let (symbol, colour) = app.service_message.verdict_symbol(&service.id);
                    TextCell::from(symbol.to_string()).style(Style::default().fg(colour).bold())
                },
            ];
            (cells, Style::default())
        })
        .collect();
    // "Stored here" is what this service adds to the disk; "With blocks" is what it
    // weighs. The two differ by every byte it shares with another service, which
    // for a service whose bulk is one large layer is nearly all of it -- so a
    // single figure was answering one of two quite different questions without
    // saying which.
    let (table, _) = fitted_table(
        &SERVICE_COLUMNS,
        rows,
        layout[0],
        app.services.state.selected().is_some(),
    );
    let table = table
        .block(section_block(
            format!(" SERVICES • {} available ", app.services.items.len()),
            series(1),
        ))
        .highlight_style(selected_style())
        .highlight_symbol("▸ ");
    app.list_area = layout[0];
    frame.render_stateful_widget(table, layout[0], &mut app.services.state);

    frame.render_widget(
        Paragraph::new(card)
            .block(section_block(" SELECTED SERVICE ", series(1)))
            .style(Style::default().fg(text_colour())),
        layout[1],
    );
}

/// The `With blocks` cell: the whole service, or `—` when it could not be totalled.
///
/// Never a partial figure. A total silently short by a block it could not find is
/// the same number as one from a service that has none, and it reads as a
/// measurement rather than as a failure to measure.
fn format_total_size(service: &Service) -> String {
    service
        .total_size_bytes
        .map(format_bytes)
        .unwrap_or_else(|| "—".to_string())
}

/// Colour for that cell: muted where the blocks add nothing (the service is all its
/// own bytes, so the two columns agree) and accented where they are most of it --
/// which is the case the column exists to make visible.
fn total_size_colour(service: &Service) -> Color {
    match service.total_size_bytes {
        None => muted(),
        Some(total) if total > service.size_bytes.saturating_mul(2) => accent(),
        Some(_) => text_colour(),
    }
}

/// The card's size line: both figures, and what the difference between them is.
///
/// Spelled out here because "stored" and "with blocks" are not self-explanatory
/// from two numbers -- the point is that the second is not disk this service would
/// free, it is what the service would weigh as a file, and where the gap comes from.
fn size_detail(service: &Service) -> String {
    match service.total_size_bytes {
        None => format!(
            "{} stored • total unknown (a block it names is missing)",
            format_bytes(service.size_bytes)
        ),
        Some(total) if total <= service.size_bytes => {
            format!("{} • no shared blocks", format_bytes(service.size_bytes))
        }
        Some(total) => format!(
            "{} stored here • {} with its blocks, which are shared",
            format_bytes(service.size_bytes),
            format_bytes(total)
        ),
    }
}

/// The selected service: what it is, and how it has behaved here.
///
/// The reputation is the service's own, over every instance of it that ever ran
/// here: an instance is gone minutes after it misbehaves, so a score tied to one
/// would answer nothing the next time the service is started.
///
/// `runs` is what the kept message says of this node: `Some(true)` it runs the service,
/// `Some(false)` it does not, `None` the verdict was not computed (press `m`).
fn service_detail_lines(
    service: Option<&Service>,
    detail: Option<&ServiceDetail>,
    runs: Option<bool>,
) -> Vec<Line<'static>> {
    let Some(service) = service else {
        return vec![Line::from(Span::styled(
            "Select a service, then press e to execute it.",
            Style::default().fg(muted()),
        ))];
    };

    let mut lines = vec![
        Line::from(Span::styled(
            service.id.clone(),
            Style::default().fg(text_colour()),
        )),
        Line::from(Span::styled(
            format!(
                "{} • {}",
                nonempty(&service.tag, "untagged"),
                size_detail(service)
            ),
            Style::default().fg(text_colour()),
        )),
    ];

    let (symbol, colour, note) = match runs {
        Some(true) => ('\u{2713}', good(), ""),
        Some(false) => ('\u{2717}', warn(), ""),
        None => ('\u{2014}', muted(), "  (press m to compute)"),
    };
    lines.push(Line::from(vec![
        Span::styled("This node runs it: ", Style::default().fg(text_colour())),
        Span::styled(symbol.to_string(), Style::default().fg(colour).bold()),
        Span::styled(note, Style::default().fg(muted())),
    ]));

    let Some(detail) = detail.filter(|detail| detail.service_id == service.id) else {
        return lines;
    };

    lines.push(metric_line(
        "Reputation",
        detail
            .score
            .map(|score| score.to_string())
            // Never scored is not the same as scored to zero, and an operator choosing
            // a service should be able to tell the two apart.
            .unwrap_or_else(|| "not scored yet".to_string()),
    ));
    if !detail.events.is_empty() {
        lines.extend(reputation_event_lines(&detail.events));
    }
    lines
}


/// The two things a node earns by being up: money, and the network's opinion of it.
///
/// Drawn apart because they are different kinds of quantity. Money is a flow, read
/// over windows. Reputation is a stock -- what is staked now -- and the chain cannot
/// say when it was earned, since a proof re-dates its opinions when it republishes.
/// A window over those dates would measure submission cadence while reading like the
/// money above it.
fn draw_earnings(frame: &mut Frame, app: &mut App, area: Rect) {
    const MIN_OPINIONS_HEIGHT: u16 = 4;
    let notes = reputation_lines(app);
    // What leaves belongs next to what came in: the donation is a share of the money
    // in the card above, and an operator reading one figure needs the other to make
    // sense of it.
    let donations = donation_lines(app);
    // Two borders, the header, the blank line `header_row` puts under it, and a row
    // per payment network -- one placeholder row when there is none.
    let table_height = app.earnings.len().max(1) as u16 + 4;
    let donations_height = donations.len() as u16 + 2;
    let notes_height = notes.len() as u16 + 2;
    let fixed = table_height + donations_height + notes_height;
    let rows = if fixed + MIN_OPINIONS_HEIGHT <= area.height {
        Layout::vertical([
            Constraint::Length(table_height),
            Constraint::Length(donations_height),
            Constraint::Length(notes_height),
            Constraint::Min(MIN_OPINIONS_HEIGHT),
        ])
        .split(area)
        .to_vec()
    } else {
        // Short (issue #453): each card shrinks toward a single line between its
        // borders, and then goes, in the order it matters least -- the notes about
        // reputation first, then the donations, then the opinions table; what came in
        // goes last. A card squeezed to its borders says nothing and hides the rows
        // that would have.
        let mut heights = crate::layout_util::allocate_heights(
            area.height,
            &[(5, table_height), (3, donations_height), (3, notes_height), (MIN_OPINIONS_HEIGHT, MIN_OPINIONS_HEIGHT)],
            &[0, 3, 1, 2],
        );
        // What is left goes to the opinions when they are drawn at all, and to what
        // came in when they are not -- never to an empty box.
        let used: u16 = heights.iter().sum();
        let grow = if heights[3] > 0 { 3 } else { 0 };
        heights[grow] += area.height - used;
        crate::layout_util::stack(area, &heights)
    };

    draw_money_taken_in(frame, app, rows[0]);
    if rows[1].height > 0 {
        draw_card(frame, rows[1], "DONATIONS PAID OUT", donations, series(1));
    }
    if rows[2].height > 0 {
        draw_card(frame, rows[2], "REPUTATION HELD ON THIS NODE", notes, accent());
    }
    if rows[3].height > 0 {
        draw_opinions(frame, app, rows[3]);
    }
}

/// What this node donates, what is waiting to go out, and to whom.
///
/// A non-zero donation default is only honest if the operator can see what it does.
///
/// The two lists mean different things and are drawn separately: funding a wallet
/// costs money, while counting one is a free opinion that weighs other peers'
/// donations when this node routes work. An address in one and not the other is
/// usually an oversight, and is named as such.
fn donation_lines(app: &App) -> Vec<Line<'static>> {
    let donations = &app.donations;
    let mut lines = Vec::new();

    if !donations.is_read() {
        lines.push(Line::from(Span::styled(
            "Reading the donation state…",
            Style::default().fg(muted()),
        )));
        return lines;
    }
    if !donations.error.is_empty() {
        lines.push(Line::from(Span::styled(
            donations.error.clone(),
            Style::default().fg(warn()),
        )));
    }
    if donations.ledgers.is_empty() {
        lines.push(Line::from(Span::styled(
            "No payment network is configured to donate.",
            Style::default().fg(muted()),
        )));
        return lines;
    }

    for ledger in &donations.ledgers {
        lines.push(Line::from(vec![
            Span::styled(
                format!("{}  ", ledger.ledger),
                Style::default().fg(text_colour()).bold(),
            ),
            Span::styled("donating ", Style::default().fg(muted())),
            Span::styled(
                format!("{} ", ledger.percentage),
                Style::default().fg(series(1)).bold(),
            ),
            Span::styled("of what comes in   ", Style::default().fg(muted())),
            Span::styled("paid ", Style::default().fg(muted())),
            Span::styled(
                app.money.format_raw(&ledger.paid_mu.to_string()),
                Style::default().fg(series(2)),
            ),
            Span::styled(
                format!("  in {} transaction(s)", ledger.paid_count),
                Style::default().fg(muted()),
            ),
        ]));

        // Accrued, not yet paid: shown in the asset's own smallest unit, not converted.
        // A debt is incurred at the rate of the moment it was incurred, and rendering
        // it through today's rate would put a number on screen that the node does not
        // owe.
        let owed = if ledger.owed.is_empty() {
            "nothing waiting to go out".to_string()
        } else {
            ledger
                .owed
                .iter()
                .map(|(asset, amount)| format!("{amount} {asset} (smallest unit)"))
                .collect::<Vec<_>>()
                .join("   ")
        };
        lines.push(Line::from(vec![
            Span::styled("     accrued  ", Style::default().fg(muted())),
            Span::styled(owed, Style::default().fg(text_colour())),
        ]));

        lines.extend(donation_wallet_lines("funding ", &ledger.pay_wallets, "nobody funded"));
        lines.extend(donation_wallet_lines("counting", &ledger.credit_wallets, "nobody counted"));
    }

    for warning in &donations.warnings {
        lines.push(Line::from(Span::styled(
            format!("! {warning}"),
            Style::default().fg(warn()),
        )));
    }
    lines
}

/// One line per wallet of a list: where it goes and what share of the list it takes.
///
/// The share, not just the weight: weights are normalised before anything is split,
/// so 70 and 30 pay exactly what 0.7 and 0.3 pay.
fn donation_wallet_lines(
    label: &str,
    wallets: &[DonationWallet],
    empty: &str,
) -> Vec<Line<'static>> {
    if wallets.is_empty() {
        return vec![Line::from(vec![
            Span::styled(format!("     {label}  "), Style::default().fg(muted())),
            Span::styled(empty.to_string(), Style::default().fg(muted())),
        ])];
    }
    wallets
        .iter()
        .map(|wallet| {
            Line::from(vec![
                Span::styled(format!("     {label}  "), Style::default().fg(muted())),
                Span::styled(shorten(&wallet.address, 40), Style::default().fg(text_colour())),
                Span::styled(
                    format!("  share {}", wallet.share),
                    Style::default().fg(muted()),
                ),
                Span::styled(
                    // What has actually reached it, which is what makes the share above
                    // a claim an operator can check rather than take on trust. Nothing
                    // is shown for a counted wallet: this node pays it nothing.
                    if wallet.paid.is_empty() {
                        String::new()
                    } else {
                        format!(
                            "  paid {}",
                            wallet
                                .paid
                                .iter()
                                .map(|(asset, amount)| format!("{amount} {asset}"))
                                .collect::<Vec<_>>()
                                .join(", ")
                        )
                    },
                    Style::default().fg(good()),
                ),
                Span::styled(
                    if wallet.in_other_list {
                        String::new()
                    } else {
                        "  (not in the other list)".to_string()
                    },
                    Style::default().fg(warn()),
                ),
            ])
        })
        .collect()
}

/// What came in, per payment network, over each window.
///
/// One row per network rather than a total: two networks are two balances in two
/// places, and a sum would name a figure the operator cannot spend.
fn draw_money_taken_in(frame: &mut Frame, app: &App, area: Rect) {
    let refused: u128 = app.earnings.iter().map(|entry| entry.refused).sum();
    let title = if refused > 0 {
        // Money a client tried to pay and this node could not validate, so no balance
        // was credited for it. Named in the title rather than given a column: it is
        // rare, and when it is not rare it is the first thing here worth reading.
        format!(
            " MONEY TAKEN IN • {} refused ",
            app.money.format_raw(&refused.to_string())
        )
    } else {
        " MONEY TAKEN IN ".to_string()
    };

    let mut rows: Vec<(Vec<TextCell>, Style)> = app
        .earnings
        .iter()
        .map(|entry| {
            let cells = vec![
                entry.ledger.clone().into(),
                money_cell(&app.money, entry.day),
                money_cell(&app.money, entry.week),
                money_cell(&app.money, entry.month),
                money_cell(&app.money, entry.year),
                money_cell(&app.money, entry.total),
            ];
            (cells, Style::default())
        })
        .collect();
    if rows.is_empty() {
        // A node nobody has paid has earned zero over every window, which is a
        // measurement -- so the row is drawn with the zeros rather than left out, and
        // named for why it has no payment network of its own.
        rows.push((
            std::iter::once(TextCell::from("nothing paid in yet"))
                .chain((0..5).map(|_| money_cell(&app.money, 0)))
                .collect::<Vec<_>>(),
            Style::default().fg(muted()),
        ));
    }

    let (table, _) = fitted_table(&MONEY_COLUMNS, rows, area, false);
    frame.render_widget(table.block(section_block(title, accent())), area);
}

/// The MONEY TAKEN IN table's columns (issue #453): the network and the all-time
/// total outlast the windows, which give way longest first -- the last day is the
/// one a running node is watched by.
const MONEY_COLUMNS: [crate::layout_util::Column; 6] = {
    use crate::layout_util::Column;
    [
        Column::new("Network", Constraint::Min(20), 8, 0),
        Column::new("Last day", Constraint::Length(12), 6, 2),
        Column::new("Last week", Constraint::Length(12), 6, 3),
        Column::new("Last month", Constraint::Length(12), 6, 4),
        Column::new("Last year", Constraint::Length(12), 6, 5),
        Column::new("All time", Constraint::Length(12), 6, 1),
    ]
};

/// One amount, in the display unit, greyed when there is nothing in it.
///
/// A real zero, not a `—`: the catalogue was read and nothing came in over that
/// window, which is a measurement and not a gap.
fn money_cell(money: &Money, amount: u128) -> TextCell {
    let cell = TextCell::from(money.format_raw(&amount.to_string()));
    if amount == 0 {
        cell.style(Style::default().fg(muted()))
    } else {
        cell
    }
}

/// What is staked on this node, what it cost the proofs staking it, and where the
/// figures were read from.
///
/// Short lines on purpose: the card is drawn at a fixed height computed from the line
/// count, so a line that wrapped would be a line that vanished.
fn reputation_lines(app: &App) -> Vec<Line<'static>> {
    let reputation = &app.reputation;
    let mut lines = Vec::new();

    if !reputation.is_read() {
        lines.push(Line::from(Span::styled(
            "Reading the chain…",
            Style::default().fg(muted()),
        )));
    } else {
        let standing = &reputation.standing;
        lines.push(Line::from(vec![
            Span::styled(
                format!("+{} ", format_share(standing.positive)),
                Style::default().fg(good()).bold(),
            ),
            Span::styled("for   ", Style::default().fg(muted())),
            Span::styled(
                format!("−{} ", format_share(standing.negative)),
                Style::default().fg(if standing.negative > 0.0 { bad() } else { muted() }),
            ),
            Span::styled("against   ", Style::default().fg(muted())),
            Span::styled(
                format!("net {}", format_signed_share(standing.net())),
                Style::default().fg(if standing.net() < 0.0 { bad() } else { good() }),
            ),
            Span::styled(
                format!("   {}", proof_count(standing)),
                Style::default().fg(muted()),
            ),
        ]));
        // The half a share cannot give. Minting a proof costs nothing, so a share is
        // only as meaningful as what the proof staking it had to give up — and the
        // reputation contract makes that ERG unrecoverable, by its owner too.
        lines.push(Line::from(vec![
            Span::styled("backed by ", Style::default().fg(muted())),
            Span::styled(
                format_erg(standing.positive_backing),
                Style::default().fg(good()),
            ),
            Span::styled(" for / ", Style::default().fg(muted())),
            Span::styled(
                format_erg(standing.negative_backing),
                Style::default().fg(if standing.negative_backing > 0.0 { bad() } else { muted() }),
            ),
            Span::styled(" against, sunk and unrecoverable", Style::default().fg(muted())),
        ]));
    }

    // Both halves of the reading in one line, and the reason this block has no windows
    // beside a money table that does — otherwise the first thing an operator asks is
    // where they went.
    lines.push(Line::from(Span::styled(
        "a share of what each proof assigned · no windows: a republish re-dates it all",
        Style::default().fg(muted()),
    )));

    if !reputation.own.is_empty() {
        // An operator whose own proof stakes everything on itself would otherwise
        // wonder where that stake went.
        lines.push(Line::from(Span::styled(
            format!(
                "this node's own proof stakes {} on itself, left out above",
                reputation
                    .own
                    .iter()
                    .map(|opinion| {
                        format!(
                            "{}{}",
                            if opinion.positive { "+" } else { "−" },
                            format_share(opinion.weight)
                        )
                    })
                    .collect::<Vec<_>>()
                    .join(", ")
            ),
            Style::default().fg(muted()),
        )));
    }

    lines.push(Line::from(Span::styled(
        format!(
            "node {}   proof {}",
            shorten(nonempty(&reputation.node_id, "unknown"), 20),
            shorten(
                nonempty(
                    reputation.own_proof_ids.first().map_or("", String::as_str),
                    "none published",
                ),
                20,
            ),
        ),
        Style::default().fg(muted()),
    )));

    if !reputation.error.is_empty() {
        // The previous figures stay on screen; this says they may be stale and why.
        lines.push(Line::from(Span::styled(
            format!("chain not read: {}", reputation.error),
            Style::default().fg(warn()),
        )));
    }

    lines
}

/// Every proof that has staked something on this node.
/// The WHO STAKES table's columns (issue #453): the stake and whose proof it is
/// outlast what it cost and when it was published.
const OPINION_COLUMNS: [crate::layout_util::Column; 4] = {
    use crate::layout_util::Column;
    [
        Column::new("Stake", Constraint::Length(10), 6, 0),
        Column::new("Backed by", Constraint::Length(13), 8, 2),
        Column::new("Proof", Constraint::Min(26), 10, 1),
        Column::new("Published", Constraint::Length(10), 6, 3),
    ]
};

fn draw_opinions(frame: &mut Frame, app: &mut App, area: Rect) {
    if app.opinions.items.is_empty() {
        frame.render_widget(
            Paragraph::new(vec![Line::from(Span::styled(
                if app.reputation.is_read() {
                    "No proof has staked anything on this node. Reputation arrives when \
                     another node publishes an opinion about this one."
                } else {
                    "Once the chain is read, every proof that has staked something on \
                     this node is listed here."
                },
                Style::default().fg(muted()),
            ))])
            .wrap(Wrap { trim: true })
            .block(section_block(" WHO STAKES ON THIS NODE ", accent())),
            area,
        );
        return;
    }

    let now = app
        .reputation
        .read_at
        .unwrap_or_else(|| unix_now().unwrap_or(0));
    let rows = app
        .opinions
        .items
        .iter()
        .map(|opinion| {
            let cells: Vec<TextCell> = vec![
                TextCell::from(format!(
                    "{}{}",
                    if opinion.positive { "+" } else { "−" },
                    format_share(opinion.weight)
                ))
                .style(Style::default().fg(if opinion.positive { good() } else { bad() })),
                // What that share cost whoever published it. A proof sitting at the
                // min-box value has had nothing sacrificed into it, which is what tells a
                // cheap opinion from an expensive one.
                TextCell::from(format_erg(opinion.backed_nanoerg)).style(Style::default().fg(
                    if opinion.backed_nanoerg > 0.0 {
                        accent()
                    } else {
                        muted()
                    },
                )),
                // Long enough to identify the proof on an explorer, with the ellipsis
                // making it plain that it is not the whole id.
                shorten(&opinion.proof_id, 40).into(),
                format_age(opinion.published_at, now).into(),
            ];
            (cells, Style::default())
        })
        .collect();
    let (table, _) = fitted_table(
        &OPINION_COLUMNS,
        rows,
        area,
        app.opinions.state.selected().is_some(),
    );
    let table = table
        .block(section_block(
            format!(
                " WHO STAKES ON THIS NODE • {} opinions ",
                app.opinions.items.len()
            ),
            accent(),
        ))
        .highlight_style(selected_style())
        .highlight_symbol("▸ ");
    app.list_area = area;
    frame.render_stateful_widget(table, area, &mut app.opinions.state);
}

/// A sunk-cost figure, in ERG.
///
/// Never routed through [`Money`]: MU is this node's unit of account for what it
/// charges, and ERG somebody else has burned into their own proof is not a balance of
/// ours to denominate — the same line the Overview's wallet card draws. ERG ↔ nanoERG
/// is fixed by the Ergo protocol, so the divisor is a constant and not a setting.
fn format_erg(nanoerg: f64) -> String {
    format!("{:.6} ERG", nanoerg / 1e9)
}

/// A share of a proof, as the percentage of it that it is.
fn format_share(share: f64) -> String {
    format!("{:.3}%", share * 100.0)
}

/// The same, signed, for a net figure where the direction is the point.
fn format_signed_share(share: f64) -> String {
    format!(
        "{}{}",
        if share < 0.0 { "−" } else { "+" },
        format_share(share.abs())
    )
}

fn proof_count(totals: &ReputationTotals) -> String {
    match (totals.positive_proofs, totals.negative_proofs) {
        (0, 0) => "no proof stakes anything here".to_string(),
        (1, 0) => "1 proof, for".to_string(),
        (0, 1) => "1 proof, against".to_string(),
        (positive, 0) => format!("{positive} proofs, all for"),
        (0, negative) => format!("{negative} proofs, all against"),
        (positive, negative) => format!("{positive} for, {negative} against"),
    }
}

/// How long ago an opinion was published, to the day.
///
/// `—` when the box could not be dated, which is the one case where nothing can be
/// said: an undated opinion still counts towards the standing total, and is in no
/// window (see `published_since` on the Python side).
fn format_age(published_at: Option<i64>, now: i64) -> String {
    let Some(published_at) = published_at else {
        return "—".to_string();
    };
    match (now - published_at).max(0) / 86_400 {
        0 => "today".to_string(),
        days => format!("{days}d ago"),
    }
}


/// A payment history as card lines, shared by the peer and client cards.
pub(crate) fn payment_lines(
    money: &Money,
    payments: &[PaymentRow],
    title: &str,
    empty: &str,
) -> Vec<Line<'static>> {
    if payments.is_empty() {
        return vec![Line::from(Span::styled(
            empty.to_string(),
            Style::default().fg(muted()),
        ))];
    }

    let mut lines = vec![Line::from(Span::styled(
        format!("{title} ({})", payments.len()),
        Style::default().fg(accent()).bold(),
    ))];
    for payment in payments {
        // The transaction id when there is one -- a simulated contract settles nothing
        // on a chain -- otherwise the deposit token, which is what identifies the
        // payment on the receiving side.
        let reference = if payment.tx_id.is_empty() {
            format!("token {}", shorten(nonempty(&payment.deposit_token, "—"), 16))
        } else {
            format!("tx {}", shorten(&payment.tx_id, 16))
        };
        lines.push(Line::from(vec![
            Span::styled("  ● ", Style::default().fg(status_color(&payment.status))),
            Span::styled(
                format!("{:<20}", payment.created_at.clone()),
                Style::default().fg(muted()),
            ),
            Span::styled(
                format!("{:>14}  ", money.format_raw(&payment.amount)),
                Style::default().fg(text_colour()).bold(),
            ),
            Span::styled(
                format!("{:<14}", payment.status.clone()),
                Style::default().fg(status_color(&payment.status)),
            ),
            Span::styled(reference, Style::default().fg(muted())),
        ]));
    }
    lines
}

/// Reputation history as card lines: what moved the score, and why.
pub(crate) fn reputation_event_lines(events: &[ReputationEvent]) -> Vec<Line<'static>> {
    if events.is_empty() {
        return vec![Line::from(Span::styled(
            "No reputation event recorded yet.".to_string(),
            Style::default().fg(muted()),
        ))];
    }

    let mut lines = vec![Line::from(Span::styled(
        format!("Reputation history ({})", events.len()),
        Style::default().fg(accent()).bold(),
    ))];
    for event in events {
        let color = if event.amount < 0 { bad() } else { good() };
        lines.push(Line::from(vec![
            Span::styled("  ● ", Style::default().fg(color)),
            Span::styled(
                format!("{:<20}", event.created_at.clone()),
                Style::default().fg(muted()),
            ),
            Span::styled(
                format!("{:>+6}  ", event.amount),
                Style::default().fg(color).bold(),
            ),
            // Stored as `payment_unacknowledged`; read as "payment unacknowledged".
            Span::styled(
                format!("{:<26}", event.reason.replace('_', " ")),
                Style::default().fg(text_colour()),
            ),
            Span::styled(
                event
                    .score_after
                    .map(|score| format!("→ {score}"))
                    .unwrap_or_default(),
                Style::default().fg(muted()),
            ),
        ]));
    }
    lines
}

/// Colour for a payment or deposit status: the ones that mean "money moved and
/// nothing came of it" have to stand out from the ones that worked.
pub(crate) fn status_color(status: &str) -> Color {
    match status {
        "communicated" | "accepted" | "payed" => good(),
        "unacknowledged" | "rejected" => bad(),
        _ => warn(),
    }
}


/// The pricing page: what this node charges, as bars you can nudge.
///
/// Recurring and one-off prices get separate charts: on a shared axis a build price
/// three orders of magnitude above a tunnel-open one flattens the whole group. Exact
/// figures are in the table below, which is also where the selection lives.
/// The POLICIES page: the node drawn as a cell, and its policies as levers inside it.
///
/// The anatomy is load-bearing rather than decoration: what an operator is looking
/// for ("can anyone reach me?") is found by asking which part of a cell would be
/// responsible for it.
///
/// Two layouts, one cursor: wide terminals get the grid, narrow ones an accordion.
/// The keys behave identically in both.
fn draw_cell(frame: &mut Frame, app: &mut App, area: Rect) {
    let document = app.config_document.clone();
    let rows = Layout::vertical([Constraint::Length(1), Constraint::Min(6)]).split(area);
    draw_profile_bar(frame, app, rows[0]);

    app.cell.organelle_areas.clear();
    app.cell.lever_areas.clear();

    // The membrane: everything inside it is this node, everything outside is not.
    let membrane = Block::bordered()
        .border_type(BorderType::Rounded)
        .border_style(Style::default().fg(muted()))
        .title(Span::styled(
            " THIS NODE ",
            Style::default().fg(muted()),
        ))
        .title_alignment(Alignment::Center);
    let inside = membrane.inner(rows[1]);
    frame.render_widget(membrane, rows[1]);

    // The grid's widest band is four organelles across, and each one needs room for a
    // label, a value and a gap; below ~28 columns apiece the boxes are narrower than
    // their own titles and the grid stops being readable. Narrower terminals get the
    // accordion, which shows one organelle at a time whatever the count.
    if inside.width >= 112 && inside.height >= 16 {
        draw_cell_grid(frame, app, inside, document.as_ref());
    } else {
        draw_cell_accordion(frame, app, inside, document.as_ref());
    }
}

/// The label of the button that opens the profile deck, in its two sizes.
const PROFILE_BUTTON: &str = "[ CHANGE PROFILE · p ]";
const PROFILE_BUTTON_SHORT: &str = "[ PROFILE · p ]";

/// Which posture this node is closest to, and a button to change it.
///
/// The button is filled in the accent colour, so it reads as something to press and
/// not as one more label on the row. It sits at the right end, and the text on the
/// left gives way to it, never the other way round: on a narrow terminal the
/// summary is clipped before the button is.
fn draw_profile_bar(frame: &mut Frame, app: &mut App, area: Rect) {
    let report = app.cell_profile();
    let colour = if report.deviations.is_empty() { good() } else { warn() };
    let summary = format!(" closest profile {}", report.summary());
    let keys = format!(" ({}/{} keys)", report.matched(), report.total);
    let left_width = (summary.chars().count() + keys.chars().count()) as u16;

    // The long label when it fits beside the summary, the short one when it only
    // fits alone, and none on a row too narrow for either.
    let button = [PROFILE_BUTTON, PROFILE_BUTTON_SHORT]
        .into_iter()
        .find(|label| {
            let width = label.chars().count() as u16;
            area.width >= width + 2 && area.width >= left_width.min(24) + width + 2
        });
    let (text_area, button) = match button {
        Some(label) => {
            let width = label.chars().count() as u16;
            let button_area = Rect::new(area.right() - width - 1, area.y, width, 1);
            let text_area = Rect::new(
                area.x,
                area.y,
                area.width.saturating_sub(width + 2),
                area.height,
            );
            (text_area, Some((label, button_area)))
        }
        None => (area, None),
    };

    // What the button does not say: `d`. Shown only where it fits after the summary.
    let hint = "   d what differs";
    let hint_fits = text_area.width >= left_width + hint.chars().count() as u16;
    let line = Line::from(vec![
        Span::styled(" closest profile ", Style::default().fg(muted())),
        Span::styled(report.summary(), Style::default().fg(colour).bold()),
        Span::styled(keys, Style::default().fg(muted())),
        Span::styled(if hint_fits { hint } else { "" }, Style::default().fg(muted())),
    ]);
    frame.render_widget(Paragraph::new(line), text_area);

    if let Some((label, button_area)) = button {
        app.profile_button_area = button_area;
        frame.render_widget(
            Paragraph::new(Span::styled(
                label,
                Style::default().fg(inverse_text()).bg(accent()).bold(),
            )),
            button_area,
        );
    }
}

/// The outward-facing organelles above, the self-preserving ones below, and the
/// nucleus banded across the middle.
///
/// The nucleus is central because its loss is the only permanent one: a mnemonic is
/// not recoverable, and a row of it beside "keep failures for 7 days" would read as
/// equally routine.
///
/// The rows hold three and four: the split is "outwards or inwards", not "how do
/// these divide evenly".
fn draw_cell_grid(
    frame: &mut Frame,
    app: &mut App,
    area: Rect,
    document: Option<&serde_yaml::Value>,
) {
    // Two fifths rather than a third: with its three headings the nucleus is thirteen
    // rows, and a third of a 40-row terminal clipped the last wallet.
    let nucleus_height = (Organelle::Nucleus.rows().len() as u16 + 2).min(area.height * 2 / 5);
    let bands = Layout::vertical([
        Constraint::Min(5),
        Constraint::Length(nucleus_height),
        Constraint::Min(5),
    ])
    .split(area);
    let top = Layout::horizontal([
        Constraint::Ratio(1, 3),
        Constraint::Ratio(1, 3),
        Constraint::Ratio(1, 3),
    ])
    .split(bands[0]);
    let bottom = Layout::horizontal([
        Constraint::Ratio(1, 4),
        Constraint::Ratio(1, 4),
        Constraint::Ratio(1, 4),
        Constraint::Ratio(1, 4),
    ])
    .split(bands[2]);

    let placement = [
        (Organelle::Channels, top[0]),
        (Organelle::Ribosomes, top[1]),
        (Organelle::Vesicles, top[2]),
        (Organelle::Nucleus, bands[1]),
        (Organelle::Immune, bottom[0]),
        (Organelle::Wall, bottom[1]),
        (Organelle::Mitochondria, bottom[2]),
        (Organelle::Vacuole, bottom[3]),
    ];
    for (organelle, box_area) in placement {
        draw_organelle(frame, app, organelle, box_area, document);
    }
}

/// One column, with only the focused organelle open.
///
/// A grid squeezed into a narrow terminal clips the values, which on this page are
/// the whole content. The rest collapse to a summary line each.
fn draw_cell_accordion(
    frame: &mut Frame,
    app: &mut App,
    area: Rect,
    document: Option<&serde_yaml::Value>,
) {
    let focused = app.cell.organelle();
    let constraints: Vec<Constraint> = Organelle::ALL
        .iter()
        .map(|organelle| {
            if *organelle == focused {
                // Whatever the collapsed rows leave: a box shorter than its levers
                // would hide the ones at the bottom with no way to reach them.
                Constraint::Min(focused.rows().len() as u16 + 2)
            } else {
                Constraint::Length(1)
            }
        })
        .collect();
    let rows = Layout::vertical(constraints).split(area);
    for (organelle, row) in Organelle::ALL.iter().zip(rows.iter()) {
        if *organelle == focused {
            draw_organelle(frame, app, *organelle, *row, document);
        } else {
            draw_collapsed_organelle(frame, app, *organelle, *row, document);
        }
    }
}

/// One organelle's box: its levers, each with the position it is currently in.
fn draw_organelle(
    frame: &mut Frame,
    app: &mut App,
    organelle: Organelle,
    area: Rect,
    document: Option<&serde_yaml::Value>,
) {
    let index = Organelle::ALL
        .iter()
        .position(|candidate| *candidate == organelle)
        .unwrap_or(0);
    let focused = app.cell.organelle == index;
    let colour = organelle_colour(organelle);
    app.cell.organelle_areas.push((index, area));

    let block = Block::bordered()
        .border_type(if organelle == Organelle::Nucleus {
            // The nucleus is the one part of the cell whose loss cannot be undone.
            BorderType::Double
        } else {
            BorderType::Rounded
        })
        .border_style(Style::default().fg(if focused { colour } else { muted() }))
        .title(Line::from(vec![
            Span::styled(
                format!(" {} ", organelle.title()),
                Style::default().fg(colour).bold(),
            ),
            Span::styled(
                format!("· {} ", organelle.subtitle()),
                Style::default().fg(muted()),
            ),
        ]));
    let inner = block.inner(area);
    frame.render_widget(block, area);
    if inner.height == 0 {
        return;
    }

    let levers = organelle.levers();
    let cell_rows = organelle.rows();
    let rows = Layout::vertical(
        (0..inner.height)
            .map(|_| Constraint::Length(1))
            .collect::<Vec<_>>(),
    )
    .split(inner);

    // A box's share of the band can be shorter than its rows, and a lever drawn
    // nowhere cannot be operated. So the box scrolls: the selected row is always
    // drawn. Unfocused boxes start at the top. The offset counts drawn rows, headings
    // included, because that is what runs out of room.
    let visible = rows.len();
    let selected_row = cell_rows
        .iter()
        .position(|row| *row == CellRow::Lever(app.cell.lever))
        .unwrap_or(0);
    let offset = if focused && visible > 0 && selected_row >= visible {
        (selected_row + 1).saturating_sub(visible)
    } else {
        0
    };
    for (row, cell_row) in rows.iter().zip(cell_rows.iter().skip(offset)) {
        match *cell_row {
            CellRow::Heading(group) => frame.render_widget(
                Paragraph::new(group_heading(group, colour, row.width)),
                *row,
            ),
            CellRow::Lever(lever_index) => {
                let selected = focused && app.cell.lever == lever_index;
                // The absolute index, not the position in this window: it is what a
                // mouse click resolves to a lever, and a scrolled box would otherwise
                // select the wrong one.
                app.cell.lever_areas.push((index, lever_index, *row));
                frame.render_widget(
                    Paragraph::new(lever_line(
                        levers[lever_index],
                        document,
                        selected,
                        app.lever_is_staged(levers[lever_index]),
                        row.width,
                    )),
                    *row,
                );
            }
        }
    }
}

/// The title of a run of levers: a rule, the name, and what the run is about.
fn group_heading(group: Group, colour: Color, width: u16) -> Line<'static> {
    let text = format!("── {} · {} ", group.title(), group.subtitle());
    let rule = "─".repeat((width as usize).saturating_sub(text.chars().count() + 1));
    Line::from(vec![
        Span::styled(" ", Style::default()),
        Span::styled(
            format!("── {} ", group.title()),
            Style::default().fg(colour).bold(),
        ),
        Span::styled(
            format!("· {} {rule}", group.subtitle()),
            Style::default().fg(muted()),
        ),
    ])
}

/// A collapsed organelle: its name, and enough of its state to know whether to open
/// it. A row that said only "IMMUNE" would make the operator open all six to find
/// the one they want.
fn draw_collapsed_organelle(
    frame: &mut Frame,
    app: &mut App,
    organelle: Organelle,
    area: Rect,
    document: Option<&serde_yaml::Value>,
) {
    let index = Organelle::ALL
        .iter()
        .position(|candidate| *candidate == organelle)
        .unwrap_or(0);
    app.cell.organelle_areas.push((index, area));
    let summary = organelle
        .levers()
        .iter()
        .take(2)
        .map(|lever| cell::status(lever, document).label(lever))
        .collect::<Vec<_>>()
        .join(" · ");
    let staged = organelle
        .levers()
        .iter()
        .any(|lever| app.lever_is_staged(lever));
    frame.render_widget(
        Paragraph::new(Line::from(vec![
            Span::styled("  ", Style::default()),
            Span::styled(
                format!("{:<14}", organelle.title()),
                Style::default().fg(organelle_colour(organelle)),
            ),
            Span::styled(summary, Style::default().fg(muted())),
            Span::styled(if staged { " ◆" } else { "" }, Style::default().fg(warn())),
        ])),
        area,
    );
}

/// One lever row: what it decides on the left, where it is set on the right.
fn lever_line(
    lever: &Lever,
    document: Option<&serde_yaml::Value>,
    selected: bool,
    staged: bool,
    width: u16,
) -> Line<'static> {
    let status = cell::status(lever, document);
    let marker = match &status {
        // A filled marker is a position this page named; a hollow one is a value it
        // is only reporting. `custom` and `not set` are called out because both mean
        // "this page cannot describe what your node is doing here".
        LeverStatus::State(_) => "●",
        LeverStatus::Value(_) => "·",
        LeverStatus::Custom | LeverStatus::Unset => "⁓",
        LeverStatus::Link => "→",
    };
    let value = status.label(lever);
    let value_colour = match &status {
        LeverStatus::Custom | LeverStatus::Unset => warn(),
        LeverStatus::Link => accent(),
        _ if lever.warning.is_some() => bad(),
        _ => text_colour(),
    };
    // The label is padded to a fixed column so the values line up down the box: a
    // ragged right edge on eight rows is what makes a panel hard to scan.
    let label_width = (width.saturating_sub(14)).clamp(8, 18) as usize;
    let label = shorten(lever.label, label_width);
    Line::from(vec![
        Span::styled(
            if selected { "▸" } else { " " },
            Style::default().fg(accent()).bold(),
        ),
        Span::styled(
            format!("{label:<label_width$} "),
            if staged {
                // Changed, and not yet on the running node.
                Style::default().fg(warn())
            } else if selected {
                Style::default().fg(text_colour()).bold()
            } else {
                Style::default().fg(muted())
            },
        ),
        Span::styled(format!("{marker} "), Style::default().fg(value_colour)),
        Span::styled(value, Style::default().fg(value_colour)),
        Span::styled(if staged { " ◆" } else { "" }, Style::default().fg(warn())),
    ])
}

fn organelle_colour(organelle: Organelle) -> Color {
    match organelle {
        Organelle::Channels => accent(),
        Organelle::Ribosomes => series(0),
        Organelle::Vesicles => series(1),
        Organelle::Nucleus => warn(),
        Organelle::Immune => bad(),
        Organelle::Wall => series(3),
        Organelle::Mitochondria => good(),
        Organelle::Vacuole => muted(),
    }
}

/// The tokens this node accepts besides ERG: one row each, and the keys that change them.
fn draw_assets_popup(frame: &mut Frame, app: &App) {
    let assets = crate::app::configured_assets(app.config_document.as_ref());
    let rows = assets.len().max(1) as u16;
    let area = centered_rect(86, rows + 7, frame.size());
    frame.render_widget(Clear, area);
    let block = Block::bordered()
        .border_type(BorderType::Rounded)
        .border_style(Style::default().fg(accent()))
        .style(Style::default().fg(text_colour()).bg(popup_background()))
        .title(Span::styled(
            format!(" {} ", app.input_title.to_uppercase()),
            Style::default().fg(accent()).bold(),
        ));
    let inner = block.inner(area);
    frame.render_widget(block, area);

    let mut lines: Vec<Line> = Vec::new();
    if assets.is_empty() {
        lines.push(Line::from(Span::styled(
            "  No tokens: this node accepts ERG only.",
            Style::default().fg(muted()),
        )));
    }
    for (index, asset) in assets.iter().enumerate() {
        let selected = index == app.assets_index;
        lines.push(Line::from(vec![
            Span::styled(
                if selected { "▸ " } else { "  " },
                Style::default().fg(accent()).bold(),
            ),
            Span::styled(
                format!("{:<10}", shorten(&asset.symbol, 10)),
                if selected {
                    Style::default().fg(text_colour()).bold()
                } else {
                    Style::default().fg(muted())
                },
            ),
            Span::styled(
                format!(" {:<14}", crate::app::short_token_id(&asset.token_id)),
                Style::default().fg(muted()),
            ),
            Span::styled(
                format!(" {} dec  {} MU/unit  unit {}", asset.decimals, asset.mu_per_unit, asset.unit_name),
                Style::default().fg(good()),
            ),
        ]));
    }
    lines.push(Line::from(""));
    lines.push(Line::from(Span::styled(
        "Each token is its own payment method, paid into the same wallet.",
        Style::default().fg(muted()),
    )));
    lines.push(Line::from(Span::styled(
        "Adding or removing one writes config.yaml and restarts the node.",
        Style::default().fg(muted()),
    )));
    lines.push(Line::from(Span::styled(
        "a add  ·  d remove  ·  ↑/↓ choose  ·  Esc close",
        Style::default().fg(warn()),
    )));
    frame.render_widget(
        Paragraph::new(lines).style(Style::default().fg(text_colour()).bg(popup_background())),
        inner,
    );
}

/// The form for one new asset, in place of the list: a labelled field per datum, the
/// focused one with its cursor and a line saying what it wants.
fn draw_asset_form_popup(frame: &mut Frame, app: &App) {
    let form = &app.asset_form;
    let area = centered_rect(86, crate::app::ASSET_FIELDS.len() as u16 + 10, frame.size());
    frame.render_widget(Clear, area);
    let block = Block::bordered()
        .border_type(BorderType::Rounded)
        .border_style(Style::default().fg(accent()))
        .style(Style::default().fg(text_colour()).bg(popup_background()))
        .title(Span::styled(
            " ERGO ASSETS · NEW ",
            Style::default().fg(accent()).bold(),
        ));
    let inner = block.inner(area);
    frame.render_widget(block, area);

    let mut lines: Vec<Line> = Vec::new();
    for (index, field) in crate::app::ASSET_FIELDS.iter().enumerate() {
        let focused = index == form.focus;
        let value = &form.values[index];
        let mut spans = vec![
            Span::styled(
                if focused { "▸ " } else { "  " },
                Style::default().fg(accent()).bold(),
            ),
            Span::styled(
                format!("{:<12}", field.name),
                if focused {
                    Style::default().fg(text_colour()).bold()
                } else {
                    Style::default().fg(muted())
                },
            ),
            Span::styled(value.clone(), Style::default().fg(good())),
        ];
        if focused {
            spans.push(Span::styled("▏", Style::default().fg(accent()).bold()));
        }
        lines.push(Line::from(spans));
    }
    lines.push(Line::from(""));
    lines.push(Line::from(Span::styled(
        crate::app::ASSET_FIELDS[form.focus.min(crate::app::ASSET_FIELDS.len() - 1)].help,
        Style::default().fg(muted()),
    )));
    lines.push(match &form.error {
        Some(error) => Line::from(Span::styled(format!("!! {error}"), Style::default().fg(bad()))),
        None => Line::from(""),
    });
    lines.push(Line::from(""));
    lines.push(Line::from(Span::styled(
        "Tab/↑/↓ move  ·  Enter next, saves on the last  ·  Ctrl+U clears  ·  Esc back",
        Style::default().fg(warn()),
    )));
    frame.render_widget(
        Paragraph::new(lines)
            .wrap(Wrap { trim: false })
            .style(Style::default().fg(text_colour()).bg(popup_background())),
        inner,
    );
}

/// The profile picker: the postures, ordered from the most closed to the most open,
/// with how far this node already is from each.
/// The keys behind one POLICIES lever, as a list any of which can be edited.
///
/// The row this replaces was read-only and ended with "Edit them one at a time on
/// the CONFIG page": a panel that named what it controlled and then declined to
/// control it. Each key is shown with what the file says now, because "which of
/// these do I want" is not answerable from the key names alone.
fn draw_lever_key_popup(frame: &mut Frame, app: &App) {
    let area = centered_rect(74, app.lever_keys.len() as u16 + 6, frame.size());
    frame.render_widget(Clear, area);
    let block = Block::bordered()
        .border_type(BorderType::Rounded)
        .border_style(Style::default().fg(accent()))
        .style(Style::default().fg(text_colour()).bg(popup_background()))
        .title(Span::styled(
            format!(" {} ", app.input_title.to_uppercase()),
            Style::default().fg(accent()).bold(),
        ));
    let inner = block.inner(area);
    frame.render_widget(block, area);

    let mut lines: Vec<Line> = Vec::new();
    for (index, path) in app.lever_keys.iter().enumerate() {
        let selected = index == app.lever_key_index;
        let value = crate::app::yaml_scalar(
            app.config_document.as_ref(),
            &path.split('.').collect::<Vec<_>>(),
        )
        .unwrap_or_else(|| "unset".to_string());
        lines.push(Line::from(vec![
            Span::styled(
                if selected { "▸ " } else { "  " },
                Style::default().fg(accent()).bold(),
            ),
            Span::styled(
                format!("{path:<44}"),
                if selected {
                    Style::default().fg(text_colour()).bold()
                } else {
                    Style::default().fg(muted())
                },
            ),
            Span::styled(value, Style::default().fg(good())),
        ]));
    }
    lines.push(Line::from(""));
    // The same sentence every other editor on this interface ends with, because the
    // consequence is the same one: the node reads config.yaml once, at start.
    lines.push(Line::from(Span::styled(
        "Editing one writes config.yaml and restarts the node onto it.",
        Style::default().fg(muted()),
    )));
    lines.push(Line::from(Span::styled(
        "↑/↓ choose  ·  ⏎ edit it  ·  Esc cancel",
        Style::default().fg(warn()),
    )));
    frame.render_widget(
        Paragraph::new(lines).style(Style::default().fg(text_colour()).bg(popup_background())),
        inner,
    );
}

fn draw_profile_popup(frame: &mut Frame, app: &App) {
    let profiles = cell::profiles();
    let area = centered_rect(70, profiles.len() as u16 * 2 + 6, frame.size());
    frame.render_widget(Clear, area);
    let block = Block::bordered()
        .border_type(BorderType::Rounded)
        .border_style(Style::default().fg(accent()))
        .style(Style::default().fg(text_colour()).bg(popup_background()))
        .title(Span::styled(
            " APPLY A PROFILE ",
            Style::default().fg(accent()).bold(),
        ));
    let inner = block.inner(area);
    frame.render_widget(block, area);

    let mut lines: Vec<Line> = Vec::new();
    for (index, profile) in profiles.iter().enumerate() {
        let report = cell::report(profile, app.config_document.as_ref());
        let selected = index == app.cell.profile;
        let distance = if report.deviations.is_empty() {
            "you are here".to_string()
        } else {
            format!("{} keys would change", report.deviations.len())
        };
        lines.push(Line::from(vec![
            Span::styled(
                if selected { "▸ " } else { "  " },
                Style::default().fg(accent()).bold(),
            ),
            Span::styled(
                format!("{:<18}", profile.label),
                if selected {
                    Style::default().fg(text_colour()).bold()
                } else {
                    Style::default().fg(muted())
                },
            ),
            Span::styled(
                distance,
                Style::default().fg(if report.deviations.is_empty() { good() } else { muted() }),
            ),
        ]));
        lines.push(Line::from(Span::styled(
            format!("    {}", profile.blurb),
            Style::default().fg(muted()),
        )));
    }
    lines.push(Line::from(""));
    lines.push(Line::from(Span::styled(
        "A profile sets policy only — never an identity, a wallet or a path.",
        Style::default().fg(muted()),
    )));
    lines.push(Line::from(Span::styled(
        "⏎ see exactly what changes  ·  Esc cancel",
        Style::default().fg(warn()),
    )));
    frame.render_widget(
        Paragraph::new(lines).style(Style::default().fg(text_colour()).bg(popup_background())),
        inner,
    );
}

/// The hours this node takes work in, drawn as the day it is.
///
/// The bar answers what two scalar fields cannot: the open stretch is one run of
/// blocks whether or not it crosses midnight, and a marker says where now is.
///
/// A cursor along it also makes an unusable hour inexpressible, where the editors it
/// replaces took `25:00` happily and let the node refuse to start on it.
fn draw_schedule(frame: &mut Frame, app: &mut App, area: Rect) {
    let schedule = app.schedule();
    let now = app.now_minute;
    // Fixed lines regardless of window count: the enabled toggle, `+ add window`, the
    // duration, one of (flip countdown | off note), `at closing:`, the note on offers,
    // and the dev-client exemption note -- seven -- plus one row per window (or one
    // placeholder line when there are none), plus the block's own two border rows.
    let summary_height = 9 + schedule.windows.len().max(1) as u16;
    let rows = if area.height >= 11 + 3 + 3 {
        Layout::vertical([
            Constraint::Length(11),
            Constraint::Length(summary_height),
            Constraint::Min(3),
        ])
        .split(area)
        .to_vec()
    } else {
        // Short (issue #453): the day bar keeps the five lines inside its borders it
        // needs to be a bar with an axis (`draw_day_bar` draws nothing in fewer),
        // then the window list, then the help; a block that cannot have a line
        // inside its borders is left out.
        let heights = crate::layout_util::allocate_heights(
            area.height,
            &[(7, 11), (3, summary_height), (3, 3)],
            &[0, 1, 2],
        );
        crate::layout_util::stack(area, &heights)
    };

    // The areas the summary and help record for the mouse are rebuilt by whichever
    // of them is drawn; the ones left out must not keep last frame's.
    app.schedule_edge_areas.clear();
    app.schedule_remove_areas.clear();
    app.schedule_add_area = Rect::ZERO;
    app.schedule_enabled_area = Rect::ZERO;
    app.schedule_on_close_area = Rect::ZERO;
    if rows[0].height > 0 {
        draw_day_bar(frame, rows[0], app, &schedule, now);
    } else {
        app.schedule_bar = None;
    }
    if rows[1].height > 0 {
        draw_schedule_summary(frame, rows[1], app, &schedule, now);
    }
    if rows[2].height > 0 {
        draw_schedule_help(frame, rows[2], app);
    }
}

fn draw_day_bar(
    frame: &mut Frame,
    area: Rect,
    app: &mut App,
    schedule: &schedule::Schedule,
    now: u16,
) {
    // Cleared first: a pane too narrow to draw a bar in must not leave last frame's
    // geometry behind for the mouse to hit.
    app.schedule_bar = None;
    let dirty = app.schedule_is_dirty();
    let title = if dirty {
        " THE WORKING DAY • edited, not applied ".to_string()
    } else {
        " THE WORKING DAY ".to_string()
    };
    let block = Block::default()
        .borders(Borders::ALL)
        .border_style(Style::default().fg(if dirty { warn() } else { muted() }))
        .title(title);
    let inner = block.inner(area);
    frame.render_widget(block, area);
    if inner.width < 24 || inner.height < 5 {
        return;
    }

    // As many whole cells per hour as the width allows, up to a quarter-hour each. A
    // whole number of them keeps every hour the same width -- an axis where some hours
    // are wider than others is a chart that lies about where the edges are -- and the
    // bar then spans the pane instead of stopping halfway across it.
    let per_hour = (inner.width / 24).clamp(1, 4);
    let width = per_hour * 24;
    let per_slot = 60 / per_hour;

    // Where the bar lands, for the mouse. Three lines down from the top of the pane:
    // the hour ticks, the axis, then the bar itself (see the `lines` vector below).
    app.schedule_bar = Some(schedule::ScheduleBar {
        x: inner.x,
        y: inner.y + 2,
        width,
        per_slot,
    });

    let mut ticks = String::new();
    let mut axis = String::new();
    for slot in 0..width {
        let minute = slot * per_slot;
        axis.push(if minute % 180 == 0 { '┼' } else { '─' });
        if minute % 180 == 0 {
            ticks.push_str(&format!("{:02}", minute / 60));
        }
        while ticks.chars().count() < (slot + 1) as usize {
            ticks.push(' ');
        }
    }
    // Closes the day. Without it the axis stops at 21 and the last three hours read as
    // if they were outside the chart.
    if inner.width > width {
        axis.push('┤');
        ticks.push_str("24");
    }

    let mut bar: Vec<Span> = Vec::new();
    for slot in 0..width {
        let minute = slot * per_slot;
        let open = schedule.contains(minute);
        let is_now = now >= minute && now < minute + per_slot;
        let (glyph, colour) = match (open, is_now) {
            (true, true) => ('█', good()),
            (true, false) => ('█', if dirty { warn() } else { accent() }),
            (false, true) => ('▒', bad()),
            (false, false) => ('░', muted()),
        };
        bar.push(Span::styled(glyph.to_string(), Style::default().fg(colour)));
    }

    let open_now = schedule.contains(now);
    let state = if open_now { "OPEN" } else { "CLOSED" };
    let state_colour = if open_now { good() } else { bad() };

    let mut lines = vec![
        Line::from(Span::styled(ticks, Style::default().fg(muted()))),
        Line::from(Span::styled(axis, Style::default().fg(muted()))),
        Line::from(bar),
        now_marker_line(now, per_slot, width, state, state_colour),
        Line::from(vec![
            Span::styled(
                format!("now {} · ", schedule::format_clock(now)),
                Style::default().fg(muted()),
            ),
            Span::styled(
                state,
                Style::default().fg(state_colour).add_modifier(Modifier::BOLD),
            ),
        ]),
    ];

    // On the same axis as the window above, in the same pane. Two charts in two panes
    // would be two axes the eye has to line up by hand, and lining them up is the whole
    // point: an operator should be able to see that they are closed through their own
    // busiest stretch (issue #337).
    lines.extend(demand_lines(&app.demand, app.demand_days, per_hour, width));
    frame.render_widget(Paragraph::new(lines), inner);
}

/// The row under the bar carrying the "now" marker, with the clock travelling on it.
///
/// The marker sits *under* the bar rather than inside it: a cell that showed "now"
/// instead of open/closed would hide the one thing the bar is for at the one hour the
/// operator cares about most.
///
/// The time rides next to the arrow rather than staying in column zero, and that is the
/// point of this function existing at all. A `▲` on an empty row moves one
/// cell per `per_slot` minutes -- fifteen at the finest the page draws -- so over any
/// stretch an operator actually watches, a marker with nothing beside it is
/// indistinguishable from one that is stuck. A clock that moves with it is legible at a
/// glance, and it is the same figure the summary line below states, so the two cannot
/// disagree about what time it is.
///
/// Flips to the left of the marker near the end of the day: a label running off the
/// right-hand edge would be clipped to "23:" exactly when the node is closest to
/// closing.
fn now_marker_line(
    now: u16,
    per_slot: u16,
    width: u16,
    state: &str,
    colour: Color,
) -> Line<'static> {
    let now_slot = (now / per_slot).min(width.saturating_sub(1));
    let label = format!("{} {}", schedule::format_clock(now), state);
    let label_width = label.chars().count() as u16;

    // +1 for the marker itself. Right-hand placement only while the whole label fits
    // inside the bar, so it is never half a time of day.
    if now_slot + 1 + label_width <= width {
        return Line::from(vec![
            Span::raw(" ".repeat(now_slot as usize)),
            Span::styled("▲", Style::default().fg(colour).add_modifier(Modifier::BOLD)),
            Span::styled(label, Style::default().fg(colour)),
        ]);
    }
    let indent = now_slot.saturating_sub(label_width);
    Line::from(vec![
        Span::raw(" ".repeat(indent as usize)),
        Span::styled(label, Style::default().fg(colour)),
        Span::styled("▲", Style::default().fg(colour).add_modifier(Modifier::BOLD)),
    ])
}

/// The demand rows drawn beneath the working day, on its axis.
///
/// Sparklines rather than numbers: the shape against the window above is what
/// matters. Refusals get their own row -- an hour closed through that work arrived in
/// anyway is the one worth reconsidering.
fn demand_lines(
    demand: &DemandByHour,
    days: u16,
    per_hour: u16,
    width: u16,
) -> Vec<Line<'static>> {
    if demand.is_empty() {
        return vec![Line::from(Span::styled(
            format!(
                "No demand recorded yet — the last {days} days will appear here as the node runs."
            ),
            Style::default().fg(muted()),
        ))];
    }

    // Eight levels, so a busy hour and a quiet one are told apart by height rather than
    // by reading a legend.
    const LEVELS: [char; 8] = ['▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'];
    let spark = |series: &[u32; 24], colour: Color| -> Line<'static> {
        let peak = series.iter().copied().max().unwrap_or(0).max(1);
        let mut spans: Vec<Span> = Vec::new();
        for slot in 0..width {
            let hour = (slot / per_hour) as usize;
            let value = series[hour.min(23)];
            let glyph = if value == 0 {
                ' '
            } else {
                // Scaled so the busiest hour is full height and anything non-zero is
                // visible: an hour with one instance must not round away to nothing.
                let level = ((value as usize * LEVELS.len()) / (peak as usize + 1)).min(7);
                LEVELS[level]
            };
            spans.push(Span::styled(glyph.to_string(), Style::default().fg(colour)));
        }
        Line::from(spans)
    };

    let mut lines = vec![spark(&demand.held, series(0))];
    let refused = demand.total_refused();
    if refused > 0 {
        lines.push(spark(&demand.refused, bad()));
        lines.push(Line::from(vec![
            Span::styled("peak ", Style::default().fg(muted())),
            Span::styled(
                format!("{} held", demand.peak_held()),
                Style::default().fg(series(0)),
            ),
            Span::styled(" · ", Style::default().fg(muted())),
            Span::styled(
                format!("{refused} refused for being closed"),
                Style::default().fg(bad()),
            ),
            Span::styled(
                format!(" · last {days} days"),
                Style::default().fg(muted()),
            ),
        ]));
    } else {
        lines.push(Line::from(vec![
            Span::styled("peak ", Style::default().fg(muted())),
            Span::styled(
                format!("{} held", demand.peak_held()),
                Style::default().fg(series(0)),
            ),
            Span::styled(
                format!(" · nothing refused for being closed · last {days} days"),
                Style::default().fg(muted()),
            ),
        ]));
    }
    lines
}

/// One line per window, a toggle line each for enforcement and closing behaviour, and
/// an `+ add window` line.
///
/// Every one is a mouse target whose position is recorded as it is laid out
/// (`app.schedule_*_area(s)`) -- the same record-while-drawing pattern the POLICIES page
/// uses.
fn draw_schedule_summary(
    frame: &mut Frame,
    area: Rect,
    app: &mut App,
    schedule: &schedule::Schedule,
    now: u16,
) {
    app.schedule_edge_areas.clear();
    app.schedule_remove_areas.clear();

    let block = Block::default()
        .borders(Borders::ALL)
        .border_style(Style::default().fg(muted()))
        .title(" THE HOURS ");
    let inner = block.inner(area);
    frame.render_widget(block, area);

    let selected_window = app
        .schedule_selected
        .min(schedule.windows.len().saturating_sub(1));
    let selected_edge = app.schedule_edge;
    let mut lines: Vec<Line> = Vec::new();

    // schedule: ON/OFF -- toggled by `w` or a click.
    let enabled_text = if schedule.enabled {
        " schedule: ON "
    } else {
        " schedule: OFF "
    };
    app.schedule_enabled_area = Rect::new(
        inner.x,
        inner.y + lines.len() as u16,
        enabled_text.chars().count() as u16,
        1,
    );
    lines.push(Line::from(Span::styled(
        enabled_text,
        Style::default()
            .fg(if schedule.enabled { good() } else { muted() })
            .add_modifier(Modifier::BOLD),
    )));

    if schedule.windows.is_empty() {
        lines.push(Line::from(Span::styled(
            "No windows yet.",
            Style::default().fg(muted()),
        )));
    } else {
        for (index, window) in schedule.windows.iter().enumerate() {
            let row = inner.y + lines.len() as u16;
            let is_selected_window = index == selected_window;
            let mut spans: Vec<Span> = Vec::new();
            let mut x = inner.x;

            let marker = if is_selected_window { "› " } else { "  " };
            x += marker.chars().count() as u16;
            spans.push(Span::styled(marker, Style::default().fg(accent())));

            let label = format!("W{} ", index + 1);
            x += label.chars().count() as u16;
            spans.push(Span::styled(label, Style::default().fg(muted())));

            for edge in [schedule::Edge::Start, schedule::Edge::End] {
                let minute = match edge {
                    schedule::Edge::Start => window.start,
                    schedule::Edge::End => window.end,
                };
                let text = format!(" {} {} ", edge.label(), schedule::format_clock(minute));
                let width = text.chars().count() as u16;
                let highlighted = is_selected_window && edge == selected_edge;
                let style = if highlighted {
                    Style::default().fg(inverse_text()).bg(accent())
                } else {
                    Style::default().fg(accent())
                };
                app.schedule_edge_areas
                    .push((index, edge, Rect::new(x, row, width, 1)));
                spans.push(Span::styled(text, style));
                x += width;
                spans.push(Span::raw(" "));
                x += 1;
            }

            let remove_text = "[x]";
            app.schedule_remove_areas.push((
                index,
                Rect::new(x, row, remove_text.chars().count() as u16, 1),
            ));
            spans.push(Span::styled(remove_text, Style::default().fg(bad())));

            if window.is_empty() {
                spans.push(Span::styled(
                    "  empty — move an edge",
                    Style::default().fg(muted()),
                ));
            } else if window.wraps() {
                spans.push(Span::styled(
                    "  one window through midnight",
                    Style::default().fg(muted()),
                ));
            }

            lines.push(Line::from(spans));
        }
    }

    let add_text = " + add window ";
    app.schedule_add_area = Rect::new(
        inner.x,
        inner.y + lines.len() as u16,
        add_text.chars().count() as u16,
        1,
    );
    lines.push(Line::from(Span::styled(
        add_text,
        Style::default().fg(accent()).add_modifier(Modifier::BOLD),
    )));

    // The span the windows describe, whether or not it is being enforced: a line
    // reading "opens 09:00 · closes 18:00 · 24 h a day" while switched off contradicts
    // itself, so what is and is not enforced is said on its own line below.
    let hours_preview = schedule::Schedule {
        enabled: true,
        ..schedule.clone()
    };
    if hours_preview.always_open() {
        // No non-empty window at all: always open regardless of the switch.
        lines.push(Line::from(Span::styled(
            "Always open: every window is empty, so nothing is refused.",
            Style::default().fg(warn()),
        )));
    } else {
        lines.push(Line::from(Span::styled(
            format!("{} a day", hours_preview.open_duration()),
            Style::default().fg(muted()),
        )));
        if !schedule.enabled {
            lines.push(Line::from(Span::styled(
                "Always open: the schedule is off. Press `w` (or click above) to enforce these hours.",
                Style::default().fg(warn()),
            )));
        } else if let Some(minutes) = schedule.minutes_until_flip(now) {
            let verb = if schedule.contains(now) { "closes" } else { "opens" };
            lines.push(Line::from(Span::styled(
                format!("{verb} in {}h {:02}m", minutes / 60, minutes % 60),
                Style::default().fg(muted()),
            )));
        }
    }

    app.schedule_on_close_area = Rect::new(inner.x, inner.y + lines.len() as u16, inner.width, 1);
    lines.push(Line::from(match schedule.on_close {
        schedule::OnClose::Refuse => vec![
            Span::styled("at closing: ", Style::default().fg(muted())),
            Span::styled("refuse", Style::default().fg(good())),
            Span::styled(
                " — new work only. What runs keeps the conditions of its offer.",
                Style::default().fg(muted()),
            ),
        ],
        schedule::OnClose::Hibernate => vec![
            Span::styled("at closing: ", Style::default().fg(muted())),
            Span::styled("hibernate", Style::default().fg(good())),
            Span::styled(
                " — new offers: stop at closing with disk kept, wake at opening. Memory and processes are lost.",
                Style::default().fg(muted()),
            ),
        ],
        schedule::OnClose::Stop => vec![
            Span::styled("at closing: ", Style::default().fg(muted())),
            Span::styled("stop", Style::default().fg(bad()).add_modifier(Modifier::BOLD)),
            Span::styled(
                " — new offers: instances are destroyed mid-flight at closing and refunded.",
                Style::default().fg(muted()),
            ),
        ],
    }));
    lines.push(Line::from(Span::styled(
        "Work from a dev client is exempt either way, so `nodo execute` and the core services keep working.",
        Style::default().fg(muted()),
    )));

    lines.push(Line::from(Span::styled(
        "A change is for new offers (FORCE_ACTUAL_ON_CLOSE_POLICY overrides). Stored hours are UTC: DST moves them.",
        Style::default().fg(muted()),
    )));

    frame.render_widget(Paragraph::new(lines), inner);

    // A line the box was too short (or too narrow) to show is not a click target:
    // recorded unclipped, the closing-policy line of a short box sat over the help
    // block below it, and a click there flipped what closing does (issue #453).
    let clip = |rect: Rect| rect.intersection(inner);
    for (_, _, rect) in app.schedule_edge_areas.iter_mut() {
        *rect = clip(*rect);
    }
    for (_, rect) in app.schedule_remove_areas.iter_mut() {
        *rect = clip(*rect);
    }
    app.schedule_edge_areas.retain(|(_, _, rect)| !rect.is_empty());
    app.schedule_remove_areas.retain(|(_, rect)| !rect.is_empty());
    app.schedule_add_area = clip(app.schedule_add_area);
    app.schedule_enabled_area = clip(app.schedule_enabled_area);
    app.schedule_on_close_area = clip(app.schedule_on_close_area);
}

fn draw_schedule_help(frame: &mut Frame, area: Rect, app: &App) {
    let dirty = app.schedule_is_dirty();
    let mut lines = vec![Line::from(Span::styled(
        "←/→ move the selected edge   ↑/↓ switch edge   [/] switch window   a add   d remove   w on/off   c what closing does",
        Style::default().fg(muted()),
    ))];
    lines.push(Line::from(Span::styled(
        "Drag along the bar above to move a window's nearest edge — either end, the day is a circle. Or click an edge label, [x] to remove a window, + add window, or the on/off and closing lines.",
        Style::default().fg(muted()),
    )));
    lines.push(Line::from(if dirty {
        vec![
            Span::styled("Enter", Style::default().fg(warn()).add_modifier(Modifier::BOLD)),
            Span::styled(
                " applies it (backup, write, restart, and revert if the node does not come back)   ",
                Style::default().fg(muted()),
            ),
            Span::styled("Esc", Style::default().fg(warn())),
            Span::styled(" discards", Style::default().fg(muted())),
        ]
    } else {
        vec![Span::styled(
            "Nothing to apply: this is the schedule the node is running.",
            Style::default().fg(muted()),
        )]
    }));
    frame.render_widget(
        Paragraph::new(lines).block(
            Block::default()
                .borders(Borders::ALL)
                .border_style(Style::default().fg(muted()))
                .title(" EDIT "),
        ),
        area,
    );
}

fn draw_pricing(frame: &mut Frame, app: &mut App, area: Rect) {
    // The payment-system cards yield first on a short terminal: the prices are what
    // this page edits, and the ratios below them are a key each (issue #453).
    let payments = 12.min(area.height.saturating_sub(8));
    let payments = if payments >= 4 { payments } else { 0 };
    let sections = crate::layout_util::stack(area, &[area.height - payments, payments]);
    if payments > 0 {
        draw_payment_systems(frame, app, sections[1]);
    } else {
        // Not drawn, so not clickable where they were last frame.
        app.payment_rate_areas.clear();
    }
    let area = sections[0];
    // Narrow (issue #453): one column, the table that selects and edits a price kept
    // above everything else, then the two charts, then the unit card.
    let narrow = area.width < 80;
    let (left, money_area, table_area) = if narrow {
        let heights = crate::layout_util::allocate_heights(
            area.height,
            &[(4, 6), (4, 6), (3, 13), (5, area.height)],
            &[3, 0, 1, 2],
        );
        let rects = crate::layout_util::stack(area, &heights);
        ([rects[0], rects[1]], rects[2], rects[3])
    } else {
        let columns = Layout::horizontal([Constraint::Percentage(62), Constraint::Percentage(38)])
            .split(area);
        let left = Layout::vertical([
            Constraint::Percentage(50),
            Constraint::Percentage(50),
        ])
        .split(columns[0]);
        // 13 rows fit the card's tallest state (a price selected, plus the worked
        // example on the last line); anything shorter silently clips the example.
        // The table keeps a row of its own before the card grows, though: a table
        // squeezed to its header is a list of prices with none in it.
        let [card, table] = card_and_list(columns[1], 13, 5);
        ([left[0], left[1]], card, table)
    };

    let selected = app.prices.state_id.clone();
    // Rebuilt every frame, so a bar that moved (a resize, a price appearing) is not
    // clickable where it used to be.
    let mut bar_areas = Vec::new();
    draw_price_bars(
        frame,
        left[0],
        PriceChart {
            title: " RECURRING • charged while held (log scale) ",
            recurring: true,
            color: accent(),
        },
        &app.prices.items,
        selected.as_deref(),
        &app.money,
        &mut bar_areas,
    );
    draw_price_bars(
        frame,
        left[1],
        PriceChart {
            title: " ONE-OFF • charged per event (log scale) ",
            recurring: false,
            color: series(1),
        },
        &app.prices.items,
        selected.as_deref(),
        &app.money,
        &mut bar_areas,
    );
    app.price_bar_areas = bar_areas;

    if money_area.height > 0 {
        draw_money_card(frame, app, money_area);
    }
    draw_price_table(frame, app, table_area);
}

/// A card above a table, where the table must keep `table_min` rows (border, header
/// and a row) before the card grows toward `card_want`; the table takes the rest.
/// The card is left out rather than drawn as two borders when it cannot have a line.
fn card_and_list(area: Rect, card_want: u16, table_min: u16) -> [Rect; 2] {
    let heights = crate::layout_util::allocate_heights(
        area.height,
        &[(3, card_want), (table_min, table_min)],
        &[1, 0],
    );
    let card = heights[0];
    let rects = crate::layout_util::stack(area, &[card, area.height - card]);
    [rects[0], rects[1]]
}

/// Which half of the price vector a chart draws, and how it looks.
struct PriceChart<'a> {
    title: &'a str,
    /// Recurring prices are charged for as long as a resource is held; one-off ones
    /// price an event.
    recurring: bool,
    color: Color,
}

/// One vertical bar per price in the requested group.
fn draw_price_bars(
    frame: &mut Frame,
    area: Rect,
    chart: PriceChart,
    prices: &[PriceEntry],
    selected: Option<&str>,
    money: &Money,
    bar_areas: &mut Vec<(String, Rect)>,
) {
    let PriceChart {
        title,
        recurring,
        color,
    } = chart;
    // Node-wide prices only. A per-arch override is a variation on the price above it,
    // not a fourth resource, and charting both would show "RAM" three times and read as
    // three times the memory revenue. The table below carries every per-arch figure.
    let group: Vec<&PriceEntry> = prices
        .iter()
        .filter(|entry| entry.recurring == recurring && entry.arch.is_none())
        .collect();
    if group.is_empty() {
        return;
    }

    // BarChart draws the amount inside the bar, so a zero-height bar prints nothing
    // and "free" has to ride in the always-rendered label -- otherwise a price
    // deliberately set to nothing looks like a missing feature.
    let bars: Vec<Bar> = group
        .iter()
        .map(|entry| {
            let highlighted = selected == Some(entry.key);
            Bar::default()
                .value(log_bar_value(entry.mu))
                .text_value(money.format_raw(&entry.mu.to_string()))
                .label(Line::from(if entry.mu == 0 {
                    format!("{} free", entry.short)
                } else {
                    entry.short.to_string()
                }))
                .style(Style::default().fg(if highlighted { text_colour() } else { color }))
                .value_style(if highlighted {
                    Style::default().fg(inverse_text()).bg(text_colour()).bold()
                } else {
                    Style::default().fg(inverse_text()).bg(color)
                })
        })
        .collect();

    let width = ((area.width.saturating_sub(4)) / group.len().max(1) as u16).clamp(3, 14);
    let bar_width = width.saturating_sub(1).max(1);
    let block = section_block(title.to_string(), color);
    // Taken before the block is handed to the chart: the bars are laid out inside the
    // border, and hit areas measured from `area` would be one cell out on both axes.
    let inner = block.inner(area);
    let chart = BarChart::default()
        .block(block)
        .data(BarGroup::default().bars(&bars))
        .bar_width(bar_width)
        .bar_gap(1)
        .label_style(Style::default().fg(muted()));
    frame.render_widget(chart, area);

    // Each bar's column, so a click can find the price it stands for. The whole
    // height of the pane, not just the drawn part of the bar: a cheap price draws a
    // stub two rows tall, and requiring the pointer to land on those two rows would
    // make the prices most in need of a look the hardest to select.
    //
    // Built from the same `bar_width`/`bar_gap` handed to the widget above, stepping
    // left to right exactly as it lays them out.
    let mut x = inner.x;
    for entry in &group {
        if x >= inner.right() {
            break;
        }
        let visible = bar_width.min(inner.right() - x);
        bar_areas.push((
            entry.id.clone(),
            Rect::new(x, inner.y, visible, inner.height),
        ));
        x = x.saturating_add(bar_width + 1);
    }
}

/// A linear height flattens a price 1000x below its neighbour to nothing (#381),
/// which defeats what the chart is for. `ln(1 + mu)` fits that range into the rows
/// available, at the cost of the chart not being linear -- which is why the title
/// says "log scale". Only the height is scaled; the labels carry the real number.
fn log_bar_value(mu: u64) -> u64 {
    ((1.0 + mu as f64).ln() * 1_000_000.0).round() as u64
}

/// What the numbers on the bars actually mean: the display unit, the ledger rate, the
/// scarcity ceiling that bounds every price, and a worked example.
fn draw_money_card(frame: &mut Frame, app: &App, area: Rect) {
    let money = &app.money;
    let hourly = app.reference_hourly_mu();
    let selected = app.prices.selected();

    let mut lines = vec![
        metric_line("Unit", format!("{} ({})", money.symbol, money.unit_name)),
        metric_line("1 MU", {
            // What one MU is worth on the ledger. This is the piece that makes a price
            // in MU mean anything to a peer, so it is stated rather than implied.
            let nanoerg = 1.0 / money.mu_per_nanoerg;
            format!("{nanoerg} nanoERG")
        }),
        metric_line(
            "Scarcity",
            format!(
                "x1 .. x{} (curve {})",
                app.scarcity.max_multiplier, app.scarcity.curve
            ),
        ),
        metric_line("Price bound", app.scarcity.bound_text()),
        Line::from(""),
    ];

    if let Some(entry) = selected {
        lines.push(Line::from(Span::styled(
            entry.config_label(),
            Style::default().fg(text_colour()).bold(),
        )));
        lines.push(metric_line("Price", format!("{} MU {}", entry.mu, entry.per)));
        lines.push(metric_line("That is", money.format_mu(entry.mu)));
        lines.push(metric_line(
            "At max load",
            money.format_mu(entry.mu.saturating_mul(app.scarcity.max_multiplier)),
        ));

        // Why this page mentions the virtualizer at all: a memory price is not what
        // the node earns per GiB it commits. The node boots the VM larger than the
        // service declared and absorbs the difference, so a price set without that in
        // view under-recovers by an amount that differs per architecture.
        if let (Some(arch), Some((effective, multiplier))) =
            (entry.arch, app.effective_memory_mu(entry))
        {
            if let Some(reserve) = app.reserve_for(arch) {
                lines.push(Line::from(""));
                lines.push(metric_line(
                    "Guest kernel",
                    format!("+{} MiB +{:.0}%", reserve.fixed_mib, reserve.ratio * 100.0),
                ));
                // "You set X, you keep Y" -- said in the same unit as the price above
                // it, because the operator is choosing X and cares about Y.
                lines.push(metric_line(
                    "Node earns",
                    format!("{} MU /GiB committed", effective.round() as u64),
                ));
                lines.push(metric_line(
                    "…on 1GiB",
                    format!("{:.0}% of the price set", 100.0 / multiplier),
                ));
            }
        }
    }

    lines.push(Line::from(""));
    // Approximate on purpose: the node charges per manager tick and truncates each one
    // to whole MU, so an hour of ticks comes to a hair less than the hourly price.
    lines.push(metric_line("1h example", "256MiB+1vCPU+10GiB"));
    lines.push(Line::from(Span::styled(
        format!("{:<12}~ {}", "", money.format_mu(hourly)),
        Style::default().fg(good()),
    )));

    draw_card(frame, area, "MONEY", lines, good());
}

fn draw_price_table(frame: &mut Frame, app: &mut App, area: Rect) {
    let money = app.money.clone();
    let staged_rows: Vec<bool> = app
        .prices
        .items
        .iter()
        .map(|entry| app.path_is_staged(&entry.config_label()))
        .collect();
    let rows: Vec<(Vec<TextCell>, Style)> = app
        .prices
        .items
        .iter()
        .zip(staged_rows)
        .map(|(entry, staged)| {
            // A per-arch row config.yaml does not set shows the scalar it inherits,
            // not a price of its own -- the difference between "arm64 costs this" and
            // "arm64 has its own rate", which editing it is what creates.
            let amount = if entry.inherited {
                format!("{} (inherited)", money.format_mu(entry.mu))
            } else {
                money.format_mu(entry.mu)
            };
            let cells = vec![entry.short.clone().into(), entry.mu.to_string().into(), amount.into()];
            let style = if staged {
                Style::default().fg(warn())
            } else if entry.arch.is_some() {
                Style::default().fg(muted())
            } else {
                Style::default()
            };
            (cells, style)
        })
        .collect();
    // Built here rather than kept as a constant: the unit column is headed by the
    // display unit's own symbol.
    let columns = {
        use crate::layout_util::Column;
        // The label and the amount in the operator's unit outlast the raw MU figure.
        [
            Column::new("Price", Constraint::Length(12), 6, 0),
            Column::new("MU", Constraint::Percentage(40), 4, 2),
            Column::new(money.symbol.as_str(), Constraint::Percentage(48), 6, 1),
        ]
    };
    let (table, _) = fitted_table(&columns, rows, area, app.prices.state.selected().is_some());
    let table = table
        .block(section_block(
            " PRICES • +/- adjust, e exact ".to_string(),
            warn(),
        ))
        .highlight_style(selected_style())
        .highlight_symbol("> ");
    app.list_area = area;
    frame.render_stateful_widget(table, area, &mut app.prices.state);
}

/// The ENERGY page: the `energy:` block as a list of decisions with their reasons
/// beside them (issue #395).
///
/// Two columns, and the right one is the point: the keys are on All already, but
/// All cannot show the paragraph saying `IDLE_WATTS` must be *measured* rather
/// than guessed.
///
/// Rows record where they were drawn (`energy_row_areas`) so the mouse can find
/// them: three bordered sections is not a geometry a generic hit test can retrace.
fn draw_energy(frame: &mut Frame, app: &mut App, area: Rect) {
    // Narrow (issue #453): the explanation goes under the keys rather than beside
    // them, and only when it can have a few lines of its own.
    let columns = if area.width >= 80 {
        Layout::horizontal([Constraint::Percentage(58), Constraint::Percentage(42)])
            .split(area)
            .to_vec()
    } else {
        let keys = (crate::energy::entries().len() as u16 + 2).min(area.height);
        let help = area.height - keys;
        let help = if help >= 4 { help } else { 0 };
        crate::layout_util::stack(area, &[area.height - help, help])
    };

    let entries = crate::energy::entries();
    // One block per section, each as tall as the rows it holds plus its border and
    // its one-line blurb. Sized to content rather than split evenly, so a section of
    // two rows does not get the same height as one of seven and print five blank
    // lines to fill it.
    let mut sections: Vec<(crate::energy::EnergySection, Vec<usize>)> = Vec::new();
    for (index, (section, _)) in entries.iter().enumerate() {
        match sections.last_mut() {
            Some((last, rows)) if last == section => rows.push(index),
            _ => sections.push((*section, vec![index])),
        }
    }
    app.energy_row_areas.clear();
    let needed: u16 = sections.iter().map(|(_, rows)| rows.len() as u16 + 3).sum();
    if needed > columns[0].height {
        // Too short for the three blocks: they were clipped from the bottom, and a
        // selected key in the last of them was off screen (issue #453). One list
        // instead, scrolled so the selection is always on it.
        draw_energy_compact(frame, app, columns[0]);
        if columns[1].height > 0 {
            draw_energy_help(frame, app, columns[1]);
        }
        return;
    }
    let constraints: Vec<Constraint> = sections
        .iter()
        .map(|(_, rows)| Constraint::Length(rows.len() as u16 + 3))
        .chain(std::iter::once(Constraint::Min(0)))
        .collect();
    let panes = Layout::vertical(constraints).split(columns[0]);

    // `list_area` stays zero: this page is three blocks rather than one table, and a
    // generic row hit test over it would land on the wrong key.
    for (pane, (section, rows)) in panes.iter().zip(sections.iter()) {
        draw_energy_section(frame, app, *pane, *section, rows);
    }
    // The trailing `Constraint::Min(0)` pane the sections' zip never consumes --
    // whatever the config catalogue leaves below its three blocks is where the
    // chart belongs, since that space already exists (issue #442).
    if let Some(chart_area) = panes.last() {
        draw_energy_chart(frame, app, *chart_area);
    }

    if columns[1].height > 0 {
        draw_energy_help(frame, app, columns[1]);
    }
}

/// Every `energy:` key in one block, one line each, scrolled to keep the selected one
/// on screen: the ENERGY page on a terminal too short for its three sections.
fn draw_energy_compact(frame: &mut Frame, app: &mut App, area: Rect) {
    let entries = crate::energy::entries();
    let section = entries
        .get(app.energy_selected)
        .map(|(section, _)| section.title())
        .unwrap_or("");
    let block = section_block(format!(" ENERGY • {section} "), accent());
    let inner = block.inner(area);
    frame.render_widget(block, area);
    if inner.height == 0 || inner.width == 0 {
        return;
    }
    let visible = inner.height as usize;
    let offset = app.energy_selected.saturating_sub(visible - 1).min(entries.len().saturating_sub(visible));
    let key_width = 26.min(inner.width as usize / 2);
    let mut lines = Vec::new();
    for (row, (index, (_, entry))) in entries.iter().enumerate().skip(offset).take(visible).enumerate() {
        let selected = app.energy_selected == index;
        let value = app
            .energy_value(entry)
            .filter(|value| !value.is_empty())
            .unwrap_or_else(|| "(not set)".to_string());
        let marker = if selected { "> " } else { "  " };
        let key = truncate_ellipsis(entry.key(), key_width);
        let key_style = if selected {
            selected_style()
        } else {
            Style::default().fg(text_colour())
        };
        lines.push(Line::from(vec![
            Span::styled(format!("{marker}{key:<key_width$}"), key_style),
            Span::raw(" "),
            Span::styled(value, Style::default().fg(energy_value_colour(entry, app))),
        ]));
        app.energy_row_areas
            .push((index, Rect::new(inner.x, inner.y + row as u16, inner.width, 1)));
    }
    frame.render_widget(Paragraph::new(lines), inner);
}

/// The chart the config catalogue's own layout leaves room for: peaks over
/// `app.energy_series`'s window, and what they cost, hour by hour (issue #442).
/// Nothing here is configuration -- it reads `app.energy_series`, which
/// `App::refresh` already filled from `energy_consumption` the same tick as
/// everything else on screen.
fn draw_energy_chart(frame: &mut Frame, app: &App, area: Rect) {
    let block = section_block(" HISTORY ".to_string(), series(0));
    let inner = block.inner(area);
    frame.render_widget(block, area);
    if inner.height == 0 {
        return;
    }
    let currency = if app.node_energy.currency.is_empty() {
        "USD"
    } else {
        app.node_energy.currency.as_str()
    };
    let lines = energy_chart_lines(&app.energy_series, inner.width, currency);
    frame.render_widget(Paragraph::new(lines), inner);
}

/// Peak watts and cost, hour by hour, most recent on the right (issue #442).
///
/// Character-height sparklines rather than a plotted line, the same device
/// `demand_lines` uses on SCHEDULE: the shape against the axis is what "peaks" asks
/// to see, and a column of numbers would not fit that many hours in one row.
///
/// The chart only ever draws as many of the most recent hours as the terminal is
/// wide (`shown`, below); the medians on the last line read `history` whole, since
/// "what does a typical hour cost this month" is a question about the month, not
/// about however few of its hours happen to fit on screen.
fn energy_chart_lines(
    history: &crate::app::EnergySeries,
    width: u16,
    currency: &str,
) -> Vec<Line<'static>> {
    if history.is_empty() {
        return vec![Line::from(Span::styled(
            "No energy history yet — it will appear here as the node runs.",
            Style::default().fg(muted()),
        ))];
    }

    // Eight levels, so a busy hour and a quiet one are told apart by height rather
    // than by reading a legend -- same alphabet `demand_lines` draws with.
    const LEVELS: [char; 8] = ['▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'];
    let slots = width.max(1) as usize;
    let start = history.buckets.len().saturating_sub(slots);
    let shown = &history.buckets[start..];
    let shown_hours = shown.len();

    let spark = |values: Vec<f64>, colour: Color| -> Line<'static> {
        let peak = values.iter().copied().fold(0.0_f64, f64::max).max(1e-9);
        let pad = slots.saturating_sub(values.len());
        let mut spans = vec![Span::raw(" ".repeat(pad))];
        for value in values {
            let glyph = if value <= 0.0 {
                ' '
            } else {
                let level = ((value / peak) * (LEVELS.len() - 1) as f64).round() as usize;
                LEVELS[level.min(LEVELS.len() - 1)]
            };
            spans.push(Span::styled(glyph.to_string(), Style::default().fg(colour)));
        }
        Line::from(spans)
    };

    let watts: Vec<f64> = shown.iter().map(|bucket| bucket.peak_watts).collect();
    let shown_peak = watts.iter().copied().fold(0.0_f64, f64::max);
    // Whether *any* history has a price, not just the visible slice: a node whose
    // tariff was only just set should not have its medians (which read the whole
    // fetched month) hidden behind a "watts only" that only describes this week.
    let has_cost = history.buckets.iter().any(|bucket| bucket.cost > 0.0);

    let mut lines = vec![
        Line::from(Span::styled(
            "watts, peak per hour",
            Style::default().fg(muted()),
        )),
        spark(watts, series(0)),
    ];
    if has_cost {
        let costs: Vec<f64> = shown.iter().map(|bucket| bucket.cost).collect();
        lines.push(Line::from(Span::styled(
            "cost per hour",
            Style::default().fg(muted()),
        )));
        lines.push(spark(costs, warn()));
    } else {
        lines.push(Line::from(Span::styled(
            "no tariff set — watts only",
            Style::default().fg(muted()),
        )));
    }

    // Peak and total, both scoped to exactly the window drawn above -- so the
    // figures on this line and the "last Nh" naming it agree with each other.
    let mut summary = vec![
        Span::styled("peak ", Style::default().fg(muted())),
        Span::styled(
            format_watts(Some(shown_peak)),
            Style::default().fg(series(0)),
        ),
    ];
    if has_cost {
        let shown_cost: f64 = shown.iter().map(|bucket| bucket.cost).sum();
        summary.push(Span::styled(" · Σ ", Style::default().fg(muted())));
        summary.push(Span::styled(
            format!("{shown_cost:.2} {currency}"),
            Style::default().fg(warn()),
        ));
    }
    summary.push(Span::styled(
        format!(" · last {shown_hours}h"),
        Style::default().fg(muted()),
    ));
    lines.push(Line::from(summary));

    // What a typical hour costs, at three horizons (issue #453): today, so a spike
    // this afternoon does not read as the new normal; the trailing week and month,
    // scoped to `history` as a whole rather than to `shown`, since the terminal's
    // width has nothing to do with how much history is worth summarising here.
    if has_cost {
        lines.push(Line::from(vec![
            Span::styled("median/h ", Style::default().fg(muted())),
            Span::styled("today ", Style::default().fg(muted())),
            Span::styled(
                format!("{:.2}", history.median_cost_today()),
                Style::default().fg(text_colour()),
            ),
            Span::styled(" · 7d ", Style::default().fg(muted())),
            Span::styled(
                format!("{:.2}", history.median_cost_over(7)),
                Style::default().fg(text_colour()),
            ),
            Span::styled(" · 30d ", Style::default().fg(muted())),
            Span::styled(
                format!("{:.2} {currency}", history.median_cost_over(30)),
                Style::default().fg(text_colour()),
            ),
        ]));
    }

    lines
}

/// One band of the ENERGY page, and the rows in it.
fn draw_energy_section(
    frame: &mut Frame,
    app: &mut App,
    area: Rect,
    section: crate::energy::EnergySection,
    rows: &[usize],
) {
    let entries = crate::energy::entries();
    let colour = match section {
        crate::energy::EnergySection::Metering => accent(),
        crate::energy::EnergySection::Model => warn(),
        crate::energy::EnergySection::Sources => series(1),
    };
    let block = section_block(format!(" {} ", section.title()), colour);
    let inner = block.inner(area);
    frame.render_widget(block, area);
    if inner.height == 0 {
        return;
    }

    let mut lines: Vec<Line<'static>> = vec![Line::from(Span::styled(
        section.blurb(),
        Style::default().fg(muted()).italic(),
    ))];
    for (offset, index) in rows.iter().enumerate() {
        let (_, entry) = &entries[*index];
        let selected = app.energy_selected == *index;
        // `(not set)` rather than a blank: a key this installation's config predates
        // and a key deliberately set to the empty string are different facts, and
        // SMART_PLUG_URL can legitimately be the second.
        let value = app
            .energy_value(entry)
            .filter(|value| !value.is_empty())
            .unwrap_or_else(|| "(not set)".to_string());
        let marker = if selected { "> " } else { "  " };
        let key_style = if selected {
            selected_style()
        } else if app.path_is_staged(entry.path) {
            Style::default().fg(warn())
        } else {
            Style::default().fg(text_colour())
        };
        lines.push(Line::from(vec![
            Span::styled(format!("{marker}{:<26}", entry.key()), key_style),
            Span::styled(" ", Style::default()),
            Span::styled(value, Style::default().fg(energy_value_colour(entry, app))),
        ]));
        // The row's own screen rectangle, for the mouse. The blurb takes the first
        // inner line, so rows start one below it.
        let y = inner.y + 1 + offset as u16;
        if y < inner.y + inner.height {
            app.energy_row_areas
                .push((*index, Rect::new(inner.x, y, inner.width, 1)));
        }
    }
    frame.render_widget(Paragraph::new(lines), inner);
}

/// Green for a source that is switched on, muted for one that is not.
///
/// "Which of these five is measuring anything" is what the page is most often opened
/// to answer, and it is otherwise five `false`s to read one at a time.
fn energy_value_colour(entry: &crate::energy::EnergyEntry, app: &App) -> Color {
    match app.energy_value(entry) {
        Some(value) if value == "true" => good(),
        Some(value) if value == "false" || value.is_empty() || value == "0" => muted(),
        Some(_) => text_colour(),
        None => muted(),
    }
}

/// The right-hand panel: what the selected key is, what it is set to, and why it
/// matters. The last of those is the whole reason this page exists rather than a
/// bookmark into the All tree.
fn draw_energy_help(frame: &mut Frame, app: &App, area: Rect) {
    let Some(entry) = app.selected_energy() else {
        frame.render_widget(
            Paragraph::new("No setting selected.")
                .block(section_block(" ABOUT ".to_string(), accent())),
            area,
        );
        return;
    };
    let value = app
        .energy_value(entry)
        .filter(|value| !value.is_empty())
        .unwrap_or_else(|| "(not set)".to_string());
    let lines = vec![
        Line::from(Span::styled(
            entry.label,
            Style::default().fg(text_colour()).bold(),
        )),
        Line::from(Span::styled(entry.path, Style::default().fg(muted()))),
        Line::from(""),
        Line::from(vec![
            Span::styled("now: ", Style::default().fg(muted())),
            Span::styled(value, Style::default().fg(accent()).bold()),
        ]),
        Line::from(""),
        Line::from(Span::styled(entry.help, Style::default().fg(text_colour()))),
        Line::from(""),
        Line::from(Span::styled(
            "Written through the same backup, yq write, restart and revert as every \
             other change (see the TUI README).",
            Style::default().fg(muted()).italic(),
        )),
    ];
    frame.render_widget(
        Paragraph::new(lines)
            .wrap(Wrap { trim: true })
            .block(section_block(" ABOUT ".to_string(), accent())),
        area,
    );
}

fn draw_config(frame: &mut Frame, app: &mut App, area: Rect) {
    let needle = app.config_filter.to_lowercase();
    // Owns its Strings (`'static`), so it doesn't borrow `app` and the tree state
    // can be mutated (pre-selection, render) alongside it.
    let items = build_config_tree(&app.config_all, &needle);

    // On first entry nothing is selected yet; land on the first top-level section
    // so the selection highlight (and later Enter/e) has a target.
    if app.config_tree_state.selected().is_empty() {
        if let Some(first) = items.first() {
            app.config_tree_state
                .select(vec![first.identifier().clone()]);
        }
    }

    let staged = crate::app::pending_change_count(&app.config_all);
    let staged_note = if staged > 0 {
        format!(" • {staged} staged, apply on restart")
    } else {
        String::new()
    };
    let title = if app.config_filter.is_empty() {
        format!(
            " CONFIGURATION • {} values • all sections{staged_note} ",
            app.config_all.len()
        )
    } else {
        let matches = app
            .config_all
            .iter()
            .filter(|entry| {
                entry.path.to_lowercase().contains(&needle)
                    || (!entry.secret && entry.value.to_lowercase().contains(&needle))
            })
            .count();
        format!(
            " CONFIGURATION • {} values • filter \"{}\" • {} match{staged_note} ",
            app.config_all.len(),
            app.config_filter,
            matches
        )
    };

    let tree = Tree::new(&items)
        .expect("config tree identifiers are unique within each section")
        .block(section_block(title, warn()))
        .highlight_style(selected_style())
        .node_closed_symbol("▸ ")
        .node_open_symbol("▾ ")
        .node_no_children_symbol("· ");
    frame.render_stateful_widget(tree, area, &mut app.config_tree_state);
}

/// Build the collapsible configuration tree from the flat, document-ordered
/// [`ConfigEntry`] list: mappings and sequences become branches, scalars leaves.
///
/// The structure comes from each entry's `path_segments`, so this only shapes how
/// the unchanged data model is drawn. `needle` (lowercased, empty for no filter)
/// highlights matches without removing anything.
fn build_config_tree(entries: &[ConfigEntry], needle: &str) -> Vec<TreeItem<'static, String>> {
    // An ordered intermediate tree: children stay in document order, and a node
    // either carries a scalar (`leaf`) or has children, never both.
    #[derive(Default)]
    struct Node {
        children: Vec<(String, Node)>,
        leaf: Option<usize>,
    }
    fn child_mut<'a>(node: &'a mut Node, token: &str) -> &'a mut Node {
        if let Some(pos) = node.children.iter().position(|(t, _)| t == token) {
            &mut node.children[pos].1
        } else {
            node.children.push((token.to_string(), Node::default()));
            &mut node.children.last_mut().unwrap().1
        }
    }

    let mut root = Node::default();
    for (index, entry) in entries.iter().enumerate() {
        let mut cursor = &mut root;
        for segment in &entry.path_segments {
            let token = segment_token(segment);
            cursor = child_mut(cursor, &token);
        }
        cursor.leaf = Some(index);
    }

    fn convert(
        token: &str,
        node: Node,
        parent_path: &str,
        entries: &[ConfigEntry],
        needle: &str,
    ) -> TreeItem<'static, String> {
        let display_path = join_config_path(parent_path, token);
        match node.leaf {
            Some(index) => {
                let entry = &entries[index];
                let highlighted = !needle.is_empty()
                    && (entry.path.to_lowercase().contains(needle)
                        || (!entry.secret && entry.value.to_lowercase().contains(needle)));
                TreeItem::new_leaf(token.to_string(), config_leaf_line(entry, highlighted))
            }
            None => {
                let count = node.children.len();
                let highlighted = !needle.is_empty() && display_path.to_lowercase().contains(needle);
                let children = node
                    .children
                    .into_iter()
                    .map(|(child_token, child)| {
                        convert(&child_token, child, &display_path, entries, needle)
                    })
                    .collect::<Vec<_>>();
                TreeItem::new(
                    token.to_string(),
                    config_branch_line(token, count, highlighted),
                    children,
                )
                .expect("config tree identifiers are unique within each section")
            }
        }
    }

    root.children
        .into_iter()
        .map(|(token, node)| convert(&token, node, "", entries, needle))
        .collect()
}

/// Reconstruct the dotted display path (`a.b[1].c`) from a parent path and one
/// more token, matching `config_path_display` so highlight tests hit the same
/// strings the flat table used to show.
fn join_config_path(parent: &str, token: &str) -> String {
    if parent.is_empty() {
        token.to_string()
    } else if token.starts_with('[') {
        format!("{parent}{token}")
    } else {
        format!("{parent}.{token}")
    }
}

/// A scalar leaf: `key: value  [type]`, with the value masked exactly as the
/// table did (via [`ConfigEntry::display_value`]). The key is reverse-video when
/// it matches the active filter.
fn config_leaf_line(entry: &ConfigEntry, highlighted: bool) -> Line<'static> {
    let key = entry
        .path_segments
        .last()
        .map(segment_token)
        .unwrap_or_default();
    let key_style = if highlighted {
        Style::default().fg(inverse_text()).bg(warn()).bold()
    } else if entry.running.is_some() {
        Style::default().fg(warn())
    } else {
        Style::default().fg(text_colour())
    };
    let mut spans = vec![
        Span::styled(key, key_style),
        Span::styled(": ", Style::default().fg(muted())),
        Span::styled(entry.display_value(), Style::default().fg(accent())),
        Span::styled(
            format!("  [{}]", entry.value_type),
            Style::default().fg(muted()),
        ),
    ];
    if let Some(running) = &entry.running {
        // The running node still has the old value; the staged one shown above
        // takes effect at the next start. A secret never shows its old value.
        let was = if entry.secret { "changed".to_string() } else { format!("now {running}") };
        spans.push(Span::styled(
            format!("  ● staged (running: {was})"),
            Style::default().fg(warn()).bold(),
        ));
    }
    Line::from(spans)
}

/// A section branch: its name plus the number of direct children, highlighted
/// (reverse-video) when the section's path matches the active filter.
fn config_branch_line(token: &str, count: usize, highlighted: bool) -> Line<'static> {
    let name_style = if highlighted {
        Style::default().fg(inverse_text()).bg(warn()).bold()
    } else {
        Style::default().fg(warn()).bold()
    };
    Line::from(vec![
        Span::styled(token.to_string(), name_style),
        Span::styled(format!("  ({count})"), Style::default().fg(muted())),
    ])
}

/// Muted, wrapped text in a bordered block, kept inside the border whatever the text
/// holds (see [`crate::layout_util::wrap_guard`]): a log line is whatever the node
/// or a service printed.
fn draw_wrapped_text(frame: &mut Frame, text: String, block: Block<'static>, area: Rect) {
    let inner = crate::layout_util::wrap_guard(
        block.inner(area),
        crate::layout_util::has_wide_glyph(&text),
    );
    frame.render_widget(block.style(Style::default().fg(muted())), area);
    frame.render_widget(
        Paragraph::new(text)
            .style(Style::default().fg(muted()))
            .wrap(Wrap { trim: false }),
        inner,
    );
}

fn draw_logs(frame: &mut Frame, app: &App, area: Rect) {
    let split =
        Layout::horizontal([Constraint::Percentage(68), Constraint::Percentage(32)]).split(area);
    let node_text = visible_tail(&app.node_logs, split[0].height.saturating_sub(2) as usize);
    let node_title = if app.log_filter.is_empty() {
        " NODE LOG • app.log ".to_string()
    } else {
        format!(" NODE LOG • app.log • filter: {} ", app.log_filter)
    };
    draw_wrapped_text(frame, node_text, section_block(&node_title, text_colour()), split[0]);
    let action_text = visible_tail(&app.app_logs, split[1].height.saturating_sub(2) as usize);
    draw_wrapped_text(frame, action_text, section_block(" TUI ACTIONS ", accent()), split[1]);
}

/// The footer's page-local keys. The navigation keys are the same everywhere and
/// are printed on their own line below, rather than repeated twelve times with
/// twelve chances to fall out of step -- which is what "tab/shift+tab cycle" did
/// on every one of these strings before the groups existed.
///
/// Also what the right-click menus (`context_menu.rs`) are held to: every key a
/// menu presses is one this line documents.
pub(crate) fn page_controls(page: Page) -> &'static str {
    match page {
        Page::Overview => "r refresh  \u{2022}  q quit",
        Page::Instances => "\u{2191}/\u{2193} select  \u{2022}  t tunnel  \u{2022}  g tree/flat  \u{2022}  h hibernate  \u{2022}  +/- balance  \u{2022}  k kill  \u{2022}  q quit",
        Page::Tunnels => {
            "\u{2191}/\u{2193} select  \u{2022}  n new tunnel  \u{2022}  i details  \u{2022}  d close  \u{2022}  q quit"
        }
        Page::Dead => {
            "\u{2191}/\u{2193} select  \u{2022}  s stream  \u{2022}  PgUp/PgDn scroll log  \u{2022}  End latest  \u{2022}  q quit"
        }
        Page::Packs => {
            "\u{2191}/\u{2193} select  \u{2022}  n new pack  \u{2022}  i log  \u{2022}  c cancel  \u{2022}  q quit"
        }
        Page::Services => {
            "\u{2191}/\u{2193} select  \u{2022}  e execute  \u{2022}  i details  \u{2022}  m message  \u{2022}  p pack  \u{2022}  g get by hash  \u{2022}  d delete  \u{2022}  q quit"
        }
        Page::Peers => {
            "\u{2191}/\u{2193} select  \u{2022}  +/- reputation  \u{2022}  c connect  \u{2022}  i invite QR  \u{2022}  a choose  \u{2022}  r/\u{27f3} refresh all  \u{2022}  d forget  \u{2022}  q quit"
        }
        Page::Clients => {
            "\u{2191}/\u{2193} select  \u{2022}  + credit  \u{2022}  - debit  \u{2022}  u keep funded on/off  \u{2022}  q quit"
        }
        Page::Chat => {
            "\u{2191}/\u{2193} select  \u{2022}  o new chat  \u{2022}  \u{23ce} reply  \u{2022}  c close  \u{2022}  R reopen  \u{2022}  q quit"
        }
        Page::Earnings => "\u{2191}/\u{2193} select an opinion  \u{2022}  r re-read the chain  \u{2022}  q quit",
        Page::Ledger => {
            "\u{2191}/\u{2193} select  \u{2022}  \u{23ce} open  \u{2022}  \u{2190} back  \u{2022}  f kind  \u{2022}  d detail  \u{2022}  m more  \u{2022}  r refresh  \u{2022}  q quit"
        }
        Page::Receipts => "\u{2191}/\u{2193} select a hop  \u{2022}  r refresh  \u{2022}  q quit",
        Page::Claims => {
            "\u{2191}/\u{2193} select  \u{2022}  a mark as root  \u{2022}  d remove root  \u{2022}  r refresh  \u{2022}  q quit"
        }
        Page::Cell => {
            "\u{2192}/\u{2190} section  \u{2022}  \u{2191}/\u{2193} lever  \u{2022}  \u{23ce} change  \u{2022}  e edit a key behind it  \u{2022}  p profiles  \u{2022}  d deviations  \u{2022}  n router guide"
        }
        Page::Pricing => {
            "\u{2191}/\u{2193} select  \u{2022}  +/- adjust 10%  \u{2022}  e exact value  \u{2022}  r refresh  \u{2022}  q quit"
        }
        // The one page that keeps `[`/`]` for itself: they switch which window the
        // arrows act on, which is why the group keys except it.
        Page::Schedule => {
            "\u{2192}/\u{2190} move edge 30m  \u{2022}  \u{2191}/\u{2193} which edge  \u{2022}  [/] window  \u{2022}  w on/off  \u{2022}  c closing  \u{2022}  \u{23ce} apply  \u{2022}  esc discard"
        }
        Page::Energy => "\u{2191}/\u{2193} select  \u{2022}  \u{23ce} / e edit  \u{2022}  q quit",
        Page::Config => {
            "\u{2191}/\u{2193} select  \u{2022}  \u{2192}/\u{2190} branch  \u{2022}  \u{23ce} toggle  \u{2022}  e edit  \u{2022}  a add  \u{2022}  d remove  \u{2022}  u reset staged  \u{2022}  U reset all  \u{2022}  / filter  \u{2022}  q quit"
        }
        Page::Logs => "/ filter  \u{2022}  x clear filter  \u{2022}  q quit",
        // The most used keys first: a narrow terminal drops hints from the end.
        Page::Offer => {
            "\u{2191}/\u{2193} move  \u{2022}  \u{23ce} open  \u{2022}  Tab pane  \u{2022}  1-3 tab  \u{2022}  / search  \u{2022}  n/N match  \u{2022}  g go to id  \u{2022}  c copy id  \u{2022}  b bibliography  \u{2022}  o only unused  \u{2022}  d/m descriptors or messages  \u{2022}  u used by  \u{2022}  i full id  \u{2022}  l/L link  \u{2022}  \u{232b} back  \u{2022}  r refresh  \u{2022}  q quit"
        }
        Page::Docs => {
            "\u{2191}/\u{2193} PgUp/PgDn Home/End  \u{2022}  \u{2190}/\u{2192} index/page  \u{2022}  \u{23ce} open/follow  \u{2022}  l/L link  \u{2022}  / search  \u{2022}  n/N match  \u{2022}  \u{232b} back  \u{2022}  r reload"
        }
    }
}

fn draw_footer(frame: &mut Frame, app: &App, area: Rect) {
    // The KyA gate owns the footer too: the keys that matter while it is up are its
    // own, and a page's shortcuts printed underneath an unanswered question would be
    // advertising keys that deliberately do nothing (issue #395).
    if app.awaiting_kya() {
        let lines = vec![
            Line::from(Span::styled(
                "Accepting is required to run this node.",
                Style::default().fg(warn()),
            )),
            Line::from(Span::styled(
                "y accept · n decline · ↑↓ scroll",
                Style::default().fg(muted()),
            )),
        ];
        frame.render_widget(Paragraph::new(lines).alignment(Alignment::Center), area);
        return;
    }
    let message_controls;
    let controls = if app.service_message_open() {
        message_controls = crate::message_view::controls(&app.service_message);
        message_controls.as_str()
    } else {
        page_controls(app.page())
    };
    // How to get anywhere, said once. SCHEDULE is the exception that has to be named
    // where it applies: a footer advertising `[/] group` on the one page where those
    // keys do something else would be advertising the wrong thing.
    let navigation = if app.service_message_open() {
        "click a tab or a row  \u{2022}  right-click for a menu"
    } else if app.page() == Page::Schedule {
        "1-8 group  \u{2022}  tab/shift+tab page in group  \u{2022}  click either row"
    } else if app.page() == Page::Offer {
        // 1-3 are the tabs of the page, and Tab moves between its panes.
        "[/] or 4-8 group  \u{2022}  shift+tab page in group  \u{2022}  click either row"
    } else {
        "[/] or 1-8 group  \u{2022}  tab/shift+tab page in group  \u{2022}  click either row"
    };
    let lines = vec![
        Line::from(Span::styled(
            fit_hints(controls, HINT_SEPARATOR, area.width as usize),
            Style::default().fg(muted()),
        )),
        navigation_line(navigation, &app.status, area.width),
    ];
    frame.render_widget(Paragraph::new(lines).alignment(Alignment::Center), area);
}

/// What separates one key hint from the next on the footer and in popups.
const HINT_SEPARATOR: &str = "  \u{2022}  ";

/// The footer's second line: how to move between pages, then the status message.
///
/// The status is what the last action said happened, so on a narrow terminal it is
/// the navigation hints that give way, whole hint by whole hint, and the status is
/// only cut once there is no navigation left to drop (issue #453).
fn navigation_line(navigation: &str, status: &str, width: u16) -> Line<'static> {
    const GAP: &str = "   ";
    let width = width as usize;
    let status_width = display_width(status);
    let full = display_width(navigation) + GAP.len() + status_width;
    if full <= width {
        return Line::from(vec![
            Span::styled(navigation.to_string(), Style::default().fg(muted())),
            Span::raw(GAP),
            Span::styled(status.to_string(), Style::default().fg(warn())),
        ]);
    }
    if status.is_empty() {
        return Line::from(Span::styled(
            fit_hints(navigation, HINT_SEPARATOR, width),
            Style::default().fg(muted()),
        ));
    }
    // Room for at least the first navigation hint and the gap beside the status?
    let first_hint = navigation.split(HINT_SEPARATOR).next().unwrap_or("");
    let room = width.saturating_sub(status_width + GAP.len());
    // (The hint, the separator, and the `…` that says more were dropped.)
    if room > display_width(first_hint) + display_width(HINT_SEPARATOR) {
        return Line::from(vec![
            Span::styled(fit_hints(navigation, HINT_SEPARATOR, room), Style::default().fg(muted())),
            Span::raw(GAP),
            Span::styled(status.to_string(), Style::default().fg(warn())),
        ]);
    }
    Line::from(Span::styled(truncate_ellipsis(status, width), Style::default().fg(warn())))
}

/// Body lines and hint text for the `EditConfig` popup, one variant per
/// [`EditKind`]: a checkbox, a steppable number, a cyclable enum picker, or the
/// original freeform text field (also used outside config editing, e.g. Connect
/// and the filter box).
fn edit_popup_body(app: &App) -> (Vec<Line<'static>>, String) {
    if app.input_mode == InputMode::AddConfigItem {
        // The quoting note is not decoration: a leading `*` is YAML's alias
        // indicator, so `*.example.com` unquoted is rejected as invalid YAML rather
        // than stored. A `*` anywhere else needs no quoting.
        return (
            vec![Line::from(app.input.clone())],
            "Enter appends • Esc cancels • a YAML literal, so quote a leading *: \"*.example.com\""
                .to_string(),
        );
    }
    if app.input_mode == InputMode::NewPack {
        return pack_popup_body(app);
    }
    if app.input_mode != InputMode::EditConfig {
        return (
            vec![Line::from(app.input.clone())],
            "Enter saves • Esc cancels • Ctrl+U clears".to_string(),
        );
    }

    match &app.edit_kind {
        EditKind::Bool => {
            let checked = app.input.trim() == "true";
            let label = if checked { "[x] true" } else { "[ ] false" };
            (
                vec![Line::from(Span::styled(
                    label,
                    Style::default().fg(text_colour()).bold(),
                ))],
                "Space / ←/→ toggles • Enter saves • Esc cancels".to_string(),
            )
        }
        EditKind::Number => (
            vec![Line::from(app.input.clone())],
            "↑/↓ adjust by 1 • type to overwrite • Enter saves • Esc cancels".to_string(),
        ),
        EditKind::Enum(options) => {
            let current = app.input.trim();
            let lines = options
                .iter()
                .map(|option| {
                    let selected = option == current;
                    let marker = if selected { "▸ " } else { "  " };
                    Line::from(Span::styled(
                        format!("{marker}{option}"),
                        if selected {
                            Style::default().fg(accent()).bold()
                        } else {
                            Style::default().fg(text_colour())
                        },
                    ))
                })
                .collect();
            (lines, "↑/↓ cycle • Enter saves • Esc cancels".to_string())
        }
        EditKind::Text => {
            let secret_hint = if app.edit_config_secret {
                " • existing secret hidden; blank keeps it, type \"\" to clear"
            } else {
                ""
            };
            let display = if app.edit_config_secret {
                "•".repeat(app.input.chars().count())
            } else {
                app.input.clone()
            };
            (
                vec![Line::from(display)],
                format!("Enter saves • Esc cancels • Ctrl+U clears{secret_hint}"),
            )
        }
    }
}

/// Break `text` into lines of at most `width` columns, on word boundaries.
///
/// Characters, not bytes: splitting a multi-byte one produces a replacement glyph.
/// An over-long word is left ragged rather than cut mid-token, because a truncated
/// path is one the operator might paste.
pub(crate) fn wrapped(text: &str, width: usize) -> Vec<String> {
    if width == 0 {
        return vec![text.to_string()];
    }
    let mut lines: Vec<String> = Vec::new();
    let mut current = String::new();
    for word in text.split_whitespace() {
        // Terminal columns rather than characters, so a line of CJK text is not
        // counted at half the room it takes (issue #453). The same count for ASCII.
        let would_be = if current.is_empty() {
            display_width(word)
        } else {
            display_width(&current) + 1 + display_width(word)
        };
        if !current.is_empty() && would_be > width {
            lines.push(std::mem::take(&mut current));
        }
        if !current.is_empty() {
            current.push(' ');
        }
        current.push_str(word);
    }
    if !current.is_empty() {
        lines.push(current);
    }
    if lines.is_empty() {
        lines.push(String::new());
    }
    lines
}

/// The pack prompt: what is typed, what it will pack (or why not), and the folders
/// that match what is being typed -- so a path can be walked to with Tab rather than
/// remembered.
fn pack_popup_body(app: &App) -> (Vec<Line<'static>>, String) {
    let base = app.pack_base_dir();
    let home = App::home_dir();
    let mut lines = vec![Line::from(app.input.clone())];
    if app.input.trim().is_empty() {
        lines.push(Line::from(Span::styled(
            format!("A relative folder is read from {}", base.display()),
            Style::default().fg(muted()),
        )));
    } else {
        lines.push(match crate::packs::input_feedback(&app.input, &base, home.as_deref()) {
            Ok(text) => Line::from(Span::styled(format!("✓ {text}"), Style::default().fg(good()))),
            Err(text) => Line::from(Span::styled(format!("✗ {text}"), Style::default().fg(warn()))),
        });
    }
    let matches = crate::packs::folder_matches(&app.input, &base, home.as_deref());
    if !matches.is_empty() {
        let shown: Vec<String> = matches
            .iter()
            .take(crate::packs::SUGGESTIONS)
            .map(|name| format!("{name}/"))
            .collect();
        let more = matches.len().saturating_sub(crate::packs::SUGGESTIONS);
        let tail = if more > 0 { format!("  (+{more})") } else { String::new() };
        lines.push(Line::from(Span::styled(
            format!("  {}{tail}", shown.join("  ")),
            Style::default().fg(muted()),
        )));
    }
    (
        lines,
        "Tab completes a folder • Enter packs in the background • Esc cancels • Ctrl+U clears"
            .to_string(),
    )
}

fn draw_input_popup(frame: &mut Frame, app: &App) {
    let (mut content, hint) = edit_popup_body(app);
    // Why a config edit may not stick, said before the value is typed rather than
    // after it is silently reverted.
    //
    // It is not this key, and it is not the file: config.yaml is world-writable by
    // install.sh and every editor here goes through one `yq` transaction. It is the
    // *restart* that transaction owes a serving node, which is `systemctl` and
    // therefore root -- so the same edit lands quietly on a stopped node and is
    // undone on a running one. That asymmetry is what made it look as though one
    // setting had been singled out.
    let root_hint = app.config_write_stage_hint().filter(|_| {
        matches!(
            app.input_mode,
            InputMode::EditConfig | InputMode::AddConfigItem
        )
    });
    // Measured against the popup's own inner width, so the box grows by however
    // many rows the warning actually takes on this terminal instead of by a guess.
    let probe = centered_rect(72, 3, frame.size());
    let hint_rows = root_hint
        .map(|hint| wrapped(hint, probe.width.saturating_sub(2) as usize).len() as u16)
        .unwrap_or(0);
    let height = (content.len() as u16 + 2).max(3) + 2 + hint_rows;
    let area = centered_rect(72, height, frame.size());
    frame.render_widget(Clear, area);
    // Whole keys or none: a hint cut mid-word names a key that does not exist.
    let hint = fit_hints(&hint, " • ", area.width.saturating_sub(2) as usize);
    content.push(Line::from(Span::styled(hint, Style::default().fg(muted()))));
    if let Some(root_hint) = root_hint {
        // Wrapped here rather than through `Paragraph::wrap`, which would also
        // reflow the value being edited -- a YAML literal broken across lines is a
        // different literal, and this popup is where an operator checks what they
        // typed.
        for line in wrapped(root_hint, area.width.saturating_sub(2) as usize) {
            content.push(Line::from(Span::styled(line, Style::default().fg(warn()))));
        }
    }
    let popup = Paragraph::new(content)
        .block(
            Block::bordered()
                .title(Span::styled(
                    format!(" {} ", app.input_title),
                    Style::default().fg(accent()).bold(),
                ))
                .border_style(Style::default().fg(accent())),
        )
        .style(Style::default().fg(text_colour()).bg(popup_background()));
    frame.render_widget(popup, area);
}

fn draw_confirm_popup(frame: &mut Frame, app: &App) {
    // The question wraps rather than running off the box on a narrow terminal: it
    // names what is about to be deleted or killed, and that is the part to read
    // before pressing y (issue #453). One line, the usual case, is the box it always
    // was.
    let probe = centered_rect(60, 6, frame.size());
    let question = wrapped(&app.input_title, probe.width.saturating_sub(2) as usize);
    let area = centered_rect(60, question.len() as u16 + 5, frame.size());
    frame.render_widget(Clear, area);
    let mut content: Vec<Line> = question
        .into_iter()
        .map(|line| Line::from(Span::styled(line, Style::default().fg(text_colour()).bold())))
        .collect();
    content.push(Line::from(""));
    content.push(Line::from(Span::styled(
        fit_hints("y confirms • n / Esc cancels", " • ", area.width.saturating_sub(2) as usize),
        Style::default().fg(muted()),
    )));
    let popup = Paragraph::new(content)
        .alignment(Alignment::Center)
        .block(
            Block::bordered()
                .title(Span::styled(" CONFIRM ", Style::default().fg(warn()).bold()))
                .border_style(Style::default().fg(warn())),
        )
        .style(Style::default().fg(text_colour()).bg(popup_background()));
    frame.render_widget(popup, area);
}

fn draw_details_popup(frame: &mut Frame, app: &App) {
    let (title, text, scroll, lines) = match &app.details {
        Some(details) => (
            details.title.clone(),
            details.lines.join("\n"),
            details.scroll as u16,
            details.lines.len() as u16,
        ),
        None => (String::new(), String::new(), 0, 0),
    };
    let sectioned = !app.details_tabs.is_empty() && app.input_mode == InputMode::Details;
    let confirming = app.input_mode == InputMode::ConfirmWrites;
    let gating = app.input_mode == InputMode::AcceptKya;
    // A diff of five keys in a box of thirty rows reads as if something is missing,
    // so the overlay is sized to what it holds. The KyA gate is the exception and
    // takes everything: it is not covering a page, it *is* the screen (issue #395).
    let height = if gating {
        // Everything but the footer, which carries the two keys that answer it: an
        // overlay that covered its own instructions would be the one thing on screen
        // and still not say what to press.
        frame.size().height.saturating_sub(4).max(8)
    } else {
        (lines + 2 + u16::from(sectioned)).clamp(8, frame.size().height.saturating_sub(4).max(8))
    };
    let area = centered_rect(if gating { 94 } else { 80 }, height, frame.size());
    frame.render_widget(Clear, area);
    let keys = if gating {
        "y accept · n decline · ↑↓ scroll"
    } else if matches!(app.pending_action, Some(crate::app::PendingAction::EditLever { .. })) {
        "y continue • n cancel • ↑/↓ scroll"
    } else if confirming {
        "y apply • n cancel • ↑/↓ scroll"
    } else if sectioned {
        "←/→ section • ↑/↓ scroll • Esc close"
    } else {
        "↑/↓ scroll • Esc close"
    };
    let colour = if confirming || gating { warn() } else { accent() };
    let block = Block::bordered()
        .title(Span::styled(
            format!(" {title} • {keys} "),
            Style::default().fg(colour).bold(),
        ))
        .border_style(Style::default().fg(colour))
        .style(Style::default().fg(text_colour()).bg(popup_background()));
    let inner = crate::layout_util::wrap_guard(
        block.inner(area),
        crate::layout_util::has_wide_glyph(&text),
    );
    frame.render_widget(block, area);
    let inner = if sectioned && inner.height > 1 {
        let rows = Layout::vertical([Constraint::Length(1), Constraint::Fill(1)]).split(inner);
        frame.render_widget(
            Paragraph::new(details_tab_bar(&app.details_tabs, app.details_tab, rows[0].width))
                .style(Style::default().bg(popup_background())),
            rows[0],
        );
        rows[1]
    } else {
        inner
    };
    let body: Text = if sectioned {
        Text::from(
            app.details
                .iter()
                .flat_map(|details| details.lines.iter())
                .map(|line| details_line(line))
                .collect::<Vec<Line>>(),
        )
    } else {
        Text::from(text)
    };
    let popup = Paragraph::new(body)
        .scroll((scroll, 0))
        .wrap(Wrap { trim: false })
        .style(Style::default().fg(text_colour()).bg(popup_background()));
    frame.render_widget(popup, inner);
}

/// The row of section names over a sectioned Details overlay, the current one marked.
/// The names are cut to the width rather than wrapped: a second row would take a line
/// from the text, and `1`-`9` and `←/→` reach every section anyway.
fn details_tab_bar(tabs: &[(String, Vec<String>)], current: usize, width: u16) -> Line<'static> {
    let mut spans: Vec<Span<'static>> = Vec::new();
    let mut used = 0usize;
    for (index, (title, _)) in tabs.iter().enumerate() {
        let label = format!(" {} {} ", index + 1, title);
        let columns = display_width(&label) + 1;
        if used + columns > width as usize {
            break;
        }
        used += columns;
        let style = if index == current {
            Style::default().fg(inverse_text()).bg(accent()).bold()
        } else {
            Style::default().fg(muted())
        };
        spans.push(Span::styled(label, style));
        spans.push(Span::raw(" "));
    }
    Line::from(spans)
}

/// One line of a service report, coloured by the level an assumption starts with.
fn details_line(line: &str) -> Line<'static> {
    let colour = if line.starts_with("[RISK]") {
        Some(bad())
    } else if line.starts_with("[warn]") {
        Some(warn())
    } else if line.starts_with("[ ok ]") {
        Some(good())
    } else {
        None
    };
    match colour {
        Some(colour) if line.len() >= 6 => Line::from(vec![
            Span::styled(line[..6].to_string(), Style::default().fg(colour).bold()),
            Span::raw(line[6..].to_string()),
        ]),
        _ => Line::from(line.to_string()),
    }
}

/// A popup `percent_x` of `area`'s width and `height` rows tall, centred.
///
/// Never narrower than [`POPUP_MIN_WIDTH`] while the screen is wider than that: a
/// percentage of a 40-column terminal is a box too narrow for the sentence inside it
/// (issue #453). Never larger than `area` either way.
pub(crate) fn centered_rect(percent_x: u16, height: u16, area: Rect) -> Rect {
    let vertical = Layout::vertical([
        Constraint::Fill(1),
        Constraint::Length(height.min(area.height)),
        Constraint::Fill(1),
    ])
    .split(area);
    let rect = Layout::horizontal([
        Constraint::Percentage((100 - percent_x) / 2),
        Constraint::Percentage(percent_x),
        Constraint::Percentage((100 - percent_x) / 2),
    ])
    .split(vertical[1])[1];
    if rect.width >= POPUP_MIN_WIDTH.min(area.width) {
        return rect;
    }
    crate::layout_util::centered_rect_clamped(POPUP_MIN_WIDTH, rect.height, vertical[1])
}

/// The narrowest a centred popup is drawn, on any terminal at least that wide.
const POPUP_MIN_WIDTH: u16 = 38;

/// One table cell as text and a style, so it can be cut to whatever width its
/// column ends up drawn at (issue #453). A `Cell` cannot be: it keeps no text to cut.
pub(crate) struct TextCell {
    text: String,
    style: Style,
}

impl TextCell {
    pub(crate) fn style(mut self, style: Style) -> Self {
        self.style = style;
        self
    }
}

impl From<String> for TextCell {
    fn from(text: String) -> Self {
        Self { text, style: Style::default() }
    }
}

impl From<&str> for TextCell {
    fn from(text: &str) -> Self {
        text.to_string().into()
    }
}

/// The width a table's `"▸ "` highlight symbol takes, which `Table` reserves on
/// every row only while a row is selected.
pub(crate) const HIGHLIGHT_GUTTER: u16 = 2;

/// A bordered table with its columns fitted to `area` (issue #453): those that do not
/// fit at their minimum width hidden, least important first, and every cell cut to
/// its column with an ellipsis instead of mid-word.
///
/// `selected` is whether a row is highlighted, i.e. whether the highlight gutter
/// takes its columns. Returns the column layout too, for a hit test to find a column
/// where it was actually drawn rather than where it would be on a wide terminal.
pub(crate) fn fitted_table(
    columns: &[crate::layout_util::Column<'_>],
    rows: Vec<(Vec<TextCell>, Style)>,
    area: Rect,
    selected: bool,
) -> (Table<'static>, crate::layout_util::FittedColumns) {
    let gutter = if selected { HIGHLIGHT_GUTTER } else { 0 };
    let available = area.width.saturating_sub(2).saturating_sub(gutter);
    let fitted = crate::layout_util::fit_columns(columns, available);
    let cut = |text: &str, position: usize| truncate_ellipsis(text, fitted.widths[position] as usize);
    let header = header_row(
        fitted
            .keep
            .iter()
            .enumerate()
            .map(|(position, index)| cut(columns[*index].header, position))
            .collect::<Vec<_>>()
            .iter()
            .map(String::as_str)
            .collect(),
    );
    let rows: Vec<Row<'static>> = rows
        .into_iter()
        .map(|(cells, style)| {
            let cells = crate::layout_util::pick(cells, &fitted.keep)
                .into_iter()
                .enumerate()
                .map(|(position, cell)| Cell::from(cut(&cell.text, position)).style(cell.style))
                .collect::<Vec<_>>();
            Row::new(cells).style(style)
        })
        .collect();
    let widths: Vec<Constraint> = fitted.widths.iter().map(|width| Constraint::Length(*width)).collect();
    (Table::new(rows, widths).header(header), fitted)
}

/// The `[start, end)` screen columns column `index` of a table drawn by
/// [`fitted_table`] in `area` occupies, or `None` when it was hidden. What the
/// click-to-copy id columns hit-test against.
pub(crate) fn fitted_column_x(
    area: Rect,
    fitted: &crate::layout_util::FittedColumns,
    index: usize,
    selected: bool,
) -> Option<(u16, u16)> {
    let (offset, width) = fitted.column(index)?;
    let gutter = if selected { HIGHLIGHT_GUTTER } else { 0 };
    let start = area.x.saturating_add(1 /* left border */).saturating_add(gutter).saturating_add(offset);
    let end = start.saturating_add(width).min(area.right().saturating_sub(1));
    (start < end).then_some((start, end))
}

pub(crate) fn header_row(labels: Vec<&str>) -> Row<'static> {
    Row::new(
        labels
            .into_iter()
            .map(|label| Cell::from(label.to_string()))
            .collect::<Vec<_>>(),
    )
    .style(Style::default().fg(accent()).bold())
    .bottom_margin(1)
}

pub(crate) fn section_block(title: impl Into<String>, color: Color) -> Block<'static> {
    Block::bordered()
        .title(Span::styled(
            title.into(),
            Style::default().fg(color).bold(),
        ))
        .border_style(Style::default().fg(color))
}

pub(crate) fn selected_style() -> Style {
    Style::default().fg(inverse_text()).bg(accent()).bold()
}

pub(crate) fn nonempty<'a>(value: &'a str, fallback: &'a str) -> &'a str {
    if value.trim().is_empty() {
        fallback
    } else {
        value
    }
}

fn visible_tail(lines: &[String], count: usize) -> String {
    let start = lines.len().saturating_sub(count);
    lines[start..].join("\n")
}

#[cfg(test)]
mod tests {

    /// The power line has to say which of four different measurements it is showing.
    /// A package counter, a rail, the supply's input and a plug at the wall are not
    /// interchangeable, and naming one of them for another misreads by whatever the
    /// missing parts of the machine draw.
    mod power_line {
        use super::super::node_power_line;
        use crate::app::NodeEnergy;

        fn line(watts: Option<f64>, backend: &str, is_floor: bool) -> String {
            node_power_line(&NodeEnergy {
                watts,
                backend: backend.to_string(),
                is_floor,
                ..NodeEnergy::default()
            })
        }

        #[test]
        fn a_partial_source_is_named_and_marked_a_floor() {
            assert_eq!(line(Some(12.0), "rapl", true), "12 W · rapl floor");
            assert_eq!(line(Some(9.0), "hwmon", true), "9.00 W · hwmon floor");
        }

        #[test]
        fn a_combined_source_keeps_the_names_of_its_parts() {
            assert_eq!(line(Some(150.0), "rapl+nvml", true), "150 W · rapl+nvml floor");
        }

        #[test]
        fn a_whole_machine_source_is_not_called_a_floor() {
            assert_eq!(line(Some(200.0), "ipmi", false), "200 W · ipmi");
            assert_eq!(line(Some(180.0), "smart_plug", false), "180 W · smart_plug");
        }

        #[test]
        fn the_estimate_says_it_is_one() {
            assert_eq!(line(Some(90.0), "model", false), "90 W · model estimate");
        }

        #[test]
        fn no_sample_is_a_dash_and_never_a_zero() {
            assert_eq!(line(None, "rapl", true), "—");
            assert_eq!(line(f64::NAN.into(), "rapl", true), "—");
        }
    }

    /// The working day has to be legible as a day. Drawn rather than described,
    /// because the layout is the feature: a bar spanning half the pane or an axis
    /// stopping at 21 is not a mistake reading the code catches.
    mod schedule_page {
        use super::super::draw_schedule;
        use crate::app::{App, Page};
        use ratatui::style::Color;
        use ratatui::{backend::TestBackend, Terminal};

        fn screen(width: u16, height: u16, config: &str, now: u16) -> String {
            let mut app = App::new();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Schedule)
                .unwrap();
            app.config_document = Some(serde_yaml::from_str(config).unwrap());
            app.now_minute = now;
            let backend = TestBackend::new(width, height);
            let mut terminal = Terminal::new(backend).unwrap();
            terminal
                .draw(|frame| draw_schedule(frame, &mut app, frame.size()))
                .unwrap();
            let buffer = terminal.backend().buffer().clone();
            (0..buffer.area.height)
                .map(|row| {
                    (0..buffer.area.width)
                        .map(|column| buffer.get(column, row).symbol())
                        .collect::<String>()
                })
                .collect::<Vec<_>>()
                .join("\n")
        }

        const NIGHT: &str = "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '22:00'\n      END: '06:00'\n  ON_CLOSE: refuse\n";

        /// A month of demand: busy through the evening, refused work at 20:00 and
        /// 21:00 -- the hours this node is closed through.
        fn evening_demand() -> crate::app::DemandByHour {
            let mut demand = crate::app::DemandByHour::default();
            for (hour, held) in [(9, 1), (12, 2), (17, 4), (18, 6), (19, 7), (20, 8), (21, 5), (23, 2)] {
                demand.held[hour] = held;
            }
            demand.refused[20] = 11;
            demand.refused[21] = 4;
            demand
        }

        fn screen_with_demand(config: &str, now: u16, demand: crate::app::DemandByHour) -> String {
            let mut app = App::new();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Schedule)
                .unwrap();
            app.config_document = Some(serde_yaml::from_str(config).unwrap());
            app.now_minute = now;
            app.demand = demand;
            let backend = TestBackend::new(100, 26);
            let mut terminal = Terminal::new(backend).unwrap();
            terminal
                .draw(|frame| draw_schedule(frame, &mut app, frame.size()))
                .unwrap();
            let buffer = terminal.backend().buffer().clone();
            (0..buffer.area.height)
                .map(|row| {
                    (0..buffer.area.width)
                        .map(|column| buffer.get(column, row).symbol())
                        .collect::<String>()
                })
                .collect::<Vec<_>>()
                .join("\n")
        }

        /// The row of demand blocks, and the row of refusals under it.
        fn demand_rows(screen: &str) -> Vec<&str> {
            screen
                .lines()
                .filter(|line| {
                    line.chars()
                        .any(|glyph| ('▁'..='█').contains(&glyph) && glyph != '█')
                        || (line.contains('█') && !line.contains('░'))
                })
                .collect()
        }

        #[test]
        fn a_node_with_no_history_says_so_instead_of_drawing_a_flat_line() {
            // A flat bar would read as "nobody ever asked for anything", which is a
            // different claim from "this has not been recorded yet".
            let screen = screen_with_demand(NIGHT, 12 * 60, crate::app::DemandByHour::default());
            assert!(screen.contains("No demand recorded yet"), "{screen}");
        }

        #[test]
        fn demand_is_drawn_on_the_same_axis_as_the_window() {
            // The entire point: an operator has to be able to see that they are closed
            // through their own busiest hours. Two charts on two axes would leave that
            // to be lined up by eye.
            let screen = screen_with_demand(NIGHT, 12 * 60, evening_demand());
            let rows = demand_rows(&screen);
            assert!(!rows.is_empty(), "no demand row on screen:\n{screen}");

            let per_hour = 4;
            let held = cells(rows[0]);
            let column = |hour: usize| held[hour * per_hour];
            assert_eq!(column(3), ' ', "03:00 had no demand: {held:?}");
            assert_ne!(column(20), ' ', "20:00 was the busiest hour: {held:?}");
            assert_eq!(
                held.len(),
                cells(bar(&screen)).len(),
                "the demand row and the window are not the same width"
            );
        }

        #[test]
        fn the_busiest_hour_is_full_height_and_a_quiet_one_is_still_visible() {
            let screen = screen_with_demand(NIGHT, 12 * 60, evening_demand());
            let held = cells(demand_rows(&screen)[0]);
            let per_hour = 4;
            assert_eq!(held[20 * per_hour], '█', "peak hour");
            // One instance out of a peak of eight must not round away to nothing.
            assert_eq!(held[9 * per_hour], '▁', "quiet hour");
        }

        #[test]
        fn work_refused_for_being_closed_gets_its_own_row_and_a_total() {
            let screen = screen_with_demand(NIGHT, 12 * 60, evening_demand());
            assert!(
                screen.contains("15 refused for being closed"),
                "the cost of the operator's own hours is not stated:\n{screen}"
            );
            assert!(screen.contains("peak 8 held"), "{screen}");
            assert_eq!(
                demand_rows(&screen).len(),
                2,
                "refusals should be a row of their own:\n{screen}"
            );
        }

        #[test]
        fn nothing_refused_is_said_plainly_rather_than_left_blank() {
            let mut demand = evening_demand();
            demand.refused = [0; 24];
            let screen = screen_with_demand(NIGHT, 12 * 60, demand);
            assert!(screen.contains("nothing refused for being closed"), "{screen}");
            assert_eq!(demand_rows(&screen).len(), 1, "an empty row was drawn:\n{screen}");
        }
        const DAY: &str = "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '09:00'\n      END: '18:00'\n  ON_CLOSE: stop\n";

        /// The bar of open/closed blocks, whatever row it landed on.
        fn bar(screen: &str) -> &str {
            screen
                .lines()
                .find(|line| line.contains('█') || line.contains('░'))
                .unwrap_or_else(|| panic!("no day bar on screen:\n{screen}"))
        }

        /// A drawn row without the pane border, so a column index is an hour rather
        /// than an hour plus one. Indexing straight into the screen line reads the
        /// cell next door, which only shows where neighbouring cells differ.
        fn cells(line: &str) -> Vec<char> {
            line.chars().filter(|glyph| *glyph != '│').collect()
        }

        /// The foreground colour of every cell of the day bar.
        ///
        /// An open hour and the open hour "now" falls in are the same glyph, so the
        /// only place their difference exists is the colour -- and a test reading the
        /// rendered text cannot see it.
        fn bar_colours(width: u16, height: u16, config: &str, now: u16) -> Vec<Color> {
            let mut app = App::new();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Schedule)
                .unwrap();
            app.config_document = Some(serde_yaml::from_str(config).unwrap());
            app.now_minute = now;
            let mut terminal = Terminal::new(TestBackend::new(width, height)).unwrap();
            terminal
                .draw(|frame| draw_schedule(frame, &mut app, frame.size()))
                .unwrap();
            let buffer = terminal.backend().buffer().clone();
            let row = (0..buffer.area.height)
                .find(|row| {
                    (0..buffer.area.width)
                        .any(|column| matches!(buffer.get(column, *row).symbol(), "█" | "░"))
                })
                .expect("a day bar");
            (0..buffer.area.width)
                .filter(|column| buffer.get(*column, row).symbol() != "│")
                .map(|column| buffer.get(column, row).style().fg.unwrap_or(Color::Reset))
                .collect()
        }

        #[test]
        fn the_axis_spans_the_whole_day() {
            let screen = screen(100, 24, NIGHT, 12 * 60);
            // 24 closes the day: an axis stopping at 21 reads as if the last three
            // hours were outside the chart.
            for hour in ["00", "03", "06", "09", "12", "15", "18", "21", "24"] {
                assert!(screen.contains(hour), "{hour} missing from the axis:\n{screen}");
            }
        }

        #[test]
        fn the_bar_spans_the_pane_rather_than_stopping_halfway() {
            let screen = screen(100, 24, DAY, 12 * 60);
            let blocks = bar(&screen)
                .chars()
                .filter(|glyph| *glyph == '█' || *glyph == '░' || *glyph == '▒')
                .count();
            // A whole number of cells per hour, as wide as the pane allows: 96 of the
            // 98 usable columns at this width, not 48 of them.
            assert!(blocks >= 96, "the bar is only {blocks} cells wide:\n{screen}");
            assert_eq!(blocks % 24, 0, "hours are not all the same width: {blocks}");
        }

        #[test]
        fn a_day_shift_is_open_in_the_middle_and_closed_at_both_ends() {
            let bar = cells(bar(&screen(100, 24, DAY, 12 * 60)));
            let open_at = |hour: usize| bar[hour * 4];
            assert_eq!(open_at(3), '░', "03:00 should be closed");
            assert_eq!(open_at(12), '█', "12:00 should be open");
            assert_eq!(open_at(20), '░', "20:00 should be closed");
        }

        #[test]
        fn a_night_shift_is_open_at_both_ends_and_says_it_is_one_window() {
            let screen = screen(100, 24, NIGHT, 23 * 60);
            let bar = cells(bar(&screen));
            let per_hour = 4;
            assert_eq!(bar[2 * per_hour], '█', "02:00 open");
            assert_eq!(bar[12 * per_hour], '░', "12:00 closed");
            // Drawn on a straight 00→24 axis the night shift is two runs of blocks, so
            // the one thing the picture cannot say has to be written down.
            assert!(
                screen.contains("one window through midnight"),
                "nothing says the two ends are one window:\n{screen}"
            );
        }

        #[test]
        fn the_marker_says_whether_it_is_open_right_now() {
            let open = screen(100, 24, NIGHT, 23 * 60 + 40);
            assert!(open.contains("now 23:40"), "{open}");
            assert!(open.contains("OPEN"), "{open}");
            assert!(open.contains("closes in"), "{open}");

            let closed = screen(100, 24, NIGHT, 12 * 60);
            assert!(closed.contains("CLOSED"), "{closed}");
            assert!(closed.contains("opens in"), "{closed}");
        }

        #[test]
        fn a_window_that_is_off_says_so_next_to_the_hours_it_is_not_enforcing() {
            let screen = screen(
                100,
                24,
                "activity_window:\n  ENABLED: false\n  WINDOWS:\n    - START: '09:00'\n      END: '18:00'\n",
                11 * 60,
            );
            assert!(screen.contains("the schedule is off"), "{screen}");
            // The duration line still names the hours a switched-off window would
            // enforce.
            assert!(screen.contains("9 h a day"), "{screen}");
            assert!(!screen.contains("24 h a day"), "{screen}");
        }

        #[test]
        fn stopping_at_closing_time_is_spelled_out() {
            let screen = screen(100, 24, DAY, 12 * 60);
            assert!(screen.contains("destroyed mid-flight"), "{screen}");
        }

        #[test]
        fn a_narrow_terminal_still_draws_a_day() {
            // One cell per hour is the floor; below that the pane is left empty rather
            // than drawing an axis whose hours are different widths.
            let screen = screen(40, 24, DAY, 12 * 60);
            assert!(screen.contains("00"), "{screen}");
            let blocks = bar(&screen)
                .chars()
                .filter(|glyph| *glyph == '█' || *glyph == '░' || *glyph == '▒')
                .count();
            assert_eq!(blocks, 24, "expected one cell per hour:\n{screen}");
        }

        /// The bar has to *move*, which is the one property a single rendering cannot
        /// show.
        ///
        /// Drawn at two injected times rather than by waiting: `now` is a field on
        /// `App` and no draw function asks the host clock what time it is, so "an hour
        /// later" is a value rather than a sleep.
        mod the_marker_travels_with_the_clock {
            use super::{bar, cells, screen, DAY, NIGHT};

            /// Which column the `▲` landed in, and what row it was on.
            fn marker_column(screen: &str) -> usize {
                let row = screen
                    .lines()
                    .find(|line| line.contains('▲'))
                    .unwrap_or_else(|| panic!("no now-marker on screen:\n{screen}"));
                cells(row)
                    .iter()
                    .position(|glyph| *glyph == '▲')
                    .expect("the marker is on the row that contains it")
            }

            #[test]
            fn an_hour_later_the_marker_is_further_along_the_day() {
                let morning = screen(100, 24, DAY, 10 * 60);
                let afternoon = screen(100, 24, DAY, 14 * 60);

                let (early, late) = (marker_column(&morning), marker_column(&afternoon));
                assert!(
                    late > early,
                    "the marker did not advance: 10:00 at {early}, 14:00 at {late}\
                     \n{morning}\n{afternoon}"
                );
                // Four hours at four cells an hour, on a bar this wide.
                assert_eq!(late - early, 16, "the marker moved the wrong distance");
            }

            /// Every quarter-hour step is visible at the finest resolution the bar
            /// draws. A marker that only moved once an hour would be standing still
            /// for most of the time anybody is looking at it.
            #[test]
            fn it_moves_within_the_hour_too() {
                let columns: Vec<usize> = [0, 15, 30, 45]
                    .iter()
                    .map(|minutes| marker_column(&screen(100, 24, DAY, 10 * 60 + minutes)))
                    .collect();

                assert_eq!(columns, vec![columns[0], columns[0] + 1, columns[0] + 2, columns[0] + 3]);
            }

            /// The marker stands over the cell it describes. A label drawn beside it
            /// must not push the arrow off the column whose open/closed state it is
            /// pointing at.
            #[test]
            fn it_stands_over_the_cell_it_describes() {
                for now in [0, 9 * 60, 12 * 60 + 30, 20 * 60] {
                    let screen = screen(100, 24, DAY, now);
                    let column = marker_column(&screen);
                    let expected = (now / 15) as usize;
                    assert_eq!(column, expected, "at {now} minutes:\n{screen}");
                }
            }

            /// The same instant the bar's colour changes at, spelled out. The cell the
            /// marker sits on is the one whose state flipped.
            #[test]
            fn the_open_closed_label_flips_when_the_window_does() {
                // 09:00 is START, and START is inclusive.
                let before = screen(100, 24, DAY, 8 * 60 + 45);
                let after = screen(100, 24, DAY, 9 * 60);
                assert!(before.contains("CLOSED"), "08:45 should be closed:\n{before}");
                assert!(after.contains("OPEN"), "09:00 should be open:\n{after}");
                assert!(!after.contains("CLOSED"), "09:00 still reads closed:\n{after}");

                // 18:00 is END, and END is exclusive.
                let last = screen(100, 24, DAY, 17 * 60 + 45);
                let closed = screen(100, 24, DAY, 18 * 60);
                assert!(last.contains("OPEN"), "17:45 should be open:\n{last}");
                assert!(closed.contains("CLOSED"), "18:00 should be closed:\n{closed}");
            }

            /// The cell under the marker is the one whose state the label names, so
            /// the two halves of the same claim cannot drift apart.
            ///
            /// A closed "now" is `▒` against its `░` neighbours; an open one is `█`
            /// like its neighbours and is told apart by colour, which is why this
            /// reads the buffer rather than the text.
            #[test]
            fn the_cell_under_the_marker_agrees_with_the_label() {
                let closed = screen(100, 24, DAY, 3 * 60);
                let column = marker_column(&closed);
                let row = cells(bar(&closed));
                assert_eq!(row[column], '▒', "the closed 'now' cell:\n{closed}");
                assert_ne!(row[column + 4], '▒', "only 'now' is marked:\n{closed}");
                assert!(closed.contains("CLOSED"), "{closed}");

                let open = screen(100, 24, DAY, 12 * 60);
                let column = marker_column(&open);
                let row = cells(bar(&open));
                assert_eq!(row[column], '█', "the open 'now' cell:\n{open}");
                assert!(open.contains("OPEN"), "{open}");
                assert_ne!(
                    super::bar_colours(100, 24, DAY, 12 * 60)[column],
                    super::bar_colours(100, 24, DAY, 12 * 60)[column + 4],
                    "an open 'now' cell is not distinguished from the rest of the window"
                );
            }

            /// The clock rides with the arrow. A `▲` alone on an empty row moves one
            /// cell a quarter of an hour, which over any stretch somebody watches is
            /// indistinguishable from a marker that is stuck.
            #[test]
            fn the_time_travels_next_to_the_marker() {
                let screen = screen(100, 24, DAY, 14 * 60 + 30);
                let row = screen.lines().find(|line| line.contains('▲')).unwrap();

                assert!(row.contains("14:30"), "the marker carries no clock:\n{screen}");
                // And it is the same figure the summary line states, so the two cannot
                // disagree about what time it is.
                assert!(screen.contains("now 14:30"), "{screen}");
            }

            /// Near midnight the label would run off the right-hand edge and be clipped
            /// to half a time of day -- at exactly the hour a night-shift node is about
            /// to close.
            #[test]
            fn the_clock_flips_to_the_left_at_the_end_of_the_day() {
                let screen = screen(100, 24, NIGHT, 23 * 60 + 45);
                let row = screen.lines().find(|line| line.contains('▲')).unwrap();

                assert!(row.contains("23:45"), "the clock was clipped:\n{screen}");
                let marker = row.find('▲').unwrap();
                let clock = row.find("23:45").unwrap();
                assert!(clock < marker, "the clock should sit left of the marker: {row:?}");
            }

            /// Midnight is a column, not an absence. `00:00` is minute zero, so the
            /// marker belongs on the very first cell rather than nowhere.
            #[test]
            fn midnight_puts_the_marker_on_the_first_cell() {
                let screen = screen(100, 24, NIGHT, 0);

                assert_eq!(marker_column(&screen), 0, "{screen}");
                // And a night shift is open through it.
                assert!(screen.contains("OPEN"), "{screen}");
            }

            /// A day the node is open through the whole of still gets a marker: "where
            /// are we" is a question a flat bar cannot answer either.
            #[test]
            fn a_schedule_that_is_off_still_says_where_now_is() {
                let screen = screen(
                    100,
                    24,
                    "activity_window:\n  ENABLED: false\n  WINDOWS:\n    - START: '09:00'\n      END: '18:00'\n",
                    16 * 60,
                );

                assert_eq!(marker_column(&screen), 64, "{screen}");
                assert!(screen.contains("now 16:00"), "{screen}");
            }

            /// The marker survives the coarsest bar the page draws, where one cell is
            /// a whole hour and the label is most of the row.
            #[test]
            fn a_narrow_terminal_keeps_the_marker_on_the_bar() {
                let screen = screen(40, 24, DAY, 20 * 60);
                let column = marker_column(&screen);

                assert_eq!(column, 20, "one cell per hour:\n{screen}");
                assert!(screen.contains("20:00"), "{screen}");
            }
        }
    }

    /// The cell is a panel an operator reads to decide something, so what matters is
    /// that the decision and where it is currently set are both legibly on screen --
    /// at both layouts, and without a secret leaking into either.
    mod cell_page {
        use super::super::{draw_cell, lever_line};
        use crate::app::App;
        use crate::cell::{self, LeverKind};
        use ratatui::{backend::TestBackend, Terminal};

        fn screen(width: u16, height: u16, config: &str) -> String {
            let mut app = App::new();
            // The page derives every lever from the cached document, the same one
            // the refresh sweep reloads, so the fixture goes there.
            app.config_document = Some(serde_yaml::from_str(config).unwrap());
            let backend = TestBackend::new(width, height);
            let mut terminal = Terminal::new(backend).unwrap();
            terminal
                .draw(|frame| draw_cell(frame, &mut app, frame.size()))
                .unwrap();
            let buffer = terminal.backend().buffer().clone();
            (0..buffer.area.height)
                .map(|row| {
                    (0..buffer.area.width)
                        .map(|column| buffer.get(column, row).symbol())
                        .collect::<String>()
                })
                .collect::<Vec<_>>()
                .join("\n")
        }

        /// The button, drawn and clickable: it is the visible way to do what `p` does.
        #[test]
        fn a_button_opens_the_profile_deck() {
            let mut app = App::new();
            app.config_document = Some(serde_yaml::from_str(RENTING).unwrap());
            let mut terminal = Terminal::new(TestBackend::new(140, 40)).unwrap();
            terminal
                .draw(|frame| draw_cell(frame, &mut app, frame.size()))
                .unwrap();

            let area = app.profile_button_area;
            assert!(area.width > 0 && area.height == 1, "no button: {area:?}");
            let buffer = terminal.backend().buffer().clone();
            let drawn: String = (area.x..area.x + area.width)
                .map(|x| buffer.get(x, area.y).symbol())
                .collect();
            assert!(drawn.contains("CHANGE PROFILE"), "{drawn}");
            // Filled, so it reads as a button and not as a label.
            assert_ne!(buffer.get(area.x, area.y).bg, ratatui::style::Color::Reset);
            assert!(drawn.contains('p'));
        }

        /// A click on the button is a click on the page, and it opens the same deck
        /// as the key. A click beside it does not.
        #[test]
        fn clicking_the_button_opens_the_deck_and_clicking_beside_it_does_not() {
            use crate::app::{InputMode, Page};
            let mut app = App::new();
            app.config_document = Some(serde_yaml::from_str(RENTING).unwrap());
            app.tabs.select_page(Page::Cell);
            let mut terminal = Terminal::new(TestBackend::new(140, 40)).unwrap();
            terminal
                .draw(|frame| draw_cell(frame, &mut app, frame.size()))
                .unwrap();
            let area = app.profile_button_area;

            app.click_at(area.x.saturating_sub(2), area.y);
            assert_eq!(app.input_mode, InputMode::Normal, "beside the button");

            app.click_at(area.x + area.width / 2, area.y);
            assert_eq!(app.input_mode, InputMode::PickProfile);
            assert!(!app.profile_first_run, "from POLICIES it is not the first run");
        }

        /// The button gives the summary no say: it is there at every size the page is
        /// drawn at, in its short form where the long one does not fit.
        #[test]
        fn the_button_survives_a_narrow_terminal() {
            for width in [60u16, 70, 80, 100, 140] {
                let mut app = App::new();
                app.config_document = Some(serde_yaml::from_str(RENTING).unwrap());
                let mut terminal = Terminal::new(TestBackend::new(width, 30)).unwrap();
                terminal
                    .draw(|frame| draw_cell(frame, &mut app, frame.size()))
                    .unwrap();
                let area = app.profile_button_area;
                assert!(area.width > 0, "no button at {width} columns");
                assert!(area.right() <= width, "{width}: {area:?}");
                assert_eq!(area.y, 0, "{width}: it is on the profile bar");
            }
        }

        #[test]
        fn another_page_has_no_button_to_click() {
            use crate::app::{InputMode, Page};
            let mut app = App::new();
            app.config_document = Some(serde_yaml::from_str(RENTING).unwrap());
            app.tabs.select_page(Page::Cell);
            let mut terminal = Terminal::new(TestBackend::new(140, 40)).unwrap();
            terminal
                .draw(|frame| draw_cell(frame, &mut app, frame.size()))
                .unwrap();
            let area = app.profile_button_area;
            app.tabs.select_page(Page::Overview);

            app.click_at(area.x + 1, area.y);

            assert_eq!(app.input_mode, InputMode::Normal);
        }

        const RENTING: &str = "client:\n  ACCEPT_NEW_DEPOSITS: true\nnetwork:\n  GATEWAY_PORT: 58443\n  DISABLE_EXPOSE_OUTSIDE: true\ncosts:\n  ALLOW_DEBT: false\nidentity:\n  MNEMONIC: \"abandon abandon ability\"\n";

        /// Wide enough for the grid: every organelle is drawn, so the operator can
        /// see the whole cell without hunting through collapsed sections.
        #[test]
        fn the_grid_shows_every_organelle() {
            let screen = screen(140, 40, RENTING);
            for organelle in cell::Organelle::ALL {
                assert!(
                    screen.contains(organelle.title()),
                    "{} is missing from the grid:\n{screen}",
                    organelle.title()
                );
            }
            assert!(screen.contains("THIS NODE"), "the frame names the page");
        }

        /// The nucleus holds a node's whole financial identity, and "wallet" means a
        /// different chain's keys depending on the row. Each chain is headed.
        #[test]
        fn the_nucleus_is_headed_by_general_ergo_and_bitcoin() {
            let screen = screen(140, 48, RENTING);
            let at = |needle: &str| {
                screen
                    .find(needle)
                    .unwrap_or_else(|| panic!("{needle} is missing:\n{screen}"))
            };
            assert!(at("GENERAL") < at("ERGO"), "{screen}");
            assert!(at("ERGO") < at("BITCOIN"), "{screen}");
            // Every row of the nucleus is on screen at this size, the last one included.
            for lever in cell::Organelle::Nucleus.levers() {
                assert!(screen.contains(lever.label), "{} is not drawn:\n{screen}", lever.label);
            }
            assert_eq!(screen.matches("keep hot").count(), 2, "{screen}");
        }

        fn assets_popup(list: &str) -> String {
            let mut app = App::new();
            app.config_document = Some(
                serde_yaml::from_str(&format!(
                    "ledgers:\n  ergo:\n    payments:\n      ASSETS: {list}\n"
                ))
                .unwrap(),
            );
            app.open_assets_modal();
            let mut terminal = Terminal::new(TestBackend::new(110, 30)).unwrap();
            terminal.draw(|frame| super::super::draw_assets_popup(frame, &app)).unwrap();
            let buffer = terminal.backend().buffer().clone();
            (0..buffer.area.height)
                .map(|row| {
                    (0..buffer.area.width)
                        .map(|column| buffer.get(column, row).symbol())
                        .collect::<String>()
                })
                .collect::<Vec<_>>()
                .join("\n")
        }

        #[test]
        fn the_assets_modal_lists_each_token_with_its_rate() {
            let screen = assets_popup(
                "[{TOKEN_ID: \"003bd19d0187117f130b62e1bcab0939929ff5c7709f843c5c4dd158949285d0\", SYMBOL: SigUSD, UNIT_NAME: sigusd, DECIMALS: 2, MU_PER_UNIT: 20000000}]",
            );
            for needle in ["SigUSD", "003bd19d…85d0", "2 dec", "20000000 MU/unit", "unit sigusd", "a add", "d remove"] {
                assert!(screen.contains(needle), "{needle} is missing:\n{screen}");
            }
        }

        fn draw_form(configure: impl FnOnce(&mut App)) -> String {
            let mut app = App::new();
            app.open_add_asset_prompt();
            configure(&mut app);
            let mut terminal = Terminal::new(TestBackend::new(110, 30)).unwrap();
            terminal.draw(|frame| super::super::draw_asset_form_popup(frame, &app)).unwrap();
            let buffer = terminal.backend().buffer().clone();
            (0..buffer.area.height)
                .map(|row| {
                    (0..buffer.area.width)
                        .map(|column| buffer.get(column, row).symbol())
                        .collect::<String>()
                })
                .collect::<Vec<_>>()
                .join("\n")
        }

        #[test]
        fn the_asset_form_has_a_labelled_field_for_each_datum() {
            let screen = draw_form(|app| {
                app.asset_form.values[1] = "SigUSD".to_string();
                app.asset_form.focus = 3;
            });
            for label in ["TOKEN_ID", "SYMBOL", "UNIT_NAME", "DECIMALS", "MU_PER_UNIT"] {
                assert!(screen.contains(label), "{label} is missing:\n{screen}");
            }
            assert!(screen.contains("SigUSD"), "{screen}");
            // The help line is the focused field's, not another's.
            assert!(screen.contains("misprices by 10^n"), "{screen}");
            assert!(!screen.contains("never its name"), "{screen}");
            assert!(screen.contains("▸ DECIMALS"), "{screen}");
        }

        #[test]
        fn a_refused_form_shows_why_beside_the_fields() {
            let screen = draw_form(|app| {
                app.asset_form.error = Some("DECIMALS is a whole number, 0 or more".to_string());
            });
            assert!(screen.contains("!! DECIMALS is a whole number"), "{screen}");
        }

        #[test]
        fn the_assets_modal_says_so_when_there_are_none() {
            let screen = assets_popup("[]");
            assert!(screen.contains("accepts ERG only"), "{screen}");
            assert!(screen.contains("a add"), "{screen}");
        }

        /// An organelle can hold more levers than its share of the band has rows --
        /// WALL is the first that does. A lever drawn nowhere cannot be operated, so
        /// the box scrolls to the selection rather than clipping the tail.
        #[test]
        fn a_lever_past_the_bottom_of_its_box_is_still_drawn() {
            let wall = cell::Organelle::ALL
                .iter()
                .position(|organelle| *organelle == cell::Organelle::Wall)
                .unwrap();
            let last = cell::Organelle::Wall.levers().len() - 1;
            let label = cell::Organelle::Wall.levers()[last].label;

            let mut app = App::new();
            app.config_document = Some(serde_yaml::from_str(RENTING).unwrap());
            let backend = TestBackend::new(120, 30);
            let mut terminal = Terminal::new(backend).unwrap();

            let render = |app: &mut App, terminal: &mut Terminal<TestBackend>| {
                terminal
                    .draw(|frame| draw_cell(frame, app, frame.size()))
                    .unwrap();
                let buffer = terminal.backend().buffer().clone();
                (0..buffer.area.height)
                    .map(|row| {
                        (0..buffer.area.width)
                            .map(|column| buffer.get(column, row).symbol())
                            .collect::<String>()
                    })
                    .collect::<Vec<_>>()
                    .join("\n")
            };

            // Guards the test: the last lever really is off the bottom to begin with,
            // or scrolling to it would prove nothing.
            let unscrolled = render(&mut app, &mut terminal);
            assert!(
                !unscrolled.contains(label),
                "{label} fits without scrolling, so this test proves nothing:\n{unscrolled}"
            );

            app.cell.organelle = wall;
            app.cell.lever = last;
            let scrolled = render(&mut app, &mut terminal);
            assert!(
                scrolled.contains(label),
                "{label} is unreachable in the grid:\n{scrolled}"
            );
        }

        /// A lever is only useful if its current position is visible: "outside work"
        /// with no "open" beside it is a question with no answer.
        #[test]
        fn a_levers_current_position_is_on_screen_beside_it() {
            let screen = screen(140, 40, RENTING);
            assert!(screen.contains("outside work"));
            assert!(screen.contains("open"), "the position is shown:\n{screen}");
            assert!(screen.contains("58443"), "a scalar shows its value:\n{screen}");
        }

        /// The one thing this page must never do. The mnemonic is in the file it
        /// reads, and the nucleus row that reports it says only whether it is set.
        #[test]
        fn a_secret_never_reaches_the_screen() {
            for (width, height) in [(140, 40), (80, 24)] {
                let screen = screen(width, height, RENTING);
                assert!(
                    !screen.contains("abandon"),
                    "the identity mnemonic leaked at {width}x{height}:\n{screen}"
                );
            }
        }

        /// A narrow terminal cannot show six boxes of rows, so it collapses to one
        /// column -- and still names every organelle, so nothing becomes unreachable.
        #[test]
        fn a_narrow_terminal_collapses_to_one_column_without_losing_an_organelle() {
            let screen = screen(80, 24, RENTING);
            for organelle in cell::Organelle::ALL {
                assert!(
                    screen.contains(organelle.title()),
                    "{} is unreachable at 80x24:\n{screen}",
                    organelle.title()
                );
            }
        }

        /// A combination the catalogue cannot name is called out rather than shown
        /// as one of the named positions. Showing the nearest one would have the
        /// page misreport the policy the node is running.
        #[test]
        fn an_unnamed_combination_is_marked_rather_than_rounded() {
            let lever = cell::lever("descendants").unwrap();
            let document: serde_yaml::Value = serde_yaml::from_str(
                "workload_admission:\n  POLICY: full\n  ON_UNSATISFIABLE: reject\n",
            )
            .unwrap();
            let line = lever_line(lever, Some(&document), false, false, 30);
            let text: String = line
                .spans
                .iter()
                .map(|span| span.content.as_ref())
                .collect();
            assert!(text.contains("custom"), "unnamed state reads as: {text}");
            assert!(!text.contains("strict") && !text.contains("lenient"));
        }

        /// Every lever the page can draw has a label short enough to survive the
        /// narrowest box the grid produces, or its value is pushed off the row.
        #[test]
        fn every_lever_label_fits_the_narrowest_box() {
            for lever in cell::levers() {
                assert!(
                    lever.label.chars().count() <= 18,
                    "{} has a label too long for a box",
                    lever.id
                );
            }
        }

        /// Every lever says what it decides and what happens if you change it. The
        /// questions and consequences are the page's whole reason to exist over the
        /// raw keys, so an empty one is a bug rather than a style slip.
        #[test]
        fn every_lever_explains_itself() {
            for lever in cell::levers() {
                assert!(!lever.question.is_empty(), "{} asks nothing", lever.id);
                assert!(
                    lever.consequence.len() > 30,
                    "{} does not say what changing it does",
                    lever.id
                );
                if let LeverKind::Link(..) = lever.kind {
                    continue;
                }
                assert!(!lever.paths().is_empty(), "{} writes nothing", lever.id);
            }
        }
    }

    /// The bars are an editor, so what matters is that every price is actually on
    /// screen -- including a free one, and one three orders of magnitude below its
    /// neighbour, which on a linear scale would round to no bar at all.
    mod pricing {
        use super::super::{accent, draw_price_bars, log_bar_value, PriceChart};
        use crate::app::{Money, PriceEntry};
        use ratatui::{backend::TestBackend, Terminal};

        fn entry(key: &'static str, short: &'static str, mu: u64, recurring: bool) -> PriceEntry {
            PriceEntry {
                id: key.to_string(),
                key,
                short: short.to_string(),
                per: "per unit",
                recurring,
                arch: None,
                inherited: false,
                mu,
            }
        }

        /// A per-architecture override of `key`, as `get_prices` builds one.
        fn arch_entry(
            key: &'static str,
            short: &str,
            arch: &'static str,
            mu: u64,
            inherited: bool,
        ) -> PriceEntry {
            PriceEntry {
                id: format!("{arch}/{key}"),
                key,
                short: short.to_string(),
                per: "per unit",
                recurring: true,
                arch: Some(arch),
                inherited,
                mu,
            }
        }

        fn render(prices: &[PriceEntry], selected: Option<&str>) -> String {
            let mut terminal = Terminal::new(TestBackend::new(60, 14)).unwrap();
            terminal
                .draw(|frame| {
                    draw_price_bars(
                        frame,
                        frame.size(),
                        PriceChart {
                            title: " RECURRING ",
                            recurring: true,
                            color: accent(),
                        },
                        prices,
                        selected,
                        &Money::default(),
                        &mut Vec::new(),
                    );
                })
                .unwrap();
            terminal
                .backend()
                .buffer()
                .content()
                .iter()
                .map(|cell| cell.symbol())
                .collect()
        }

        #[test]
        fn every_price_gets_a_labelled_bar() {
            let prices = vec![
                entry("RAM_MU_PER_GIB_HOUR", "RAM", 1_000_000, true),
                entry("CPU_MU_PER_VCPU_HOUR", "CPU", 4_000_000, true),
                entry("DISK_MU_PER_GIB_HOUR", "DISK", 100_000, true),
            ];
            let text = render(&prices, Some("CPU"));
            for label in ["RAM", "CPU", "DISK"] {
                assert!(text.contains(label), "missing {label} in:\n{text}");
            }
        }

        #[test]
        fn a_free_resource_is_labelled_rather_than_missing() {
            // A bar of height zero is indistinguishable from an absent feature, so a
            // price of zero says so in words.
            let prices = vec![entry("NET_MU_PER_GIB", "NET", 0, true)];
            let text = render(&prices, None);
            assert!(text.contains("NET"));
            assert!(text.contains("free"), "expected 'free' in:\n{text}");
        }

        #[test]
        fn a_price_dwarfed_by_its_neighbour_still_shows_its_amount() {
            // BarChart still prints the amount for any non-zero value regardless of
            // height, so the price does not vanish even in the degenerate case --
            // which is precisely why a price of exactly zero needs the `free` label
            // instead, rather than relying on this.
            let prices = vec![
                entry("BUILD_MU", "BUILD", 10_000_000, true),
                entry("TUNNEL_OPEN_MU", "TUNNEL", 10_000, true),
            ];
            let text = render(&prices, None);
            assert!(text.contains("TUNNEL"), "missing label in:\n{text}");
            assert!(text.contains("0.00001"), "missing amount in:\n{text}");
        }

        #[test]
        fn a_price_dwarfed_by_its_neighbour_still_gets_a_meaningful_bar() {
            // On a linear scale TUNNEL is 1/1000th of BUILD's height -- rounded away
            // to nothing on any terminal. The whole point of the log scale is that it
            // no longer is: it should read as comparable in magnitude, not vanishing.
            let build = log_bar_value(10_000_000);
            let tunnel = log_bar_value(10_000);
            assert!(tunnel > 0, "a non-zero price must not log-scale to a zero bar");
            let ratio = tunnel as f64 / build as f64;
            assert!(
                ratio > 0.5,
                "TUNNEL should render at more than half of BUILD's height, was {ratio}"
            );
        }

        #[test]
        fn log_bar_value_is_monotonic_and_maps_zero_to_zero() {
            assert_eq!(log_bar_value(0), 0, "a free price must still draw no bar");
            assert!(log_bar_value(1) < log_bar_value(1_000));
            assert!(log_bar_value(1_000) < log_bar_value(1_000_000));
        }

        #[test]
        fn the_table_carries_every_exact_figure() {
            // The chart is for proportion; this is the part that must never lose a
            // number, however small, and it shows both the raw MU and the display unit.
            let mut app = crate::app::App::default();
            app.money = Money::default();
            app.prices = crate::app::StatefulList::with_items(vec![
                entry("BUILD_MU", "BUILD", 10_000_000, false),
                entry("TUNNEL_OPEN_MU", "TUNNEL", 10_000, false),
            ]);

            let mut terminal = Terminal::new(TestBackend::new(70, 8)).unwrap();
            terminal
                .draw(|frame| super::super::draw_price_table(frame, &mut app, frame.size()))
                .unwrap();
            let text: String = terminal
                .backend()
                .buffer()
                .content()
                .iter()
                .map(|cell| cell.symbol())
                .collect();

            assert!(text.contains("10000000"), "raw MU missing in:\n{text}");
            assert!(text.contains("0.01 ERG"), "display unit missing in:\n{text}");
            assert!(text.contains("10000"), "the small price is missing in:\n{text}");
            assert!(text.contains("0.00001 ERG"), "its amount is missing in:\n{text}");
        }

        #[test]
        fn the_other_group_is_not_drawn() {
            let prices = vec![
                entry("RAM_MU_PER_GIB_HOUR", "RAM", 1_000_000, true),
                entry("BUILD_MU", "BUILD", 10_000_000, false),
            ];
            let text = render(&prices, None);
            assert!(text.contains("RAM"));
            assert!(!text.contains("BUILD"));
        }

        #[test]
        fn per_arch_overrides_do_not_get_their_own_bar() {
            // A per-arch memory price is a variation on the memory price, not a fourth
            // resource. Charting both would draw "RAM" three times and read as three
            // times the memory revenue. The table is what carries the per-arch figures.
            let prices = vec![
                entry("RAM_MU_PER_GIB_HOUR", "RAM", 1_000_000, true),
                arch_entry("RAM_MU_PER_GIB_HOUR", "RAM·amd64", "linux/amd64", 1_000_000, true),
                arch_entry("RAM_MU_PER_GIB_HOUR", "RAM·arm64", "linux/arm64", 1_400_000, false),
            ];
            let text = render(&prices, None);
            assert!(text.contains("RAM"), "the node-wide bar is missing in:\n{text}");
            assert!(
                !text.contains("amd64") && !text.contains("arm64"),
                "a per-arch override was charted in:\n{text}"
            );
        }

        #[test]
        fn a_price_an_arch_only_inherits_says_so() {
            // "arm64 costs this" and "arm64 has been given its own rate" are different
            // facts, and the second is the one an edit creates. An operator has to be
            // able to tell which they are looking at before they nudge it -- otherwise
            // the page shows a per-arch pricing policy the node does not have.
            let mut app = crate::app::App::default();
            app.money = Money::default();
            app.prices = crate::app::StatefulList::with_items(vec![
                arch_entry("RAM_MU_PER_GIB_HOUR", "RAM·amd64", "linux/amd64", 1_000_000, true),
                arch_entry("RAM_MU_PER_GIB_HOUR", "RAM·arm64", "linux/arm64", 1_400_000, false),
            ]);

            let mut terminal = Terminal::new(TestBackend::new(80, 8)).unwrap();
            terminal
                .draw(|frame| super::super::draw_price_table(frame, &mut app, frame.size()))
                .unwrap();
            let text: String = terminal
                .backend()
                .buffer()
                .content()
                .iter()
                .map(|cell| cell.symbol())
                .collect();

            assert!(text.contains("amd64"), "the arch row is missing in:\n{text}");
            assert!(
                text.contains("inherited"),
                "an inherited price is not marked in:\n{text}"
            );
            // The configured one must NOT be, or the marker means nothing.
            assert_eq!(
                text.matches("inherited").count(),
                1,
                "a configured per-arch price was marked inherited in:\n{text}"
            );
        }

        /// What the operator is actually deciding when they set a memory price.
        ///
        /// The node boots a guest larger than declared and absorbs the difference, so
        /// a memory price earns less per GiB of host RAM than it says, by a different
        /// amount per architecture. These pin that the page says so.
        mod overhead_guidance {
            use crate::app::{App, GuestKernelReserve, Money, PriceEntry, StatefulList};
            use ratatui::{backend::TestBackend, Terminal};

            const GIB: u64 = 1024 * 1024 * 1024;

            fn app_with(arch: &'static str, mu: u64, reserve: GuestKernelReserve) -> App {
                let mut app = App::default();
                app.money = Money::default();
                app.guest_kernel_reserves = vec![(arch, reserve)];
                app.prices = StatefulList::with_items(vec![PriceEntry {
                    id: format!("{arch}/RAM_MU_PER_GIB_HOUR"),
                    key: "RAM_MU_PER_GIB_HOUR",
                    short: "RAM".to_string(),
                    per: "per GiB-hour",
                    recurring: true,
                    arch: Some(arch),
                    inherited: false,
                    mu,
                }]);
                app.prices.state.select(Some(0));
                app.prices.state_id = Some(format!("{arch}/RAM_MU_PER_GIB_HOUR"));
                app
            }

            #[test]
            fn the_reserve_matches_the_nodes_own_model() {
                // The same arithmetic as `limits.guest_kernel_reserve_bytes`: a fixed
                // part plus a share of the guest. If these drift, the page advises the
                // operator about an overhead the node does not actually apply.
                let reserve = GuestKernelReserve {
                    fixed_mib: 40,
                    ratio: 0.05,
                };
                // Rounded UP, like the node's `math.ceil`: a reserve short by a page is
                // still a guest that can be OOM-killed below its declared ceiling, and
                // rounding is the one place that is free to get right.
                assert_eq!(
                    reserve.bytes_for(GIB),
                    40 * 1024 * 1024 + (GIB as f64 * 0.05).ceil() as u64,
                    "the fixed and proportional parts must both apply"
                );
                assert!(
                    reserve.bytes_for(GIB) > 40 * 1024 * 1024 + GIB / 20,
                    "the proportional part must round up, not truncate"
                );
                assert_eq!(reserve.bytes_for(0), 0, "nothing is reserved for nothing");
            }

            #[test]
            fn a_costlier_arch_earns_the_node_less_at_the_same_price() {
                // This is the whole argument for per-arch pricing in one assertion: the
                // same number in config.yaml is not the same amount of money, because
                // the RAM the node has to commit to honour it differs per arch.
                let amd64 = app_with(
                    "linux/amd64",
                    1_000_000,
                    GuestKernelReserve {
                        fixed_mib: 40,
                        ratio: 0.05,
                    },
                );
                let arm64 = app_with(
                    "linux/arm64",
                    1_000_000,
                    GuestKernelReserve {
                        fixed_mib: 32,
                        ratio: 0.05,
                    },
                );
                let (amd_effective, amd_multiplier) = amd64
                    .effective_memory_mu(amd64.prices.selected().unwrap())
                    .unwrap();
                let (arm_effective, _) = arm64
                    .effective_memory_mu(arm64.prices.selected().unwrap())
                    .unwrap();

                assert!(
                    amd_effective < arm_effective,
                    "amd64 reserves more, so the same price must earn less: \
                     amd64={amd_effective} arm64={arm_effective}"
                );
                // And never more than the price itself -- the node cannot earn more
                // than it charges by committing extra RAM.
                assert!(amd_effective < 1_000_000.0);
                assert!(amd_multiplier > 1.0);
            }

            #[test]
            fn the_suggested_price_recovers_the_overhead_exactly() {
                // The guidance has to be actionable, not just descriptive: a price set
                // to the suggestion must earn the target per GiB of host RAM committed.
                let reserve = GuestKernelReserve {
                    fixed_mib: 40,
                    ratio: 0.05,
                };
                let app = app_with("linux/amd64", 1_000_000, reserve);
                let suggested = app.suggested_memory_mu("linux/amd64", 1_000_000).unwrap();
                assert!(
                    suggested > 1_000_000,
                    "covering an overhead cannot cost less than not covering it"
                );

                let mut priced = app_with("linux/amd64", suggested, reserve);
                priced.prices.state.select(Some(0));
                let (effective, _) = priced
                    .effective_memory_mu(priced.prices.selected().unwrap())
                    .unwrap();
                assert!(
                    (effective - 1_000_000.0).abs() <= 1.0,
                    "a price set to the suggestion should earn the target, got {effective}"
                );
            }

            #[test]
            fn an_unpriced_arch_is_not_guessed_at() {
                // No measurement, no advice. Inventing an overhead figure for an
                // architecture nodo has never characterised would have the operator
                // price against a number nobody measured.
                let app = app_with(
                    "linux/amd64",
                    1_000_000,
                    GuestKernelReserve {
                        fixed_mib: 40,
                        ratio: 0.05,
                    },
                );
                assert!(app.reserve_for("linux/riscv64").is_none());
                assert!(app.suggested_memory_mu("linux/riscv64", 1_000_000).is_none());
            }

            #[test]
            fn the_node_wide_price_is_not_given_a_per_arch_figure() {
                // The scalar price applies to every arch, so there is no single
                // overhead to quote against it. Picking one arch's would be a
                // guess presented as a fact.
                let mut app = app_with(
                    "linux/amd64",
                    1_000_000,
                    GuestKernelReserve {
                        fixed_mib: 40,
                        ratio: 0.05,
                    },
                );
                app.prices = StatefulList::with_items(vec![PriceEntry {
                    id: "RAM_MU_PER_GIB_HOUR".to_string(),
                    key: "RAM_MU_PER_GIB_HOUR",
                    short: "RAM".to_string(),
                    per: "per GiB-hour",
                    recurring: true,
                    arch: None,
                    inherited: false,
                    mu: 1_000_000,
                }]);
                assert!(app
                    .effective_memory_mu(app.prices.items.first().unwrap())
                    .is_none());
            }

            #[test]
            fn a_non_memory_price_carries_no_overhead() {
                // Only memory has a per-arch cost to recover: the node hands a guest
                // the vCPUs and the image it asked for whatever arch it is.
                let mut app = app_with(
                    "linux/amd64",
                    1_000_000,
                    GuestKernelReserve {
                        fixed_mib: 40,
                        ratio: 0.05,
                    },
                );
                app.prices = StatefulList::with_items(vec![PriceEntry {
                    id: "linux/amd64/CPU_MU_PER_VCPU_HOUR".to_string(),
                    key: "CPU_MU_PER_VCPU_HOUR",
                    short: "CPU".to_string(),
                    per: "per vCPU-hour",
                    recurring: true,
                    arch: Some("linux/amd64"),
                    inherited: false,
                    mu: 4_000_000,
                }]);
                assert!(app
                    .effective_memory_mu(app.prices.items.first().unwrap())
                    .is_none());
            }

            #[test]
            fn the_money_card_states_what_the_node_keeps() {
                // The operator has to be able to read the consequence off the screen,
                // not derive it. A page that shows only the price teaches nothing about
                // the overhead it has to cover.
                let mut app = app_with(
                    "linux/amd64",
                    1_000_000,
                    GuestKernelReserve {
                        fixed_mib: 40,
                        ratio: 0.05,
                    },
                );
                let mut terminal = Terminal::new(TestBackend::new(46, 16)).unwrap();
                terminal
                    .draw(|frame| super::super::super::draw_money_card(frame, &app, frame.size()))
                    .unwrap();
                let text: String = terminal
                    .backend()
                    .buffer()
                    .content()
                    .iter()
                    .map(|cell| cell.symbol())
                    .collect();

                assert!(
                    text.contains("Guest kernel"),
                    "the overhead is not named in:\n{text}"
                );
                assert!(
                    text.contains("40"),
                    "the arch's own reserve is not shown in:\n{text}"
                );
                assert!(
                    text.contains("Node earns"),
                    "what the price actually earns is not shown in:\n{text}"
                );
                let _ = &mut app;
            }
        }
    }

    /// The instances page has to answer "is this instance using what it was given?".
    /// These tests pin the two halves of that: a live figure appears next to its
    /// allocation, and an instance we cannot see into says so instead of reading idle.
    mod instances {
        use super::super::{cpu_detail, cpu_load_color, good, muted, net_detail, warn};
        use crate::app::{Instance, InstanceUsage};

        fn instance(vcpus: Option<f64>, usage: InstanceUsage) -> Instance {
            Instance {
                id: "8f4e2c".to_string(),
                name: "worker".to_string(),
                ip: "10.0.0.7:4040".to_string(),
                service: "builder".to_string(),
                balance: "1000".to_string(),
                virtualizer: "ch".to_string(),
                memory_limit: 1 << 30,
                disk_limit: 10 << 30,
                vcpus,
                usage,
                location: "local".to_string(),
                father_id: String::new(),
                mu_per_minute: None,
                mu_per_hour: None,
                consumption_samples: None,
                consumption_age_secs: None,
                energy_watts: None,
                energy_share: None,
                revive: crate::app::InstanceRevive::default(),
                age_secs: None,
                client: crate::app::InstanceClient::None,
            }
        }

        /// A crash loop shows on the card (F6 of the review of #595): the instance is
        /// back with the same id after each turn, and only the count grows.
        #[test]
        fn the_state_line_shows_the_suspension_and_the_revives() {
            use super::super::state_detail;
            let mut item = instance(None, InstanceUsage::default());
            assert_eq!(state_detail(&item), "running");
            item.revive = crate::app::InstanceRevive {
                suspended: Some("process_lost".to_string()),
                count: 3,
                last_reason: Some("guest_panic".to_string()),
                last_age_secs: Some(90),
                ..crate::app::InstanceRevive::default()
            };
            let text = state_detail(&item);
            assert!(text.starts_with("suspended (process_lost)"), "{text}");
            assert!(text.contains("revived 3×, last after guest_panic"), "{text}");
        }

        /// Issue #344: an instance that the activity window put down is not "suspended
        /// (hibernated_by_window)": it is hibernated, and it wakes when the window opens.
        #[test]
        fn the_state_line_names_a_hibernation_by_the_window() {
            use super::super::state_detail;
            let mut item = instance(None, InstanceUsage::default());
            item.revive.suspended = Some("hibernated_by_window".to_string());
            let text = state_detail(&item);
            assert!(text.starts_with("hibernated by the activity window"), "{text}");
            assert!(text.contains("wakes when it opens"), "{text}");
        }

        /// Issue #344: the card says what the node told the client about closing time.
        #[test]
        fn the_closing_line_says_the_policy_and_the_time_left() {
            use super::super::closing_detail;
            let mut item = instance(None, InstanceUsage::default());
            // No value on the row: no line.
            assert_eq!(closing_detail(&item, 1_000), None);
            item.revive.on_close = Some("hibernate".to_string());
            item.revive.closes_at = Some(1_000 + 7_800);
            let text = closing_detail(&item, 1_000).unwrap();
            assert!(text.starts_with("hibernate • closes in "), "{text}");
            assert!(text.contains("2h"), "{text}");
            item.revive.closes_at = Some(0);
            assert_eq!(
                closing_detail(&item, 1_000).unwrap(),
                "hibernate • no close scheduled"
            );
            item.revive.closes_at = Some(500);
            assert!(closing_detail(&item, 1_000).unwrap().contains("has passed"));
        }

        /// Issue #344: a window that put the instance down before the announced close is a
        /// broken commitment, with a margin for the difference between clocks.
        #[test]
        fn the_closing_line_flags_a_close_before_the_announced_one() {
            use super::super::closing_detail;
            let mut item = instance(None, InstanceUsage::default());
            item.revive.on_close = Some("hibernate".to_string());
            item.revive.closes_at = Some(10_000);
            item.revive.suspended = Some("hibernated_by_window".to_string());
            item.revive.suspended_epoch = Some(5_000);
            let early = closing_detail(&item, 6_000).unwrap();
            assert!(early.contains("closed before the announced close"), "{early}");
            item.revive.suspended_epoch = Some(9_950);
            let on_time = closing_detail(&item, 10_100).unwrap();
            assert!(!on_time.contains("closed before"), "{on_time}");
        }

        /// A raw percentage is ambiguous on its own: 180% is nearly idle on 4 vCPUs and
        /// impossible on 1. The card carries the allowance so the figure can be judged.
        #[test]
        fn the_cpu_line_states_the_allowance_the_percentage_is_measured_against() {
            let usage = InstanceUsage {
                cpu_percent: Some(182.4),
                ..InstanceUsage::default()
            };
            let detail = cpu_detail(&instance(Some(2.0), usage.clone()));
            assert!(detail.contains("182%"), "{detail}");
            assert!(detail.contains("200%"), "{detail}");
            assert!(detail.contains("2.00 vCPU"), "{detail}");

            // No quota recorded: say so rather than inventing a denominator.
            let unbounded = cpu_detail(&instance(None, usage));
            assert!(unbounded.contains("182%"), "{unbounded}");
            assert!(unbounded.contains("no vCPU quota"), "{unbounded}");
        }

        #[test]
        fn an_unreadable_cpu_reads_as_unknown_in_both_the_text_and_the_colour() {
            let blind = instance(Some(2.0), InstanceUsage::default());
            assert!(cpu_detail(&blind).contains('—'), "{}", cpu_detail(&blind));
            assert_eq!(cpu_load_color(&blind), muted());
        }

        /// The colour is the at-a-glance signal for oversubscription, so it has to turn
        /// on the allowance rather than on a flat percentage.
        #[test]
        fn the_cpu_colour_warns_only_near_the_instances_own_allowance() {
            let at = |percent: f64, vcpus: f64| {
                cpu_load_color(&instance(
                    Some(vcpus),
                    InstanceUsage {
                        cpu_percent: Some(percent),
                        ..InstanceUsage::default()
                    },
                ))
            };
            // 95% of one core is nearly saturated; the same figure on four cores is not.
            assert_eq!(at(95.0, 1.0), warn());
            assert_eq!(at(95.0, 4.0), good());
            assert_eq!(at(390.0, 4.0), warn());
        }

        #[test]
        fn the_net_line_shows_rates_and_the_totals_they_accumulate() {
            let detail = net_detail(&instance(
                Some(1.0),
                InstanceUsage {
                    net_rx_bytes: Some(3 << 30),
                    net_tx_bytes: Some(512 << 20),
                    net_rx_rate: Some(1024.0 * 1024.0),
                    net_tx_rate: Some(2048.0),
                    ..InstanceUsage::default()
                },
            ));
            assert!(detail.contains("1.0 MiB/s"), "{detail}");
            assert!(detail.contains("2.0 KiB/s"), "{detail}");
            assert!(detail.contains("3.0 GiB"), "{detail}");
            assert!(detail.contains("512.0 MiB"), "{detail}");

            let blind = net_detail(&instance(Some(1.0), InstanceUsage::default()));
            assert!(!blind.contains('0'), "a missing tap is not silence: {blind}");
        }
    }

    use super::*;
    use ratatui::{backend::TestBackend, Terminal};

    /// The whole point of the page is the live column, so it has to survive the draw at
    /// the sizes an operator actually uses — including 80 columns, where the row is far
    /// wider than the terminal and ratatui has to truncate it.
    #[test]
    fn the_instances_table_shows_live_usage_beside_the_allocation() {
        let usage = crate::app::InstanceUsage {
            memory_current: Some(412 << 20),
            cpu_percent: Some(143.0),
            net_rx_rate: Some(1024.0 * 1024.0),
            net_tx_rate: Some(2048.0),
            ..crate::app::InstanceUsage::default()
        };
        let mut app = App::new();
        // ERG is the unit these figures are written in; the default is MU (922f796e).
        app.money = crate::app::Money::default();
        app.instances_grouped = false;
        app.instances.refresh(vec![Instance {
            id: "8f4e2c".to_string(),
            name: "worker".to_string(),
            ip: "10.0.0.7:4040".to_string(),
            service: "builder".to_string(),
            balance: "1000".to_string(),
            virtualizer: "ch".to_string(),
            memory_limit: 1 << 30,
            disk_limit: 10 << 30,
            vcpus: Some(2.0),
            usage,
            location: "local".to_string(),
            father_id: String::new(),
            // 1e6 MU/s → 6e7 MU/min, 3.6e9 MU/h; in the default ERG unit (1e9 MU) the
            // Burn/h column reads "3.6 ERG", exercising the rate through format_mu.
            mu_per_minute: Some(60_000_000.0),
            mu_per_hour: Some(3_600_000_000.0),
            consumption_samples: Some(12),
            consumption_age_secs: Some(45.0),
            energy_watts: Some(12.0),
            energy_share: Some(0.3),
            revive: crate::app::InstanceRevive::default(),
            age_secs: Some(7_200.0),
            client: crate::app::InstanceClient::Client("client-9f2".to_string()),
        }]);
        app.instances.state.select(Some(0));
        app.instances.state_id = Some("8f4e2c".to_string());

        let mut terminal = Terminal::new(TestBackend::new(160, 40)).unwrap();
        terminal
            .draw(|frame| draw_instances(frame, &mut app, frame.size()))
            .unwrap();
        let buffer = terminal.backend().buffer();
        let text: String = buffer.content().iter().map(|cell| cell.symbol()).collect();

        assert!(text.contains("CPU%"), "missing the CPU column header");
        assert!(text.contains("143%"), "missing the live CPU reading");
        // Used and allocated in the same cell, so no division is left to the operator.
        assert!(text.contains("412M / 1.0G"), "missing RAM used/allocated");
        assert!(text.contains("1.0M / 2.0K"), "missing the net rates");
        // And the detail card explains what the 143% is a fraction of.
        assert!(text.contains("2.00 vCPU"), "missing the vCPU allowance");
        // The burn rate is a column of its own and a detail line: 3.6e9 MU/h renders
        // as "3.6 ERG" in the default unit, and the card states what it is built from.
        assert!(text.contains("Burn/h"), "missing the burn-rate column header");
        assert!(text.contains("3.6 ERG"), "missing the per-hour burn rate");
        assert!(text.contains("12 samples"), "missing the burn-rate sample count");
        assert!(text.contains("12 W"), "missing attributed watts");
        assert!(text.contains("30% of node"), "missing energy share");
        // Who asked for it, how long it has been up, and how long its balance lasts:
        // 1000 MU at 3.6e9 MU/h is effectively spent, so `Left` reads in seconds.
        assert!(text.contains("Client"), "missing the client column header");
        assert!(text.contains("client-9f2"), "missing the requesting client");
        assert!(text.contains("Up"), "missing the uptime column header");
        assert!(text.contains("2h 00m"), "missing the uptime reading");
        assert!(text.contains("Left"), "missing the remaining-lifetime header");
        assert!(text.contains("Requested by"), "missing the client detail line");
    }

    /// A duration column is only useful if "nothing to say" and "nothing left" are
    /// told apart. `0` is a real reading -- the balance is spent -- and must never be
    /// what unknown looks like.
    #[test]
    fn an_unknown_duration_and_an_expired_one_do_not_render_the_same() {
        use super::format_duration_compact;

        assert_eq!(format_duration_compact(None), "—");
        assert_eq!(format_duration_compact(Some(0.0)), "0s");
        assert_eq!(format_duration_compact(Some(90.0)), "1m");
        assert_eq!(format_duration_compact(Some(7_200.0)), "2h 00m");
        assert_eq!(format_duration_compact(Some(90_000.0)), "1d 1h");
        // Past a month the exact figure is not a decision anybody makes today, and a
        // five-digit hour count is noise in a narrow column.
        assert_eq!(format_duration_compact(Some(86_400.0 * 400.0)), "30d+");
        // A NaN rate (a zero balance over a zero rate upstream) is not a duration.
        assert_eq!(format_duration_compact(Some(f64::NAN)), "—");
        assert_eq!(format_duration_compact(Some(-5.0)), "—");
    }

    /// An instance whose requester this node no longer knows is still holding
    /// resources and still burning a balance, for somebody who is not there to be
    /// billed or asked. It is picked out rather than shown as an ordinary client.
    #[test]
    fn a_requester_this_node_no_longer_knows_is_not_shown_as_a_paying_client() {
        use super::{client_colour, good, warn};
        use crate::app::InstanceClient;

        let gone = InstanceClient::Unknown("gone-forever".to_string());
        let here = InstanceClient::Client("client-abc".to_string());

        assert_eq!(client_colour(&gone), warn());
        assert_eq!(client_colour(&here), good());
        // And the cell says as much without its colour, for a mono theme.
        assert!(gone.short().starts_with('?'), "{}", gone.short());
        assert!(gone.detail().contains("no longer known"), "{}", gone.detail());
    }


    /// The EARNINGS page has to answer "is this machine worth leaving on" without
    /// either half of the answer being mistakable for the other: money is money and a
    /// share of somebody's proof is not, and neither is a number the page may invent
    /// when it has not been read.
    mod earnings_page {
        use super::super::draw_earnings;
        use crate::app::{
            App, LedgerEarnings, NodeOpinion, NodeReputation, Page, ReputationTotals,
        };
        use ratatui::{backend::TestBackend, Terminal};

        const NOW: i64 = 1_800_000_000;
        const DAY: i64 = 86_400;

        /// One opinion, shaped as mainnet's really are: a proof that has assigned a
        /// couple of dozen tokens out of ~1e8, staking one of them here.
        fn opinion(
            proof: &str,
            amount: u128,
            assigned_amount: u128,
            positive: bool,
            age_days: i64,
            burned_nanoerg: f64,
        ) -> NodeOpinion {
            let weight = amount as f64 / assigned_amount as f64;
            NodeOpinion {
                box_id: format!("box-{proof}"),
                proof_id: proof.to_string(),
                owner: "0008cd0392aabbcc".to_string(),
                amount,
                assigned_amount,
                weight,
                positive,
                published_at: Some(NOW - age_days * DAY),
                burned_nanoerg,
                backed_nanoerg: weight * burned_nanoerg,
            }
        }

        fn totals(positive: f64, negative: f64) -> ReputationTotals {
            ReputationTotals {
                positive,
                negative,
                positive_proofs: u32::from(positive > 0.0),
                negative_proofs: u32::from(negative > 0.0),
                // 10 ERG behind the supporter, the min-box floor behind the detractor.
                positive_backing: positive * 10e9,
                negative_backing: negative * 1e6,
            }
        }

        /// A node that has been paid over Ergo and vouched for by one proof, opposed
        /// by another, with its own self-opinion set aside.
        fn earning_node() -> App {
            let mut app = App::new();
            // ERG is the unit these figures are written in; the default is MU (922f796e).
            app.money = crate::app::Money::default();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Earnings)
                .unwrap();
            app.earnings = vec![LedgerEarnings {
                ledger: "ergo".to_string(),
                day: 0,
                week: 2_000_000_000,
                month: 7_500_000_000,
                year: 12_000_000_000,
                total: 12_000_000_000,
                refused: 500_000_000,
            }];
            let reputation = NodeReputation {
                node_id: "ed6df5dfbea1f0932dc7fdd25d0f0543f6086ef110fc888f1acd5c89af4c84b8"
                    .to_string(),
                own_proof_ids: vec!["aa".repeat(32)],
                standing: totals(0.5, 0.125),
                opinions: vec![
                    // A proof with 10 ERG sunk into it, and one sitting at the
                    // min-box floor: the same page has to tell them apart.
                    opinion("f3b61c2e", 1, 2, true, 3, 10e9),
                    opinion("9d0a4471", 1, 8, false, 20, 1e6),
                ],
                own: vec![opinion(&"aa".repeat(32), 1, 1, true, 40, 1e6)],
                read_at: Some(NOW),
                error: String::new(),
            };
            app.opinions.refresh(reputation.opinions.clone());
            app.reputation = reputation;
            app
        }

        fn screen(app: &mut App, width: u16, height: u16) -> String {
            let mut terminal = Terminal::new(TestBackend::new(width, height)).unwrap();
            terminal
                .draw(|frame| draw_earnings(frame, app, frame.size()))
                .unwrap();
            let buffer = terminal.backend().buffer().clone();
            (0..buffer.area.height)
                .map(|row| {
                    (0..buffer.area.width)
                        .map(|column| buffer.get(column, row).symbol())
                        .collect::<String>()
                })
                .collect::<Vec<_>>()
                .join("\n")
        }

        #[test]
        fn money_is_shown_per_network_and_per_window() {
            let screen = screen(&mut earning_node(), 120, 24);
            assert!(screen.contains("Last week"), "missing the window columns");
            assert!(screen.contains("ergo"), "missing the payment network");
            // Raw MU rendered in the display unit, ERG by default: 12e9 MU is 12 ERG.
            assert!(screen.contains("12 ERG"), "missing the all-time figure:\n{screen}");
            assert!(screen.contains("7.5 ERG"), "missing the month figure:\n{screen}");
        }

        #[test]
        fn a_refused_deposit_is_named_rather_than_folded_into_the_total() {
            // Money a client tried to pay and this node could not validate. Adding it
            // to what was earned would report income that never arrived.
            let screen = screen(&mut earning_node(), 120, 24);
            assert!(
                screen.contains("0.5 ERG refused"),
                "the refused deposit is not on the page:\n{screen}"
            );
        }

        #[test]
        fn reputation_keeps_what_is_for_and_against_apart() {
            // A stake against is not a smaller stake for, so the two never collapse
            // into one figure — the net is stated as well, never instead.
            let screen = screen(&mut earning_node(), 120, 24);
            assert!(screen.contains("+50.000%"), "missing the stake in favour:\n{screen}");
            assert!(screen.contains("−12.500%"), "missing the stake against:\n{screen}");
            assert!(screen.contains("net +37.500%"), "missing the net:\n{screen}");
            assert!(screen.contains("1 for, 1 against"), "missing the proof count:\n{screen}");
        }

        #[test]
        fn money_is_windowed_and_reputation_is_not() {
            // The point of drawing them apart: money is a flow, so the windows mean
            // something; the network's opinion is a stock the chain cannot date, so a
            // window over it would read like the money above it and mean nothing of
            // the kind. The page says why rather than leaving a gap.
            let screen = screen(&mut earning_node(), 120, 26);
            let money = screen
                .lines()
                .find(|line| line.trim_start_matches('│').starts_with("ergo"))
                .expect("no money row");
            assert!(money.contains("7.5 ERG"), "{screen}");
            assert!(
                !screen.contains("reputation · for"),
                "reputation is being windowed again:\n{screen}"
            );
            assert!(
                screen.contains("no windows"),
                "the missing windows are unexplained:\n{screen}"
            );
        }

        #[test]
        fn a_window_nothing_came_in_over_reads_zero_rather_than_a_dash() {
            // The catalogue was read and nothing arrived that day, which is a
            // measurement and not a gap.
            let screen = screen(&mut earning_node(), 120, 26);
            let money = screen
                .lines()
                .find(|line| line.trim_start_matches('│').starts_with("ergo"))
                .expect("no money row");
            assert!(money.contains("0 ERG"), "the quiet day is not stated:\n{screen}");
        }

        #[test]
        fn every_opinion_is_listed_as_a_share_rather_than_as_raw_token_counts() {
            // Raw counts cannot be read: what "1 token" is worth depends entirely on
            // how many that proof has assigned, so the share is the only figure that
            // means anything on its own.
            let screen = screen(&mut earning_node(), 120, 30);
            assert!(screen.contains("f3b61c2e"), "missing the supporting proof:\n{screen}");
            assert!(screen.contains("9d0a4471"), "missing the opposing proof:\n{screen}");
            assert!(screen.contains("+50.000%"), "missing the share:\n{screen}");
            assert!(!screen.contains(" of 2"), "raw counts are back:\n{screen}");
            assert!(screen.contains("3d ago"), "missing when it was published:\n{screen}");
        }

        #[test]
        fn what_a_share_cost_its_publisher_is_shown_beside_it() {
            // A share alone cannot be read: minting a proof is free, so 50% of a proof
            // with 10 ERG sunk into it and 12.5% of one sitting at the min-box floor
            // are worlds apart, and the page has to say which is which.
            let screen = screen(&mut earning_node(), 120, 30);
            assert!(screen.contains("Backed by"), "missing the backing column:\n{screen}");
            let row = |needle: &str| {
                screen.lines().find(|line| line.contains(needle)).unwrap().to_string()
            };
            // 50% of a 10 ERG proof: 5 ERG of unrecoverable value stands behind us.
            assert!(row("f3b61c2e").contains("5.000000 ERG"), "{screen}");
            // 12.5% of a proof that cost 0.001 ERG to exist: next to nothing.
            assert!(row("9d0a4471").contains("0.000125 ERG"), "{screen}");
            // And the standing total, in the same unit.
            assert!(
                screen.contains("backed by") && screen.contains("sunk and unrecoverable"),
                "the totals do not state the backing:\n{screen}"
            );
        }

        #[test]
        fn backing_is_shown_in_erg_and_never_through_the_display_unit() {
            // MU is what this node charges in; ERG somebody else burned into their own
            // proof is not a balance of ours to denominate. Reading it in MU would
            // make one node's sacrifice look like another node's price list.
            let mut app = earning_node();
            app.money = crate::app::Money {
                unit_name: "mu".to_string(),
                symbol: "MU".to_string(),
                mu_per_unit: 1.0,
                mu_per_unit_pow10: Some(0),
                decimals: 0,
                mu_per_nanoerg: 1.0,
            };
            let screen = screen(&mut app, 120, 30);
            assert!(screen.contains("5.000000 ERG"), "backing left the ERG scale:\n{screen}");
        }

        #[test]
        fn our_own_proof_is_shown_but_said_to_be_excluded() {
            // Otherwise an operator holding a proof that stakes everything on itself
            // would wonder why the page says nobody has staked anything on them.
            let screen = screen(&mut earning_node(), 120, 30);
            assert!(
                screen.contains("own proof stakes") && screen.contains("left out above"),
                "the node's own stake is unexplained:\n{screen}"
            );
        }

        /// A node with nothing recorded either way. `App::new()` reads the real
        /// catalogue, so both halves are cleared: the machine running the tests may
        /// well have been paid.
        fn fresh_node() -> App {
            let mut app = App::new();
            // ERG is the unit these figures are written in; the default is MU (922f796e).
            app.money = crate::app::Money::default();
            app.tabs.index = Page::ALL
                .iter()
                .position(|page| *page == Page::Earnings)
                .unwrap();
            app.earnings.clear();
            app.reputation = NodeReputation::default();
            app.opinions.refresh(Vec::new());
            app
        }

        #[test]
        fn an_unread_chain_says_so_instead_of_showing_zeros() {
            // A node whose explorer is unreachable has *unknown* reputation, and a
            // page reading "+0.000% from no proof" would be a claim about the network.
            let screen = screen(&mut fresh_node(), 120, 24);
            assert!(screen.contains("Reading the chain"), "no reading notice:\n{screen}");
            assert!(!screen.contains("no proof"), "claimed a verdict it has not read:\n{screen}");
        }

        #[test]
        fn a_failed_read_keeps_the_last_figures_and_says_why() {
            let mut app = earning_node();
            app.reputation.error = "ergo: explorer unreachable".to_string();
            let screen = screen(&mut app, 120, 30);
            assert!(screen.contains("+50.000%"), "the last standing was dropped:\n{screen}");
            assert!(
                screen.contains("chain not read: ergo: explorer unreachable"),
                "the failure is not reported:\n{screen}"
            );
        }

        #[test]
        fn a_node_nobody_has_paid_reads_zero_rather_than_losing_the_row() {
            // Without the placeholder the reputation rows would sit alone under money
            // headings, which reads as though the money figures were the reputation.
            let screen = screen(&mut fresh_node(), 120, 24);
            let row = screen
                .lines()
                .find(|line| line.contains("nothing paid in yet"))
                .unwrap_or_else(|| panic!("no money row at all:\n{screen}"));
            assert_eq!(row.matches("0 ERG").count(), 5, "{screen}");
        }
    }

    #[test]
    fn every_page_renders_at_common_terminal_sizes() {
        for (width, height) in [(80, 24), (140, 40)] {
            let backend = TestBackend::new(width, height);
            let mut terminal = Terminal::new(backend).unwrap();
            let mut app = App::new();
            for index in 0..Page::ALL.len() {
                app.tabs.index = index;
                terminal.draw(|frame| render(&mut app, frame)).unwrap();
            }
        }
    }

    mod wallets_card {
        use super::super::draw_ergo;
        use crate::app::{App, LedgerWallet};
        use ratatui::{backend::TestBackend, Terminal};

        fn wallet(ledger: &str, address: &str, balance: Option<f64>, unit: &str,
                  cold: &str) -> LedgerWallet {
            LedgerWallet {
                ledger: ledger.to_string(),
                address: address.to_string(),
                balance,
                unit: unit.to_string(),
                cold_address: cold.to_string(),
            }
        }

        fn rendered(wallets: Vec<LedgerWallet>) -> String {
            let mut app = App::default();
            app.node_info.wallets = wallets;
            let mut terminal = Terminal::new(TestBackend::new(80, 20)).unwrap();
            terminal
                .draw(|frame| draw_ergo(frame, &app, frame.size()))
                .unwrap();
            terminal
                .backend()
                .buffer()
                .content()
                .iter()
                .map(|cell| cell.symbol())
                .collect::<String>()
        }

        #[test]
        fn one_block_per_payment_system_and_never_a_total() {
            let screen = rendered(vec![
                wallet("ergo", "9walletaddr", Some(1.25), "ERG", "9coldaddr"),
                wallet("bitcoin", "bc1qxyz", Some(0.5), "BTC", ""),
            ]);

            assert!(screen.contains("ERGO"), "{screen}");
            assert!(screen.contains("BITCOIN"), "{screen}");
            // Each figure in its own money. Adding them up would name an amount the
            // operator cannot spend: they are on different chains.
            assert!(screen.contains("1.25 ERG"), "{screen}");
            assert!(screen.contains("0.5 BTC"), "{screen}");
            assert!(!screen.contains("Total"), "{screen}");
        }

        #[test]
        fn a_cold_wallet_is_shown_only_where_there_is_one() {
            let screen = rendered(vec![
                wallet("ergo", "9walletaddr", Some(1.25), "ERG", "9coldaddr"),
                wallet("bitcoin", "bc1qxyz", Some(0.5), "BTC", ""),
            ]);
            assert!(screen.contains("9coldaddr"), "{screen}");
            // Sweeping nowhere is the default; a "not configured" line per contract
            // would be most of the card.
            // The line prefix, not the word: "9coldaddr" contains "cold" too.
            assert_eq!(screen.matches("  cold ").count(), 1, "{screen}");
        }

        #[test]
        fn a_node_nobody_can_pay_says_so_rather_than_drawing_an_empty_card() {
            let screen = rendered(Vec::new());
            assert!(screen.contains("No payment system configured"), "{screen}");
        }

        #[test]
        fn a_balance_that_could_not_be_read_is_not_shown_as_zero() {
            // Zero would read as an empty wallet, which is a different fact from a
            // wallet this node could not reach.
            let screen = rendered(vec![wallet("ergo", "9walletaddr", None, "ERG", "")]);
            assert!(screen.contains("—"), "{screen}");
            assert!(!screen.contains("0 ERG"), "{screen}");
        }
    }

    mod donations_card {
        use super::super::donation_lines;
        use super::rendered;
        use crate::app::{App, DonationWallet, LedgerDonations, NodeDonations};

        fn wallet(address: &str, weight: &str, share: &str, in_other: bool) -> DonationWallet {
            DonationWallet {
                address: address.to_string(),
                weight: weight.to_string(),
                share: share.to_string(),
                in_other_list: in_other,
                paid: Vec::new(),
            }
        }

        /// The same wallet, with something having actually reached it.
        fn paid_wallet(address: &str, share: &str, paid: &[(&str, &str)]) -> DonationWallet {
            DonationWallet {
                paid: paid
                    .iter()
                    .map(|(asset, amount)| (asset.to_string(), amount.to_string()))
                    .collect(),
                ..wallet(address, share, share, true)
            }
        }

        fn donating_node() -> App {
            let mut app = App::default();
            app.donations = NodeDonations {
                ledgers: vec![LedgerDonations {
                    ledger: "ergo".to_string(),
                    percentage: "0.02".to_string(),
                    owed: vec![("ERG".to_string(), "1200000.5".to_string())],
                    paid_mu: 41_000_000,
                    paid_count: 2,
                    pay_wallets: vec![
                        wallet("9gGZaaaaaaaaaaaaaaaa", "0.7", "0.7", true),
                        wallet("9fXXbbbbbbbbbbbbbbbb", "0.3", "0.3", false),
                    ],
                    credit_wallets: vec![wallet("9gGZaaaaaaaaaaaaaaaa", "1", "1", true)],
                }],
                donation_weight: 0.3,
                peers: Default::default(),
                warnings: vec!["ledgers.ergo: you fund 9fXX but do not count it.".to_string()],
                read_at: Some(1_800_000_000),
                error: String::new(),
            };
            app
        }

        #[test]
        fn the_card_says_what_was_paid_and_what_is_still_owed() {
            let text = rendered(donation_lines(&donating_node()));

            assert!(text.contains("donating 0.02"), "{text}");
            assert!(text.contains("in 2 transaction(s)"), "{text}");
            // The accrued debt is shown in the asset's own smallest unit, fraction
            // included, and never converted: it was incurred at the rate of the moment
            // it was incurred.
            assert!(text.contains("1200000.5 ERG"), "{text}");
        }

        #[test]
        fn what_has_reached_each_funded_wallet_is_shown() {
            // A share is a claim; this is the only thing on the card that can check it.
            // A wallet given a small share should be able to show that something
            // arrived -- and before the payout kept a per-wallet ledger, nothing had.
            let mut app = donating_node();
            app.donations.ledgers[0].pay_wallets = vec![
                paid_wallet("9big", "0.999", &[("ERG", "3959899899")]),
                paid_wallet("9small", "0.001", &[("ERG", "3267327")]),
            ];
            let text = rendered(donation_lines(&app));

            assert!(text.contains("paid 3959899899 ERG"));
            assert!(text.contains("paid 3267327 ERG"));
        }

        #[test]
        fn a_wallet_that_has_never_been_paid_shows_no_figure_at_all() {
            // Rather than "0", which reads as a payout that went wrong rather than as
            // one that has not happened yet. Counted wallets show nothing either: this
            // node pays them nothing. Asserted on the wallet renderer rather than on
            // the whole card, whose own header carries a "paid <total>" of its own.
            let unpaid = rendered(super::super::donation_wallet_lines(
                "funding",
                &[wallet("9nobody", "1", "1", true)],
                "nobody",
            ));
            assert!(!unpaid.contains("paid"));

            let paid = rendered(super::super::donation_wallet_lines(
                "funding",
                &[paid_wallet("9somebody", "1", &[("ERG", "1000000")])],
                "nobody",
            ));
            assert!(paid.contains("paid 1000000 ERG"));
        }

        #[test]
        fn each_asset_is_shown_separately() {
            // A credit in nanoERG says nothing about what a wallet has had in a token,
            // and the two cannot be added up.
            let mut app = donating_node();
            app.donations.ledgers[0].pay_wallets = vec![paid_wallet(
                "9both",
                "1",
                &[("ERG", "1000000"), ("abababab", "4200")],
            )];
            let text = rendered(donation_lines(&app));

            assert!(text.contains("1000000 ERG"));
            assert!(text.contains("4200 abababab"));
        }

        #[test]
        fn an_address_in_one_list_and_not_the_other_is_named() {
            let text = rendered(donation_lines(&donating_node()));

            assert!(text.contains("(not in the other list)"), "{text}");
            assert!(text.contains("you fund 9fXX but do not count it."), "{text}");
        }

        #[test]
        fn a_report_that_has_not_come_back_does_not_read_as_donating_nothing() {
            let app = App::default();
            let text = rendered(donation_lines(&app));

            assert!(text.contains("Reading the donation state"), "{text}");
            assert!(!text.contains("No payment network"), "{text}");
        }

        #[test]
        fn a_node_that_donates_to_nobody_says_so_rather_than_drawing_an_empty_card() {
            let mut app = App::default();
            app.donations = NodeDonations {
                read_at: Some(1),
                ..Default::default()
            };
            let text = rendered(donation_lines(&app));

            assert!(text.contains("No payment network is configured to donate."), "{text}");
        }
    }

    fn rendered(lines: Vec<Line<'static>>) -> String {
        lines
            .iter()
            .map(|line| {
                line.spans
                    .iter()
                    .map(|span| span.content.as_ref())
                    .collect::<String>()
            })
            .collect::<Vec<_>>()
            .join("\n")
    }

    /// A service's blocks are shared, so what it stores and what it weighs are two
    /// different numbers -- and for a service whose bulk is one large layer they
    /// differ by orders of magnitude. The page showed only the first.
    #[test]
    fn the_services_table_shows_the_weight_of_the_blocks_as_well_as_what_is_stored() {
        let backend = TestBackend::new(140, 40);
        let mut terminal = Terminal::new(backend).unwrap();
        let mut app = App::new();
        app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Services).unwrap();
        app.services.refresh(vec![Service {
            id: "service-1".to_string(),
            tag: "demo".to_string(),
            size_bytes: 64,
            total_size_bytes: Some(8 * 1024 * 1024),
        }]);
        app.services.state.select(Some(0));
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let screen = terminal
            .backend()
            .buffer()
            .content()
            .iter()
            .map(|cell| cell.symbol())
            .collect::<String>();

        assert!(screen.contains("With blocks"), "{screen}");
        assert!(screen.contains("8.0 MiB"), "missing the real weight: {screen}");
        // And what it stores, which is the figure the page used to show alone.
        assert!(screen.contains("64 B"), "{screen}");
        // Both figures, and the card says why they differ.
        assert!(screen.contains("shared"), "{screen}");
    }

    /// A total short by a block it could not find is the same number as one from a
    /// service that has none, and it reads as a measurement rather than a failure
    /// to measure.
    #[test]
    fn a_service_whose_total_cannot_be_computed_says_so_rather_than_showing_a_short_one() {
        use super::{format_total_size, size_detail};

        let unknown = Service {
            id: "service-1".to_string(),
            tag: "demo".to_string(),
            size_bytes: 64,
            total_size_bytes: None,
        };

        assert_eq!(format_total_size(&unknown), "—");
        assert!(size_detail(&unknown).contains("unknown"), "{}", size_detail(&unknown));
        assert!(
            size_detail(&unknown).contains("missing"),
            "the reason is not given: {}",
            size_detail(&unknown)
        );
    }

    #[test]
    fn service_detail_shows_its_reputation_and_what_moved_it() {
        let service = Service {
            id: "service-1".to_string(),
            tag: "demo".to_string(),
            size_bytes: 1024,
            total_size_bytes: Some(4096),
        };
        let detail = ServiceDetail {
            service_id: service.id.clone(),
            score: Some(-90),
            events: vec![ReputationEvent {
                created_at: "2026-01-02 10:00:00".to_string(),
                amount: -100,
                reason: "instance_lost".to_string(),
                score_after: Some(-90),
            }],
        };

        let text = rendered(service_detail_lines(Some(&service), Some(&detail), None));

        assert!(text.contains("Reputation"), "{text}");
        assert!(text.contains("-90"), "{text}");
        assert!(text.contains("instance lost"), "{text}");
    }

    #[test]
    fn a_service_never_scored_says_so_rather_than_reading_as_zero() {
        let service = Service {
            id: "service-1".to_string(),
            tag: "demo".to_string(),
            size_bytes: 1024,
            total_size_bytes: Some(4096),
        };
        let detail = ServiceDetail {
            service_id: service.id.clone(),
            score: None,
            events: Vec::new(),
        };

        let text = rendered(service_detail_lines(Some(&service), Some(&detail), None));

        assert!(text.contains("not scored yet"), "{text}");
    }

    #[test]
    fn grouped_instance_tree_renders() {
        let backend = TestBackend::new(140, 40);
        let mut terminal = Terminal::new(backend).unwrap();
        let mut app = App::new();
        app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Instances).unwrap();
        app.instances_grouped = true;
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let screen = terminal
            .backend()
            .buffer()
            .content()
            .iter()
            .map(|cell| cell.symbol())
            .collect::<String>();
        assert!(screen.contains("DEPENDENCY TREE"));
    }

    #[test]
    fn confirm_popup_shows_prompt_and_choices() {
        let backend = TestBackend::new(100, 30);
        let mut terminal = Terminal::new(backend).unwrap();
        let mut app = App::new();
        app.input_mode = InputMode::Confirm;
        app.input_title = "Delete service demo? (y/N)".to_string();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let screen = terminal
            .backend()
            .buffer()
            .content()
            .iter()
            .map(|cell| cell.symbol())
            .collect::<String>();
        assert!(screen.contains("Delete service demo?"));
        assert!(screen.contains("y confirms"));
    }

    #[test]
    fn details_popup_renders_inspect_output() {
        use crate::app::DetailsView;
        let backend = TestBackend::new(120, 30);
        let mut terminal = Terminal::new(backend).unwrap();
        let mut app = App::new();
        app.input_mode = InputMode::Details;
        app.details = Some(DetailsView {
            title: "Service abcdef".to_string(),
            lines: vec!["tag: demo".to_string(), "size: 42 bytes".to_string()],
            scroll: 0,
        });
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let screen = terminal
            .backend()
            .buffer()
            .content()
            .iter()
            .map(|cell| cell.symbol())
            .collect::<String>();
        assert!(screen.contains("Service abcdef"));
        assert!(screen.contains("tag: demo"));
    }

    #[test]
    fn sectioned_details_show_a_tab_bar_and_switch_sections() {
        use crate::app::{parse_inspect_sections, DetailsView};
        let report = r#"{"sections":[
            {"key":"summary","title":"Assumptions","lines":["[RISK] Network: open"]},
            {"key":"env","title":"Environment","lines":["API_KEY"]}]}"#;
        let mut app = App::new();
        app.details_tabs = parse_inspect_sections(report);
        assert_eq!(app.details_tabs.len(), 2);
        app.details = Some(DetailsView {
            title: "Service abc".to_string(),
            lines: app.details_tabs[0].1.clone(),
            scroll: 0,
        });
        app.input_mode = InputMode::Details;
        let draw = |app: &mut App| {
            let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
            terminal.draw(|frame| render(app, frame)).unwrap();
            terminal.backend().buffer().content().iter().map(|c| c.symbol()).collect::<String>()
        };
        let first = draw(&mut app);
        assert!(first.contains("1 Assumptions") && first.contains("2 Environment"));
        assert!(first.contains("[RISK] Network: open") && !first.contains("API_KEY"));
        app.switch_details_tab(1);
        let second = draw(&mut app);
        assert!(second.contains("API_KEY") && !second.contains("[RISK]"));
        app.switch_details_tab(1);
        assert_eq!(app.details_tab, 0, "the sections wrap round");
    }

    #[test]
    fn inspect_text_that_is_not_a_report_has_no_sections() {
        assert!(crate::app::parse_inspect_sections("plain text\nlines").is_empty());
    }

    #[test]
    fn secret_editor_never_renders_plaintext() {
        let backend = TestBackend::new(100, 30);
        let mut terminal = Terminal::new(backend).unwrap();
        let mut app = App::new();
        app.input_mode = InputMode::EditConfig;
        app.edit_config_secret = true;
        app.input_title = "Edit wallet mnemonic".to_string();
        app.input = "these words must stay hidden".to_string();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let screen = terminal
            .backend()
            .buffer()
            .content()
            .iter()
            .map(|cell| cell.symbol())
            .collect::<String>();
        assert!(!screen.contains("these words"));
        assert!(screen.contains("••••"));
    }

    /// Who this node is, on the screen an operator leaves open.
    ///
    /// Every opinion the reputation system publishes about this node is keyed by
    /// this string, and it was readable only by running `nodo info` -- so being
    /// vouched for meant leaving the console to find the thing to paste.
    #[test]
    fn the_node_card_shows_the_node_id() {
        let backend = TestBackend::new(140, 40);
        let mut terminal = Terminal::new(backend).unwrap();
        let mut app = App::new();
        app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Overview).unwrap();
        app.node_info.node_id =
            "3f2a91c0deadbeef3f2a91c0deadbeef3f2a91c0deadbeef3f2a91c0deadbeef".to_string();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let screen = terminal
            .backend()
            .buffer()
            .content()
            .iter()
            .map(|cell| cell.symbol())
            .collect::<String>();

        assert!(screen.contains("Node id"), "{screen}");
        // Head and tail, which is what makes one id comparable against another at a
        // glance. The whole string is `nodo info`'s job; 64 hex characters across a
        // quarter-width card would push out the lines beside it.
        assert!(screen.contains("3f2a91c0"), "{screen}");
        assert!(screen.contains("deadbeef"), "{screen}");
    }

    /// A node that has been given no identity mnemonic yet. An ordinary state, and
    /// one that must read as such rather than as a blank field or a bug.
    #[test]
    fn a_node_with_no_identity_says_so_rather_than_showing_an_empty_field() {
        let backend = TestBackend::new(140, 40);
        let mut terminal = Terminal::new(backend).unwrap();
        let mut app = App::new();
        app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Overview).unwrap();
        app.node_info.node_id = String::new();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let screen = terminal
            .backend()
            .buffer()
            .content()
            .iter()
            .map(|cell| cell.symbol())
            .collect::<String>();

        assert!(screen.contains("no identity yet"), "{screen}");
    }

    /// The picker that replaced "Edit them one at a time on the CONFIG page".
    ///
    /// The old panel named the keys a lever stood for and then sent the operator
    /// somewhere else to change them. This one is the same list, actionable, with
    /// the value beside each key -- "which of these do I want" is not answerable
    /// from the key names alone.
    #[test]
    fn the_lever_key_picker_shows_each_key_with_what_it_says_now() {
        let backend = TestBackend::new(140, 40);
        let mut terminal = Terminal::new(backend).unwrap();
        let mut app = App::new();
        app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Cell).unwrap();
        app.config_document = Some(
            serde_yaml::from_str("pricing:\n  RAM_MU_PER_GIB_HOUR: 1000000\n").unwrap(),
        );
        app.input_mode = crate::app::InputMode::PickLeverKey;
        app.input_title = "Edit prices".to_string();
        app.lever_keys = vec!["pricing.RAM_MU_PER_GIB_HOUR"];
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let screen = terminal
            .backend()
            .buffer()
            .content()
            .iter()
            .map(|cell| cell.symbol())
            .collect::<String>();

        assert!(screen.contains("EDIT PRICES"), "{screen}");
        assert!(screen.contains("pricing.RAM_MU_PER_GIB_HOUR"), "{screen}");
        assert!(screen.contains("1000000"), "the value is not shown: {screen}");
        // Every editor on this interface ends with the same sentence, because the
        // consequence is the same: the node reads config.yaml once, at start.
        assert!(screen.contains("restarts the node"), "{screen}");
        // And never the line that used to send the operator away.
        assert!(!screen.contains("one at a time on the CONFIG page"), "{screen}");
    }

    #[test]
    fn ergo_wallet_card_shows_reputation_proof() {
        let backend = TestBackend::new(140, 40);
        let mut terminal = Terminal::new(backend).unwrap();
        let mut app = App::new();
        app.node_info.reputation_proof = "rep-proof-xyz".to_string();
        app.node_info.wallets = vec![crate::app::LedgerWallet {
            ledger: "ergo".to_string(),
            address: "9walletaddr".to_string(),
            balance: Some(1.25),
            unit: "ERG".to_string(),
            cold_address: String::new(),
        }];
        app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Overview).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let screen = terminal
            .backend()
            .buffer()
            .content()
            .iter()
            .map(|cell| cell.symbol())
            .collect::<String>();
        // Proof lives in the wallets card, not the NETWORK summary card.
        assert!(screen.contains("WALLETS"));
        assert!(screen.contains("rep-proof-xyz"));
        assert_eq!(screen.matches("rep-proof-xyz").count(), 1);
    }

    /// Who started an instance whose parent this node does not run itself. The tree
    /// nests instance-under-instance already; a client parent had nowhere to show, so
    /// an instance a client started read as one with no parent at all (issue #277).
    mod external_parents {
        use crate::app::{App, Instance, InstanceUsage};
        use crate::clients::Client;
        use ratatui::{backend::TestBackend, Terminal};

        fn instance(id: &str, father: &str) -> Instance {
            Instance {
                id: id.to_string(),
                name: format!("inst-{id}"),
                ip: "10.0.0.7:4040".to_string(),
                service: "builder".to_string(),
                balance: "1000".to_string(),
                virtualizer: "ch".to_string(),
                memory_limit: 1 << 30,
                disk_limit: 10 << 30,
                vcpus: Some(1.0),
                usage: InstanceUsage::default(),
                location: "local".to_string(),
                father_id: father.to_string(),
                mu_per_minute: None,
                mu_per_hour: None,
                consumption_samples: None,
                consumption_age_secs: None,
                energy_watts: None,
                energy_share: None,
                revive: crate::app::InstanceRevive::default(),
                age_secs: None,
                client: crate::app::InstanceClient::None,
            }
        }

        fn tree_text(instances: Vec<Instance>, clients: Vec<&str>) -> String {
            let mut app = App::new();
            app.instances_grouped = true;
            app.instances.refresh(instances);
            app.clients.refresh(
                clients
                    .into_iter()
                    .map(|id| Client {
                        id: id.to_string(),
                        balance: "0".to_string(),
                        last_usage: String::new(),
                        unlimited: false,
                    })
                    .collect(),
            );
            let mut terminal = Terminal::new(TestBackend::new(120, 12)).unwrap();
            terminal
                .draw(|frame| super::super::draw_instances_tree(frame, &app, frame.size()))
                .unwrap();
            terminal
                .backend()
                .buffer()
                .content()
                .iter()
                .map(|cell| cell.symbol())
                .collect()
        }

        #[test]
        fn a_root_started_by_a_client_names_the_client() {
            let text = tree_text(vec![instance("aaa", "client-42")], vec!["client-42"]);
            assert!(text.contains("client client-42"), "{text}");
        }

        #[test]
        fn a_father_this_node_cannot_resolve_is_flagged_rather_than_hidden() {
            let text = tree_text(vec![instance("aaa", "ghost-7")], vec!["client-42"]);
            assert!(text.contains("ghost-7"), "{text}");
            assert!(text.contains("unknown"), "{text}");
        }

        /// The nesting already says who the parent is, so repeating it on the child
        /// would both duplicate it and mislabel a perfectly ordinary parent "unknown".
        #[test]
        fn a_child_nested_under_its_parent_carries_no_parent_label() {
            let text = tree_text(
                vec![instance("aaa", ""), instance("bbb", "aaa")],
                vec!["client-42"],
            );
            assert!(text.contains("inst-bbb"), "{text}");
            assert!(!text.contains("unknown"), "{text}");
        }
    }

    /// The mouse hit tests read off a *real* frame: the row arithmetic in `app.rs`
    /// retraces widget internals (border, header, the header's bottom margin, the tab
    /// padding and dividers), and nothing but a render can confirm it still matches.
    mod mouse_clicks {
        use super::*;
        use crate::peers::Peer;

        fn app_with_peers() -> App {
            let mut app = App::new();
            app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Peers).unwrap();
            app.peers.refresh(
                ["peer-aaa", "peer-bbb", "peer-ccc"]
                    .into_iter()
                    .map(|id| Peer {
                        id: id.to_string(),
                        uris: "10.0.0.4:8080".to_string(),
                        balance: "1000".to_string(),
                        remote_client_id: String::new(),
                        local_client_id: String::new(),
                        proof_ids: Vec::new(),
                        reputation_score: "0".to_string(),
                        contracts: Vec::new(),
                        resources: Default::default(),
                        learned_via_gossip: false,
                    })
                    .collect(),
            );
            app
        }

        /// Renders a frame and returns the screen as one string per terminal row.
        fn draw(app: &mut App) -> Vec<String> {
            let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
            terminal.draw(|frame| render(app, frame)).unwrap();
            let buffer = terminal.backend().buffer().clone();
            (0..buffer.area.height)
                .map(|y| {
                    (0..buffer.area.width)
                        .map(|x| buffer.get(x, y).symbol())
                        .collect()
                })
                .collect()
        }

        #[test]
        fn a_click_lands_on_the_row_under_the_pointer() {
            let mut app = app_with_peers();
            let screen = draw(&mut app);
            // Whatever row the third peer actually printed on -- not where the
            // arithmetic thinks it should be.
            let y = screen
                .iter()
                .position(|row| row.contains("peer-ccc"))
                .expect("the peers table should have rendered every peer") as u16;

            app.click_at(4, y);
            assert_eq!(
                app.peers.selected().map(|peer| peer.id.as_str()),
                Some("peer-ccc"),
                "clicked row {y} of:\n{}",
                screen.join("\n")
            );
        }

        /// The PRICING page, where the old full-width hit test was visibly wrong.
        ///
        /// The table occupies the right-hand 38% of the page and two bar charts fill
        /// the rest, so a click anywhere on the bars used to select whatever price
        /// row happened to share that terminal line -- the highlight jumped somewhere
        /// the operator was not pointing, and `e` edited *that*.
        mod pricing {
            use super::*;

            fn on_pricing() -> App {
                let mut app = App::new();
                app.tabs.index = Page::ALL
                    .iter()
                    .position(|page| *page == Page::Pricing)
                    .unwrap();
                app
            }

            fn draw_wide(app: &mut App) {
                let mut terminal = Terminal::new(TestBackend::new(160, 40)).unwrap();
                terminal.draw(|frame| render(app, frame)).unwrap();
            }

            #[test]
            fn the_bars_are_clickable() {
                let mut app = on_pricing();
                draw_wide(&mut app);
                assert!(
                    !app.price_bar_areas.is_empty(),
                    "the page must record where it drew its bars"
                );

                // The second bar, so a hit on the first cannot pass by accident.
                let (id, area) = app.price_bar_areas[1].clone();
                app.click_at(area.x, area.y + area.height / 2);

                assert_eq!(
                    app.prices.state_id.as_deref(),
                    Some(id.as_str()),
                    "a click on a bar must select the price it stands for"
                );
            }

            /// The whole column, not just the drawn part. A cheap price draws a stub
            /// two rows tall, and requiring the pointer to land on those two rows
            /// would make the prices most worth looking at the hardest to select.
            #[test]
            fn a_bar_is_clickable_over_its_whole_column() {
                let mut app = on_pricing();
                draw_wide(&mut app);
                let (id, area) = app.price_bar_areas[0].clone();

                for y in [area.y, area.y + area.height - 1] {
                    app.prices.state_id = None;
                    app.click_at(area.x, y);
                    assert_eq!(app.prices.state_id.as_deref(), Some(id.as_str()), "row {y}");
                }
            }

            /// The bug itself: the charts' own area must not be treated as the
            /// table's.
            #[test]
            fn a_click_on_the_charts_does_not_reach_the_table_beside_them() {
                let mut app = on_pricing();
                draw_wide(&mut app);
                let table = app.list_area;
                let bars: Vec<Rect> = app
                    .price_bar_areas
                    .iter()
                    .map(|(_, area)| *area)
                    .collect();
                assert!(
                    bars.iter().all(|bar| bar.right() <= table.x),
                    "this test only means something while the charts are left of the table"
                );

                // A column inside the charts' pane but on none of the bars: the gap
                // between two of them. It selects nothing rather than reaching across
                // the page into the table.
                let gap_x = bars[0].right();
                let y = table.y + 4;
                app.prices.state_id = None;
                app.prices.state.select(None);
                app.click_at(gap_x, y);

                assert!(
                    app.prices.state_id.is_none(),
                    "a click in the charts pane selected a table row at x={gap_x}"
                );
            }
        }

        #[test]
        fn a_click_on_the_header_or_the_border_selects_nothing() {
            let mut app = app_with_peers();
            let screen = draw(&mut app);
            let header = screen
                .iter()
                .position(|row| row.contains("Peer ID"))
                .expect("header") as u16;
            app.click_at(4, header);
            assert!(app.peers.selected().is_none(), "header click selected a row");
        }

        #[test]
        fn a_click_on_a_tab_opens_that_page() {
            let mut app = app_with_peers();
            let screen = draw(&mut app);
            // The tab bar is the first rows of the frame; find CLIENTS in it.
            let (y, x) = screen
                .iter()
                .enumerate()
                .find_map(|(y, row)| {
                    // Byte offset -> terminal column: the dividers between tabs are
                    // multi-byte boxdrawing characters, so the two are not the same.
                    row.find("CLIENTS")
                        .map(|byte| (y as u16, row[..byte].chars().count() as u16))
                })
                .expect("the tab bar should list every page");

            app.click_at(x, y);
            assert_eq!(app.page(), Page::Clients);
        }

        /// Every page is reachable with the mouse across the two rows (issue #395).
        ///
        /// Read off a real render rather than from the arithmetic: one wrong offset
        /// means a click landing on the neighbouring tab.
        ///
        /// Each page takes two clicks now — its group, then the page. That is the
        /// trade the grouping makes, stated rather than implied.
        #[test]
        fn every_page_is_reachable_through_its_group() {
            for page in Page::ALL {
                let mut app = App::new();

                // Row 1: open the group.
                let screen = draw(&mut app);
                let (gx, gy) = screen
                    .iter()
                    .enumerate()
                    .take(3)
                    .find_map(|(y, row)| {
                        row.find(page.group().title())
                            .map(|byte| (row[..byte].chars().count() as u16, y as u16))
                    })
                    .unwrap_or_else(|| {
                        panic!(
                            "{} is not on the group row:\n{}",
                            page.group().title(),
                            screen.join("\n")
                        )
                    });
                app.click_at(gx, gy);
                assert_eq!(app.tabs.group(), page.group());

                // Row 2: pick the page. A group of one draws no second row, and
                // opening it has already landed on its only page.
                if page.group().pages().len() == 1 {
                    assert_eq!(app.page(), page);
                    continue;
                }
                let screen = draw(&mut app);
                let (px, py) = screen
                    .iter()
                    .enumerate()
                    .take(5)
                    .find_map(|(y, row)| {
                        row.find(page.title())
                            .map(|byte| (row[..byte].chars().count() as u16, y as u16))
                    })
                    .unwrap_or_else(|| {
                        panic!("{} is not on the page row:\n{}", page.title(), screen.join("\n"))
                    });

                // Both ends of the title, so a hit test off by one in either
                // direction fails rather than being saved by clicking the middle.
                for column in [px, px + page.title().chars().count() as u16 - 1] {
                    app.click_at(column, py);
                    assert_eq!(
                        app.page(),
                        page,
                        "clicking column {column} of {} opened {:?}",
                        page.title(),
                        app.page()
                    );
                }
            }
        }

        /// The top row shows the five GROUPS and not the twelve pages: an operator
        /// orienting themselves reads five labels, not twelve titles of which the
        /// last was cut off at 80 columns.
        #[test]
        fn the_top_row_shows_groups_rather_than_every_page() {
            let mut app = App::new();
            let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
            terminal.draw(|frame| render(&mut app, frame)).unwrap();
            let buffer = terminal.backend().buffer();
            let bar: String = (0..buffer.area.width)
                .map(|x| buffer.get(x, 1).symbol())
                .collect();

            for group in PageGroup::ALL {
                assert!(bar.contains(group.title()), "{} not in: {bar}", group.title());
            }
            // And the pages that are NOT the open group's are not up here. PRICING
            // belongs to SETTINGS, which is closed on a fresh start.
            assert!(!bar.contains("PRICING"), "{bar}");
            assert!(!bar.contains("INSTANCES"), "{bar}");
        }

        /// ...and the second row shows that group's pages, and only that group's.
        #[test]
        fn the_second_row_shows_only_the_open_groups_pages() {
            let mut app = App::new();
            app.tabs.select_group(PageGroup::Settings);
            let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
            terminal.draw(|frame| render(&mut app, frame)).unwrap();
            let buffer = terminal.backend().buffer();
            let row: String = (0..buffer.area.width)
                .map(|x| buffer.get(x, 3).symbol())
                .collect();

            for page in PageGroup::Settings.pages() {
                assert!(row.contains(page.title()), "{} not in: {row}", page.title());
            }
            // A page from another group has no business on this row: the whole
            // problem being solved is that everything was visible at once.
            assert!(!row.contains("INSTANCES"), "{row}");
            assert!(!row.contains("CLIENTS"), "{row}");
        }

        /// A group with one page draws no second row: a single already-selected
        /// title says nothing and costs the page below it a line.
        #[test]
        fn a_single_page_group_spends_no_row_on_itself() {
            let mut app = App::new();
            app.tabs.select_group(PageGroup::Status);
            let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
            terminal.draw(|frame| render(&mut app, frame)).unwrap();
            let buffer = terminal.backend().buffer();
            let row: String = (0..buffer.area.width)
                .map(|x| buffer.get(x, 3).symbol())
                .collect();

            // Row 3 is the first row of the page itself, not a tab row.
            assert!(!row.trim().is_empty(), "the page should start here: {row}");
            assert_eq!(app.page_tabs_area, ratatui::layout::Rect::ZERO);
        }

        /// The ENERGY page answers the mouse: its rows are three separate bordered
        /// sections rather than one table, so `click_energy` reads the areas the draw
        /// path recorded. A click has to land on the key it looks like it landed on.
        #[test]
        fn clicking_an_energy_row_selects_that_key() {
            let mut app = App::new();
            app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Energy).unwrap();
            let screen = draw(&mut app);
            let (x, y) = find(&screen, "NVML_ENABLED");

            app.click_at(x, y);

            assert_eq!(
                app.selected_energy().map(|entry| entry.path),
                Some("energy.NVML_ENABLED"),
                "clicked ({x},{y}) of:\n{}",
                screen.join("\n")
            );
        }

        /// A schedule with two windows, on the SCHEDULE page, ready to be clicked on.
        /// Every one of the SCHEDULE page's elements has to answer the mouse, not only
        /// the ones a table's `list_area` already covered — `click_at` had no arm for
        /// this page at all before, so a click here used to do nothing.
        fn app_on_schedule_with_two_windows() -> App {
            let mut app = App::new();
            app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Schedule).unwrap();
            app.config_document = serde_yaml::from_str(
                "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '22:00'\n      END: '06:00'\n    - START: '12:00'\n      END: '13:00'\n  ON_CLOSE: refuse\n",
            )
            .ok();
            app
        }

        fn find(screen: &[String], text: &str) -> (u16, u16) {
            screen
                .iter()
                .enumerate()
                .find_map(|(y, row)| row.find(text).map(|byte| (row[..byte].chars().count() as u16, y as u16)))
                .unwrap_or_else(|| panic!("{text:?} not found on screen:\n{}", screen.join("\n")))
        }

        #[test]
        fn clicking_an_edge_selects_its_window_and_edge() {
            let mut app = app_on_schedule_with_two_windows();
            let screen = draw(&mut app);
            let (x, y) = find(&screen, "closes 13:00");

            app.click_at(x + 1, y);
            assert_eq!(app.schedule_selected, 1, "the second window's row was clicked");
            assert_eq!(app.schedule_edge, crate::schedule::Edge::End);
        }

        #[test]
        fn clicking_remove_deletes_that_window() {
            let mut app = app_on_schedule_with_two_windows();
            let screen = draw(&mut app);
            // `[x]` sits on the same row as the window it removes, past its end edge.
            let (_, y) = find(&screen, "closes 13:00");
            let row = &screen[y as usize];
            let remove_x = row.find("[x]").map(|byte| row[..byte].chars().count() as u16).unwrap();

            app.click_at(remove_x, y);
            assert_eq!(app.schedule().windows.len(), 1);
            assert_eq!(
                app.schedule().windows[0].start,
                crate::schedule::parse_clock("22:00").unwrap()
            );
        }

        #[test]
        fn clicking_add_window_appends_one() {
            let mut app = app_on_schedule_with_two_windows();
            let screen = draw(&mut app);
            let (x, y) = find(&screen, "+ add window");

            app.click_at(x + 1, y);
            assert_eq!(app.schedule().windows.len(), 3);
        }

        #[test]
        fn clicking_the_schedule_line_toggles_it_on_and_off() {
            let mut app = app_on_schedule_with_two_windows();
            let screen = draw(&mut app);
            let (x, y) = find(&screen, "schedule: ON");

            app.click_at(x + 1, y);
            assert!(!app.schedule().enabled);
        }

        #[test]
        fn clicking_the_closing_line_swaps_what_it_does() {
            let mut app = app_on_schedule_with_two_windows();
            let screen = draw(&mut app);
            let (x, y) = find(&screen, "at closing:");

            app.click_at(x + 1, y);
            assert_eq!(app.schedule().on_close, crate::schedule::OnClose::Hibernate);
        }
    }

    /// What the ENERGY page has to put on screen (issue #395).
    ///
    /// The page is not "the energy keys, again": every one of them is already on the
    /// All tree. What it adds is the sentence beside each key, and the point of
    /// these tests is that the sentence is actually drawn — a page that lost its help
    /// panel in a layout change would still look perfectly reasonable.
    mod energy_page {
        use super::*;

        fn draw_energy_at(width: u16, height: u16) -> (App, Vec<String>) {
            let mut app = App::new();
            app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Energy).unwrap();
            let mut terminal = Terminal::new(TestBackend::new(width, height)).unwrap();
            terminal.draw(|frame| render(&mut app, frame)).unwrap();
            let buffer = terminal.backend().buffer().clone();
            let screen = (0..buffer.area.height)
                .map(|y| {
                    (0..buffer.area.width)
                        .map(|x| buffer.get(x, y).symbol())
                        .collect::<String>()
                })
                .collect();
            (app, screen)
        }

        #[test]
        fn the_sections_and_their_keys_are_drawn() {
            let (_, screen) = draw_energy_at(140, 40);
            let text = screen.join("\n");

            for expected in [
                "METERING",
                "MODEL FALLBACK",
                "MEASURED SOURCES",
                "ENABLED",
                "PRICE_PER_KWH",
                "IDLE_WATTS",
                "SMART_PLUG_URL",
                "NVML_ENABLED",
                "EXTERNAL_TIMEOUT_SECONDS",
            ] {
                assert!(text.contains(expected), "{expected} missing from:\n{text}");
            }
        }

        /// The reason the page exists. A key with no explanation beside it is a key
        /// that belonged on the All tree.
        #[test]
        fn the_selected_key_gets_its_explanation() {
            let mut app = App::new();
            app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Energy).unwrap();
            app.energy_selected = crate::energy::entries()
                .iter()
                .position(|(_, entry)| entry.path == "energy.IDLE_WATTS")
                .unwrap();

            let mut terminal = Terminal::new(TestBackend::new(140, 40)).unwrap();
            terminal.draw(|frame| render(&mut app, frame)).unwrap();
            let buffer = terminal.backend().buffer();
            let text: String = (0..buffer.area.height)
                .map(|y| {
                    (0..buffer.area.width)
                        .map(|x| buffer.get(x, y).symbol())
                        .collect::<String>()
                })
                .collect::<Vec<_>>()
                .join("\n");

            assert!(text.contains("energy.IDLE_WATTS"), "{text}");
            // The warning that is the whole reason this key needs prose: measure it.
            assert!(text.contains("MEASURE"), "{text}");
        }

        /// Small terminals must not panic, same as every other page.
        #[test]
        fn it_renders_at_the_common_sizes() {
            for (width, height) in [(80, 24), (140, 40)] {
                draw_energy_at(width, height);
            }
        }

        /// The chart the config catalogue's layout leaves room for below its three
        /// sections (issue #442). Data is injected directly on `app.energy_series`,
        /// the same way `schedule_page`'s tests inject `app.demand`, so the assertion
        /// is about the drawing rather than about whatever this machine's own
        /// database happens to hold.
        mod chart {
            use super::*;

            fn series_with(hours: &[(&str, f64, f64, f64)]) -> crate::app::EnergySeries {
                let mut series = crate::app::EnergySeries::default();
                for (key, peak_watts, cost, joules) in hours {
                    series.keys.push((*key).to_string());
                    series.buckets.push(crate::app::EnergyBucket {
                        peak_watts: *peak_watts,
                        cost: *cost,
                        joules: *joules,
                    });
                }
                series
            }

            fn screen_with_energy(series: crate::app::EnergySeries) -> String {
                let mut app = App::new();
                app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Energy).unwrap();
                app.energy_series = series;
                // `App::new()` reads the real `node_energy` off whatever database this
                // machine happens to have, currency included -- pinned here so the
                // chart's currency fallback (and these tests) do not depend on it.
                app.node_energy.currency = String::new();
                let mut terminal = Terminal::new(TestBackend::new(140, 40)).unwrap();
                terminal.draw(|frame| render(&mut app, frame)).unwrap();
                let buffer = terminal.backend().buffer().clone();
                (0..buffer.area.height)
                    .map(|y| {
                        (0..buffer.area.width)
                            .map(|x| buffer.get(x, y).symbol())
                            .collect::<String>()
                    })
                    .collect::<Vec<_>>()
                    .join("\n")
            }

            #[test]
            fn a_node_with_no_history_says_so_rather_than_drawing_an_empty_chart() {
                let screen = screen_with_energy(crate::app::EnergySeries::default());
                assert!(
                    screen.contains("No energy history yet"),
                    "{screen}"
                );
            }

            #[test]
            fn the_busiest_hour_sets_the_peak_the_summary_states() {
                let series = series_with(&[
                    ("2026-09-20T00", 2.0, 0.0, 7_200.0),
                    ("2026-09-20T01", 40.0, 0.0, 144_000.0),
                    ("2026-09-20T02", 5.0, 0.0, 18_000.0),
                ]);
                let screen = screen_with_energy(series);
                assert!(screen.contains("watts, peak per hour"), "{screen}");
                assert!(screen.contains("40 W"), "the busiest hour's watts is not the stated peak:\n{screen}");
            }

            /// Zero is the honest default: a cost row over an unset tariff would show
            /// a bar for a number nobody set.
            #[test]
            fn an_unset_tariff_reads_watts_only() {
                let series = series_with(&[("2026-09-20T00", 10.0, 0.0, 36_000.0)]);
                let screen = screen_with_energy(series);
                assert!(screen.contains("no tariff set — watts only"), "{screen}");
                assert!(!screen.contains("cost per hour"), "{screen}");
            }

            /// The sum the ENERGY page exists to answer: what the hours actually
            /// cost, each at its own sample's tariff.
            #[test]
            fn a_priced_history_sums_its_cost() {
                let series = series_with(&[
                    ("2026-09-20T00", 10.0, 0.50, 36_000.0),
                    ("2026-09-20T01", 12.0, 0.60, 43_200.0),
                ]);
                let screen = screen_with_energy(series);
                assert!(screen.contains("cost per hour"), "{screen}");
                assert!(screen.contains("1.10 USD"), "the two hours' cost was not summed:\n{screen}");
            }

            /// The three horizons the summary line adds beside the sum (issue #453):
            /// a typical hour, at three widths, so a `Σ` a few spike hours dominate
            /// is not the only figure on screen.
            #[test]
            fn the_median_line_states_all_three_horizons() {
                let series = series_with(&[
                    ("2026-09-20T00", 10.0, 1.0, 36_000.0),
                    ("2026-09-20T01", 12.0, 3.0, 43_200.0),
                ]);
                let screen = screen_with_energy(series);
                assert!(screen.contains("median/h"), "{screen}");
                assert!(
                    screen.contains("today 2.00"),
                    "median of 1.00 and 3.00 is 2.00:\n{screen}"
                );
                assert!(screen.contains("7d 2.00"), "{screen}");
                assert!(screen.contains("30d 2.00 USD"), "{screen}");
            }

            /// No tariff, no median either -- the same honesty `no tariff set —
            /// watts only` already states for the sparklines above it.
            #[test]
            fn an_unset_tariff_shows_no_median_line() {
                let series = series_with(&[("2026-09-20T00", 10.0, 0.0, 36_000.0)]);
                let screen = screen_with_energy(series);
                assert!(!screen.contains("median/h"), "{screen}");
            }
        }
    }

    /// The KyA gate, as it is drawn (issue #395).
    ///
    /// The state machine is pinned in `app::tests::kya_gate`; what is checked here is
    /// that the operator can actually see the question and the two keys that answer
    /// it — a gate whose footer said "q quit" would be telling them the wrong thing
    /// about what `q` does.
    mod kya_overlay {
        use super::*;

        fn screen_of(app: &mut App) -> String {
            let mut terminal = Terminal::new(TestBackend::new(100, 30)).unwrap();
            terminal.draw(|frame| render(app, frame)).unwrap();
            let buffer = terminal.backend().buffer();
            (0..buffer.area.height)
                .map(|y| {
                    (0..buffer.area.width)
                        .map(|x| buffer.get(x, y).symbol())
                        .collect::<String>()
                })
                .collect::<Vec<_>>()
                .join("\n")
        }

        /// The gate is raised against a directory this test owns, so the developer's
        /// own `storage/.acceptedkya` (or absence of one) cannot decide the outcome.
        fn gated_app() -> App {
            // One directory per call: the tests run in parallel and each one deletes it.
            static NEXT: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
            let number = NEXT.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
            let dir = std::env::temp_dir()
                .join(format!("nodo-tui-kya-render-{}-{number}", std::process::id()));
            let _ = std::fs::remove_dir_all(&dir);
            std::fs::create_dir_all(dir.join("storage")).unwrap();
            let mut app = App::default();
            app.paths.storage = dir.join("storage");
            app.with_kya_gate()
        }

        #[test]
        fn the_document_and_its_two_keys_are_on_screen() {
            let mut app = gated_app();
            let text = screen_of(&mut app);

            assert!(app.awaiting_kya());
            assert!(text.contains("KNOW YOUR ASSUMPTIONS"), "{text}");
            assert!(text.contains("y accept"), "{text}");
            assert!(text.contains("n decline"), "{text}");
        }

        /// The footer must not advertise a page's shortcuts underneath an unanswered
        /// question: those keys deliberately do nothing while the gate is up, and `q`
        /// in particular means something different here.
        #[test]
        fn the_footer_belongs_to_the_gate_rather_than_to_the_page_behind_it() {
            let mut app = gated_app();
            let text = screen_of(&mut app);

            assert!(text.contains("required to run this node"), "{text}");
            assert!(
                !text.contains("tab/shift+tab cycle"),
                "the page's controls are still being offered:\n{text}"
            );
        }
    }
}

#[cfg(test)]
mod energy_preview {
    //! Prints the ENERGY page and the KyA gate once, so a change to either layout is
    //! visible in the test output rather than only in a terminal nobody in CI has.
    //! `cargo test -- --nocapture energy_preview` renders them (issue #395).
    use super::*;
    use ratatui::{backend::TestBackend, Terminal};

    fn print(app: &mut App) {
        let mut terminal = Terminal::new(TestBackend::new(140, 32)).unwrap();
        terminal.draw(|frame| render(app, frame)).unwrap();
        let buffer = terminal.backend().buffer();
        for y in 0..buffer.area.height {
            let row: String = (0..buffer.area.width)
                .map(|x| buffer.get(x, y).symbol())
                .collect();
            println!("{row}");
        }
    }

    #[test]
    fn preview() {
        let mut app = App::new();
        app.tabs.index = Page::ALL
            .iter()
            .position(|page| *page == Page::Energy)
            .unwrap();
        app.energy_selected = crate::energy::entries()
            .iter()
            .position(|(_, entry)| entry.path == "energy.IDLE_WATTS")
            .unwrap();
        print(&mut app);
    }

    #[test]
    fn kya_preview() {
        let dir = std::env::temp_dir().join("nodo-tui-kya-preview");
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(dir.join("storage")).unwrap();
        let mut app = App::default();
        app.paths.storage = dir.join("storage");
        let mut app = app.with_kya_gate();
        print(&mut app);
    }
}

#[cfg(test)]
mod pricing_preview {
    //! Prints the pricing page once so a change to the layout is visible in the test
    //! output. `cargo test -- --nocapture pricing_preview` renders it.
    use super::*;
    use ratatui::{backend::TestBackend, Terminal};

    #[test]
    fn preview() {
        let mut app = App::new();
        app.tabs.index = Page::ALL
            .iter()
            .position(|page| *page == Page::Pricing)
            .unwrap();
        app.prices.state.select(Some(1));
        app.prices.state_id = Some("CPU_MU_PER_VCPU_HOUR".to_string());

        let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer();
        for y in 0..buffer.area.height {
            let row: String = (0..buffer.area.width)
                .map(|x| buffer.get(x, y).symbol())
                .collect();
            println!("{row}");
        }
    }
}

#[cfg(test)]
mod config_tree {
    //! The All page is a collapsible tree, so the properties that matter are
    //! that sections start collapsed, expanding reveals the nested (indented)
    //! scalars, and the `/` filter *expands and highlights* matches instead of
    //! hiding everything else.
    use super::*;
    use crate::app::ConfigPathSegment;
    use ratatui::buffer::Buffer;
    use ratatui::{backend::TestBackend, Terminal};

    fn entry(path: &str, value: &str, value_type: &str, secret: bool) -> ConfigEntry {
        ConfigEntry {
            path: path.to_string(),
            path_segments: path
                .split('.')
                .map(|key| ConfigPathSegment::Key(key.to_string()))
                .collect(),
            value: value.to_string(),
            edit_value: value.to_string(),
            value_type: value_type.to_string(),
            secret,
            running: None,
        }
    }

    fn render_buffer(app: &mut App) -> Buffer {
        let mut terminal = Terminal::new(TestBackend::new(80, 24)).unwrap();
        terminal
            .draw(|frame| draw_config(frame, app, frame.size()))
            .unwrap();
        terminal.backend().buffer().clone()
    }

    fn rows_of(buffer: &Buffer) -> Vec<String> {
        (0..buffer.area.height)
            .map(|y| {
                (0..buffer.area.width)
                    .map(|x| buffer.get(x, y).symbol())
                    .collect::<String>()
            })
            .collect()
    }

    /// Leading spaces of the row containing `needle`, after the left border — the
    /// tree indents each level by two, so a deeper node has a larger value.
    fn indent_of(rows: &[String], needle: &str) -> usize {
        let row = rows
            .iter()
            .find(|row| row.contains(needle))
            .unwrap_or_else(|| panic!("no row contains {needle} in:\n{}", rows.join("\n")));
        let body = row.trim_start_matches('│');
        body.len() - body.trim_start().len()
    }

    #[test]
    fn sections_start_collapsed_and_expand_to_reveal_indented_nested_values() {
        let mut app = App::default();
        app.config_all = vec![
            entry("virtualizers.ch.MIN_MEM_MIB", "512", "number", false),
            entry("virtualizers.ch.MAX_MEM_MIB", "2048", "number", false),
            entry("network.GATEWAY_PORT", "5000", "number", false),
        ];

        // Collapsed: the top-level sections show, their nested scalars do not.
        let screen = rows_of(&render_buffer(&mut app)).join("\n");
        assert!(screen.contains("virtualizers"), "{screen}");
        assert!(screen.contains("network"), "{screen}");
        assert!(
            !screen.contains("MIN_MEM_MIB"),
            "a collapsed tree must hide nested leaves:\n{screen}"
        );

        // Expand the branch and its child mapping: the nested scalar now renders,
        // carrying its value, and is indented deeper than its parent section.
        app.config_tree_state.open(vec!["virtualizers".to_string()]);
        app.config_tree_state
            .open(vec!["virtualizers".to_string(), "ch".to_string()]);
        let rows = rows_of(&render_buffer(&mut app));
        let screen = rows.join("\n");
        assert!(screen.contains("MIN_MEM_MIB"), "{screen}");
        assert!(screen.contains("512"), "{screen}");
        assert!(
            indent_of(&rows, "MIN_MEM_MIB") > indent_of(&rows, "virtualizers"),
            "nested leaf should be indented deeper than its section:\n{screen}"
        );
    }

    #[test]
    fn filter_expands_and_highlights_the_match_without_hiding_context() {
        let mut app = App::default();
        app.config_all = vec![
            entry("virtualizers.ch.MIN_MEM_MIB", "512", "number", false),
            entry("virtualizers.ch.MAX_MEM_MIB", "2048", "number", false),
            entry("network.GATEWAY_PORT", "5000", "number", false),
        ];

        app.config_filter = "mem".to_string();
        app.apply_config_filter();

        let buffer = render_buffer(&mut app);
        let screen = rows_of(&buffer).join("\n");

        // Both matches' ancestors were opened, so the nested leaves are revealed...
        assert!(screen.contains("MIN_MEM_MIB"), "{screen}");
        assert!(screen.contains("MAX_MEM_MIB"), "{screen}");
        // ...and the unrelated section is still on screen (filter expands, not hides).
        assert!(
            screen.contains("network"),
            "filter must keep non-matching sections visible for context:\n{screen}"
        );
        // The title reports a match count, not a shrunken row count.
        assert!(screen.contains("2 match"), "{screen}");

        // A match that isn't the (selected) first one is highlighted with the
        // filter colour — the selected row carries the selection style instead,
        // which is why the assertion looks at a second, non-selected match.
        let has_highlight = (0..buffer.area.height).any(|y| {
            (0..buffer.area.width).any(|x| {
                let cell = buffer.get(x, y);
                cell.symbol() != " " && cell.style().bg == Some(warn())
            })
        });
        assert!(has_highlight, "expected a non-selected filter match to be highlighted");
    }

    /// Prints the All page once so a layout change is visible in the test
    /// output. `cargo test -- --nocapture config_tree::preview` renders it.
    #[test]
    fn preview() {
        let mut app = App::default();
        app.tabs.index = Page::ALL
            .iter()
            .position(|page| *page == Page::Config)
            .unwrap();
        app.config_all = vec![
            entry("main.MAIN_DIR", "/var/lib/nodo", "string", false),
            entry("virtualizers.ch.MIN_MEM_MIB", "512", "number", false),
            entry("virtualizers.ch.MAX_MEM_MIB", "2048", "number", false),
            entry("ledgers.ergo.NODE_URL", "http://localhost:9053", "string", false),
            entry("ledgers.ergo.WALLET_MNEMONIC", "word word word", "string", true),
            entry("network.GATEWAY_PORT", "5000", "number", false),
            entry("core_services.packer", "Qm…packer", "string", false),
        ];
        app.config_tree_state.open(vec!["virtualizers".to_string()]);
        app.config_tree_state
            .open(vec!["virtualizers".to_string(), "ch".to_string()]);
        app.config_tree_state.open(vec!["ledgers".to_string()]);
        app.config_tree_state
            .open(vec!["ledgers".to_string(), "ergo".to_string()]);
        app.config_tree_state.select(vec![
            "virtualizers".to_string(),
            "ch".to_string(),
            "MIN_MEM_MIB".to_string(),
        ]);

        for row in rows_of(&render_buffer(&mut app)) {
            println!("{row}");
        }
    }

}

#[cfg(test)]
mod cell_preview {
    use super::{draw_cell, render};
    use crate::app::{App, InputMode, Page};
    use ratatui::{backend::TestBackend, Terminal};

    fn with_example_config() -> App {
        let mut app = App::new();
        let example = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../../config.example.yaml");
        app.config_document =
            serde_yaml::from_str(&std::fs::read_to_string(example).unwrap()).ok();
        app.tabs.index = Page::ALL
            .iter()
            .position(|page| *page == Page::Cell)
            .unwrap();
        app
    }

    fn dump(app: &mut App, width: u16, height: u16, title: &str) {
        let backend = TestBackend::new(width, height);
        let mut terminal = Terminal::new(backend).unwrap();
        terminal.draw(|frame| render(app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        println!("--- {title} ---");
        for row in 0..buffer.area.height {
            let line: String = (0..buffer.area.width)
                .map(|column| buffer.get(column, row).symbol())
                .collect();
            println!("{line}");
        }
    }

    /// Prints the two overlays for eyeballing:
    /// `cargo test cell_overlays -- --ignored --nocapture`.
    #[test]
    #[ignore]
    fn cell_overlays() {
        let mut app = with_example_config();
        app.open_profile_picker();
        dump(&mut app, 120, 32, "profile picker");

        let mut app = with_example_config();
        app.cell.profile = 1;
        app.submit_profile_selection();
        dump(&mut app, 120, 32, "profile diff");

        let mut app = with_example_config();
        app.cell.organelle = 4;
        app.cell.lever = 0;
        app.toggle_selected_lever();
        dump(&mut app, 120, 32, "one lever, several keys");
        assert_eq!(app.input_mode, InputMode::ConfirmWrites);
    }

    /// Prints the POLICIES page for eyeballing during development:
    /// `cargo test cell_preview -- --ignored --nocapture`.
    #[test]
    #[ignore]
    fn preview() {
        for (width, height) in [(120, 30), (80, 24)] {
            let mut app = App::new();
            // The shipped defaults, so the preview shows real values rather than a
            // page of "not set".
            let example = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                .join("../../../config.example.yaml");
            app.config_document =
                serde_yaml::from_str(&std::fs::read_to_string(example).unwrap()).ok();
            let backend = TestBackend::new(width, height);
            let mut terminal = Terminal::new(backend).unwrap();
            terminal
                .draw(|frame| draw_cell(frame, &mut app, frame.size()))
                .unwrap();
            let buffer = terminal.backend().buffer().clone();
            println!("--- {width}x{height} ---");
            for row in 0..buffer.area.height {
                let line: String = (0..buffer.area.width)
                    .map(|column| buffer.get(column, row).symbol())
                    .collect();
                println!("{line}");
            }
        }
    }
}

#[cfg(test)]
/// The ACTION REQUIRED banner on OVERVIEW.
///
/// Both conditions were detected already and written only to `storage/app.log`. A
/// node that cannot serve and one that cannot be paid both looked, from this screen,
/// exactly like a healthy one.
mod alert_banner {
    use super::{alert_banner_height, render};
    use crate::alerts::OperatorAlert;
    use crate::app::{App, Page};
    use ratatui::backend::TestBackend;
    use ratatui::Terminal;

    fn overview_with(alerts: Vec<OperatorAlert>) -> String {
        let mut app = App::new();
        app.tabs.index = Page::ALL
            .iter()
            .position(|page| *page == Page::Overview)
            .unwrap();
        app.alerts.set(alerts);
        let backend = TestBackend::new(120, 30);
        let mut terminal = Terminal::new(backend).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        (0..buffer.area.height)
            .map(|row| {
                (0..buffer.area.width)
                    .map(|column| buffer.get(column, row).symbol())
                    .collect::<String>()
            })
            .collect::<Vec<_>>()
            .join("\n")
    }

    /// The real messages, not shortened ones. The wrapping these provoke on an
    /// ordinary terminal is exactly what the height arithmetic has to get right, so a
    /// fixture with a convenient one-line summary would test the easy case and miss
    /// the bug that truncated the second alert.
    fn port_alert() -> OperatorAlert {
        OperatorAlert {
            key: "gateway_port_firewall",
            summary: "TCP 52285 must be open in the host firewall before this node can \
                      serve. See /opt/nodo/.gateway_notice for the exact command."
                .to_string(),
        }
    }

    fn java_alert() -> OperatorAlert {
        OperatorAlert {
            key: "java_missing",
            summary: "Java is not installed, so this node cannot settle payments or \
                      publish reputation. Install it with `sudo /bin/bash \
                      /opt/nodo/bash/install_java.sh /opt/nodo`."
                .to_string(),
        }
    }

    /// The point of the whole change: the firewall instruction reaches the screen
    /// the operator leaves open, instead of only the log file.
    #[test]
    fn the_gateway_port_alert_is_drawn_above_the_cards() {
        let screen = overview_with(vec![port_alert()]);

        assert!(screen.contains("ACTION REQUIRED"), "{screen}");
        assert!(screen.contains("TCP 52285"), "{screen}");

        let banner = screen
            .lines()
            .position(|line| line.contains("ACTION REQUIRED"))
            .expect("a banner line");
        // The card's own border, not merely the string "NODE": the banner's
        // own title contains it too, and a test that matched that would pass
        // while asserting nothing.
        let node_card = screen
            .lines()
            .position(|line| line.contains("\u{256d} NODE \u{2500}"))
            .expect("the NODE card");
        // Above, not beside: a warning under the fold is a warning nobody has
        // scrolled to.
        assert!(banner < node_card, "banner at {banner}, NODE at {node_card}:\n{screen}");
    }

    #[test]
    fn the_java_alert_names_the_consequence_rather_than_the_symptom() {
        let screen = overview_with(vec![java_alert()]);

        // "Java is not installed" is a fact about the machine. "cannot settle
        // payments" is the thing the operator is losing by it, and it is the
        // reason this is on the front page at all: nothing crashes without Java,
        // the node simply stops being payable and looks fine doing it.
        assert!(screen.contains("cannot settle payments"), "{screen}");
    }

    #[test]
    fn both_alerts_get_their_own_line() {
        let screen = overview_with(vec![port_alert(), java_alert()]);

        assert_eq!(screen.matches("ACTION REQUIRED").count(), 2, "{screen}");
    }

    /// A healthy node's OVERVIEW is exactly the page it was before this existed.
    /// Space permanently reserved for a warning is space that stops carrying one.
    #[test]
    fn a_healthy_node_gets_no_banner_and_no_reserved_space() {
        let screen = overview_with(Vec::new());

        assert!(!screen.contains("ACTION REQUIRED"), "{screen}");
        assert!(!screen.contains("THIS NODE NEEDS YOU"), "{screen}");
    }

    /// The banner is sized to its contents, so the cards below keep their own
    /// heights rather than being squeezed by a fixed strip.
    #[test]
    fn the_banner_is_as_tall_as_it_needs_to_be_and_no_taller() {
        let mut app = App::new();
        assert_eq!(alert_banner_height(&app, 200), 0);

        app.alerts.set(vec![port_alert()]);
        assert_eq!(alert_banner_height(&app, 200), 3);

        app.alerts.set(vec![port_alert(), java_alert()]);
        assert_eq!(alert_banner_height(&app, 200), 4);
    }

    /// ...and it grows when the messages wrap, which they do on any ordinary
    /// terminal. A fixed row per alert let the paragraph produce more than the box
    /// was sized for, so a node with both problems showed only the first.
    #[test]
    fn a_wrapped_alert_gets_the_rows_it_actually_needs() {
        let mut app = App::new();
        app.alerts.set(vec![port_alert(), java_alert()]);

        let wide = alert_banner_height(&app, 200);
        let narrow = alert_banner_height(&app, 90);

        assert!(narrow > wide, "narrow {narrow} should exceed wide {wide}");
    }

    /// The real test of the above: on a terminal where both messages wrap, both are
    /// still fully on screen.
    #[test]
    fn both_alerts_survive_a_terminal_narrow_enough_to_wrap_them() {
        let mut app = App::new();
        app.alerts.set(vec![port_alert(), java_alert()]);
        app.tabs.select_page(Page::Overview);
        let mut terminal = Terminal::new(TestBackend::new(90, 30)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        let screen: String = (0..buffer.area.height)
            .map(|row| {
                (0..buffer.area.width)
                    .map(|column| buffer.get(column, row).symbol())
                    .collect::<String>()
            })
            .collect::<Vec<_>>()
            .join("\n");

        assert_eq!(screen.matches("ACTION REQUIRED").count(), 2, "{screen}");
        // The tail of each message, so a banner that merely started both but
        // truncated one fails here.
        assert!(screen.contains("exact command"), "{screen}");
        assert!(screen.contains("install_java.sh"), "{screen}");
    }

    /// It is on OVERVIEW and nowhere else. A banner repeated on twelve pages is
    /// a banner that becomes part of the furniture.
    #[test]
    fn the_banner_belongs_to_overview() {
        let mut app = App::new();
        app.alerts.set(vec![port_alert()]);
        app.tabs.index = Page::ALL
            .iter()
            .position(|page| *page == Page::Logs)
            .unwrap();
        let backend = TestBackend::new(120, 30);
        let mut terminal = Terminal::new(backend).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        let screen: String = (0..buffer.area.height)
            .map(|row| {
                (0..buffer.area.width)
                    .map(|column| buffer.get(column, row).symbol())
                    .collect::<String>()
            })
            .collect::<Vec<_>>()
            .join("\n");

        assert!(!screen.contains("ACTION REQUIRED"), "{screen}");
    }
}


/// Why a config edit does not apply at once, said before the value is typed.
///
/// Never the file: config.yaml is writable by the installing user. A serving node
/// cannot be restarted without root, and a restart stops its instances, so an
/// unprivileged edit is staged in config.pending.yaml. A stopped node owes no
/// restart and the edit goes to config.yaml.
#[cfg(test)]
mod config_write_stage_hint {
    use super::render;
    use crate::app::{App, EditKind, InputMode, Page};
    use ratatui::backend::TestBackend;
    use ratatui::Terminal;

    fn app_editing_the_kwh_price(service_status: &str) -> App {
        let mut app = App::new();
        app.tabs.index = Page::ALL
            .iter()
            .position(|page| *page == Page::Energy)
            .unwrap();
        app.node_info.service_status = service_status.to_string();
        app.input_mode = InputMode::EditConfig;
        app.input_title = "Edit energy.PRICE_PER_KWH".to_string();
        app.input = "0.21".to_string();
        app.edit_kind = EditKind::Number;
        app
    }

    fn screen(app: &mut App) -> String {
        let backend = TestBackend::new(120, 30);
        let mut terminal = Terminal::new(backend).unwrap();
        terminal.draw(|frame| render(app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        (0..buffer.area.height)
            .map(|row| {
                (0..buffer.area.width)
                    .map(|column| buffer.get(column, row).symbol())
                    .collect::<String>()
            })
            .collect::<Vec<_>>()
            .join("\n")
    }

    #[test]
    fn an_unprivileged_edit_against_a_serving_node_is_staged_and_says_so() {
        let mut app = app_editing_the_kwh_price("running");
        // If the test process is root, nothing is staged and there is nothing to assert.
        if !app.config_write_is_staged() {
            return;
        }

        let screen = screen(&mut app);

        assert!(screen.contains("config.pending.yaml"), "{screen}");
        assert!(screen.contains("restarts"), "{screen}");
    }

    #[test]
    fn the_same_edit_against_a_stopped_node_is_not_staged() {
        let mut app = app_editing_the_kwh_price("not running");

        assert!(!app.config_write_is_staged());
        assert!(!screen(&mut app).contains("config.pending.yaml"));
    }

    #[test]
    fn staging_does_not_depend_on_which_key_is_being_edited() {
        let mut energy = app_editing_the_kwh_price("running");
        let mut config = app_editing_the_kwh_price("running");
        config.tabs.index = Page::ALL
            .iter()
            .position(|page| *page == Page::Config)
            .unwrap();
        config.input_title = "Edit main.STORAGE".to_string();

        assert_eq!(energy.config_write_is_staged(), config.config_write_is_staged());
        assert_eq!(
            screen(&mut energy).contains("config.pending.yaml"),
            screen(&mut config).contains("config.pending.yaml")
        );
    }

    #[test]
    fn the_hint_is_not_shown_on_modals_that_write_nothing() {
        let mut app = app_editing_the_kwh_price("running");
        app.input_mode = InputMode::FilterConfig;
        app.input_title = "Filter".to_string();

        assert!(!screen(&mut app).contains("config.pending.yaml"));
    }
}

/// Prints the two-row tab bar for each group, for the PR description.
/// `cargo test -p tui two_level_tab_bar_preview -- --ignored --nocapture`
#[cfg(test)]
mod two_level_tab_bar_preview {
    use super::render;
    use crate::app::{App, PageGroup};
    use ratatui::{backend::TestBackend, Terminal};

    #[test]
    #[ignore]
    fn preview() {
        for group in PageGroup::ALL {
            let mut app = App::new();
            app.tabs.select_group(group);
            let mut terminal = Terminal::new(TestBackend::new(100, 24)).unwrap();
            terminal.draw(|frame| render(&mut app, frame)).unwrap();
            let buffer = terminal.backend().buffer().clone();
            println!("--- {} open ---", group.title());
            for row in 0..5 {
                let line: String = (0..buffer.area.width)
                    .map(|column| buffer.get(column, row).symbol())
                    .collect();
                println!("{}", line.trim_end());
            }
            println!();
        }
    }
}

/// Themes reach the screen (issue #395).
///
/// The property that matters is that switching a theme changes what is drawn, which
/// is only true if every colour goes through it.
///
/// Serialised by a mutex: the theme is process-global and `cargo test` runs these on
/// threads, so two racing would each see the other's palette.
#[cfg(test)]
mod themes {
    use super::render;
    use crate::app::{App, Page};
    use crate::theme::{self, Theme, DARK, LIGHT, MONO, UBUNTU, TEST_SERIAL as SERIAL};
    use ratatui::backend::TestBackend;
    use ratatui::style::Color;
    use ratatui::Terminal;

    /// Every foreground colour actually painted on a full render of `page`.
    fn colours_drawn(theme: Theme, page: Page) -> Vec<Color> {
        let _guard = SERIAL.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        let restore = theme::current();
        theme::set_current(theme);

        let mut app = App::new();
        app.tabs.select_page(page);
        let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        let mut colours: Vec<Color> = Vec::new();
        for y in 0..buffer.area.height {
            for x in 0..buffer.area.width {
                let colour = buffer.get(x, y).fg;
                if !colours.contains(&colour) {
                    colours.push(colour);
                }
            }
        }

        theme::set_current(restore);
        colours
    }

    /// Every background colour actually painted on a full render of `page`, with
    /// how many cells carry each.
    fn backgrounds_drawn(theme: Theme, page: Page) -> Vec<(Color, usize)> {
        let _guard = SERIAL.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        let restore = theme::current();
        theme::set_current(theme);

        let mut app = App::new();
        app.tabs.select_page(page);
        let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        let mut counts: Vec<(Color, usize)> = Vec::new();
        for y in 0..buffer.area.height {
            for x in 0..buffer.area.width {
                let colour = buffer.get(x, y).bg;
                match counts.iter_mut().find(|(seen, _)| *seen == colour) {
                    Some((_, count)) => *count += 1,
                    None => counts.push((colour, 1)),
                }
            }
        }

        theme::set_current(restore);
        counts
    }

    /// The theme colours the *background*, not just the text on it: a single cell
    /// left at `Reset` shows the terminal's own colour through the console.
    ///
    /// `mono` is excluded by construction and asserted separately below.
    #[test]
    fn every_cell_carries_the_themed_background() {
        for theme in [UBUNTU, DARK, LIGHT] {
            for page in Page::ALL {
                let counts = backgrounds_drawn(theme, page);
                assert!(
                    !counts.iter().any(|(colour, _)| *colour == Color::Reset),
                    "{} leaves cells unpainted on {:?}: {counts:?}",
                    theme.name,
                    page
                );
                let themed = counts
                    .iter()
                    .find(|(colour, _)| *colour == theme.background)
                    .map(|(_, count)| *count)
                    .unwrap_or(0);
                // The frame fill is the majority of the screen; anything else is a
                // widget that chose its own background for a reason.
                assert!(
                    themed > (120 * 30) / 2,
                    "{} paints its background on only {themed} cells of {:?}",
                    theme.name,
                    page
                );
            }
        }
    }

    /// The mono theme is the one that keeps the terminal's background, because the
    /// terminal's colours are the thing it exists not to override.
    #[test]
    fn the_mono_theme_leaves_the_terminal_background_alone() {
        assert_eq!(MONO.background, Color::Reset);
        let counts = backgrounds_drawn(MONO, Page::Overview);
        assert!(
            counts.iter().any(|(colour, _)| *colour == Color::Reset),
            "{counts:?}"
        );
    }

    /// A popup paints its own background over the frame's, with nothing showing
    /// through between the two: `Clear` resets the cells it covers, so a popup that
    /// did not repaint would be a terminal-coloured hole in a themed console.
    #[test]
    fn a_popup_repaints_every_cell_it_covers() {
        for mode in [
            crate::app::InputMode::EditConfig,
            crate::app::InputMode::Confirm,
            crate::app::InputMode::Details,
            crate::app::InputMode::PickProfile,
        ] {
            let _guard = SERIAL.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
            let restore = theme::current();
            theme::set_current(UBUNTU);

            let mut app = App::new();
            app.input_mode = mode;
            app.input_title = "Edit energy.PRICE_PER_KWH".to_string();
            app.input = "0.21".to_string();
            app.details = Some(crate::app::DetailsView {
                title: "Details".to_string(),
                lines: vec!["one".to_string(), "two".to_string()],
                scroll: 0,
            });
            let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
            terminal.draw(|frame| render(&mut app, frame)).unwrap();
            let buffer = terminal.backend().buffer().clone();

            let mut unpainted = Vec::new();
            for y in 0..buffer.area.height {
                for x in 0..buffer.area.width {
                    if buffer.get(x, y).bg == Color::Reset {
                        unpainted.push((x, y));
                    }
                }
            }

            theme::set_current(restore);

            assert!(
                unpainted.is_empty(),
                "{mode:?} leaves {} cells showing the terminal through",
                unpainted.len()
            );
        }
    }

    /// The default really is dark, on screen and not merely in a struct: the cyan
    /// accent on a black ground, and none of the Ubuntu palette.
    #[test]
    fn the_default_theme_paints_the_dark_palette() {
        let colours = colours_drawn(Theme::default(), Page::Overview);

        assert!(colours.contains(&Color::Cyan), "no cyan in {colours:?}");
        assert!(
            !colours.contains(&Color::Rgb(0xE9, 0x54, 0x20)),
            "Ubuntu orange in {colours:?}"
        );
    }

    /// The Ubuntu palette is still there to pick: the orange accent and the white
    /// text, on screen.
    #[test]
    fn the_ubuntu_theme_paints_the_ubuntu_palette() {
        let colours = colours_drawn(UBUNTU, Page::Overview);

        assert!(
            colours.contains(&Color::Rgb(0xE9, 0x54, 0x20)),
            "no Ubuntu orange in {colours:?}"
        );
        assert!(
            colours.contains(&Color::Rgb(0xFF, 0xFF, 0xFF)),
            "no Ubuntu white in {colours:?}"
        );
        // And none of the old hard-coded palette survives on this page.
        assert!(!colours.contains(&Color::Cyan), "{colours:?}");
    }

    /// Switching the theme changes what is painted. The whole point.
    #[test]
    fn switching_the_theme_changes_the_colours_on_screen() {
        let ubuntu = colours_drawn(UBUNTU, Page::Overview);
        let dark = colours_drawn(DARK, Page::Overview);

        assert_ne!(ubuntu, dark);
        assert!(dark.contains(&Color::Cyan), "{dark:?}");
        assert!(!dark.contains(&Color::Rgb(0xE9, 0x54, 0x20)), "{dark:?}");
    }

    /// Every page, not just OVERVIEW. A colour left hard-coded on some page nobody
    /// checked is exactly the failure mode this refactor exists to prevent, and it
    /// would be invisible on the one page a test happened to render.
    #[test]
    fn no_page_keeps_a_hard_coded_colour_from_the_old_palette() {
        for page in Page::ALL {
            let colours = colours_drawn(UBUNTU, page);

            for stale in [Color::Cyan, Color::LightBlue, Color::LightMagenta] {
                assert!(
                    !colours.contains(&stale),
                    "{:?} still paints {stale:?}, so it is not going through the theme",
                    page
                );
            }
        }
    }

    /// The mono theme paints no hue on any page. Not decoration: anything it cannot
    /// express is something the interface was saying with colour *alone*, and that is
    /// a thing it should not be doing.
    #[test]
    fn the_mono_theme_paints_no_hue_on_any_page() {
        for page in Page::ALL {
            for colour in colours_drawn(MONO, page) {
                assert!(
                    matches!(
                        colour,
                        Color::Reset
                            | Color::White
                            | Color::Gray
                            | Color::DarkGray
                            | Color::Black
                    ),
                    "{:?} paints {colour:?} under the mono theme",
                    page
                );
            }
        }
    }

    /// No theme paints text in the colour of the background under it.
    ///
    /// Catches a foreground chosen against a dark terminal and left to sit on a
    /// light one. Now that the frame has a background, this holds for every theme
    /// rather than only where the comparison was against `Reset`.
    #[test]
    fn no_theme_paints_text_in_the_colour_behind_it() {
        for theme in [UBUNTU, DARK, LIGHT, MONO] {
            for page in Page::ALL {
                let _guard = SERIAL.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
                let restore = theme::current();
                theme::set_current(theme);

                let mut app = App::new();
                app.tabs.select_page(page);
                let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
                terminal.draw(|frame| render(&mut app, frame)).unwrap();
                let buffer = terminal.backend().buffer().clone();

                let mut invisible = Vec::new();
                for y in 0..buffer.area.height {
                    for x in 0..buffer.area.width {
                        let cell = buffer.get(x, y);
                        // A blank carries no text, so its foreground says nothing
                        // about legibility.
                        if cell.symbol().trim().is_empty() {
                            continue;
                        }
                        // `Reset` on `Reset` is the terminal's own pair, which is
                        // legible by definition -- and is what `mono` asks for.
                        if cell.fg == cell.bg && cell.bg != Color::Reset {
                            invisible.push((x, y, cell.symbol().to_string()));
                        }
                    }
                }

                theme::set_current(restore);

                assert!(
                    invisible.is_empty(),
                    "{} paints invisible text on {page:?}: {invisible:?}",
                    theme.name
                );
            }
        }
    }

    /// Popups are themed too. They paint their own background over whatever they
    /// cover, so a popup that kept a hard-coded black would be a black box in the
    /// middle of a light terminal.
    #[test]
    fn a_popup_takes_its_background_from_the_theme() {
        let _guard = SERIAL.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        let restore = theme::current();
        theme::set_current(LIGHT);

        let mut app = App::new();
        app.input_mode = crate::app::InputMode::EditConfig;
        app.input_title = "Edit ui.THEME".to_string();
        app.input = "light".to_string();
        let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        let backgrounds: Vec<Color> = (0..buffer.area.height)
            .flat_map(|y| (0..buffer.area.width).map(move |x| (x, y)))
            .map(|(x, y)| buffer.get(x, y).bg)
            .collect();

        theme::set_current(restore);

        assert!(backgrounds.contains(&Color::White), "the popup is not themed");
        assert!(!backgrounds.contains(&Color::Black), "a hard-coded black background survived");
    }

    /// The ALL page offers the theme as a picker rather than as free text, and
    /// every name it offers resolves. A picker listing a value that silently falls
    /// back to something else would be lying about what it does.
    #[test]
    fn the_config_page_offers_every_theme_by_name() {
        let options = crate::app::known_enum_values("ui.THEME").expect("a picker");

        assert_eq!(options, theme::NAMES);
        for name in options {
            let resolved = Theme::by_name(name);
            assert!(
                *name == "default" || resolved.name == *name,
                "{name} resolves to {}",
                resolved.name
            );
        }
    }
}


/// Prints the new OVERVIEW, for the PR description.
/// `cargo test -p tui overview_preview -- --ignored --nocapture`
#[cfg(test)]
mod overview_preview {
    use super::render;
    use crate::app::{App, LedgerEarnings, NodeEnergy, Page};
    use ratatui::{backend::TestBackend, Terminal};

    #[test]
    #[ignore]
    fn preview() {
        let mut app = App::new();
        app.tabs.select_page(Page::Overview);
        app.earnings = vec![LedgerEarnings {
            ledger: "ergo".to_string(),
            day: 120_000_000,
            week: 940_000_000,
            month: 3_600_000_000,
            year: 21_000_000_000,
            total: 24_500_000_000,
            refused: 0,
        }];
        app.node_energy = NodeEnergy {
            watts: Some(84.0),
            price_per_kwh: 0.21,
            currency: "EUR".to_string(),
            backend: "rapl".to_string(),
            is_floor: true,
        };
        app.config_document = serde_yaml::from_str(
            "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '08:00'\n      END: '20:00'\n  ON_CLOSE: refuse\n",
        )
        .ok();
        app.now_minute = 9 * 60 + 30;
        app.stats.cpu_percent = 12;
        app.stats.memory_total = 16 * 1024 * 1024 * 1024;
        app.stats.memory_used = 9 * 1024 * 1024 * 1024;
        app.stats.daemon_memory_used = 64 * 1024 * 1024;
        app.stats.instance_memory_reserved = 4 * 1024 * 1024 * 1024;

        let mut terminal = Terminal::new(TestBackend::new(116, 26)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        for row in 0..buffer.area.height {
            let line: String = (0..buffer.area.width)
                .map(|column| buffer.get(column, row).symbol())
                .collect();
            println!("{}", line.trim_end());
        }
    }
}

/// The OVERVIEW summary panels that replaced the CPU and MEMORY history charts
/// (issue #395).
///
/// The sparklines charted the same two numbers HOST CAPACITY gauges directly above
/// them. These three each summarise a page that is otherwise a whole tab away.
#[cfg(test)]
mod overview_summaries {
    use super::render;
    use crate::app::{App, LedgerEarnings, NodeEnergy, Page};
    use ratatui::backend::TestBackend;
    use ratatui::Terminal;

    fn overview(app: &mut App) -> String {
        app.tabs.select_page(Page::Overview);
        let mut terminal = Terminal::new(TestBackend::new(150, 30)).unwrap();
        terminal.draw(|frame| render(app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        (0..buffer.area.height)
            .map(|row| {
                (0..buffer.area.width)
                    .map(|column| buffer.get(column, row).symbol())
                    .collect::<String>()
            })
            .collect::<Vec<_>>()
            .join("\n")
    }

    fn earning_node() -> App {
        let mut app = App::new();
        // ERG is the unit these figures are written in; the default is MU (922f796e).
        app.money = crate::app::Money::default();
        app.earnings = vec![
            LedgerEarnings {
                ledger: "ergo".to_string(),
                day: 120_000_000,
                week: 940_000_000,
                month: 3_600_000_000,
                year: 21_000_000_000,
                total: 24_500_000_000,
                refused: 0,
            },
            LedgerEarnings {
                ledger: "bitcoin".to_string(),
                day: 80_000_000,
                week: 60_000_000,
                month: 400_000_000,
                year: 1_000_000_000,
                total: 1_500_000_000,
                refused: 0,
            },
        ];
        app
    }

    /// The two charts are gone, and nothing was left behind referring to them.
    #[test]
    fn the_cpu_and_memory_history_charts_are_gone() {
        let screen = overview(&mut App::new());

        assert!(!screen.contains("CPU HISTORY"), "{screen}");
        assert!(!screen.contains("MEMORY HISTORY"), "{screen}");
        // HOST CAPACITY stays: it is where those two numbers belong, and it is the
        // reason the charts were redundant rather than merely unloved.
        assert!(screen.contains("HOST CAPACITY"), "{screen}");
    }

    #[test]
    fn the_three_summaries_are_drawn_in_their_place() {
        let screen = overview(&mut App::new());

        for panel in ["EARNINGS", "SCHEDULE", "ENERGY"] {
            assert!(screen.contains(panel), "no {panel} panel:\n{screen}");
        }
    }

    /// Weight shows in the border: the node and its wallets are drawn rounded, the
    /// summaries of other pages are not boxed at all.
    #[test]
    fn cards_are_drawn_by_weight() {
        let screen = overview(&mut App::new());

        assert!(screen.contains("\u{256d} NODE "), "{screen}");
        assert!(screen.contains("\u{250c} WORKLOAD "), "{screen}");
        assert!(screen.contains("\u{2500} EARNINGS "), "{screen}");
        assert!(!screen.contains("\u{250c} EARNINGS"), "{screen}");
    }

    #[test]
    fn a_sparkline_scales_to_its_own_peak_and_keeps_the_tail() {
        assert_eq!(super::sparkline(&[0.0, 50.0, 100.0], 8), "▁▅█");
        assert_eq!(super::sparkline(&[100.0, 0.0, 100.0], 2), "▁█");
        assert_eq!(super::sparkline(&[0.0, 0.0], 8), "▁▁");
        assert_eq!(super::sparkline(&[], 8), "");
    }

    #[test]
    fn figures_line_up_on_their_last_digit() {
        let text = |line: ratatui::text::Line| line.spans.iter().map(|s| s.content.to_string()).collect::<String>();
        assert_eq!(text(super::metric_line_right("Peers", "7", 20)), "Peers              7");
        assert_eq!(text(super::metric_line_right("Peers", "1234", 20)).chars().count(), 20);
        // Too narrow for both: the left-aligned form, never a clipped label.
        assert_eq!(text(super::metric_line_right("Peers", "1234567", 14)), "Peers       1234567");
    }

    /// A meter fills in eighths of a cell, and an unknown capacity draws no fill.
    #[test]
    fn meters_fill_in_eighths_and_never_overflow() {
        let text = |line: ratatui::text::Line| line.spans.iter().map(|s| s.content.to_string()).collect::<String>();
        assert_eq!(text(super::meter_line(50, 100, 8)), "████░░░░");
        assert_eq!(text(super::meter_line(1, 16, 8)), "▌░░░░░░░");
        assert_eq!(text(super::meter_line(500, 100, 4)), "████");
        assert_eq!(text(super::meter_line(5, 0, 4)), "░░░░");
        assert_eq!(text(super::meter_line(0, 100, 4)), "░░░░");
    }

    #[test]
    fn the_storage_card_draws_a_meter_for_the_host_disk() {
        let mut app = App::new();
        app.stats.disk_total = 100;
        app.stats.disk_used = 50;
        assert!(overview(&mut app).contains("50% of"));
        assert!(overview(&mut app).contains('█'));
    }

    /// The node's state is a glyph as well as a colour, so `mono` can tell them apart.
    #[test]
    fn the_node_status_carries_a_glyph() {
        let mut app = App::new();
        app.node_info.service_status = "running".to_string();
        assert!(overview(&mut app).contains("● RUNNING"));
        app.node_info.service_status = "not running".to_string();
        assert!(overview(&mut app).contains("✕ NOT RUNNING"));
        app.node_info.service_status = String::new();
        assert!(overview(&mut app).contains("○ CHECKING"));
    }

    fn overview_at(app: &mut App, width: u16, height: u16) -> String {
        app.tabs.select_page(Page::Overview);
        let mut terminal = Terminal::new(TestBackend::new(width, height)).unwrap();
        terminal.draw(|frame| render(app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        (0..buffer.area.height)
            .map(|row| (0..buffer.area.width).map(|column| buffer.get(column, row).symbol()).collect::<String>())
            .collect::<Vec<_>>()
            .join("\n")
    }

    /// The state and the counts are said once, in the header: none of the Overview's
    /// cards repeats them, at any size the grid or the flow is drawn at.
    #[test]
    fn the_header_alone_carries_the_state_and_the_counts() {
        let mut app = App::new();
        app.node_info.service_status = "running".to_string();
        app.node_info.version = "1.4.2".to_string();
        for (width, height) in [(80, 24), (120, 30), (200, 60), (60, 40)] {
            let screen = overview_at(&mut app, width, height);
            let (header, below) = screen.split_once('\n').unwrap();
            // The group row is not a card: it names the NETWORK group.
            let page = below.split_once('\n').unwrap().1;
            assert!(header.contains("● RUNNING"), "{width}x{height}:\n{screen}");
            assert!(header.contains("0 peers"), "{width}x{height}:\n{screen}");
            for word in ["RUNNING", "running", "Status", "0 peers", "0 clients", "0 instances", "NETWORK"] {
                assert!(!page.contains(word), "{word:?} repeated at {width}x{height}:\n{screen}");
            }
            assert!(page.contains("1.4.2"), "{width}x{height}:\n{screen}");
        }
    }

    /// The header is the same on every page, not only the Overview's.
    #[test]
    fn every_page_carries_the_header() {
        let mut app = App::new();
        app.node_info.service_status = "running".to_string();
        for page in Page::ALL {
            app.tabs.select_page(page);
            let mut terminal = Terminal::new(TestBackend::new(120, 30)).unwrap();
            terminal.draw(|frame| render(&mut app, frame)).unwrap();
            let buffer = terminal.backend().buffer().clone();
            let header: String = (0..120).map(|column| buffer.get(column, 0).symbol()).collect();
            assert!(header.contains("● RUNNING │ 0 peers │ 0 clients │ 0 instances"), "{page:?}: {header:?}");
        }
    }

    /// A narrow header drops its tail, not half a word, and never runs into the
    /// border's line.
    #[test]
    fn a_narrow_header_loses_whole_segments() {
        let mut app = App::new();
        app.node_info.service_status = "running".to_string();
        let title: String = super::header_title(&app, 41).spans.iter().map(|span| span.content.to_string()).collect();
        assert_eq!(title, " NODO  ● RUNNING │ 0 peers │ 0 clients ");
        let title: String = super::header_title(&app, 120).spans.iter().map(|span| span.content.to_string()).collect();
        assert!(title.contains("operations console"), "{title:?}");
    }

    /// A card too narrow for a value ends it in `…`, not mid-word as if that were all.
    #[test]
    fn a_cut_card_line_ends_in_an_ellipsis() {
        let lines = super::fit_lines(vec![super::metric_line("Reserved", "0 B RAM / 0 B disk")], 18);
        let text: String = lines[0].spans.iter().map(|span| span.content.to_string()).collect();
        assert_eq!(text, "Reserved    0 B R…");
        let lines = super::fit_lines(vec![super::metric_line("Version", "1.4.2")], 18);
        let text: String = lines[0].spans.iter().map(|span| span.content.to_string()).collect();
        assert_eq!(text, "Version     1.4.2");
    }

    /// The flowing layout sizes each card to what it says, so a 60×40 terminal
    /// holds every card rather than padding some and hiding the rest.
    #[test]
    fn the_flowing_overview_fits_every_card_at_60x40() {
        let mut app = App::new();
        let screen = overview_at(&mut app, 60, 40);
        assert!(!screen.contains("more card"), "{screen}");
        for needle in ["NODE ", "WALLETS", "HOST CAPACITY", "TOTAL", "EARNINGS", "SCHEDULE", "ENERGY"] {
            assert!(screen.contains(needle), "{needle:?} missing:\n{screen}");
        }
    }

    /// `r` and `q` are said once in the footer, not again as the idle status.
    #[test]
    fn the_footer_names_refresh_and_quit_once() {
        let mut app = App::new();
        let screen = overview_at(&mut app, 120, 30);
        let footer: Vec<&str> = screen.lines().rev().take(2).collect();
        assert_eq!(footer.iter().filter(|line| line.contains("quit")).count(), 1, "{footer:?}");
    }

    /// At 80×24 the grid fits whole: nothing it needs is clipped off its cards.
    #[test]
    fn the_overview_grid_fits_an_80x24_terminal() {
        let mut app = App::new();
        let screen = overview_at(&mut app, 80, 24);
        for needle in ["Elec.", "RAM", "Version", "EARNINGS", "SCHEDULE", "ENERGY", "Power"] {
            assert!(screen.contains(needle), "{needle:?} missing:\n{screen}");
        }
    }

    /// Summed across payment networks, which the EARNINGS page does not do: there a
    /// total would be money the operator cannot spend as one sum, but the question
    /// here is "is this node earning at all".
    #[test]
    fn earnings_are_totalled_across_payment_networks() {
        let screen = overview(&mut earning_node());

        // 0.12 + 0.08 ERG for the day.
        assert!(screen.contains("0.2 ERG"), "{screen}");
        // And the count is named, so the figure is not read as one balance.
        assert!(screen.contains("2 payment networks"), "{screen}");
    }

    /// A node nobody has paid has earned zero, which is a measurement rather than a
    /// gap -- and the panel says so instead of drawing an empty box.
    #[test]
    fn a_node_nobody_has_paid_says_so() {
        let screen = overview(&mut App::new());

        assert!(screen.contains("Nothing paid in yet"), "{screen}");
    }

    /// Refused deposits are named rather than folded in: money a client tried to pay
    /// and this node could not validate is the operator's problem to see.
    #[test]
    fn refused_deposits_take_the_place_of_the_network_count() {
        let mut app = earning_node();
        app.earnings[0].refused = 500_000_000;

        let screen = overview(&mut app);

        assert!(screen.contains("Refused"), "{screen}");
    }

    fn scheduled_node(config: &str, now: u16) -> App {
        let mut app = App::new();
        app.config_document = serde_yaml::from_str(config).ok();
        app.now_minute = now;
        app
    }

    /// "When does this flip" is the fact the SCHEDULE page exists to answer, and the
    /// one worth having without navigating: a node about to stop taking work in
    /// twenty minutes is worth knowing about before it does.
    #[test]
    fn the_schedule_panel_says_whether_it_is_open_and_when_that_changes() {
        let screen = overview(&mut scheduled_node(
            "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '08:00'\n      END: '20:00'\n  ON_CLOSE: refuse\n",
            9 * 60 + 30,
        ));

        assert!(screen.contains("OPEN"), "{screen}");
        // Readable, not "630 minutes": an operator deciding whether they have time
        // before the node closes should not be doing division.
        assert!(screen.contains("10h 30m"), "{screen}");
        assert!(screen.contains("12h a day"), "{screen}");
    }

    #[test]
    fn a_closed_node_counts_down_to_opening_instead() {
        let screen = overview(&mut scheduled_node(
            "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '08:00'\n      END: '20:00'\n  ON_CLOSE: stop\n",
            7 * 60,
        ));

        assert!(screen.contains("CLOSED"), "{screen}");
        assert!(screen.contains("Opens in"), "{screen}");
        assert!(screen.contains("1h"), "{screen}");
    }

    /// Hours that are not enforced are a different state from "open right now", and
    /// a countdown on a node with no schedule would be inventing one.
    #[test]
    fn a_node_with_no_enforced_hours_says_that_rather_than_open() {
        let screen = overview(&mut scheduled_node(
            "activity_window:\n  ENABLED: false\n",
            12 * 60,
        ));

        assert!(screen.contains("not enforced"), "{screen}");
        assert!(!screen.contains("Closes in"), "{screen}");
    }

    /// The panel reads `schedule()`, which is the draft while one is being edited --
    /// so it agrees with the SCHEDULE page rather than with disk. That is right, and
    /// it has to be labelled: a summary quietly previewing an uncommitted change
    /// would be reporting a schedule the node is not enforcing.
    #[test]
    fn an_unapplied_schedule_edit_is_shown_but_named_as_unapplied() {
        let mut app = scheduled_node(
            "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '08:00'\n      END: '20:00'\n  ON_CLOSE: refuse\n",
            9 * 60,
        );
        let mut draft = app.schedule_saved();
        draft.windows[0].end = 18 * 60;
        app.schedule_draft = Some(draft);

        let screen = overview(&mut app);

        assert!(screen.contains("unapplied edit"), "{screen}");
        assert!(screen.contains("10h a day"), "{screen}");
    }

    /// The energy source is named because it is the difference between a reading and
    /// a guess, and the two are otherwise drawn identically. A `floor` misses
    /// whatever the counter does not cover -- a discrete GPU, most of the board --
    /// and is not the machine's consumption.
    #[test]
    fn the_energy_panel_qualifies_a_partial_reading() {
        let mut app = App::new();
        app.node_energy = NodeEnergy {
            watts: Some(84.0),
            price_per_kwh: 0.21,
            currency: "EUR".to_string(),
            backend: "rapl".to_string(),
            is_floor: true,
        };

        let screen = overview(&mut app);

        assert!(screen.contains("84 W"), "{screen}");
        assert!(screen.contains("0.0176 EUR/h"), "{screen}");
        assert!(screen.contains("a floor"), "{screen}");
    }

    /// An estimate from two coefficients the operator may never have measured is
    /// drawn exactly like a measurement unless it is labelled one.
    #[test]
    fn a_modelled_wattage_is_called_an_estimate() {
        let mut app = App::new();
        app.node_energy = NodeEnergy {
            watts: Some(60.0),
            price_per_kwh: 0.0,
            currency: String::new(),
            backend: "model".to_string(),
            is_floor: false,
        };

        let screen = overview(&mut app);

        assert!(screen.contains("not measured"), "{screen}");
        // Zero is the honest default rather than a missing value: a cost from
        // somebody else's tariff is a number nobody can act on.
        assert!(screen.contains("no tariff set"), "{screen}");
    }

    #[test]
    fn an_unmeasured_node_says_unmeasured_rather_than_zero() {
        let screen = overview(&mut App::new());

        assert!(screen.contains("unmeasured"), "{screen}");
        assert!(!screen.contains("0 W"), "{screen}");
    }

    /// The panels summarise; they do not fetch. A second data path is a second thing
    /// that can be stale, and an operator comparing the front page with the EARNINGS
    /// tab has no way to tell which of the two is wrong.
    #[test]
    fn the_summaries_agree_with_the_pages_they_summarise() {
        let mut app = earning_node();
        app.config_document = serde_yaml::from_str(
            "activity_window:\n  ENABLED: true\n  WINDOWS:\n    - START: '08:00'\n      END: '20:00'\n  ON_CLOSE: refuse\n",
        )
        .ok();
        app.now_minute = 9 * 60;

        let front = overview(&mut app);

        // The same `app.earnings` the EARNINGS page reads, and the same
        // `app.schedule()` the SCHEDULE page reads -- asserted by reading the page
        // and finding the same figures rather than by trusting the call sites.
        app.tabs.select_page(Page::Earnings);
        let mut terminal = Terminal::new(TestBackend::new(150, 30)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        let earnings_page: String = (0..buffer.area.height)
            .map(|row| {
                (0..buffer.area.width)
                    .map(|column| buffer.get(column, row).symbol())
                    .collect::<String>()
            })
            .collect::<Vec<_>>()
            .join("\n");

        // The per-network figures the page shows add up to the total the front page
        // shows. Both derive from one `app.earnings`, which is the property.
        assert!(front.contains("0.2 ERG"), "{front}");
        assert!(earnings_page.contains("0.12 ERG"), "{earnings_page}");
        assert!(earnings_page.contains("0.08 ERG"), "{earnings_page}");
    }

    /// The page still fits a small terminal. Three panels where there were two is
    /// more to lay out, and OVERVIEW is the page most likely to be left open in a
    /// split pane.
    #[test]
    fn the_overview_still_renders_on_a_small_terminal() {
        for (width, height) in [(80, 24), (100, 30), (200, 50)] {
            let mut app = earning_node();
            app.tabs.select_page(Page::Overview);
            let mut terminal = Terminal::new(TestBackend::new(width, height)).unwrap();
            terminal.draw(|frame| render(&mut app, frame)).unwrap();
        }
    }
}

/// Prints the ACTION REQUIRED banner, for the PR description.
/// `cargo test -p tui banner_preview -- --ignored --nocapture`
#[cfg(test)]
mod banner_preview {
    use super::render;
    use crate::alerts::OperatorAlert;
    use crate::app::{App, Page};
    use ratatui::{backend::TestBackend, Terminal};

    #[test]
    #[ignore]
    fn preview() {
        let mut app = App::new();
        app.tabs.select_page(Page::Overview);
        app.alerts.set(vec![
            OperatorAlert {
                key: "gateway_port_firewall",
                summary: "TCP 52285 must be open in the host firewall before this node can \
                          serve. See /opt/nodo/.gateway_notice for the exact command."
                    .to_string(),
            },
            OperatorAlert {
                key: "java_missing",
                summary: "Java is not installed, so this node cannot settle payments or \
                          publish reputation. Install it with `sudo /bin/bash \
                          /opt/nodo/bash/install_java.sh /opt/nodo`."
                    .to_string(),
            },
        ]);
        let mut terminal = Terminal::new(TestBackend::new(116, 12)).unwrap();
        terminal.draw(|frame| render(&mut app, frame)).unwrap();
        let buffer = terminal.backend().buffer().clone();
        for row in 0..9 {
            let line: String = (0..buffer.area.width)
                .map(|column| buffer.get(column, row).symbol())
                .collect();
            println!("{}", line.trim_end());
        }
    }
}

fn draw_payment_systems(frame: &mut Frame, app: &mut App, area: Rect) {
    let columns = Layout::horizontal([Constraint::Percentage(50), Constraint::Percentage(50)]).split(area);
    app.payment_rate_areas.clear();
    for (index, (ledger, key, unit, shortcut)) in [
        ("ergo", "MU_PER_NANOERG", "nanoERG", "g"),
        ("bitcoin", "MU_PER_SATOSHI", "satoshi", "b"),
    ].iter().enumerate() {
        let block = Block::default().borders(Borders::ALL).title(format!(" {} • {} edit ratio ", ledger.to_uppercase(), shortcut));
        let inner = block.inner(columns[index]);
        let rate = app.config_document.as_ref().and_then(|d| d.get("ledgers"))
            .and_then(|d| d.get(*ledger)).and_then(|d| d.get("payments")).and_then(|d| d.get(*key))
            .map(|v| serde_yaml::to_string(v).unwrap_or_default().trim().to_string())
            .unwrap_or_else(|| if *ledger == "ergo" { "1".into() } else { "not set".into() });
        let mut lines = vec![Line::from(format!("{rate} MU / {unit} • click to edit"))];
        app.payment_rate_areas.push((ledger.to_string(), Rect::new(inner.x, inner.y, inner.width, inner.height.min(1))));
        let report = app.payment_report.get("ledgers").and_then(|v| v.as_array())
            .and_then(|rows| rows.iter().find(|row| row["ledger"].as_str() == Some(*ledger)));
        if let Some(report) = report {
            let text = |key: &str| report[key].as_str().unwrap_or("").to_string();
            lines.push(Line::from(if report["offered"].as_bool() == Some(true) { "Available".into() } else { text("unavailable_reason") }));
            lines.push(Line::from(format!("Address: {}", text("address"))));
            let error = text("history_error");
            if !error.is_empty() { lines.push(Line::from(format!("History unavailable: {error}"))); }
            else if let Some(txs) = report["transactions"].as_array() {
                if txs.is_empty() { lines.push(Line::from("No recent transactions")); }
                for tx in txs.iter().take(3) {
                    lines.push(Line::from(format!("{} {} • {} confirmations", tx["direction"].as_str().unwrap_or("?"), tx["amount"].as_str().unwrap_or("?"), tx["confirmations"])));
                    lines.push(Line::from(tx["id"].as_str().unwrap_or("").to_string()));
                }
            }
        } else { lines.push(Line::from("Loading payment systems…")); }
        if !app.payment_error.is_empty() { lines.push(Line::from(format!("History stale/unavailable: {}", app.payment_error))); }
        frame.render_widget(Paragraph::new(lines).block(block), columns[index]);
    }
}

#[cfg(test)]
mod payment_panel_regressions {
    use super::*;
    use ratatui::{backend::TestBackend, Terminal};

    #[test]
    fn both_ledgers_render_and_clicks_edit_their_actual_config_keys() {
        let mut app = App::new();
        app.tabs.index = Page::ALL.iter().position(|p| *p == Page::Pricing).unwrap();
        app.payment_report = serde_json::json!({"ledgers": [
            {"ledger":"ergo", "offered":true, "address":"wallet", "transactions":[
                {"id":"real-tx", "direction":"in", "amount":"2 ERG", "confirmations":4}
            ]},
            {"ledger":"bitcoin", "offered":false, "unavailable_reason":"Bitcoin not configured"}
        ]});
        let mut terminal = Terminal::new(TestBackend::new(120, 40)).unwrap();
        terminal.draw(|f| draw_pricing(f, &mut app, f.size())).unwrap();
        let buffer = terminal.backend().buffer();
        let text: String = buffer.content.iter().map(|c| c.symbol()).collect();
        for expected in ["ERGO", "BITCOIN", "real-tx", "Bitcoin not configured", "MU / satoshi"] {
            assert!(text.contains(expected), "missing {expected}");
        }
        for (ledger, area) in app.payment_rate_areas.clone() {
            app.click_at(area.x, area.y);
            assert_eq!(app.input_mode, crate::app::InputMode::EditConfig);
            assert!(app.input_title.contains(&format!("ledgers.{ledger}.payments.MU_PER_")));
            app.close_input();
        }
    }
}
