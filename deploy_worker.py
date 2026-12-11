#!/usr/bin/env python3
"""部署 Worker：以 root 运行，轮询 data/deployments.json 中的 queued 任务并真实执行。

Web 进程只负责把任务写成 queued，从不直接执行系统命令。
"""
import json
import time
import traceback

import deploy_engine as engine


def next_task():
    items = engine.read_deployments()
    for dep in sorted(items, key=lambda d: d["created_at"]):
        if dep["status"] == "queued":
            dep["status"] = "running"
            dep["started_at"] = engine.now()
            engine.write_deployments(items)
            return dep
    return None


def run_once():
    dep = next_task()
    if not dep:
        return False

    def task(dep_item, _items):
        projects = json.loads((engine.DATA_DIR / "projects.json").read_text())
        project = next((p for p in projects if p["id"] == dep_item["project_id"]), None)
        if not project:
            engine.log(dep_item, level="error", text="项目不存在，无法部署")
            dep_item["status"] = "failed"
            dep_item["finished_at"] = engine.now()
            return
        engine.execute(dep_item, project)

    try:
        engine.update(dep["id"], task)
    except Exception:
        def crash(dep_item, _items):
            engine.log(dep_item, level="error",
                       text="部署进程异常：" + traceback.format_exc().splitlines()[-1])
            dep_item["status"] = "failed"
            dep_item["finished_at"] = engine.now()
        engine.update(dep["id"], crash)
    return True


def reset_interrupted():
    """worker 重启说明上一个任务被中断，标记为失败，避免永久占住状态"""
    def apply(dep, items):
        if dep["status"] == "running":
            engine.log(dep, level="error", text="部署进程被中断（worker 重启）")
            dep["status"] = "failed"
            dep["finished_at"] = engine.now()
    for item in engine.read_deployments():
        if item["status"] == "running":
            engine.update(item["id"], apply)


def main():
    reset_interrupted()
    while True:
        try:
            if not run_once():
                time.sleep(2)
        except Exception:
            traceback.print_exc()
            time.sleep(5)


if __name__ == "__main__":
    main()
