# 门户部署文档（showcase）

线上地址 <https://culiubj.cn>，阿里云服务器。
仓库 `git@github.com:Maximuzwxy/showcase.git`，分支 `main`。

本文只讲**门户自身**的部署与运维；学生项目的接入要求见 [deploy-kit/DEPLOY-KIT.md](deploy-kit/DEPLOY-KIT.md)。

## 1. 线上布局

| 内容 | 路径 | 说明 |
| --- | --- | --- |
| 代码 | `/var/www/showcase` | 本地用 rsync 推送的仓库内容（服务器上不跑 git），只含代码，不含运行时数据 |
| 虚拟环境 | `/var/www/showcase/venv` | Python 3.12.3 + gunicorn 27.0.0 |
| 运行时数据 | `/srv/showcase/data` | `DATA_DIR`，json 数据 + 上传文件 |
| 上传文件 | `/srv/showcase/data/uploads` | 封面图，由 nginx 直接提供 |
| 部署包 | `/srv/showcase/data/deploy-kit.zip` | 服务启动时自动生成，见第 4 节 |

代码和数据**必须分开**：代码目录会被整体替换，数据目录跨版本保留。数据丢了只能从备份恢复。

## 2. 进程与服务

- `showcase.service`：`www-data` 运行 gunicorn，绑定 `127.0.0.1:5020`，`--workers 1 --threads 8`；环境变量 `DATA_DIR`、`SECRET_KEY` 写在 unit 里
- `showcase-deploy-worker.service`：`root` 运行 `/usr/bin/python3 deploy_worker.py`，消费学生项目的部署队列；环境变量 `DATA_DIR`
- nginx 站点配置：`/etc/nginx/sites-enabled/showcase`
  - `/` → `127.0.0.1:5020`
  - `/static/` → `/var/www/showcase/static/`
  - `/static/uploads/` → `/srv/showcase/data/uploads/`
  - `client_max_body_size 4m`（封面上传上限）

学生项目部署在 `/srv/showcase-apps/<slug>`，端口从 6660 起，各有独立的 systemd 服务和 nginx 站点，与本门户互不影响。

## 3. 环境变量

| 变量 | 作用 | 注意事项 |
| --- | --- | --- |
| `DATA_DIR` | 运行时数据目录 | 线上由 unit 指定；不设时退回代码目录下的 `data/` |
| `SECRET_KEY` | 会话签名 | 线上固定写在 unit 中，不要提交到仓库；改了会导致所有人掉登录 |
| `PORT` | 仅本地 `python app.py` 使用 | 线上由 gunicorn 的 `--bind` 控制 |

## 4. deploy-kit.zip 的生成

`deploy-kit.zip` 是给项目方下载的部署包，内容是仓库里的 `deploy-kit/`：`DEPLOY-KIT.md`、`check.py`、`starter/`。

- 由 `app.py` 的 `build_deploy_kit()` 在**服务启动时**打包，写到 `DATA_DIR/deploy-kit.zip`
- **不需要手工上传**，也不进 git（位于 `data/` 下，已被 `.gitignore` 忽略）
- 改了 `deploy-kit/` 内容后：同步代码 → 重启 `showcase.service` → 包自动刷新
- 下载入口：`GET /dev/deploy-kit.zip`，需开发者或管理员登录

验证：

```bash
ssh root@<host> 'ls -l /srv/showcase/data/deploy-kit.zip && unzip -l /srv/showcase/data/deploy-kit.zip'
```

## 5. 发布步骤

1. 本地提交并推送到 `main`
2. 同步代码（先跑一遍 `--dry-run` 确认删除项）：

```bash
rsync -az --delete --dry-run \
  --exclude 'data/' --exclude 'static/uploads/' \
  --exclude 'venv/' --exclude '.venv/' --exclude '__pycache__/' \
  --exclude '.git/' --exclude 'design/' --exclude 'covers/' \
  ./ root@<host>:/var/www/showcase/
```

3. 去掉 `--dry-run` 正式同步
4. 检查属主：`www-data` 必须能读所有文件；`deploy_engine.py`、`deploy_worker.py` 保持 `root` 属主（它们会被 root 进程加载，不能让 web 用户改写）
5. 重启并验收：

```bash
systemctl restart showcase.service
systemctl is-active showcase.service
curl -s -o /dev/null -w '%{http_code}\n' https://culiubj.cn/
curl -s -o /dev/null -w '%{http_code}\n' https://culiubj.cn/projects
```

6. 只有改了 `deploy_worker.py` 才需要 `systemctl restart showcase-deploy-worker.service`

## 6. 备份与回滚

- 每次改动前先备份：代码目录、`/srv/showcase/data`、`/etc/nginx/sites-enabled/showcase`、两个 unit 文件
- 备份放在 `/root/deploy_backup/`，命名带时间戳
- 回滚 = 恢复代码 + 恢复数据 + `systemctl restart showcase.service`

## 7. 常见坑

- **改模板必须重启服务**：gunicorn 会缓存编译后的 Jinja 模板；只改 `static/` 不需要重启（nginx 直出）
- **封面图 404**：先查 nginx 的 `/static/uploads/` alias 是否指向 `/srv/showcase/data/uploads/`，再查目录权限
- **`data/` 和 `static/uploads/` 不要提交 git**：代码目录会被整体替换，数据一旦混进去就会跟着丢
