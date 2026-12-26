# 织见 · 成衣外观质检取证与处置单智能体

武汉纺织大学研究生《计算机前沿》课程结课作业。项目定位在纺织服装产业链的**成衣缝制完成、进入包装前的最终外观检查与处置**工序：把质检员拍摄的成衣正面、背面照片转成可核对的可见事实、有规则依据的处置建议，经质检员人工确认后生成带编号的只读处置单。

> **当前状态（2026-12-26）**：本地可运行的课程原型。业务已由早期“消费端图文咨询”整体迁移为本工序的成衣外观质检（见 [设计契约](docs/INSPECTION-DESIGN.md)）。界面、规则、存储与测试均围绕离线/在线质检工作台重建；2026-12-26 在单件绑定基础上新增**教学样图哈希校验闸**：上传内容与项目自带样图 SHA-256 一致的“错件/错视角”在教学样图清单里直接 409 拒绝，不调用模型、不写盘、不落库（非教学样图的普通上传仍走质检员声明件号 + 同件门控）。早期消费顾问的验收文档保留在 `docs/` 中仅作历史记录，不代表当前实现。

> **范围沿革与命名**：仓库名 `garment-quote-agent` 与 Python 包 `garment_quote_agent` 沿用了最早“成衣工艺单审查与成本报价”的计划命名，保留只为兼容，**当前没有任何报价、成本计算或消费导购功能**。实际实现依次经历了“织见·消费顾问”→“织见·成衣外观质检”，以本说明和当前代码为准。

## 1. 要解决的问题

成衣缝好后、包装前，质检员要判断这件衣服是返工、降级还是放行。现实中的痛点：

- **肉眼检查口径因人而异**：同一处浅淡印迹，有人放过、有人返工；轻微次显区污渍能不能降级，需要统一口径并留痕。
- **照片证据不完整或不可靠**：只拍了正面就下结论、正面和背面不是同一件、照片模糊裁切仍被当成有效证据。
- **AI 直接下结论不可信也不可追责**：多模态模型能描述“看到什么”，但不能保证按企业规则办事，更不能替代质检员签字放行。
- **纸质记录难追溯**：缺陷位置、规则条款、人工是否改判、为什么改判，事后难以还原。

本程序把工序拆成四段并各自留下证据：**视觉模型只报可见事实 → 本地确定性规则给出建议 → 证据闸门拦住不完整取证 → 质检员人工确认后才生成不可改写的处置单**。

## 2. 流程

```text
质检员打开工作台，录入这件样衣内领标上的件号（如 A）→ 新建案卷（绑定一件实物）
        │
        ▼
选择视角（正面全貌 front / 背面全貌 back），上传本地照片或选用同件样衣的教学样图，可选文字备注
        │
        ▼
POST /api/inspections/{id}/evidence
  ① 校验：视角、备注长度、案卷存在且在 collecting、案卷已绑定样衣、声明件号 == 绑定件号、
         该视角尚无清晰有效照片、文件 MIME 与魔数、≤ 8 MB；
         若内容与项目自带教学样图 SHA-256 一致，且属于其他件号或其他视角 → 409 直接拒收
         （不调用模型、不写盘、不落库；普通非教学样图照片不在此闸范围）
  ② LangGraph 节点 observe_photo：视觉模型输出严格 JSON 观察（quality / summary / defects）
         并经 validate_observation 校验词表；格式无效或调用失败 → 502，不落库不落盘
  ③ 节点 apply_rules：Python 规则引擎 evaluate_advice（不依赖模型打分）重新评估全部已存证据
  ④ 节点 retrieve_rule_cards：形成正式建议（rework / downgrade / release）时检索同源知识卡
         仅作解释参考；待补证/转人工时不检索；Embedding 不可用仅降级该提示，不影响建议
  ⑤ 观察有效才落盘照片、写入 evidence 行并更新案卷状态与建议（SQLite 事务）
        │
        ├── 缺正面或背面清晰照片 / 照片质量 blurry·partial·unclear → collecting 待补证，不出建议
        ├── 出现 other 类别，或污渍程度/区域 unknown，或同件校验失败 → manual_review，工作台不出单
        ├── 正背清晰齐全 → awaiting_confirmation，给出建议返工 / 建议降级 / 建议放行及命中规则
        ▼
质检员核对实物与依据，填写姓名、实际处置、理由 → POST /confirm
   • 待补证 / 转人工状态接口拒绝（409）；已归档拒绝重复确认或追加照片（409）
   • 人工改判必须填写理由；选择降级即使采纳建议也必须填写批准依据/接收用途
   • 通过后写入唯一处置单号与完整快照 reports 表，案卷状态 archived
        ▼
只读处置单（纸面版式，可浏览器打印 A4 / 存 PDF），证据与规则为确认时快照
```

**智能体边界**：这是一个单智能体显式状态图（LangGraph `StateGraph`，3 个节点，线性边），不是多 Agent 协作，也没有自主循环。模型只做“看图说话”，不做决策。

## 3. 上下游衔接

| 环节 | 与外部系统的关系 |
|---|---|
| **上游 · 缝制与整理工段** | 提交待检成衣与可反映整件外观的当次照片。本程序**不连接**相机、产线或 MES，照片由人工在浏览器上传，或从项目自带的教学样衣组选择。 |
| **本工序 · 外观取证与处置** | 受理案卷 → 观察 → 证据闸门 → 规则建议 → 人工确认 → 处置单归档。 |
| **下游 · 返工** | 处置单交缝制/返修工位，按缺陷清洁、修剪、换扣或结构返修；完成后应转复检。本原型不派工、不自动销项。 |
| **下游 · 降级** | 仅质量/业务批准可接收时，随批准依据转降级品流程；原型不改价格、库存或销售渠道。 |
| **下游 · 放行** | 处置单交包装工序，作为本工序可见外观检查的交接依据；不代替其他质量项目检查。 |

处置单底部写明三种去向与“非正式质量凭证”声明；工作台与记录页可随时打开已归档单据。接口与字段见第 7 节，上下游契约的详细规则见 [设计契约](docs/INSPECTION-DESIGN.md)。

## 4. 当前功能

| 模块 | 已实现 | 明确边界 |
|---|---|---|
| 质检工作台 `/` | 首页录入内领标件号建卷；单页完成选视角、上传/拖拽或选教学样图、填写备注、提交观察 | 单张 ≤ 8 MB，JPEG/PNG/WEBP/GIF 魔数校验；MIME/魔数不是恶意文件扫描 |
| 案卷工作状态 | 待补证 `collecting`、待现场复核 `manual_review`、待人工确认 `awaiting_confirmation`、已归档 `archived` | 单件样衣绑定：一个案卷只认一件；历史未绑定案卷一律被同件门控拦住，不出建议、不可确认 |
| 同件取证 | 建卷时绑定件号（单字母，排除易混 I/O）；每次提交需声明件号且必须等于绑定件号；错件/缺失/未绑定在调用模型、写盘之前拒绝。提交图片若与项目自带教学样图 SHA-256 一致，错件或错视角也在调用模型前 409 拒收（即使改了文件名）；非内置样图的普通照片不受此哈希闸约束，按声明件号受理 | 件号是教学样衣内领标上的单件身份，不是款号 `SH-101` 或批次；哈希闸只覆盖项目自带合成样图，不是通用“同款识别”；系统不能仅凭任意照片证明是哪一件，仍需质检员核对实物 |
| 证据闸门 | 正面、背面各至少一张清晰照片后才给建议；模糊/局部/无法辨认的尝试会留痕但不计入有效覆盖，可重拍；已有清晰照片的视角不重复采集；每个视角最多保留一次质量不合格的尝试 | `clear` 后的正式建议阶段不能再追加照片；本原型不提供重新判定或撤销归类按钮 |
| 视觉观察 | 在线多模态模型输出 JSON：质量、摘要、缺陷类型/区域/程度/位置描述；服务端校验枚举、数量（≤12）、描述非空，非 clear 时清空缺陷 | 仅限基础款长袖机织衬衫的教学词表；对真实照片、复杂工艺、特殊图案不作效果承诺；模型可能看错，须人工核对 |
| 规则引擎 | `ZJ-QC-01 v1.0`（项目自编教学规则，非 GB/ISO/FZ 标准）：同件门控 → 证据/质量门控 → 人工复核门控 → 返工 → 降级 → 放行，命中规则编号与解释随建议保存 | 阈值与分区口径是教学设定，不是真实企业标准或等级量值 |
| 规则解释 RAG | 规则 JSON 同源生成的 14 张教学规则卡，Ollama Embedding 入 SQLite，精确余弦 Top 3，仅用于解释建议；待补证/转人工不检索 | 相似度不参与处置；Embedding 不可用时仅标注“规则知识检索暂不可用”，规则建议不受影响 |
| 人工确认 | 核对姓名、实际处置（返工/降级/放行）、理由；改判与降级需额外依据；确认后生成唯一单号并冻结快照 | 本地单用户，无登录/权限；确认人姓名是自填，不是认证电子签名；数据库文件本身不是防篡改审计系统 |
| 处置单 `/case/:id`（归档态） | 纸面式“成衣外观处置单”：单号、订单/款号/批次/规则版本、绑定件号、实际处置与去向、建议与实际对比、确认人/时间/理由、证据缩略图与观察（含声明件号）、命中规则、知识卡记录；支持浏览器打印 A4。归档后也可用报告单号访问同一页面 `/case/{report_no}` | 打印/存 PDF 由浏览器完成，不做服务器端签章；归档后只读，不能追加照片或重复确认 |
| 检验案卷 `/cases` | 列表、按状态筛选、按案卷号/件号/确认人/单号搜索；展示有效照片数、留痕张数、建议或人工结论 | 全局计数为各状态总数；没有批量作废、撤销或自动复验 |
| 规则与边界 `/rules` | 展示规则集、词表、缺陷类别含义、处置规则与边界声明 | 页面只读 |
| 健康探测 `/api/health` | 分别探测视觉/聊天模型与 Embedding，区分 `reachable` / `unreachable` / `unconfigured`；15 秒超时、60 秒进程内缓存、并发共享；未配置密钥不发请求 | 在线只说明探测时有响应，不保证每次识读正确；服务不可用时提交返回明确错误，照片不落库 |
| 本地留痕 | SQLite：`inspections`（案卷）、`evidence`（每次尝试的观察、备注、原文件名、MIME、大小、SHA-256、观察模型）、`reports`（不可改写快照）、`knowledge`（规则卡向量） | 照片字节存入 `data/runtime/evidence/`，仅通过受控接口读取；旧的 `app.db` 不读取、不改写、不导入 |

### 技术栈

Python 3.12、FastAPI、Uvicorn、LangGraph、SQLite（标准库）、Vue 3、TypeScript、Vue Router、Vite、Tailwind CSS、lucide-vue-next 图标。视觉/聊天走 OpenAI 兼容接口，默认配置指向火山方舟上的多模态模型 `deepseek-v4.1-flash-1214`；Embedding 为可配置的 Ollama 模型 `qwen3-embedding:0.6b`（实测 1024 维）。所有模型名、地址、密钥由环境变量或 `.env` 提供，不提交 `.env`。

## 5. 本地安装与运行

要求：Python 3.12+、[uv](https://docs.astral.sh/uv/)、Node.js 20+ / npm、可访问的模型服务（规则建议与取证流程本身不依赖 Embedding，但真实照片观察需要可用的多模态模型）。以下命令在 WSL/Linux 中执行：

```bash
cp .env.example .env
# 编辑 .env，填入你自己的 ARK_API_KEY 等；不要把真实密钥提交到 Git
```

`.env.example` 关键配置：

```dotenv
ARK_API_KEY=replace-with-your-volcengine-api-key
ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/plan/v3
ARK_MODEL=deepseek-v4.1-flash-1214
EMBEDDING_BASE_URL=http://127.0.0.1:11434
EMBEDDING_MODEL=qwen3-embedding:0.6b
INSPECTION_DATABASE_PATH=data/runtime/inspection.db
INSPECTION_EVIDENCE_DIR=data/runtime/evidence
```

- `EMBEDDING_BASE_URL` 必须是**从运行 FastAPI 的环境可达**的 Ollama 地址；若 Ollama 跑在 Windows 而后端在 WSL，需要实际可达的地址。没有 Ollama 时规则建议仍正常，只是规则卡提示降级为“暂不可用”。
- `INSPECTION_DATABASE_PATH`、`INSPECTION_EVIDENCE_DIR` 支持隔离验收；旧的消费者咨询库 `data/runtime/app.db` 不会被读取或迁移，如需留档请自行备份。
- 首次请求会真实调用外部模型并可能产生费用；模型输出只作辅助观察，不保证正确。

### 启动

```bash
uv sync          # 首次或依赖变动后
npm ci           # 首次或 package-lock 变动后
npm run build    # 生成前端构建产物 src/garment_quote_agent/static/dist/
uv run uvicorn garment_quote_agent.main:app --app-dir src --host 127.0.0.1 --port 8765
```

访问 `http://127.0.0.1:8765`。上例绑定本机回环地址。若只在本机使用不要暴露到公网；本原型没有 TLS、登录认证、限流、CSRF 防护或多租户隔离。停止前台服务按 Ctrl-C。

### 开发模式

先在一个终端启动 FastAPI（端口 8765），再在另一个终端执行 `npm run dev`。Vite 的 `/api` 代理（`vite.config.ts`）指向 `http://127.0.0.1:8765`，页面使用相对地址 `/api`，无需配置跨域。修改后端需重启 uvicorn；修改前端 `npm run dev` 热更新，或重新 `npm run build`。

## 6. 页面操作流程（演示主线）

1. **打开工作台** `http://127.0.0.1:8765/`。页头显示“视觉服务已连接/暂不可用/未配置”。首页阅读四步流程与规则集说明，在“这件样衣的件号”输入框填写内领标 `SH-101-件号` 的末位字母（只接受单个 A–Z 字母，不含 I、O，自动转大写），点击 **按这件样衣新建检验案卷**。件号填错或格式不对会就地提示，不会创建案卷。
2. **选择视角与照片**。进入案卷后默认“正面全貌”，可切换“背面全貌”。右侧或下方拍照取证面板可：
   - 点击 **选择本地照片** 或拖拽一张 JPEG/PNG/WEBP/GIF（≤8 MB）；
   - 或从“教学样图”中点选——样图按本案卷绑定的件号与当前视角过滤，只提供同一件样衣的对应视角；选错件号的样图不会出现，手工上传错件照片则会被服务端以 409 拒绝且不落盘、不调用模型。
   - 可选填写不超过 400 字的文字备注（仅作背景，不替代图像证据）。预览满意后点击提交；请求失败时草稿保留，可重试或换图。
3. **阅读观察与建议**。提交后视觉模型逐条列出可见异常（类别、区域、程度、文字描述）或给出质量不足原因。此时：
   - 只交了正面或背面之一，工作台状态为“待补证”，提示缺少哪个视角并自动切到该视角；即使首张已见异常也不提前给处置建议。
   - 模糊/局部/过曝等质量不足的尝试保留在“本案卷证据”中但标为无效，不计入覆盖；可重拍该视角（同一视角最多保留一次质量不合格的尝试，再次提交前先重拍新照片）。
   - 正背面清晰齐全后，规则建议出现：建议返工 / 建议降级 / 建议放行，并列出命中的规则编号与条件说明；知识卡检索结果作为可展开的解释参考，标注“仅辅助解释，不参与决定建议”。
   - 若观察到 `other` 类别或污渍程度/区域 `unknown`，状态为“待现场复核”，工作台不给正式处置建议，也没有确认入口。
4. **质检员确认出单**。在“质检员确认”区域核对证据与规则后，选择实际处置（默认与建议一致，可人工改判）、填写姓名与理由，点击确认。改判必须写理由；降级无论是否采纳建议都必须写批准依据/接收用途。成功后案卷归档，页面切换为纸面式 **成衣外观处置单**，含唯一单号（`ZJQC-日期-标识`）、实际处置与下游去向、建议与实际对比、确认人/时间/理由、带缩略图的证据快照、命中规则与免责声明。点击 **打印此处置单** 使用浏览器打印（A4 纵向优先）或另存为 PDF。
5. **案卷列表** `/cases`：按状态筛选（全部 / 待补证 / 待人工确认 / 待现场复核 / 已归档），按案卷号、件号、确认人、处置单号搜索；点击任一条打开工作台或只读处置单（归档后以单号访问同样只读）。
6. **规则与边界** `/rules`：查看教学规则集、观察词表、处置规则表与免责声明。

### 演示样衣组（项目自制合成图）

`data/samples/` 下是脚本 `tools/generate_sample_photos.py` 生成的 14 张示意图，内领标 `SH-101-<件号>` 用于核对同件身份。样图只是教学示意，**不是真实成衣照片或检测样本**，模型的真实观察可能不同，须以界面实际显示与人工核对为准：

| 件号 | 正面 | 背面 | 预期教学分支 |
|---|---|---|---|
| A | 清晰无异常 | 清晰无异常 | 建议放行 |
| B | 前胸明显深色污渍 | 清晰 | 正背齐全后建议返工 |
| T | 清晰 | 后片下摆附近一处浅淡小印迹 | 规则可能建议降级（以实际观察为准） |
| C | 袖口可见浮线 | 清晰 | 建议返工（整理浮线） |
| R | 清晰 | 背面撕裂 | 建议返工（结构性异常） |
| D | 门襟缺扣 | 清晰 | 建议返工 |
| X | 失焦模糊 | 清晰 | 正面提示重拍，不计有效覆盖 |

另可演示：先交 A 的正面就尝试确认会被拒绝；B 的案卷声明提交 A 的背面会被拒绝；混合 C 的正面与 R 的背面会在提交阶段被件号绑定拦截；上传任意其他图片可能触发质量不足、other 或unknown 转人工分支。

### 无浏览器接口示例

以下命令在仓库根目录执行（会真实调用模型并产生费用）：

```bash
# 1) 新建案卷（返回 id）
curl -s -X POST http://127.0.0.1:8765/api/inspections \
  -H 'Content-Type: application/json' -d '{"garment_id":"A"}'

# 2) 提交正面（替换 <case_id>）与背面；同一件样衣必须声明相同 garment_id
curl -s -X POST http://127.0.0.1:8765/api/inspections/<case_id>/evidence \
  -F 'view=front' -F 'garment_id=A' -F 'note=' \
  -F 'image=@data/samples/shirt_a_front_clean.png;type=image/png'
curl -s -X POST http://127.0.0.1:8765/api/inspections/<case_id>/evidence \
  -F 'view=back' -F 'garment_id=A' \
  -F 'image=@data/samples/shirt_a_back_clean.png;type=image/png'

# 3) 质检员确认（decision 为 rework / downgrade / release）
curl -s -X POST http://127.0.0.1:8765/api/inspections/<case_id>/confirm \
  -H 'Content-Type: application/json' \
  -d '{"decision":"release","confirmer":"演示质检员","reason":"核对实物与照片一致，未见列明缺陷。"}'

# 4) 读取只读处置单、健康检查
curl -s http://127.0.0.1:8765/api/reports/<report_no>
curl -s http://127.0.0.1:8765/api/health
```

## 7. 目录与 API

```text
src/
  App.vue / router.ts / main.ts / style.css     外壳、路由（/ 工作台、/case/:id、/cases、/rules）、样式与打印版式
  WorkbenchPage.vue                              建卷、取证、观察与建议、人工确认、纸面处置单
  CasesPage.vue / RulesPage.vue                  检验案卷列表 / 规则与边界
  EvidenceCard.vue / Lightbox.vue                证据卡与原图放大
  api.ts / models.ts / garment.ts / ui.ts   HTTP 客户端、类型、同件入参解析与样图过滤、展示辅助
  garment_quote_agent/                           后端 Python 包（历史命名）
    main.py       FastAPI 路由、参数与图片校验、静态托管
    inspection.py LangGraph：observe_photo → apply_rules → retrieve_rule_cards
    services.py   多模态观察提示词与 JSON 解析、Embedding 请求、健康探测
    rules.py      观察词表校验、处置规则引擎、确认理由校验、展示标签
    rag.py / knowledge.py  同源规则卡生成与 SQLite 精确余弦检索
    storage.py    SQLite：建卷、原子记录取证与重算建议、确认归档快照、查询、旧库迁移
    config.py     环境与 .env 配置
    static/dist/  前端构建产物（忽略，不入库）
data/
  qc_rules.json   版本化规则集、演示订单、措辞与 14 张同源知识卡（业务唯一规则来源）
  samples/        14 张自制教学样衣 PNG 与 samples.json 元数据
  runtime/        inspection.db 与 evidence/ 照片（运行时生成，忽略入库）；旧 app.db 保持不动
tests/
  test_app.py       端到端 API：建卷校验、放行/改判/降级、模糊重拍、other 转人工、上传守卫、502 不落库等
  test_identity.py  同件身份门控：建卷、错件拒绝、样图分组、规则与存储防御、旧库迁移与历史快照保护
  test_sample_identity.py  教学样图清单哈希/大小一致性；内置样图错件与错视角在调用模型前拒绝、改名仍拒；普通照片不受样图闸拦截
  test_storage.py   持久化、快照冻结、人工理由与状态守卫、降级批准
  test_health.py    健康探测成功/缓存、未配置不发请求、故障独立、词表覆盖
  frontend/         同件入参解析与样图过滤的纯函数测试
tools/generate_sample_photos.py   生成教学样图
docs/                             设计契约、验收与维护交接（早期消费顾问验收保留为历史）
```

### 主要 API

- `GET /api/health`：视觉/聊天与 Embedding 的独立状态（`chat_status` / `embedding_status` 及错误、模型名），旧布尔字段保留兼容。
- `GET /api/order`：演示订单、成衣类别、规则集、词表与处置规则。
- `GET /api/samples`、`GET /api/samples/{sample_id}/image`：教学样图元数据（含 `garment_id`、`garment_code`）与原图。
- `GET /api/inspections?q=&status=&limit=`：案卷列表、全局状态计数。
- `POST /api/inspections` `{garment_id}`：新建绑定此件样衣的案卷（201），件号非法 422。
- `GET /api/inspections/{case_id}`：案卷详情与展示标签（含证据、建议、确认记录、处置单号）。
- `POST /api/inspections/{case_id}/evidence` multipart：`view`、`garment_id`、可选 `note`、`image`。返回 `{case, attempt}`；参数错误 400/422，错件或状态冲突 409，文件过大 413，模型失败 502；被拒请求不产生证据与照片文件。
- `GET /api/inspections/{case_id}/evidence/{evidence_id}/image`：受控读取证据照片。
- `POST /api/inspections/{case_id}/confirm` `{decision, confirmer, reason}`：人工确认并归档；不满足出单条件 409，理由/姓名问题 422。
- `GET /api/reports/{report_no}`：只读处置单快照（API）。浏览器没有独立的 `/reports/...` 页面，归档处置单页面是 `/case/{report_no}`，页面内通过该 API 读取。

## 8. 测试与验收

```bash
uv run pytest -q             # 后端 33 项，mock 模型与隔离数据库
npm run test:frontend        # 前端纯函数测试 5 项（同件入参、样图过滤）
npm run build                # vue-tsc -b && vite build
```

自动化测试用 mock 或隔离数据库，**不需要真实密钥，也不证明真实视觉识读准确**。真实服务的小样本试跑与浏览器端到端验证结果见对应验收记录（若有）；未跑的项不写成通过。

已知限制与不做的范围：

- 只覆盖“基础款长袖机织衬衫的可见外观”，不做成分、克重、尺寸、缩水率、色牢度、起球、pH、甲醛、异味、验针、真伪或实验室检测，不承诺非可见质量。
- 视觉模型可能漏检、误检或把褶皱反光当缺陷；其输出只是经词表校验的观察，不是事实保证。
- 规则集是课程教学口径，非国家标准、行业标准或企业标准，不声称达标或认证。
- 原型只有本地 SQLite 与单进程 uvicorn，无生产级并发、备份、多实例协调、认证授权与审计；不可直接用于真实产线。
- 早期文档 [真实验收（消费顾问，历史）](docs/ACCEPTANCE-2026-12-24.md)、[修复验证（历史）](docs/FIX-VERIFICATION-2026-12-24.md)、[对话界面验收（历史）](docs/UI-VERIFICATION-2026-12-24.md) 描述的是迁移前的消费咨询功能，不代表当前程序。

文档入口：[设计契约](docs/INSPECTION-DESIGN.md) · [项目交接与维护](docs/PROJECT-HANDOFF.md) · [真实模型冒烟](docs/ACCEPTANCE-2026-12-26.md) · [界面验收](docs/UI-VERIFICATION-2026-12-26.md) · [同件身份修复记录](docs/FIX-VERIFICATION-2026-12-26.md)。
