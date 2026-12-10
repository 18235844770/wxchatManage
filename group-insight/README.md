# GroupInsight

本机群聊消息统计。只统计已经授权导入的消息，不调用模型，不自动发消息，不自动加好友，也不管理微信群。

实际数据可以来自本机 WeFlow API（在 WeFlow 设置里开启服务，默认 `http://127.0.0.1:5031`），也可以导入 WeFlow/ChatLab 的 JSONL 或本项目格式的 CSV。ChatLab 只作为字段映射参考，运行时不依赖 ChatLab。

## 运行

需要 Windows、Python 3.12 和 Node.js 22。仓库里的后端虚拟环境位于 `services/backend/.venv`。前端依赖用 pnpm 安装在 `apps/desktop`。

开发时接口使用 `127.0.0.1:8010`，避免占用本机已经在用的 `8000`。页面通过 Vite 代理访问该接口。

```powershell
cd group-insight
.\scripts\dev.ps1
```

浏览器打开 `http://127.0.0.1:5173`。开发令牌是 `dev-local-token`，写在 `apps/desktop/.env.development`。服务只绑定回环地址。

后端测试：

```powershell
.\scripts\test-backend.ps1
```

前端日期工具测试：

```powershell
pnpm --dir apps/desktop test
```

Electron 主进程会拉起同一个后端。生产安装包和 PyInstaller 可执行文件还没有构建，不能把当前仓库当成已发布的 Windows 安装程序。

## 数据

时间以 UTC 毫秒保存，按 `Asia/Shanghai` 展示。日期区间是左闭右开。活跃率在缺少成员快照、快照不一致或分母为 0 时显示“未知”，不会显示成 0%。图谱只使用明确的回复和提及。

未授权群的消息不会入库。删除群数据会清理消息、索引、统计、报告和提醒；SQLite 的 WAL 和普通文件删除不是法证级擦除。

## 还没有完成的部分

- WeFlow 主动 SSE 推送尚未接入（仍通过拉取或文件导入）。
- Windows 安装包、卸载和升级回滚。
- 百万条消息的性能基准。
- 年度海报。年报是固定模板里的计数，不是语义总结。
