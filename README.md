# 织见 · 服装商品图文核验与消费顾问智能体

武汉纺织大学研究生《计算机前沿》课程作业。项目位于纺织服装产业链的**服装消费服务环节**：把来自商品详情、成分标签和洗护说明的非结构化信息，转成消费者能理解、能核对的选购与护理参考。交付物是可本地运行的 Web 程序和工程文档，不是生产系统、纺织检测报告或购买承诺。

> **当前状态（2026-12-24）**：本地可运行原型，已完成核心业务流程、自动化测试与一轮真实服务验收。咨询页已改为逐轮对话工作台：输入框固定在工作区底部，每轮的知识卡可折叠，模型引用显示为上标编号；历史档案页保持原有样式。界面改动见 [对话界面验收记录](docs/UI-VERIFICATION-2026-12-24.md)。菜单、会话、知识点和合成商品见下文；旧验收中的失败与误导性输出没有被隐去，其后针对误触发与无预算文案做了定向修复，见 [修复验证记录](docs/FIX-VERIFICATION-2026-12-24.md)。旧观察保留在 [真实服务验收报告](docs/ACCEPTANCE-2026-12-24.md)。
>
> **范围沿革**：仓库名 `garment-quote-agent` 与 Python 包 `garment_quote_agent` 沿用了最初“成衣工艺单审查与成本报价”的计划命名。远端后续提交把业务实现为消费端的“织见”顾问，当前代码、页面与文档均以实际实现的消费服务为准；没有任何成本报价计算模块。

## 1. 要解决的问题与流程

消费者常同时面对“外观、详情页、成分标签、护理标签”，但术语不清、标签模糊或资料互相矛盾。例如，知道衣物含棉不等于知道该件能否水洗，更不等于能凭照片证明成分真伪。

```text
用户文字、可选单张图片、同一会话的历史文字
                     │
                     ▼
        ① knowledge RAG：本地知识卡检索
           查询向量 → SQLite 全部向量 → 余弦相似度 Top 3
                     │
                     ▼
        ② 多模态顾问：调用在线聊天模型
           提取可见事实、解释资料、提出澄清问题；不可用则报错
                     │
         按模型回复前缀分流
          ┌──────────┴───────────┐
     [NEED_INFO]               [ADVICE]／未标前缀
      去掉标记后直接结束          ③ Python 规则筛选合成演示商品
          │                         关键词命中 + 可选预算；可能为空
          └──────────────┬───────────┘
                         ▼
           回答 + 命中的知识卡 + 演示商品（若无则空）
             → 保存本轮文字、回答、知识、文件名到本机 SQLite
```

- **上游承接**：用户输入的商品描述、商品详情、清晰的成分或护理标签，以及已保存的对话历史。图片是当次调用的一部分，不从商家或真实电商抓取数据。
- **本工序**：信息提取、术语解释、证据提示、补问/核对、合成商品规则筛选、会话沉淀。
- **下游交给谁**：面向消费者的解释与核对清单；用于继续追问的会话档案。消费者需要据此自行核对实物标签，购买和洗护决定不自动执行。
- **解决的问题**：把模糊、不完整的消费信息转成“已知／未知／应补拍或核对什么”；对“纯棉是否一定透气、能否按纯棉方式水洗”等容易过度推断的问题给出有边界的中文说明。
- **不做什么**：不做面料检测、真假鉴定、质量认证、医疗建议、真实在售商品比价或电商下单；不连接 ERP、采购、生产或真实供应商，不替代法定义务标签。演示商品的排列不是实测性价比排名。

## 2. 当前功能与实现

| 模块 | 已实现 | 可见边界 |
|---|---|---|
| 咨询页 `/` | 逐轮对话流、文字与可选单张图片、同一会话多轮追问；输入框固定在咨询区底部，新回复在输入框上方滚动到可读位置；每轮知识卡默认折叠，正文引用显示为上标编号；展示可能的演示商品 | 单张图片上限 8 MiB，接受 JPEG/PNG/WEBP/GIF 的 MIME 与大小检查；不是图片内容安全扫描。引用编号只是模型标注的排版，不证明原句有据，编号对应的卡片可展开核对 |
| 咨询档案 `/history` | 会话列表、详情、搜索、重命名、删除和继续；咨询页按会话保存 | SQLite 本地单用户，无登录、多租户、权限或生产级备份 |
| 智能体 | LangGraph 显式状态与条件边；检索 → 模型 → 澄清结束或规则比较 | 单图、单智能体。追问是否发生依赖模型输出的 `[NEED_INFO]`，不是独立分类器 |
| 轻量 RAG | `data/knowledge.json` 的 12 张知识卡；Ollama `/api/embed` 生成向量，SQLite 保存并精确余弦排序，取 Top 3 | 知识卡是项目自编摘要，不是权威数据库；Embedding 失败时退化为无知识继续聊天，不伪造引用 |
| 商品比较 | `data/products.json` 的 4 个**合成**商品；Python 有限词法门控后，用固定关键词和预算正则筛选 | 仅显式服饰购物/比较或服饰语境下的数字预算等情形；普通材质/洗护问答不推荐，未给预算显示“未提供预算上限”；不是通用意图分类或真实导购 |
| 会话与隐私 | 最近 8 条聊天消息作为历史；每轮保存用户原文、模型答复、命中知识、筛选展示的合成商品、文件名和时间戳 | 图片字节不写 SQLite；文字和回答会保存，也是外部模型的上下文。不是匿名离线应用。新增 `products_json` 列自动迁移；旧档案的商品列表为空，不重写旧答复 |
| 服务状态 | `/api/health` 探测聊天与 Embedding，区分 `reachable` / `unreachable` / `unconfigured`，前端显示状态与错误 | 真实探测有最多 15 秒单服务超时、进程内缓存 60 秒及并发共享；在线只说明探测时有响应，不保证所有问答正确 |

### 技术栈

Python 3.12、FastAPI、Uvicorn、LangGraph、SQLite、Vue 3、TypeScript、Vue Router、Vite、Tailwind CSS。聊天走 OpenAI 兼容接口，默认配置为火山方舟上的 `deepseek-v4.1-flash-1214`；Embedding 走本机可配置的 Ollama，模型 `qwen3-embedding:0.6b`，实测为 1024 维。模型名、地址和密钥都能由环境或 `.env` 配置；不要提交 `.env`。

### 历史命名与已清退的页面

最初计划采用 Jinja2 服务端模板，后续实际页面已由 Vue SPA 实现并由 FastAPI 托管构建产物。旧的 `templates/index.html`、`static/app.js`、`static/style.css` 以及不再使用的 Jinja2 依赖已清退；当前入口为 `src/main.ts`、`src/App.vue` 和 `src/router.ts`。`src/garment_quote_agent/static/dist/` 是 `npm run build` 的忽略产物，不包括在本仓库提交中，拉取后必须先构建。

## 3. 本地操作

### 环境与配置

要求 Python 3.12+、[uv](https://docs.astral.sh/uv/)、Node.js/npm 和可访问的模型服务。以下在 WSL/Linux 中执行（Windows 本机路径也可，但命令需适配）：

```bash
cp .env.example .env
# 编辑 .env，填入你自己的 ARK_API_KEY；不要把真实密钥写进 Git
```

`.env.example` 的关键配置：

```dotenv
ARK_API_KEY=replace-with-your-volcengine-api-key
ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/plan/v3
ARK_MODEL=deepseek-v4.1-flash-1214
EMBEDDING_BASE_URL=http://127.0.0.1:11434
EMBEDDING_MODEL=qwen3-embedding:0.6b
DATABASE_PATH=data/runtime/app.db
```

`EMBEDDING_BASE_URL` 必须是**从运行 FastAPI 的环境可达**的 Ollama 地址。若 Ollama 在 Windows，WSL 里的 `127.0.0.1` 不一定指向它，需使用实际可达的本机桥接地址或在 WSL 内另起服务；不要把个人私网地址当成通用默认。没有 Ollama 时文字聊天理论上仍可尝试，但检索会退化；本项目验收环境两者都可用。聊天和健康探测可能产生第三方费用。

### 启动

```bash
uv sync
npm ci
npm run build
uv run uvicorn garment_quote_agent.main:app --app-dir src --host 127.0.0.1 --port 8765
```

访问 `http://127.0.0.1:8765`。上例绑定回环地址，适合只在本机访问；若要从同一可信网络内的 Tailscale 设备访问，可把 `--host` 改为 `0.0.0.0`（本机服务监听所有接口，通过 WSL/Tailscale 地址访问 `http://<Tailscale IP>:8765`）。该演示无 TLS、认证、限流，不要无保护暴露到公网；仅应在可信设备间使用，并限制防火墙来源。停止前台服务按 Ctrl-C。默认数据库相对路径为 `data/runtime/app.db`；需要隔离时用 `DATABASE_PATH=/绝对路径/演示.db` 覆盖，避免把验收记录混进日常库。

### 开发模式

先在另一个终端启动 FastAPI（端口 8765），再执行 `npm run dev`。Vite 的 `/api` 代理在 `vite.config.ts` 中指向 `http://127.0.0.1:8765`，因此页面仍用相对 `/api` 请求，不必改后端 CORS 或在浏览器保存跨域地址。代理端口与后端启动端口必须一致。

### 页面上的典型操作

1. 打开咨询页，输入文字；需要看成分或洗护时选一张图片，再发送。每轮至多一张，内容应清楚；不要让图片包含不想发给外部模型的隐私。
2. 用户提问与顾问回答按轮次上下排列；新回答出现在固定输入框上方。只有对话区滚动，页面标题和输入框不随长回答移走。长回答从开头可读，往下滚动可读全文和本轮依据。请求失败时草稿留在输入框，可检查后重试。
3. 看回答是否区分“图中明确写了”“看不清/缺失”“通用知识提醒”。正文的 `[citation:…]` 在页面上显示为上标编号，不显示原始标记；重复引用沿用同一编号，本轮卡片下方可核对编号对应的原文。点击回答下的“知识依据”展开或收起知识卡，默认收起。没有命中时显示“备查/未命中”的边界提示；模型标注了本轮未检索到的卡片时保留编号但标记来源缺失，不伪造卡片。若要求补拍，可在原会话上传下一张图或补充文字。追问中的图片不自动重发，历史只保存前文文字。
4. 打开咨询档案查看同一会话的多轮内容，搜索或重命名以归档。历史档案页维持原样式；合成演示商品只用于展示确定性规则，不是采购依据。切换页面或刷新会话时，每轮展示的合成商品按当时保存的结果恢复。

无需浏览器的真实接口示例（在仓库根目录执行，会实际调用外部模型）：

```bash
curl -s -X POST http://127.0.0.1:8765/api/consult \
  -F 'message=请读出图中的成分比例，并说明哪些是图片明确写出的。' \
  -F 'image=@data/test-fixtures/01-readable-composition.png;type=image/png'
```

响应中的 `session_id` 可用于后续请求的 `-F 'session_id=…'`。继续会话只传文字、不传 `image`，即可利用已保存的前文。也可用 `GET /api/health` 查看服务状态；首先请求会实际探测，随后 60 秒内的结果可能标为 `cached: true`。

## 4. 测试、素材与验收

```bash
uv run pytest -q
npm run test:frontend
npm run build
```

后端自动化测试 37 项（此前 34 项加 3 项每轮商品卡保存与旧库迁移回归）；前端引用解析 7 项。使用 mock 的模型/向量/HTTP 或隔离数据库，不需要真实密钥，也不证明真实识读准确。构建执行 `vue-tsc -b && vite build`。浏览器验收脚本、证据和局限见 [对话界面验收记录](docs/UI-VERIFICATION-2026-12-24.md)。验收还真实调用了聊天与 Embedding，使用了项目自制的三张 PNG；它们**不是商品实拍或标准图形符号图**。素材与建议问题见 [`data/test-fixtures/README.md`](data/test-fixtures/README.md)。

真实服务记录的摘要、时延、引用、全部原始回答、已暴露的问题和未测范围见 [验收报告](docs/ACCEPTANCE-2026-12-24.md)。六轮答复是同一工作树上的真实 HTTP 验收，最终健康/只读接口在修复并重启后再次实测；报告明确分开这些证据。尤其，**演示商品会在部分普通成分问答中误触发**，且程序未自动校验答复中的引用。

本次修复针对旧验收暴露的误触发与三态预算显示；自动回归与构建重跑，旧真实模型记录不重写，范围与未测项见 [修复验证记录](docs/FIX-VERIFICATION-2026-12-24.md)。

## 5. 目录与 API

```text
src/
  App.vue / ChatPage.vue / HistoryPage.vue   页面、档案与交互
  ConversationTurn.vue / citations.ts        逐轮回答、折叠依据与引用上标
  models.ts / health.ts / router.ts / main.ts 类型、状态映射与入口
  garment_quote_agent/
    main.py       FastAPI 路由、图片校验、LangGraph 编排
    services.py   聊天、Embedding 与真实健康探测
    rag.py / knowledge.py  知识灌入、SQLite 向量与余弦检索
    catalog.py    合成商品确定性筛选
    storage.py    SQLite 初始化、历史迁移、会话与档案
data/
  knowledge.json / products.json   自编知识与合成商品种子
  test-fixtures/  三张自制测试卡与人工检查说明
tests/          API、工作流、健康、向量与存储测试（frontend/ 为引用解析测试）
docs/           真实验收、界面验收与维护交接
```

- `GET /api/health`：隔离报告两类服务状态；`chat`/`embedding` 布尔值保留兼容。
- `POST /api/consult`：multipart，`message`（2–6000 字）、可选 `session_id`、可选单张 `image`。
- `GET|POST /api/sessions`、`GET|PATCH|DELETE /api/sessions/{session_id}`：会话。
- `GET /api/history`、`GET /api/history/{consultation_id}`：兼容的咨询记录读取接口。
- 来源与版本：历史 README 和交接文档保留在 Git 历史中；当前交付以本说明、[真实验收](docs/ACCEPTANCE-2026-12-24.md)、[对话界面验收](docs/UI-VERIFICATION-2026-12-24.md)、[维护交接](docs/PROJECT-HANDOFF.md) 和对应提交为准。
