use probe_check::artifact::{self, Kind};
use probe_check::check::{Checker, Vocabulary, VocabularySource};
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
  --words <file>    take the words from the file (one for each line) and do not decode the
                    stones. The check is then not a full test of the probe.
  --schema <file>   a file whose names (message, field, RPC) are defined by the schema, for
                    example celaut.proto. It can repeat.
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
    words: Option<PathBuf>,
    schema: Vec<PathBuf>,
    json: bool,
}

fn parse_args() -> Result<Option<Args>, String> {
    let mut it = std::env::args().skip(1);
    let (mut path, mut dir, mut words) = (None, None, None);
    let (mut artifact, mut kind) = (None, Kind::Service);
    let (mut stones, mut schema, mut json) = (Vec::new(), Vec::new(), false);
    while let Some(a) = it.next() {
        let mut value = |name: &str| it.next().ok_or(format!("{} needs a value", name));
        match a.as_str() {
            "-h" | "--help" => return Ok(None),
            "--dir" => dir = Some(PathBuf::from(value("--dir")?)),
            "--stone" => stones.push(value("--stone")?),
            "--words" => words = Some(PathBuf::from(value("--words")?)),
            "--schema" => schema.push(PathBuf::from(value("--schema")?)),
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
        words,
        schema,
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
    let data = std::fs::read(file).map_err(|e| format!("cannot read {}: {}", file.display(), e))?;
    let bib = artifact::read(&data, a.kind).map_err(|e| format!("{}: {}", file.display(), e))?;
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

    let words_file = a.words.as_ref().map(|p| p.display().to_string());
    let vocabulary = match &a.words {
        Some(file) => {
            let text = std::fs::read_to_string(file)
                .map_err(|e| format!("cannot read {}: {}", file.display(), e))?;
            let words = text
                .lines()
                .map(|l| l.trim().to_ascii_lowercase())
                .filter(|l| !l.is_empty())
                .collect();
            Vocabulary {
                words,
                source: VocabularySource::File,
            }
        }
        None => {
            let mut words = HashSet::new();
            for s in &stone_ids {
                let e =
                    store
                        .get(s)
                        .ok_or(format!("the stone {} is not in {}", s, dir.display()))?;
                let w = stone::vocabulary(&e.formal).map_err(|e| format!("stone {}: {}", s, e))?;
                words.extend(w);
            }
            Vocabulary {
                words,
                source: VocabularySource::Stone,
            }
        }
    };
    let mut schema_names = HashSet::new();
    for file in &a.schema {
        let data =
            std::fs::read(file).map_err(|e| format!("cannot read {}: {}", file.display(), e))?;
        schema_names.extend(probe_check::schema::names_of(&data));
    }
    let stones: HashSet<String> = stone_ids.into_iter().collect();
    let checker = Checker::new(&store, &vocabulary, &stones, &schema_names);
    let r = checker.run_many(&a.path.display().to_string(), &roots);
    let ctx = report::Context {
        vocabulary_source: vocabulary.source,
        vocabulary_size: vocabulary.words.len(),
        words_file: words_file.as_deref(),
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
