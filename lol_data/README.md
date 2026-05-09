# LOL 开黑战绩数据分析（本地版）

技术栈：Python Flask + SQLite + Vue3 + ECharts。战绩来源与 [LeagueAkari](../LeagueAkari-main) 对齐：**本机 LCU**（需登录客户端），可选扩展 SGP（配置见 `config/settings.json`，默认关闭）。

## 快速开始（Windows）

1. 安装 **Python 3.10+**、**Node.js 18+**。
2. 双击 [`start.bat`](start.bat)，或手动：
   - `pip install -r requirements.txt`
   - 终端一：`cd backend && python app.py`
   - 终端二：`cd frontend && npm install && npm run dev`
3. 浏览器打开 `http://127.0.0.1:5173`。后端 API 默认 **`http://127.0.0.1:5050`**（不用 5000，避免被 Windows「无线显示器/AirPlay」等服务占用）。
4. **启动英雄联盟客户端并登录** → 「玩家管理」添加好友昵称 → 「同步战绩」。

说明：

- **LCU 是什么**：本机 `127.0.0.1:<端口>` 的 HTTPS。**国服优先与 LeagueAkari 相同**：从 **`LeagueClientUx.exe` 命令行**读 `--app-port`、`--remoting-auth-token`；国际服可用 **Riot lockfile**。WeGame 目录里常有**同名非标准文件**，本仓库已改为**先进程、再校验 lockfile**，避免误读占位文件。  
  - 浏览器若打开 `/api/lcu/info` **一片空白**：多数是返回了 JSON 不易察觉，或被扩展拦截含 `/api/` 的地址。请改用：**`http://127.0.0.1:5050/lcu-info`**（可读网页），或 **`http://127.0.0.1:5050/api/lcu/info?format=html`**；原始 JSON：`/api/lcu/info`。
- **测试读取**：`GET /api/lcu/preview`，或网页「同步战绩」里「测试 LCU」，不入库拉一页战绩摘要。
- **仅开黑**：默认同步只入库「绑定好友 **≥2 人同队**」的对局；同步请求里传 `"party_only": false`（网页取消勾选）可导入该账号战绩列表中的**全部对局**。配置项 `sync.party_only` 为默认开关。

## 配置

编辑 [`config/settings.json`](config/settings.json)。

- **`lcu.lockfile_path`**（可选）：仅当你使用**标准 Riot lockfile** 且希望强制从文件读时填写；**留空时逻辑为**：① 解析进程命令行（Akari 主路径）② 若失败再尝试你配置的路径 ③ 再扫描常见目录，且**跳过无法解析的占位 lockfile**。

## 参考：LeagueAkari 与本项目相关的数据流

以下为参考仓库中「连上客户端 → 拉战绩」的主链路（与本项目 LCU 部分对应）。

1. **`LeagueClientUxMain`**（`src/main/shards/league-client-ux/`）定时调用 **`queryUxCommandLine('LeagueClientUx.exe')`**（`src/main/utils/ux-cmd.ts`）：用 WMI / 原生接口读进程 **完整命令行**，正则取出 **`--app-port`**、**`--remoting-auth-token`**（可选 `--app-pid` 等）。
2. **`LeagueClientMain`**（`src/main/shards/league-client/`）用上述端口与 token 建 **`wss://riot:<token>@127.0.0.1:<port>`** 与 **HTTPS axios**（`rejectUnauthorized: false`），所有 **`/lol-match-history/v1/...`**、`/lol-summoner/v1/...` 等均走此通道。
3. **可选 SGP**（腾讯跨区/摘要）：内置 **`resources/builtin-config/sgp/league-servers.json`** 给出各 `TENCENT_*` 区的 **`matchHistory` / `common` 基址**；请求带 **`Authorization: Bearer <entitlement>`**（见 `src/shared/data-sources/sgp/index.ts`）。本仓库 `sgp_client.py` 路径与之对齐，需在配置里自行填 Token 才启用。

```mermaid
flowchart LR
  subgraph detect [Discovery]
    Ux[LeagueClientUx.exe]
    Parse[Parse cmdline port plus token]
    Ux --> Parse
  end
  subgraph lcu [LCU local HTTPS]
    HTTP[127.0.0.1 HTTPS Basic riot token]
    Parse --> HTTP
  end
  subgraph api [Game data]
    MH[lol-match-history APIs]
    Sum[lol-summoner APIs]
    HTTP --> MH
    HTTP --> Sum
  end
  subgraph sgpopt [Optional SGP Tencent]
    JWT[Bearer entitlement]
    SGP[match-history-query on qq hosts]
    JWT --> SGP
  end
```

## Vite 报 `ECONNREFUSED 127.0.0.1:5050`

说明 **Flask 后端没在跑** 或启动失败立刻退出了（前端代理连不上 5050）。

1. 必须先开着 **`lol-backend`** 窗口；若只开了 `npm run dev` 会出现此错误。  
2. 双击 [`backend-only.bat`](backend-only.bat)，在当前窗口看 **`Running on http://127.0.0.1:5050`** 或红色报错；修好后再开前端。  
3. 主脚本 [`start.bat`](start.bat) 会在启动后自动探测 `/api/ping`，失败时会提示。

## 网页打不开？

1. **优先检查**：旧版 `start.bat` 曾错误地在「非 frontend 目录」执行 `npm run dev`，请更新仓库里的 [`start.bat`](start.bat) 后重试。  
2. 应弹出两个黑色窗口：`lol-backend`、`lol-frontend`。前端窗口里需出现 `Local: http://127.0.0.1:5173`。  
3. 浏览器访问 `http://127.0.0.1:5050/api/ping`（再试 `/api/health`）。若有 JSON 则后端正常。  
4. 需已安装 **Node.js**，并在 `frontend` 目录成功执行过 `npm install`。

## API

后端 `http://127.0.0.1:5050`，前缀 `/api`：`/ping`、`/health`、`/users`、`POST /sync`、`/overview`、`/rankings`、`/party-stats` 等。
