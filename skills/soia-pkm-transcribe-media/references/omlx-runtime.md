# 本地 ASR / LLM 运行时托管指南（SoiaDeck `omlx`）

本参考供任何新会话或不同宿主 Agent 快速识别、唤醒和排障本地音视频转写服务，避免换一个 Agent 后不清楚端口与引擎关系。

## 1. 服务拓扑与默认约定

| 组件 | 默认端点 / 命令 | 用途 | 备注 |
|---|---|---|---|
| SoiaDeck 守护进程 | `soiadeck` / `http://127.0.0.1:21998` | 本地模型下载与 `omlx` 生命周期管理 | 仅回环监听 |
| `omlx` 推理服务 | `http://127.0.0.1:21005/v1` | OpenAI 兼容 `/v1/audio/transcriptions` 与 `/v1/chat/completions` | 空闲一段时间会自动卸载释放显存 |
| ASR 模型（默认） | `Qwen3-ASR-1.7B-bf16` | 中文/中英混合静音分段转写 | 由 `omlx` 作为 `audio_stt` 自动挂载 |
| 本地粗纲 LLM（可选） | `Qwen4-35B-A3B-oQ8e-mtp` | 本地长上下文初版摘要与 5–8 章时间轴 | 正式终审与图文精修由线上强模型完成；若计划交线上精修可停用省显存 |
| 轻量唤醒模型（默认） | `inkling-2-mini` | 仅用于 `omlx` 休眠后最小代价拉起端口 `21005` | 启动后 `Qwen3-ASR` 同端口立即可用；**不建议**用作长逐字稿摘要（其强制思考链易耗尽 token） |

## 2. 跨 Agent 标准自举命令

### 一步体检

```bash
python3 scripts/media_pipeline.py doctor --json
```

关键字段：
- `ffmpeg_available` / `ffprobe_available`：必须为 `true`。
- `omlx.reachable`：`false` 表示 `omlx` 空闲已休眠或未启动，属于正常现象，直接跑 `ensure-omlx` 即可。
- `omlx.models`：确认目标 `asr_model` 已出现在 `/v1/models` 列表中。

### 自动唤醒休眠的 `omlx`

```bash
python3 scripts/media_pipeline.py ensure-omlx --json
```

逻辑：先探测 `GET <base_url>/models`；若端口未响应，自动执行：

```bash
soiadeck -pl llm start <wake-model> --yes
```

并轮询等待 `/v1/models` 返回 200（默认超时 90 秒）。

## 3. 常见排障

1. **误把 ASR 模型挂到纯文本引擎（如 `mlx_lm` 端口 `21000`）**：
   - `Qwen3-ASR` 需要 `omlx` 的 `/v1/audio/transcriptions` 接口，不要用仅支持文本补全的端口调用。
2. **首次下载模型很慢或中断**：
   - 使用国内镜像源安装示例（须经用户授权后执行）：
     `soiadeck -pl llm market install mlx-community/Qwen3-ASR-1.7B-bf16 --source ms --yes`
3. **本地 80–120 分钟长音频超时或中途断电**：
   - `media_pipeline.py transcribe` 默认将音频按静音切分为约 60 秒分段，并将每段结果追加写入状态目录的 `.jsonl` 检查点；重跑相同命令会自动从断点续传，不会重复识别已完成分段。
4. **使用非 SoiaDeck 的 OpenAI 兼容端点**：
   - 通过 `--base-url`、`--asr-model`、`--llm-model` 或环境变量 `SOIA_OMLX_BASE_URL` 覆盖即可，无需修改脚本。
5. **移动端独占的合法已购回放（只取音频入库）**：
   - 当内容仅支持在手机或 macOS iPhone 镜像中播放（且用户已合法购买/解锁）时，禁止绕过或破解加密流；用户可在 macOS 使用虚拟内录声卡（如 `BlackHole 2ch`）将合法播放音轨录成 `.m4a` / `.mp3`（如倍速录制可用 `ffmpeg -i in.m4a -filter:a "atempo=0.5" out.mp3` 还原原速），再直接把音频文件交给 `media_pipeline.py transcribe` 走完全一致的转写与图文精修流程。
