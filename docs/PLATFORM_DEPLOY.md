# 门户部署方案：showcase → 阿里云

> 本文记录 2026-12-11 讨论确认的结论与执行步骤。
> 状态：**方案已确认，尚未执行**。线上代码与数据未做任何改动。

---

## 0. 三件事的顺序

1. **数据路径隔离**：把线上数据（JSON 数据库 + 上传图片）移出代码目录，代码更新永不触碰。
2. **GitHub 仓库**：新建 `showcase` 仓库并同步代码（仅供协作与版本管理，门户自身不走平台部署引擎）。
3. **部署上线**：前两步完成后，把本机代码部署到阿里云，重启服务并验收。

---

## 1. 线上现状（2026-12-11 检查结果）

| 项 | 实际情况 |
|---|---|
| 服务器 | `101.200.125.119`，root 免密登录（SSH 公钥），Python 3.12.3 |
| 代码目录 | `/var/www/showcase`，**不是 git 仓库**，代码停留在 11 月 13 日版本 |
| 门户服务 | `showcase.service`：gunicorn `127.0.0.1:5020`（1 worker / 8 threads），用户 `www-data`，`SECRET_KEY` 由环境变量注入 |
| 部署 worker | `showcase-deploy-worker.service`：以 root 运行 `/var/www/showcase/deploy_worker.py` |
| 反向代理 | nginx 站点 `showcase`：`culiubj.cn`，`/static/` alias 到代码目录，`/` 反代 5020，证书由 certbot 自动续期 |
| 生产数据 | `/var/www/showcase/data`：7 个账号、7 个项目、22 条部署记录、settings；**与代码混在同一目录** |
| 上传文件 | `/var/www/showcase/static/uploads`：4 个文件（3 张封面 + 1 张 png），被 3 个项目引用 |
| 依赖 | venv：Flask 3.1.3、gunicorn 27.0.0 |
| 学生项目 | `/srv/showcase-apps/<slug>/`（部署引擎管理），与门户数据是两套边界，本次不动 |
| 已有备份目录 | `/root/deploy_backup` |

### 数据规模（迁移前需记录，迁移后核对）

| 文件 | 条数 |
|---|---|
| `users.json` | 7 |
| `projects.json` | 7 |
| `deployments.json` | 22 |
| `messages.json` | 0（文件不存在时首次写入自动创建） |
| `settings.json` | 1 |

---

## 2. 目标架构：代码与数据彻底分离

```
/var/www/showcase/                ← 代码目录，部署时整体覆盖
├── app.py
├── deploy_engine.py
├── deploy_worker.py
├── templates/
├── static/
│   ├── app.js
│   └── style.css
└── venv/

/srv/showcase/data/               ← 唯一数据目录，部署永不触碰
├── users.json
├── projects.json
├── deployments.json
├── messages.json
├── settings.json
├── .deployments.lock
└── uploads/                      ← 封面等上传文件
```

原则：

- 数据库 JSON 与上传文件**都放在 `/srv/showcase/data` 下**，代码目录只放可替换代码。
- 所有数据路径由环境变量控制，不依赖当前工作目录。
- 备份只需打包 `/srv/showcase/data` 一个目录。

---

## 3. 代码改造清单

### 3.1 `app.py`

```python
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
```

- 默认值保持 `BASE_DIR/data`，本机开发无需设置环境变量。
- 上传文件写入 `DATA_DIR/uploads`，读取仍通过 `/static/uploads/<name>`（由 nginx 转发到数据目录）。

### 3.2 `deploy_engine.py`

```python
APP_ROOT = pathlib.Path(os.environ.get("SHOWCASE_ROOT", "/var/www/showcase"))
DATA_DIR = pathlib.Path(os.environ.get("DATA_DIR", APP_ROOT / "data"))
```

worker 用它读写 `deployments.json` 与锁文件，必须与 Web 进程指向同一个目录。

### 3.3 本机数据目录同步调整

把 `showcase/static/uploads/demo-*.png` 移到 `showcase/data/uploads/`，`projects.json` 里 `cover` 字段不用改（仍是 `uploads/xxx.png`）。

---

## 4. 一次性迁移步骤（线上）

> 执行前先确认：门户当前没有正在进行的部署任务（`deployments.json` 中没有 `running` 状态）。

### 4.1 备份

```bash
TS=$(date +%Y%m%d%H%M%S)
mkdir -p /root/deploy_backup
tar -czf /root/deploy_backup/showcase-before-separation-$TS.tar.gz \
    -C /var/www showcase/data showcase/static/uploads \
    showcase/app.py showcase/deploy_engine.py showcase/deploy_worker.py
```

### 4.2 建目录并迁移数据

```bash
mkdir -p /srv/showcase/data/uploads
mv /var/www/showcase/data/*.json /srv/showcase/data/
mv /var/www/showcase/data/.deployments.lock /srv/showcase/data/ 2>/dev/null || true
mv /var/www/showcase/static/uploads/* /srv/showcase/data/uploads/
chown -R www-data:www-data /srv/showcase/data
chmod 750 /srv/showcase/data
```

### 4.3 服务配置

`/etc/systemd/system/showcase.service` 增加：

```ini
Environment=DATA_DIR=/srv/showcase/data
```

`/etc/systemd/system/showcase-deploy-worker.service` 同样增加：

```ini
Environment=DATA_DIR=/srv/showcase/data
```

### 4.4 nginx

在 `location /static/` **之前**插入（更精确的前缀优先匹配）：

```nginx
location /static/uploads/ {
    alias /srv/showcase/data/uploads/;
    expires 7d;
    access_log off;
}
```

执行 `nginx -t && systemctl reload nginx`。

### 4.5 重启与验证

```bash
systemctl daemon-reload
systemctl restart showcase.service showcase-deploy-worker.service
curl -I https://culiubj.cn
```

---

## 5. 部署（同步代码）

### 5.1 同步规则

只传代码，硬性排除：

```
data/
static/uploads/
venv/
__pycache__/
.env
.DS_Store
```

建议用 rsync（`--delete` 仅针对代码文件，排除项不参与删除）：

```bash
rsync -avz --delete \
  --exclude 'data/' --exclude 'static/uploads/' \
  --exclude 'venv/' --exclude '__pycache__/' --exclude '.git/' \
  ./ root@101.200.125.119:/var/www/showcase/
```

### 5.2 重启与验收

```bash
ssh root@101.200.125.119 'chown -R www-data:www-data /var/www/showcase && \
  systemctl restart showcase.service && systemctl restart showcase-deploy-worker.service'
```

验收清单：

- [ ] `https://culiubj.cn` 返回 200，证书正常
- [ ] 首页 6 宫格按推荐位显示，空槽留空
- [ ] 最新更新 3 条，全部作品分页正常
- [ ] 项目详情封面正常（证明 uploads 迁移成功）
- [ ] 登录 `admin` 成功，「我的」页可改昵称与密码
- [ ] 管理台三个 tab 正常：项目排序、账号列表（昵称 / ID）、推荐位
- [ ] 非 `online` 项目匿名访问返回 404，作者与管理员可访问
- [ ] 点赞、留言正常
- [ ] `journalctl -u showcase.service -n 50` 无 500
- [ ] `users.json` 7 条、`projects.json` 7 条、`deployments.json` 22 条（与迁移前一致）

---

## 6. 回滚

- 代码回滚：从 `/root/deploy_backup/` 解包旧代码到 `/var/www/showcase`，重启两个服务。
- 数据回滚：解包 `showcase-before-separation-*.tar.gz` 中的 `data` 与 `static/uploads`，放回原位置，并临时移除 systemd 的 `DATA_DIR` 与 nginx 的 `/static/uploads/` 规则。
- 数据与代码可独立回滚，互不影响。

---

## 7. 已知风险与注意事项

1. **本地演示数据绝不能上传**：本机 `data/` 是演示数据（5 账号 / 16 项目），线上是真实数据（7 账号 / 7 项目）。同步时排除 `data/` 与 `static/uploads/`。
2. **推荐位重复**：线上 `hanzi` 与 `wall` 的 `featured_rank` 都是 1。首页宫格按 rank 1–6 各占一格，重复会导致其中一项目不显示。需在管理台把 `wall` 改为其它槽位或清 0（**改生产数据，需单独确认**）。
3. **`approved` 不再公开**：新版只有 `online` 对外可见。线上目前没有 `approved` 项目（7 个项目中 6 个 online、1 个 failed），影响为零，但后续审核通过的仍需管理员手动「上线」。
4. **部署成功不会自动置为 online**：目前没有该逻辑，需管理员在后台点「上线」。
5. **代码版本差异**：线上代码停在 11 月 13 日，本次为整份覆盖（数据除外），覆盖前已打包备份。
6. **SSH 权限**：本次使用本机 `~/.ssh/id_ed25519`（`46208273@qq.com`，无口令）以 root 登录。部署验收完成后建议撤销该公钥，并验证登录被拒绝：
   ```bash
   sed -i '/46208273@qq.com/d' ~/.ssh/authorized_keys
   ```

---

## 8. GitHub 仓库

- 仓库名：`showcase`，建议 Private，加协作者协作。
- 本机目录：`/Users/maximuz/workspace/showcase`（已从 `VibeCoding/showcase` 移出，独立成仓库）。
- 已排除：`data/`、`static/uploads/`、`design/`、`covers/`、`__pycache__/`、`venv/`。
- 首次提交已完成（24 个文件 + 本文件）。
- 推送：

```bash
cd /Users/maximuz/workspace/showcase
git remote add origin git@github.com:<owner>/showcase.git
git push -u origin main
```

- 注意：门户自身**不走**平台的部署引擎，仓库可以私有，也不需要 `/healthz`。

---

## 9. 待办清单

- [ ] 本机数据目录调整（`static/uploads` → `data/uploads`）
- [ ] `app.py` 支持 `DATA_DIR` 环境变量、`UPLOAD_DIR` 指向 `DATA_DIR/uploads`
- [ ] `deploy_engine.py` 支持 `DATA_DIR` 环境变量
- [ ] 本机跑通上述改动
- [ ] GitHub 建 `showcase` 仓库并推送
- [ ] 线上备份并迁移数据到 `/srv/showcase/data`
- [ ] 修改 systemd 两个 unit 与 nginx 配置
- [ ] 部署代码、重启、按第 5.2 节验收
- [ ] 处理推荐位重复（待确认）
- [ ] 撤销部署用的 SSH 公钥
