# 三服务拓扑、物理网卡防回环直连与 WeChat 4.x 排障指南

本文档为跨 Agent 共享运行手册，使任何新接入的 Agent 无需翻查旧对话即可理解并排障本地抓取与转写服务。

## 1. 三服务全景架构

```mermaid
flowchart LR
  WC["桌面端微信视频号"] -->|"仅匹配视频号域名转发至本机端口"| P2023["wx_video_download<br/>127.0.0.1:2023 代理<br/>127.0.0.1:2022 MCP"]
  P2023 -->|"upstreamProxy 走物理网卡直连防回环"| P2024["en0_direct_proxy.py<br/>127.0.0.1:2024<br/>IP_BOUND_IF 绑定物理网卡 + 直连 DNS"]
  P2024 -->|"直连国内 CDN"| CDN["微信视频号 CDN"]
  P2023 -->|"落盘 .part → .mp4"| DL["本地下载目录<br/>（不进 vault）"]
  DL -->|"ffmpeg 抽 16kHz MP3"| OMLX["SoiaDeck omlx<br/>127.0.0.1:21005/v1<br/>Qwen3-ASR + 本地 LLM"]
  OMLX -->|"逐字稿 + 线上强模型终审精修"| VAULT["Obsidian 视频馆<br/>原始明细 + 图文深度整理稿"]
```

| 服务 | 监听地址 | 职责 | 生命周期管理 |
|---|---|---|---|
| `en0_direct_proxy.py` | `127.0.0.1:2024` | macOS `IP_BOUND_IF` 物理网卡直连上游 + 直连 DNS，避免系统网络分流环境下的代理回环 | `wx_channels_ctl.py start / stop` |
| `wx_video_download` | `127.0.0.1:2023`（代理）<br>`127.0.0.1:2022`（MCP） | 注入视频号页面下载按钮，提供本机 MCP 目录查询 | `wx_channels_ctl.py start / stop` |
| SoiaDeck `omlx` | `127.0.0.1:21005/v1` | 本地零 token `Qwen3-ASR` 转写与可选本地 LLM 粗纲 | `soia-pkm-transcribe-media` 的 `ensure-omlx`（空闲自动释放显存） |

## 2. 为什么需要 `en0_direct_proxy.py`（多代理环境防回环方案）

当 macOS 本机同时运行企业代理或虚拟网卡流量接管工具（如 `NEPacketTunnelProvider` + RFC 2544 保留段地址映射）时，常见两个问题：
1. 系统全局代理被虚拟网卡层接管，直接让 `wx_video_download` 修改系统代理可能无法生效；
2. 若在用户现有的本机网络分流规则里仅把微信视频号域名指向 `127.0.0.1:2023`，而 `wx_video_download` 的出站流量又被虚拟网卡重新捕回，就会形成无限代理回环。

**零回环解法**：
- 在 `wx_channels_download/config.yaml` 中关闭自动接管系统代理，并将上游指向本机 `en0_direct_proxy`：

```yaml
proxy:
  system: false
  tun: false
  port: 2023
  upstreamProxy: "http://127.0.0.1:2024"
skipInstallRootCert: true
mcp:
  enabled: true
  port: 2022
download:
  dir: "<your-local-download-dir>"
channels:
  download:
    defaultHighest: false
```

- 用户只需在自己的网络分流工具里新增指向 `127.0.0.1:2023` 的本机 HTTP 上游，并仅对微信视频号相关域名（如 `channels.weixin.qq.com`、`finder.video.qq.com` 等）启用转发；其余网络流量保持原有路由互不干扰。
- `en0_direct_proxy.py` 将出站 UDP DNS（`223.5.5.5` / `119.29.29.29`，自动过滤 `198.18.*` 保留映射地址）与 TCP 套接字全部通过 `IP_BOUND_IF` 绑定到物理出口网卡（默认 `en0`，可用 `--iface` 切换），彻底避免代理回环。

## 3. WeChat 4.x LiteApp SDK 缓存排障

如果 `doctor` 显示 `2022`/`2023`/`2024` 均已监听、根证书已由用户信任，但微信视频号窗口仍未出现下载按钮：
1. 常见原因是微信 4.x 的 `radium/web/profiles/` 缓存了旧版未注入脚本，或之前曾误用 `sudo` 运行导致 `.wxchannels-liteapp-sdk-version` / 备份目录属主变为 `root`。
2. 处理原则：先完全退出微信；若属主异常，向用户给出修正属主的命令由用户自行执行（技能不替用户执行 `sudo`）；重启 `wx_video_download` 让其清理缓存后再打开微信视频号，并通过 `doctor` 核对 `get_wxchannels_status` 返回 `available: true`。

## 4. 任务结束清理清单

1. 确认下载目录中没有仍在增长的 `.part` 文件后再运行 `python3 scripts/wx_channels_ctl.py stop --json`。
2. 提醒用户按需关闭微信视频号域名的本机分流规则，恢复日常零介入网络状态。
