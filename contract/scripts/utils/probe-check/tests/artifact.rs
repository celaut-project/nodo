//! Tests of the check of an artifact from the wire (`--artifact`).

use probe_check::artifact::{self, Kind, Part};
use std::path::PathBuf;
use std::process::Command;

fn varint(mut n: u64) -> Vec<u8> {
    let mut out = Vec::new();
    loop {
        let b = (n & 0x7f) as u8;
        n >>= 7;
        if n == 0 {
            out.push(b);
            return out;
        }
        out.push(b | 0x80);
    }
}

fn len_field(number: u64, payload: &[u8]) -> Vec<u8> {
    let mut out = varint(number << 3 | 2);
    out.extend(varint(payload.len() as u64));
    out.extend(payload);
    out
}

fn text(b: &[u8]) -> Vec<u8> {
    len_field(1, &len_field(1, b))
}
fn reference(n: u64) -> Vec<u8> {
    let mut p = varint(2 << 3);
    p.extend(varint(n));
    len_field(1, &p)
}
/// A descriptor with the given parts (already encoded as field 1).
fn descriptor(parts: &[Vec<u8>]) -> Vec<u8> {
    parts.concat()
}
fn service(bib: &[Vec<u8>]) -> Vec<u8> {
    let mut out = len_field(1, b"other field");
    for b in bib {
        out.extend(len_field(8, b));
    }
    out
}

fn kinds(data: &[u8], kind: Kind) -> Vec<(&'static str, String)> {
    let bib = artifact::read(data, kind).unwrap();
    artifact::check("t", &bib)
        .alerts
        .into_iter()
        .map(|a| (a.kind, a.descriptor))
        .collect()
}

#[test]
fn a_good_service_has_no_alert() {
    let leaf = descriptor(&[text(b"leaf")]);
    let top = descriptor(&[text(b"a="), reference(0), text(b"\nb")]);
    assert!(kinds(&service(&[leaf, top]), Kind::Service).is_empty());
}

#[test]
fn the_decoder_reads_the_parts() {
    let d = descriptor(&[text(b"x"), reference(300)]);
    let bib = artifact::from_protobuf(&service(&[d]), Kind::Service).unwrap();
    assert_eq!(bib[0].parts, vec![Part::Text(1), Part::Ref(300)]);
}

#[test]
fn normal_form_range_and_empty_part_give_alerts() {
    let d0 = descriptor(&[text(b"a"), text(b"b")]);
    let d1 = descriptor(&[text(b"")]);
    let d2 = descriptor(&[reference(9)]);
    let d3 = descriptor(&[len_field(1, b"")]);
    let got = kinds(&service(&[d0, d1, d2, d3]), Kind::Service);
    assert_eq!(
        got,
        vec![
            ("text-after-text", "bibliography[0]".to_string()),
            ("empty-text", "bibliography[1]".to_string()),
            ("ref-out-of-range", "bibliography[2]".to_string()),
            ("empty-part", "bibliography[3]".to_string()),
        ]
    );
}

#[test]
fn a_cycle_and_a_self_reference_give_alerts() {
    let a = descriptor(&[reference(1)]);
    let b = descriptor(&[reference(0)]);
    let c = descriptor(&[reference(2)]);
    let got = kinds(&service(&[a, b, c]), Kind::Service);
    assert_eq!(got.len(), 2);
    assert!(got.iter().all(|(k, _)| *k == "cycle"));
}

#[test]
fn a_shared_reference_is_not_a_cycle() {
    let leaf = descriptor(&[text(b"leaf")]);
    let a = descriptor(&[reference(2)]);
    let b = descriptor(&[reference(2), text(b"-"), reference(0)]);
    assert!(kinds(&service(&[a, b, leaf]), Kind::Service).is_empty());
}

#[test]
fn signed_body_and_payment_use_their_own_fields() {
    let bad = descriptor(&[reference(5)]);
    let body = len_field(5, &bad);
    let signed = len_field(1, &body);
    assert_eq!(kinds(&signed, Kind::Signed).len(), 1);
    assert_eq!(kinds(&body, Kind::Body).len(), 1);
    let payment = len_field(5, &bad);
    assert_eq!(kinds(&payment, Kind::Payment).len(), 1);
    // The same bytes read as a Service have no bibliography.
    assert!(kinds(&payment, Kind::Service).is_empty());
}

#[test]
fn a_cut_message_is_an_error() {
    let mut s = service(&[descriptor(&[text(b"abc")])]);
    s.pop();
    assert!(artifact::read(&s, Kind::Service).is_err());
}

#[test]
fn json_reads_the_same_shape() {
    let j = br#" {"bibliography":[{"parts":[{"text":"a\u00e9\n"},{"ref":1}]},{"parts":[{"text":"z"}]},{"parts":[{"ref":0},{"ref":7}]}]} "#;
    let bib = artifact::read(j, Kind::Service).unwrap();
    assert_eq!(bib[0].parts[0], Part::Text("a\u{e9}\n".len() as u64));
    let r = artifact::check("j", &bib);
    assert_eq!(r.alerts.len(), 1);
    assert_eq!(r.alerts[0].kind, "ref-out-of-range");
    assert!(artifact::read(b"{\"bibliography\": 3}", Kind::Service).is_err());
    assert!(artifact::read(b"{\"bibliography\":[]} x", Kind::Service).is_err());
}

fn scratch(name: &str, data: &[u8]) -> PathBuf {
    let d = std::env::temp_dir().join(format!("probe-check-artifact-{}", std::process::id()));
    std::fs::create_dir_all(&d).unwrap();
    let p = d.join(name);
    std::fs::write(&p, data).unwrap();
    p
}

fn run(args: &[&str]) -> (i32, String, String) {
    let o = Command::new(env!("CARGO_BIN_EXE_probe-check"))
        .args(args)
        .output()
        .unwrap();
    (
        o.status.code().unwrap(),
        String::from_utf8_lossy(&o.stdout).into(),
        String::from_utf8_lossy(&o.stderr).into(),
    )
}

#[test]
fn the_binary_gives_exit_codes_text_and_json() {
    let good = scratch("good.bin", &service(&[descriptor(&[text(b"x")])]));
    let bad = scratch("bad.json", br#"{"bibliography":[{"parts":[{"ref":3}]}]}"#);
    let (g, b) = (good.to_str().unwrap(), bad.to_str().unwrap());
    let (code, out, _) = run(&["--artifact", g]);
    assert_eq!(code, 0);
    assert!(out.contains("0 alerts in 0 descriptors"), "{}", out);
    let (code, out, _) = run(&["--artifact", b]);
    assert_eq!(code, 1);
    assert!(out.contains("ref-out-of-range"), "{}", out);
    let (code, out, _) = run(&["--artifact", b, "--json"]);
    assert_eq!(code, 1);
    assert!(out.contains("\"ok\":false") && out.contains("\"kind\":\"ref-out-of-range\""));
    let (code, _, err) = run(&["--artifact", "/nonexistent/file"]);
    assert_eq!(code, 2);
    assert!(err.contains("cannot read"));
    let (code, _, _) = run(&["--artifact", g, "somepath"]);
    assert_eq!(code, 2);
    let (code, _, _) = run(&["--artifact", g, "--type", "nothing"]);
    assert_eq!(code, 2);
}

/// A source that counts the bytes that it gives.
struct Counted<R> {
    data: R,
    read: std::rc::Rc<std::cell::Cell<usize>>,
}

impl<R: std::io::Read> std::io::Read for Counted<R> {
    fn read(&mut self, buffer: &mut [u8]) -> std::io::Result<usize> {
        let n = self.data.read(buffer)?;
        self.read.set(self.read.get() + n);
        Ok(n)
    }
}

impl<R: std::io::Seek> std::io::Seek for Counted<R> {
    fn seek(&mut self, to: std::io::SeekFrom) -> std::io::Result<u64> {
        self.data.seek(to)
    }
}

#[test]
fn a_text_of_an_artifact_is_not_read() {
    fn varint(mut n: usize, out: &mut Vec<u8>) {
        while n >= 0x80 {
            out.push(n as u8 | 0x80);
            n >>= 7;
        }
        out.push(n as u8);
    }
    fn field(number: usize, bytes: &[u8]) -> Vec<u8> {
        let mut out = Vec::new();
        varint(number << 3 | 2, &mut out);
        varint(bytes.len(), &mut out);
        out.extend_from_slice(bytes);
        out
    }
    let text = vec![b'x'; 5_000_000];
    let data = field(8, &field(1, &field(1, &text)));
    let read = std::rc::Rc::new(std::cell::Cell::new(0));
    let source = Counted {
        data: std::io::Cursor::new(&data),
        read: read.clone(),
    };
    let bib = artifact::from_source(source, data.len() as u64, Kind::Service).unwrap();
    assert_eq!(bib[0].parts, vec![Part::Text(text.len() as u64)]);
    assert!(read.get() < 100, "{} bytes read", read.get());

    let path = std::env::temp_dir().join(format!("probe-check-unread-text-{}", std::process::id()));
    std::fs::write(&path, &data).unwrap();
    assert_eq!(
        artifact::read_file(&path, Kind::Service).unwrap().unwrap(),
        bib
    );
    std::fs::write(&path, b"\n {\"bibliography\":[{}]}").unwrap();
    let json = artifact::read_file(&path, Kind::Service).unwrap().unwrap();
    assert_eq!(json.len(), 1);
    std::fs::remove_file(path).unwrap();
}
