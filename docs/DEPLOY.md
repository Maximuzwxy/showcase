# 门户部署说明（showcase → 阿里云）

> 本文只讲**这个仓库自己**怎么部署到线上：代码与数据隔离、备份、上线、回滚。
> 学生把项目部署到本平台所需的规范，不在本文范围。

---

## 1. 线上环境

| 项 | 实际情况 |
|---|---|
| 域名 | `https://culiubj.cn` |
| 服务器 | `101.200.125.119`，root 通过 SSH 公钥登录 |
| 代码目录 | `/var/www/showcase`（可整体替换） |
| 门户服务 | `showcase.service`：gunicorn `127.0.0.1:5020`，用户 `www-data` |
| 部署 worker | `showcase-deploy-worker.service`：以 root 运行 `deploy_worker.py` |
| 反向代理 | nginx 站点 `showcase`，TLS 由 certbot 自动续期 |
| 数据目录 | `/srv/showcase/data`（JSON + `uploads/`，**不在代码目录内**） |
| 备份目录 | `/root/deploy_backup` |

当前线上代码不是 git 仓库，更新方式是本地 rsync 覆盖代码目录；数据和上传文件独立于代码目录，不受覆盖影响。

---

## 2. 代码与数据隔离

原则：**代码目录随时可以被整体替换，数据一个字节都不能丢**。

```
/var/www/showcase/            ← 代码（部署时覆盖）
├── app.py
├── deploy_engine.py
├── deploy_worker.py
├── templates/
├── static/                   ← 只有 app.js、style.css
└── venv/

/srv/showcase/data/           ← 数据（部署永不触碰）
├── users.json
├── projects.json
├── deployments.json
├── messages.json
├── settings.json
├── .deployments.lock
└── uploads/                  ← 封面等上传文件
```

对应代码约定：

```python
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
```

- `app.py` 与 `deploy_engine.py` 都从 `DATA_DIR` 环境变量取数据目录，默认回落 `BASE_DIR/data`（本机开发无需配置）。
- 两个 systemd unit 都注入 `Environment=DATA_DIR=/srv/showcase/data`。
- nginx 用 `/static/uploads/` 把上传文件转发到数据目录，页面里 `cover` 仍写 `uploads/xxx.jpg`。

---

## 3. 本机开发

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py          # http://127.0.0.1:5000
```

`data/` 与 `static/uploads/` 不入库，首次启动 `data/` 为空时会自动生成种子数据（`admin/admin123`、`student/student123`）。

---

## 4. 首次迁移（把数据移出代码目录）

> 只做一次。执行前确认没有正在进行的部署任务。

```bash
# 1) 备份
TS=$(date +%Y%m%d%H%M%S)
mkdir -p /root/deploy_backup
tar -czf /root/deploy_backup/showcase-before-separation-$TS.tar.gz \
    -C /var/www showcase/data showcase/static/uploads \
    showcase/app.py showcase/deploy_engine.py showcase/deploy_worker.py

# 2) 建数据目录并迁移
mkdir -p /srv/showcase/data/uploads
mv /var/www/showcase/data/*.json /srv/showcase/data/
mv /var/www/showcase/static/uploads/* /srv/showcase/data/uploads/
chown -R www-data:www-data /srv/showcase/data
chmod 750 /srv/showcase/data
```

systemd 两个 unit 增加 `Environment=DATA_DIR=/srv/showcase/data`；nginx 在 `/static/` 之前插入：

```nginx
location /static/uploads/ {
    alias /srv/showcase/data/uploads/;
    expires 7d;
    access_log off;
}
```

然后 `nginx -t && systemctl reload nginx && systemctl daemon-reload && systemctl restart showcase.service showcase-deploy-worker.service`。

---

## 5. 日常更新

只传代码，硬性排除数据、上传、虚拟环境：

```bash
rsync -avz --delete \
  --exclude 'data/' --exclude 'static/uploads/' \
  --exclude 'venv/' --exclude '__pycache__/' \
  --exclude '.git/' --exclude '.env' \
  ./ root@101.200.125.119:/var/www/showcase/

ssh root@101.200.125.119 'chown -R www-data:www-data /var/www/showcase && \
  systemctl restart showcase.service && systemctl restart showcase-deploy-worker.service'
```

---

## 6. 上线验收

- [ ] `https://culiubj.cn` 200，证书正常
- [ ] 首页 6 宫格按推荐位显示，空槽留空
- [ ] 最新更新、全部作品、搜索正常
- [ ] 项目详情封面正常（证明 uploads 在数据目录且可访问）
- [ ] 登录 admin，「我的」页可改昵称、改密码
- [ ] 管理台项目排序、账号列表、推荐位正常
- [ ] 非 `online` 项目匿名 404，作者与管理员可访问
- [ ] 点赞、留言正常
- [ ] `journalctl -u showcase.service -n 50` 无 500
- [ ] 数据条数与迁移前一致（账号 / 项目 / 部署记录）

---

## 7. 备份与回滚

- 备份：打包 `/srv/showcase/data`（数据库 + 上传文件）即可，建议更新前执行一次。
- 代码回滚：从 `/root/deploy_backup` 解包旧代码到 `/var/www/showcase`，重启两个服务。
- 数据回滚：解包备份里的 `data/`、`static/uploads/` 放回原位置（仅限迁移前的老布局），代码回滚与数据回滚互不影响。

---

## 8. 注意事项

1. **本机数据不能上传**：本机 `data/` 是演示数据（5 账号 / 16 项目），线上是真实数据（7 账号 / 7 项目）。
2. **推荐位不能重复**：`featured_rank` 在 1–6 之间唯一；重复会导致首页宫格少显示一个。
3. **只有 `online` 对外可见**：`pending` / `approved` / `failed` / `offline` 仅作者与管理员可见。
4. **部署成功不会自动上线**：需管理员在后台点「上线」。
5. **SSH 权限**：部署用的公钥（`46208273@qq.com`）验收后建议撤销。
