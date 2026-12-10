# GroupInsight 微信群消息统计与分析平台 — V1.0 实施方案

> 独立项目，与 aiLove 无关。Windows 本地优先；不接入 AI，不调用任何模型，不提供自动发消息功能。本文件为开发实施规范，尚未部署或验证第三方组件。

## 1. 产品目标与范围

面向获得数据处理授权的微信群，提供历史记录导入、实时增量同步、消息检索、群聊与成员统计、互动网络、跨群比较、关键词订阅及报告导出。统计结果必须可复现、可追溯，不将聊天行为推断为个人性格、真实关系或心理状态。

| 模块 | 功能 | 优先级 |
|---|---|---|
| 数据接入 | 数据源配置、健康检查、群白名单、历史/增量同步、补偿、去重 | P0 |
| 群聊管理 | 群信息、成员列表、同步覆盖范围、停用与删除 | P0 |
| 消息检索 | 群、成员、日期、类型、关键词组合筛选、上下文查看 | P0 |
| 全局工作台 | 消息总量、活跃群、活跃成员、每日趋势、同步状态 | P0 |
| 单群分析 | 日周月趋势、小时热力图、消息类型、活跃率、冷场时长 | P0 |
| 成员分析 | 发言量、占比、活跃天数、首次/最近发言、平均文本长度、日周月榜 | P0 |
| 词频分析 | 中文分词、停用词、词云、关键词趋势、短语统计 | P1 |
| 互动网络 | 明确引用、回复、@ 的计数、图谱、中心性、社区发现 | P1 |
| 讨论片段 | 按时间间隔切分讨论，统计时长、参与人数、消息量 | P1 |
| 资源索引 | 链接、文件、图片及表情的类型统计与可用资源索引 | P1 |
| 消息订阅 | 关键词、正则规则、应用内提醒、历史命中记录 | P1 |
| 报告 | 日报、周报、月报、年度报告、模板生成 | P1 |
| 多群比较 | 消息量、活跃率、趋势、授权范围内共同成员与关键词重合 | P2 |
| 系统管理 | 本地配置、授权、审计、保留期限、数据删除、备份恢复 | P0 |
| 导出 | CSV、Excel、HTML、JSON；年度海报可后续实现 | P1 |

明确排除：LLM、Embedding、RAG、向量数据库、AI Agent、Prompt、语义总结、自动回复、自动发送、自动加好友、自动群管理。ChatLab 仅作为设计和算法参考，不作为运行依赖。

## 2. 架构与技术选型

```mermaid
flowchart TD
    A[经授权的本地聊天数据] --> B[数据源适配器]
    W[WeFlow 可选接入] --> B
    F[标准 JSONL / CSV 导入] --> B
    B --> C[同步队列 / 校验 / 幂等写入]
    C --> D[(SQLite WAL + FTS5)]
    D --> E[SQL 聚合 / 分词 / 图算法]
    E --> H[FastAPI 本地业务接口]
    D --> H
    C --> I[SSE 业务事件]
    I --> H
    H --> J[Electron + Vue 3 + ECharts]
```

| 层级 | 选型 | 理由 |
|---|---|---|
| 桌面端 | Electron、Vue 3、TypeScript、Vite、pnpm | 独立桌面应用、熟悉的前端生态 |
| UI | Element Plus、Pinia、Vue Router | 管理后台、状态管理及路由 |
| 可视化 | ECharts | 折线、柱状、热力图、关系图 |
| 后端 | Python 3.12、FastAPI、Uvicorn | 本地服务、清晰模块化 |
| 持久化 | SQLite、WAL、SQLAlchemy、Alembic | 单用户本地优先，无需额外数据库服务 |
| 搜索 | SQLite FTS5 + 中文预分词；精确匹配回退 | 不依赖模型，中文搜索可控 |
| 数据分析 | SQL 优先；Polars 按需 | 避免全量数据加载到内存 |
| 图论 | NetworkX | 互动网络计算 |
| 分词 | jieba、用户词典、停用词表 | 确定性文本统计 |
| 调度 | APScheduler | 本地任务、周期统计 |
| 测试 | Pytest、Vitest、Playwright（端到端） | 数据正确性与 UI 验证 |
| 打包 | electron-builder、PyInstaller（后端） | Windows 独立安装包，实际构建后锁定版本 |

决策：本期选择 SQLite 而非之前的 PostgreSQL，删除 pgvector、Redis、Docker 等非必需依赖。后期确实需要多用户或云端时再迁移 PostgreSQL。DuckDB 可在大规模报表性能不足时引入，不提前引入。

## 3. 数据来源与部署前置验证

参考项目：
- WeFlow：https://github.com/HardMakabaka/weflow
- WeFlow 发行版本：https://github.com/HardMakabaka/weflow/releases
- ChatLab：https://github.com/ChatLab/ChatLab
- ChatLab 文档：https://docs.chatlab.fun/

WeFlow 作为可替换的候选采集组件，不将其与微信官方接口等同。正式接入前核对当前仓库、发行版本、API 文档、许可证、平台使用限制和数据处理权限。不得绕过客户端安全机制、提取他人凭证或采集未授权会话。若实际接入方式不满足要求，使用经授权导出的 JSONL/CSV 数据作为首版数据源；可同时评估企业微信官方会话存档（须满足相应开通与告知/同意条件）。

实时模式通常依赖在线且已授权的数据源；离线分析仅需要已导入数据。不能保证本地数据覆盖全部微信历史，也不能保证数据源支持所有消息类型、完整成员名单或离线补偿。

### 3.1 第三方接入验收门槛

使用明确获授权的测试群或合成数据：
- [ ] 记录微信、WeFlow 版本及许可证，确认接入方式满足平台及组织要求。
- [ ] 确认服务仅绑定回环地址，启用访问鉴权（如支持）。
- [ ] 根据实际版本文档验证健康检查、群列表、成员列表和历史分页接口。
- [ ] 验证实时事件、稳定消息 ID、时间戳单位、消息类型、引用关系字段。
- [ ] 验证分页边界、同一秒多条消息、乱序、重复事件、断线重连及补偿。
- [ ] 明确可取得的群成员、历史范围及附件能力，不支持的字段返回 unknown。
- [ ] 验证白名单，未授权群数据不得入库、索引或出现在日志中。
- [ ] 记录数据源升级前后的兼容性检查结果。

此前讨论中的 5031、HTTP API、SSE 为候选配置，不能当成已经验证的固定接口契约。实际适配器必须根据锁定版本建立契约测试；本文不提供绕过数据访问限制的操作步骤。

## 4. 本地开发环境与工程结构

准备 Windows 10/11、Git、Python 3.12、Node.js LTS、pnpm。具体 Node 与 Electron 版本按实际依赖兼容性锁定。无需安装 AI 模型、显卡驱动用于推理或购买模型 API。

```text
group-insight/
  apps/desktop/
    electron/main.ts
    electron/preload.ts
    src/{api,assets,components,views,stores,router,layouts}/
    package.json
  services/backend/
    app/
      main.py
      core/{config,security,db,logging}.py
      adapters/{base,file_source,weflow}.py
      modules/{ingestion,groups,messages,statistics,search,words,graph,subscriptions,reports,privacy}/
      models/
      schemas/
      repositories/
      api/
      tasks/
    migrations/
    tests/{unit,integration,fixtures}/
    pyproject.toml
  packages/contracts/
  scripts/
  docs/
  .env.example
  .gitignore
  pnpm-workspace.yaml
  README.md
```

初始化独立仓库（PowerShell）：

```powershell
mkdir group-insight
cd group-insight
git init
mkdir apps, services, packages, scripts, docs
pnpm create vite apps/desktop --template vue-ts
cd apps/desktop
pnpm install
pnpm add element-plus pinia vue-router echarts
pnpm add -D electron electron-builder vitest
cd ../..
mkdir services/backend
cd services/backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install fastapi uvicorn sqlalchemy alembic pydantic-settings httpx jieba networkx apscheduler openpyxl pytest
```

上述命令是初始化骨架，不会自动生成完整 Electron 主进程或后端代码。实现后增加依赖锁文件、启动脚本、迁移脚本及测试命令；后端开发启动命令为 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`（需先实现 app.main）。

运行时 Electron 启动本地后端子进程，等待健康检查后显示页面；退出时关闭子进程。开发环境可独立启动前后端。生产环境后端绑定回环地址，使用随机会话令牌及受限 IPC；禁止 Node integration，开启 context isolation 与 sandbox，不暴露任意文件读写接口。

## 5. 数据库设计

### 5.1 核心表

| 表名 | 关键字段与约束 |
|---|---|
| data_sources | id, kind, display_name, config_ref, enabled, last_health_at |
| groups | id, source_id, external_id, name, enabled, authorization_status；UNIQUE(source_id, external_id) |
| members | id, source_id, external_id, display_name；UNIQUE(source_id, external_id)，仅在标识可靠时跨群关联 |
| group_members | group_id, member_id, group_nickname, first_seen_at, last_seen_at, membership_status；联合主键 |
| membership_snapshots | group_id, captured_at, member_count, completeness；用于历史活跃率口径 |
| messages | id, group_id, external_id, sender_id, sent_at_ms, type, text, reply_to_external_id, payload_hash, imported_at；UNIQUE(group_id, external_id) |
| message_mentions | message_id, member_id；联合唯一 |
| message_attachments | id, message_id, kind, local_ref, checksum, availability |
| sync_checkpoints | source_id, group_id, cursor, last_seen_at, coverage_start, coverage_end, status；联合唯一 |
| sync_jobs | id, group_id, mode, status, counters, error_code, started_at, ended_at |
| group_daily_stats | group_id, local_date, messages, active_members, denominator, algorithm_version |
| member_daily_stats | group_id, member_id, local_date, messages, text_chars, mentions, replies |
| interaction_edges | group_id, from_member_id, to_member_id, date_bucket, type, count, algorithm_version |
| word_daily_stats | group_id, local_date, token, count, tokenizer_version |
| subscriptions | id, group_id, rule_type, pattern, enabled, cooldown_seconds |
| notifications | id, subscription_id, message_id, created_at, read_at；联合唯一避免重复提醒 |
| reports | id, group_id, period_start, period_end, template_version, generated_at, local_ref |
| permissions | group_id, scope, status, granted_at, expires_at, revoked_at |
| audit_logs | action, group_id, result, created_at；禁止记录消息正文及密钥 |

### 5.2 消息规范

```json
{"source_id":"fixture","group_id":"demo-group","external_id":"msg-001","sender_id":"member-a","sent_at_ms":1796860800000,"type":"text","text":"周末活动测试消息","reply_to_external_id":null,"mentions":[]}
```

时间统一存 UTC 毫秒，界面和日统计按用户配置时区（默认 Asia/Shanghai）。消息类型统一为 text/image/voice/video/sticker/file/link/system/unknown。系统消息独立统计，不计入默认成员活跃口径。

外部 ID 必须来自可靠数据源；没有稳定 ID 时只能采用有明确局限的复合指纹与来源行号，不能仅凭相同文本和时间强行去重。索引至少包括 `(group_id,sent_at_ms,id)`、`(group_id,sender_id,sent_at_ms)`、`(group_id,type,sent_at_ms)`。开启外键、WAL、busy_timeout，单写入队列，批量事务；FTS 索引与消息写入/删除保持一致。

## 6. 数据同步实现

### 6.1 统一适配器

```python
from typing import Protocol, AsyncIterator

class ChatDataSource(Protocol):
    async def health(self) -> dict: ...
    async def list_groups(self) -> list[dict]: ...
    async def list_members(self, group_id: str) -> list[dict]: ...
    async def fetch_page(self, group_id: str, cursor: str | None) -> dict: ...
    def subscribe(self, group_id: str) -> AsyncIterator[dict]: ...
```

接口为内部抽象，不代表第三方原始接口。文件适配器不支持实时订阅，应显式声明 capability；没有可靠成员列表时统计显示未知覆盖率。授权检查必须在业务层统一执行，而非仅由前端筛选。

### 6.2 历史同步

1. 用户选择授权群、时间范围和允许的数据类型。
2. 创建同步任务，读取分页数据并校验格式。
3. 标准化时间、消息类型、成员标识，批量 upsert。
4. 同一事务提交数据和同步游标；失败回滚，按游标重试。
5. 标记受影响日期为 dirty，重建聚合和索引。
6. 展示导入数、重复数、错误数、覆盖时间、缺失字段与完成状态。

### 6.3 增量同步

事件到达后先授权过滤，再入有界队列、批量写入、更新受影响统计并推送业务事件。SSE 断开时指数退避重连，采用实际数据源支持的历史分页或重叠时间窗口进行补偿；不能补偿时明确提示数据缺口。历史与实时交界通过幂等键合并，避免重复统计。权限撤销后取消任务并阻止后续写入。

状态机：idle → syncing → completed / failed / paused / cancelled。任务须支持取消、重试、进度和最后成功同步时间。应用关闭后不承诺继续采集；重新打开执行补偿。

## 7. 分析引擎与指标口径

| 指标 | 计算定义 |
|---|---|
| 消息总量 | 时间范围内有效消息 COUNT；系统消息默认排除 |
| 活跃成员 | 时间范围内至少发言一次的不同成员 |
| 活跃率 | 活跃成员 / 对应周期有可靠口径的成员总数；无历史成员快照时显示未知或标记使用当前名单 |
| 发言占比 | 成员有效消息数 / 群有效消息总数 |
| 日均消息 | 消息总数 / 所选日历天数（包含零消息日） |
| 活跃天数 | 有有效消息的不同本地日期 |
| 日周月榜 | 按有效消息量排序，允许相同名次 |
| 时间热力图 | 本地星期 × 小时，7×24 网格补零 |
| 平均文本长度 | 文本字符总数 / 非空文本消息数 |
| 冷场时间 | 两条相邻有效消息间隔；不等同用户离线 |
| 环比 | (当前周期-前一等长周期)/前一周期；前期为0时标记不可计算 |
| 成员变动 | 基于可靠成员快照或明确事件；不得把未发言当作退群 |
| 消息类型 | 按标准化 type 聚合，unknown 单列 |
| 共同成员 | 仅以授权范围内可靠稳定标识去重，不用昵称猜测身份 |

统计按需查询 + 每日聚合缓存，历史补偿导致旧数据变化时重算对应日期。界面标明时间范围、数据覆盖、口径、时区及算法版本。空数据、分母为零、缺少成员信息的结果不能伪装为 0%。

### 7.1 词频与讨论片段（不使用 AI）

jieba 分词 → Unicode 归一化 → 停用词过滤 → 用户词典 → 词频及 n-gram 聚合。支持自定义停用词、词频排名、按日趋势、词云和命中原文。默认过滤 URL、纯数字等噪声，可由用户配置。中文 FTS 使用预分词索引，精确短语通过原文二次校验；测试中英文混排、表情、短词。讨论片段按可配置的时间间隔（默认 15 分钟）切分；只表示时间上的讨论片段，不宣称理解主题或自动识别真实话题。

### 7.2 群互动网络

仅使用明确可观测的引用、回复、@ 事件构造有向边；无法可靠解析时不计入。相邻消息不自动视作回复。默认各类事件分别展示，合并视图按明确配置的权重计算，并避免同一事件重复计数。

NetworkX 计算度中心性、加权 PageRank、介数中心性及 Louvain 社区；固定随机种子、记录参数和版本。ECharts Graph 展示节点、边、筛选阈值及成员选择。节点大小可表示发言量，边宽表示计数。图谱解释限定为已采集群内互动，不推断真实关系亲疏或敏感个人属性。大图默认聚合/限量展示，完整统计仍保留。

### 7.3 关键词订阅与报告

关键词支持包含、精确词及受限正则（长度限制、执行超时/安全引擎）。匹配在本地运行，通知去重、冷却、静默时段。历史导入默认不触发大量提醒。日报/周报/年度报告由固定模板填充统计指标与关键词，不生成语义总结；支持原文依据跳转。CSV/Excel 导出防公式注入，HTML 转义内容，默认匿名或汇总导出，个人明细需明确授权。

## 8. 后端 API 规范

统一前缀 `/api/v1`，JSON 响应，列表使用游标分页，日期区间采用左闭右开。错误结构 `{code,message,request_id}`，不暴露堆栈或聊天正文。以下为自建接口：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /health | 本地服务健康检查（不返回敏感配置） |
| GET/POST | /sources | 数据源列表/配置 |
| GET | /sources/{id}/health | 数据源状态与能力 |
| GET | /groups | 已授权群列表 |
| GET/PATCH | /groups/{id} | 群详情及同步设置 |
| GET | /groups/{id}/members | 成员列表 |
| GET | /groups/{id}/messages | 消息分页与筛选 |
| POST | /imports | 导入授权文件 |
| POST/GET | /sync/jobs | 创建/查询任务 |
| GET | /sync/jobs/{id} | 任务详情 |
| POST | /sync/jobs/{id}/cancel | 取消任务 |
| GET | /stats/overview | 全局统计 |
| GET | /stats/groups/{id} | 单群统计 |
| GET | /stats/groups/{id}/members | 成员统计排行 |
| GET | /stats/groups/{id}/heatmap | 热力图 |
| GET | /stats/groups/{id}/words | 词频统计 |
| GET | /stats/groups/{id}/interactions | 互动网络 |
| GET | /stats/compare | 多群比较 |
| GET | /search | 全文检索 |
| GET/POST | /subscriptions | 查询/新增订阅 |
| PATCH/DELETE | /subscriptions/{id} | 修改/删除订阅 |
| GET | /notifications | 提醒列表 |
| GET/POST | /reports | 查询/生成报告 |
| GET | /reports/{id} | 报告详情 |
| POST | /exports | 创建导出任务 |
| GET | /events | SSE 业务事件 |
| POST | /groups/{id}/permissions/revoke | 撤销授权并停止同步 |
| DELETE | /groups/{id}/data | 删除群数据及衍生数据 |

SSE 事件定义：sync.progress、sync.completed、sync.failed、stats.updated、notification.created、source.disconnected。统一 event_id/type/timestamp/payload；不在事件中广播原始聊天内容；重连后重新查询服务状态。

## 9. 前端页面及交互

| 页面 | 内容与交互 |
|---|---|
| 数据总览 | 指标卡片、日趋势、群排行、同步状态；全局日期筛选 |
| 群聊管理 | 已授权群、同步开关、历史导入、进度及错误；撤销/删除 |
| 群聊详情 | 消息趋势、时间热力图、类型分布、成员排行、覆盖说明 |
| 消息检索 | 组合筛选、分页、关键词高亮、安全原文显示 |
| 成员分析 | 单群成员指标、排行、时段分布、历史趋势 |
| 词频分析 | 词云、排名、关键词趋势、词典设置 |
| 互动图谱 | 关系网络、事件类型、阈值、成员选择及指标解释 |
| 多群对比 | 指标对比、授权范围内共同成员与词汇 |
| 消息订阅 | 规则编辑、启停、测试、历史命中 |
| 报告中心 | 模板、日期范围、生成、预览与导出 |
| 系统设置 | 数据源、时区、存储、保留期限、隐私、版本与诊断 |

统一布局：左侧导航、顶部时间及群筛选、主体卡片/表格/图表、底部同步状态。每页必须覆盖加载、空状态、错误、未授权、部分数据和离线状态。大列表虚拟滚动/服务端分页，图表避免全量渲染百万条原始记录。

## 10. 安全、隐私与维护

- 默认只在本机处理数据，不上传云端，不集成遥测，不收集账号密码。
- 默认仅授权群入库，限制字段和保留期限；用于开发的测试数据优先使用合成数据。
- 凭证保存在系统安全存储或受保护配置中，日志不得包含凭证及正文。
- SQLite 默认不提供完整数据库加密；使用 OS 权限与磁盘加密，必要时评估 SQLCipher。备份也应受保护。
- 支持撤销授权、停止采集、删除原文/附件/索引/统计/报告/通知；同时处理备份、缓存和导出文件的保留策略，明确 SQLite WAL 和文件删除不等同于法证级擦除。
- 第三方组件锁定版本；升级前运行契约测试并备份数据库。核对许可证及再分发义务，未完成审查不商业分发。
- 禁止未经授权的数据采集及自动化外发，不保证非官方工具的账号安全或微信兼容性。

## 11. 分阶段开发任务与验收

### M0：数据可行性（阻塞门槛）
- [ ] 建立独立 Git 仓库、测试群授权记录和合成消息样本。
- [ ] 审核 WeFlow 目标版本接口、许可证、权限与兼容性。
- [ ] 建立数据源契约样本，验证历史分页/实时能力；不满足要求则先用文件导入。
- [ ] 明确消息 ID、时间、成员和引用字段是否可靠。

### M1：工程底座
- [ ] 初始化 Electron/Vue/FastAPI、SQLite 迁移及本地启动脚本。
- [ ] 实现本地鉴权、配置、日志、统一错误、授权白名单。
- [ ] 完成文件适配器、基础表、合成 fixture 和单元测试。

### M2：数据接入
- [ ] 实现历史导入、游标、幂等写入、取消与重试。
- [ ] 在满足 M0 条件时实现 WeFlow 适配器与增量同步。
- [ ] 完成断线补偿、数据覆盖与成员快照。
- [ ] 重复导入同一 fixture 不增加消息数；重启后恢复进度；未授权数据零入库。

### M3：基础分析 MVP
- [ ] 实现工作台、群详情、成员排行、组合检索、热力图。
- [ ] 实现每日聚合与 dirty 重算，校验时区及日期边界。
- [ ] 用已知期望值的合成数据验证每个核心指标。
- [ ] 完成撤销授权和删除链路测试。

### M4：高级统计
- [ ] 实现词频、讨论片段、互动图谱、规则订阅。
- [ ] 实现日报/周报、CSV/Excel/HTML 导出。
- [ ] 测试未知字段、重复通知、恶意正则、导出转义及权限隔离。

### M5：发布与扩展
- [ ] 实现多群比较、年度报告、备份恢复、版本诊断。
- [ ] 完成 Windows 安装包、卸载行为、升级迁移与回滚策略。
- [ ] 完成许可证及数据安全审查。
- [ ] 用合成百万级消息进行性能测试并记录结果。

## 12. 测试矩阵与发布目标

| 场景 | 验收条件 |
|---|---|
| 重复导入 | 同一稳定 ID 消息只存一条，统计不增加 |
| 分页/断线 | 无静默丢失；不可恢复缺口明确展示 |
| 乱序/同秒消息 | 不误去重，排序稳定 |
| 历史更正 | 受影响日期统计与索引重算正确 |
| 权限撤销 | 停止同步、禁止查询，删除操作清理衍生数据 |
| 日期边界 | UTC 存储、配置时区展示、区间端点一致 |
| 活跃率 | 缺分母时明确未知，避免用当前人数冒充历史人数 |
| 图谱 | 仅计算可验证互动，不把相邻消息当作回复 |
| 搜索 | 中文、英文、短语、表情及特殊字符测试通过 |
| 稳定性 | 异常退出后数据一致；备份恢复可验证 |
| 隐私 | 无模型请求、无聊天内容外传、服务不监听公网 |
| 性能 | 在记录硬件与数据分布的前提下，以 100 万条合成消息验证；初始目标：缓存总览 p95 < 500ms、常规分页 p95 < 300ms、搜索首屏 p95 < 1s，实际基准测试后修订 |

性能数字是验收目标而非已经达到的实测结果。先完成 M0–M3 形成可用 MVP，再做高级功能，避免在数据源未经验证前开发完整前端。

## 13. 交付物

独立源码仓库、依赖锁文件、数据库迁移、开发/构建脚本、Windows 安装包、README、接口规范、数据源兼容矩阵、合成测试数据、自动化测试、性能报告及隐私说明。所有功能在无 AI 服务、无模型密钥条件下正常运行。

## 14. 最终决策与待确认事项

已定：独立项目、无 AI、只读分析、Windows 本地优先、WeFlow 候选采集层、ChatLab 仅参考。方案自行选择 Electron + Vue 3 + FastAPI + SQLite，基于单用户本地场景，未承诺云端多用户部署。待验证：WeFlow 实际兼容版本、允许的接入方式、真实 API 契约、数据完整性、许可证及最终性能。当前文档仅为实施设计，没有在用户电脑安装软件、创建实际项目或验证第三方运行效果。
