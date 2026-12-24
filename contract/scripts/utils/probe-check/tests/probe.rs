//! Tests with a small stone and a small set of descriptors, in a folder of the system.

use probe_check::blake2b;
use probe_check::check::{Alert, Checker, Report, Vocabulary};
use probe_check::stone;
use probe_check::store::Store;
use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::process::Command;

// ---- A small stone: the raw bytes, then facts.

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

fn field(number: u64, wire: u64, payload: &[u8]) -> Vec<u8> {
    let mut out = varint(number << 3 | wire);
    if wire == 2 {
        out.extend(varint(payload.len() as u64));
    }
    out.extend(payload);
    out
}

fn num(n: u64) -> Vec<u8> {
    field(3, 0, &varint(n))
}
fn bytes(b: &[u8]) -> Vec<u8> {
    field(4, 2, b)
}
fn sym(op: u64, args: &[Vec<u8>]) -> Vec<u8> {
    let mut out = field(1, 0, &varint(op));
    for a in args {
        out.extend(field(2, 2, a));
    }
    out
}

const MEANS: u64 = 47;
const ID: u64 = 52;
const STONE: u64 = 56;

fn stone_bytes(words: &[&str]) -> Vec<u8> {
    let mut out: Vec<u8> = (1..=8).map(|k| ((1u32 << k) - 1) as u8).collect();
    out.extend(0..=255u8);
    for n in 0..=300u64 {
        out.extend(varint(n));
    }
    let mut facts = vec![sym(1, &[num(2), num(2)])]; // eq(2, 2)
    for (i, w) in words.iter().enumerate() {
        facts.push(sym(MEANS, &[bytes(w.as_bytes()), num(i as u64)]));
    }
    facts.push(sym(MEANS, &[bytes(b"base"), sym(ID, &[sym(STONE, &[])])]));
    for f in facts {
        out.extend(field(1, 2, &f));
    }
    out
}

// ---- A folder of descriptors.

struct Dir(PathBuf);

impl Dir {
    fn new(name: &str) -> Dir {
        let p = std::env::temp_dir().join(format!("probe-check-{}-{}", name, std::process::id()));
        let _ = std::fs::remove_dir_all(&p);
        std::fs::create_dir_all(p.join("documents")).unwrap();
        Dir(p)
    }
    /// Write a descriptor file; the id is the one of its formal.
    fn put(&self, rel: &str, formal: &[u8]) -> String {
        let mut data = b"tags: test\n\nprose\n\n=== formal\n".to_vec();
        data.extend(formal);
        data.push(b'\n');
        let path = self.0.join(rel);
        std::fs::create_dir_all(path.parent().unwrap()).unwrap();
        std::fs::write(path, data).unwrap();
        blake2b::id(formal)
    }
    fn path(&self) -> &Path {
        &self.0
    }
}

impl Drop for Dir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

const WORDS: &[&str] = &[
    "sum", "first", "list", "byte", "equal", "number", "name", "refs", "rule",
];

fn check(dir: &Dir, root: &str, stone_id: &str) -> Report {
    let store = Store::load(dir.path()).unwrap();
    let vocabulary = Vocabulary {
        words: stone::vocabulary(&store.get(stone_id).unwrap().bytes().unwrap()).unwrap(),
    };
    let stones: HashSet<String> = [stone_id.to_string()].into();
    let lexicons: HashSet<String> = HashSet::new();
    Checker::new(&store, &vocabulary, &stones, &lexicons).run(root)
}

fn kinds(r: &Report) -> Vec<&'static str> {
    r.alerts.iter().map(|a| a.kind).collect()
}

fn find<'a>(r: &'a Report, kind: &str) -> &'a Alert {
    r.alerts
        .iter()
        .find(|a| a.kind == kind)
        .unwrap_or_else(|| panic!("no alert {}: {:?}", kind, r.alerts))
}

fn setup(name: &str) -> (Dir, String) {
    let d = Dir::new(name);
    let stone_id = d.put("documents/stone.descriptor", &stone_bytes(WORDS));
    (d, stone_id)
}

// ---- Tests.

#[test]
fn blake2b_vectors() {
    assert_eq!(
        blake2b::digest_hex(b""),
        "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8"
    );
    assert_eq!(
        blake2b::digest_hex(b"abc"),
        "bddd813c634239723171ef3fee98579b94964e3bb1cb3e427262c8c068d52319"
    );
    // More than one block of 128 bytes, and a size that is a multiple of 128.
    assert_eq!(blake2b::digest_hex(&[0u8; 128]).len(), 64);
    assert_ne!(
        blake2b::digest_hex(&[0u8; 128]),
        blake2b::digest_hex(&[0u8; 129])
    );
}

#[test]
fn the_stone_gives_its_words() {
    let v = stone::vocabulary(&stone_bytes(WORDS)).unwrap();
    for w in WORDS {
        assert!(v.contains(*w), "{}", w);
    }
    assert!(v.contains("base"));
    assert_eq!(v.len(), WORDS.len() + 1);
}

#[test]
fn a_descriptor_that_passes() {
    let (d, s) = setup("pass");
    // Words of the stone, numbers (decimal, base 16, with a point), an id, and a `name` line.
    let root = d.put(
        "a/ok.descriptor",
        format!(
            "first=sum list byte 42 0x1F 1.5\nname=anything at all, Foo_Bar\nrule={}",
            s
        )
        .as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert!(r.alerts.is_empty(), "{:?}", r.alerts);
    assert_eq!((r.visited, r.stones), (1, 1));
}

#[test]
fn a_word_and_a_name_that_nothing_defines() {
    let (d, s) = setup("term");
    let root = d.put(
        "a/bad.descriptor",
        format!("base={}\nrule=sum banana Foo_Bar\nsum=first", s).as_bytes(),
    );
    let r = check(&d, &root, &s);
    let w = find(&r, "unknown-word");
    assert_eq!((w.term.as_str(), w.line), ("banana", 2));
    let n = find(&r, "unknown-name");
    assert_eq!((n.term.as_str(), n.line), ("Foo_Bar", 2));
    assert_eq!(r.alerts.len(), 2);
}

#[test]
fn an_inflected_word_has_its_base_form() {
    let (d, s) = setup("base");
    let root = d.put(
        "a/x.descriptor",
        format!("first=sums lists bytes numbers {}", s).as_bytes(),
    );
    assert!(check(&d, &root, &s).alerts.is_empty());
}

#[test]
fn a_name_that_only_a_document_holds_is_an_alert() {
    let (d, s) = setup("doc");
    let doc = d.put(
        "documents/spec.descriptor",
        format!("struct CMainParams {{ int pchMessageStart; }} // {}", s).as_bytes(),
    );
    let root = d.put(
        "a/x.descriptor",
        format!("first=CMainParams.pchMessageStart {} {}", doc, s).as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert_eq!(kinds(&r), vec!["unknown-name"], "{:?}", r.alerts);
    assert_eq!(r.alerts[0].term, "CMainParams.pchMessageStart");
    assert_eq!(r.documents, 1);
}

#[test]
fn a_document_must_name_a_stone() {
    let (d, s) = setup("docstone");
    let doc = d.put("documents/bare.descriptor", b"a document with no id");
    let root = d.put("a/x.descriptor", format!("first={} {}", doc, s).as_bytes());
    let r = check(&d, &root, &s);
    assert_eq!(kinds(&r), vec!["document-without-stone"], "{:?}", r.alerts);
    assert_eq!(r.alerts[0].descriptor, doc);
}

#[test]
fn a_name_that_the_refs_line_defines() {
    let (d, s) = setup("refs");
    let doc = d.put(
        "documents/spec.descriptor",
        format!("text {}", s).as_bytes(),
    );
    let root = d.put(
        "a/x.descriptor",
        format!("first=IEEE754 {} {}\nrefs=IEEE754 is {}", doc, s, doc).as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert!(r.alerts.is_empty(), "{:?}", r.alerts);
}

#[test]
fn a_refs_line_that_is_only_an_id() {
    let (d, s) = setup("bareref");
    let root = d.put(
        "a/x.descriptor",
        format!("first=sum\nrefs={}", s).as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert!(r.alerts.is_empty(), "{:?}", r.alerts);
    assert_eq!(r.stones, 1);
}

#[test]
fn a_line_that_the_class_does_not_define() {
    let (d, s) = setup("undefinedkey");
    let class = d.put(
        "classes/c.descriptor",
        b"line.first=can: a number\nname=c\nrefs="
            .iter()
            .chain(s.as_bytes())
            .copied()
            .collect::<Vec<u8>>()
            .as_slice(),
    );
    let root = d.put(
        "a/x.descriptor",
        format!("class={}\nfirst=sum\nname=x\nbanana=first sum", class).as_bytes(),
    );
    let r = check(&d, &root, &s);
    let a = find(&r, "undefined-key");
    assert_eq!((a.term.as_str(), a.line), ("banana", 4));
    assert_eq!(
        kinds(&r).iter().filter(|k| **k == "undefined-key").count(),
        1
    );
}

#[test]
fn a_key_that_a_lexicon_or_a_line_prefix_defines() {
    let (d, s) = setup("keydefined");
    let class = d.put(
        "classes/c.descriptor",
        format!(
            "line.first=can: a number\nline.group=can: many\nname=c\nrefs={}",
            s
        )
        .as_bytes(),
    );
    // `group.anything.else` has the line `group` as its first part. `first.sum` is a key with
    // points whose parts are words of the stone. `banana` has no line and is no word.
    let root = d.put(
        "a/x.descriptor",
        format!(
            "class={}\nfirst=sum\nfirst.sum=sum\ngroup.Anything.else=sum\nbanana=sum",
            class
        )
        .as_bytes(),
    );
    let r = check(&d, &root, &s);
    let keys: Vec<&str> = r
        .alerts
        .iter()
        .filter(|a| a.kind == "undefined-key")
        .map(|a| a.term.as_str())
        .collect();
    assert_eq!(keys, vec!["banana"], "{:?}", r.alerts);
}

#[test]
fn a_reference_to_a_missing_descriptor() {
    let (d, s) = setup("missing");
    let ghost = blake2b::id(b"no file has this formal");
    let root = d.put(
        "a/x.descriptor",
        format!("first={} {}", ghost, s).as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert_eq!(kinds(&r), vec!["missing-descriptor"]);
    assert_eq!(r.alerts[0].term, ghost);
    assert_eq!(r.alerts[0].line, 1);
}

#[test]
fn a_cycle() {
    // The id of a formal is the hash of its bytes, so a real cycle cannot exist. The test
    // gives two descriptors ids that their bytes do not give.
    let (d, s) = setup("cycle");
    let mut store = Store::load(d.path()).unwrap();
    let (a, b) = (blake2b::id(b"id of a"), blake2b::id(b"id of b"));
    store.add(
        a.clone(),
        "a.descriptor".into(),
        format!("first={} {}", b, s).into_bytes(),
        false,
    );
    store.add(
        b.clone(),
        "b.descriptor".into(),
        format!("first={}", a).into_bytes(),
        false,
    );
    let vocabulary = Vocabulary {
        words: stone::vocabulary(&store.get(&s).unwrap().bytes().unwrap()).unwrap(),
    };
    let stones: HashSet<String> = [s.clone()].into();
    let lexicons: HashSet<String> = HashSet::new();
    let r = Checker::new(&store, &vocabulary, &stones, &lexicons).run(&a);
    assert_eq!(kinds(&r), vec!["cycle"], "{:?}", r.alerts);
    assert_eq!(r.alerts[0].descriptor, b);
    assert!(
        r.alerts[0]
            .message
            .contains("a.descriptor -> b.descriptor -> a.descriptor"),
        "{}",
        r.alerts[0].message
    );
    assert_eq!(r.visited, 2);
}

#[test]
fn a_branch_that_does_not_end_in_the_stone() {
    let (d, s) = setup("leaf");
    let leaf = d.put("a/leaf.descriptor", b"first=sum list");
    let root = d.put(
        "a/root.descriptor",
        format!("first={}\nsum={}", leaf, s).as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert_eq!(kinds(&r), vec!["leaf-not-stone"]);
    assert_eq!(r.alerts[0].descriptor, leaf);
    assert_eq!(r.visited, 2);
}

#[test]
fn each_descriptor_is_visited_once() {
    let (d, s) = setup("once");
    let shared = d.put("a/shared.descriptor", format!("first={}", s).as_bytes());
    let left = d.put(
        "a/left.descriptor",
        format!("first={} {}", shared, s).as_bytes(),
    );
    let right = d.put(
        "a/right.descriptor",
        format!("sum={} {}", shared, s).as_bytes(),
    );
    let root = d.put(
        "a/root.descriptor",
        format!("first={}\nsum={}", left, right).as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert!(r.alerts.is_empty(), "{:?}", r.alerts);
    assert_eq!(r.visited, 4);
}

// ---- The binary.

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

fn file(d: &Dir, rel: &str) -> String {
    d.path().join(rel).to_str().unwrap().to_string()
}

#[test]
fn a_file_gives_exit_codes_and_json() {
    let (d, s) = setup("cli");
    std::fs::write(d.path().join("INDEX.md"), "index").unwrap();
    d.put("a/good.descriptor", format!("first={}", s).as_bytes());
    d.put("a/bad.descriptor", format!("first=banana {}", s).as_bytes());
    let (good, bad) = (file(&d, "a/good.descriptor"), file(&d, "a/bad.descriptor"));

    // The stone is documents/stone.descriptor of the folder with INDEX.md.
    let (code, out, _) = run(&[&good]);
    assert_eq!(code, 0, "{}", out);
    let (code, out, _) = run(&[&bad]);
    assert_eq!(code, 1);
    assert!(
        out.contains("unknown-word") && out.contains("banana"),
        "{}",
        out
    );
    let (code, out, _) = run(&[&bad, "--json"]);
    assert_eq!(code, 1);
    assert!(
        out.contains("\"kind\":\"unknown-word\"")
            && out.contains("\"term\":\"banana\"")
            && out.contains("\"ok\":false"),
        "{}",
        out
    );
}

#[test]
fn a_folder_checks_each_descriptor_and_skips_the_other_files() {
    let (d, s) = setup("folder");
    d.put("a/good.descriptor", format!("first={}", s).as_bytes());
    d.put(
        "a/b/bad.descriptor",
        format!("first=banana {}", s).as_bytes(),
    );
    d.put("c/other.descriptor", format!("first=pear {}", s).as_bytes());
    // Files that are not *.descriptor: they are not read, also when they look like one.
    std::fs::write(d.path().join("a/notes.md"), "first=kiwi").unwrap();
    std::fs::write(
        d.path().join("a/x.txt"),
        "tags: x\n\n=== formal\nfirst=kiwi\n",
    )
    .unwrap();
    let dir = d.path().to_str().unwrap();

    // The folder `a`: two descriptors, and `banana` is the only alert.
    let (code, out, _) = run(&[&file(&d, "a"), "--dir", dir]);
    assert_eq!(code, 1, "{}", out);
    assert!(
        out.contains("banana") && !out.contains("pear") && !out.contains("kiwi"),
        "{}",
        out
    );
    assert!(out.contains("(2 descriptors)"), "{}", out);
    // The whole folder: the file of the stone is a stone and is not checked.
    let (code, out, _) = run(&[dir]);
    assert_eq!(code, 1, "{}", out);
    assert!(
        out.contains("banana") && out.contains("pear") && !out.contains("kiwi"),
        "{}",
        out
    );
    assert!(
        out.contains("(3 descriptors)") || out.contains("(4 descriptors)"),
        "{}",
        out
    );
    // A folder with no descriptor, a file that is not *.descriptor, a path that is not there.
    std::fs::create_dir_all(d.path().join("empty")).unwrap();
    assert_eq!(run(&[&file(&d, "empty"), "--dir", dir]).0, 2);
    assert_eq!(run(&[&file(&d, "a/notes.md"), "--dir", dir]).0, 2);
    assert_eq!(run(&[&file(&d, "nothing"), "--dir", dir]).0, 2);
}

#[test]
fn the_folder_of_the_descriptors_is_the_nearest_one_with_index_md() {
    let (d, s) = setup("index");
    std::fs::write(d.path().join("INDEX.md"), "index").unwrap();
    d.put("a/b/x.descriptor", format!("first=sum {}", s).as_bytes());
    // The ids are looked for in the whole folder, not only in the folder `a/b`.
    let (code, out, _) = run(&[&file(&d, "a/b")]);
    assert_eq!(code, 0, "{}", out);
}

#[test]
fn the_arguments_are_checked() {
    let (d, s) = setup("args");
    d.put("a/x.descriptor", format!("first={}", s).as_bytes());
    let x = file(&d, "a/x.descriptor");
    let other = blake2b::id(b"nothing");
    assert_eq!(run(&[]).0, 2);
    assert_eq!(run(&[&x, &x]).0, 2);
    assert_eq!(run(&[&x, "--stone", &other]).0, 2);
    assert_eq!(run(&[&x, "--bogus"]).0, 2);
    assert_eq!(run(&["--help"]).0, 0);
}

#[test]
fn the_option_words_does_not_exist() {
    let (d, s) = setup("nowords");
    d.put("a/x.descriptor", format!("first={}", s).as_bytes());
    let words = d.path().join("words.txt");
    std::fs::write(&words, "banana\n").unwrap();
    let (code, _, err) = run(&[
        &file(&d, "a/x.descriptor"),
        "--words",
        words.to_str().unwrap(),
    ]);
    assert_eq!(code, 2);
    assert!(err.contains("unknown option --words"), "{}", err);
}

// ---- Lexicons: words that a descriptor of a lexicon class defines.

/// A folder with a stone, the class of a lexicon, and INDEX.md. Returns the ids of the
/// stone and of the class.
fn lexicon_setup(name: &str) -> (Dir, String, String) {
    let (d, s) = setup(name);
    std::fs::write(d.path().join("INDEX.md"), "index").unwrap();
    let class = d.put(
        "classes/lexicon.descriptor",
        format!("name=lexicon\nplace=sum\nrefs={}", s).as_bytes(),
    );
    (d, s, class)
}

#[test]
fn a_lexicon_in_the_bibliography_defines_words() {
    let (d, s, class) = lexicon_setup("lexicon");
    let lex = d.put(
        "lexicons/core.descriptor",
        format!("class={}\nbanana=sum first\ncherry=list", class).as_bytes(),
    );
    d.put(
        "a/x.descriptor",
        format!("first=banana cherry {}", lex).as_bytes(),
    );
    // The lexicon is two steps away: the whole bibliography counts.
    let mid = d.put("a/mid.descriptor", format!("first={}", lex).as_bytes());
    d.put("a/y.descriptor", format!("first=banana {}", mid).as_bytes());
    let (code, out, err) = run(&[&file(&d, "a/x.descriptor")]);
    assert_eq!(code, 0, "{}{}", out, err);
    assert!(out.contains("lexicon class: "), "{}", out);
    assert_eq!(run(&[&file(&d, "a/y.descriptor")]).0, 0);
    // Without the lexicon in the bibliography, the word is an alert.
    d.put("a/z.descriptor", format!("first=banana {}", s).as_bytes());
    let (code, out, _) = run(&[&file(&d, "a/z.descriptor")]);
    assert_eq!(code, 1, "{}", out);
    assert!(out.contains("unknown-word"), "{}", out);
}

#[test]
fn a_lexicon_can_use_its_own_words() {
    let (d, _s, class) = lexicon_setup("lexicon-self");
    d.put(
        "lexicons/core.descriptor",
        format!("class={}\nbanana=cherry sum\ncherry=banana first", class).as_bytes(),
    );
    let (code, out, _) = run(&[&file(&d, "lexicons/core.descriptor")]);
    assert_eq!(code, 0, "{}", out);
}

#[test]
fn an_empty_definition_defines_no_word() {
    let (d, _s, class) = lexicon_setup("lexicon-empty");
    let lex = d.put(
        "lexicons/core.descriptor",
        format!("class={}\nbanana=\ncherry=  \nkiwi=sum", class).as_bytes(),
    );
    d.put(
        "a/x.descriptor",
        format!("first=banana cherry kiwi {}", lex).as_bytes(),
    );
    let (code, out, _) = run(&[&file(&d, "a/x.descriptor")]);
    assert_eq!(code, 1, "{}", out);
    assert!(
        out.contains("\"banana\"") && out.contains("\"cherry\""),
        "{}",
        out
    );
    assert!(!out.contains("\"kiwi\""), "{}", out);
}

#[test]
fn a_formal_that_is_not_a_lexicon_defines_no_word() {
    let (d, s, _class) = lexicon_setup("lexicon-not");
    // `banana=sum` in a formal of another class gives a value, not a definition.
    let other = d.put(
        "classes/other.descriptor",
        format!("line.banana=sum\nname=other\nrefs={}", s).as_bytes(),
    );
    let thing = d.put(
        "a/thing.descriptor",
        format!("class={}\nbanana=sum", other).as_bytes(),
    );
    d.put(
        "a/x.descriptor",
        format!("first=banana {}", thing).as_bytes(),
    );
    // A formal with the key and no class: the same.
    let plain = d.put("a/plain.descriptor", format!("banana=sum {}", s).as_bytes());
    d.put(
        "a/y.descriptor",
        format!("first=banana {}", plain).as_bytes(),
    );
    for f in ["a/x.descriptor", "a/y.descriptor"] {
        let (code, out, _) = run(&[&file(&d, f)]);
        assert_eq!(code, 1, "{} {}", f, out);
        assert!(out.contains("unknown-word"), "{}", out);
    }
}

#[test]
fn a_document_defines_no_word() {
    let (d, s, _class) = lexicon_setup("lexicon-doc");
    // The bytes hold `banana=sum` and the id of the stone.
    let doc = d.put(
        "documents/text.descriptor",
        format!("banana=sum\n{}", s).as_bytes(),
    );
    d.put("a/x.descriptor", format!("first=banana {}", doc).as_bytes());
    let (code, out, _) = run(&[&file(&d, "a/x.descriptor")]);
    assert_eq!(code, 1, "{}", out);
    assert!(out.contains("unknown-word"), "{}", out);
}

#[test]
fn the_option_lexicon_gives_the_class_and_the_output_names_it() {
    let (d, s) = setup("lexicon-opt");
    std::fs::write(d.path().join("INDEX.md"), "index").unwrap();
    // The class is not in classes/lexicon.descriptor, so the option is needed.
    let class = d.put(
        "classes/words.descriptor",
        format!("name=words\nplace=sum\nrefs={}", s).as_bytes(),
    );
    let lex = d.put(
        "a/core.descriptor",
        format!("class={}\nbanana=sum", class).as_bytes(),
    );
    d.put("a/x.descriptor", format!("first=banana {}", lex).as_bytes());
    let x = file(&d, "a/x.descriptor");
    // No default class: a warning, and the word is an alert. The output says `none`.
    let (code, out, err) = run(&[&x]);
    assert_eq!(code, 1, "{}", out);
    assert!(err.contains("no lexicon defines a word"), "{}", err);
    assert!(out.contains("lexicon class: none"), "{}", out);
    // With the option: no alert, and the JSON has the ids.
    let (code, out, _) = run(&[&x, "--lexicon", &class, "--json"]);
    assert_eq!(code, 0, "{}", out);
    assert!(
        out.contains(&format!("\"lexicon_classes\":[\"{}\"]", class)),
        "{}",
        out
    );
    assert!(out.contains(&format!("\"stones\":[\"{}\"]", s)), "{}", out);
    assert!(!out.contains("full_test"), "{}", out);
}

#[test]
fn the_option_lexicon_is_checked() {
    let (d, s, class) = lexicon_setup("lexicon-bad");
    let lex = d.put(
        "lexicons/core.descriptor",
        format!("class={}\nbanana=sum", class).as_bytes(),
    );
    d.put("a/x.descriptor", format!("first={}", s).as_bytes());
    let x = file(&d, "a/x.descriptor");
    // An id that no file has.
    let nothing = blake2b::id(b"nothing");
    assert_eq!(run(&[&x, "--lexicon", &nothing]).0, 2);
    // A lexicon is not a class descriptor: its formal has a line `class=`.
    let (code, _, err) = run(&[&x, "--lexicon", &lex]);
    assert_eq!(code, 2);
    assert!(err.contains("not a class descriptor"), "{}", err);
    assert_eq!(run(&[&x, "--lexicon"]).0, 2);
}

// ---- Keys that a class descriptor defines (rule 3.3).

#[test]
fn a_key_that_the_class_descriptor_defines_is_not_read_as_words() {
    let (d, s) = setup("keycovered");
    let class = d.put(
        "classes/c.descriptor",
        format!("line.banana=sum\nline.kiwi.fruit=sum\nname=c\nrefs={}", s).as_bytes(),
    );
    let root = d.put(
        "a/x.descriptor",
        format!("banana=sum\nclass={}\nkiwi.fruit=sum", class).as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert!(r.alerts.is_empty(), "{:?}", r.alerts);
}

#[test]
fn a_key_that_the_class_descriptor_does_not_define_stays_an_alert() {
    let (d, s) = setup("keynotcovered");
    let class = d.put(
        "classes/c.descriptor",
        format!("line.banana=sum\nline.unit=sum\nname=c\nrefs={}", s).as_bytes(),
    );
    // `unit.banana` is not the whole key of any line; `cherry` has no line; the key `line.unit`
    // in a formal of a class is not the key `unit`.
    let root = d.put(
        "a/x.descriptor",
        format!(
            "banana.cherry=sum\nclass={}\ncherry=sum\nline.unit=sum",
            class
        )
        .as_bytes(),
    );
    let r = check(&d, &root, &s);
    let mut terms: Vec<&str> = r
        .alerts
        .iter()
        .filter(|a| a.kind != "undefined-key")
        .map(|a| a.term.as_str())
        .collect();
    terms.sort();
    assert_eq!(
        terms,
        vec!["banana", "cherry", "line", "unit"],
        "{:?}",
        r.alerts
    );
    // The keys that no `line.<key>` of the class defines.
    let mut keys: Vec<&str> = r
        .alerts
        .iter()
        .filter(|a| a.kind == "undefined-key")
        .map(|a| a.term.as_str())
        .collect();
    keys.sort();
    // `banana.cherry` has the line `banana` as its first part, so it is defined.
    assert_eq!(keys, vec!["cherry", "line.unit"], "{:?}", r.alerts);
    // No class line: nothing defines the key.
    let bare = d.put("a/y.descriptor", format!("banana=sum {}", s).as_bytes());
    let r = check(&d, &bare, &s);
    assert_eq!(kinds(&r), vec!["unknown-word"], "{:?}", r.alerts);
}

#[test]
fn the_words_of_a_value_are_still_checked_under_a_covered_key() {
    let (d, s) = setup("valuechecked");
    let class = d.put(
        "classes/c.descriptor",
        format!("line.banana=sum\nname=c\nrefs={}", s).as_bytes(),
    );
    let root = d.put(
        "a/x.descriptor",
        format!("banana=cherry\nclass={}", class).as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert_eq!(kinds(&r), vec!["unknown-word"], "{:?}", r.alerts);
    assert_eq!(r.alerts[0].term, "cherry");
}

#[test]
fn the_key_class_is_reserved() {
    let (d, s) = setup("keyclass");
    // The vocabulary has no `class`, and the class descriptor has no line for it.
    let class = d.put(
        "classes/c.descriptor",
        format!("line.sum=sum\nname=c\nrefs={}", s).as_bytes(),
    );
    let root = d.put(
        "a/x.descriptor",
        format!("class={}\nsum=first", class).as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert!(r.alerts.is_empty(), "{:?}", r.alerts);
}

#[test]
fn the_keys_of_a_class_descriptor_are_reserved() {
    let (d, s) = setup("keyclassdesc");
    // `place` and `line` are not in the vocabulary; `banana` is not either.
    let root = d.put(
        "classes/c.descriptor",
        format!(
            "line.banana=sum\nline.kiwi.fruit=first\nname=sum\nplace=sum\nrefs={}",
            s
        )
        .as_bytes(),
    );
    let r = check(&d, &root, &s);
    assert!(r.alerts.is_empty(), "{:?}", r.alerts);
}

#[test]
fn a_formal_with_other_keys_is_not_a_class_descriptor() {
    let (d, s) = setup("notclassdesc");
    // The lines look like a class descriptor, but one line is not reserved and there is no class.
    let root = d.put(
        "a/x.descriptor",
        format!("line.banana=sum\nplace=sum\nsum=first\nrefs={}", s).as_bytes(),
    );
    let r = check(&d, &root, &s);
    let mut terms: Vec<&str> = r.alerts.iter().map(|a| a.term.as_str()).collect();
    terms.sort();
    assert_eq!(terms, vec!["banana", "line", "place"], "{:?}", r.alerts);
}

// ---- Lexicons: names that a descriptor of a lexicon class defines.

#[test]
fn a_name_in_a_lexicon_of_the_bibliography_is_defined() {
    let (d, s, class) = lexicon_setup("lexicon-name");
    let lex = d.put(
        "lexicons/core.descriptor",
        format!(
            "class={}\nCMainParams=sum first\nPCI_VENDOR_ID=list\nstarts_seq=sum\nbanana=sum",
            class
        )
        .as_bytes(),
    );
    d.put(
        "a/x.descriptor",
        format!("first=CMainParams.banana PCI_VENDOR_ID starts_seq {}", lex).as_bytes(),
    );
    // Two steps away: the whole bibliography counts.
    let mid = d.put("a/mid.descriptor", format!("first={}", lex).as_bytes());
    d.put(
        "a/y.descriptor",
        format!("first=CMainParams {}", mid).as_bytes(),
    );
    let (code, out, err) = run(&[&file(&d, "a/x.descriptor")]);
    assert_eq!(code, 0, "{}{}", out, err);
    assert_eq!(run(&[&file(&d, "a/y.descriptor")]).0, 0);
    // Without the lexicon in the bibliography, the name is an alert.
    d.put(
        "a/z.descriptor",
        format!("first=CMainParams {}", s).as_bytes(),
    );
    let (code, out, _) = run(&[&file(&d, "a/z.descriptor")]);
    assert_eq!(code, 1, "{}", out);
    assert!(out.contains("unknown-name"), "{}", out);
}

#[test]
fn a_name_in_a_lexicon_of_the_class_is_defined() {
    let (d, s, lexclass) = lexicon_setup("lexicon-name-class");
    let lex = d.put(
        "lexicons/core.descriptor",
        format!("class={}\nReputationOpinion=sum", lexclass).as_bytes(),
    );
    // The class of the formal names the lexicon.
    let class = d.put(
        "classes/thing.descriptor",
        format!("line.first=sum\nname=thing\nplace=sum\nrefs={} {}", s, lex).as_bytes(),
    );
    d.put(
        "a/x.descriptor",
        format!("class={}\nfirst=ReputationOpinion", class).as_bytes(),
    );
    let (code, out, err) = run(&[&file(&d, "a/x.descriptor")]);
    assert_eq!(code, 0, "{}{}", out, err);
}

#[test]
fn a_name_that_a_document_holds_is_not_defined_when_a_lexicon_exists() {
    let (d, s, class) = lexicon_setup("lexicon-name-doc");
    let lex = d.put(
        "lexicons/core.descriptor",
        format!("class={}\nOther=sum", class).as_bytes(),
    );
    let doc = d.put(
        "documents/text.descriptor",
        format!("CMainParams {}", s).as_bytes(),
    );
    d.put(
        "a/x.descriptor",
        format!("first=CMainParams {} {}", doc, lex).as_bytes(),
    );
    let (code, out, _) = run(&[&file(&d, "a/x.descriptor")]);
    assert_eq!(code, 1, "{}", out);
    assert!(out.contains("unknown-name"), "{}", out);
}

#[test]
fn a_key_that_is_a_name_is_not_an_alert_in_its_lexicon() {
    let (d, _s, class) = lexicon_setup("lexicon-name-key");
    d.put(
        "lexicons/core.descriptor",
        format!(
            "class={}\nCMainParams=sum\nPCI_VENDOR_ID=sum CMainParams\nchain.Name2=sum\nrefs={}",
            class, _s
        )
        .as_bytes(),
    );
    let (code, out, err) = run(&[&file(&d, "lexicons/core.descriptor")]);
    assert_eq!(code, 0, "{}{}", out, err);
}

#[test]
fn an_empty_value_defines_no_name() {
    let (d, _s, class) = lexicon_setup("lexicon-name-empty");
    let lex = d.put(
        "lexicons/core.descriptor",
        format!("class={}\nCMainParams=\nOther=sum", class).as_bytes(),
    );
    d.put(
        "a/x.descriptor",
        format!("first=CMainParams {}", lex).as_bytes(),
    );
    let (code, out, _) = run(&[&file(&d, "a/x.descriptor")]);
    assert_eq!(code, 1, "{}", out);
    assert!(out.contains("unknown-name"), "{}", out);
}

#[test]
fn a_hash_of_parts_is_the_hash_of_the_bytes() {
    let data: Vec<u8> = (0..1000u32).map(|i| i as u8).collect();
    for size in [1, 63, 127, 128, 129, 256, 999] {
        for len in [0, 1, 127, 128, 129, 256, 257, 1000] {
            let mut hasher = blake2b::Hasher::default();
            data[..len]
                .chunks(size)
                .for_each(|chunk| hasher.update(chunk));
            assert_eq!(hasher.finish(), blake2b::hash(&data[..len]), "{size} {len}");
        }
    }
}

#[test]
fn a_document_stays_in_its_file() {
    let dir = std::env::temp_dir().join(format!("probe-check-document-{}", std::process::id()));
    std::fs::create_dir_all(dir.join("documents")).unwrap();
    // The needle crosses the first two chunks of 64 KiB.
    let mut formal = vec![b'x'; 64 * 1024 - 3];
    formal.extend_from_slice(b"needle");
    formal.resize(200_000, b'y');
    let file = [&b"tags: d\n=== formal\n"[..], &formal, b"\n"].concat();
    std::fs::write(dir.join("documents/a.descriptor"), file).unwrap();
    std::fs::write(dir.join("documents/b.descriptor"), "tags: d\n=== formal\n").unwrap();
    let store = Store::load(&dir).unwrap();
    let entry = store
        .get(&blake2b::id(&formal))
        .expect("the id of the bytes");
    assert!(entry.text().is_empty(), "the bytes are not in memory");
    assert_eq!(*entry.bytes().unwrap(), formal[..]);
    assert!(entry.contains_any(&[b"needle"]).unwrap());
    assert!(!entry.contains_any(&[b"absent", b""]).unwrap());
    assert_eq!(
        store.skipped,
        vec![(
            "documents/b.descriptor".to_string(),
            "the formal is empty".to_string()
        )]
    );
    std::fs::remove_dir_all(&dir).unwrap();
}
