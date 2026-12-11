#!/usr/bin/env python3
"""部署前自检：python check.py [项目目录]

只做静态检查，不联网、不安装依赖，几秒出结果。

判断依据是平台真实的部署流程（deploy_engine.py）：
  clone → pip install -r requirements.txt → pip install gunicorn
  → gunicorn app:app 起实例，12 秒内 /healthz 必须返回 200
  → systemd 以 ProtectSystem=strict 运行，只有 DATA_DIR 可写，内存上限 512M
  → 数据只支持 JSON，禁止 SQLite / SQLAlchemy / 任何数据库驱动

✗ 硬性项：不满足会导致部署失败，必须修复
⚠ 建议项：能部署，但有丢数据或后续失效的风险，不阻断提交
"""
import re
import sys
from pathlib import Path

SKIP_DIRS = {".venv", "venv", "__pycache__", ".git", "node_modules"}
HARD_RULES = []
WARN_RULES = []


def hard(title):
    def wrapper(fn):
        HARD_RULES.append((title, fn))
        return fn
    return wrapper


def warn(title):
    def wrapper(fn):
        WARN_RULES.append((title, fn))
        return fn
    return wrapper


def py_files(root):
    for path in root.rglob("*.py"):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.resolve() == Path(__file__).resolve():
            continue
        yield path


def code_lines(path):
    """去掉空行与整行注释，避免只写在注释里也算数"""
    for idx, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
        if line.strip() and not line.strip().startswith("#"):
            yield idx, line


# ---------- 硬性项：不满足就部署失败 ----------

@hard("根目录存在 app.py")
def check_app_file(root):
    if not (root / "app.py").is_file():
        return False, "根目录没有 app.py，线上固定用 gunicorn app:app 启动"
    return True, "app.py"


@hard("app.py 暴露名为 app 的 Flask 实例")
def check_app_object(root):
    path = root / "app.py"
    if not path.is_file():
        return False, "缺少 app.py"
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not re.search(r"^\s*app\s*=\s*Flask\(", text, re.M):
        return False, "未找到 app = Flask(...)，gunicorn 无法启动"
    return True, "app = Flask(...)"


@hard("没有在模块顶层启动服务器")
def check_no_toplevel_run(root):
    hits = []
    for path in py_files(root):
        for idx, line in code_lines(path):
            if re.match(r"^[A-Za-z_][\w.]*\.run\(", line) or line.startswith("app.run("):
                hits.append(f"{path.relative_to(root)}:{idx}")
    if hits:
        return False, ("模块顶层调用了 app.run()，gunicorn 导入时会卡住：" + "、".join(hits[:3])
                       + "；放进 if __name__ == \"__main__\": 里即可")
    return True, "无模块顶层 app.run()"


@hard("提供 /healthz 健康检查")
def check_healthz(root):
    for path in py_files(root):
        for _, line in code_lines(path):
            if "/healthz" in line:
                return True, f"/healthz（{path.relative_to(root)}）"
    return False, "未找到 /healthz 路由：部署会因健康检查超时（12 秒）失败"


@hard("存在 requirements.txt")
def check_requirements_exists(root):
    path = root / "requirements.txt"
    if not path.is_file():
        return False, "缺少 requirements.txt：线上只自动安装 gunicorn，应用依赖会缺失"
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return False, "requirements.txt 是空的：线上只自动安装 gunicorn，应用依赖会缺失"
    return True, f"{len(lines)} 项依赖"


DB_IMPORTS = [
    (r"^\s*(import|from)\s+sqlite3\b", "sqlite3"),
    (r"^\s*(import|from)\s+sqlalchemy\b", "sqlalchemy"),
    (r"^\s*(import|from)\s+flask_sqlalchemy\b", "flask_sqlalchemy"),
    (r"^\s*(import|from)\s+pymysql\b", "pymysql"),
    (r"^\s*(import|from)\s+MySQLdb\b", "MySQLdb"),
    (r"^\s*(import|from)\s+psycopg2?\b", "psycopg2"),
    (r"^\s*(import|from)\s+pymongo\b", "pymongo"),
]
DB_PACKAGES = ("sqlalchemy", "pymysql", "mysqlclient", "psycopg", "pymongo", "sqlite")
WRITE_MARKERS = ("open(", ".save(", "write_text", "write_bytes", ".write(",
                 "makedirs", "mkdir(", "shutil.copy", "os.remove", "unlink(")


@hard("没有使用数据库驱动")
def check_no_db_drivers(root):
    hits = []
    for path in py_files(root):
        for idx, line in code_lines(path):
            for pattern, name in DB_IMPORTS:
                if re.match(pattern, line):
                    hits.append(f"{path.relative_to(root)}:{idx} 使用了 {name}")
    req = root / "requirements.txt"
    if req.is_file():
        for num, line in enumerate(req.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            low = line.strip().lower()
            if low and not low.startswith("#") and any(pkg in low for pkg in DB_PACKAGES):
                hits.append(f"requirements.txt:{num} 依赖 {line.strip()}")
    if hits:
        return False, ("平台只支持 JSON 存储，改用 JSON 文件读写："
                       + "；".join(hits[:3]))
    return True, "未使用数据库驱动"


@hard("仓库里没有数据库文件")
def check_no_db_files(root):
    bad = []
    for path in root.rglob("*"):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.is_file() and path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
            bad.append(str(path.relative_to(root)))
    if bad:
        return False, "仓库里有数据库文件（平台只支持 JSON）：" + "、".join(bad[:3])
    return True, "无 .db / .sqlite 文件"


@hard("没有往 static/ 写文件")
def check_no_static_write(root):
    hits = []
    for path in py_files(root):
        for idx, line in code_lines(path):
            if "static" not in line:
                continue
            if "UPLOAD" in line.upper() or any(m in line for m in WRITE_MARKERS):
                hits.append(f"{path.relative_to(root)}:{idx} {line.strip()[:60]}")
    if hits:
        return False, ("运行中上传的文件不能写 static/（部署后被替换、且目录只读），"
                       "改写到 DATA_DIR/uploads：\n        " + "\n        ".join(hits[:3]))
    return True, "未往 static/ 写入"


# ---------- 建议项：能部署，但有风险 ----------

@warn("requirements.txt 依赖锁定版本")
def check_requirements_pinned(root):
    path = root / "requirements.txt"
    if not path.is_file():
        return True, "无 requirements.txt"
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.strip().startswith("#")]
    unpinned = [ln for ln in lines if "==" not in ln]
    if unpinned:
        return False, ("未锁定版本，换时间重装可能装到不兼容的新版本："
                       + "、".join(unpinned[:3]))
    return True, "均已锁定"


@warn("使用 DATA_DIR 存放数据")
def check_data_dir(root):
    for path in py_files(root):
        if "DATA_DIR" in path.read_text(encoding="utf-8", errors="ignore"):
            return True, "DATA_DIR"
    return False, "未使用 DATA_DIR：线上代码目录只读，写文件会报错或随部署丢失"


@warn("仓库里没有运行时数据文件")
def check_no_data_files(root):
    bad = [p.name for p in root.glob("*.json") if p.name not in {"package.json"}]
    if bad:
        return False, "提交了运行时数据（可能覆盖线上数据）：" + "、".join(bad[:3])
    return True, "未提交数据文件"


@warn("上传文件写到 DATA_DIR/uploads")
def check_upload_dir(root):
    texts = {p: p.read_text(encoding="utf-8", errors="ignore") for p in py_files(root)}
    if not any("request.files" in text for text in texts.values()):
        return True, "未发现文件上传"
    joined = "\n".join(texts.values())
    if "uploads" in joined and "DATA_DIR" in joined:
        return True, "uploads 位于 DATA_DIR"
    return False, "有文件上传，但未见 DATA_DIR/uploads：上传文件会随部署丢失"


@warn(".gitignore 忽略数据与虚拟环境")
def check_gitignore(root):
    path = root / ".gitignore"
    if not path.is_file():
        return False, "缺少 .gitignore，data/ 可能被提交"
    text = path.read_text(encoding="utf-8")
    missing = [k for k in ("data/", "__pycache__") if k not in text]
    if missing:
        return False, ".gitignore 缺少：" + "、".join(missing)
    return True, ".gitignore"


@warn("初始数据只在无数据时导入")
def check_seed_safe(root):
    seeds = root / "seeds"
    if not seeds.is_dir():
        return True, "未使用 seeds/"
    for path in py_files(root):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "seeds" in text and "exists()" not in text:
            return False, (f"{path.relative_to(root)} 引用了 seeds/ 但没有存在性判断，"
                           "可能覆盖线上数据")
    return True, "seeds/ 有存在性判断"


@warn("使用 render_template 时存在 templates/")
def check_templates(root):
    texts = {p: p.read_text(encoding="utf-8", errors="ignore") for p in py_files(root)}
    if not any("render_template" in text for text in texts.values()):
        return True, "未使用 render_template"
    if not (root / "templates").is_dir():
        return False, "使用了 render_template，但缺少 templates/ 目录（页面会 500）"
    return True, "templates/"


def run_rules(root, rules, mark, label):
    failed = 0
    for index, (title, fn) in enumerate(rules, 1):
        try:
            ok, detail = fn(root)
        except Exception as exc:  # 单条规则异常不影响其他规则
            ok, detail = False, f"检查出错：{exc}"
        print(f"{'✓' if ok else mark} {label} {index}  {title}\n        {detail}")
        if not ok:
            failed += 1
    return failed


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    print(f"部署前自检：{root}\n")

    hard_failed = run_rules(root, HARD_RULES, "✗", "硬性")
    print()
    warn_failed = run_rules(root, WARN_RULES, "⚠", "建议")

    print()
    if hard_failed:
        print(f"✗ 有 {hard_failed} 项硬性问题，部署会失败，请修复后重新运行 python check.py")
        return 1
    if warn_failed:
        print(f"✓ 硬性项全部通过，可以提交。另有 {warn_failed} 项建议，建议一并处理")
        return 0
    print(f"✓ 全部 {len(HARD_RULES) + len(WARN_RULES)} 项通过，可以提交到 GitHub 了")
    return 0


if __name__ == "__main__":
    sys.exit(main())
