# 部署规范（学生版）

> 放到你项目仓库的根目录，文件名 `DEPLOY.md`。
> 平台只会部署**符合本规范**的项目；不满足的项目会在预检阶段被拒绝，并给出具体原因。

---

## 1. 适用范围

- Python 3.12 + Flask
- 公开的 GitHub 仓库
- 一个仓库 = 一个项目 = 一个子域名

不支持：Node / Java / PHP、MySQL / Redis、Docker、需要系统级依赖（apt 安装）的项目。

---

## 2. 必须满足的目录结构

```
your-repo/
├── app.py              # 必须有，且暴露 Flask 实例 app
├── requirements.txt    # 必须有，pip 能装上
├── templates/          # HTML 模板
├── static/             # CSS / JS / 图片
└── data/               # 可选，运行时数据（不会被部署覆盖）
```

`data/` 可以不存在，平台会在首次启动时创建。除此之外不要依赖其他固定路径。

---

## 3. 硬性要求（逐条校验）

### 3.1 app.py 暴露 `app`

```python
from flask import Flask

app = Flask(__name__)

@app.route("/healthz")
def healthz():
    return "ok"

# 不要写 app.run()：线上由 gunicorn 启动
```

平台启动命令固定为：

```
gunicorn -b 127.0.0.1:$PORT app:app
```

所以：

- 变量名必须是 `app`，模块名必须是 `app.py`
- 不要写 `app.run()`，不要自己监听端口
- 不要读 `PORT` 环境变量去 bind，端口由平台决定

### 3.2 提供 `/healthz`

返回 200 和任意内容。平台用它判断启动是否成功，没有这个路由会部署失败。

### 3.3 依赖必须能装上

- `requirements.txt` 里写**固定版本**，例如 `flask==3.0.3`
- 不要引入需要编译系统库的包（如 `mysqlclient`、`pandas` 的重型依赖请谨慎）
- 装依赖最多 3 分钟，超时视为失败

### 3.4 数据只写 `data/`

```python
import os, json, pathlib

DATA_DIR = pathlib.Path(os.environ.get("DATA_DIR", "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB = DATA_DIR / "database.json"
```

- **不要**把数据写在项目根目录或 `static/` 里
- **不要**提交 `database.json`、`uploads/` 等运行时数据到 Git
- 部署时会换掉整个代码目录，但 `data/` 会保留

### 3.5 上传文件放 `data/uploads/`

不要写到 `/tmp`（每次部署可能清理），也不要写到项目目录。

### 3.6 不要执行外部命令

- 仓库里的任何 `.sh` 都不会被执行
- 代码里不要 `os.system` / `subprocess` 去启动服务、装包、改系统配置

### 3.7 日志输出到 stdout

```python
print("something happened")
```

不要自己写日志文件。平台用 `journalctl` 收集输出，页面上能看到。

### 3.8 不要硬编码域名和端口

- 页面跳转用相对路径或 `url_for`
- 需要绝对地址时用 `request.host_url`
- 不要写死 `http://127.0.0.1:5000` 或 `https://xxx.culiubj.cn`

---

## 4. 提交前自检清单

- [ ] 根目录有 `app.py`，里面有 `app = Flask(__name__)`
- [ ] 根目录有 `requirements.txt`，版本固定
- [ ] 有 `/healthz` 路由
- [ ] 数据文件写在 `DATA_DIR`，不是项目根目录
- [ ] `.gitignore` 排除了 `venv/`、`__pycache__/`、`database.json`、`data/uploads/`、`.env`
- [ ] 没有 `.sh` 脚本、没有 `app.run()`、没有硬编码端口
- [ ] 本地 `pip install -r requirements.txt` 能成功
- [ ] 本地 `gunicorn -b 127.0.0.1:8000 app:app` 能起来，访问 `/healthz` 返回 ok
- [ ] 仓库是 public

---

## 5. 部署时会检查什么

平台在切换线上版本之前会依次检查，任何一步失败都不会影响正在运行的旧版本：

1. 仓库存在且为 public，分支可访问
2. 根目录存在 `app.py` 和 `requirements.txt`
3. `app.py` 语法可编译
4. 在临时虚拟环境中安装依赖成功
5. `app:app` 可导入（能捕获启动时的语法/依赖错误）
6. 用随机端口启动 gunicorn，访问 `/healthz` 返回 200
7. 通过后才切换软链、重启服务、签发证书

---

## 6. 常见失败原因

| 现象 | 原因 |
|---|---|
| 部署失败：找不到 app | `app.py` 不在根目录，或变量不叫 `app` |
| 部署失败：/healthz 无响应 | 没写这个路由，或启动时报错 |
| 部署失败：依赖安装超时 | 依赖太重，或写了 `-r` 嵌套文件 |
| 部署后数据没了 | 把数据写在了项目目录而不是 `DATA_DIR` |
| 页面 502 | 应用启动崩溃，看部署日志里的 traceback |
| 页面样式丢失 | 静态文件没放在 `static/`，或用了绝对路径 |

---

## 7. 需要平台特殊处理

如果你的项目确实需要额外能力（定时任务、更大的内存、外部数据库），在提交时说明，不要自己想办法绕过规范。
