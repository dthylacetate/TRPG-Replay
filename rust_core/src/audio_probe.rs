use rayon::prelude::*;
use std::collections::HashMap;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

fn probe_wav(path: &Path) -> Option<f64> {
    let mut f = File::open(path).ok()?;
    let mut header = [0u8; 12];
    f.read_exact(&mut header).ok()?;
    if &header[0..4] != b"RIFF" || &header[8..12] != b"WAVE" {
        return None;
    }

    let mut byte_rate: u32 = 0;
    let mut data_size: Option<u32> = None;

    for _ in 0..32 {
        let mut chdr = [0u8; 8];
        if f.read_exact(&mut chdr).is_err() {
            break;
        }
        let cid = &chdr[0..4];
        let csize = u32::from_le_bytes([chdr[4], chdr[5], chdr[6], chdr[7]]);
        if cid == b"fmt " && csize >= 16 {
            let mut fmt_buf = [0u8; 16];
            if f.read_exact(&mut fmt_buf).is_err() {
                break;
            }
            byte_rate = u32::from_le_bytes([fmt_buf[8], fmt_buf[9], fmt_buf[10], fmt_buf[11]]);
            let rem = csize - 16 + (csize & 1);
            if rem > 0 {
                let _ = f.seek(SeekFrom::Current(rem as i64));
            }
        } else if cid == b"data" {
            data_size = Some(csize);
            if byte_rate > 0 {
                break;
            }
            let skip = csize + (csize & 1);
            let _ = f.seek(SeekFrom::Current(skip as i64));
        } else {
            let skip = csize + (csize & 1);
            if f.seek(SeekFrom::Current(skip as i64)).is_err() {
                break;
            }
        }
    }

    if byte_rate > 0 {
        if let Some(ds) = data_size {
            return Some((ds as f64 / byte_rate as f64 * 1000.0).round() / 1000.0);
        }
    }
    None
}

fn probe_ogg(path: &Path) -> Option<f64> {
    let mut f = File::open(path).ok()?;
    let len = f.metadata().ok()?.len();
    if len < 32 {
        return None;
    }

    // Read first 4KB to identify sample_rate (Vorbis or Opus)
    let head_len = (len as usize).min(4096);
    let mut head = vec![0u8; head_len];
    f.read_exact(&mut head).ok()?;
    if &head[0..4] != b"OggS" {
        return None;
    }

    let mut sample_rate: u32 = 0;
    let mut pre_skip: u64 = 0;
    if let Some(pos) = head.windows(7).position(|w| w == b"\x01vorbis") {
        if pos + 16 <= head.len() {
            sample_rate = u32::from_le_bytes([
                head[pos + 12],
                head[pos + 13],
                head[pos + 14],
                head[pos + 15],
            ]);
        }
    } else if let Some(pos) = head.windows(8).position(|w| w == b"OpusHead") {
        if pos + 12 <= head.len() {
            pre_skip = u16::from_le_bytes([head[pos + 10], head[pos + 11]]) as u64;
            sample_rate = 48000;
        }
    }
    if sample_rate == 0 {
        return None;
    }

    // Scan tail 64KB for final OggS page granule position
    let tail_size = len.min(65536);
    f.seek(SeekFrom::Start(len - tail_size)).ok()?;
    let mut tail = vec![0u8; tail_size as usize];
    f.read_exact(&mut tail).ok()?;

    let mut last_granule: Option<i64> = None;
    for i in (0..tail.len().saturating_sub(14)).rev() {
        if &tail[i..i + 4] == b"OggS" && tail[i + 4] == 0 {
            let gp = i64::from_le_bytes([
                tail[i + 6],
                tail[i + 7],
                tail[i + 8],
                tail[i + 9],
                tail[i + 10],
                tail[i + 11],
                tail[i + 12],
                tail[i + 13],
            ]);
            if gp >= 0 {
                last_granule = Some(gp);
                break;
            }
        }
    }

    if let Some(gp) = last_granule {
        let samples = (gp as u64).saturating_sub(pre_skip);
        return Some((samples as f64 / sample_rate as f64 * 1000.0).round() / 1000.0);
    }
    None
}

pub fn probe_audio_file(path_str: &str) -> f64 {
    let p = Path::new(path_str);
    if !p.is_file() {
        return 0.0;
    }
    let ext = p
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    match ext.as_str() {
        "wav" => probe_wav(p).unwrap_or(0.0),
        "ogg" | "opus" => probe_ogg(p).unwrap_or(0.0),
        _ => probe_wav(p).or_else(|| probe_ogg(p)).unwrap_or(0.0),
    }
}

pub fn probe_audio_durations_parallel(paths: Vec<String>) -> HashMap<String, f64> {
    paths
        .into_par_iter()
        .map(|p| {
            let d = probe_audio_file(&p);
            (p, d)
        })
        .collect()
}
