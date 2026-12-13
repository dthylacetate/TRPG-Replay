mod audio_probe;
mod log_parser;
mod rgl_parser;
mod search;
mod timeline;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;
use std::collections::{HashMap, HashSet};

#[pyfunction]
fn engine_info<'py>(py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("engine", "Rust")?;
    d.set_item("version", env!("CARGO_PKG_VERSION"))?;
    d.set_item("threads", rayon::current_num_threads())?;
    Ok(d)
}

#[pyfunction]
#[pyo3(signature = (text, known_chars=None, known_medias=None, fps=30, speech_speed=600, pause_frames=30))]
fn analyze_rgl(
    text: &str,
    known_chars: Option<Vec<String>>,
    known_medias: Option<Vec<String>>,
    fps: u32,
    speech_speed: u32,
    pause_frames: u32,
) -> PyResult<String> {
    let kc: Option<HashSet<String>> = known_chars.map(|v| v.into_iter().collect());
    let km: Option<HashSet<String>> = known_medias.map(|v| v.into_iter().collect());
    let (analysis, _) = rgl_parser::parse_rgl_full(
        text,
        kc.as_ref(),
        km.as_ref(),
        fps,
        speech_speed,
        pause_frames,
        false,
    );
    serde_json::to_string(&analysis).map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
#[pyo3(signature = (text, fps=30, speech_speed=600, pause_frames=30))]
fn compile_sparse_timeline(
    text: &str,
    fps: u32,
    speech_speed: u32,
    pause_frames: u32,
) -> PyResult<String> {
    let res = timeline::build_sparse_timeline(text, fps, speech_speed, pause_frames);
    serde_json::to_string(&res).map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
#[pyo3(signature = (text, offset=0, limit=200, query="", filter_mode="all", fps=30))]
fn get_storyboard_slice(
    text: &str,
    offset: usize,
    limit: usize,
    query: &str,
    filter_mode: &str,
    fps: u32,
) -> PyResult<String> {
    let res = timeline::slice_storyboard(text, offset, limit, query, filter_mode, fps);
    serde_json::to_string(&res).map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
#[pyo3(signature = (text, query, is_regex=false, case_sensitive=false, limit=500))]
fn search_rgl(
    text: &str,
    query: &str,
    is_regex: bool,
    case_sensitive: bool,
    limit: usize,
) -> PyResult<String> {
    let res = search::search_rgl_text(text, query, is_regex, case_sensitive, limit)
        .map_err(PyValueError::new_err)?;
    serde_json::to_string(&res).map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
fn scan_pending_tts(text: &str) -> PyResult<String> {
    let res = search::scan_pending_tts_lines(text);
    serde_json::to_string(&res).map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
fn probe_audio_durations(paths: Vec<String>) -> PyResult<HashMap<String, f64>> {
    Ok(audio_probe::probe_audio_durations_parallel(paths))
}

#[pyfunction]
#[pyo3(signature = (raw_text, add_tts_marker=true, split_long=true, max_line_chars=65, speaker_overrides=None))]
fn parse_trpg_log(
    raw_text: &str,
    add_tts_marker: bool,
    split_long: bool,
    max_line_chars: usize,
    speaker_overrides: Option<HashMap<String, String>>,
) -> PyResult<String> {
    let res = log_parser::parse_trpg_log_rs(
        raw_text,
        add_tts_marker,
        split_long,
        max_line_chars,
        speaker_overrides,
    );
    serde_json::to_string(&res).map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pymodule]
fn trpg_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(engine_info, m)?)?;
    m.add_function(wrap_pyfunction!(analyze_rgl, m)?)?;
    m.add_function(wrap_pyfunction!(compile_sparse_timeline, m)?)?;
    m.add_function(wrap_pyfunction!(get_storyboard_slice, m)?)?;
    m.add_function(wrap_pyfunction!(search_rgl, m)?)?;
    m.add_function(wrap_pyfunction!(scan_pending_tts, m)?)?;
    m.add_function(wrap_pyfunction!(probe_audio_durations, m)?)?;
    m.add_function(wrap_pyfunction!(parse_trpg_log, m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_rgl_parser_all_commands() {
        let script = r#"# 注释
<set:speech_speed>:600
<background><cross=15>:车站
<animation>:白鸦
<bubble>:调查员气泡("姓名","文本",<w2w=2>)
<BGM>:雾港夜曲
[陆沉.normal#serious,seed=42]:雨一直下。{*}
<dice>:(侦查,100,60,27)
<hitpoint>:(陆沉 SAN,65,65,62)
<move:自由点>:位置B
<table:陆沉.SAN>:62
<wait>:30
<clear>:群聊窗
<BGM>:stop
"#;
        let (a, lines) = rgl_parser::parse_rgl_full(script, None, None, 30, 600, 30, true);
        assert_eq!(a.dialog_count, 1);
        assert_eq!(a.pending_tts_count, 1);
        assert_eq!(a.comment_count, 1);
        assert_eq!(a.error_count, 0, "unexpected diagnostics: {:?}", a.diagnostics);
        assert!(a.estimated_frames >= 60);
        assert_eq!(lines.len(), 14);
    }

    #[test]
    fn test_diagnostics_unknown_char_and_syntax() {
        let mut kc = HashSet::new();
        kc.insert("陆沉".to_string());
        let script = "[未定义角色]:你好{*}\n[陆沉:冒号错了\n<wait>:abc\n";
        let (a, _) = rgl_parser::parse_rgl_full(script, Some(&kc), None, 30, 600, 30, false);
        assert!(a.warning_count >= 1);
        assert_eq!(a.error_count, 2);
    }

    #[test]
    fn test_sparse_timeline_and_slice() {
        let script = "<background>:bg1\n[A]:第一句{@/a.wav;*2.5}\n<wait>:15\n[B]:第二句{*}\n";
        let tl = timeline::build_sparse_timeline(script, 30, 600, 30);
        assert_eq!(tl.segment_count, 3);
        assert_eq!(tl.segments[0].start_frame, 0);
        assert_eq!(tl.segments[0].end_frame, 75);
        assert_eq!(tl.segments[1].end_frame, 90);

        let sl = timeline::slice_storyboard(script, 0, 10, "", "pending_tts", 30);
        assert_eq!(sl.filtered_count, 1);
        assert_eq!(sl.rows[0].speaker, "B");
    }

    #[test]
    fn test_log_parser_and_search() {
        let raw = "希亚(QQ:1707642) 2026/10/31 23:52:12\n你们站在门口。\n沈砚(Demo:1003) 2026/10/31 23:53:00\n（场外问一下）\n.ra 侦查\n骰娘(QQ:1914090) 2026/10/31 23:53:01\n沈砚进行侦查检定：D100=27/60 成功\n";
        let res = log_parser::parse_trpg_log_rs(raw, true, true, 65, None);
        assert_eq!(res.counts.dialogue_lines, 1);
        assert_eq!(res.counts.ooc_commented, 1);
        assert_eq!(res.counts.cmd_commented, 1);
        assert_eq!(res.counts.dice_animations, 1);
        assert!(res.rgl_text.contains("<dice>:(沈砚·侦查,100,60,27)"));

        let sr = search::search_rgl_text(&res.rgl_text, "dice", false, false, 10).unwrap();
        assert!(sr.total_matches >= 1);
    }
}
