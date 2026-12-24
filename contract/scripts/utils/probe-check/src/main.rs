use probe_check::artifact::{self, Kind};
use probe_check::check::{Checker, Vocabulary};
use probe_check::store::{Store, SUFFIX};
use probe_check::{report, stone};
use std::collections::HashSet;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

const USAGE: &str = "\
Usage: probe-check <path> [options]
       probe-check --artifact <file> [--type <kind>] [--json]

Checks the test of the probe on the descriptors at <path>, and on the graph of descriptors
under each one.

  <path>            a folder (for example contract/descriptors): the check starts from each
                    file *.descriptor in it, with all its sub-folders. Or one file (for
                    example contract/descriptors/concepts/utf-8.descriptor). The other
                    files of a folder are not read.
  --dir <folder>    the folder of all the descriptors, where the ids are looked for.
                    Default: the nearest folder above <path> (or <path> itself) that has a
                    file INDEX.md; if none has it, <path> (or the folder of the file).
  --stone <id>      a stone: the id of a descriptor that ends a branch, and that gives the
                    words. It can repeat. Default: documents/stone.descriptor of --dir.
  --lexicon <id>    the id of the class descriptor of a lexicon. It can repeat. A descriptor
                    whose line `class=` names it is a lexicon: each key of its lines, with a
                    value that is not empty, is a word that it defines. The words of a lexicon
                    are known for each formal that has the lexicon in its bibliography (and
                    for the lexicon itself). Default: classes/lexicon.descriptor of --dir,
                    if the file is there; if not, no lexicon defines a word.
  --json            write the alerts as JSON
  --artifact <file> check an artifact from the wire and nothing else (no <path>): a file with
                    a serialized Service, Signed or Payment (protobuf bytes), or a JSON file
                    {\"bibliography\":[{\"formal\":[{\"text\":\"...\"}|{\"ref\":N}]}]}. It checks
                    the normal form of each formal, the range of each reference and the
                    cycles. It does not check the probe.
  --type <kind>     the message in the protobuf file: service (default), signed, body or
                    payment
  -h, --help        this text

Exit code: 0 no alert, 1 at least one alert, 2 error (the path or a stone is missing, the
bytes of a stone cannot be decoded, or the arguments are wrong).";

struct Args {
    path: PathBuf,
    artifact: Option<PathBuf>,
    kind: Kind,
    dir: Option<PathBuf>,
    stones: Vec<String>,
    lexicons: Vec<String>,
    json: bool,
}

fn parse_args() -> Result<Option<Args>, String> {
    let mut it = std::env::args().skip(1);
    let (mut path, mut dir) = (None, None);
    let (mut artifact, mut kind) = (None, Kind::Service);
    let (mut stones, mut lexicons, mut json) = (Vec::new(), Vec::new(), false);
    while let Some(a) = it.next() {
        let mut value = |name: &str| it.next().ok_or(format!("{} needs a value", name));
        match a.as_str() {
            "-h" | "--help" => return Ok(None),
            "--dir" => dir = Some(PathBuf::from(value("--dir")?)),
            "--stone" => stones.push(value("--stone")?),
            "--lexicon" => lexicons.push(value("--lexicon")?),
            "--json" => json = true,
            "--artifact" => artifact = Some(PathBuf::from(value("--artifact")?)),
            "--type" => {
                let t = value("--type")?;
                kind = Kind::parse(&t).ok_or(format!("unknown type {}", t))?;
            }
            s if s.starts_with("--") => return Err(format!("unknown option {}", s)),
            _ if path.is_none() => path = Some(PathBuf::from(a)),
            _ => return Err("only one path".into()),
        }
    }
    Ok(Some(Args {
        path: match (&artifact, path) {
            (Some(_), None) => PathBuf::new(),
            (Some(_), Some(_)) => return Err("--artifact takes no path".into()),
            (None, p) => p.ok_or("the path is missing")?,
        },
        artifact,
        kind,
        dir,
        stones,
        lexicons,
        json,
    }))
}

/// The folder of all the descriptors: the nearest folder with `INDEX.md` at or above the
/// path, or else the path (a folder) or its folder (a file).
fn default_dir(path: &Path) -> PathBuf {
    let start = if path.is_dir() {
        path
    } else {
        path.parent().unwrap_or(path)
    };
    start
        .ancestors()
        .find(|d| d.join("INDEX.md").is_file())
        .unwrap_or(start)
        .to_path_buf()
}

fn relative(path: &Path, dir: &Path) -> Result<String, String> {
    let rel = path
        .strip_prefix(dir)
        .map_err(|_| format!("{} is not in the folder {}", path.display(), dir.display()))?;
    Ok(rel
        .components()
        .map(|c| c.as_os_str().to_string_lossy().into_owned())
        .collect::<Vec<_>>()
        .join("/"))
}

fn run_artifact(file: &Path, a: &Args) -> Result<bool, String> {
    let bib = artifact::read_file(file, a.kind)
        .map_err(|e| format!("cannot read {}: {}", file.display(), e))?
        .map_err(|e| format!("{}: {}", file.display(), e))?;
    let r = artifact::check(&file.display().to_string(), &bib);
    let text = if a.json {
        report::artifact_json(&r)
    } else {
        report::artifact_text(&r)
    };
    let _ = std::io::stdout().write_all(text.as_bytes());
    Ok(r.alerts.is_empty())
}

fn run(a: Args) -> Result<bool, String> {
    if let Some(f) = &a.artifact {
        return run_artifact(f, &a);
    }
    let path = a
        .path
        .canonicalize()
        .map_err(|e| format!("cannot read {}: {}", a.path.display(), e))?;
    let is_file = path.is_file();
    if is_file && !path.to_string_lossy().ends_with(SUFFIX) {
        return Err(format!("{} is not a file *{}", a.path.display(), SUFFIX));
    }
    let dir = match &a.dir {
        Some(d) => d.clone(),
        None => default_dir(&path),
    };
    let dir = dir
        .canonicalize()
        .map_err(|e| format!("cannot read {}: {}", dir.display(), e))?;
    let rel = relative(&path, &dir)?;
    let store = Store::load(&dir)?;
    for (p, why) in &store.skipped {
        eprintln!("warning: {} is not a descriptor file: {}", p, why);
    }

    // The descriptors to start from.
    let roots: Vec<String> = if is_file {
        match store.entries.iter().find(|e| e.path == rel) {
            Some(e) => vec![e.id.clone()],
            None => {
                let why = store
                    .skipped
                    .iter()
                    .find(|(p, _)| *p == rel)
                    .map(|(_, w)| w.as_str())
                    .unwrap_or("it is not in the folder");
                return Err(format!(
                    "{} is not a descriptor file: {}",
                    a.path.display(),
                    why
                ));
            }
        }
    } else {
        let prefix = if rel.is_empty() {
            String::new()
        } else {
            format!("{}/", rel)
        };
        store
            .entries
            .iter()
            .filter(|e| e.path.starts_with(&prefix))
            .map(|e| e.id.clone())
            .collect()
    };
    if roots.is_empty() {
        return Err(format!("no file {} in {}", SUFFIX, a.path.display()));
    }

    // The stones.
    let mut stone_ids = a.stones.clone();
    if stone_ids.is_empty() {
        match store
            .entries
            .iter()
            .find(|e| e.path == "documents/stone.descriptor")
        {
            Some(e) => stone_ids.push(e.id.clone()),
            None => {
                return Err(format!(
                    "--stone is missing, and {} has no documents/stone.descriptor",
                    dir.display()
                ))
            }
        }
    }

    let mut words = HashSet::new();
    for s in &stone_ids {
        let e = store
            .get(s)
            .ok_or(format!("the stone {} is not in {}", s, dir.display()))?;
        let bytes = e.bytes().map_err(|e| format!("stone {}: {}", s, e))?;
        let w = stone::vocabulary(&bytes).map_err(|e| format!("stone {}: {}", s, e))?;
        words.extend(w);
    }
    let vocabulary = Vocabulary { words };

    // The classes of the lexicons.
    let mut lexicon_ids = a.lexicons.clone();
    if lexicon_ids.is_empty() {
        match store
            .entries
            .iter()
            .find(|e| e.path == "classes/lexicon.descriptor")
        {
            Some(e) => lexicon_ids.push(e.id.clone()),
            None => eprintln!(
                "warning: --lexicon is missing, and {} has no classes/lexicon.descriptor: no lexicon defines a word",
                dir.display()
            ),
        }
    }
    for l in &lexicon_ids {
        let e = store.get(l).ok_or(format!(
            "the lexicon class {} is not in {}",
            l,
            dir.display()
        ))?;
        let bytes = e
            .bytes()
            .map_err(|e| format!("lexicon class {}: {}", l, e))?;
        if probe_check::formal::parse(&bytes).class.is_some() {
            return Err(format!(
                "{} is not a class descriptor: its formal has a line `class=`",
                l
            ));
        }
    }
    let stones: HashSet<String> = stone_ids.iter().cloned().collect();
    let lexicons: HashSet<String> = lexicon_ids.iter().cloned().collect();
    let checker = Checker::new(&store, &vocabulary, &stones, &lexicons);
    let r = checker.run_many(&a.path.display().to_string(), &roots);
    let ctx = report::Context {
        vocabulary_size: vocabulary.words.len(),
        stones: &stone_ids,
        lexicons: &lexicon_ids,
    };
    let text = if a.json {
        report::json(&r, &ctx)
    } else {
        report::text(&r, &ctx)
    };
    // A closed pipe (for example `| head`) is not an error of the check.
    let _ = std::io::stdout().write_all(text.as_bytes());
    Ok(r.alerts.is_empty())
}

fn main() -> ExitCode {
    match parse_args() {
        Ok(None) => {
            println!("{}", USAGE);
            ExitCode::SUCCESS
        }
        Ok(Some(a)) => match run(a) {
            Ok(true) => ExitCode::SUCCESS,
            Ok(false) => ExitCode::from(1),
            Err(e) => {
                eprintln!("error: {}", e);
                ExitCode::from(2)
            }
        },
        Err(e) => {
            eprintln!("error: {}\n\n{}", e, USAGE);
            ExitCode::from(2)
        }
    }
}
