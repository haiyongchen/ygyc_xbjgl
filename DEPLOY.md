# 部署说明

阳光优采询价增品业务管理是单机应用。一台服务器上启动一个 Python 进程即可，不需要单独安装数据库服务。

## 环境

- Python 3.10 或以上。启动应用使用标准库。
- 可写的应用目录，用于保存数据文件和附件。
- 导入历史表格不需要把表格放进仓库。运行导入命令时再给出文件路径。

## 启动

在应用目录执行：

```bash
python3 manage_users.py ensure-operators
python3 server.py
```

或：

```bash
chmod +x start.sh
./start.sh
```

`start.sh` 只启动服务。第一次部署前先执行 `ensure-operators`。

默认监听 `0.0.0.0:8080`。可用环境变量改地址和端口：

```bash
HOST=0.0.0.0 PORT=8080 python3 server.py
```

浏览器打开 `http://服务器地址:8080`。

首次启动会创建数据文件和附件目录，不会写入演示账号或演示业务数据。服务重启也不会把已清除的演示数据写回来。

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

按提示输入新密码。也可以把新密码从标准输入传入。密码只以哈希保存在 `data/xunjia.db`。

登录后页面会显示当前操作人。新登记和处理都记在当前登录人名下。列表可切换「全部记录」和「只看我的」。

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

增参清单的附件按需求单号分目录存放。任意已登录运营人员都可以下载，与上传人、上传时使用的浏览器无关。

## 备份

先停止服务，再复制整个 `data` 目录：

```bash
# 停止服务后
cp -a data "data-backup-$(date +%Y%m%d-%H%M%S)"
```

恢复时把备份目录拷回应用目录下的 `data`，再启动服务。

运行中如需热备份，可同时复制 `data/xunjia.db`、同目录下的 `xunjia.db-wal` / `xunjia.db-shm`（如存在）以及 `data/attachments/`。

## 说明

- 专区从清单中选择，输入名称可以搜索。
- 数量、金额和报价只能填数字。金额在页面上以「元」标出。
- 日期控件精确到小时和分钟。历史上只有日期的记录保持原日期，不补时间。
- 仅业务类型为「增参清单」的需求可以上传、查看和下载清单附件。
