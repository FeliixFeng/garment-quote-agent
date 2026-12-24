# 服装商品图文核验与消费顾问智能体

面向消费者的纺织服装信息理解、面料/洗护知识解释与消费决策辅助 Web 演示应用。用户可以上传商品详情、成分标签或洗护标签图片并描述问题；系统调用多模态模型，结合本地 RAG 知识卡片与确定性商品规则，给出可核对的建议。

## 当前实现

- **咨询 `/`**：文字与单张图片输入、多轮追问、图片局部只用于当次分析；会话自动保存在本地 SQLite。
- **咨询档案 `/history`**：按会话查看完整多轮内容，搜索、重命名、删除并可继续原会话。
- **Agent 流程**：LangGraph 将知识检索、模型分析、澄清结束/商品规则比较组织成显式条件流程。对话轮次与上下文由本地 SQLite 管理；上传图片不落盘。
- **RAG**：项目内 `data/knowledge.json` 知识卡片；调用配置的 Ollama Embedding 服务生成查询向量，本地 SQLite 保存索引和向量并执行余弦相似度检索。知识服务不可用时明确退化，不伪造引用。
- **演示商品**：`data/products.json` 是合成样例，预算和关键词筛选由 Python 规则执行，不代表真实在售商品。
- **测试图片**：`data/test-fixtures/` 提供三张本地绘制的清晰、护理文字卡和不完整标签 PNG，以及人工测试建议；不是商品真图或标准洗护符号图。
- **安全边界**：模型不能仅凭外观断言成分、质量或真伪；未知、模糊信息会提示核对。图片不落盘。

## 技术栈

Python、FastAPI、LangGraph、SQLite、Vue 3、TypeScript、Vue Router、Vite、Tailwind CSS。聊天模型通过 OpenAI 兼容接口连接火山方舟；Embedding 通过 Ollama HTTP API 连接现有服务。

## 本地运行

要求 Node.js、`uv` 和可用的模型/Embedding 服务。密钥配置在被 Git 忽略的本地 `.env`：

```dotenv
ARK_API_KEY=你的火山方舟密钥
ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/plan/v3
ARK_MODEL=deepseek-v4.1-flash-1214
EMBEDDING_BASE_URL=http://你的Ollama地址:11434
EMBEDDING_MODEL=qwen3-embedding:0.6b
# DATABASE_PATH=data/runtime/app.db
```

启动：

```bash
uv sync
npm install
npm run build
uv run uvicorn garment_quote_agent.main:app --app-dir src --host 127.0.0.1 --port 8765
```

浏览器访问 `http://127.0.0.1:8765`。开发前端可运行 `npm run dev`，Vite 配置将 API 请求代理到本地 FastAPI 服务。

## 测试与构建

```bash
uv run pytest -q
npm run build
```

测试使用模拟模型与隔离数据，不会调用真实聊天模型。首次真实咨询会触发配置的外部模型 API；`/api/health` 会尝试检查 Embedding 服务。

## API 摘要

- `GET /api/health`
- `GET|POST /api/sessions`
- `GET|PATCH|DELETE /api/sessions/{session_id}`
- `POST /api/consult`（multipart：`message`、可选 `session_id`、可选 `image`）
- 兼容保留：`GET /api/history` 与 `GET /api/history/{consultation_id}`

SQLite 默认位于 `data/runtime/app.db`，本地状态目录不会作为项目源码提交。旧版咨询记录会在初始化时迁移成独立会话。

## 当前阶段与后续

项目已完成核心演示原型，当前处于**本地集成测试与手工验收准备阶段**；自动化测试通过不代表真实图片识读或建议质量已评测。实现边界、已知限制、复现步骤、验收建议和可选后续路线见 [`docs/PROJECT-HANDOFF.md`](docs/PROJECT-HANDOFF.md)。后续可以换模型、框架或整体工具链，无需把当前技术栈当作必须延续的约束。

该项目位于服装消费端的信息理解与选购/洗护决策环节，向上游承接服装商品、纤维成分与护理标签信息，向下游输出消费者可理解的比较建议。它不连接真实电商、不代替纺织检测，也不把合成目录包装成真实商品。课程文档应以实际测试记录说明图片识读边界、RAG 命中效果、模型不确定性及外部服务依赖。
