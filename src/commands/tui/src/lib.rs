/// What the node needs its operator to *do*: the gateway port's firewall rule and
/// a missing Java runtime, surfaced where an operator actually looks.
pub mod alerts;

/// Colour themes. Every colour `ui` draws comes from here; the default matches the
/// Ubuntu terminal this node is overwhelmingly installed from.
pub mod theme;

/// The POLICIES page: policy levers and profiles.
pub mod cell;

/// The SCHEDULE page: the hours this node works, and the arithmetic of a window that
/// runs through midnight.
pub mod schedule;

/// The ENERGY page: what the machine costs to run, and where that figure may come
/// from (issue #395).
pub mod energy;

/// The LEDGER page: balance statements of the node's accounts (`nodo statement`).
pub mod ledger;

/// The RECEIPTS page: execution receipts of delegated instances and the faults of
/// statements (`nodo receipt hops`, `nodo statement faults`).
pub mod receipts;
/// The CLAIMS page: the claims of synonym and of subset between descriptors.
pub mod claims;

/// The PEERS page: other nodes this one has introduced itself to or heard from.
pub mod peers;

/// What each peer announced it can run, and the optimistic sum of it (issue #455).
pub mod peer_resources;

/// The CLIENTS page: who this node's own gateway has issued a client_id to.
pub mod clients;

/// The TUNNELS page: the `nodo tunnel` processes running on this host.
pub mod tunnels;

/// The DEAD page: instances that were killed or died, with the logs the node saved.
pub mod dead;

/// The PACKS page: the `nodo pack` runs on this host, current and recent.
pub mod packs;

/// The CHAT page: free-text conversations with peer operators (issue #431).
pub mod chat;

/// Right-click menus: an element's actions, as the keys that already do them.
pub mod context_menu;

/// The env vars a service asks for, filled in before `nodo execute`.
pub mod env_form;

/// The DOCS page: the installation's `docs/` folder, indexed and rendered.
pub mod docs;

/// The data of the OFFER page (issue #700), with no screen: what `nodo offer --json`
/// says the node uses, the descriptors and the messages of `contract/`, joined by id.
pub mod contract_model;

/// A document of the contract, read in chunks.
pub mod document;

/// The OFFER page (issue #700): what the node exposes and accepts.
pub mod offer;

/// The data of the message view of SERVICES (issue #701), with no screen: the JSON of
/// `nodo inspect <service> --message --json` as a tree that follows `celaut.proto`.
pub mod service_message;

/// The message view of SERVICES (issue #701): the whole `Service` message, field by field.
pub mod message_view;

/// The first-run profile deck: a character, a colour scheme and attribute bars for
/// each profile (docs/proposals/profile-deck.md).
pub mod profile_deck;

/// Drawing the profile deck and the geometry of its click zones.
pub mod profile_deck_ui;

/// Application.
pub mod app;

/// Terminal events handler.
pub mod event;

/// Fitting pages, tables and popups to the terminal's size (issue #453).
pub mod layout_util;

/// Widget renderer.
pub mod ui;

/// Terminal user interface.
pub mod tui;

/// Event handler.
pub mod handler;

/// Every page and popup drawn at a grid of terminal sizes (issue #453).
#[cfg(test)]
mod responsive_sweep;
