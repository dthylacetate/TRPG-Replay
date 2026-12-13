use crate::rgl_parser::parse_rgl_full;
use regex::RegexBuilder;
use serde::Serialize;
use std::time::Instant;

#[derive(Debug, Clone, Serialize)]
pub struct SearchMatch {
    pub line: usize, // 1-based
    pub col: usize,  // 1-based char column
    pub end_col: usize,
    pub preview: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct SearchResult {
    pub ok: bool,
    pub engine: String,
    pub elapsed_ms: f64,
    pub total_matches: usize,
    pub truncated: bool,
    pub matches: Vec<SearchMatch>,
}

#[derive(Debug, Clone, Serialize)]
pub struct PendingTtsItem {
    pub index: usize,
    pub line: usize,
    pub speaker: String,
    pub subtype: String,
    pub emotion: String,
    pub seed: Option<i64>,
    pub clean_text: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct PendingTtsScanResult {
    pub ok: bool,
    pub engine: String,
    pub elapsed_ms: f64,
    pub total_pending: usize,
    pub items: Vec<PendingTtsItem>,
}

pub fn search_rgl_text(
    text: &str,
    query: &str,
    is_regex: bool,
    case_sensitive: bool,
    limit: usize,
) -> Result<SearchResult, String> {
    let t0 = Instant::now();
    let lim = if limit == 0 { 500 } else { limit.min(5000) };
    if query.is_empty() {
        return Ok(SearchResult {
            ok: true,
            engine: "Rust".to_string(),
            elapsed_ms: 0.0,
            total_matches: 0,
            truncated: false,
            matches: Vec::new(),
        });
    }

    let mut total_matches = 0usize;
    let mut matches: Vec<SearchMatch> = Vec::new();
    let mut truncated = false;

    if is_regex {
        let re = RegexBuilder::new(query)
            .case_insensitive(!case_sensitive)
            .build()
            .map_err(|e| format!("正则表达式无效: {}", e))?;

        for (idx, raw_line) in text.split('\n').enumerate() {
            let line = raw_line.trim_end_matches('\r');
            for m in re.find_iter(line) {
                total_matches += 1;
                if matches.len() < lim {
                    let col = line[..m.start()].chars().count() + 1;
                    let end_col = line[..m.end()].chars().count() + 1;
                    let preview: String = line.chars().take(120).collect();
                    matches.push(SearchMatch {
                        line: idx + 1,
                        col,
                        end_col,
                        preview,
                    });
                } else {
                    truncated = true;
                }
            }
        }
    } else {
        let q_cmp = if case_sensitive {
            query.to_string()
        } else {
            query.to_lowercase()
        };
        let q_char_len = query.chars().count();

        for (idx, raw_line) in text.split('\n').enumerate() {
            let line = raw_line.trim_end_matches('\r');
            let hay = if case_sensitive {
                line.to_string()
            } else {
                line.to_lowercase()
            };
            let mut byte_start = 0usize;
            while let Some(rel) = hay[byte_start..].find(&q_cmp) {
                total_matches += 1;
                let abs_byte = byte_start + rel;
                if matches.len() < lim {
                    let col = hay[..abs_byte].chars().count() + 1;
                    let preview: String = line.chars().take(120).collect();
                    matches.push(SearchMatch {
                        line: idx + 1,
                        col,
                        end_col: col + q_char_len,
                        preview,
                    });
                } else {
                    truncated = true;
                }
                byte_start = abs_byte + q_cmp.len().max(1);
            }
        }
    }

    Ok(SearchResult {
        ok: true,
        engine: "Rust".to_string(),
        elapsed_ms: (t0.elapsed().as_secs_f64() * 10000.0).round() / 10.0,
        total_matches,
        truncated,
        matches,
    })
}

pub fn scan_pending_tts_lines(text: &str) -> PendingTtsScanResult {
    let t0 = Instant::now();
    let (_analysis, lines) = parse_rgl_full(text, None, None, 30, 600, 30, true);
    let mut items = Vec::new();
    for ln in lines {
        if ln.kind == "dialog" && ln.pending_tts {
            let clean_text = ln.content.replace('^', "").replace('#', " ");
            items.push(PendingTtsItem {
                index: ln.index,
                line: ln.index + 1,
                speaker: ln.speaker,
                subtype: ln.subtype,
                emotion: ln.emotion,
                seed: ln.seed,
                clean_text,
            });
        }
    }
    PendingTtsScanResult {
        ok: true,
        engine: "Rust".to_string(),
        elapsed_ms: (t0.elapsed().as_secs_f64() * 10000.0).round() / 10.0,
        total_pending: items.len(),
        items,
    }
}
