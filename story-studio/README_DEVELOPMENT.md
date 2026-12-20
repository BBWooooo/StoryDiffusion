# Story Studio 开发维护说明

本文记录 Story Studio 的关键修改和代码入口。面向后续开发维护；项目运行方法仍以 [`README.md`](README.md) 为准。

## 当前范围

- 单一主角。
- 每个故事 4–6 幅静态分镜。
- 支持文本描述和单张参考图两种角色控制方式。
- 支持无 GPU 的 mock 模式，以及连接低显存 StoryDiffusion 的 Gradio 模式。
- 中文排版、PDF 和 PNG 长图导出由浏览器完成。

## 请求流程

```text
故事原文 → POST /api/storyboard → 4–6幅可编辑中文分镜
中文分镜 → POST /api/prompts    → 固定角色标记的英文提示词
英文提示 → POST /api/generate   → mock图片或StoryDiffusion
```

## 已完成修改记录

### 1. 加入 Story Studio 网页

- 新增静态网页、FastAPI 服务和低显存启动器。
- 网页入口：`web/index.html`。
- 网页服务：`studio_server.py`。
- 低显存模型启动：`launch_backend.py`。

### 2. 统一为蓝黄玻璃视觉

- 蓝黄渐变背景、磨砂玻璃、按钮高光和控件交互集中在 `web/studio.css`。
- 页面导航和环境光结构位于 `web/index.html`。
- 已取消普通卡片的悬停上浮，按钮和输入控件交互保留。

### 3. 固定单一主角

- 前端校验位于 `web/studio.js` 的 `validateStory()`。
- 后端最终校验位于 `story_contract.py` 的 `parse_generation_form()`。
- 参考图模式只允许上传一张图，校验位于 `studio_server.py` 的 `_save_references()`。

### 4. 固定 4–6 幅分镜

- 后端常量：`story_contract.py` 中的 `MIN_SCENES`、`MAX_SCENES`。
- 前端常量：`web/studio.js` 中的 `STORY_LIMITS`。
- 3幅及以下、7幅及以上都会拒绝生成。
- 原项目 README 要求至少3个提示，并推荐5–6个；本项目据此收敛为4–6幅。

### 5. 统一参数契约

- 所有数值参数范围和默认值集中在 `story_contract.py` 的 `PARAMETERS`。
- 验证后的请求对象是 `GenerationRequest`。
- `GenerationRequest.to_gradio_args()` 严格按照原版 `process_generation()` 的20个位置参数输出。
- 原版隐藏且未实际使用的 `Ip_Adapter_Strength` 固定为 `0.5`。
- 原模型排版固定为 `No typesetting (default)`；实际排版由网页负责。
- 前端采样步数默认值已与原版统一为35。

### 6. 增加模拟生成模式

- `generation_backends.py` 中：
  - `MockGenerationBackend`：不加载模型，按分镜数量返回本地示例图。
  - `GradioGenerationBackend`：连接低显存 Gradio 服务。
- `studio_server.py` 的 `_build_backend()` 负责选择后端。
- 启动参数：`--backend mock` 或 `--backend gradio`。
- 默认后端仍为 `gradio`。

### 7. 增加自动测试

- `tests/test_story_contract.py`：单主角、4–6幅、Gradio参数顺序。
- `tests/test_frontend_contract.py`：检查前端参数与Python合同一致。
- `tests/test_generation_backends.py`：检查mock返回数量和标题。

### 8. 增加故事拆分与提示词转换工作流

- `language_contract.py`：定义故事原文、单主角、4–6幅中文分镜及中英文一一对应契约。
- `language_backends.py`：提供不依赖大模型的 `MockLanguageBackend`。
- `studio_server.py`：新增 `POST /api/storyboard` 与 `POST /api/prompts`；原 `/api/generate` 保持图片生成职责。
- `web/index.html`、`web/studio.js`：增加故事原文输入和“生成分镜”，中文分镜可编辑；生成插图前自动转换英文。
- 内部角色标记固定为 `[Protagonist]`，中文 `[角色名]` 由程序映射，禁止语言模型自行翻译角色名。
- `tests/test_language_workflow.py`：覆盖数量、顺序、单一主角、角色标记与参考图 `img` 触发词。

### 9. 接入 DeepSeek 中文分镜

- `language_backends.py` 新增 `DeepSeekStoryboardBackend`，通过 OpenAI 兼容接口请求严格 JSON。
- DeepSeek 根据故事节奏自动选择 4–6 幅；`language_contract.py` 继续校验数量、顺序和单主角标记。
- 空内容、无效 JSON 或不合格分镜会自动重试一次；API Key 只读取 `DEEPSEEK_API_KEY` 环境变量。
- `studio_server.py` 将分镜后端和提示词后端分离；当前仅分镜使用 DeepSeek，英文转换仍为 mock。
- 启动参数：`--storyboard-backend deepseek`；模型和地址分别读取 `DEEPSEEK_MODEL`、`DEEPSEEK_BASE_URL`。
- `tests/test_language_workflow.py` 使用假客户端验证 5 幅结果、JSON模式和空响应重试，不产生真实 API 费用。

### 10. 接入 DeepSeek 英文提示词转换

- `language_backends.py` 新增 `DeepSeekPromptBackend`，一次批量转换用户最终编辑的全部中文分镜。
- 中文角色名在请求前替换为 `__PROTAGONIST__`，无主角标记替换为 `__NO_CHARACTER__`；返回后由程序恢复为 `[Protagonist]`、`[NC]`。
- 英文人物描述、分镜数量、编号、顺序、中文原文、角色标记和中文残留均由现有契约校验。
- 参考图模式由程序稳定加入 PhotoMaker 的 `person img` 触发词，不依赖模型自行决定。
- `studio_server.py` 新增 `--prompt-backend deepseek`；图片后端仍可保持 `--backend mock`。
- 自动测试使用假客户端覆盖角色名保护、`[NC]`、参考图触发词、顺序错误重试，不消耗 API 额度。

## 关键文件索引

| 文件 | 主要职责 | 常用修改位置 |
|---|---|---|
| `story_contract.py` | 业务规则和参数合同 | `PARAMETERS`、`GenerationRequest`、`parse_generation_form()` |
| `generation_backends.py` | 模拟/真实生成实现 | `MockGenerationBackend`、`GradioGenerationBackend` |
| `language_contract.py` | 分镜与提示词数据合同 | `parse_storyboard_request()`、`parse_prompt_request()`、结果校验函数 |
| `language_backends.py` | 故事拆分/提示词转换后端 | `MockLanguageBackend`；后续在此增加真实API实现 |
| `studio_server.py` | FastAPI、上传、并发锁 | `_save_references()`、`make_app()`、`_build_backend()` |
| `launch_backend.py` | 启动原低显存Gradio | `main()`、`launch_local()` |
| `web/studio.js` | 表单、前端校验、生成和导出 | `beforeLayout`、`validateStory()`、表单 `submit` 事件 |
| `web/index.html` | 页面内容和控件结构 | `#story-form`、`#preview`、`#export-dialog` |
| `web/studio.css` | 全部视觉样式 | `.glass`、`.panel`、`.pill`、响应式媒体查询 |
| `tests/` | 防止修改破坏合同 | 三个 `test_*.py` 文件 |

## 常见修改方法

### 修改参数范围或默认值

1. 修改 `story_contract.py` 的 `PARAMETERS`。
2. 同步修改 `web/studio.js` 的参数对象。
3. 运行测试；`test_frontend_contract.py` 会检查两边是否一致。

### 修改分镜数量

1. 修改 `story_contract.py` 的 `MIN_SCENES`、`MAX_SCENES`。
2. 同步修改 `web/studio.js` 的 `STORY_LIMITS`。
3. 更新错误提示和测试用例。

### 增加新的生成后端

1. 在 `generation_backends.py` 增加实现，提供 `name` 和 `generate()`。
2. 在 `studio_server.py` 的 `_build_backend()` 注册。
3. 为新后端增加独立测试。

### 后续接入中文翻译

- 不要直接改 `GenerationRequest.to_gradio_args()`。
- 建议新增独立翻译模块，将中文内容转换成：中文导出标题 + 英文模型提示词。
- API Key 只能放环境变量或 `.env`，禁止提交到 Git。
- 保留英文直通模式，便于区分翻译问题和生成问题。

## 运行与验证

无 GPU 模拟运行：

```powershell
cd story-studio
python studio_server.py --backend mock
```

DeepSeek真实分镜 + 模拟图片：

```powershell
$env:DEEPSEEK_API_KEY = "仅在本机终端设置，不要写入代码"
$env:DEEPSEEK_BASE_URL = "https://api.deepseek.com"
$env:DEEPSEEK_MODEL = "deepseek-flash"
python studio_server.py --backend mock --storyboard-backend deepseek
```

DeepSeek真实分镜和英文提示词 + 模拟图片：

```powershell
python studio_server.py --backend mock --storyboard-backend deepseek --prompt-backend deepseek
```

真实低显存后端：

```powershell
python launch_backend.py --repo "D:\StoryDiffusion" --port 7860
python studio_server.py --backend gradio --backend-port 7860
```

自动测试：

```powershell
cd story-studio
python -m unittest discover -s tests -v
node --check web/studio.js
```

## 修改注意事项

- 不要改变 `to_gradio_args()` 的顺序，除非原版 `process_generation()` 入参发生变化。
- 修改参数后必须运行前后端合同测试。
- mock通过不代表真实模型已通过；Gradio、显存、参考图和返回格式仍需在AutoDL验收。
- 不提交模型权重、生成结果、缓存、`.env` 或API Key。
- 每次完成一组功能后，在本文“已完成修改记录”末尾追加一节，并注明关键文件和验证结果。
