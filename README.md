# 阳光优采询价增品业务管理

运营人员使用的询价、议价、增品、异常订单和电商问题点登记系统。一条需求一张单，供应商报价一家一行。

业务记录保存在服务器 SQLite 文件中，增参清单附件保存在服务器目录中。

## 启动

需要 Python 3.10 或以上。应用本身只用标准库。

```bash
python3 manage_users.py ensure-operators
python3 server.py
```

浏览器打开 http://127.0.0.1:8080

`ensure-operators` 会在账号不存在时创建吴宇飞、朱晓野、张琪瑶，并把初始密码写到本机 `data/initial-passwords.txt`。记录后删除该文件。重设密码：

```bash
python3 manage_users.py set-password wuyufei
```

密码从终端输入，不会写进仓库。

详细部署、清理、导入、数据路径和备份方法见 [DEPLOY.md](DEPLOY.md)。

## 账号

- 运营-吴宇飞：`wuyufei`
- 运营-朱晓野：`zhuxiaoye`
- 运营-张琪瑶：`zhangqiyao`

## 数据位置

- 业务数据：`data/xunjia.db`
- 清单附件：`data/attachments/<需求单号>/`
