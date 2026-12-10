# 数据源兼容

| 来源 | 状态 | 说明 |
|---|---|---|
| JSONL / JSON / CSV 文件 | 可用 | 当前唯一会写入消息的来源。记录格式见 `packages/contracts/message.schema.json` |
| 合成样本 | 可用 | `POST /api/v1/imports/sample`。用于核对口径，不是真实聊天 |
| WeFlow 本机 API | 可用 | 契约 `weflow-http-api-v1`，默认 `http://127.0.0.1:5031`，需在 WeFlow 设置中开启 API 并配置 Token |
| 微信客户端 | 不支持 | 不解密数据库，不提取密钥，不绕过登录 |
| ChatLab | 非依赖 | 只参考统计思路，运行时不调用 |

文件导入以调用里的 `authorize_groups` 或 `authorize_all` 决定新群是否入库。同一个来源名称下，已经授权的群可以继续导入。换一个来源名称会被当成另一个数据源，不会自动沿用授权。

也支持 WeFlow 导出的 ChatLab JSON/JSONL 文件，经「文件导入」进入同一套统计口径。
