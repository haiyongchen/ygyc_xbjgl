# 阳光优采询价增品业务管理

运营人员使用的询价、议价、增品、异常订单和电商问题点登记系统。一条需求一张单，供应商报价一家一行。

业务记录保存在服务器 SQLite 文件中，增参清单附件保存在服务器目录中。

## 启动

需要 Python 3.10 或以上。应用本身只用标准库。

第一次部署先创建运营账号。Linux：

```bash
python3 manage_users.py ensure-operators
./start.sh
```

Windows（cmd 窗口，Python 命令一般是 `python`）：

```bat
python manage_users.py ensure-operators
start.bat
```

浏览器打开 http://127.0.0.1:8082/xbjgl/

`start.bat` 和 `start.sh` 在后台启动服务，关掉命令窗口服务仍在运行。`stop.bat` 和 `stop.sh` 停止它。Windows 上两个脚本都可以直接双击。也可以用 `python server.py` 在当前窗口里启动，按 Ctrl+C 停止。启动后窗口会打印带路径的完整地址。

默认端口是 8082，默认路径是 `/xbjgl`。用环境变量 `PORT` 可以换端口，用 `BASE_PATH` 可以换路径。`BASE_PATH` 为空或 `/` 时，页面仍在根路径。端口已被其他程序占用时服务不会启动，并提示换一个端口。Windows 上先查端口是否空闲：

```bat
netstat -ano | findstr LISTENING | findstr :8082
```

没有任何输出就是空闲。查占用程序、换端口的方法见 [DEPLOY.md](DEPLOY.md)。

`ensure-operators` 会在账号不存在时创建吴宇飞、朱晓野、张琪瑶，并把初始密码写到本机 `data/initial-passwords.txt`。记录后删除该文件。重设密码：

```bash
python3 manage_users.py set-password wuyufei
```

密码从终端输入，不会写进仓库。

更新代码、清理、导入、数据路径和备份方法见 [DEPLOY.md](DEPLOY.md)。更新代码和备份 `data` 之前都要先停止服务。

## 账号

- 运营-吴宇飞：`wuyufei`
- 运营-朱晓野：`zhuxiaoye`
- 运营-张琪瑶：`zhangqiyao`

## 数据位置

- 业务数据：`data/xunjia.db`
- 清单附件：`data/attachments/<需求单号>/`
- 后台运行时的进程号和日志：`data/server.pid`、`data/server.log`
