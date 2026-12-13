#![windows_subsystem = "windows"]

use std::env;
use std::fs;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const MB_OK: u32 = 0x0000_0000;
const MB_ICONERROR: u32 = 0x0000_0010;

#[link(name = "user32")]
extern "system" {
    fn MessageBoxW(hwnd: *mut core::ffi::c_void, text: *const u16, caption: *const u16, utype: u32) -> i32;
}

fn show_error_box(title: &str, body: &str) {
    let mut t: Vec<u16> = title.encode_utf16().collect();
    t.push(0);
    let mut b: Vec<u16> = body.encode_utf16().collect();
    b.push(0);
    unsafe {
        MessageBoxW(std::ptr::null_mut(), b.as_ptr(), t.as_ptr(), MB_OK | MB_ICONERROR);
    }
}

fn has_qwen_dir(dir: &Path) -> bool {
    if !dir.is_dir() || !dir.join("config.json").is_file() {
        return false;
    }
    if let Ok(entries) = fs::read_dir(dir) {
        for ent in entries.flatten() {
            if let Some(ext) = ent.path().extension() {
                if ext == "safetensors" {
                    return true;
                }
            }
        }
    }
    false
}

fn has_qwen_model(root: &Path, dir_name: &str, hf_cache_name: &str) -> bool {
    if has_qwen_dir(&root.join("models").join(dir_name)) {
        return true;
    }
    if let Ok(profile) = env::var("USERPROFILE") {
        let snaps = PathBuf::from(profile)
            .join(".cache")
            .join("huggingface")
            .join("hub")
            .join(hf_cache_name)
            .join("snapshots");
        if let Ok(entries) = fs::read_dir(snaps) {
            for ent in entries.flatten() {
                if has_qwen_dir(&ent.path()) {
                    return true;
                }
            }
        }
    }
    false
}

fn is_setup_ready(root: &Path) -> bool {
    if !root.join(".setup_complete").is_file() {
        return false;
    }
    if !root.join(".venv_app").join("Scripts").join("pythonw.exe").is_file() {
        return false;
    }
    if !root.join(".venv_tts").join("Scripts").join("python.exe").is_file() {
        return false;
    }
    if !has_qwen_model(root, "Qwen3-TTS-12Hz-1.7B-Base", "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base") {
        return false;
    }
    if !has_qwen_model(
        root,
        "Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        "models--Qwen--Qwen3-TTS-12Hz-1.7B-VoiceDesign",
    ) {
        return false;
    }

    let idx = root.join("models").join("IndexTTS-2");
    let aux = idx.join("hf_cache");
    let required = [
        idx.join("config.yaml"),
        idx.join("gpt.pth"),
        idx.join("s2mel.pth"),
        aux.join("bigvgan").join("config.json"),
        aux.join("bigvgan").join("bigvgan_generator.pt"),
        aux.join("campplus_cn_common.bin"),
        aux.join("semantic_codec_model.safetensors"),
        aux.join("w2v-bert-2.0").join("model.safetensors"),
    ];
    required.iter().all(|p| p.is_file())
}

fn python_works(exe: &str, prefix_args: &[&str]) -> bool {
    let mut cmd = Command::new(exe);
    for a in prefix_args {
        cmd.arg(a);
    }
    cmd.arg("-c")
        .arg("import sys, tkinter; assert sys.version_info >= (3, 10)")
        .creation_flags(CREATE_NO_WINDOW)
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    matches!(cmd.status(), Ok(st) if st.success())
}

fn find_bootstrap_python(root: &Path) -> Option<(String, Vec<String>)> {
    let venv_pyw = root.join(".venv_app").join("Scripts").join("pythonw.exe");
    if venv_pyw.is_file() {
        let s = venv_pyw.to_string_lossy().to_string();
        if python_works(&s, &[]) {
            return Some((s, vec![]));
        }
    }

    let venv_py = root.join(".venv_app").join("Scripts").join("python.exe");
    if venv_py.is_file() {
        let s = venv_py.to_string_lossy().to_string();
        if python_works(&s, &[]) {
            return Some((s, vec![]));
        }
    }

    for (cmd, args) in [
        ("pyw.exe", vec!["-3.13"]),
        ("pyw.exe", vec!["-3"]),
        ("pythonw.exe", vec![]),
        ("py.exe", vec!["-3.13"]),
        ("py.exe", vec!["-3"]),
        ("python.exe", vec![]),
    ] {
        if python_works(cmd, &args) {
            return Some((cmd.to_string(), args.into_iter().map(|s| s.to_string()).collect()));
        }
    }

    if let Ok(local_app) = env::var("LOCALAPPDATA") {
        for ver in ["Python313", "Python312", "Python311", "Python310"] {
            let p = PathBuf::from(&local_app).join("Programs").join("Python").join(ver).join("pythonw.exe");
            if p.is_file() {
                let s = p.to_string_lossy().to_string();
                if python_works(&s, &[]) {
                    return Some((s, vec![]));
                }
            }
        }
    }
    None
}

fn build_child_path(root: &Path) -> String {
    let cur = env::var("PATH").unwrap_or_default();
    format!(
        "{};{};{}",
        root.join("bin").display(),
        root.join("replay_app").display(),
        cur
    )
}

fn main() {
    let exe_path = match env::current_exe() {
        Ok(p) => p,
        Err(e) => {
            show_error_box("TRPG-Replay Studio 启动失败", &format!("无法获取当前程序路径: {e}"));
            return;
        }
    };
    let root = match exe_path.parent() {
        Some(p) => p.to_path_buf(),
        None => {
            show_error_box("TRPG-Replay Studio 启动失败", "无法确定程序根目录。");
            return;
        }
    };

    let child_path = build_child_path(&root);

    if is_setup_ready(&root) {
        let pyw = root.join(".venv_app").join("Scripts").join("pythonw.exe");
        let desktop = root.join("studio_server").join("desktop.py");
        let res = Command::new(&pyw)
            .arg(&desktop)
            .current_dir(&root)
            .env("PATH", &child_path)
            .creation_flags(CREATE_NO_WINDOW)
            .spawn();
        if let Err(e) = res {
            show_error_box("TRPG-Replay Studio 启动失败", &format!("无法启动桌面端 ({}): {e}", pyw.display()));
        }
        return;
    }

    let bootstrap = root.join("scripts").join("bootstrap_gui.py");
    if !bootstrap.is_file() {
        show_error_box(
            "TRPG-Replay Studio 启动失败",
            &format!("未找到初始化向导脚本：{}", bootstrap.display()),
        );
        return;
    }

    match find_bootstrap_python(&root) {
        Some((py_exe, prefix_args)) => {
            let mut cmd = Command::new(&py_exe);
            for a in prefix_args {
                cmd.arg(a);
            }
            cmd.arg(&bootstrap)
                .current_dir(&root)
                .env("PATH", &child_path)
                .creation_flags(CREATE_NO_WINDOW);
            if let Err(e) = cmd.spawn() {
                show_error_box("TRPG-Replay Studio 初始化启动失败", &format!("无法启动初始化向导: {e}"));
            }
        }
        None => {
            show_error_box(
                "未检测到 Python 3.10–3.13 环境",
                "请先安装 Windows Python 3.13（安装时务必勾选 Add python.exe to PATH 与 tcl/tk），然后再双击 TRPG-Replay Studio.exe。",
            );
        }
    }
}
