//! `velopyjsx` - compile a PyJSX view and run it in a Veloasm WASM viewer.
//!
//! The bridge lives here; the viewer mounts the emitted `view.json` with the
//! Veloasm crate from a sibling checkout (override with `VELOASM_PATH`).

use anyhow::{Context, Result};
use clap::{Args, Parser, Subcommand};
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::Arc;

mod diag;

const VELO_CARGO: &str = include_str!("../python-template/Cargo.toml.tmpl");
const VELO_INDEX: &str = include_str!("../python-template/index.html");
const VELO_LIB: &str = include_str!("../python-template/lib.rs");
const VELO_DEFAULT_CSS: &str = include_str!("../python-template/default.css");

const NEW_APP_PX: &str = include_str!("../new-template/app.px");
const NEW_APP_CSS: &str = include_str!("../new-template/app.css");
const NEW_PYPROJECT: &str = include_str!("../new-template/pyproject.toml");
const NEW_README: &str = include_str!("../new-template/README.md");
const NEW_RUN: &str = include_str!("../new-template/run.py");
const NEW_GITIGNORE: &str = include_str!("../new-template/.gitignore");

#[derive(Parser)]
#[command(
    name = "velopyjsx",
    about = "velopyjsx - compile PyJSX views for Veloasm",
    long_about = "Compile a .px view to velo_ast View JSON, then build or serve\n\
                  a generated Veloasm WASM viewer with Trunk."
)]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Args)]
struct BuildOptions {
    /// Python interpreter that has velo-pyjsx installed
    #[arg(long, value_name = "PYTHON")]
    python: Option<String>,

    /// Directory for the generated Veloasm viewer
    #[arg(long, value_name = "DIR")]
    out: Option<PathBuf>,

    /// Entry callable in the .px file
    #[arg(long, default_value = "App", value_name = "NAME")]
    entry: String,
}

#[derive(Subcommand)]
enum Commands {
    /// Scaffold a new PyJSX app from the template
    New {
        /// Name of the new app (used as directory name)
        name: String,

        /// Parent directory for the new app (defaults to the current directory)
        #[arg(long, value_name = "DIR")]
        dir: Option<PathBuf>,
    },
    /// Build a .px view into a Veloasm WASM bundle
    Build {
        /// Python/JSX source file (.px or # coding: jsx .py)
        source: PathBuf,

        #[command(flatten)]
        options: BuildOptions,
    },
    /// Build a .px view and serve it with trunk serve --watch
    Dev {
        /// Python/JSX source file (.px or # coding: jsx .py)
        source: PathBuf,

        #[command(flatten)]
        options: BuildOptions,
    },
}

fn main() -> Result<()> {
    let cli = Cli::parse();
    match cli.command {
        Commands::New { name, dir } => cmd_new(&name, dir.as_deref()),
        Commands::Build { source, options } => cmd_build(&source, &options),
        Commands::Dev { source, options } => cmd_dev(&source, &options),
    }
}

fn cmd_new(name: &str, dir: Option<&Path>) -> Result<()> {
    if !name
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
    {
        anyhow::bail!(
            "Invalid name '{}': use only alphanumeric, dash, or underscore",
            name
        );
    }

    let cwd = env::current_dir().context("Failed to determine current directory")?;
    let root = match dir {
        Some(dir) if dir.is_absolute() => dir.to_path_buf(),
        Some(dir) => cwd.join(dir),
        None => cwd,
    };
    let target = root.join(name);
    if target.exists() {
        anyhow::bail!("{} already exists", target.display());
    }
    fs::create_dir_all(&target)
        .with_context(|| format!("Failed to create {}", target.display()))?;

    let slug = slug(name);
    let files = [
        ("app.px", NEW_APP_PX),
        ("app.css", NEW_APP_CSS),
        ("pyproject.toml", NEW_PYPROJECT),
        ("README.md", NEW_README),
        ("run.py", NEW_RUN),
        (".gitignore", NEW_GITIGNORE),
    ];
    for (file, template) in files {
        let content = template
            .replace("__NAME__", name)
            .replace("__SLUG__", &slug);
        fs::write(target.join(file), content)
            .with_context(|| format!("Failed to write {}", target.join(file).display()))?;
    }

    println!("  Created PyJSX app '{}' at {}", name, target.display());
    println!("  Next steps:");
    println!("    cd {}", name);
    println!("    python run.py");
    Ok(())
}

fn cmd_dev(source: &Path, options: &BuildOptions) -> Result<()> {
    let project = prepare_viewer(source, options)?;
    let index = project.join("index.html");
    println!("  Starting dev server for {}...", index.display());
    println!("  (Ctrl+C to stop)");
    serve_trunk(&project, &index)
}

fn cmd_build(source: &Path, options: &BuildOptions) -> Result<()> {
    let project = prepare_viewer(source, options)?;
    let index = project.join("index.html");
    println!("  Building {} for production...", index.display());
    build_trunk(&project, &index)?;
    println!(
        "  Build complete. Python view output in {}",
        project.join("dist").display()
    );
    Ok(())
}

fn serve_trunk(dir: &Path, index: &Path) -> Result<()> {
    let mut cmd = Command::new("trunk");
    cmd.arg("serve")
        .arg("--watch")
        .arg(dir)
        .arg(index)
        .current_dir(dir)
        .stderr(Stdio::piped());
    if std::env::var_os("NO_COLOR").is_none() {
        cmd.env("CARGO_TERM_COLOR", "always")
            .env("CLICOLOR_FORCE", "1");
    }
    let mut child = cmd
        .spawn()
        .with_context(|| "Failed to run trunk serve. Is trunk installed? (cargo install trunk)")?;

    let diags = diag::DiagState::new();
    match diag::serve(Arc::clone(&diags)) {
        Ok(()) => println!(
            "  Diagnostics sidecar at http://127.0.0.1:{}/_veloasm/diagnostics",
            diag::DIAG_PORT
        ),
        Err(e) => eprintln!(
            "  (diagnostics sidecar unavailable: {e}; overlay falls back to Trunk's summary)"
        ),
    }
    if let Some(stderr) = child.stderr.take() {
        diag::pump_trunk_stderr(stderr, diags);
    }

    let status = child
        .wait()
        .with_context(|| "Failed to wait on trunk serve")?;
    if !status.success() {
        anyhow::bail!("trunk serve exited with status {}", status);
    }
    Ok(())
}

fn build_trunk(dir: &Path, index: &Path) -> Result<()> {
    let status = Command::new("trunk")
        .arg("build")
        .arg(index)
        .arg("--release")
        .current_dir(dir)
        .status()
        .with_context(|| "Failed to run trunk build. Is trunk installed? (cargo install trunk)")?;
    if !status.success() {
        anyhow::bail!("trunk build exited with status {}", status);
    }
    println!("  Build complete. Output in {}", dir.join("dist").display());
    Ok(())
}

fn prepare_viewer(source: &Path, options: &BuildOptions) -> Result<PathBuf> {
    if !is_py_view(source) {
        anyhow::bail!("expected a .px source file, got {}", source.display());
    }

    let project = viewer_dir(source, options.out.as_deref())?;
    fs::create_dir_all(project.join("public"))
        .with_context(|| format!("Failed to create {}", project.join("public").display()))?;
    fs::create_dir_all(project.join("src"))
        .with_context(|| format!("Failed to create {}", project.join("src").display()))?;

    let velo = velo_crate_path()?;
    if !velo.join("Cargo.toml").exists() {
        anyhow::bail!(
            "Cannot locate the veloasm crate at {}. Set VELOASM_PATH to the Veloasm checkout.",
            velo.display()
        );
    }

    let package = viewer_package_name(source);
    let velo_path = velo.to_string_lossy().replace('\\', "/");
    let cargo = VELO_CARGO
        .replace("__PACKAGE__", &package)
        .replace("__VELO_PATH__", &velo_path);

    fs::write(project.join("Cargo.toml"), cargo)?;
    fs::write(project.join("index.html"), VELO_INDEX)?;
    fs::write(project.join("src").join("lib.rs"), VELO_LIB)?;
    fs::write(project.join("public").join("view.css"), viewer_css(source)?)?;

    build_python_view(source, &project, options)?;
    println!(
        "  Python view {} -> {}",
        source.display(),
        project.display()
    );
    Ok(project)
}

fn build_python_view(source: &Path, project: &Path, options: &BuildOptions) -> Result<()> {
    let python = options
        .python
        .clone()
        .or_else(|| {
            env::var("VELO_PYTHON")
                .ok()
                .filter(|value| !value.is_empty())
        })
        .unwrap_or_else(default_python);
    let output = project.join("public").join("view.json");

    println!(
        "  Python: {} -m velo_pyjsx build {}",
        python,
        source.display()
    );
    let status = Command::new(&python)
        .arg("-m")
        .arg("velo_pyjsx")
        .arg("build")
        .arg(source)
        .arg("--entry")
        .arg(&options.entry)
        .arg("--pretty")
        .arg("--check")
        .arg("--strict")
        .arg("-o")
        .arg(&output)
        .status()
        .with_context(|| {
            format!(
                "Failed to run `{python}`. Install velo-pyjsx with \
                 `{python} -m pip install -e .` from the VeloPyJSX root, or pass --python."
            )
        })?;

    if !status.success() {
        anyhow::bail!(
            "Python view build failed. Is velo-pyjsx installed for `{python}`? \
             Try `{python} -m pip install -e .` or pass --python."
        );
    }
    Ok(())
}

fn viewer_dir(source: &Path, out: Option<&Path>) -> Result<PathBuf> {
    if let Some(out) = out {
        if out.is_absolute() {
            return Ok(out.to_path_buf());
        }
        return Ok(env::current_dir()
            .context("Failed to determine current directory")?
            .join(out));
    }
    let stem = source
        .file_stem()
        .and_then(|value| value.to_str())
        .unwrap_or("view");
    Ok(repo_root()?.join("target").join("velopyjsx").join(stem))
}

fn viewer_css(source: &Path) -> Result<String> {
    let Some(dir) = source.parent() else {
        return Ok(VELO_DEFAULT_CSS.to_string());
    };

    let mut candidates = vec![source.with_extension("css")];
    candidates.push(dir.join("view.css"));
    candidates.push(dir.join("style.css"));

    for path in candidates {
        if path.is_file() {
            return fs::read_to_string(&path)
                .with_context(|| format!("Failed to read {}", path.display()));
        }
    }
    Ok(VELO_DEFAULT_CSS.to_string())
}

fn viewer_package_name(source: &Path) -> String {
    let stem = source
        .file_stem()
        .and_then(|value| value.to_str())
        .unwrap_or("view");
    format!("velopyjsx-view-{}", slug(stem))
}

fn slug(value: &str) -> String {
    let mut out = String::new();
    for ch in value.chars() {
        if ch.is_ascii_alphanumeric() {
            out.push(ch.to_ascii_lowercase());
        } else if !out.ends_with('-') {
            out.push('-');
        }
    }
    let out = out.trim_matches('-');
    if out.is_empty() {
        "view".to_string()
    } else {
        out.to_string()
    }
}

fn default_python() -> String {
    if cfg!(windows) {
        "python".to_string()
    } else {
        "python3".to_string()
    }
}

fn is_py_view(path: &Path) -> bool {
    path.extension()
        .and_then(|value| value.to_str())
        .is_some_and(|extension| extension.eq_ignore_ascii_case("px"))
}

fn velo_crate_path() -> Result<PathBuf> {
    if let Some(value) = env::var_os("VELOASM_PATH") {
        return Ok(PathBuf::from(value).join("crates").join("velo"));
    }
    let repo = repo_root()?;
    let parent = repo.parent().context("repo root has no parent")?;
    Ok(parent.join("Veloasm").join("crates").join("velo"))
}

fn repo_root() -> Result<PathBuf> {
    // CARGO_MANIFEST_DIR is <repo>/tools/pyjsx-tools, so go up two levels.
    let manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    Ok(manifest.parent().unwrap().parent().unwrap().to_path_buf())
}
