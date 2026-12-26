"""Install only by explicit invocation. Works offline and honors CODEX_HOME."""
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import tempfile
import tomllib

SRC = Path(__file__).resolve().parents[1]
TOML = "scripts/vendor/tomlkit-0.14.0-py3-none-any.whl"
WS = "scripts/vendor/websockets-16.1.1-py3-none-any.whl"
sys.path[:0] = [str(SRC / TOML), str(SRC / "scripts")]
import tomlkit
from hook import TOOL

FILES = ("SKILL.md", "agents/openai.yaml", "scripts/hook.py", "scripts/setup.py",
         "scripts/terminal.py", TOML, WS)
HOME = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
TARGET = HOME / "skills" / "best_prompt"
STATE = HOME / "best_prompt-state"
MANIFEST = STATE / "install.json"
CFG = HOME / "config.toml"
HOOKS = HOME / "hooks.json"
LIMIT = "max_concurrent_threads_per_session"
LEGACY = "max_threads"
NOTE = "重新启动 Codex，在 设置 → Hooks 或命令行 /hooks 中审核这三个钩子。"
EVENTS = ("UserPromptSubmit", "PreToolUse", "Stop")


def read(path):
    return path.read_bytes() if path.exists() else None


def sha(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, prefix=".swarm-") as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def transact(changes):
    undo = []
    try:
        for path, old, new in changes:
            if read(path) != old:
                raise RuntimeError(f"检测到同时编辑，已停止。请关闭其他写入程序再试。{path}")
            if old != new:
                write(path, new)
                undo.append((path, new, old))
    except BaseException:
        for path, new, old in reversed(undo):
            if read(path) == new:
                write(path, old)
        raise


def toml(data):
    return (data or b"").decode("utf-8-sig")


def emit_config(doc, original, expected):
    out = tomlkit.dumps(doc)
    if "\r\n" in toml(original) and "\n" not in toml(original).replace("\r\n", ""):
        out = out.replace("\r\n", "\n").replace("\n", "\r\n")
    if tomllib.loads(out) != expected:
        raise ValueError("无法保留其他 TOML 配置，已停止。")
    bom = b"\xef\xbb\xbf" if (original or b"").startswith(b"\xef\xbb\xbf") else b""
    return bom + out.encode("utf-8")


def new_config(raw):
    cfg = tomllib.loads(toml(raw))
    agents = cfg.setdefault("agents", {})
    if not isinstance(agents, dict) or (LIMIT in agents and LEGACY in agents):
        raise ValueError("请先检查 [agents]，新旧上限字段不能同时存在。")
    if cfg.get("features", {}).get("hooks") is False:
        raise ValueError("当前配置禁用了 hooks。请先检查现有钩子并自行启用此功能。")
    key = LEGACY if LEGACY in agents else LIMIT
    doc = tomlkit.parse(toml(raw))
    if "agents" not in doc:
        doc.add("agents", tomlkit.table())
    doc["agents"][key] = agents[key] = 128
    return emit_config(doc, raw, cfg), key


def ps_quote(path):
    return "'" + str(path).replace("'", "''") + "'"


def make_groups():
    command = f"& {ps_quote(sys.executable)} -I -B -S -X utf8 {ps_quote(TARGET / 'scripts/hook.py')}"
    groups = {}
    for name in EVENTS:
        groups[name] = {"hooks": [{"type": "command", "command": command, "timeout": 5}]}
    groups["PreToolUse"]["matcher"] = TOOL
    return groups


def unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("hooks.json 有重复字段。为保留原配置，已停止。")
        out[k] = v
    return out


def hook_file(raw):
    obj = json.loads(raw, object_pairs_hook=unique) if raw is not None else {}
    if not isinstance(obj, dict) or not isinstance(obj.get("hooks", {}), dict):
        raise ValueError("无法合并现有 hooks.json。")
    return obj


def register(raw, groups):
    data = hook_file(raw)
    hooks = data.setdefault("hooks", {})
    for event, group in groups.items():
        rows = hooks.setdefault(event, [])
        if not isinstance(rows, list) or group in rows:
            raise ValueError("发现无效或重复的 best_prompt 钩子，已停止。")
        rows.append(group)
    return encode(data)


def old_file(path, state):
    raw = read(STATE / (path.name + ".bak"))
    if sha(raw) != state["before"][path.name]:
        raise RuntimeError(f"备份校验失败。保留当前配置。{path}")
    return raw


def restore_config(current, state):
    old = old_file(CFG, state)
    if sha(current) == state["after"][CFG.name]:
        return old
    # Preserve edits made after installation, including any new thread limit.
    key = state["key"]
    before = tomllib.loads(toml(old))
    original = before.get("agents", {})
    cfg = tomllib.loads(toml(current))
    if current is None:
        return current
    doc = tomlkit.parse(toml(current))
    if cfg.get("agents", {}).get(key) == 128:
        if key in original:
            doc["agents"][key] = cfg["agents"][key] = original[key]
        else:
            del doc["agents"][key], cfg["agents"][key]
            if not cfg["agents"] and "agents" not in before:
                del doc["agents"], cfg["agents"]
    # Native review may add records indexed by file, event and group.
    # Remove new records only while their slots still contain our exact groups.
    slots = hook_file(read(HOOKS)).get("hooks", {})
    prior = before.get("hooks", {}).get("state", {})
    records = cfg.get("hooks", {}).get("state", {})
    for name, group in state["groups"].items():
        rows = slots.get(name, [])
        if group not in rows:
            continue
        snake = re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()
        entry = f"{HOOKS}:{snake}:{rows.index(group)}:0"
        if entry in records and entry not in prior:
            del doc["hooks"]["state"][entry], records[entry]
    if "state" in cfg.get("hooks", {}) and not records and "state" not in before.get("hooks", {}):
        del doc["hooks"]["state"], cfg["hooks"]["state"]
    if "hooks" in cfg and not cfg["hooks"] and "hooks" not in before:
        del doc["hooks"], cfg["hooks"]
    if not cfg and old is None and not tomlkit.dumps(doc).strip():
        return None
    return emit_config(doc, current, cfg)


def restore_hooks(current, state):
    old = old_file(HOOKS, state)
    if sha(current) == state["after"][HOOKS.name]:
        return old
    if current is None:
        return None
    data, before = hook_file(current), hook_file(old)
    hooks = data.get("hooks", {})
    for name, group in state["groups"].items():
        rows = hooks.get(name, [])
        if group in rows:
            rows.remove(group)
        if not rows and name not in before.get("hooks", {}):
            hooks.pop(name, None)
    if not hooks and "hooks" not in before:
        data.pop("hooks", None)
    if not data and old is None:
        return None
    return encode(data)


def status():
    print("Codex 目录", HOME)
    if not MANIFEST.is_file():
        print("没有本安装包的安装记录。")
        return False
    state = json.loads(MANIFEST.read_bytes())
    cfg = tomllib.loads(toml(read(CFG)))
    agents = cfg.get("agents", {})
    limit = agents.get(LIMIT, agents.get(LEGACY))
    hooks = hook_file(read(HOOKS)).get("hooks", {})
    print("子代理并发配置", limit)
    healthy = limit == 128 and cfg.get("features", {}).get("hooks", True)
    for name, group in state["groups"].items():
        ok = group in hooks.get(name, [])
        print(name, "已注册" if ok else "缺失或已修改")
        healthy &= ok
    for rel in FILES:
        if sha(read(TARGET / rel)) != state["files"].get(rel):
            print("文件缺失或已修改", rel)
            healthy = False
    if agents.get("enabled") is False:
        print("注意：现有配置禁用了子代理。安装包保留了这个设置。")
    print("这里只检查注册内容。实际信任状态请在 Codex 的 Hooks 页面核对。")
    return healthy


def check_paths():
    for path in (TARGET, STATE, CFG, HOOKS, MANIFEST, *(TARGET / rel for rel in FILES)):
        if path.resolve() != path:
            raise RuntimeError(f"目标包含链接或重定向，已停止。{path}")


def tidy():
    for folder in (STATE / "sessions", TARGET / "scripts/vendor", TARGET / "scripts", TARGET / "agents",
                   TARGET, STATE):
        try:
            folder.rmdir()  # Empty, package-specific folders only.
        except OSError:
            pass


def install():
    check_paths()
    if MANIFEST.exists():
        if status():
            print("已安装，无需重复添加。", NOTE)
            return
        raise RuntimeError("已有安装的文件或配置变动。请先检查，再卸载重装。")
    if STATE.exists() and any(STATE.iterdir()):
        raise RuntimeError(f"发现已有备份。为避免覆盖，已停止。{STATE}")
    if TARGET.exists() and TARGET != SRC and any(TARGET.iterdir()):
        raise RuntimeError(f"技能目录已存在，未覆盖。{TARGET}")
    raw, hooks = read(CFG), read(HOOKS)
    cfg, key = new_config(raw)
    groups = make_groups()
    added = register(hooks, groups)
    files = {rel: (SRC / rel).read_bytes() for rel in FILES}
    state = {"version": 1, "key": key, "groups": groups, "copied": TARGET != SRC,
             "files": {k: sha(v) for k, v in files.items()},
             "before": {CFG.name: sha(raw), HOOKS.name: sha(hooks)},
             "after": {CFG.name: sha(cfg), HOOKS.name: sha(added)}}
    changes = [(STATE / (p.name + ".bak"), None, data)
               for p, data in ((CFG, raw), (HOOKS, hooks)) if data is not None]
    if TARGET != SRC:
        changes += [(TARGET / rel, None, content) for rel, content in files.items()]
    changes += [(CFG, raw, cfg), (HOOKS, hooks, added), (MANIFEST, None, encode(state))]
    try:
        transact(changes)
    except BaseException:
        tidy()
        raise
    print("best_prompt 已安装。")
    status()
    print(NOTE)
    print(r"在需要的会话单独发送 \bp_begin() 开启，发送 \bp_end() 关闭。")
    print("请保留解压目录以便启动终端、查看状态或卸载。")


def uninstall():
    check_paths()
    raw = read(MANIFEST)
    if not raw:
        print("没有本安装包的安装记录，无需卸载。")
        return
    state = json.loads(raw)
    if state.get("version") != 1 or state.get("key") not in (LIMIT, LEGACY):
        raise RuntimeError("安装记录格式不匹配，已停止。")
    cfg, hooks = read(CFG), read(HOOKS)
    changes = [(HOOKS, hooks, restore_hooks(hooks, state)), (CFG, cfg, restore_config(cfg, state))]
    if state["copied"]:
        for rel in FILES:
            path = TARGET / rel
            content = read(path)
            if sha(content) == state["files"][rel]:
                changes.append((path, content, None))
            elif content is not None:
                print("保留用户修改过的文件", path)
    changes += [(STATE / (p.name + ".bak"), old_file(p, state), None) for p in (CFG, HOOKS)]
    sessions = STATE / "sessions"
    if sessions.is_dir() and sessions.resolve() == sessions:
        for flag in sessions.iterdir():
            if re.fullmatch(r"[0-9a-f]{64}\.on", flag.name) and flag.resolve() == flag and flag.is_file() and flag.stat().st_size == 0:
                changes.append((flag, b"", None))
    changes.append((MANIFEST, raw, None))
    transact(changes)
    tidy()
    print("已移除本包的钩子和上限设置，保留安装后的其他配置改动。请重新启动 Codex。")


if __name__ == "__main__":
    try:
        if os.name != "nt":
            raise RuntimeError("此安装包适用于 Windows 版 Codex。")
        actions = {"install": install, "uninstall": uninstall, "status": status}
        if len(sys.argv) != 2 or sys.argv[1] not in actions:
            raise SystemExit("Usage: setup.py install | status | uninstall")
        if actions[sys.argv[1]]() is False:
            sys.exit(1)
    except Exception as error:
        print("操作未完成。", str(error), file=sys.stderr)
        sys.exit(1)
