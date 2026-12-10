# 接口

前缀 `/api/v1`。除 `/health` 外都要带 `Authorization: Bearer <token>`。错误体只有 `code`、`message`、`request_id`，不回显消息正文。

日期参数 `start`、`end` 是本地日期，区间左闭右开。界面上的结束日是包含当天的，请求时要加一天。

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/health` | 存活检查，不返回令牌或路径 |
| GET, POST | `/sources` | 数据源。`weflow` 可以登记，但不能采集 |
| GET | `/sources/{id}/health` | 文件源为就绪；WeFlow 只探测调用方给出的回环地址 |
| GET, PATCH | `/groups`、`/groups/{id}` | 已授权群。可改名称、暂停或撤销 |
| GET | `/groups/{id}/members` | 成员名单 |
| GET | `/groups/{id}/messages` | 分页消息。支持 `q`、`type`、`cursor`、`around` |
| POST | `/imports` | JSON 或 multipart 文件。`wait=true` 时同步完成 |
| POST | `/imports/sample` | 导入合成样本 |
| GET, POST | `/sync/jobs` | 任务。WeFlow 增量返回 `source_unverified` |
| POST | `/sync/jobs/{id}/cancel`、`/retry` | 取消或从游标重试 |
| GET | `/stats/overview` | 总览 |
| GET | `/stats/groups/{id}` | 群统计、趋势、冷场、讨论片段 |
| GET | `/stats/groups/{id}/heatmap` | 星期乘小时 |
| GET | `/stats/groups/{id}/members` | 成员竞赛排名 |
| GET | `/stats/groups/{id}/words` | 词频 |
| GET | `/stats/groups/{id}/interactions` | 回复和提及图谱 |
| GET | `/stats/compare` | `group_ids` 至少两个 |
| GET | `/search` | 已授权群内的字面检索 |
| GET | `/sources/{id}/sessions` | WeFlow 群聊会话列表 |
| POST | `/sources/{id}/pull` | 从 WeFlow 拉取并导入（`authorize_groups` / `session_ids`） |
| PATCH | `/sources/{id}` | 更新数据源配置（令牌脱敏回显） |
| GET | `/notifications` | 提醒不含正文 |
| POST | `/notifications/{id}/read` | 标为已读 |
| GET | `/events` | SSE：进度、完成、失败、统计更新、提醒、数据源断开 |
| GET, POST | `/reports` | 固定模板 HTML |
| POST | `/exports` | `summary` 或 `messages`。消息明细需要 `include_personal_detail` |
| POST | `/groups/{id}/permissions/revoke` | 撤销后查询返回 403 |
| DELETE | `/groups/{id}/data` | 删除该群衍生数据 |
| GET, PATCH | `/system` | 时区、词典、保留天数。不返回令牌和绝对路径 |
| POST | `/system/backup`、`/restore` | 恢复必须 `confirm: true` |

导入记录见 `packages/contracts/message.schema.json`。同一数据源内以 `group_id + external_id` 去重。缺少 `external_id` 记为错误，不用正文指纹顶替。
