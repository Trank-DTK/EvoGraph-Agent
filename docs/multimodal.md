# 多模态问答操作指南

## 在 Windows 上使用

从项目根目录双击 `start-evograph.cmd`，在 [本机工作台](http://127.0.0.1:8787/) 注册或登录后进入「多模态问答」。详见[账号和记忆](local-workbench.md#账号和记忆)。本机升级后请关闭旧工作台并重新启动。Nexent、Neo4j、8765 沙盘可保持运行。

新电脑先按 [Windows 环境](windows.md) 建立 Python 3.11 虚拟环境和本机配置，再运行以下命令。语音包只需下载一次，存放在 Git 忽略的 `data_local`，脚本会校验压缩包摘要。使用本地 OCR 还需 Windows 中文简体光学字符识别语言功能和 Windows PowerShell 5.1。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.install_voice
.\.venv\Scripts\python.exe -B -X utf8 -m workbench --open
```

语音识别使用 [Vosk 中文小模型 0.22](https://alphacephei.com/vosk/models)，约 42 MB。音视频解码由 imageio-ffmpeg 提供。

## 一次完整操作

1. 在右侧「工具 → 解析」选好模式。默认图片、音频、视频都由本机处理。选择远程媒体模型时，添加附件会先单独询问是否发送图片、音频或完整视频。
2. 选择文件、拖入材料、粘贴图片或点击「录音」。录音按钮需要浏览器麦克风授权。停止录音后可将转写用作提问。
3. 校对每个附件的文字。特别注意字母大小写、连字符、型号、版本和单位。附件按当前显示顺序编号。没有识别出文字的图片或视频可以对照预览填写说明。
4. 选「Nexent」可使用本机已绑定的资料核验 Skill 和 MCP 工具，首次使用请在「用户配置」绑定 Nexent 账号。使用「直连」可单独分析附件，无需登录 Nexent，不使用 Skill 和图谱。推荐先以「直连」比较多份材料，再用 Nexent 复核域内证据。
5. 检查外发内容，按 Enter 或点击发送按钮。问答阶段会发送提问、编辑后的附件文字、近期上下文和长期偏好，Nexent 还会使用指定域内的检索内容。原始附件不自动写入知识库。媒体模型解析阶段是单独的请求。生成正文时会逐段显示在同一条回复中；工具调用状态在「调用与证据」中单独显示。若服务在结束时返回修订后的完整答复，页面用最终版本替换临时片段，不会重复拼接。
6. 点击回答中的图片查看大图，在「调用与证据」中查看原文。如需外部参考图，在「用户配置」勾选「联网搜索配图」并保存（默认关闭，按账号保存，重新登录后仍生效）。开启后，每轮回答完成时工作台会根据小标题或无标题段落的首行匹配预设的公开主题词，异步检索图片并插入对应段落，不阻塞正文显示；外部图片与项目已核验的证据分开展示并标注「未经图谱核验」。关闭开关后不再发起外部图片搜索。
7. 点击「新对话」开始新的话题。刷新后可从左侧历史恢复已完成的对话和附件文字；配图会随原回答加密保存并对应原段落，重新打开时不会再次搜索。临时图片预览失效时仍保留简短说明与来源链接。原附件预览仅在当前页面展示。

### 可复现示例

- 选择模拟域，上传 `examples/fixture/plate-07.png`，提问「请查 D2 的铭牌，逐项核验附件中的设备、型号和版本，列出完整证据编号」。仅当图片摘要与已知模拟样本完全相符时，自动使用已有的校对记录并标识来源。
- 选择直连，添加铭牌和 `examples/fixture/D1.md`，提问「两份材料中的设备编号和修订版是否一致？请分附件说明」。两份模拟材料属于不同设备。
- 在「用户配置」开启「联网搜索配图」后，可以提问了解 Columbia 与 Argo Commodore 两起事故。工作台根据回答的小标题或无标题段落的首行匹配公开主题，只发送预设检索词，未匹配时跳过该段。使用 Wikimedia Commons 时，这两个案例分别检索船舶配电板和机舱的示意图。图片不能作为事故现场证据，引用前请核对来源与许可。

## 接入自己的服务

在本机项目根目录的 `.env` 中填写 [配置模板](../.env.example) 对应字段。保存后刷新页面，未配置的模型不出现在选项中。不要把真实密钥放进代码、截图或 Git。URL 填服务前缀，例如供应商要求 `/v1/chat/completions` 时前缀要包含 `/v1`。仅支持 HTTPS 或回环地址 HTTP。已有 Nexent 草稿的模型在平台内配置。

| 选项 | 变量前缀或密钥 | 接口约定 |
| --- | --- | --- |
| 直连主模型 | CHAT | OpenAI 兼容 chat/completions。可沿用 DeepSeek |
| 直连备选 | ALT_CHAT | 自选第二个文本服务，按下拉框切换 |
| 图像理解 | VISION | chat/completions，image_url 携带内嵌 JPEG |
| 语音识别 | ASR | audio/transcriptions，multipart WAV，返回 text |
| 视频理解 | VIDEO | chat/completions，video_url 携带内嵌视频。仅支持该输入格式的服务可用 |
| 图片搜索 | TAVILY_API_KEY | [Tavily Search](https://docs.tavily.com/documentation/api-reference/endpoint/search)，可与任一回答模型组合 |
| 免密钥搜索 | 无 | Wikimedia Commons，返回图片预览和来源链接 |

直连回答以 `stream=true` 请求 OpenAI 兼容的流式响应，逐段显示 `delta.content`，不展示推理字段或工具参数。直连回答、图像理解和视频理解要求服务返回 `finish_reason=stop`。达到长度限制、被过滤或缺少正常结束标记时，工作台提示输出未完成，清除临时片段，不把残缺正文写入历史或加入后续上下文。语音转写使用独立接口。

模型前缀均需填写 `_API_BASE_URL`、`_MODEL` 和 `_API_KEY`。仅本机无认证推理服务可省略密钥。DeepSeek 用于回答，图片搜索独立选择。选择图像模型会发送经过尺寸限制和重新编码的 JPEG。视频模型会收到原始视频，可能含声音和元数据。

## 范围与限制

- 每次最多 6 份，每份 20 MiB。问题最多 1200 字，每份文本最多保留 16000 字，发送前合计含编号最多 24000 字。服务商还可能有更低的上下文或文件限制。
- 图片支持 PNG、JPEG 和 WebP，最多 2000 万像素。普通照片的内容理解需视觉模型。本地 OCR 只提取文字。
- 录音支持 WAV、MP3、M4A、OGG 和浏览器录音。取前 180 秒，默认本地普通话识别。视频支持 MP4、MOV、WebM。默认取前 30 秒、每 6 秒一帧做 OCR，不分析声轨和连续动作。
- PDF 提取前 40 页文字，最多对 4 张无文字层页面执行 OCR。DOCX 提取正文与表格，保留段落、制表符和手动换行，不解析嵌入图片、批注及页眉。MD 使用 UTF-8，不加载链接。
- 自动配图每轮最多检索 2 个不同的公开主题，最多展示 3 张图。默认使用 Wikimedia Commons；配置 `TAVILY_API_KEY` 后优先使用 Tavily，可能计费。仅抓取公开 HTTPS 图片，不会执行网页脚本、携带浏览器登录信息或读取局域网资源。网络代理将域名解析到 198.18.0.0/15 时，只接受预设 Wikimedia 站点及本机配置明确列出的可信域名。必要时用 `MEDIA_PROXY_HOSTS` 逐个填写经确认的公开图片 CDN 主机名，以英文逗号分隔，不接受通配符。
- 图文输出展示附件预览、模型引用的本域铭牌和单独检索的外部参考图。配图是异步补充，搜索超时、无结果或图片失效都不会影响已显示的文字回答；迟到的结果只写入发起检索的轮次。图片与答案的相关性需人工核实，不作为审批依据。

## 接口与测试

沿用 [本地接口限制](local-workbench.md#接口与测试)。媒体以外的 POST 请求体均为 JSON。

| 路径 | 功能 |
| --- | --- |
| GET /api/providers | 仅返回模型名称和本地语音、Tavily 可用标志 |
| POST /api/media/{扩展名}?mode=local | 文件原始字节，返回文字、提示和缩略图。模型模式 vision、asr、video 另需 X-Media-Consent 值 yes |
| POST /api/chat | 工作台默认问答入口，支持 Nexent 和直连，逐段返回正文并保存历史 |
| POST /api/nexent | 原问答接口，新增可选 context 字段 |
| POST /api/direct | slot、question、context、consent，流式返回正文片段、工具事件和最终答案 |
| POST /api/threads/{id}/illustrations | 请求体 `seq`。仅当账号开启联网配图时为该轮检索一次并随回答保存配图，已有配图直接返回，不重复搜索 |
| POST /api/illustrations | 保留手动接口：source 取 commons、page 或 tavily，term 指定关键词或网址，需 consent 为真；工作台界面不再单独展示入口 |

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m unittest tests.test_multimodal_ui tests.test_local_workbench tests.test_workbench tests.test_decision_ui
```
