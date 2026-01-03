#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Duration;

use tauri::{Manager, State};

struct BackendState(Mutex<Option<Child>>);

fn wait_for_health(api_url: &str, insecure: bool) -> bool {
    let client = match reqwest::blocking::ClientBuilder::new()
        .danger_accept_invalid_certs(insecure)
        .build()
    {
        Ok(client) => client,
        Err(_) => return false,
    };
    for _ in 0..40 {
        if let Ok(resp) = client.get(format!("{}/health", api_url)).send() {
            if resp.status().is_success() {
                return true;
            }
        }
        std::thread::sleep(Duration::from_millis(500));
    }
    false
}

fn start_backend(state: &State<BackendState>, repo_root: &str, runtime_dir: &str, port: &str) {
    let mut guard = state.0.lock().expect("backend lock");
    if guard.is_some() {
        return;
    }
    let python = std::env::var("OMNISYSTEM_PYTHON").unwrap_or_else(|_| "python".into());
    let mut cmd = Command::new(python);
    cmd.arg("-m")
        .arg("omnisystem.packages.data_core.api.http")
        .current_dir(repo_root)
        .env("OMNISYSTEM_RUNTIME_DIR", runtime_dir)
        .env("OMNISYSTEM_PORT", port)
        .env("PYTHONPATH", repo_root)
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    if let Ok(child) = cmd.spawn() {
        *guard = Some(child);
    }
}

fn stop_backend(state: &State<BackendState>) {
    let mut guard = state.0.lock().expect("backend lock");
    if let Some(mut child) = guard.take() {
        let _ = child.kill();
    }
}

fn main() {
    tauri::Builder::default()
        .manage(BackendState(Mutex::new(None)))
        .setup(|app| {
            let repo_root = std::env::current_dir()
                .ok()
                .and_then(|path| path.to_str().map(|s| s.to_string()))
                .unwrap_or_else(|| ".".into());
            let runtime_dir =
                std::env::var("OMNISYSTEM_RUNTIME_DIR").unwrap_or(format!("{}/.runtime", repo_root));
            let port = std::env::var("OMNISYSTEM_PORT").unwrap_or_else(|_| "7788".into());
            let api_url = std::env::var("OMNISYSTEM_API_URL")
                .unwrap_or_else(|_| format!("https://127.0.0.1:{}", port));
            let insecure = std::env::var("OMNISYSTEM_INSECURE_TLS").unwrap_or_default() == "1";

            start_backend(&app.state::<BackendState>(), &repo_root, &runtime_dir, &port);

            if let Some(window) = app.get_window("main") {
                let init_script = format!("window.__OMNISYSTEM_API_URL__ = {:?};", api_url);
                let _ = window.eval(&init_script);
                let window = window.clone();
                std::thread::spawn(move || {
                    if wait_for_health(&api_url, insecure) {
                        let _ = window.show();
                    }
                });
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { .. } = event {
                let state: State<BackendState> = window.app_handle().state();
                stop_backend(&state);
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
