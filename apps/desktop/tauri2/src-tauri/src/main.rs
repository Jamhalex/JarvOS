#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use tauri::Manager;

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let api_url = std::env::var("OMNISYSTEM_API_URL").unwrap_or_default();

            if let Some(window) = app.get_window("main") {
                let init_script = format!("window.__OMNISYSTEM_API_URL__ = {:?};", api_url);
                let _ = window.eval(&init_script);
                let _ = window.show();
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
