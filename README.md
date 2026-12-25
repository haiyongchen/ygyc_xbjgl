# 阳光优采 · 询价增品管理

运营人员可以在同一张需求单上登记多家供应商的报价，跟踪议价、选定、推品和下单进度。系统也支持异常订单处理、电商问题整改和统计分析。

## 快速启动

使用 **Node.js 24** 和 npm，在仓库根目录执行命令。前端使用 Vue 3、PrimeVue 4 和 Vite，服务端使用 Node.js 内置的 SQLite。无需安装 Python 或单独的数据库服务。

首次在新环境运行：

```bash
npm ci
npm run admin -- ensure-operators
npm run dev
```

打开 [本机工作台](http://localhost:9000/)，用 `data/initial-passwords.txt` 中对应的账号和初始密码登录。已有账号不会被重置。如果没有创建新账号，也不会生成新密码。

**日常开发只需运行 `npm run dev`。** 默认情况下，Vite 在同一进程中提供页面和 `/api` 接口，无需另开终端启动后端。修改后端代码后，按 Ctrl+C 停止并重新运行。

同一局域网内的设备可以使用终端输出的 Network 地址，例如 `http://192.168.1.10:9000/`。请以实际 IP 为准。开发端口固定为 9000，被占用时不会自动换端口。

> **从旧环境迁移时**，先停止旧服务，备份并迁移整个 `data/` 目录，再启动新版。Git 不同步数据库、账号、附件和初始密码。若目标目录已有数据，先单独备份，避免直接覆盖。

## 业务流程

| 模块 | 主要操作 |
| --- | --- |
| 需求登记 | 选择同参议价、增参单个、增参清单或本地供应商增品，填写商品、专区、预算和交期 |
| 报价与议价 | 逐家登记供应商、库存、含税报价、有效期和调价前后价格，选定供应商并填写询品反馈 |
| 增品与下单 | 上传清单附件，跟踪赋码、映射、价格校验、推送及链接回传，登记成交价和下单时间 |
| 异常订单与电商问题 | 记录客诉、处理方案、升级和闭环情况，跟踪重复问题 |
| 统计分析 | 查看需求量、报价量、同参议价平均降幅、首次报价响应时长和售后处理时长 |

## 账号管理

| 运营人员 | 登录账号 |
| --- | --- |
| 吴宇飞 | `wuyufei` |
| 朱晓野 | `zhuxiaoye` |
| 张琪瑶 | `zhangqiyao` |

妥善保存初始密码后，删除本机明文密码文件。忘记密码时，在服务器项目根目录运行以下命令，将示例账号替换为实际账号：

```bash
npm run admin -- set-password wuyufei
```

按终端提示输入两次新密码，至少 8 位。重置后，该账号原有登录会话失效。

## 构建与部署

开发环境和部署环境采用不同的启动方式，默认读取同一份本地数据。多人长期使用时，建议统一访问同一台服务器。

| 场景 | 命令 | 默认地址或结果 |
| --- | --- | --- |
| 开发 | `npm run dev` | [localhost:9000](http://localhost:9000/) |
| 接口测试 | `npm test` | 使用独立临时数据库 |
| 构建前端 | `npm run build` | 生成到 `backend/static/` |
| 前台运行已构建版本 | `npm start` | [127.0.0.1:8082/xbjgl/](http://127.0.0.1:8082/xbjgl/)，按 Ctrl+C 停止 |
| 后台启动 | `npm run service -- start` | 同上，关闭终端后继续运行 |
| 后台停止 | `npm run service -- stop` | 停止由后台启动命令拉起的服务 |

发布前运行 `npm test` 和 `npm run build`，将 `backend/static/` 和源码一起提交。服务器使用已构建的版本时，运行 `npm ci --omit=dev` 安装生产依赖，再选择前台或后台方式启动。全新环境请先初始化账号。

Windows 可双击 `scripts/start.bat` 和 `scripts/stop.bat`，Linux 可运行 `./scripts/start.sh` 和 `./scripts/stop.sh`。更多操作见[部署与维护说明](docs/DEPLOY.md)。

### 环境变量

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `HOST` | `0.0.0.0` | 独立 Node.js 服务监听地址 |
| `PORT` | `8082` | 独立服务端口，不影响 Vite 的 9000 端口 |
| `BASE_PATH` | `/xbjgl` | 独立服务访问路径，设为 `/` 可部署到根路径 |
| `YG_DATA` | 仓库根目录下的 `data/` | 数据目录，服务、账号管理和导入命令应使用相同配置 |
| `API_TARGET` | 未设置 | 仅在开发或预览需要连接独立服务时设置，例如 `http://127.0.0.1:8082`，同时将 `BASE_PATH` 与目标服务保持一致 |

## 数据与历史导入

| 默认路径 | 内容 |
| --- | --- |
| `data/xunjia.db` | 账号、需求、报价、售后记录及操作日志 |
| `data/attachments/<需求单号>/` | 清单附件原文件 |
| `data/initial-passwords.txt` | 新建账号的初始密码 |
| `data/server.pid`、`data/server.log` | 后台服务进程号和日志 |

备份或恢复前，先停止使用该目录的开发进程和后台服务。复制整个数据目录，保留附件层级和 SQLite 附属文件。只复制数据库会遗漏附件原文件。

历史导入需要新旧两份 Excel 工作簿。**命令会写入数据库**，建议先在单独的终端将 `YG_DATA` 指向空的测试目录，核对报告后再导入正式环境。

```bash
npm run import:history -- --new "新表.xlsx" --old "旧表.xlsx" --report "import-report.json"
```

请将文件名替换为实际路径。工具先处理新表，再处理旧表。报告按工作表列出读取、导入、跳过数量及原因，并记录专区别名和未匹配专区。部分记录按工作表名和行号识别重复，调整行序后重新导入前请核对来源。

## 代码目录

| 路径 | 职责 |
| --- | --- |
| `frontend/src/components/` | Vue 登录页、业务列表、需求与报价编辑器、统计组件 |
| `frontend/src/operations.js` | 业务交互、详情页、其他表单和接口调用 |
| `backend/server.js` | HTTP 服务、登录会话和 Vite 共用的接口入口 |
| `backend/business.js`、`backend/queries.js` | 业务写入、列表查询和统计 |
| `backend/db.js`、`backend/schema.sql` | SQLite 连接、事务、表结构和单号管理 |
| `backend/zones.json` | 专区及别名配置 |
| `backend/admin.js`、`backend/import-history.js` | 账号维护、演示数据清理和历史导入 |
| `backend/service.js`、`scripts/` | 后台服务及跨平台启停脚本 |
| `tests/` | 业务接口自动化测试 |

修改前端请编辑 `frontend/src/`，避免直接改动构建产物 `backend/static/`。
