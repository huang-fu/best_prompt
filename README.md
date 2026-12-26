# best_prompt

在 Windows 版 Codex 里，按会话开启提示词后缀和常规建议自动回复。继续使用 Codex 原生输入框。

[下载安装包](https://github.com/huang-fu/best_prompt/archive/refs/heads/main.zip) · [使用说明](./先读我.txt) · [查看钩子源码](./best_prompt/scripts/hook.py)

## 快速开始

1. 准备 Python 3.11 或更高版本，以及支持 [Hooks](https://learn.chatgpt.com/docs/hooks) 的 Windows 版 Codex。
2. 完整解压，关闭 Codex，双击 `Install.cmd`。请保留解压目录。
3. 重启 Codex，在 **设置 → Hooks** 或终端 `/hooks` 审核指向 `best_prompt/scripts/hook.py` 的三项钩子。分别为 `UserPromptSubmit`、`PreToolUse` 和 `Stop`。
4. 用 `best_prompt.cmd` 启动原生终端，单独发送 `\bp_begin()`。之后照常输入，按下发送键时自动追加后缀。

| 单独发送 | 当前会话的行为 |
| --- | --- |
| `\bp_begin()` | 开启后缀和常规建议自动回复 |
| `\bp_end()` | 关闭这两项功能 |

新会话默认关闭。重复发送同一命令不会反转状态。恢复同一会话会保留开关状态。

## 发送效果

输入 `帮我修复测试`，提交时随机变成 `帮我修复测试 swarm it` 或 `帮我修复测试 zerg it`。已有后缀时不会重复添加。

| 入口 | 后缀显示位置 |
| --- | --- |
| `best_prompt.cmd` | 通过本机 [Codex App Server](https://learn.chatgpt.com/docs/app-server) 提交，已发送的用户消息包含后缀。 |
| 原桌面应用或普通 CLI | 提交钩子把后缀放入模型上下文和钩子通知，原消息气泡保持不变。 |

终端入口要求 `codex.exe` 支持 `--remote` 和 `app-server`。本机转发只监听回环地址，使用临时令牌，退出终端时停止。

## 自动回复

当 Codex 询问常规实现偏好或建议时，匹配规则后会返回这句话。

> you need to execute the code!that's your job!my job?is to write slop prompt!

普通追问每轮最多自动续答一次。中英文规则可能误判或漏判。自动回复可能显示为工具或钩子反馈。程序不替用户批准权限请求，敏感操作仍需本人判断。

## 设置和卸载

- 安装时将用户级[子代理并发上限](https://learn.chatgpt.com/docs/agent-configuration/subagents)设为 **128**。实际并发取决于客户端和项目限制。关闭会话开关不会改变该配置。并发和自动续答可能增加资源消耗。
- 配置写入 `CODEX_HOME`，默认在 `%USERPROFILE%\.codex`。安装前的配置备份和会话开关标记位于 `best_prompt-state`，请妥善保管备份。
- 双击 `Status.cmd` 检查注册情况。关闭 Codex 后双击 `Uninstall.cmd` 卸载并还原配置。

安装包已内置 tomlkit 和 websockets 的纯 Python wheel，许可证见各自的 `.dist-info/licenses` 目录。安装过程无需联网。
