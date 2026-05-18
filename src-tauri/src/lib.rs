use serde::Serialize;
use std::{
    env,
    fs::{self, File},
    net::{SocketAddr, TcpListener, TcpStream},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::Mutex,
    thread,
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager, State};

#[derive(Default)]
struct BackendState {
    inner: Mutex<Option<BackendProcess>>,
}

struct BackendProcess {
    child: Child,
    info: BackendInfo,
}

#[derive(Clone, Serialize)]
struct BackendInfo {
    url: String,
    port: u16,
    runtime_dir: String,
    log_path: String,
    uv_path: String,
}

#[tauri::command]
fn start_backend(app: AppHandle, state: State<'_, BackendState>) -> Result<BackendInfo, String> {
    if let Some(info) = reuse_running_backend(&state)? {
        return Ok(info);
    }

    let runtime_dir = resolve_runtime_dir(&app)?;
    ensure_client_dirs()?;

    let uv_path = find_uv().ok_or_else(|| {
        "uv was not found. Run install.sh first, or install uv at /opt/homebrew/bin/uv.".to_string()
    })?;

    let port = choose_port()?;
    let url = format!("http://127.0.0.1:{port}");
    let log_path = streamlit_log_path(&app)?;

    let stdout = File::create(&log_path)
        .map_err(|err| format!("Could not create Streamlit log: {err}"))?;
    let stderr = stdout
        .try_clone()
        .map_err(|err| format!("Could not attach Streamlit stderr log: {err}"))?;

    let mut child = Command::new(&uv_path)
        .current_dir(&runtime_dir)
        .env("PYTHONUNBUFFERED", "1")
        .env("SUB_ROSA_DESKTOP", "1")
        .arg("run")
        .arg("streamlit")
        .arg("run")
        .arg("src/sub_rosa/app.py")
        .arg("--server.headless=true")
        .arg("--server.address=127.0.0.1")
        .arg(format!("--server.port={port}"))
        .arg("--browser.gatherUsageStats=false")
        .stdin(Stdio::null())
        .stdout(Stdio::from(stdout))
        .stderr(Stdio::from(stderr))
        .spawn()
        .map_err(|err| format!("Could not start Streamlit via {}: {err}", uv_path.display()))?;

    wait_for_port(port, &mut child, &log_path)?;

    let info = BackendInfo {
        url,
        port,
        runtime_dir: runtime_dir.display().to_string(),
        log_path: log_path.display().to_string(),
        uv_path: uv_path.display().to_string(),
    };

    let mut guard = state
        .inner
        .lock()
        .map_err(|_| "Backend state lock was poisoned.".to_string())?;
    *guard = Some(BackendProcess {
        child,
        info: info.clone(),
    });

    Ok(info)
}

#[tauri::command]
fn stop_backend(state: State<'_, BackendState>) {
    stop_backend_state(&state);
}

pub fn run() {
    tauri::Builder::default()
        .manage(BackendState::default())
        .invoke_handler(tauri::generate_handler![start_backend, stop_backend])
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app, event| {
            if matches!(event, tauri::RunEvent::ExitRequested { .. }) {
                let state = app.state::<BackendState>();
                stop_backend_state(&state);
            }
        });
}

fn reuse_running_backend(state: &State<'_, BackendState>) -> Result<Option<BackendInfo>, String> {
    let mut guard = state
        .inner
        .lock()
        .map_err(|_| "Backend state lock was poisoned.".to_string())?;

    if let Some(process) = guard.as_mut() {
        match process.child.try_wait() {
            Ok(None) => return Ok(Some(process.info.clone())),
            Ok(Some(_status)) => {}
            Err(err) => return Err(format!("Could not inspect Streamlit process: {err}")),
        }
    }

    *guard = None;
    Ok(None)
}

fn stop_backend_state(state: &BackendState) {
    if let Ok(mut guard) = state.inner.lock() {
        if let Some(mut process) = guard.take() {
            let _ = process.child.kill();
            let _ = process.child.wait();
        }
    }
}

fn resolve_runtime_dir(app: &AppHandle) -> Result<PathBuf, String> {
    if let Some(path) = env_project_dir("SUB_ROSA_HOME") {
        return Ok(path);
    }

    if let Some(home) = home_dir() {
        let installed_repo = home.join("Applications/sub-rosa");
        if is_project_dir(&installed_repo) {
            return Ok(installed_repo);
        }
    }

    if cfg!(debug_assertions) {
        let dev_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .ok_or_else(|| "Could not resolve development project root.".to_string())?
            .to_path_buf();
        if is_project_dir(&dev_root) {
            return Ok(dev_root);
        }
    }

    let resource_runtime = app
        .path()
        .resource_dir()
        .map_err(|err| format!("Could not locate bundled resources: {err}"))?
        .join("sub-rosa");
    if !is_project_dir(&resource_runtime) {
        return Err(format!(
            "Bundled Sub Rosa runtime is missing at {}.",
            resource_runtime.display()
        ));
    }

    let app_data_dir = app
        .path()
        .app_data_dir()
        .map_err(|err| format!("Could not locate app data directory: {err}"))?;
    let writable_runtime = app_data_dir.join("runtime");
    sync_runtime_copy(app, &resource_runtime, &writable_runtime)?;
    Ok(writable_runtime)
}

fn env_project_dir(name: &str) -> Option<PathBuf> {
    env::var_os(name)
        .map(PathBuf::from)
        .filter(|path| is_project_dir(path))
}

fn is_project_dir(path: &Path) -> bool {
    path.join("pyproject.toml").is_file() && path.join("src/sub_rosa/app.py").is_file()
}

fn sync_runtime_copy(app: &AppHandle, source: &Path, destination: &Path) -> Result<(), String> {
    let marker_path = destination.join(".sub_rosa_desktop_version");
    let expected_version = app.package_info().version.to_string();
    let existing_version = fs::read_to_string(&marker_path).unwrap_or_default();

    if is_project_dir(destination) && existing_version == expected_version {
        return Ok(());
    }

    fs::create_dir_all(destination)
        .map_err(|err| format!("Could not create runtime directory: {err}"))?;
    copy_dir_contents(source, destination)
        .map_err(|err| format!("Could not copy bundled runtime: {err}"))?;
    fs::write(marker_path, expected_version)
        .map_err(|err| format!("Could not write runtime version marker: {err}"))?;
    Ok(())
}

fn copy_dir_contents(source: &Path, destination: &Path) -> std::io::Result<()> {
    for entry in fs::read_dir(source)? {
        let entry = entry?;
        let entry_path = entry.path();
        let destination_path = destination.join(entry.file_name());
        let file_type = entry.file_type()?;

        if file_type.is_dir() {
            fs::create_dir_all(&destination_path)?;
            copy_dir_contents(&entry_path, &destination_path)?;
        } else if file_type.is_file() {
            if let Some(parent) = destination_path.parent() {
                fs::create_dir_all(parent)?;
            }
            fs::copy(&entry_path, &destination_path)?;
        }
    }
    Ok(())
}

fn ensure_client_dirs() -> Result<(), String> {
    let Some(home) = home_dir() else {
        return Ok(());
    };

    for path in [home.join("sub_rosa_inputs"), home.join("sub_rosa_outputs")] {
        fs::create_dir_all(&path)
            .map_err(|err| format!("Could not create {}: {err}", path.display()))?;
    }
    Ok(())
}

fn find_uv() -> Option<PathBuf> {
    let mut candidates = Vec::new();

    if let Some(path) = env::var_os("UV").map(PathBuf::from) {
        candidates.push(path);
    }
    candidates.push(PathBuf::from("uv"));
    candidates.push(PathBuf::from("/opt/homebrew/bin/uv"));
    candidates.push(PathBuf::from("/usr/local/bin/uv"));

    if let Some(home) = home_dir() {
        candidates.push(home.join(".local/bin/uv"));
    }

    candidates
        .into_iter()
        .find(|candidate| command_succeeds(candidate, "--version"))
}

fn command_succeeds(command: &Path, arg: &str) -> bool {
    Command::new(command)
        .arg(arg)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|status| status.success())
        .unwrap_or(false)
}

fn choose_port() -> Result<u16, String> {
    for port in 8501..8600 {
        if TcpListener::bind(("127.0.0.1", port)).is_ok() {
            return Ok(port);
        }
    }
    Err("No open local port found in 8501-8599.".to_string())
}

fn streamlit_log_path(app: &AppHandle) -> Result<PathBuf, String> {
    let log_dir = app
        .path()
        .app_data_dir()
        .map_err(|err| format!("Could not locate app data directory: {err}"))?
        .join("logs");
    fs::create_dir_all(&log_dir)
        .map_err(|err| format!("Could not create log directory: {err}"))?;
    Ok(log_dir.join("streamlit.log"))
}

fn wait_for_port(port: u16, child: &mut Child, log_path: &Path) -> Result<(), String> {
    let address = SocketAddr::from(([127, 0, 0, 1], port));
    let deadline = Instant::now() + Duration::from_secs(900);

    while Instant::now() < deadline {
        match child.try_wait() {
            Ok(Some(status)) => {
                return Err(format!(
                    "Streamlit exited before it opened port {port} ({status}). Log: {}",
                    log_path.display()
                ));
            }
            Ok(None) => {}
            Err(err) => {
                return Err(format!(
                    "Could not inspect Streamlit startup status: {err}. Log: {}",
                    log_path.display()
                ));
            }
        }

        if TcpStream::connect_timeout(&address, Duration::from_millis(300)).is_ok() {
            return Ok(());
        }

        thread::sleep(Duration::from_millis(500));
    }

    Err(format!(
        "Timed out waiting for Streamlit on port {port}. Log: {}",
        log_path.display()
    ))
}

fn home_dir() -> Option<PathBuf> {
    env::var_os("HOME").map(PathBuf::from)
}
