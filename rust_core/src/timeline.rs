use crate::rgl_parser::{parse_rgl_full, ParsedLine};
use serde::Serialize;
use std::time::Instant;

#[derive(Debug, Clone, Serialize)]
pub struct SparseSegment {
    pub index: usize,
    pub line: usize,
    pub kind: String,
    pub start_frame: u64,
    pub end_frame: u64,
    pub duration_sec: f64,
    pub speaker: String,
    pub subtype: String,
    pub emotion: String,
    pub text_preview: String,
    pub audio_ref: String,
    pub pending_tts: bool,
    pub bg: String,
    pub bgm: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct SparseTimelineResult {
    pub ok: bool,
    pub engine: String,
    pub compile_ms: f64,
    pub fps: u32,
    pub total_frames: u64,
    pub total_duration_sec: f64,
    pub segment_count: usize,
    pub segments: Vec<SparseSegment>,
}

#[derive(Debug, Clone, Serialize)]
pub struct StoryboardRow {
    pub index: usize,
    pub line: usize,
    #[serde(rename = "type")]
    pub kind: String,
    pub speaker: String,
    pub subtype: String,
    pub emotion: String,
    pub seed: Option<i64>,
    pub content: String,
    pub target: String,
    pub audio_ref: String,
    pub duration: Option<f64>,
    pub pending_tts: bool,
    pub dice_set: Option<serde_json::Value>,
    pub time: Option<i64>,
    pub has_error: bool,
    pub error_msg: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct StoryboardSliceResult {
    pub ok: bool,
    pub engine: String,
    pub compile_ms: f64,
    pub total_lines: usize,
    pub filtered_count: usize,
    pub offset: usize,
    pub limit: usize,
    pub dialog_count: usize,
    pub pending_tts_count: usize,
    pub error_count: usize,
    pub estimated_duration_sec: f64,
    pub rows: Vec<StoryboardRow>,
}

pub fn build_sparse_timeline(
    text: &str,
    fps: u32,
    speech_speed: u32,
    pause_frames: u32,
) -> SparseTimelineResult {
    let t0 = Instant::now();
    let fps = fps.max(1);
    let (_analysis, lines) =
        parse_rgl_full(text, None, None, fps, speech_speed, pause_frames, true);

    let mut cur_frame: u64 = 0;
    let mut cur_bg = String::new();
    let mut cur_bgm = String::new();
    let mut segments: Vec<SparseSegment> = Vec::new();

    for ln in lines {
        if ln.kind == "background" {
            cur_bg = ln.target.clone();
        } else if ln.kind == "music" {
            cur_bgm = if ln.target == "stop" {
                String::new()
            } else {
                ln.target.clone()
            };
        }
        if ln.est_frames > 0 {
            let end_frame = cur_frame + ln.est_frames;
            let preview: String = ln.content.chars().take(64).collect();
            segments.push(SparseSegment {
                index: ln.index,
                line: ln.index + 1,
                kind: ln.kind,
                start_frame: cur_frame,
                end_frame,
                duration_sec: ((ln.est_frames as f64 / fps as f64) * 100.0).round() / 100.0,
                speaker: ln.speaker,
                subtype: ln.subtype,
                emotion: ln.emotion,
                text_preview: preview,
                audio_ref: ln.audio_ref,
                pending_tts: ln.pending_tts,
                bg: cur_bg.clone(),
                bgm: cur_bgm.clone(),
            });
            cur_frame = end_frame;
        }
    }

    SparseTimelineResult {
        ok: true,
        engine: "Rust".to_string(),
        compile_ms: (t0.elapsed().as_secs_f64() * 10000.0).round() / 10.0,
        fps,
        total_frames: cur_frame,
        total_duration_sec: ((cur_frame as f64 / fps as f64) * 100.0).round() / 100.0,
        segment_count: segments.len(),
        segments,
    }
}

pub fn slice_storyboard(
    text: &str,
    offset: usize,
    limit: usize,
    query: &str,
    filter_mode: &str,
    fps: u32,
) -> StoryboardSliceResult {
    let t0 = Instant::now();
    let (analysis, lines) = parse_rgl_full(text, None, None, fps, 600, 30, true);
    let q_low = query.trim().to_lowercase();

    let matches_filter = |ln: &ParsedLine| -> bool {
        let mode_ok = match filter_mode {
            "dialogue" => ln.kind == "dialog",
            "pending_tts" => ln.kind == "dialog" && ln.pending_tts,
            "command" => ln.kind != "dialog" && ln.kind != "comment" && ln.kind != "blank",
            "error" => ln.has_error,
            _ => true,
        };
        if !mode_ok {
            return false;
        }
        if q_low.is_empty() {
            return true;
        }
        ln.speaker.to_lowercase().contains(&q_low)
            || ln.content.to_lowercase().contains(&q_low)
            || ln.target.to_lowercase().contains(&q_low)
            || ln.kind.to_lowercase().contains(&q_low)
    };

    let filtered: Vec<&ParsedLine> = lines.iter().filter(|l| matches_filter(l)).collect();
    let filtered_count = filtered.len();
    let lim = if limit == 0 { 200 } else { limit.min(2000) };

    let rows: Vec<StoryboardRow> = filtered
        .into_iter()
        .skip(offset)
        .take(lim)
        .map(|ln| StoryboardRow {
            index: ln.index,
            line: ln.index + 1,
            kind: ln.kind.clone(),
            speaker: ln.speaker.clone(),
            subtype: ln.subtype.clone(),
            emotion: ln.emotion.clone(),
            seed: ln.seed,
            content: ln.content.clone(),
            target: ln.target.clone(),
            audio_ref: ln.audio_ref.clone(),
            duration: ln.duration,
            pending_tts: ln.pending_tts,
            dice_set: ln.dice_set.clone(),
            time: ln.time,
            has_error: ln.has_error,
            error_msg: ln.error_msg.clone(),
        })
        .collect();

    StoryboardSliceResult {
        ok: true,
        engine: "Rust".to_string(),
        compile_ms: (t0.elapsed().as_secs_f64() * 10000.0).round() / 10.0,
        total_lines: analysis.line_count,
        filtered_count,
        offset,
        limit: lim,
        dialog_count: analysis.dialog_count,
        pending_tts_count: analysis.pending_tts_count,
        error_count: analysis.error_count,
        estimated_duration_sec: analysis.estimated_duration_sec,
        rows,
    }
}
