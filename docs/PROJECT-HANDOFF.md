# 织见 · 项目交接与维护（成衣外观质检版）

> 更新：2026-12-26。本文是**当前实现**的交接入口。早期“消费端图文咨询”的验收与交接记录保留在 git 历史与旧文档中，仅作历史，不代表当前程序。业务定位：基础款长袖机织衬衫在缝制完成、进入包装前的**可见外观质检取证、规则建议、人工确认与处置单**；自编教学规则 `ZJ-QC-01 v1.0`，不是国家标准、行业认证或生产系统。

## 1. 当前状态与材料

- 仓库：WSL `/home/solar/code/project/garment-quote-agent`（Windows 下 `\\wsl.localhost\Ubuntu\home\solar\code\project\garment-quote-agent`）；`main` 跟踪公开仓库 [FeliixFeng/garment-quote-agent](https://github.com/FeliixFeng/garment-quote-agent)。
- 提交历史：`1e4eb03` 迁移前设计契约 → `9bb9c2a` 迁移为成衣外观质检工作台 → `671f14a` 单件绑定 → `f070ae7` 清理旧咨询残留 → `93c1b3b` 教学样图哈希闸与测试 → `4fc7cee` 文档对齐与验收记录；上述提交均已推送到 `origin/main`，本句随后的一次文档提交只更新交付状态。以实际 `git status` / `git log` 与 `git rev-parse HEAD origin/main` 为准。
- 可运行交付：FastAPI + LangGraph 后端、Vue 3/Vite 前端、SQLite 持久化；当前本地 uvicorn 在 `0.0.0.0:8765` 提供服务，隔离验收用 `127.0.0.1:8767`，两者独立。
- 文档地图：[README](../README.md)（问题、流程、操作、上下游、API）· [设计契约](INSPECTION-DESIGN.md)（v1.0 原文 + 2026-12-26 实施对照）· [真实模型冒烟](ACCEPTANCE-2026-12-26.md) · [界面验收](UI-VERIFICATION-2026-12-26.md) · [同件身份修复记录](FIX-VERIFICATION-2026-12-26.md)。2026-12-24 三份消费顾问验收/修复/界面文档为历史。

## 2. 架构与代码地图

```text
浏览器 Vue 3 (/ 工作台、/case/:id、/cases、/rules)
        │  /api 同源请求（开发模式 Vite 代理到 8765）
        ▼
FastAPI (src/garment_quote_agent/main.py)
        │  建卷 → 提交照片 → 观察 → 规则建议 → 人工确认 → 只读处置单
        ▼
LangGraph StateGraph 线性三节点（inspection.py）：
observe_photo → apply_rules → retrieve_rule_cards
        │            │                 └─ 仅形成正式建议时取同源规则卡，仅解释，不参与处置
        │            └─ Python 确定性规则，不采用模型打分或嵌入相似度
        └─ 多模态模型仅输出受词表校验的可见观察 JSON
```

- `inspection.py`：显式单智能体状态图（3 节点线性边），**不是多 Agent，也没有自主循环**。模型只“看图描述”，不做返工/降级/放行决定。
- `services.py`：多模态观察提示、JSON 解析、Embedding 调用、健康探测；`rules.py`：观察校验、处置规则引擎、确认理由校验；`rag.py` / `knowledge.py`：规则卡同源生成与 SQLite 精确余弦 Top 3；`config.py`：环境变量/`.env`。
- `storage.py`：SQLite 建卷、取证尝试留痕、有效证据与建议事务写入、人工确认冻结 `reports` 快照、查询、旧库迁移。图片用 `sha256` 记录内容摘要；evidence 原图落盘仅限成功观察。
- 前端 `src/`：`WorkbenchPage.vue`（建卷、取证、观察与建议、确认、纸面处置单一页完成）、`CasesPage.vue`、`RulesPage.vue`、`EvidenceCard.vue`、`Lightbox.vue`、`garment.ts`（件号归一/样图过滤）、`ui.ts`（展示辅助）、`api.ts` / `models.ts`。**没有** `health.ts`、聊天页、`/reports/:reportNo` 或 `/records` 页面。
- 路由（`src/router.ts`）：`/` 建卷工作台、`/case/:id` 案卷/处置单（`/case/{report_no}` 也加载已归档单）、`/cases` 检验记录、`/rules` 规则与边界，未知路径回 `/`。`GET /api/reports/{report_no}` 是归档单只读 API，不是独立页面。

## 3. 业务状态与两道身份门

- 状态：`collecting`（缺正/背清晰证据）→ `awaiting_confirmation`（正背清晰齐全，有 `rework`/`downgrade`/`release` 之一建议）→ `archived`；`manual_review`（`other`、程度/区域 `unknown`、同件校验失败）不出单、不可确认。
- **有效证据**：`clear` 才计入正/背覆盖；`blurry`/`partial`/`unclear` 留痕为无效尝试可重拍；每视角最多一次质量不合格尝试；已有清晰证据的视角不重复采集；形成正式建议（`clear` 触发）后不能再追加；归档后不可追加或重复确认（409）。SQLite 事务保存成功尝试与图片；模型不可用/格式无效返回 502，不落库不落盘；`other`/`unknown` 是有效观察但转人工。
- **同件绑定（声明身份）**：建卷绑定一个件号（教学样衣内领标 `SH-101-件号` 的末位单字母，排除易混 I、O）；每次证据 multipart 必须带声明 `garment_id` 且等于案卷绑定件号，错件/缺失/未绑定在调用模型、写盘之前拒绝；存储层 `record_attempt` 再次校验所有证据 `garment_id` 等于绑定件号，旧库未绑定案卷经门控转 `manual_review`，不自动补出单；已归档历史快照不改写。前端只列同件同视角教学样图。件号是单件身份，不是款号 `SH-101` 或批次。
- **教学样图哈希闸（2026-12-26 新增，内容身份）**：`data/samples/samples.json` 明示每张自制教学图的 `sha256` 与 `size_bytes`，后端与清单/样图文件校验一致后，提交内容命中内置样图但属于其他件号或其他视角时返回 409，明确提示是哪件样图、绑定的是哪件；**在调用视觉模型前拒收，不写盘、不落库、不调用模型**。仅改文件名不能绕过（按字节哈希判定）；普通非内置照片不在此闸，仍按声明件号受理。此闸只覆盖项目自带合成样图，不是通用同款/同件视觉识别；任意真实照片仍靠质检员核对内领标并在系统声明件号。
- **人工确认**：需 `confirmer`（自填，非认证签名）、`decision`、`reason`；改判（实际处置 ≠ 规则建议）必须填理由；降级即使采纳建议也必须填批准依据/接收用途；不满足确认前置条件或已归档 409，参数问题 422；`reports` 保存唯一单号（`ZJQC-日期-标识`）与完整快照，只读。降级去向随批准依据转降级流程；返工交返修工位并须复检（不自动派工/销项）；放行单交包装作为可见外观交接依据，不替代其他质量项目。原原型仅本地单用户，无登录/RBAC，不连接相机、MES、ERP、库存或仓储。

## 4. 数据、配置与运行

- 业务唯一规则来源 `data/qc_rules.json`：演示订单、观察词表、`ZJ-QC-01 v1.0` 规则、14 张同源教学规则卡（Embedding 入 SQLite `knowledge` 表，仅解释建议）。`data/samples/` 为 `tools/generate_sample_photos.py` 生成的 14 张合成教学 PNG 与清单（含每图 `sha256`/`size_bytes`/`garment_id`/`view`）。旧 `data/knowledge.json`、`data/products.json` 与消费咨询测试夹具已随迁移清理。
- 实时答案默认 `data/runtime/inspection.db`、证据目录 `data/runtime/evidence/`（`INSPECTION_DATABASE_PATH` / `INSPECTION_EVIDENCE_DIR`，见 `.env.example`）；被忽略，不入库。旧消费者库 `data/runtime/app.db` 不读取、不改写、不导入，留作迁移前存档。照片只通过受控接口读取。
- `.env`（真实密钥等）不读不提交、不放入文档。模型名、地址可由环境变量覆盖；当前示例默认火山方舟 OpenAI 兼容 `deepseek-v4.1-flash-1214`，Embedding 为 Ollama `qwen3-embedding:0.6b`（1024 维，实测）。Embedding 不可用只在正式建议的解释区标注“规则知识检索暂不可用”，不影响规则建议。
- 当前常驻服务 PID 53600（2026-12-26 10:04 用新代码与构建产物重启，此前为 PID 44859），以 `.venv/bin/python -m uvicorn garment_quote_agent.main:app --app-dir src --host 0.0.0.0 --port 8765` 启动，环境 `DATABASE_PATH=data/runtime/inspection.db`，日志 `data/runtime/server-2026-12-26.log`。实测 `/`、`/cases`、`/rules` 均 200，首页引用新构建 `index-C7LyJkcB.js`，`/api/health` 的 chat 与 embedding 均 reachable。PID 仅作核验时的记录，后续以 `ps`/端口为准。**改了后端/构建产物后需重启该进程**；不要停止或清空 `data/runtime/app.db`，不要把隔离验收的临时库当成用户库。示例重启（在仓库根目录，保留用户库 env 与日志）：

```bash
# 仅示例：先核对 ps/端口与当前工作，再替换 <old_pid>；不要杀错隔离验收服务
kill <old_pid>
DATABASE_PATH=data/runtime/inspection.db PYTHONUNBUFFERED=1 nohup \
  uv run --frozen uvicorn garment_quote_agent.main:app --app-dir src --host 0.0.0.0 --port 8765 \
  >> data/runtime/server-2026-12-26.log 2>&1 &
```

- WSL 下访问：`http://127.0.0.1:8765`；Windows 浏览器同样可访问（WSL 自动转发），若不通查 WSL IP/代理，不把服务暴露公网。开发：`npm run dev` 热更新前端（`vite.config.ts` 将 `/api` 代理到 `127.0.0.1:8765`）；修改后端需重启 uvicorn。脚本验收曾用 `/tmp/zhijian-ui-check` 的 `playwright-core` 驱动实际浏览器与 8767 隔离服务，依赖临时环境，不在仓库依赖内。

## 5. 测试与验收口径（真实、mock 分开）

- 自动化：`uv run --frozen pytest -q`；本次修复后实测 **33 passed, 2 warnings**（FastAPI `on_event` deprecated 警告，非失败）；覆盖建卷校验、放行/改判/降级、模糊重拍、other 转人工、502 不落库、同件错件拒绝、样图哈希完整性/错件错视角 409 不调模型、改名仍拒、普通照片不被样图闸拦、旧库迁移与历史快照保护、健康探测等。模型/Embedding/数据库在测试中隔离 mock，无需真实密钥，不证明真实识读准确。
- 前端：`npm run test:frontend` = `node --experimental-strip-types --test tests/frontend/*.test.ts`，本次 **5 passed**；只测纯函数（同件入参解析、样图过滤），无独立 Vue 组件测试库。`npm run build`（`vue-tsc -b && vite build`）必须通过并更新忽略的 `src/garment_quote_agent/static/dist/`，生产服务才加载新界面。
- 真实模型冒烟（见 [ACCEPTANCE-2026-12-26](ACCEPTANCE-2026-12-26.md)）：仅自带合成样衣小样本；记录实际观察、建议、时延与失败/未测项。不宣传准确率、真实标准符合性或产线验收。
- 浏览器端到端（见 [UI-VERIFICATION-2026-12-26](UI-VERIFICATION-2026-12-26.md)）：r3 实际 Chromium 对 8767 服务 49/49 checks，console_errors=0、failed_requests=0（另有 1 个预期 409 错件探测）；含真实模型取证、错件拒绝后状态不变、人工确认/改判、只读归档、打印媒体与 390px 响应式。原始记录 `data/runtime/acceptance-2026-12-26/ui-verification-r3.json` 与 `ui-accept-r3.out`，截图 `shots-r2/`，PDF `report-print.pdf`（仅浏览器打印生成，非服务端签章）。修复前错件反例 `identity-defect-probe.json` / `identity-defect-probe.py` 是缺陷证据，**不是修复通过证据**。
- 保留历史：2026-12-24 的消费顾问验收/修复/界面文档与 `data/runtime/acceptance/` 属旧业务，不重写为质检结果。

## 6. 已知限制与后续优先级

1. **真实泛化未测**：仅合成基础款衬衫；真实成衣、其他款式、复杂图案、反光褶皱、拍摄距离等未验，模型可能漏检/误检；只做可见外观，不做成分/尺寸/牢度/起球/甲醛/验针/真伪等。
2. **身份边界**：哈希闸只认识内置样图；普通照片或改像素后的图不受此保护，件号仍是质检员声明，不能由系统证明“实际是同一件”，也无领标 OCR 自动识件。若做真实场景，优先加结构化身份采集（拍领标/条码）与人工复核，并明确数据授权。
3. **规则与知识卡**：自编教学阈值，非国家标准核对或认证；14 张卡是解释材料，检索得分不参与处置、引用语义未自动验证；Embedding 失败降级提示。若要用于实际，需企业质量与法务确认。
4. **产品能力**：无登录/权限/电子签名/CSRF/限流/多租户；SQLite 单进程不支持高并发/多实例/生产备份；不派工、不销项、不自动复检、不撤销/重开；照片与文字可能含工位/个人信息，按实际环境保留清理；云端模型上传前确认数据合规与费用。
5. **交付整理**：当前工作区改动/新文档需人工审阅后提交、推送。仅当需求明确再扩展多 Agent/生产线集成；不把原型壳、合成样图或演示说成真实产线系统。

## 7. 维护记录模板

```text
日期/负责人：
本次目标与范围：
实际改动/未改动项：
测试命令及结果（自动/真实分开）：
真实模型服务及费用边界（不写密钥）：
失败样例、身份核对与未测项：
服务是否重建/重启、使用哪个库：
下一步可验收目标：
```
