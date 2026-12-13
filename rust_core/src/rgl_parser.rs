use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet, HashSet};
use std::time::Instant;

#[derive(Debug, Clone, Serialize)]
pub struct Diagnostic {
    pub line: usize, // 1-based line number for editor UI
    pub col: usize,  // 1-based column
    pub severity: String, // "error" | "warning"
    pub code: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct ParsedLine {
    pub index: usize, // 0-based line index
    pub kind: String, // dialog | comment | blank | background | animation | bubble | music | clear | dice | hitpoint | wait | set | move | table | error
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
    pub est_frames: u64,
    pub has_error: bool,
    pub error_msg: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct RglAnalysis {
    pub ok: bool,
    pub engine: String,
    pub version: String,
    pub compile_ms: f64,
    pub line_count: usize,
    pub char_count: usize,
    pub non_ws_char_count: usize,
    pub dialog_count: usize,
    pub command_count: usize,
    pub comment_count: usize,
    pub blank_count: usize,
    pub pending_tts_count: usize,
    pub estimated_frames: u64,
    pub estimated_duration_sec: f64,
    pub error_count: usize,
    pub warning_count: usize,
    pub total_diagnostics: usize,
    pub diagnostics: Vec<Diagnostic>,
    pub character_counts: BTreeMap<String, usize>,
    pub referenced_medias: Vec<String>,
}

fn split_method_prefix(rest: &str) -> (&str, &str) {
    // Expect optional `<...>` immediately before `:`
    if rest.starts_with('<') {
        if let Some(close_idx) = rest.find('>') {
            let after = &rest[close_idx + 1..];
            if after.starts_with(':') || after.starts_with('<') {
                return (&rest[..=close_idx], after);
            }
        }
    }
    ("", rest)
}

fn parse_speaker_list(raw: &str) -> Result<Vec<(String, String, String, Option<i64>)>, String> {
    let items: Vec<&str> = raw
        .split(',')
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
        .collect();
    if items.is_empty() {
        return Err("角色框不能为空".to_string());
    }
    // Note: seed=N can follow comma inside [#emo,seed=123], so group items properly:
    // Actually ScriptParser uses RE_characor: Name(\(alpha\))?(\.subtype)?(#emotion(?:,seed=N)?)?
    let mut parsed = Vec::new();
    let mut idx = 0usize;
    let raw_parts: Vec<&str> = raw.split(',').collect();
    while idx < raw_parts.len() {
        let mut token = raw_parts[idx].trim().to_string();
        if idx + 1 < raw_parts.len() && raw_parts[idx + 1].trim().starts_with("seed=") {
            token.push(',');
            token.push_str(raw_parts[idx + 1].trim());
            idx += 2;
        } else {
            idx += 1;
        }
        if token.is_empty() {
            continue;
        }
        // Extract #tag
        let (head, tag_opt) = match token.find('#') {
            Some(pos) => (&token[..pos], Some(&token[pos + 1..])),
            None => (token.as_str(), None),
        };
        // Extract .subtype
        let (name_alpha, subtype) = match head.find('.') {
            Some(pos) => (head[..pos].trim(), head[pos + 1..].trim().to_string()),
            None => (head.trim(), "default".to_string()),
        };
        // Strip optional (alpha)
        let name = match name_alpha.find('(') {
            Some(pos) => name_alpha[..pos].trim().to_string(),
            None => name_alpha.trim().to_string(),
        };
        let mut emotion = "neutral".to_string();
        let mut seed: Option<i64> = None;
        if let Some(tag) = tag_opt {
            for p in tag.replace(';', ",").split(',') {
                let pt = p.trim();
                if pt.is_empty() {
                    continue;
                }
                if let Some(sv) = pt.strip_prefix("seed=") {
                    if let Ok(v) = sv.trim().parse::<i64>() {
                        seed = Some(v);
                    }
                } else {
                    emotion = pt.to_string();
                }
            }
        }
        parsed.push((name, subtype, emotion, seed));
    }
    if parsed.len() > 3 {
        return Err("同一对话行最多只能指定 3 个角色".to_string());
    }
    Ok(parsed)
}

fn parse_trailing_sounds_and_tx(after_colon: &str) -> Result<(String, bool, String, Option<f64>, Vec<String>), String> {
    // Extract trailing `{...}` blocks from the end of `after_colon`
    let mut s = after_colon;
    let mut blocks: Vec<&str> = Vec::new();
    loop {
        let trimmed = s.trim_end();
        if !trimmed.ends_with('}') {
            break;
        }
        if let Some(open) = trimmed.rfind('{') {
            let inside = &trimmed[open + 1..trimmed.len() - 1];
            if inside.contains('}') {
                return Err("音效/语音花括号 `{...}` 未正确匹配".to_string());
            }
            blocks.push(inside);
            s = &trimmed[..open];
        } else {
            return Err("发现未闭合的右花括号 `}`".to_string());
        }
    }
    blocks.reverse();

    // Check stray unclosed `{` after dialogue text (ignore `{{`? No, RGL shouldn't have stray `{`)
    let mut content = s.to_string();
    // Optional trailing `<tx_method>` before `{...}`
    if content.trim_end().ends_with('>') {
        let tc = content.trim_end();
        if let Some(open) = tc.rfind('<') {
            let inner = &tc[open + 1..tc.len() - 1];
            if !inner.is_empty() && !inner.contains('<') && !inner.contains('>') {
                content = tc[..open].to_string();
            }
        }
    }

    let mut pending_tts = false;
    let mut audio_ref = String::new();
    let mut duration: Option<f64> = None;
    let mut se_refs: Vec<String> = Vec::new();

    for b in blocks {
        let b_trim = b.trim();
        if b_trim == "*" || b_trim.starts_with('*') {
            pending_tts = true;
        } else if let Some(semi) = b_trim.find(';') {
            let left = b_trim[..semi].trim().trim_matches(|c| c == '\'' || c == '"');
            let right = b_trim[semi + 1..].trim();
            if let Some(star_dur) = right.strip_prefix('*') {
                if star_dur.is_empty() {
                    pending_tts = true;
                    audio_ref = left.to_string();
                } else {
                    audio_ref = left.to_string();
                    if let Ok(d) = star_dur.parse::<f64>() {
                        duration = Some(d);
                    }
                }
            } else if !left.is_empty() {
                se_refs.push(left.to_string());
            }
        } else if !b_trim.is_empty() {
            se_refs.push(b_trim.trim_matches(|c| c == '\'' || c == '"').to_string());
        }
    }

    Ok((content, pending_tts, audio_ref, duration, se_refs))
}

fn is_ignored_media_literal(name: &str) -> bool {
    matches!(
        name.trim(),
        "" | "NA" | "None" | "black" | "white" | "stop" | "Black" | "White"
    )
}

pub fn parse_rgl_full(
    text: &str,
    known_chars: Option<&HashSet<String>>,
    known_medias: Option<&HashSet<String>>,
    fps: u32,
    init_speech_speed: u32,
    init_pause_frames: u32,
    collect_lines: bool,
) -> (RglAnalysis, Vec<ParsedLine>) {
    let t0 = Instant::now();
    let fps = fps.max(1);
    let mut speech_speed = init_speech_speed.max(1) as f64;
    let mut pause_frames = init_pause_frames as u64;

    let mut char_count: usize = 0;
    let mut non_ws_char_count: usize = 0;
    for ch in text.chars() {
        char_count += 1;
        if !ch.is_whitespace() {
            non_ws_char_count += 1;
        }
    }

    let mut line_count = 0usize;
    let mut dialog_count = 0usize;
    let mut command_count = 0usize;
    let mut comment_count = 0usize;
    let mut blank_count = 0usize;
    let mut pending_tts_count = 0usize;
    let mut total_frames: u64 = 0;
    let mut error_count = 0usize;
    let mut warning_count = 0usize;
    let mut diagnostics: Vec<Diagnostic> = Vec::new();
    let mut char_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut ref_medias: BTreeSet<String> = BTreeSet::new();
    let mut lines_out: Vec<ParsedLine> = if collect_lines {
        Vec::with_capacity(text.lines().count().max(16))
    } else {
        Vec::new()
    };

    let push_diag = |diags: &mut Vec<Diagnostic>,
                     err_cnt: &mut usize,
                     warn_cnt: &mut usize,
                     line: usize,
                     col: usize,
                     severity: &str,
                     code: &str,
                     message: String| {
        if severity == "error" {
            *err_cnt += 1;
        } else {
            *warn_cnt += 1;
        }
        if diags.len() < 500 {
            diags.push(Diagnostic {
                line,
                col,
                severity: severity.to_string(),
                code: code.to_string(),
                message,
            });
        }
    };

    // Split preserving trailing empty line semantics matching Python split('\n') on rstrip('\n')
    let normalized = text.trim_end_matches(&['\r', '\n'][..]);
    let raw_lines: Vec<&str> = if normalized.is_empty() {
        vec![""]
    } else {
        normalized.split('\n').map(|l| l.trim_end_matches('\r')).collect()
    };

    for (idx, line) in raw_lines.iter().enumerate() {
        let line_no = idx + 1;
        line_count += 1;

        let trimmed = line.trim();
        let mut parsed = if collect_lines {
            Some(ParsedLine {
                index: idx,
                kind: "blank".to_string(),
                speaker: String::new(),
                subtype: String::new(),
                emotion: String::new(),
                seed: None,
                content: String::new(),
                target: String::new(),
                audio_ref: String::new(),
                duration: None,
                pending_tts: false,
                dice_set: None,
                time: None,
                est_frames: 0,
                has_error: false,
                error_msg: String::new(),
            })
        } else {
            None
        };

        if trimmed.is_empty() {
            blank_count += 1;
            if let Some(p) = parsed {
                lines_out.push(p);
            }
            continue;
        }

        if let Some(rest) = line.strip_prefix('#') {
            comment_count += 1;
            if let Some(mut p) = parsed {
                p.kind = "comment".to_string();
                p.content = rest.to_string();
                lines_out.push(p);
            }
            continue;
        }

        // Dialogue line: starts with `[`
        if line.starts_with('[') {
            dialog_count += 1;
            let mut has_err = false;
            let mut err_msg = String::new();

            if let Some(close_br) = line.find(']') {
                let cr_raw = &line[1..close_br];
                let after_br = &line[close_br + 1..];
                let (_ab_method, after_method) = split_method_prefix(after_br);

                if let Some(colon_pos) = after_method.find(':') {
                    let after_colon = &after_method[colon_pos + 1..];
                    match parse_speaker_list(cr_raw) {
                        Ok(speakers) => {
                            let (first_spk, first_sub, first_emo, first_seed) =
                                speakers[0].clone();
                            for (spk_name, _, _, _) in &speakers {
                                *char_counts.entry(spk_name.clone()).or_insert(0) += 1;
                                if let Some(kc) = known_chars {
                                    if !kc.is_empty() && !kc.contains(spk_name) {
                                        push_diag(
                                            &mut diagnostics,
                                            &mut error_count,
                                            &mut warning_count,
                                            line_no,
                                            2,
                                            "warning",
                                            "UNKNOWN_CHARACTER",
                                            format!("未在角色表 (CharTable) 中定义角色「{}」", spk_name),
                                        );
                                    }
                                }
                            }
                            match parse_trailing_sounds_and_tx(after_colon) {
                                Ok((content, pending, audio_ref, dur_opt, se_refs)) => {
                                    if pending {
                                        pending_tts_count += 1;
                                    }
                                    // Unescaped `#` warning unless content starts with `^`
                                    if content.contains('#') && !content.starts_with('^') {
                                        push_diag(
                                            &mut diagnostics,
                                            &mut error_count,
                                            &mut warning_count,
                                            line_no,
                                            1,
                                            "warning",
                                            "UNESCAPED_HASH",
                                            "台词包含 `#` 换行符时，普通气泡建议以 `^` 开头（RichText 可忽略）".to_string(),
                                        );
                                    }
                                    for se in &se_refs {
                                        if !is_ignored_media_literal(se) {
                                            ref_medias.insert(se.clone());
                                            if let Some(km) = known_medias {
                                                if !km.is_empty() && !km.contains(se) {
                                                    push_diag(
                                                        &mut diagnostics,
                                                        &mut error_count,
                                                        &mut warning_count,
                                                        line_no,
                                                        1,
                                                        "warning",
                                                        "UNKNOWN_SE",
                                                        format!("行内音效「{}」未在媒体库中定义", se),
                                                    );
                                                }
                                            }
                                        }
                                    }
                                    let est_frames = if let Some(d) = dur_opt {
                                        ((d * fps as f64).round() as u64).max(1)
                                    } else {
                                        let ch_cnt = content.chars().count().max(1) as f64;
                                        let sec = (ch_cnt * 60.0 / speech_speed).max(pause_frames as f64 / fps as f64);
                                        ((sec * fps as f64).round() as u64).max(pause_frames)
                                    };
                                    total_frames += est_frames;

                                    if let Some(ref mut p) = parsed {
                                        p.kind = "dialog".to_string();
                                        p.speaker = first_spk;
                                        p.subtype = first_sub;
                                        p.emotion = first_emo;
                                        p.seed = first_seed;
                                        p.content = content;
                                        p.audio_ref = audio_ref;
                                        p.duration = dur_opt;
                                        p.pending_tts = pending;
                                        p.est_frames = est_frames;
                                    }
                                }
                                Err(e) => {
                                    has_err = true;
                                    err_msg = e.clone();
                                    push_diag(
                                        &mut diagnostics,
                                        &mut error_count,
                                        &mut warning_count,
                                        line_no,
                                        1,
                                        "error",
                                        "INVALID_SOUND",
                                        e,
                                    );
                                }
                            }
                        }
                        Err(e) => {
                            has_err = true;
                            err_msg = e.clone();
                            push_diag(
                                &mut diagnostics,
                                &mut error_count,
                                &mut warning_count,
                                line_no,
                                2,
                                "error",
                                "INVALID_SPEAKER",
                                e,
                            );
                        }
                    }
                } else {
                    has_err = true;
                    err_msg = "对话行缺少英文冒号 `:`".to_string();
                    push_diag(
                        &mut diagnostics,
                        &mut error_count,
                        &mut warning_count,
                        line_no,
                        close_br + 2,
                        "error",
                        "MISSING_COLON",
                        err_msg.clone(),
                    );
                }
            } else {
                has_err = true;
                err_msg = "对话行角色框 `[` 未闭合".to_string();
                push_diag(
                    &mut diagnostics,
                    &mut error_count,
                    &mut warning_count,
                    line_no,
                    1,
                    "error",
                    "UNCLOSED_BRACKET",
                    err_msg.clone(),
                );
            }

            if let Some(mut p) = parsed {
                if has_err {
                    p.kind = "dialog".to_string();
                    p.content = line.to_string();
                    p.has_error = true;
                    p.error_msg = err_msg;
                }
                lines_out.push(p);
            }
            continue;
        }

        // Command lines `<...>`
        command_count += 1;
        let kind;
        let mut target = String::new();
        let mut content = String::new();
        let mut dice_set: Option<serde_json::Value> = None;
        let mut wait_time: Option<i64> = None;
        let mut est_frames: u64 = 0;
        let mut has_err = false;
        let mut err_msg = String::new();

        if let Some(rest) = line.strip_prefix("<background>") {
            kind = "background";
            let (_m, after) = split_method_prefix(rest);
            if let Some(obj) = after.strip_prefix(':') {
                let obj_t = obj.trim();
                target = obj_t.to_string();
                if !is_ignored_media_literal(obj_t) {
                    ref_medias.insert(obj_t.to_string());
                    if let Some(km) = known_medias {
                        if !km.is_empty() && !km.contains(obj_t) {
                            push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "warning", "UNKNOWN_MEDIA", format!("背景对象「{}」未在媒体库中定义", obj_t));
                        }
                    }
                }
            } else {
                has_err = true;
                err_msg = "<background> 指令缺少冒号 `:`".to_string();
                push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "error", "SYNTAX_ERROR", err_msg.clone());
            }
        } else if let Some(rest) = line.strip_prefix("<animation>") {
            kind = "animation";
            let (_m, after) = split_method_prefix(rest);
            if let Some(obj) = after.strip_prefix(':') {
                let obj_t = obj.trim();
                target = obj_t.to_string();
                if obj_t.starts_with('(') && obj_t.ends_with(')') {
                    for part in obj_t[1..obj_t.len() - 1].split(',') {
                        let pn = part.trim();
                        if !is_ignored_media_literal(pn) {
                            ref_medias.insert(pn.to_string());
                            if let Some(km) = known_medias {
                                if !km.is_empty() && !km.contains(pn) {
                                    push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "warning", "UNKNOWN_MEDIA", format!("立绘对象「{}」未在媒体库中定义", pn));
                                }
                            }
                        }
                    }
                } else if !is_ignored_media_literal(obj_t) {
                    ref_medias.insert(obj_t.to_string());
                    if let Some(km) = known_medias {
                        if !km.is_empty() && !km.contains(obj_t) {
                            push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "warning", "UNKNOWN_MEDIA", format!("立绘对象「{}」未在媒体库中定义", obj_t));
                        }
                    }
                }
            } else {
                has_err = true;
                err_msg = "<animation> 指令缺少冒号 `:`".to_string();
                push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "error", "SYNTAX_ERROR", err_msg.clone());
            }
        } else if let Some(rest) = line.strip_prefix("<bubble>") {
            kind = "bubble";
            let (_m, after) = split_method_prefix(rest);
            if let Some(obj) = after.strip_prefix(':') {
                let obj_t = obj.trim();
                target = obj_t.to_string();
                let base_name = obj_t.split('(').next().unwrap_or("").trim();
                if !is_ignored_media_literal(base_name) {
                    ref_medias.insert(base_name.to_string());
                    if let Some(km) = known_medias {
                        if !km.is_empty() && !km.contains(base_name) {
                            push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "warning", "UNKNOWN_MEDIA", format!("气泡对象「{}」未在媒体库中定义", base_name));
                        }
                    }
                }
            } else {
                has_err = true;
                err_msg = "<bubble> 指令缺少冒号 `:`".to_string();
                push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "error", "SYNTAX_ERROR", err_msg.clone());
            }
        } else if line.starts_with("<BGM>:") || line.starts_with("<bgm>:") {
            kind = "music";
            let obj_t = line[6..].trim();
            target = obj_t.to_string();
            if !is_ignored_media_literal(obj_t) {
                ref_medias.insert(obj_t.to_string());
                if let Some(km) = known_medias {
                    if !km.is_empty() && !km.contains(obj_t) {
                        push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "warning", "UNKNOWN_MEDIA", format!("BGM 对象「{}」未在媒体库中定义", obj_t));
                    }
                }
            }
        } else if let Some(obj) = line.strip_prefix("<clear>:") {
            kind = "clear";
            let obj_t = obj.trim();
            target = obj_t.to_string();
            if !is_ignored_media_literal(obj_t) {
                ref_medias.insert(obj_t.to_string());
            }
        } else if let Some(arg) = line.strip_prefix("<wait>:") {
            kind = "wait";
            let arg_t = arg.trim();
            if let Ok(frames) = arg_t.parse::<i64>() {
                if frames < 0 {
                    has_err = true;
                    err_msg = "<wait> 帧数不能为负数".to_string();
                    push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 8, "error", "INVALID_WAIT", err_msg.clone());
                } else {
                    wait_time = Some(frames);
                    est_frames = frames as u64;
                    total_frames += est_frames;
                }
            } else {
                has_err = true;
                err_msg = format!("<wait> 参数必须是整数帧数，当前为 `{}`", arg_t);
                push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 8, "error", "INVALID_WAIT", err_msg.clone());
            }
        } else if let Some(arg) = line.strip_prefix("<dice>:") {
            kind = "dice";
            target = arg.trim().to_string();
            // Extract (...) tuples
            let mut map = serde_json::Map::new();
            let mut cur_idx = 0usize;
            let mut s = arg.trim();
            while let Some(op) = s.find('(') {
                if let Some(cl) = s[op + 1..].find(')') {
                    let inner = &s[op + 1..op + 1 + cl];
                    let parts: Vec<&str> = inner.split(',').map(|x| x.trim()).collect();
                    if parts.len() == 4 {
                        let dmax = parts[1].parse::<i64>().unwrap_or(100);
                        let face = parts[3].parse::<i64>().unwrap_or(1);
                        let check = if parts[2] == "NA" {
                            serde_json::Value::Null
                        } else {
                            parts[2].parse::<i64>().map(serde_json::Value::from).unwrap_or(serde_json::Value::Null)
                        };
                        map.insert(
                            cur_idx.to_string(),
                            serde_json::json!({
                                "content": parts[0],
                                "dicemax": dmax,
                                "check": check,
                                "face": face,
                            }),
                        );
                        cur_idx += 1;
                    }
                    s = &s[op + 1 + cl + 1..];
                } else {
                    break;
                }
            }
            if cur_idx == 0 {
                has_err = true;
                err_msg = "<dice> 格式应为 <dice>:(检定名,面数,阈值,出目)".to_string();
                push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 8, "error", "INVALID_DICE", err_msg.clone());
            } else {
                dice_set = Some(serde_json::Value::Object(map));
                est_frames = pause_frames;
                total_frames += est_frames;
            }
        } else if let Some(arg) = line.strip_prefix("<hitpoint>:") {
            kind = "hitpoint";
            target = arg.trim().to_string();
            if let (Some(op), Some(cl)) = (target.find('('), target.rfind(')')) {
                let parts: Vec<&str> = target[op + 1..cl].split(',').map(|x| x.trim()).collect();
                if parts.len() != 4
                    || parts[1].parse::<i64>().is_err()
                    || parts[2].parse::<i64>().is_err()
                    || parts[3].parse::<i64>().is_err()
                {
                    has_err = true;
                    err_msg = "<hitpoint> 格式应为 <hitpoint>:(标题,最大值,起始值,目标值)".to_string();
                    push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 12, "error", "INVALID_HITPOINT", err_msg.clone());
                } else {
                    est_frames = pause_frames;
                    total_frames += est_frames;
                }
            } else {
                has_err = true;
                err_msg = "<hitpoint> 缺少括号参数".to_string();
                push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 12, "error", "INVALID_HITPOINT", err_msg.clone());
            }
        } else if line.starts_with("<set:") {
            kind = "set";
            if let Some(pos) = line.find(">:") {
                let key = line[5..pos].trim();
                let val = line[pos + 2..].trim();
                target = key.to_string();
                content = val.to_string();
                match key {
                    "speech_speed" => {
                        if let Ok(v) = val.parse::<u32>() {
                            if v > 0 {
                                speech_speed = v as f64;
                            }
                        } else {
                            push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, pos + 3, "warning", "INVALID_SET", format!("speech_speed 应为整数，当前 `{}`", val));
                        }
                    }
                    "asterisk_pause" => {
                        if let Ok(v) = val.parse::<u64>() {
                            pause_frames = v;
                        } else {
                            push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, pos + 3, "warning", "INVALID_SET", format!("asterisk_pause 应为整数，当前 `{}`", val));
                        }
                    }
                    "am_dur_default"
                    | "bb_dur_default"
                    | "bg_dur_default"
                    | "tx_dur_default"
                    | "secondary_alpha"
                    | "secondary_brightness" => {
                        if val.parse::<i64>().is_err() {
                            push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, pos + 3, "warning", "INVALID_SET", format!("{} 应为整数，当前 `{}`", key, val));
                        }
                    }
                    "am_method_default"
                    | "bb_method_default"
                    | "bg_method_default"
                    | "tx_method_default"
                    | "formula"
                    | "inline_method_apply"
                    | "method_protocol" => {}
                    _ => {
                        push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 6, "warning", "UNKNOWN_SET_KEY", format!("未知的 <set> 参数 `{}`", key));
                    }
                }
            } else {
                has_err = true;
                err_msg = "<set:...> 指令格式错误，应为 <set:参数名>:值".to_string();
                push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "error", "INVALID_SET", err_msg.clone());
            }
        } else if line.starts_with("<move:") {
            kind = "move";
            if let Some(pos) = line.find(">:") {
                target = line[6..pos].trim().to_string();
                content = line[pos + 2..].trim().to_string();
            } else {
                has_err = true;
                err_msg = "<move:...> 指令格式错误，应为 <move:FreePos名>:目标位置".to_string();
                push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "error", "INVALID_MOVE", err_msg.clone());
            }
        } else if line.starts_with("<table:") {
            kind = "table";
            if let Some(pos) = line.find(">:") {
                target = line[7..pos].trim().to_string();
                content = line[pos + 2..].trim().to_string();
                let segs = target.split('.').count();
                if segs != 2 && segs != 3 {
                    has_err = true;
                    err_msg = "<table:...> 目标应为 角色.列名 或 角色.差分.列名".to_string();
                    push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 8, "error", "INVALID_TABLE", err_msg.clone());
                }
            } else {
                has_err = true;
                err_msg = "<table:...> 指令格式错误".to_string();
                push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "error", "INVALID_TABLE", err_msg.clone());
            }
        } else {
            command_count -= 1;
            kind = "error";
            has_err = true;
            content = line.to_string();
            err_msg = if line.starts_with('<') {
                "无法识别的 RGL 指令语法".to_string()
            } else {
                "无法识别的行：台词请以 [角色]: 开头，注释请以 # 开头".to_string()
            };
            push_diag(&mut diagnostics, &mut error_count, &mut warning_count, line_no, 1, "error", "UNRECOGNIZED_LINE", err_msg.clone());
        }

        if let Some(mut p) = parsed {
            p.kind = kind.to_string();
            p.target = target;
            p.content = content;
            p.dice_set = dice_set;
            p.time = wait_time;
            p.est_frames = est_frames;
            p.has_error = has_err;
            p.error_msg = err_msg;
            lines_out.push(p);
        }
    }

    let compile_ms = (t0.elapsed().as_secs_f64() * 10000.0).round() / 10.0;
    let estimated_duration_sec = ((total_frames as f64 / fps as f64) * 100.0).round() / 100.0;

    let analysis = RglAnalysis {
        ok: true,
        engine: "Rust".to_string(),
        version: env!("CARGO_PKG_VERSION").to_string(),
        compile_ms,
        line_count,
        char_count,
        non_ws_char_count,
        dialog_count,
        command_count,
        comment_count,
        blank_count,
        pending_tts_count,
        estimated_frames: total_frames,
        estimated_duration_sec,
        error_count,
        warning_count,
        total_diagnostics: error_count + warning_count,
        diagnostics,
        character_counts: char_counts,
        referenced_medias: ref_medias.into_iter().collect(),
    };

    (analysis, lines_out)
}
