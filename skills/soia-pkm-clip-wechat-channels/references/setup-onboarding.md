# 零基础前期准备与首次接入指南

当 `wx_channels_ctl.py doctor --json` 或 `media_pipeline.py doctor --json` 报告缺少本地组件、证书未就绪或微信未联通时，按以下 5 步依次完成一次性初始化。

> **安全边界**：涉及 `sudo`、系统钥匙串根证书信任、macOS 隔离属性移除或全局依赖安装时，Agent 只提供明确命令由用户本人确认执行，绝不代为修改系统安全设置。

---

## 第 1 步：安装本地下载器 `wx_video_download`

本技能通过开源项目 **`ltaoo/wx_channels_download`**（https://github.com/ltaoo/wx_channels_download ）的本地 MCP 与页面代理接口工作。

> **开源协议提示**：该项目采用 `MIT License + Commons Clause v1.0`，允许个人学习、内部自用与二次开发，但**不得将软件本体或其核心功能作为商品/付费服务对外售卖**。

1. 打开官方 GitHub Releases 页面，按本机架构下载对应压缩包与 `checksums.txt`（例如 Apple Silicon 选 `darwin_arm64`，Intel Mac 选 `darwin_amd64`，Windows 选 `windows_amd64`）。
2. 校验压缩包 SHA-256 后解压至默认目录 `~/.local/share/wx_channels_download/`（路径可通过环境变量 `WX_CHANNELS_HOME` 覆盖）：

```bash
mkdir -p ~/.local/share/wx_channels_download
# 示例（按实际下载版本名替换）：
shasum -a 256 -c wx_video_download_*_checksums.txt --ignore-missing
unzip wx_video_download_*_darwin_arm64.zip -d ~/.local/share/wx_channels_download
chmod +x ~/.local/share/wx_channels_download/wx_video_download
```

3. macOS 首次运行若被系统拦截，请由用户本人于「系统设置 → 隐私与安全性」点选允许运行，勿批量移除整机目录隔离属性。

---

## 第 2 步：初始化 `config.yaml`

在 `~/.local/share/wx_channels_download/config.yaml` 写入最小配置：

- **场景 A（普通直连网络，无虚拟网卡/企业代理冲突）**：开启 `mcp.enabled: true`（端口 `2022`）与本地代理端口 `2023`，设置本地下载目录（**不要把 MP4 放进 Obsidian vault 仓库**）。
- **场景 B（本机已有企业代理 / 虚拟网卡分流环境，推荐防回环模式）**：关闭 `proxy.system` 与 `proxy.tun`，将 `proxy.upstreamProxy` 指向内置物理网卡直连转发 `http://127.0.0.1:2024`（详见 [service-topology.md](./service-topology.md)）：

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
  dir: "/Users/<you>/Downloads/soia-pkm-clip-wechat-channels"
channels:
  download:
    defaultHighest: false
```

---

## 第 3 步：信任本地根证书并**彻底重启微信**

微信视频号页面注入依赖本地 HTTPS 代理证书与重新加载的微信进程，**仅在运行中的微信里刷新窗口通常不会生效**：

1. **生成并手动信任根证书**（仅需做一次）：
   - 首次启动 `wx_video_download` 会在其数据目录生成本地根证书（`.crt` / `.pem`）。
   - macOS：双击证书导入「钥匙串访问」，打开证书详情 →「信任」→ 将「使用此证书时」设为**始终信任**（系统会弹出密码/指纹确认，由用户亲自完成）。
   - Windows：双击证书导入「当前用户 → 受信任的根证书颁发机构」。
2. **启动本技能托管服务**：
   ```bash
   python3 scripts/wx_channels_ctl.py start --json
   ```
   若采用多代理分流模式，请在本机网络分流工具里启用「仅视频号相关域名走 `127.0.0.1:2023`」规则。
3. **彻底退出并重启桌面端微信（关键步骤）**：
   - macOS 使用 `⌘Q` 完全退出微信（确认菜单栏与活动监视器中无残留 WeChat 进程），等待 3 秒后重新打开微信并登录。
   - 若微信 4.x 仍未显示下载按钮，按 [service-topology.md](./service-topology.md) 第 3 节清理 `radium/web/profiles/` 缓存后再次退出重启微信。
4. **验收信号**：打开任意视频号作品或直播回放页面出现下载菜单，且运行 `doctor` 返回 `wx_video_download_mcp.status.available == true`。

---

## 第 4 步：安装本地音视频转写与配图依赖（供 `soia-pkm-transcribe-media`）

1. **安装 `ffmpeg` / `ffprobe`（必选，用于抽 16kHz 音频与静音切片）**：
   - macOS：`brew install ffmpeg`
   - Ubuntu/Debian：`sudo apt install ffmpeg`
   - Windows：`winget install Gyan.FFmpeg`
2. **准备本地零 Token 语音转写引擎（任选其一）**：
   - **Apple Silicon macOS（推荐 · SoiaDeck `omlx` + `Qwen3-ASR-1.7B-bf16`）**：
     安装 SoiaDeck 并拉取转写模型（详见 `soia-pkm-transcribe-media/references/omlx-runtime.md`）：
     ```bash
     soiadeck -pl llm market install mlx-community/Qwen3-ASR-1.7B-bf16 --source ms --yes
     python3 <transcribe-skill>/scripts/media_pipeline.py ensure-omlx --json
     ```
   - **其他系统 / 自定义 OpenAI 兼容 STT**：部署本地 `faster-whisper-server`、`whisper.cpp` 或其他兼容 `/v1/audio/transcriptions` 的回环服务，在 `~/.config/soia-skills/soia-pkm-transcribe-media/config.yml` 配置 `SOIA_OMLX_BASE_URL` 与 `SOIA_OMLX_ASR_MODEL`。
3. **可选依赖（按需安装）**：
   - 高清 2x 杂志风信息图渲染：Python `playwright` + Chromium（`playwright install chromium`）；缺失时自动降级为纯文本表格 + Mermaid。
   - YouTube 官方字幕/音频直采：`yt-dlp`（`brew install yt-dlp`）。

---

## 第 5 步：全链路体检放行

依次运行两侧体检脚本，确认核心字段全部就绪后即可开始同步目录与批量下载转写：

```bash
python3 <wechat-channels-skill>/scripts/wx_channels_ctl.py doctor --json
python3 <transcribe-skill>/scripts/media_pipeline.py doctor --json
```

若 `onboarding_steps` 数组为空，表示环境已 100% 就绪；若非空，按数组中的分步提示逐项补齐即可。
