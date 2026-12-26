"""Optional Codex terminal transport. Only the child TUI receives the ephemeral token."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "vendor/websockets-16.1.1-py3-none-any.whl")]
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed
from hook import REPLY, routine_questions, suffix, session, command

SUBMISSIONS = {"turn/start", "turn/steer", "thread/queue/add", "thread/queue/update"}
TOKEN_VAR = "BEST_PROMPT_LOCAL_TUI_BEARER"


def append_suffix(request):
    if request.get("method") not in SUBMISSIONS:
        return
    params = request.get("params") or {}
    if not session(params.get("threadId")):
        return
    entries = params.get("input")
    if not isinstance(entries, list) or not entries:
        return
    for entry in reversed(entries):
        if entry.get("type") == "text" and isinstance(entry.get("text"), str):
            if command(entry["text"]):
                return
            tag = suffix(entry["text"])
            if tag:
                entry["text"] += ("" if entry["text"][-1:].isspace() else " ") + tag
            return
    # Image-only submissions have no existing text range to change.
    if any(item.get("type") in ("image", "localImage") for item in entries):
        entries.append({"type": "text", "text": suffix(""), "text_elements": []})


def suggestion_response(request, answered):
    if request.get("method") != "item/tool/requestUserInput" or "id" not in request:
        return
    params = request.get("params") or {}
    turn = (params.get("threadId"), params.get("turnId"))
    if not all(turn) or turn in answered or not session(turn[0]) or not routine_questions(params):
        return
    qs = params["questions"]
    # Closed options may be connector approval buttons. Do not select an option.
    if any(not q.get("id") or (q.get("options") and not q.get("isOther")) for q in qs):
        return
    answered.add(turn)
    return {"id": request["id"], "result": {"answers": {
        q["id"]: {"answers": [REPLY]} for q in qs}}}


async def connect(ws, codex):
    env = os.environ.copy()
    env.pop(TOKEN_VAR, None)
    env["BEST_PROMPT_TERMINAL"] = "1"
    backend = await asyncio.create_subprocess_exec(
        codex, "app-server", "--stdio", env=env, limit=128 * 1024 * 1024,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL)
    answered = set()

    async def send(obj):
        backend.stdin.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
        await backend.stdin.drain()

    async def to_backend():
        async for frame in ws:
            obj = json.loads(frame)
            append_suffix(obj)
            await send(obj)

    async def to_tui():
        while line := await backend.stdout.readline():
            obj = json.loads(line)
            answer = suggestion_response(obj, answered)
            if answer:
                await send(answer)
            else:
                await ws.send(line.decode("utf-8").strip())

    tasks = [asyncio.create_task(to_backend()), asyncio.create_task(to_tui())]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except (ConnectionClosed, BrokenPipeError, ConnectionResetError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        # Drain the app-server's last notifications before closing Windows pipes.
        try:
            await asyncio.wait_for(backend.communicate(), 6)
        except TimeoutError:
            if backend.returncode is None:
                backend.terminate()
            await backend.communicate()


async def terminal(codex, args):
    token = secrets.token_urlsafe(32)
    active = False

    def check(connection, request):
        auth = request.headers.get_all("Authorization")
        if (active or request.headers.get_all("Origin") or len(auth) != 1 or
                not secrets.compare_digest(auth[0].encode(), ("Bearer " + token).encode())):
            return connection.respond(403, "Local Codex terminal only\n")

    async def handle(ws):
        nonlocal active
        if active:
            return
        active = True
        try:
            await connect(ws, codex)
        finally:
            active = False

    async with serve(handle, "127.0.0.1", 0, process_request=check, max_size=128*1024*1024,
                     compression=None, server_header=None, close_timeout=2) as listener:
        port = listener.sockets[0].getsockname()[1]
        env = {**os.environ, TOKEN_VAR: token}
        tui = await asyncio.create_subprocess_exec(
            codex, "--remote", f"ws://127.0.0.1:{port}", "--remote-auth-token-env",
            TOKEN_VAR, *args, env=env)
        try:
            return await tui.wait()
        finally:
            if tui.returncode is None:
                tui.terminate()
                await tui.wait()


def find_codex():
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
    for folder in os.get_exec_path():
        if os.path.isabs(folder):
            exe = Path(folder) / "codex.exe"
            if exe.is_file():
                return str(exe)
    # The Store app can ship codex.exe without a PATH entry.
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command",
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); "
        "(Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1).InstallLocation"],
        capture_output=True, timeout=12, encoding="utf8", errors="replace")
    location = result.stdout.strip()
    if location and os.path.isabs(location):
        exe = Path(location) / "app/resources/codex.exe"
        if exe.is_file():
            return str(exe)


if __name__ == "__main__":
    from hook import STATE
    if not (STATE / "install.json").is_file():
        raise SystemExit("请先运行 Install.cmd 并审核三个 best_prompt 钩子。")
    binary = find_codex()
    if not binary:
        raise SystemExit("找不到 codex.exe。请先安装 Codex，并确认命令行可以运行 codex。")
    print(r"best_prompt · 在原生输入框发送 \bp_begin() 开启，\bp_end() 关闭。", flush=True)
    try:
        sys.exit(asyncio.run(terminal(binary, sys.argv[1:])))
    except KeyboardInterrupt:
        pass
