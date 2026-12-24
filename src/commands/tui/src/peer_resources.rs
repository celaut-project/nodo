//! What each peer announced it can run, per architecture, and the sum of it all
//! (issue #455).
//!
//! A peer's `Peer.resources` (#459) is one `ArchitectureResources` per architecture
//! it can boot: the most one instance of that architecture could be granted there --
//! cores as a CFS pair, memory, disk -- plus its measured per-core `benchmark`
//! scores. The node keeps the signed announcement verbatim in `peer.advertisement`,
//! and the TUI already decodes that blob for the reputation proofs, so this reads the
//! same bytes in the same pass rather than asking for anything new.
//!
//! The Overview total is an OPTIMISTIC UPPER BOUND, never availability:
//!
//! * it is each peer's announced ceiling summed, per architecture -- cores on amd64
//!   and cores on arm64 are different things, so they are never added together;
//! * a ceiling is what the machine *has*, not what is free on it right now, and one
//!   instance per peer is assumed to be able to take all of it;
//! * benchmark scores are not summed or maxed into it: they are per-core rates, and
//!   "N cores, best score X" would read as N cores each at X, which no peer said.
//!   They are shown per peer, in its detail card, where they mean what they say;
//! * this node's own *announcement* is in it -- what `nodo resources --json` reports,
//!   the same `Peer.resources` this node signs for its peers -- so the total is what
//!   the node can reach, itself included. An announcement beside announcements: the
//!   live machine is still HOST CAPACITY's, and is never added to them.

use crate::app::protos;
use std::collections::BTreeMap;

/// The descriptors of the quantities, read from the repository at build time. Two
/// quantities are the same resource only if their `formal` parts are the same
/// (`contract/descriptors/quantities/`), the same rule `src/utils/quantities.py` applies.
const CPU_DESCRIPTOR: &str = include_str!("../../../../contract/descriptors/quantities/resources/cpu.descriptor");
const MEMORY_DESCRIPTOR: &str = include_str!("../../../../contract/descriptors/quantities/resources/memory.descriptor");
const DISK_DESCRIPTOR: &str = include_str!("../../../../contract/descriptors/quantities/resources/disk.descriptor");
const BENCHMARK_DESCRIPTORS: [&str; 6] = [
    include_str!("../../../../contract/descriptors/quantities/benchmarks/float-ops.descriptor"),
    include_str!("../../../../contract/descriptors/quantities/benchmarks/int-ops.descriptor"),
    include_str!("../../../../contract/descriptors/quantities/benchmarks/memory-bandwidth-1gib.descriptor"),
    include_str!("../../../../contract/descriptors/quantities/benchmarks/memory-bandwidth-256mib.descriptor"),
    include_str!("../../../../contract/descriptors/quantities/benchmarks/memory-bandwidth-64mib.descriptor"),
    include_str!("../../../../contract/descriptors/quantities/benchmarks/sha256-hashes.descriptor"),
];

/// The formal of a descriptor file: the bytes after the line `=== formal`, without the
/// last newline (`src/utils/descriptor_file.py`).
pub(crate) fn formal_of(descriptor: &str) -> &[u8] {
    const MARKER: &str = "\n=== formal\n";
    let formal = descriptor.split_once(MARKER).map_or("", |(_, formal)| formal);
    formal.strip_suffix('\n').unwrap_or(formal).as_bytes()
}

/// The key that the node uses for a benchmark: the tag of its descriptor that ends in
/// `_per_sec` (`src/utils/quantities.py`).
fn benchmark_key(descriptor: &str) -> Option<&str> {
    let tags = descriptor.lines().next()?.strip_prefix("tags:")?;
    tags.split(',').map(str::trim).find(|tag| tag.ends_with("_per_sec"))
}

/// True if the formal of a descriptor on the wire is the formal of a descriptor file. The
/// wire formal is a list of parts (`Descriptor.Part`). The file formal gives the same list: its
/// ids are the places of the references. The two lists must have the same length. A text
/// part must be equal to a text part. A reference part must stand where the file has an id.
///
/// This check does not compare the descriptor that a reference names. The TUI has not the
/// files of those descriptors, and only the node that owns the peer can validate the
/// bibliography. The text and the places of the references must be equal.
pub(crate) fn wire_matches(wire: &[protos::descriptor::Part], formal: &[u8]) -> bool {
    use crate::contract_model::{formal_parts, AuthoringPart};
    use protos::descriptor::part::Part;
    let file = formal_parts(formal);
    wire.len() == file.len()
        && wire.iter().zip(&file).all(|(w, f)| match (&w.part, f) {
            (Some(Part::Text(bytes)), AuthoringPart::Text(text)) => bytes == text,
            (Some(Part::Ref(_)), AuthoringPart::Id(_)) => true,
            _ => false,
        })
}

/// The value of the first quantity with this formal, if it states one.
fn value_of(list: &[protos::Quantity], formal: &[u8]) -> Option<u64> {
    list.iter()
        .find(|quantity| quantity.descriptor.as_ref().is_some_and(|d| wire_matches(&d.parts, formal)))
        .and_then(|quantity| quantity.value)
}

/// The `Peer` of a stored advertisement: a serialized `Signed` whose body holds the
/// `Peer` as its content (`src/utils/peer_gossip.py::peer_of_advertisement`). The
/// signature was verified when the node stored it; the TUI only reads.
pub fn peer_of_advertisement(bytes: &[u8]) -> Result<protos::Peer, prost::DecodeError> {
    use prost::Message;
    let signed = protos::Signed::decode(bytes)?;
    let body = protos::signed::Body::decode(signed.body.as_slice())?;
    protos::Peer::decode(body.content.as_slice())
}

/// The files of the architectures that a node announces, with the canonical tag that the
/// node uses for each (`ANNOUNCED_FORMALS` of `src/utils/architecture_match.py`).
const ARCHITECTURES: [(&str, &str); 3] = [
    ("linux/amd64", include_str!("../../../../contract/descriptors/architectures/linux-amd64.descriptor")),
    ("linux/arm64", include_str!("../../../../contract/descriptors/architectures/linux-arm64.descriptor")),
    ("linux/arm64", include_str!("../../../../contract/descriptors/architectures/linux-arm64-any-page.descriptor")),
];

/// The label of the row of an announced architecture: the canonical tag of the file whose
/// formal it has. It only groups what a peer announced in a card. An architecture that no
/// file has keeps its own row, named by the first characters of the hash of its parts, so
/// it is still shown and summed only with itself. No parts reads as `unspecified`.
pub fn canonical_arch(architecture: Option<&protos::Descriptor>) -> String {
    use prost::Message;
    let Some(descriptor) = architecture.filter(|descriptor| !descriptor.parts.is_empty()) else {
        return "unspecified".to_string();
    };
    if let Some((canonical, _)) = ARCHITECTURES
        .iter()
        .find(|(_, file)| wire_matches(&descriptor.parts, formal_of(file)))
    {
        return canonical.to_string();
    }
    let digest = crate::contract_model::blake2b_256(&descriptor.encode_to_vec());
    format!("unknown {}", &digest[..8])
}

/// `linux/amd64` as `amd64`: the OS prefix is the same on every architecture nodo
/// boots, and a narrow card has no room to repeat it.
pub fn short_arch(arch: &str) -> &str {
    arch.strip_prefix("linux/").unwrap_or(arch)
}

/// One architecture a peer announced, read off its `ArchitectureResources`.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct ArchOffer {
    /// Canonical tag (see [`canonical_arch`]).
    pub arch: String,
    /// `cpu_quota / cpu_period` in thousandths of a core, so the total is integer
    /// arithmetic and two halves sum to exactly one. `None` when the quota is missing
    /// or 0 -- "not stated", never 0 cores. A missing period is the default period.
    pub millicores: Option<u64>,
    pub mem_bytes: Option<u64>,
    pub disk_bytes: Option<u64>,
    /// Measured per-core scores, by key, in the order the peer sent them. Entries
    /// with no value are dropped: they say nothing.
    pub benchmark: Vec<(String, u64)>,
}

impl ArchOffer {
    /// Whether the peer left any of cores, memory or disk unstated for this
    /// architecture. Such a limit adds nothing to the total, which therefore
    /// understates that column -- worth saying beside the figure.
    pub fn is_partial(&self) -> bool {
        self.millicores.is_none() || self.mem_bytes.is_none() || self.disk_bytes.is_none()
    }
}

/// What a peer's stored announcement says about its resources.
#[derive(Debug, Clone, PartialEq, Default)]
pub enum Announced {
    /// No announcement stored, or one with no `resources` -- a node that predates
    /// #459, or one choosing not to say. Contributes nothing, and is counted.
    #[default]
    Undeclared,
    /// The stored bytes are not a `Peer` this build can decode.
    Unreadable,
    Declared(Vec<ArchOffer>),
}

/// The CFS period the kernel uses when a Sysresources gives a quota but no period
/// (Sysresources.cpu_period in celaut.proto).
const DEFAULT_CPU_PERIOD_US: u64 = 100_000;

/// `cpu_quota / cpu_period` in millicores, or `None` when the quota is absent or zero.
/// An absent or zero period is the default period. u128 inside, so a hostile quota
/// near `u64::MAX` cannot overflow the multiplication; the result saturates rather
/// than wraps.
pub fn millicores(period: Option<u64>, quota: Option<u64>) -> Option<u64> {
    let period = period.filter(|period| *period > 0).unwrap_or(DEFAULT_CPU_PERIOD_US);
    match quota {
        Some(quota) if quota > 0 => {
            let milli = (quota as u128 * 1000) / period as u128;
            Some(u64::try_from(milli).unwrap_or(u64::MAX))
        }
        _ => None,
    }
}

/// An absent value and an explicit 0 both mean "not stated" for a limit.
fn stated(value: Option<u64>) -> Option<u64> {
    value.filter(|value| *value > 0)
}

/// The resources a decoded `Peer` announced.
pub fn announced_resources(peer: &protos::Peer) -> Announced {
    if peer.resources.is_empty() {
        return Announced::Undeclared;
    }
    let mut offers: Vec<ArchOffer> = Vec::new();
    for entry in &peer.resources {
        let arch = canonical_arch(entry.architecture.as_ref());
        // One row per architecture: a peer that (wrongly) lists one twice under two
        // aliases does not get to count its machine twice. The first entry wins.
        if offers.iter().any(|offer| offer.arch == arch) {
            continue;
        }
        offers.push(ArchOffer {
            arch,
            // The CPU formal is thousandths of a core: the value is already millicores.
            millicores: stated(value_of(&entry.resources, formal_of(CPU_DESCRIPTOR))),
            mem_bytes: stated(value_of(&entry.resources, formal_of(MEMORY_DESCRIPTOR))),
            disk_bytes: stated(value_of(&entry.resources, formal_of(DISK_DESCRIPTOR))),
            // A score that this build does not know is kept by the node and not used
            // here; a score with no value says nothing.
            benchmark: entry
                .benchmarks
                .iter()
                .filter_map(|quantity| {
                    let formal = quantity.descriptor.as_ref()?.parts.as_slice();
                    let key = BENCHMARK_DESCRIPTORS
                        .iter()
                        .find(|descriptor| wire_matches(formal, formal_of(descriptor)))
                        .and_then(|descriptor| benchmark_key(descriptor))?;
                    Some((key.to_string(), quantity.value?))
                })
                .collect(),
        });
    }
    Announced::Declared(offers)
}

/// What an already-decoded `peer.advertisement` says. NULL (`None`) is a peer we
/// hold no announcement for, which says nothing -- undeclared, not unreadable.
pub fn from_decoded(decoded: Option<&Result<protos::Peer, prost::DecodeError>>) -> Announced {
    match decoded {
        None => Announced::Undeclared,
        Some(Ok(peer)) => announced_resources(peer),
        Some(Err(_)) => Announced::Unreadable,
    }
}

/// [`from_decoded`] straight from a `peer.advertisement` blob (a serialized `Signed`).
pub fn decode_advertisement(bytes: Option<&[u8]>) -> Announced {
    from_decoded(bytes.map(peer_of_advertisement).as_ref())
}

/// This node's own announcement, as `nodo resources --json` last reported it.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct OwnResources {
    /// `None` until the first report lands.
    pub announced: Option<Announced>,
    /// Why the last read failed; the previous announcement, if any, stays.
    pub error: String,
}

/// The report line of `nodo resources --json`: `{"peer": "<base64 Peer>"}`, the
/// serialized `Peer` carrying only `resources`. It is a bare `Peer`, not a `Signed`: the
/// command signs nothing. `{"error": ...}` is the command's own failure.
pub fn parse_own_resources(line: &str) -> Result<Announced, String> {
    use base64::Engine;
    let report: serde_json::Value =
        serde_json::from_str(line).map_err(|error| format!("Unreadable resources report: {error}"))?;
    if let Some(error) = report.get("error").and_then(|error| error.as_str()) {
        return Err(error.to_string());
    }
    let encoded = report
        .get("peer")
        .and_then(|peer| peer.as_str())
        .ok_or_else(|| "Resources report has no announcement".to_string())?;
    let bytes = base64::engine::general_purpose::STANDARD
        .decode(encoded)
        .map_err(|error| format!("Unreadable resources report: {error}"))?;
    use prost::Message;
    Ok(from_decoded(Some(&protos::Peer::decode(bytes.as_slice()))))
}

/// One architecture's row of the total.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct ArchTotal {
    /// Nodes that announced this architecture at all: peers, plus this node when
    /// its own announcement is in the total.
    pub peers: usize,
    pub millicores: u64,
    pub mem_bytes: u64,
    pub disk_bytes: u64,
    /// Of `peers`, how many left cores, memory or disk unstated (see
    /// [`ArchOffer::is_partial`]).
    pub partial: usize,
}

/// The optimistic upper bound on what this node could reach through its peers.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct PotentialResources {
    /// Per canonical architecture, in tag order so the card does not reshuffle.
    pub per_arch: BTreeMap<String, ArchTotal>,
    /// Peers only; this node is [`PotentialResources::own_included`].
    pub declared: usize,
    pub undeclared: usize,
    pub unreadable: usize,
    /// Whether this node's own announced ceilings are in `per_arch`.
    pub own_included: bool,
}

impl PotentialResources {
    pub fn peers(&self) -> usize {
        self.declared + self.undeclared + self.unreadable
    }
}

/// Sum every peer's announced ceilings, per architecture. Saturating: a sum of
/// announcements is a sum of claims, and one absurd claim must not wrap the total
/// round to a small, believable number.
pub fn aggregate<'a>(announcements: impl IntoIterator<Item = &'a Announced>) -> PotentialResources {
    let mut total = PotentialResources::default();
    for announced in announcements {
        match announced {
            Announced::Undeclared => total.undeclared += 1,
            Announced::Unreadable => total.unreadable += 1,
            Announced::Declared(offers) => {
                total.declared += 1;
                add_offers(&mut total, offers);
            }
        }
    }
    total
}

/// [`aggregate`] with this node's own announcement added in, when it declared one:
/// what this node can reach, itself included. Its own silence is not a peer's, so it
/// is never counted as undeclared or unreadable -- the card says it is missing instead.
pub fn aggregate_with_own<'a>(
    own: Option<&Announced>,
    peers: impl IntoIterator<Item = &'a Announced>,
) -> PotentialResources {
    let mut total = aggregate(peers);
    if let Some(Announced::Declared(offers)) = own {
        add_offers(&mut total, offers);
        total.own_included = true;
    }
    total
}

fn add_offers(total: &mut PotentialResources, offers: &[ArchOffer]) {
    for offer in offers {
        let row = total.per_arch.entry(offer.arch.clone()).or_default();
        row.peers += 1;
        row.millicores = row.millicores.saturating_add(offer.millicores.unwrap_or(0));
        row.mem_bytes = row.mem_bytes.saturating_add(offer.mem_bytes.unwrap_or(0));
        row.disk_bytes = row.disk_bytes.saturating_add(offer.disk_bytes.unwrap_or(0));
        if offer.is_partial() {
            row.partial += 1;
        }
    }
}

/// Millicores as cores: `12`, `2.5`, `0.25`. Never rounds a fraction up to a whole
/// core, and drops the trailing zeros a quota of exactly N cores would print.
pub fn format_cores(millicores: u64) -> String {
    let whole = millicores / 1000;
    let fraction = millicores % 1000;
    if fraction == 0 {
        return whole.to_string();
    }
    let digits = format!("{fraction:03}");
    format!("{whole}.{}", digits.trim_end_matches('0'))
}

/// A benchmark score for reading: `1.2M int ops/s`, `8.4 GiB/s @ 64 MiB`. A key this
/// build does not know is shown as it is, never hidden -- the peer said it.
pub fn format_benchmark(key: &str, value: u64) -> (String, String) {
    if let Some(set) = key
        .strip_prefix("mem_bandwidth_")
        .and_then(|rest| rest.strip_suffix("_bytes_per_sec"))
    {
        return (
            format!("mem bw @ {}", working_set_label(set)),
            format!("{}/s", crate::app::format_bytes(value)),
        );
    }
    let label = match key {
        "int_ops_per_sec" => "int ops/s",
        "flt_ops_per_sec" => "float ops/s",
        "sha256_hashes_per_sec" => "sha256/s",
        other => return (other.to_string(), value.to_string()),
    };
    (label.to_string(), format_count(value))
}

/// `64mib` as `64 MiB`; anything else unchanged.
fn working_set_label(set: &str) -> String {
    for (suffix, unit) in [("kib", "KiB"), ("mib", "MiB"), ("gib", "GiB")] {
        if let Some(number) = set.strip_suffix(suffix) {
            if !number.is_empty() && number.chars().all(|c| c.is_ascii_digit()) {
                return format!("{number} {unit}");
            }
        }
    }
    set.to_string()
}

/// A count in SI steps: `950`, `12.3k`, `4.5M`, `1.2G`.
fn format_count(value: u64) -> String {
    const UNITS: [&str; 5] = ["", "k", "M", "G", "T"];
    let mut scaled = value as f64;
    let mut unit = 0;
    while scaled >= 1000.0 && unit < UNITS.len() - 1 {
        scaled /= 1000.0;
        unit += 1;
    }
    if unit == 0 {
        value.to_string()
    } else {
        format!("{scaled:.1}{}", UNITS[unit])
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use prost::Message;

    /// The resources and the scores of one architecture, as the contract sends them: lists
    /// of `Quantity`, each named by the formal of a descriptor.
    #[derive(Default)]
    pub(crate) struct Sys {
        pub(crate) resources: Vec<protos::Quantity>,
        pub(crate) benchmarks: Vec<protos::Quantity>,
    }

    /// The formal parts that a writer puts on the wire for the formal of a file: each text
    /// stays text, and each id is a reference. The tests have no bibliography, so each
    /// reference has the index of its id in the formal.
    pub(crate) fn wire_formal(formal: &[u8]) -> Vec<protos::descriptor::Part> {
        use crate::contract_model::{formal_parts, AuthoringPart};
        use protos::descriptor::part::Part;
        let mut ids: Vec<String> = Vec::new();
        formal_parts(formal)
            .into_iter()
            .map(|part| protos::descriptor::Part {
                part: Some(match part {
                    AuthoringPart::Text(bytes) => Part::Text(bytes),
                    AuthoringPart::Id(id) => {
                        let at = ids.iter().position(|known| *known == id).unwrap_or(ids.len());
                        if at == ids.len() {
                            ids.push(id);
                        }
                        Part::Ref(at as u32)
                    }
                }),
            })
            .collect()
    }

    pub(crate) fn quantity(descriptor: &str, value: Option<u64>) -> protos::Quantity {
        protos::Quantity {
            descriptor: Some(protos::Descriptor {
                parts: wire_formal(formal_of(descriptor)),
            }),
            value,
        }
    }

    /// The architecture that `tags[0]` names: the file of the contract for `amd64`,
    /// `arm64` and their aliases, else a text of its own. No tags: no architecture.
    pub(crate) fn architecture(tags: &[&str]) -> Option<protos::Descriptor> {
        let tag = tags.first()?.to_lowercase();
        let canonical = match tag.as_str() {
            "linux/amd64" | "amd64" | "x86_64" => "linux/amd64",
            "linux/arm64" | "arm64" | "arm_64" | "aarch64" => "linux/arm64",
            _ => "",
        };
        let formal = match ARCHITECTURES.iter().find(|(name, _)| *name == canonical) {
            Some((_, file)) => formal_of(file).to_vec(),
            None => format!("name={tag}").into_bytes(),
        };
        Some(protos::Descriptor { parts: wire_formal(&formal) })
    }

    pub(crate) fn entry(tags: &[&str], sys: Sys) -> protos::ArchitectureResources {
        protos::ArchitectureResources {
            architecture: architecture(tags),
            resources: sys.resources,
            benchmarks: sys.benchmarks,
            facts: Vec::new(),
        }
    }

    /// `cores` whole cores: the formal of the CPU is thousandths of a core.
    pub(crate) fn sys(cores: u64, mem: u64, disk: u64) -> Sys {
        Sys {
            resources: vec![
                quantity(CPU_DESCRIPTOR, Some(cores * 1000)),
                quantity(MEMORY_DESCRIPTOR, Some(mem)),
                quantity(DISK_DESCRIPTOR, Some(disk)),
            ],
            benchmarks: Vec::new(),
        }
    }

    fn peer_with(resources: Vec<protos::ArchitectureResources>) -> protos::Peer {
        protos::Peer { resources, ..Default::default() }
    }

    /// A stored advertisement: a `Signed` whose body holds the `Peer`. The TUI does not
    /// verify the signature, so the fixture leaves it empty.
    pub(crate) fn advertisement(resources: Vec<protos::ArchitectureResources>) -> Vec<u8> {
        let body = protos::signed::Body {
            content: peer_with(resources).encode_to_vec(),
            ..Default::default()
        };
        protos::Signed { body: body.encode_to_vec(), signature: Vec::new() }.encode_to_vec()
    }

    const GIB: u64 = 1 << 30;

    #[test]
    fn an_architecture_is_grouped_by_the_file_that_has_its_formal() {
        let of = |tags: &[&str]| canonical_arch(architecture(tags).as_ref());
        assert_eq!(of(&["linux/amd64"]), "linux/amd64");
        assert_eq!(of(&["aarch64"]), "linux/arm64");
        let any_page = protos::Descriptor { parts: wire_formal(formal_of(ARCHITECTURES[2].1)) };
        assert_eq!(canonical_arch(Some(&any_page)), "linux/arm64");
        assert!(of(&["riscv64"]).starts_with("unknown "));
        assert_ne!(of(&["riscv64"]), of(&["sparc"]));
        assert_eq!(of(&[]), "unspecified");
        assert_eq!(canonical_arch(Some(&protos::Descriptor::default())), "unspecified");
        assert_eq!(short_arch("linux/arm64"), "arm64");
        assert_eq!(short_arch("riscv64"), "riscv64");
    }

    #[test]
    fn cores_come_from_the_cfs_pair_without_overflow() {
        assert_eq!(millicores(Some(100_000), Some(400_000)), Some(4000));
        assert_eq!(millicores(Some(100_000), Some(50_000)), Some(500));
        assert_eq!(millicores(Some(3), Some(1)), Some(333));
        // Either half missing or zero is "not stated", not zero cores.
        // No period is the default period, 100000 microseconds.
        assert_eq!(millicores(None, Some(100_000)), Some(1000));
        assert_eq!(millicores(Some(100_000), None), None);
        assert_eq!(millicores(Some(0), Some(200_000)), Some(2000));
        assert_eq!(millicores(Some(100_000), Some(0)), None);
        // quota * 1000 overflows u64; the u128 path does not, and the result saturates.
        assert_eq!(millicores(Some(1), Some(u64::MAX)), Some(u64::MAX));
        assert_eq!(millicores(Some(u64::MAX), Some(u64::MAX)), Some(1000));
    }

    #[test]
    fn cores_print_without_rounding_up() {
        assert_eq!(format_cores(12_000), "12");
        assert_eq!(format_cores(2_500), "2.5");
        assert_eq!(format_cores(250), "0.25");
        assert_eq!(format_cores(333), "0.333");
        assert_eq!(format_cores(0), "0");
    }

    #[test]
    fn decoding_tells_undeclared_from_unreadable() {
        assert_eq!(decode_advertisement(None), Announced::Undeclared);
        // An empty blob is a valid, empty `Peer`: it says nothing.
        assert_eq!(decode_advertisement(Some(&[])), Announced::Undeclared);
        assert_eq!(
            decode_advertisement(Some(&advertisement(Vec::new()))),
            Announced::Undeclared
        );
        assert_eq!(decode_advertisement(Some(&[0xff, 0xff, 0xff])), Announced::Unreadable);
        let declared = decode_advertisement(Some(&advertisement(vec![entry(
            &["linux/amd64", "x86_64"],
            Sys {
                benchmarks: vec![
                    quantity(BENCHMARK_DESCRIPTORS[1], Some(500_000)),
                    quantity(BENCHMARK_DESCRIPTORS[0], None),
                ],
                ..sys(4, 8 * GIB, 100 * GIB)
            },
        )])));
        assert_eq!(
            declared,
            Announced::Declared(vec![ArchOffer {
                arch: "linux/amd64".into(),
                millicores: Some(4000),
                mem_bytes: Some(8 * GIB),
                disk_bytes: Some(100 * GIB),
                benchmark: vec![("int_ops_per_sec".into(), 500_000)],
            }])
        );
    }

    #[test]
    fn a_repeated_architecture_counts_once_per_peer() {
        let announced = decode_advertisement(Some(&advertisement(vec![
            entry(&["linux/amd64"], sys(4, GIB, GIB)),
            entry(&["x86_64"], sys(64, GIB, GIB)),
        ])));
        let Announced::Declared(offers) = announced else { panic!("declared") };
        assert_eq!(offers.len(), 1);
        assert_eq!(offers[0].millicores, Some(4000));
    }

    #[test]
    fn totals_are_per_architecture_and_count_the_silent() {
        let ads = [
            decode_advertisement(Some(&advertisement(vec![
                entry(&["linux/amd64"], sys(8, 16 * GIB, 500 * GIB)),
                entry(&["linux/arm64"], sys(2, 4 * GIB, 50 * GIB)),
            ]))),
            decode_advertisement(Some(&advertisement(vec![entry(&["x86_64"], sys(4, 32 * GIB, GIB))]))),
            decode_advertisement(Some(&advertisement(vec![entry(
                &["aarch64"],
                // Only cores stated: memory and disk add nothing, and it is flagged.
                Sys { resources: vec![quantity(CPU_DESCRIPTOR, Some(1500))], benchmarks: Vec::new() },
            )]))),
            decode_advertisement(None),
            decode_advertisement(Some(&advertisement(Vec::new()))),
            decode_advertisement(Some(b"\xff\xff")),
        ];
        let total = aggregate(&ads);
        assert_eq!((total.declared, total.undeclared, total.unreadable), (3, 2, 1));
        assert_eq!(total.peers(), 6);
        // amd64 cores never add to arm64 cores.
        assert_eq!(
            total.per_arch["linux/amd64"],
            ArchTotal { peers: 2, millicores: 12_000, mem_bytes: 48 * GIB, disk_bytes: 501 * GIB, partial: 0 }
        );
        assert_eq!(
            total.per_arch["linux/arm64"],
            ArchTotal { peers: 2, millicores: 3_500, mem_bytes: 4 * GIB, disk_bytes: 50 * GIB, partial: 1 }
        );
        assert_eq!(total.per_arch.len(), 2);
    }

    #[test]
    fn totals_saturate_instead_of_wrapping() {
        let huge = Announced::Declared(vec![ArchOffer {
            arch: "linux/amd64".into(),
            millicores: Some(u64::MAX),
            mem_bytes: Some(u64::MAX),
            disk_bytes: Some(u64::MAX - 1),
            benchmark: Vec::new(),
        }]);
        let total = aggregate([&huge, &huge]);
        let row = &total.per_arch["linux/amd64"];
        assert_eq!((row.millicores, row.mem_bytes, row.disk_bytes), (u64::MAX, u64::MAX, u64::MAX));
    }

    #[test]
    fn this_node_adds_its_own_rows_but_is_never_a_silent_peer() {
        let peer = decode_advertisement(Some(&advertisement(vec![entry(&["linux/amd64"], sys(8, 16 * GIB, GIB))])));
        let own = decode_advertisement(Some(&advertisement(vec![
            entry(&["x86_64"], sys(4, 8 * GIB, GIB)),
            entry(&["linux/arm64"], sys(2, 4 * GIB, GIB)),
        ])));
        let total = aggregate_with_own(Some(&own), [&peer]);
        assert!(total.own_included);
        assert_eq!((total.declared, total.undeclared, total.unreadable), (1, 0, 0));
        assert_eq!(
            total.per_arch["linux/amd64"],
            ArchTotal { peers: 2, millicores: 12_000, mem_bytes: 24 * GIB, disk_bytes: 2 * GIB, partial: 0 }
        );
        assert_eq!(total.per_arch["linux/arm64"].peers, 1);

        // Not read yet, or nothing announced: the peers' total, flagged as such.
        for own in [None, Some(&Announced::Undeclared), Some(&Announced::Unreadable)] {
            let total = aggregate_with_own(own, [&peer]);
            assert!(!total.own_included);
            assert_eq!(total, aggregate([&peer]));
        }
    }

    #[test]
    fn the_own_report_is_a_bare_peer_read_like_the_stored_one() {
        use base64::Engine;
        let peer = peer_with(vec![entry(&["linux/amd64"], sys(4, GIB, GIB))]);
        let bytes = peer.encode_to_vec();
        let line = format!(
            r#"{{"peer": "{}", "read_at": 1}}"#,
            base64::engine::general_purpose::STANDARD.encode(&bytes)
        );
        assert_eq!(parse_own_resources(&line), Ok(announced_resources(&peer)));
        assert_eq!(parse_own_resources(r#"{"peer": ""}"#), Ok(Announced::Undeclared));
        assert_eq!(parse_own_resources(r#"{"error": "no psutil"}"#), Err("no psutil".to_string()));
        assert!(parse_own_resources(r#"{"peer": "%%"}"#).is_err());
        assert!(parse_own_resources("not json").is_err());
    }

    #[test]
    fn nothing_announced_is_an_empty_total() {
        let total = aggregate(std::iter::empty());
        assert_eq!(total, PotentialResources::default());
    }

    #[test]
    fn benchmarks_read_in_their_own_units() {
        assert_eq!(
            format_benchmark("int_ops_per_sec", 1_234_567),
            ("int ops/s".to_string(), "1.2M".to_string())
        );
        assert_eq!(
            format_benchmark("mem_bandwidth_64mib_bytes_per_sec", 8 * GIB),
            ("mem bw @ 64 MiB".to_string(), "8.0 GiB/s".to_string())
        );
        assert_eq!(
            format_benchmark("mem_bandwidth_1gib_bytes_per_sec", 512 << 20),
            ("mem bw @ 1 GiB".to_string(), "512.0 MiB/s".to_string())
        );
        assert_eq!(format_benchmark("sha256_hashes_per_sec", 950), ("sha256/s".to_string(), "950".to_string()));
        // An unknown key is shown verbatim, not dropped.
        assert_eq!(format_benchmark("gpu_tflops", 7), ("gpu_tflops".to_string(), "7".to_string()));
    }

    #[test]
    fn the_benchmark_keys_come_from_the_descriptors() {
        let keys: Vec<_> = BENCHMARK_DESCRIPTORS.iter().filter_map(|d| benchmark_key(d)).collect();
        assert_eq!(keys.len(), BENCHMARK_DESCRIPTORS.len());
        assert!(keys.contains(&"int_ops_per_sec"));
    }

    #[test]
    fn a_wire_formal_matches_by_parts() {
        let id = format!("{}:{}", "1".repeat(64), "2".repeat(64));
        let file = format!("class={id}\nname=x");
        let wire = wire_formal(file.as_bytes());
        assert!(wire_matches(&wire, file.as_bytes()));
        // Another text, another length, and a text where the file has an id do not match.
        assert!(!wire_matches(&wire, format!("class={id}\nname=y").as_bytes()));
        assert!(!wire_matches(&wire, format!("class={id}").as_bytes()));
        assert!(!wire_matches(&wire, b"class=\nname=x"));
        assert!(!wire_matches(&[protos::descriptor::Part { part: None }], b"k=v"));
    }

    #[test]
    fn a_quantity_with_an_unknown_formal_adds_nothing() {
        let mut sys = sys(2, GIB, GIB);
        sys.resources.push(protos::Quantity {
            descriptor: Some(protos::Descriptor { parts: wire_formal(b"class=resource\nname=unknown") }),
            value: Some(7),
        });
        let Announced::Declared(offers) =
            decode_advertisement(Some(&advertisement(vec![entry(&["linux/amd64"], sys)])))
        else {
            panic!("declared")
        };
        assert_eq!(offers[0].millicores, Some(2000));
    }
}
