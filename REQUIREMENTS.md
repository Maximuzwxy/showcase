# 学生成果展示平台 · 需求与实现说明 v0.3

> 目录：`showcase/`　产品名：作品集 / PORTFOLIO（域名根站，线上为 culiubj.cn）
> 定位：一个负责「展示」和「发布」的门户。每个学生项目仍是独立应用、独立数据库、独立子域名，平台不介入项目内部的账号体系。
> 本版根据当前代码实现反向校准，与 v0.1 的出入以本文为准。

---

## 1. 角色与权限

| 角色 | 登录方式 | 能做什么 |
|---|---|---|
| 访客 | 不需要 | 看首页 6 宫格与最新 3 条、看全部作品（分页）、搜索、进项目详情、点赞、给开发者留言（以上都只含 `online` 项目） |
| 开发者 | 管理员分配的账号 | 新建项目、编辑已建项目、查看本项目的部署记录与日志、查看本项目收到的留言、修改自己的密码 |
| 管理员 | 内置账号 | 查看全部项目与部署、审核/下架/上线项目、配置 6 个推荐位、新建/停用/启用账号、重置密码、切换界面风格 |

约束：

- 开发者只能看到、编辑**自己名下**的项目；访问他人项目/部署返回 404。
- 管理员没有「我的项目」概念：顶栏不显示该入口，访问 `/dev` 与 `/dev/projects/new` 会跳回管理台；管理员通过管理台的项目详情查看所有项目。
- 平台不做统一账号（SSO）；项目子站各自注册。

---

## 2. 页面与路由

### 前台（无需登录）

| 路由 | 内容 |
|---|---|
| `/` | 6 宫格（严格对应推荐位 6 个槽，空槽留空，不用最新项目补齐）+「最新更新」固定 3 条 +「全部作品 →」 |
| `/?q=` | 搜索结果列表（匹配标题、简介、详细介绍、slug、作者昵称），命中为空时显示空状态 |
| `/projects` | 全部公开作品，每页 10 条，顶部一行「共 N 个作品」，底部分页；无搜索、无筛选 |
| `/p/<slug>` | 项目详情：封面 + 标题/简介/功能说明 + 作者/更新时间/浏览量 + 访问/点赞 + 更新记录 + 留言入口 |
| `/login` | 登录页，无演示账号提示 |
| `/account` | 我的：无标题无卡片，顶部一行小字当前 ID；下面昵称行（标签 + 输入框 + 保存）与修改密码区共用同一套对齐栅格（标签列 / 输入列 / 按钮列） |
| `POST /account/nickname` | 更新自己的昵称 |
| `POST /account/password` | 更新自己的密码 |

- 公开范围：只有 `status` 为 `online`（已上线）的项目对外可见、可用（搜索、列表、首页宫格、详情、点赞、留言）。
- `pending` / `approved` / `failed` / `offline` 的详情页仅作者本人与管理员可访问，其他人一律 404；公开列表与推荐位只包含 online。

### 开发者（需登录，角色 dev/admin）

| 路由 | 内容 |
|---|---|
| `/dev` | 我的项目列表：名称、状态、访问量、最近部署时间、留言数 |
| `/dev/projects/new` | 新建：标题、slug、简介、详细介绍、封面、仓库、分支 |
| `/dev/projects/<id>` | 开发视图：封面、状态、站点地址、编辑/访问/部署、仓库信息、部署进度、部署记录、收到的留言 |
| `/dev/projects/<id>/edit` | 编辑：标题、slug、简介、介绍、仓库、分支、封面；非 pending 状态 slug 锁定 |
| `/dev/deploy-kit.zip` | 下载部署包（`DEPLOY-KIT.md` + `check.py`），需登录 |
| `/deployments/<id>` | 部署详情：步骤状态、日志、项目信息 |

### 管理台（需登录，角色 admin）

| 路由 | 内容 |
|---|---|
| `/admin` | 直接跳转到 `/admin/projects`（不设概览页） |
| `/admin/projects` | 全部项目：项目名称、作者（昵称）、状态、浏览量、点赞数、操作；排序可选默认（最近更新）/作者/浏览量/点赞，列宽固定，分页保留排序与状态筛选 |
| `/admin/projects/<id>` | 项目信息 + 该项目部署列表 |
| `/admin/accounts` | 账号列表：页面上方是「新建账号」卡片（ID / 密码 / 昵称），下方是账号列表：昵称、ID、角色、状态、创建时间、操作 |
| `/admin/featured` | 6 个固定高度推荐槽，只显示槽位序号与项目名；有项目时给「移出」，空槽给「添加」 |
| `/admin/users` (POST) | 创建账号 |
| `/admin/projects/<id>/<action>` (POST) | approve / offline / online：`pending` 只能「通过」→ approved；`approved`、`offline` 可「上线」→ online；`online` 可「下架」→ offline |
| `/admin/featured/fill/<slot>` (POST) | 把选定项目填入指定推荐槽（会替换该槽原项目） |
| `/admin/featured/clear/<slot>` (POST) | 清空指定推荐槽 |

- 左侧栏只有「项目 / 账号 / 推荐位」三项，不放「返回作品集」，不吸顶（随页面滚动）。
- 管理员登录后顶栏只保留语言切换、风格 A/B、我的、退出；不再显示「管理后台」「修改密码」。
- 推荐位不再在下方放候选列表：点空槽「添加」弹出对话框，输入名称即时过滤匹配项目，点选即填入该槽；候选只列状态为 `online` 且尚未推荐的项目。

---

## 3. 首页与列表规则

- **宫格**：固定 6 个位置，严格对应后台推荐位的 6 个槽（按 `featured_rank` 1–6 落位）；没有推荐项目的槽留空，不用最新项目补齐。
- **最新更新**：严格按 `updated_at` 倒序取 3 条，允许与宫格重复。
- **全部作品**：按 `updated_at` 倒序，每页 10 条，序号跨页连续，越界页码自动回落到末页。
- 排序依据是项目 `updated_at`（新建、编辑、审核操作都会刷新）。

---

## 4. 详情页规则

- 封面统一 16:10，宫格、列表缩略图、详情大图保持一致比例。
- 元信息固定在信息区一行：`作者 · 更新于 · 浏览量`。
- **点赞**：游客可点，`POST /api/p/<id>/like`，计数写入 `projects.json`；仅用 localStorage 记录已赞状态，不做服务端/IP 去重（已确认）。
- **浏览**：同一会话只计一次（服务端按 session 去重）。
- **更新记录**：读取 `project.changelog`，格式 `[{version, date, notes}]`，无数据时整块不显示。
- **留言**：游客可匿名或留昵称提交（正文 ≤500、昵称 ≤30）；仅项目归属者和管理员可见留言内容。开发者入口出现在「我的项目」列表标签、开发视图底部、公开详情页底部三处。留言按时间倒序分页，每页 5 条，开发视图与公开详情页共用 `?mp=` 页码；不做频率限制（内容仅开发者可见）。
- 桌面端整页尽量一屏内（内容区高度 = 视口 − 顶栏），详情信息列内部滚动；手机端恢复整页滚动。

---

## 5. 视觉与主题

- 两套主题共用同一 DOM 与布局，仅样式不同：
  - **A / 应用商店**（默认）：圆角、柔和投影、浅色卡片。
  - **B / 新粗野**：2px 描边、硬投影、直角。
- 主题存 `localStorage`（`pf-theme`），页面加载前内联脚本设置 `html[data-theme]`，避免闪烁。
- 切换入口在顶栏语言切换（`EN`）右侧，单按钮在 `A` / `B` 间切换，点一下即换并持久化；仅管理员可见，游客与开发者不可见。
- 管理台左侧栏为无边框标签栏，只有项目/账号/推荐位，顶部不放「管理平台」小字，底部不放「返回作品集」。
- 中文为默认语言，可切英文；两套主题在 375 / 768 / 1440 均无横向溢出。

---

## 6. 数据模型（`data/`，按实体拆分，JSON 文件）

```
users.json        id, username(登录 ID), nickname(对外昵称，默认同 ID), password_hash, role(dev|admin), status(active|disabled), created_at
projects.json     id, owner_id, slug, title, summary, description, cover,
                  source(manual|github), repo_url, branch, url, status, featured_rank,
                  port, runner, last_commit, views, likes, changelog[], created_at, updated_at
deployments.json  id, project_id, status(queued|running|success|failed), progress, current,
                  logs[{time, level, key|text, params}], created_at, finished_at
messages.json     id, project_id, name, body, created_at
settings.json     站点级配置
```

- 状态取值：`pending`（待审核）、`approved`（已通过/待部署）、`online`（已上线）、`failed`（部署失败）、`offline`（已下架）。
- 流转：新建 → `pending`；管理员「通过」→ `approved`；管理员「上线」→ `online`；管理员「下架」→ `offline`；部署失败 → `failed`。部署成功目前不会自动置为 `online`，需管理员手动「上线」。
- 只有 `online` 对外公开；其余状态（含 `approved`）仅作者本人与管理员可见，`approved` 也不在前台出现。
- `source=manual` 表示历史项目人工部署：`repo_url` 为空，不提供平台部署。
- 封面上传仅接受 png/jpg/jpeg/webp/gif，存 `DATA_DIR/uploads`（本地 `data/uploads/`，线上 `/srv/showcase/data/uploads/`，由 nginx 直出）。

---

## 7. 部署约定（平台侧）

1. **仓库必须公开**，分支存在；根目录有 `app.py` 并暴露 Flask `app`（线上固定 `gunicorn app:app`）
2. 根目录有 `requirements.txt`；`gunicorn` 由平台安装，无需写进依赖
3. 必须提供 `GET /healthz`，返回 200；部署时 12 秒内必须响应，否则判定失败
4. 数据只能写 `DATA_DIR`（线上 `ProtectSystem=strict`，代码目录只读）；运行时数据不得提交到仓库
5. 仅 Python 3.12；单 worker 8 threads，内存上限 512M；仓库内 `.sh` 不执行
6. slug 规则 `^[a-z0-9-]{3,20}$`，保留字（www/api/admin/mail/demo/daniel/solar/social/static/login）不可用
7. 部署步骤：preflight → clone → install → smoke → nginx → tls → switch；切换后启动失败会自动回滚
8. 数据一律用 JSON 文件存储（`DATA_DIR` 下），平台不提供数据库服务；禁止 SQLite / MySQL / Postgres 及相应驱动

### 7.1 两段检查的分工

- **本地（`deploy-kit/`）**：项目方按 `DEPLOY-KIT.md` 改造代码，跑 `check.py` 自检。分「硬性」（不满足必失败）与「建议」（能部署但有风险）两级，只覆盖代码写法，不联网、不装依赖
- **线上（`deploy_worker.py` + `deploy_engine.py`）**：真正部署时才暴露环境问题——私有仓库、依赖安装失败、`/healthz` 无响应、内存超限、域名解析与证书签发

平台自身的部署与运维见 [DEPLOY.md](DEPLOY.md)。

---

## 8. 当前测试数据（保留，便于手工验收）

`data/` 内已写入一套演示数据（不再只有 2 条）：

- 16 个项目：12 个 `online`（对外公开）、2 个 `approved`（仅作者/管理员可见）、1 个部署失败、1 个已下架；覆盖有封面/无封面、有/无更新记录、长/短描述。
- 5 个账号：`admin/admin123`、`student/student123`、`maximuz`、`ethan/ethan123`、`luna/luna123`（已停用，用于验证停用提示）。
- 6 条部署记录（4 成功、1 失败带报错日志、1 排队中），12 条留言（演示用，条数随本地验收操作变动）。
- 10 张演示封面在 `DATA_DIR/uploads/demo-*.png`，均为 16:10。

> 这套数据仅用于本地验收；`data/` 已被 git 忽略，不会进入版本库，也不影响线上。

---

## 9. 本期明确不做

- 统一账号 / SSO
- 项目子站内部数据互通
- 多语言项目模板、Node/Java 支持
- 部署回滚、资源用量监控
- 留言审核、举报、删除、频率限制（内容仅开发者/管理员可读）
- 待审核项目的「访客视角」预览（审核通过前对外 404，开发者在后台也看不到公开呈现）

---

## 10. 已确认的决策（2026-12-10）

1. 待审核项目对外不可见（保持 404），不提供预览。
2. 点赞只用 localStorage 去重，不做服务端限制。
3. 留言不做频率限制；但列表需要分页（已做，5 条/页）。
4. 账号管理提供停用/启用；不提供删除账号。
5. 重置密码统一重置为 `1234567`，用户登录后可自行修改。
6. 管理员没有「我的项目」，登录后只有管理台。
7. 搜索覆盖标题、简介、详细介绍、slug 和作者名。
8. 审核不通过不写理由，只有「通过 / 下架」。

## 11. 已确认的决策（2026-12-11）

1. 只有 `online` 算「能用」：未上线的项目（含 `approved`）一律不对访客公开，只有作者本人与管理员可见。
2. 首页宫格固定 6 格，严格对应推荐位的 6 个槽；空槽留空占位，不再用最新项目补齐，后面的卡片也不前移。
3. 推荐位候选、填槽校验只接受 `online`；推荐项目状态掉到 approved/offline 后，对应槽位显示为空。
4. 管理台「上线」对所有非 online 且可发布的状态（approved / offline）开放，直接置为 `online`。

## 12. 已确认的决策（2026-12-11 续）

1. 代码与数据分离：运行时数据统一放 `DATA_DIR`（线上 `/srv/showcase/data`），封面由 nginx 从 `DATA_DIR/uploads` 直出；更新代码不触碰数据。
2. `deploy-kit/` 只保留 `check.py` + `DEPLOY-KIT.md`，定位为**本地合规自查**，不提供脚手架或 starter。
3. `check.py` 分「硬性 / 建议」两级：硬性对应引擎必然失败的项（`app.py`、`app` 实例、无顶层 `app.run`、`/healthz`、`requirements.txt`），建议项为数据与版本风险，不阻断提交。
4. 管理台账号页「新建账号」卡片移到账号列表上方。
5. 平台自身的部署与运维文档独立为根目录 `DEPLOY.md`。
