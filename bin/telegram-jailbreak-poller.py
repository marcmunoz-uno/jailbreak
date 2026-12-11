#!/usr/bin/env python3
"""Telegram poller for Marc's Jailbreak bot.

Long-polls Telegram getUpdates for a single allowed chat and replies by calling
`jailbreak -p` in non-interactive mode. Keeps small per-chat context locally.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HOME = Path.home()
CONFIG_PATH = HOME / ".claude" / ".omc-config.json"
STATE_PATH = HOME / ".jailbreak" / "telegram-poller-state.json"
LOG_PATH = HOME / ".jailbreak" / "telegram-poller.log"
MAX_CONTEXT_MESSAGES = 12
PER_CHAT_CONTEXT_CAP = 40
MAX_REPLY_CHARS = 3800
JAILBREAK_TIMEOUT_SEC = 180
POLL_TIMEOUT_SEC = 25
HTTP_TIMEOUT_SEC = POLL_TIMEOUT_SEC + 10


def log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n"
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a") as f:
            f.write(line)
    except Exception:
        pass
    sys.stderr.write(line)


def load_config() -> tuple[str, str]:
    token = os.environ.get("JAILBREAK_TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("JAILBREAK_TELEGRAM_CHAT_ID", "")
    if token and chat_id:
        return token, chat_id
    cfg = json.loads(CONFIG_PATH.read_text())
    tg = cfg.get("notifications", {}).get("telegram", {})
    return tg.get("botToken", ""), str(tg.get("chatId", ""))


def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            state = json.loads(STATE_PATH.read_text())
            state.setdefault("offset", 0)
            state.setdefault("contexts", {})
            return state
        except json.JSONDecodeError:
            log("state file corrupted, resetting")
    return {"offset": 0, "contexts": {}}


def save_state(state: dict) -> None:
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE_PATH)


def tg_call(token: str, method: str, params=None, timeout: int = HTTP_TIMEOUT_SEC) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = json.dumps(params or {}).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:300]
        log(f"{method} HTTP {e.code}: {body}")
        return {"ok": False, "description": f"HTTP {e.code}: {body}"}
    except Exception as e:
        log(f"{method} error: {e}")
        return {"ok": False, "description": str(e)}


def build_prompt(message_text: str, context: list, sender_display: str) -> str:
    ctx_lines = [f"{m['from']}: {m['text']}" for m in context[-MAX_CONTEXT_MESSAGES:]]
    ctx = "\n".join(ctx_lines) if ctx_lines else "(no prior messages in this chat)"
    return f"""You are Jailbreak, Marc's local experimental Claude Code/Jailbreak agent, replying over Telegram.

Be concise, direct, and useful. This is a quick mobile control channel. Do not claim you performed local actions unless the prompt explicitly asks and the action is safe in non-interactive mode. If the request needs deeper local work, say you'll handle it in the terminal session.

Recent Telegram context:
{ctx}

Latest message from {sender_display}:
{message_text}

Reply in plain text suitable for Telegram, under 200 words."""


def call_jailbreak(prompt: str) -> str:
    try:
        result = subprocess.run(
            [
                "jailbreak",
                "-p",
                prompt,
                "--output-format",
                "text",
                "--permission-mode",
                "bypassPermissions",
            ],
            capture_output=True,
            text=True,
            timeout=JAILBREAK_TIMEOUT_SEC,
            cwd=str(HOME),
        )
        out = (result.stdout or "").strip()
        if not out and result.returncode != 0:
            err = (result.stderr or "").strip()[:500]
            return f"Jailbreak exited {result.returncode}: {err}"
        return out or "Jailbreak returned an empty response."
    except FileNotFoundError:
        return "jailbreak CLI not found on PATH."
    except subprocess.TimeoutExpired:
        return f"Jailbreak timed out after {JAILBREAK_TIMEOUT_SEC}s."
    except Exception as e:
        return f"Jailbreak error: {e}"


def main() -> int:
    token, allowed_chat_id = load_config()
    if not token or not allowed_chat_id:
        log("FATAL: missing Telegram bot token or chat ID")
        return 1

    state = load_state()
    log(f"poller started; chat={allowed_chat_id}; offset={state['offset']}")

    while True:
        resp = tg_call(token, "getUpdates", {
            "offset": state["offset"],
            "timeout": POLL_TIMEOUT_SEC,
            "allowed_updates": ["message"],
        })
        if not resp.get("ok"):
            time.sleep(5)
            continue

        for update in resp.get("result", []):
            state["offset"] = update["update_id"] + 1
            msg = update.get("message") or {}
            chat = msg.get("chat", {})
            chat_id = str(chat.get("id", ""))
            if chat_id != allowed_chat_id:
                continue

            text = (msg.get("text") or "").strip()
            if not text or text.startswith("/"):
                continue

            sender = msg.get("from", {})
            from_display = sender.get("first_name") or sender.get("username") or "Marc"
            ctx_list = state["contexts"].setdefault(chat_id, [])
            ctx_list.append({"from": from_display, "text": text[:500]})
            state["contexts"][chat_id] = ctx_list[-PER_CHAT_CONTEXT_CAP:]

            log(f"responding to {from_display}: {text[:100]!r}")
            prompt = build_prompt(text, state["contexts"][chat_id][:-1], from_display)
            reply = call_jailbreak(prompt)
            if len(reply) > MAX_REPLY_CHARS:
                reply = reply[:MAX_REPLY_CHARS] + "\n…(truncated)"
            send_resp = tg_call(token, "sendMessage", {
                "chat_id": chat_id,
                "text": reply,
                "disable_web_page_preview": True,
            })
            if send_resp.get("ok"):
                state["contexts"][chat_id].append({"from": "Jailbreak", "text": reply[:500]})
                state["contexts"][chat_id] = state["contexts"][chat_id][-PER_CHAT_CONTEXT_CAP:]
            else:
                log(f"send failed: {send_resp.get('description', '?')}")

        save_state(state)


if __name__ == "__main__":
    sys.exit(main() or 0)
