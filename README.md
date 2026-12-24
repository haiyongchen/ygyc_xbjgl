# 阳光优采询价增品业务管理

运营人员使用的询价、议价、增品、异常订单和电商问题点登记系统。一条需求一张单，供应商报价一家一行。

业务记录保存在服务器 SQLite 文件中，增参清单附件保存在服务器目录中。

## 项目目录

| 目录 | 用途 |
| --- | --- |
| frontend/src | Vue 页面、组件、样式和业务交互 |
| backend | Node.js 服务、账号管理、历史导入工具和专区配置 |
| backend/static | Vite 生产构建产物，由 Node.js 服务提供 |
| scripts | Windows 和 Linux 启停脚本 |
| docs | 部署与维护说明 |
| data | 运行时生成的数据库、附件和日志，更新时保留 |

开发时在根目录运行 `npm run dev`，打开 http://localhost:9000/ 。页面和接口共用一个进程。

## 启动

需要 Node.js 24。首次安装执行 `npm ci`，首次使用按下文创建账号。以下后台启动步骤供部署使用。

第一次部署先创建运营账号。Linux：

```bash
node backend/admin.js ensure-operators
./scripts/start.sh
```

Windows（cmd 窗口）

```bat
node backend/admin.js ensure-operators
scripts\start.bat
```

浏览器打开 http://127.0.0.1:8082/xbjgl/

`scripts\start.bat` 和 `scripts/start.sh` 在后台启动服务，关掉命令窗口服务仍在运行。`scripts\stop.bat` 和 `scripts/stop.sh` 停止它。Windows 上两个脚本都可以直接双击。也可以用 `node backend/server.js` 在当前窗口里启动，按 Ctrl+C 停止。启动后窗口会打印带路径的完整地址。

默认端口是 8082，默认路径是 `/xbjgl`。用环境变量 `PORT` 可以换端口，用 `BASE_PATH` 可以换路径。`BASE_PATH` 为空或 `/` 时，页面仍在根路径。端口已被其他程序占用时服务不会启动，并提示换一个端口。Windows 上先查端口是否空闲：

```bat
netstat -ano | findstr LISTENING | findstr :8082
```

没有任何输出就是空闲。查占用程序、换端口的方法见 [DEPLOY.md](docs/DEPLOY.md)。

`ensure-operators` 会在账号不存在时创建吴宇飞、朱晓野、张琪瑶，并把初始密码写到本机 `data/initial-passwords.txt`。记录后删除该文件。重设密码：

```bash
node backend/admin.js set-password wuyufei
```

密码从终端输入，不会写进仓库。

更新代码、清理、导入、数据路径和备份方法见 [DEPLOY.md](docs/DEPLOY.md)。更新代码和备份 `data` 之前都要先停止服务。

## 账号

- 运营-吴宇飞：`wuyufei`
- 运营-朱晓野：`zhuxiaoye`
- 运营-张琪瑶：`zhangqiyao`

## 数据位置

- 业务数据：`data/xunjia.db`
- 清单附件：`data/attachments/<需求单号>/`
- 后台运行时的进程号和日志：`data/server.pid`、`data/server.log`

## Vue 前端开发

仓库根目录同时是 Vue 3 + Vite 工程和 Node.js 服务目录。使用 Node.js 24。

1. 首次拉取代码后在根目录运行 `npm ci`。
2. 首次使用执行 `npm run admin -- ensure-operators`。已有账号可跳过。
3. 运行 `npm run dev` 即可。Vite 在 9000 端口直接挂载业务接口，修改后端代码后重启开发进程。仅在需要连接现有远程服务时设置 API_TARGET 和 BASE_PATH。
4. 发布前运行 `npm run build`，将生成的 `backend/static` 文件与源码一起提交。部署已构建的版本使用 Node.js 24，执行 `npm ci --omit=dev` 安装生产依赖。

修改前端时请编辑 `frontend/src`。登录、业务列表、统计分析使用 Vue 组件。需求详情、弹窗和业务事件处理保留在 `frontend/src/operations.js`。数据库和附件沿用原目录。

## 后端与维护

- `npm start` 在当前窗口启动服务。后台运行可以使用 `npm run service -- start` 和 `npm run service -- stop`。
- `npm run admin -- ensure-operators` 只创建缺少的运营账号。
- `npm test` 在系统临时目录测试接口，不使用正式数据库。
- `backend/server.js` 负责 HTTP 和登录，`db.js` 与 `schema.sql` 负责数据库，`business.js` 处理业务操作，`queries.js` 负责列表及统计。
- 历史 Excel 导入使用 `backend/import-history.js`，见[部署说明](docs/DEPLOY.md)。建议先用独立的 `YG_DATA` 测试目录核对报告。
