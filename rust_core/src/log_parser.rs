use regex::Regex;
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::sync::OnceLock;
use std::time::Instant;

#[derive(Debug, Clone)]
struct LogEntry {
    raw_name: String,
    user_id: Option<String>,
    content: String,
    clean_name: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct ParseCounts {
    pub total_entries: usize,
    pub dialogue_lines: usize,
    pub dice_animations: usize,
    pub ooc_commented: usize,
    pub cmd_commented: usize,
    pub dice_text_commented: usize,
    pub media_commented: usize,
}

#[derive(Debug, Clone, Serialize)]
pub struct SpeakerInfo {
    pub user_ids: Vec<String>,
    pub raw_names: Vec<String>,
    pub lines: usize,
}

#[derive(Debug, Clone, Serialize)]
pub struct LogParseResult {
    pub ok: bool,
    pub engine: String,
    pub elapsed_ms: f64,
    pub rgl_text: String,
    pub counts: ParseCounts,
    pub speakers: BTreeMap<String, SpeakerInfo>,
}

fn re_qq_header() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| {
        Regex::new(
            r"^(?P<name>.+?)\s*[\(（<](?P<uid>[^\)）>]+)[\)）>]\s+(?P<time>\d{4}[/-]\d{1,2}[/-]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\s*$",
        ).unwrap()
    })
}

fn re_seal_line() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| {
        Regex::new(
            r"^\[(?P<time>[^\]]+)\]\s*<?(?P<name>[^<>()（）:：]+?)>?(?:[\(（](?P<uid>[^\)）]+)[\)）])?\s*[:：]\s*(?P<content>.*)$",
        ).unwrap()
    })
}

fn re_simple_line() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| Regex::new(r"^(?P<name>[^:：\s]{1,20})\s*[:：]\s*(?P<content>.+)$").unwrap())
}

fn re_media_tag() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| Regex::new(r"\[(?:图|图片|表情|语音|视频|文件)(?::[^\]]+)?\]").unwrap())
}

fn re_dice_cmd() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| {
        Regex::new(r"(?i)^[\.。/!！](?:ra|rc|rd|rh|r|sc|st|ti|li|en|coc|dnd|setcoc|nn|pc|log)\b").unwrap()
    })
}

fn re_check_result() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| {
        Regex::new(
            r"(?:(?P<actor>[^\s，,：:「」【】<>]{1,16})\s*(?:进行|的))?[「『【]?(?P<skill>[^「」『』【】：:\s，,]{1,18}?)[」』】]?(?:检定|属性检定|技能检定)?\s*(?:结果(?:为)?\s*)?[:：]?\s*(?:\d*)?[dD](?P<dmax>\d+)\s*=\s*(?P<face>\d+)\s*/\s*(?P<check>\d+)(?:\s*(?P<outcome>大成功|大失败|极难成功|困难成功|成功|失败))?",
        ).unwrap()
    })
}

fn re_plain_roll() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| {
        Regex::new(r"(?P<label>[^\s，,：:=]{1,12})?\s*(?:\d+)?[dD](?P<dmax>\d+)\s*=\s*(?P<face>\d+)").unwrap()
    })
}

fn re_nick_status() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| {
        Regex::new(r"(?i)(?:\s*(?:HP|MP|SAN|体|理|血|蓝)\s*[:：=]?\s*\d+(?:/\d+)?)+$").unwrap()
    })
}

fn re_nick_tag() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| Regex::new(r"^(?:【[^】]+】|\[[^\]]+\])\s*").unwrap())
}

fn clean_nickname(raw: &str) -> String {
    let s1 = re_nick_tag().replace(raw.trim(), "");
    let s2 = re_nick_status().replace(&s1, "");
    let res = s2.trim_matches(|c: char| " -_|/".contains(c));
    if res.is_empty() {
        raw.trim().to_string()
    } else {
        res.to_string()
    }
}

fn is_bot(name: &str, content: &str) -> bool {
    let low = name.to_lowercase();
    for kw in ["骰娘", "骰子", "海豹", "sealdice", "dice", "bot", "kokona", "溯洄"] {
        if low.contains(kw) {
            return true;
        }
    }
    re_check_result().is_match(content)
}

fn is_ooc_bracketed(text: &str) -> bool {
    let s = text.trim();
    if s.chars().count() < 2 {
        return false;
    }
    let pairs = [('(', ')'), ('（', '）'), ('【', '】'), ('[', ']')];
    for (left, right) in pairs {
        if s.starts_with(left) && s.ends_with(right) {
            let mut depth = 0i32;
            let mut closed_early = false;
            let total = s.chars().count();
            for (idx, ch) in s.chars().enumerate() {
                if ch == left {
                    depth += 1;
                } else if ch == right {
                    depth -= 1;
                    if depth == 0 && idx + 1 < total {
                        closed_early = true;
                        break;
                    }
                }
            }
            if !closed_early {
                return true;
            }
        }
    }
    false
}

fn sanitize_dice_label(label: &str) -> String {
    let cleaned: String = label
        .chars()
        .filter(|c| !matches!(c, ',' | '，' | '(' | ')' | '（' | '）' | '<' | '>' | ':') && !c.is_whitespace())
        .take(16)
        .collect();
    if cleaned.is_empty() {
        "检定".to_string()
    } else {
        cleaned
    }
}

fn split_long_dialogue(text: &str, max_len: usize) -> Vec<String> {
    let s = text.trim();
    if s.chars().count() <= max_len {
        return vec![s.to_string()];
    }
    let mut parts: Vec<String> = Vec::new();
    let mut cur = String::new();
    for ch in s.chars() {
        cur.push(ch);
        if matches!(ch, '。' | '！' | '？' | '!' | '?' | '…') {
            let t = cur.trim().to_string();
            if !t.is_empty() {
                parts.push(t);
            }
            cur.clear();
        }
    }
    let rem = cur.trim().to_string();
    if !rem.is_empty() {
        parts.push(rem);
    }

    let mut chunks: Vec<String> = Vec::new();
    let mut buf = String::new();
    for p in parts {
        if !buf.is_empty() && buf.chars().count() + p.chars().count() > max_len {
            chunks.push(buf);
            buf = p;
        } else {
            buf.push_str(&p);
        }
    }
    if !buf.is_empty() {
        chunks.push(buf);
    }
    if chunks.is_empty() {
        vec![s.to_string()]
    } else {
        chunks
    }
}

fn extract_dice_directives(content: &str, default_actor: &str) -> Vec<(String, Option<String>)> {
    let mut out = Vec::new();
    let mut used_spans: Vec<(usize, usize)> = Vec::new();

    for cap in re_check_result().captures_iter(content) {
        let full = cap.get(0).unwrap();
        used_spans.push((full.start(), full.end()));
        let actor = cap.name("actor").map(|m| m.as_str().trim()).unwrap_or(default_actor).trim();
        let skill = cap.name("skill").map(|m| m.as_str().trim()).unwrap_or("检定").trim();
        let dmax = cap.name("dmax").map(|m| m.as_str()).unwrap_or("100");
        let face = cap.name("face").map(|m| m.as_str()).unwrap_or("1");
        let check = cap.name("check").map(|m| m.as_str()).unwrap_or("NA");
        let outcome = cap.name("outcome").map(|m| m.as_str().trim().to_string());
        let label_raw = if !actor.is_empty() && !skill.contains(actor) {
            format!("{}·{}", actor, skill)
        } else {
            skill.to_string()
        };
        let label = sanitize_dice_label(&label_raw);
        out.push((format!("<dice>:({},{},{},{})", label, dmax, check, face), outcome));
    }

    for cap in re_plain_roll().captures_iter(content) {
        let full = cap.get(0).unwrap();
        let s = full.start();
        let e = full.end();
        if used_spans.iter().any(|&(us, ue)| !(e <= us || s >= ue)) {
            continue;
        }
        // Skip if followed directly by `/` (already part of check)
        if content[e..].trim_start().starts_with('/') {
            continue;
        }
        let dmax = cap.name("dmax").map(|m| m.as_str()).unwrap_or("100");
        let face = cap.name("face").map(|m| m.as_str()).unwrap_or("1");
        let label_raw = cap.name("label").map(|m| m.as_str()).unwrap_or("掷骰");
        let label = sanitize_dice_label(label_raw);
        out.push((format!("<dice>:({},{},NA,{})", label, dmax, face), None));
    }

    out
}

fn parse_raw_entries(raw_text: &str) -> Vec<LogEntry> {
    let text = raw_text.trim();
    if text.is_empty() {
        return Vec::new();
    }

    // Optional SealDice JSON export
    if text.starts_with('{') || text.starts_with('[') {
        if let Ok(val) = serde_json::from_str::<serde_json::Value>(text) {
            let items_opt = if val.is_array() {
                val.as_array()
            } else {
                val.get("items").and_then(|v| v.as_array())
            };
            if let Some(items) = items_opt {
                let mut entries = Vec::new();
                for it in items {
                    if let Some(obj) = it.as_object() {
                        let nm = obj.get("nickname").or_else(|| obj.get("name")).or_else(|| obj.get("sender")).and_then(|v| v.as_str()).unwrap_or("未知").to_string();
                        let uid = obj.get("IMUserId").or_else(|| obj.get("user_id")).or_else(|| obj.get("uid")).and_then(|v| v.as_str()).map(|s| s.to_string()).filter(|s| !s.is_empty());
                        let msg = obj.get("message").or_else(|| obj.get("content")).and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
                        if !msg.is_empty() {
                            entries.push(LogEntry { raw_name: nm, user_id: uid, content: msg, clean_name: String::new() });
                        }
                    }
                }
                if !entries.is_empty() {
                    return entries;
                }
            }
        }
    }

    let mut entries: Vec<LogEntry> = Vec::new();
    let mut cur: Option<LogEntry> = None;

    for raw_line in text.lines() {
        let line = raw_line.trim();
        if line.is_empty() {
            continue;
        }
        if let Some(cap) = re_qq_header().captures(line) {
            if let Some(c) = cur.take() {
                if !c.content.trim().is_empty() {
                    entries.push(c);
                }
            }
            cur = Some(LogEntry {
                raw_name: cap["name"].trim().to_string(),
                user_id: Some(cap["uid"].trim().to_string()),
                content: String::new(),
                clean_name: String::new(),
            });
            continue;
        }
        if let Some(cap) = re_seal_line().captures(line) {
            if let Some(c) = cur.take() {
                if !c.content.trim().is_empty() {
                    entries.push(c);
                }
            }
            let uid = cap.name("uid").map(|m| m.as_str().trim().to_string()).filter(|s| !s.is_empty());
            cur = Some(LogEntry {
                raw_name: cap["name"].trim().to_string(),
                user_id: uid,
                content: cap["content"].trim().to_string(),
                clean_name: String::new(),
            });
            continue;
        }
        if let Some(ref mut c) = cur {
            if !c.content.is_empty() {
                c.content.push('\n');
            }
            c.content.push_str(line);
        } else if let Some(cap) = re_simple_line().captures(line) {
            entries.push(LogEntry {
                raw_name: cap["name"].trim().to_string(),
                user_id: None,
                content: cap["content"].trim().to_string(),
                clean_name: String::new(),
            });
        }
    }

    if let Some(c) = cur {
        if !c.content.trim().is_empty() {
            entries.push(c);
        }
    }
    entries
}

pub fn parse_trpg_log_rs(
    raw_text: &str,
    add_tts_marker: bool,
    split_long_lines: bool,
    max_line_chars: usize,
    speaker_overrides: Option<HashMap<String, String>>,
) -> LogParseResult {
    let t0 = Instant::now();
    let mut entries = parse_raw_entries(raw_text);
    let overrides = speaker_overrides.unwrap_or_default();

    let mut uid_to_canonical: HashMap<String, String> = HashMap::new();
    struct SpkAcc {
        user_ids: BTreeSet<String>,
        raw_names: BTreeSet<String>,
        lines: usize,
    }
    let mut spk_map: BTreeMap<String, SpkAcc> = BTreeMap::new();

    for ent in &mut entries {
        let cleaned = clean_nickname(&ent.raw_name);
        let canonical = if let Some(ref uid) = ent.user_id {
            if let Some(ov) = overrides.get(uid) {
                ov.clone()
            } else if let Some(ov) = overrides.get(&cleaned) {
                ov.clone()
            } else if let Some(prev) = uid_to_canonical.get(uid) {
                prev.clone()
            } else {
                uid_to_canonical.insert(uid.clone(), cleaned.clone());
                cleaned
            }
        } else if let Some(ov) = overrides.get(&cleaned) {
            ov.clone()
        } else {
            cleaned
        };
        ent.clean_name = canonical.clone();
        let acc = spk_map.entry(canonical).or_insert_with(|| SpkAcc {
            user_ids: BTreeSet::new(),
            raw_names: BTreeSet::new(),
            lines: 0,
        });
        if let Some(ref uid) = ent.user_id {
            acc.user_ids.insert(uid.clone());
        }
        acc.raw_names.insert(ent.raw_name.clone());
        acc.lines += 1;
    }

    let mut rgl_lines: Vec<String> = vec![
        "# 由 TRPG-Replay Rust 海豹/QQ 跑团日志解析器自动生成".to_string(),
        "# 说明：括号场外([OOC])、骰子指令([CMD])、骰娘原话([DICE])、媒体标签([MEDIA]) 均已注释保留，未删除。".to_string(),
        String::new(),
    ];

    let mut counts = ParseCounts {
        total_entries: entries.len(),
        dialogue_lines: 0,
        dice_animations: 0,
        ooc_commented: 0,
        cmd_commented: 0,
        dice_text_commented: 0,
        media_commented: 0,
    };

    let mut last_actor = String::new();
    let suffix = if add_tts_marker { "{*}" } else { "" };

    for ent in &entries {
        let bot_sender = is_bot(&ent.clean_name, &ent.content);
        for raw_para in ent.content.lines() {
            let para = raw_para.trim();
            if para.is_empty() {
                continue;
            }
            for m in re_media_tag().find_iter(para) {
                rgl_lines.push(format!("# [MEDIA] {}: {}", ent.clean_name, m.as_str()));
                counts.media_commented += 1;
            }
            let para_clean_cow = re_media_tag().replace_all(para, "");
            let para_clean = para_clean_cow.trim();
            if para_clean.is_empty() {
                continue;
            }
            if is_ooc_bracketed(para_clean) {
                rgl_lines.push(format!("# [OOC] {}: {}", ent.clean_name, para_clean));
                counts.ooc_commented += 1;
                continue;
            }
            if re_dice_cmd().is_match(para_clean) {
                rgl_lines.push(format!("# [CMD] {}: {}", ent.clean_name, para_clean));
                counts.cmd_commented += 1;
                last_actor = ent.clean_name.clone();
                continue;
            }
            if bot_sender {
                let dcmds = extract_dice_directives(para_clean, &last_actor);
                for (dcmd, outcome) in dcmds {
                    if let Some(oc) = outcome {
                        if oc == "大成功" || oc == "大失败" {
                            rgl_lines.push(format!("# [{}]", oc));
                        }
                    }
                    rgl_lines.push(dcmd);
                    counts.dice_animations += 1;
                }
                rgl_lines.push(format!("# [DICE] {}: {}", ent.clean_name, para_clean));
                counts.dice_text_commented += 1;
                continue;
            }
            last_actor = ent.clean_name.clone();
            let chunks = if split_long_lines {
                split_long_dialogue(para_clean, max_line_chars)
            } else {
                vec![para_clean.to_string()]
            };
            for ch in chunks {
                rgl_lines.push(format!("[{}]:{}{}", ent.clean_name, ch, suffix));
                counts.dialogue_lines += 1;
            }
        }
    }

    let speakers: BTreeMap<String, SpeakerInfo> = spk_map
        .into_iter()
        .map(|(k, v)| {
            (
                k,
                SpeakerInfo {
                    user_ids: v.user_ids.into_iter().collect(),
                    raw_names: v.raw_names.into_iter().collect(),
                    lines: v.lines,
                },
            )
        })
        .collect();

    LogParseResult {
        ok: true,
        engine: "Rust".to_string(),
        elapsed_ms: (t0.elapsed().as_secs_f64() * 10000.0).round() / 10.0,
        rgl_text: rgl_lines.join("\n") + "\n",
        counts,
        speakers,
    }
}
