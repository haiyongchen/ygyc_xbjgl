# 部署说明

阳光优采询价增品业务管理是单机应用。一台服务器上启动一个 Python 进程即可，不需要单独安装数据库服务。

## 环境

- Python 3.10 或以上。启动应用使用标准库。
- 可写的应用目录，用于保存数据文件和附件。
- 导入历史表格不需要把表格放进仓库。运行导入命令时再给出文件路径。

本文的命令以 Linux 写法 `python3` 为例。Windows 的 cmd 窗口里，Python 命令一般是 `python`，其余参数相同。

## 启动和停止

第一次部署前，在应用目录执行一次：

```bash
python3 manage_users.py ensure-operators
```

然后用启动脚本在后台启动服务。

| 系统 | 启动 | 停止 |
| --- | --- | --- |
| Windows | 双击 `start.bat`，或在 cmd 里运行它 | 双击 `stop.bat`，或在 cmd 里运行它 |
| Linux | `./start.sh` | `./stop.sh` |

Linux 上如提示没有执行权限，先执行 `chmod +x start.sh stop.sh`。

启动脚本做这些事：

- 在后台启动服务，关掉命令窗口后服务仍在运行。
- 把进程号写到 `data/server.pid`，把服务的输出写到 `data/server.log`。
- 显示要打开的地址和日志文件的位置。
- 本目录的服务已经在运行时，只提示已在运行，不会再启动一份。
- 端口被其他程序占用时，提示换端口，不会启动。

停止脚本只结束启动脚本记录在 `data/server.pid` 里的那个进程，然后删除这个文件。它不会按端口号或程序名去结束进程，服务器上的其他 Python 程序不受影响。记录的进程已经不在，或者已经不是本服务时，它会说明情况，不结束任何进程。

脚本可以在任何目录下运行，会自动使用机器上的 `python`、`python3` 或 `py`。Windows 上双击运行时，窗口会停在最后等按键。放进计划任务时用 `start.bat nopause`，不等按键。

在 Windows 上，后台服务属于当前登录的用户。断开远程桌面不影响服务，注销登录会结束服务。

也可以不用脚本，在当前窗口里直接启动，按 Ctrl+C 停止：

```bash
python3 server.py
```

首次启动会创建数据文件和附件目录，不会写入演示账号或演示业务数据。服务重启也不会把已清除的演示数据写回来。

## 地址和端口

默认监听 `0.0.0.0:8082`，默认路径是 `/xbjgl`。浏览器打开 `http://服务器地址:8082/xbjgl/`。

`/xbjgl` 和根路径 `/` 都会跳到 `/xbjgl/`。页面、静态文件、接口、附件上传和下载都在这个路径下。

用环境变量 `HOST`、`PORT` 和 `BASE_PATH` 可以改监听地址、端口和路径。启动脚本和 `server.py` 都认这些变量。`BASE_PATH` 写成 `xbjgl`、`/xbjgl` 或 `/xbjgl/` 都可以。写成空值或 `/` 时，应用回到根路径。

Linux：

```bash
BASE_PATH=/xbjgl PORT=8090 ./start.sh
```

Windows 的 cmd 窗口：

```bat
set BASE_PATH=/xbjgl
set PORT=8090
start.bat
```

放在 nginx 后面时，可以让应用只监听本机：

```bash
HOST=127.0.0.1 ./start.sh
```

nginx 示例，把 `/xbjgl/` 原样转给本机 8082 端口。上传请求上限是 21 MB，所以 `client_max_body_size` 要大于这个值：

```nginx
location /xbjgl/ {
    client_max_body_size 25m;
    proxy_pass http://127.0.0.1:8082;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

`proxy_pass` 后面不要再加路径，这样 `/xbjgl/` 会原样传给应用。如果改了 `BASE_PATH`，把 nginx 的 `location` 改成同一个路径，并保留末尾的 `/`。

端口已有其他程序在监听，或者被系统保留时，服务不会启动，并显示：

```text
端口 8082 无法使用：已有其他程序在监听这个端口，或系统保留了它。
请换一个端口启动，例如先执行 set PORT=8083 ，再启动服务。
```

### Windows：启动前检查端口

查端口是否空闲。没有任何输出就是空闲：

```bat
netstat -ano | findstr LISTENING | findstr :8082
```

有输出时，带 `LISTENING` 的行最后一列是占用这个端口的进程号。例如进程号是 1234，查它是哪个程序：

```bat
tasklist /fi "pid eq 1234"
```

查它的完整启动命令，可以分清是本服务还是别的 Python 程序：

```bat
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter 'ProcessId=1234' | Format-List ProcessId,CreationDate,CommandLine"
```

同一个端口出现两行 `LISTENING`，说明有两个程序同时挂在这个端口上，请求只会被其中一个接走。旧版本的本服务允许这种情况发生：更新代码时旧进程没有停，新进程又在同一个端口上启动，页面就会由旧进程应答，登录时显示「接口不存在」。确认这些进程号都是本服务之后，用 `taskkill /PID 进程号 /F` 逐个结束，再重新启动。

其他电脑打不开页面时，检查 Windows 防火墙是否放行了这个端口。用管理员身份打开 cmd 执行：

```bat
netsh advfirewall firewall add rule name="ygyc 8082" dir=in action=allow protocol=TCP localport=8082
```

## 更新代码

正在运行的服务用的是启动时的代码。更新前不停止服务，旧代码会继续应答。

1. 停止服务：`stop.bat` 或 `./stop.sh`。
2. 更新应用目录里的代码，例如 `git pull`。
3. 启动服务：`start.bat` 或 `./start.sh`。

## 账号和密码

运营账号：

- 运营-吴宇飞：`wuyufei`
- 运营-朱晓野：`zhuxiaoye`
- 运营-张琪瑶：`zhangqiyao`

`python3 manage_users.py ensure-operators` 只在账号还不存在时创建它们，并把初始密码写到本机 `data/initial-passwords.txt`。这个文件不要提交。保存密码后删除该文件。

重设某个账号的密码：

```bash
python3 manage_users.py set-password zhangqiyao
```

按提示输入新密码，输入时屏幕上不显示。也可以把新密码从标准输入传入，行尾的空格和换行不算作密码。密码只以哈希保存在 `data/xunjia.db`。

登录后页面会显示当前操作人。新登记和处理都记在当前登录人名下。列表可切换「全部记录」和「只看我的」。需求登记、异常订单和电商问题点按页显示，每页可选 20、50 或 100 条，默认 20 条。

任意已登录运营人员都可以删除需求单，包括从旧表导入的需求单。需求登记列表和需求单详情里都有「删除」。删除前会确认需求单号，并说明该单的报价和清单附件也会一并删除。删除后，这个需求单号不会再发给新的需求单。若附件目录未能删除，需求单仍会删除，页面会提示附件目录未能删除。异常订单和电商问题点不能从页面删除。

## 已部署副本：清除演示数据

如果这台服务器上已经跑过带演示账号的旧版本，先备份，再做一次清理。服务启动时不会自动删除。

1. 停止服务。
2. 备份整个 `data` 目录。
3. 执行：

```bash
python3 cleanup_demo.py --i-backed-up
python3 manage_users.py ensure-operators
```

清理会删除 `wangqian`、`lina`、`zhaolei`，以及这三名演示人员名下的需求、异常订单、问题点和对应附件。然后再创建三个正式运营账号。

## 导入历史表格

导入命令在运行时读取你给出的路径，不会把表格或导入结果写进仓库。

```bash
python3 import_history.py \
  --old /path/to/旧表.xlsx \
  --new /path/to/新表.xlsx \
  --report /tmp/import-report.json
```

Windows 的 cmd 窗口里写在一行，路径带空格时加引号：

```bat
python import_history.py --old "D:\表格\旧表.xlsx" --new "D:\表格\新表.xlsx" --report "D:\表格\import-report.json"
```

只导入能对应成「一条需求一张单、一家供应商一行报价」，或能对应成异常订单、电商问题点，并且日期和报价可以可靠保存的记录。示例行、范围外的分页、报价夹有文字、日期缺少年份的记录会跳过。同一命令可以再跑，已导入的记录不会重复写入。

导入后重启服务，即可在页面上看到这些记录。

## 数据位置

均在应用目录下：

| 内容 | 路径 |
| --- | --- |
| 业务数据 | `data/xunjia.db`（SQLite 文件） |
| 清单附件 | `data/attachments/<需求单号>/` |
| 附件记录 | 需求单只保存文件名和存储位置 |
| 初始密码文件 | `data/initial-passwords.txt`（仅在创建账号时生成，保存后删除） |
| 进程号文件 | `data/server.pid`（启动脚本写入，停止脚本删除） |
| 服务日志 | `data/server.log`（启动脚本启动的服务的输出，UTF-8） |

增参清单的附件按需求单号分目录存放。任意已登录运营人员都可以下载，与上传人、上传时使用的浏览器无关。

进程号文件、日志、数据文件和附件都不会被提交到仓库。

## 备份

先停止服务，再复制整个 `data` 目录。停止服务是备份前的一步：运行中复制，可能只复制到写了一半的数据。

Linux：

```bash
./stop.sh
cp -a data "data-backup-$(date +%Y%m%d-%H%M%S)"
./start.sh
```

Windows 的 cmd 窗口，目录名里的日期自己填：

```bat
stop.bat
xcopy data data-backup-20261224 /E /I /H
start.bat
```

恢复时先停止服务，把备份目录拷回应用目录下的 `data`，再启动服务。

运行中如需热备份，可同时复制 `data/xunjia.db`、同目录下的 `xunjia.db-wal` / `xunjia.db-shm`（如存在）以及 `data/attachments/`。

## 说明

- 专区从清单中选择，输入名称可以搜索。
- 数量、金额和报价只能填数字。金额在页面上以「元」标出。
- 日期控件精确到小时和分钟。历史上只有日期的记录保持原日期，不补时间。
- 仅业务类型为「增参清单」的需求可以上传、查看和下载清单附件。
