//! `probe-check`: the test of the probe (REASON 2.10, rule 3.11 of
//! `contract/descriptors/REASON.md`) as a program. See the README of the crate.
//!
//! The crate does not depend on nodo or on other crates.

pub mod artifact;
pub mod blake2b;
pub mod check;
pub mod formal;
pub mod report;
pub mod schema;
pub mod stone;
pub mod store;
