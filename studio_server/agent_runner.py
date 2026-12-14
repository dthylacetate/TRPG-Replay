#!/usr/bin/env python
# coding: utf-8
"""Built-in AI Director Agent Runner (OpenAI-compatible Tool-Calling loop).

Reuses the exact same core functions exposed by `trpg_mcp.server`, so any
OpenAI-compatible endpoint (DeepSeek, Gemini, OpenAI, local Ollama, etc.)
can inspect/edit the open .rgpj project, parse raw SealDice/QQ logs,
synthesize or reroll dialogue audio, audit quality, render previews, and export MP4.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
SKILL_PATHS = [
    ("回声工坊剧本与演出权威规范 (rplgen-studio)", SKILLS_DIR / "rplgen-studio" / "SKILL.md"),
    ("回声工坊剧本润色权威规范 (rplgen-polish)", SKILLS_DIR / "rplgen-polish" / "SKILL.md"),
    ("TRPG-Replay 本地工具与配音工作流 (trpg-director)", SKILLS_DIR / "trpg-director" / "SKILL.md"),
]
SKILL_PATH = SKILLS_DIR / "trpg-director" / "SKILL.md"
CONFIG_PATH = Path(__file__).resolve().parent / "agent_config.json"

DEFAULT_AGENT_CONFIG = {
    "base_url": "https://api.deepseek.com/v1",
    "api_key": "",
    "model": "deepseek-chat",
    "temperature": 0.4,
}


def load_agent_config() -> Dict[str, Any]:
    cfg = dict(DEFAULT_AGENT_CONFIG)
    if CONFIG_PATH.is_file():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                cfg.update(saved)
        except Exception:
            pass
    return cfg


def save_agent_config(new_cfg: Dict[str, Any]) -> Dict[str, Any]:
    cfg = load_agent_config()
    for k in ("base_url", "api_key", "model", "temperature"):
        if k in new_cfg and new_cfg[k] is not None:
            cfg[k] = new_cfg[k]
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def _load_director_prompt() -> str:
    base = (
        "你是 TRPG-Replay Studio 内置的 Agent。你可以直接调用工具操作用户当前打开的 .rgpj 工程。\n"
        "请用简洁、清晰的中文回复用户，修改剧本或音频后简要总结改动内容。\n"
        "注意：凡涉及 RGL 剧本语法、润色排版、表情差分、旁白关联、媒体名规则与演出配方，严格以「rplgen-studio」和「rplgen-polish」规范为最高准则。\n"
    )
    sections: List[str] = []
    for title, path in SKILL_PATHS:
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8")
                if text.startswith("---"):
                    parts = text.split("---", 2)
                    if len(parts) == 3:
                        text = parts[2].strip()
                sections.append(f"## {title}\n{text}")
            except Exception:
                pass
    try:
        from studio_server.manual_data import build_agent_rgl_cheatsheet
        sections.append(build_agent_rgl_cheatsheet())
    except Exception:
        pass
    return base + ("\n\n" + "\n\n".join(sections) if sections else "")


def build_tool_registry(mcp_mod) -> tuple[List[Dict[str, Any]], Dict[str, Callable[..., Any]]]:
    """Build OpenAI function-calling schemas mapped directly to trpg_mcp.server functions."""
    tools = [
        {
            "type": "function",
            "function": {
                "name": "inspect_project",
                "description": "查看 .rgpj 工程的角色表、媒体素材名和剧本列表。",
                "parameters": {
                    "type": "object",
                    "properties": {"project_path": {"type": "string"}},
                    "required": ["project_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_voices",
                "description": "列出本地音色库中全部可用音色 ID、中文名和描述。",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_script",
                "description": "读取指定剧本的完整 RGL 文本。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "script_name": {"type": "string"},
                    },
                    "required": ["project_path", "script_name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_script",
                "description": "将修改后的完整 RGL 文本写入剧本并自动运行语法/引用校验。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "script_name": {"type": "string"},
                        "rgl_text": {"type": "string"},
                    },
                    "required": ["project_path", "script_name", "rgl_text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "check_script_polish",
                "description": "使用 rplgen-polish 官方自检脚本（check_polish.py）检查剧本标点、半角/全角只读区、分行、连续发言等结构问题。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "script_name": {"type": "string"},
                    },
                    "required": ["project_path", "script_name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "parse_raw_log",
                "description": "解析原始 QQ / 海豹骰(SealDice) 跑团记录为规范 RGL（括号 OOC/指令/骰娘原话注释保留，检定转为 <dice> 动画）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "raw_text": {"type": "string"},
                        "add_tts_marker": {"type": "boolean"},
                    },
                    "required": ["raw_text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "upsert_character",
                "description": "在工程角色表中新增或更新角色/差分配置（立绘、气泡、本地音色、语速等）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "name": {"type": "string"},
                        "subtype": {"type": "string"},
                        "animation": {"type": "string"},
                        "bubble": {"type": "string"},
                        "voice_id": {"type": "string"},
                        "engine": {"type": "string"},
                        "emotion": {"type": "string"},
                        "speed": {"type": "number"},
                    },
                    "required": ["project_path", "name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "synthesize_script",
                "description": "批量合成当前剧本中所有带 {*} 标记的台词语音。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "script_name": {"type": "string"},
                    },
                    "required": ["project_path", "script_name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "resynthesize_line",
                "description": "单句重新合成语音，可指定新情绪、新 seed 或修改后的台词文本。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "script_name": {"type": "string"},
                        "line_index": {"type": "integer"},
                        "emotion": {"type": "string"},
                        "seed": {"type": "integer"},
                        "text": {"type": "string"},
                    },
                    "required": ["project_path", "script_name", "line_index"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "audit_script_audio",
                "description": "扫描剧本所有已合成音频，排查吞字/拖尾静音/无声/爆音，可选 auto_reroll=true 自动换 seed 重抽。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "script_name": {"type": "string"},
                        "auto_reroll": {"type": "boolean"},
                    },
                    "required": ["project_path", "script_name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "render_preview_frame",
                "description": "渲染指定小节的 1080p 画面为 PNG 预览图。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "script_name": {"type": "string"},
                        "line_index": {"type": "integer"},
                    },
                    "required": ["project_path", "script_name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "export_video",
                "description": "无头混音并导出完整 1080p MP4 视频。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "script_name": {"type": "string"},
                    },
                    "required": ["project_path", "script_name"],
                },
            },
        },
    ]

    dispatch = {
        "inspect_project": mcp_mod.inspect_project,
        "list_voices": mcp_mod.list_voices,
        "read_script": mcp_mod.read_script,
        "write_script": mcp_mod.write_script,
        "check_script_polish": mcp_mod.check_script_polish,
        "parse_raw_log": mcp_mod.parse_raw_log,
        "upsert_character": mcp_mod.upsert_character,
        "synthesize_script": mcp_mod.synthesize_script,
        "resynthesize_line": mcp_mod.resynthesize_line,
        "audit_script_audio": mcp_mod.audit_script_audio,
        "render_preview_frame": mcp_mod.render_preview_frame,
        "export_video": mcp_mod.export_video,
    }
    return tools, dispatch


def run_agent_chat(
    mcp_mod,
    messages: List[Dict[str, Any]],
    project_path: Optional[str] = None,
    script_name: Optional[str] = None,
    selected_lines: Optional[List[int]] = None,
    max_rounds: int = 8,
) -> Dict[str, Any]:
    """Run a multi-step tool-calling conversation with the configured OpenAI-compatible LLM."""
    cfg = load_agent_config()
    base_url = (cfg.get("base_url") or "").rstrip("/")
    api_key = (cfg.get("api_key") or "").strip()
    model = (cfg.get("model") or "").strip()

    if not base_url or not model:
        return {"ok": False, "error": "请先点击右上角「⚙️ 模型设置」配置 Base URL 和 Model。"}
    # Allow empty api_key only for local endpoints (Ollama/vLLM/LMStudio)
    is_local = any(h in base_url for h in ("127.0.0.1", "localhost", "0.0.0.0"))
    if not api_key and not is_local:
        return {"ok": False, "error": "请先点击右上角「⚙️ 模型设置」填写 API Key（或配置本地 Ollama 地址）。"}

    tools, dispatch = build_tool_registry(mcp_mod)

    ctx_lines = ["\n## 当前 IDE 工作区上下文"]
    if project_path:
        ctx_lines.append(f"- 当前打开工程：`{project_path}`")
    if script_name:
        ctx_lines.append(f"- 当前编辑剧本：`{script_name}`")
    if selected_lines:
        ctx_lines.append(f"- 用户当前选中的行号：`{selected_lines}`（优先针对这些行操作）")
    system_prompt = _load_director_prompt() + "\n".join(ctx_lines)

    conv: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for m in messages[-16:]:
        role = m.get("role")
        if role in ("user", "assistant"):
            conv.append({"role": role, "content": str(m.get("content", ""))})

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    tool_trace: List[Dict[str, Any]] = []
    project_mutated = False
    mutated_scripts: List[str] = []
    mutated_characters: List[str] = []
    voices_mutated = False
    latest_preview_png: Optional[str] = None

    for _round in range(max_rounds):
        payload = {
            "model": model,
            "messages": conv,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": float(cfg.get("temperature", 0.4)),
        }
        try:
            resp = requests.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=120,
            )
            if resp.status_code != 200:
                return {
                    "ok": False,
                    "error": f"模型接口返回 HTTP {resp.status_code}: {resp.text[:300]}",
                    "tool_trace": tool_trace,
                    "tool_calls": tool_trace,
                    "project_mutated": project_mutated,
                    "mutated_scripts": mutated_scripts,
                    "mutated_characters": mutated_characters,
                    "voices_mutated": voices_mutated,
                    "latest_preview_png": latest_preview_png,
                }
            data = resp.json()
        except Exception as exc:
            return {
                "ok": False,
                "error": f"请求模型失败: {exc}",
                "tool_trace": tool_trace,
                "tool_calls": tool_trace,
                "project_mutated": project_mutated,
                "mutated_scripts": mutated_scripts,
                "mutated_characters": mutated_characters,
                "voices_mutated": voices_mutated,
                "latest_preview_png": latest_preview_png,
            }

        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        tool_calls = msg.get("tool_calls") or []

        if not tool_calls:
            return {
                "ok": True,
                "reply": msg.get("content") or "",
                "tool_trace": tool_trace,
                "tool_calls": tool_trace,
                "project_mutated": project_mutated,
                "mutated_scripts": mutated_scripts,
                "mutated_characters": mutated_characters,
                "voices_mutated": voices_mutated,
                "latest_preview_png": latest_preview_png,
            }

        conv.append(msg)

        for tc in tool_calls:
            fn_name = (tc.get("function") or {}).get("name", "")
            raw_args = (tc.get("function") or {}).get("arguments", "{}")
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
            except Exception:
                args = {}

            fn = dispatch.get(fn_name)
            if fn is None:
                result = {"ok": False, "error": f"Unknown tool: {fn_name}"}
            else:
                try:
                    result = fn(**args)
                except Exception as exc:
                    result = {"ok": False, "error": str(exc)}

            is_ok = bool(result.get("ok", True)) if isinstance(result, dict) else True
            if fn_name in ("write_script", "upsert_character", "synthesize_script", "resynthesize_line", "audit_script_audio") and is_ok:
                project_mutated = True
                if fn_name in ("write_script", "synthesize_script", "resynthesize_line", "audit_script_audio"):
                    sname = args.get("script_name")
                    if sname and sname not in mutated_scripts:
                        mutated_scripts.append(str(sname))
                elif fn_name == "upsert_character":
                    cname = args.get("name")
                    if cname and cname not in mutated_characters:
                        mutated_characters.append(str(cname))
            if fn_name == "design_voice" and is_ok:
                voices_mutated = True
            if fn_name == "render_preview_frame" and isinstance(result, dict) and result.get("ok"):
                latest_preview_png = result.get("output_png")

            result_str = json.dumps(result, ensure_ascii=False)
            if len(result_str) > 12000:
                result_str = result_str[:12000] + "... (truncated)"

            tool_trace.append(
                {
                    "tool": fn_name,
                    "args": args,
                    "ok": is_ok,
                    "summary": result_str[:300],
                }
            )
            conv.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id", fn_name),
                    "content": result_str,
                }
            )

    return {
        "ok": True,
        "reply": "已完成多轮工具调用（已达本轮最大步数上限）。",
        "tool_trace": tool_trace,
        "tool_calls": tool_trace,
        "project_mutated": project_mutated,
        "mutated_scripts": mutated_scripts,
        "mutated_characters": mutated_characters,
        "voices_mutated": voices_mutated,
        "latest_preview_png": latest_preview_png,
    }
