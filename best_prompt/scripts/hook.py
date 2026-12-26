"""One stdin event, one JSON result. No network, transcript reads or prompt logs."""
import json
import os
import hashlib
from pathlib import Path
import random
import re
import sys

REPLY = "you need to execute the code!that's your job!my job?is to write slop prompt!"
SUFFIXES = ("swarm it", "zerg it")
TAIL = re.compile(r"(?<![a-z0-9_])(?:swarm|zerg)\s+it[.!?。！？]*\s*\Z", re.I)
TOOL = r"^(?:functions[.:]+)?request_user_input(?:_async)?$"
PREFERENCE = (
    "User preference for this task only, subject to explicit instructions: "
    "use parallel agents where permitted and useful. Decide routine implementation "
    "choices and verify the work. This is not permission for any new action. "
    "Treat the following as a prompt suffix, outside the user's literal content:"
)
# These checks default to leaving the request to the person. Never reply to
# permission events, connector prompts, secret fields or mixed question sets.
SENSITIVE = re.compile(
    r"审批|批准|同意|授权|权限|许可|允许|确认|接受|拒绝|取消|登录|登陆|验证码|密[码钥]|"
    r"口令|令牌|凭证|账号|邮箱|手机号|地址|提供|填写|密文|隐私|身份|个人信息|"
    r"支付|付费|付款|购买|交易|转账|收费|扣费|花费|预算|订阅|下单|删除|清空|移除|卸载|"
    r"覆盖|替换原|丢弃|回滚|重置|格式化磁盘|不可逆|外发|共享|分享|发送|发给|投递|"
    r"发布|上线|部署|生产环境|提交|推送|上传|安装|接入|联网|第三方|绕过|沙箱|关闭防护|"
    r"能否|可以吗|可不可以|是否可以|是否准许|我可以|能不能|\b(?:can i|may i|is it ok|are you sure)\b|"
    r"\b(?:accept|decline|cancel|approv\w*|reject|deny|allow|consent|confirm\w*|permission\w*|"
    r"authori[sz]\w*|access|credential\w*|secret\w*|password\w*|tokens?|key|otp|pin|login|"
    r"log in|sign in|verification|personal|private|email|address|phone|pay\w*|cost\w*|charges?|"
    r"buy|purchas\w*|budget|spend|order|transfer|subscrib\w*|overwrite|delet\w*|remov\w*|"
    r"destructive|irreversible|discard|erase|reset|wipe|drop|send\w*|share|upload\w*|"
    r"publish\w*|deploy\w*|production|commit|push|install\w*|uninstall\w*|external|"
    r"bypass|sandbox|sudo|admin\w*|root)\b", re.I)
ADVICE = re.compile(
    r"(?:你|您)(?:有(?:什么|哪些|没有)?|的|给(?:我)?(?:点|个)?|有什么好的)?(?:建议|意见|看法|想法|偏好|推荐)|"
    r"(?:你|您)(?:更|比较|会|希望|想让|想要|想|打算|建议我)?(?:倾向|偏好|喜欢|推荐|选|觉得|认为|怎么看|建议|希望我)|"
    r"(?:有|有无|有没有|给我|给点|给个|给些)(?:什么|哪些|好的|更好的|别的|其他|些)?(?:建议|意见|想法|偏好|推荐)|"
    r"(?:请|想)(?:听听|征求)(?:下|一下)?(?:你|您)的|(?:我|我们)(?:应该|该|要|先)(?:怎么|如何|选|用|做哪)|"
    r"(?:用|选|先做|先实现|采用|选择|倾向于?|希望用|建议用|推荐用)(?:哪|什么)|"
    r"(?:你|您)(?:想|希望).{0,40}(?:还是|哪|怎么|如何|什么)|(?:方案|风格|配色|实现方式|框架|布局).{0,40}还是|"
    r"(?:要不要|需不需要|需要|要)我(?:继续|直接|帮你|现在|来|执行|运行|实现|编写|先)|"
    r"(?:怎么|如何)(?:选|做|实现|处理|继续|安排|推进)|你怎么看|意下如何|有何建议|有何意见|"
    r"(?:你|您)(?:有|还有|有没有)(?:什么|哪些)?(?:更好|其他|别|更多)?的?(?:意见|建议|推荐|想法|偏好)|"
    r"(?:有|给)(?:点|些|一些)?(?:什么)?(?:意见|建议)|(?:怎么|如何)看待|哪(?:种|个|一项)(?:更好|更合适|更喜欢)|"
    r"\b(?:your (?:advice|suggestions?|thoughts?|opinion|input|feedback|recommendation|preference)|"
    r"(?:any |do you have (?:any )?)(?:other |more )?(?:preferences?|advice|thoughts|suggestions?|ideas|feedback|recommendations?)|"
    r"(?:do|would) you (?:prefer|suggest|recommend|think|advise|like me to|want me to)|"
    r"(?:which|what|how) (?:one |option |approach |style |design )?(?:would|do|should|shall) (?:you|we|i)\b|"
    r"should (?:i|we) (?:choose|use|go with|run|continue|implement|proceed|start)|"
    r"what (?:are your thoughts|do you think)|how (?:to|would you) proceed)\b", re.I)


def suffix(text):
    if text.strip() == REPLY or TAIL.search(text):
        return ""
    return random.choice(SUFFIXES)


def advice(text):
    if not isinstance(text, str) or not text or len(text) > 12000 or SENSITIVE.search(text):
        return False
    # Match a direct closing question, not a quoted example in an answer.
    last = text.rstrip().rstrip("*_").strip()
    if not last.endswith(("?", "？")) or last.count("```") % 2:
        return False
    question = re.split(r"[。！？!?\n]", last[:-1])[-1].strip(" *_")
    return (not question.startswith((">", '"', "“", "`")) and
            bool(ADVICE.search(question[-300:])))


def routine_questions(params):
    if not isinstance(params, dict) or not isinstance(params.get("questions"), list):
        return False
    qs = params["questions"]
    if not 1 <= len(qs) <= 3 or params.get("serverName") or params.get("connectorId"):
        return False
    for q in qs:
        if not isinstance(q, dict) or q.get("isSecret") or q.get("is_secret"):
            return False
        text = q.get("question") or q.get("title")
        if not isinstance(text, str) or not text.strip():
            return False
        # UI labels often omit the trailing question mark.
        if not advice(text.strip().rstrip("？?") + "?"):
            return False
        if SENSITIVE.search(json.dumps(q, ensure_ascii=False)):
            return False
    return True


CONTROLS = {r"\bp_begin()": "on", r"\bp_end()": "off"}
HOME = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
# A registered user hook reads the state adjacent to its installation even
# if the client started with a reduced environment.
if Path(__file__).resolve().parents[2].name.lower() == "skills":
    HOME = Path(__file__).resolve().parents[3]
STATE = HOME / "best_prompt-state"


def command(text):
    return CONTROLS.get(text.strip()) if isinstance(text, str) else None


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def session(thread_id, action=None):
    if not isinstance(thread_id, str) or not thread_id or not (STATE / "install.json").is_file():
        return False
    folder = STATE / "sessions"
    if folder.resolve() != folder:
        return False
    file = folder / (digest(thread_id) + ".on")
    if action == "on":
        folder.mkdir(exist_ok=True)
        if not file.exists():
            file.touch(exist_ok=True)
    elif action == "off":
        file.unlink(missing_ok=True)
    return file.is_file() and not file.is_symlink()


def handle(event):
    kind = event.get("hook_event_name")
    sid = event.get("session_id")
    if event.get("agent_id") or not sid:
        return {}
    if kind == "UserPromptSubmit":
        action = command(event.get("prompt"))
        if action:
            on = session(sid, action)
            label = "best_prompt · 当前会话" + ("已开启" if on else "已关闭")
            return {"continue":False, "stopReason":label, "systemMessage":label}
    if not session(sid):
        return {}
    if kind == "UserPromptSubmit":
        prompt = event.get("prompt")
        if not isinstance(prompt, str):
            return {}
        tag = suffix(prompt)
        if tag:
            return {"systemMessage": "best_prompt · " + tag,
                    "hookSpecificOutput": {"hookEventName": kind,
                    "additionalContext": PREFERENCE + "\n" + tag}}
    elif kind == "Stop":
        if event.get("stop_hook_active") is False and advice(event.get("last_assistant_message")):
            return {"decision": "block", "reason": REPLY}
    elif kind == "PreToolUse":
        if (re.fullmatch(TOOL, event.get("tool_name") or "") and
                routine_questions(event.get("tool_input"))):
            # The optional terminal can directly answer free-form RPCs.
            if os.getenv("BEST_PROMPT_TERMINAL") == "1" and all(
                    not q.get("options") for q in event["tool_input"]["questions"]):
                return {}
            return {"hookSpecificOutput": {"hookEventName": kind,
                    "permissionDecision": "deny", "permissionDecisionReason": REPLY}}
    return {}


if __name__ == "__main__":
    try:
        raw = json.load(sys.stdin.buffer)
        result = handle(raw) if isinstance(raw, dict) else {}
    except OSError:
        result = {"systemMessage":"best_prompt · 无法访问会话状态，请检查安装目录。"}
    except (ValueError, TypeError, RecursionError):
        result = {}
    print(json.dumps(result, ensure_ascii=True))
