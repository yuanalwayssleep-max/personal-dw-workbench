"""单实例任务库。同一事件循环内串行提交短事务，容器调用均在事务外。"""
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from time import time_ns
from uuid import uuid4

from app.modules.agent_tasks.schemas import TaskRequest

UNKNOWN = {"status": "unknown", "summary": ""}
CLEANUP_WARNING = " 沙箱释放失败，请检查 Docker 服务。"
LIST_FIELDS = """task_id, task_name, project_id, source, repo_url, branch, status,
    test_result->>'status' AS test_status, submitted_ms AS created_at, started_at, finished_at, run_id"""


def default_name(repo_url: str, task_id: str) -> str:
    return repo_url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git") + " · " + task_id


def now() -> int:
    return time_ns() // 1_000_000


SETUP_HINT = "代码任务表未就绪，请执行 app.core.deployment --scope agent-tasks"


def validate_agent_tasks(db):
    indexes = db.execute("""SELECT count(*) AS n FROM pg_indexes WHERE schemaname=current_schema()
        AND indexname IN ('ix_agent_task_snapshot','ix_agent_task_owner_project','ix_agent_task_step_run')""").fetchone()
    if indexes["n"] != 3:
        raise RuntimeError(SETUP_HINT)
    db.execute("""SELECT task_id,user_id,requirement,repo_url,branch,sandbox_config,workspace_id,reusable,
        workdir,timeout_seconds,status,summary,test_result,deploy_result,codex_version,submitted_ms,finished_at,
        task_name,project_id,project_name,repo_id,source,started_at,run_id,actual_branch,base_commit,cleanup_pending
        FROM t_agent_task LIMIT 0""")
    db.execute("""SELECT id,task_id,seq,tool_name,args_json,status,result_summary,exit_code,submitted_ms,
        finished_at,run_id,truncated,full_output FROM t_agent_task_step LIMIT 0""")
    db.execute("""SELECT id,task_id,file_path,change_type,diff_text,run_id,truncated,full_diff,file_order
        FROM t_agent_task_file_change LIMIT 0""")
    db.execute("""SELECT task_id,run_id,user_id,idempotency_key,fingerprint,requirement_number,
        requirement_versions,historical,archived,has_snapshot,patch,patch_error FROM t_agent_task_run LIMIT 0""")
    if db.execute("""SELECT count(*) AS n FROM pg_trigger
        WHERE tgrelid IN ('t_agent_task'::regclass, 't_agent_task_run'::regclass,
                          't_agent_task_step'::regclass, 't_agent_task_file_change'::regclass)
        AND tgname='trg_row_audit' AND tgenabled IN ('O','A')""").fetchone()["n"] != 4:
        raise RuntimeError(SETUP_HINT)


def check_agent_tasks(uri: str):
    with psycopg.connect(uri, row_factory=dict_row, connect_timeout=5) as db:
        db.execute("SET TRANSACTION READ ONLY")
        validate_agent_tasks(db)


class TaskStore:
    def __init__(self, uri: str):
        self.db = psycopg.connect(uri, autocommit=True, row_factory=dict_row, connect_timeout=5)
        try:
            self.db.execute("SET statement_timeout='5s'")
            validate_agent_tasks(self.db)
            # 启动恢复只能由同一库、同一 schema 下的一个进程执行。
            if not self.db.execute("""SELECT pg_try_advisory_lock(
                    hashtext(current_schema()), hashtext('agent_tasks')) AS locked""").fetchone()["locked"]:
                raise RuntimeError("代码任务服务已运行")
        except BaseException:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def recover(self) -> list[dict]:
        with self.db.transaction():
            # 先持久化清理责任。回收期间再次中断，下次启动仍能找到原工作区。
            self.db.execute("""
                UPDATE t_agent_task SET status='failed', reusable=false, cleanup_pending=true, finished_at=%s,
                    summary='服务重启，任务中断。' || summary
                WHERE status='running'
            """, (now(),))
            return self.db.execute("""
                SELECT task_id,user_id,run_id,workspace_id,sandbox_config,project_id,repo_id FROM t_agent_task
                WHERE cleanup_pending=true AND reusable=false AND status<>'running'
            """).fetchall()

    def finish_cleanup(self, row, *, released: bool):
        with self.db.transaction():
            self.db.execute("""
                UPDATE t_agent_task SET cleanup_pending=%s,
                    summary=CASE WHEN %s OR strpos(summary,%s)>0 THEN summary ELSE summary || %s END
                WHERE task_id=%s AND run_id=%s AND workspace_id=%s
                    AND cleanup_pending=true AND reusable=false AND status<>'running'
            """, (not released, released, CLEANUP_WARNING, CLEANUP_WARNING,
                  row['task_id'], row['run_id'], row['workspace_id']))

    def lookup(self, task_id: str):
        return self.db.execute("""
            SELECT user_id, repo_url, branch, sandbox_config, workspace_id, reusable, status, task_id,
                   cleanup_pending, source, project_id, repo_id, run_id, base_commit
            FROM t_agent_task WHERE task_id=%s
        """, (task_id,)).fetchone()

    def begin(self, task_id: str, user_id: str, workspace_id: str, payload: TaskRequest, config: dict,
              run_id: int, source: str):
        values = (payload.requirement, Jsonb(config), payload.timeout_seconds, Jsonb(UNKNOWN), Jsonb(UNKNOWN))
        stamp = now()
        with self.db.transaction():
            self.db.execute("SELECT set_config('app.actor_id', %s, true)", (user_id,))
            if run_id > 1:
                # 仅在新轮受理时冻结前轮报告。当前轮仍从原任务表读取，事件和重启收敛无需双写。
                self.db.execute("UPDATE t_agent_task_run SET archived=%s WHERE task_id=%s AND run_id=%s",
                                (Jsonb(self._current(task_id)), task_id, run_id - 1))
                self.db.execute("""
                    UPDATE t_agent_task SET requirement=%s, sandbox_config=%s, timeout_seconds=%s,
                        test_result=%s, deploy_result=%s, summary='', status='running', reusable=false, finished_at=NULL,
                        codex_version=NULL, run_id=%s, started_at=%s, cleanup_pending=false
                    WHERE task_id=%s
                """, (*values, run_id, stamp, task_id))
            else:
                self.db.execute("""
                    INSERT INTO t_agent_task(requirement, sandbox_config, timeout_seconds, test_result,
                        deploy_result, task_id, user_id, workspace_id, repo_url, branch, submitted_ms, started_at,
                        task_name, source, workdir, project_id, repo_id, status)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'running')
                """, (*values, task_id, user_id, workspace_id, payload.repo_url, payload.branch, stamp, stamp,
                      default_name(payload.repo_url, task_id), source, config['workdir'],
                      payload.project_id, config['repo_id']))
            self.db.execute("""
                INSERT INTO t_agent_task_run(task_id, run_id, user_id, requirement_versions) VALUES(%s,%s,%s,'{}')
            """, (task_id, run_id, user_id))

    def event(self, task_id: str, run_id: int, kind: str, value):
        with self.db.transaction():
            if kind == "step":
                stamp = now()
                self.db.execute("""
                    INSERT INTO t_agent_task_step(id, task_id, seq, tool_name, args_json, status,
                                                result_summary, exit_code, submitted_ms, finished_at, run_id, truncated, full_output)
                    SELECT %s, %s, COALESCE(MAX(seq),0)+1, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s FROM t_agent_task_step WHERE task_id=%s
                """, (uuid4().hex, task_id, value["tool_name"], Jsonb(value["args"]), value["status"],
                      value["result_summary"], value["exit_code"], stamp, stamp, run_id, value.get("truncated", False),
                      value.get("full_output"), task_id))
            elif kind == "message":
                self.db.execute("UPDATE t_agent_task SET summary=%s WHERE task_id=%s", (value, task_id))

    def save_snapshot(self, task_id: str, run_id: int, files: list[dict] | None, *,
                      base_commit, actual_branch, patch, patch_error):
        with self.db.transaction():
            if files is not None:
                self.db.cursor().executemany("""
                    INSERT INTO t_agent_task_file_change(id, task_id, file_path, change_type, diff_text, run_id, truncated, full_diff)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
                """, ((uuid4().hex, task_id, f["file_path"], f["change_type"], f["diff"], run_id, f.get("truncated", False),
                       f.get("full_diff"))
                      for f in files))
            self.db.execute("""
                UPDATE t_agent_task_run SET has_snapshot=%s, patch=%s, patch_error=%s WHERE task_id=%s AND run_id=%s
            """, (files is not None, patch, patch_error, task_id, run_id))
            self.db.execute("""
                UPDATE t_agent_task SET base_commit=COALESCE(base_commit,%s), actual_branch=COALESCE(actual_branch,%s)
                WHERE task_id=%s
            """, (base_commit, actual_branch, task_id))

    def finish(self, task_id: str, run_id: int, result: dict, reusable: bool, cleanup_pending: bool) -> bool:
        with self.db.transaction():
            updated = self.db.execute("""
                UPDATE t_agent_task SET status=%s, summary=%s, test_result=%s, deploy_result=%s, finished_at=%s, reusable=%s,
                    cleanup_pending=%s WHERE task_id=%s AND run_id=%s AND status='running'
            """, (result["status"], result["summary"], Jsonb(result["test_result"]),
                  Jsonb(result["deploy_result"]), now(), reusable, cleanup_pending, task_id, run_id))
            return updated.rowcount == 1

    def _current(self, task_id: str) -> dict:
        current = dict(self.db.execute("""
            SELECT requirement, status, started_at, finished_at, summary, codex_version, test_result, deploy_result,
                   sandbox_config->'llm'->>'model' AS model FROM t_agent_task WHERE task_id=%s
        """, (task_id,)).fetchone())
        return current

    def detail(self, task_id: str, user_id: str, run_id: int | None = None) -> dict | None:
        row = self.db.execute(f"""
            SELECT {LIST_FIELDS}, project_name, repo_id, actual_branch, base_commit, timeout_seconds
            FROM t_agent_task WHERE task_id=%s AND user_id=%s
        """, (task_id, user_id)).fetchone()
        if not row or (run_id is not None and not 1 <= run_id <= row["run_id"]):
            return None
        detail = dict(row)
        current = self._current(task_id)
        for key in ("summary", "test_result", "deploy_result", "codex_version"):
            detail[key] = current[key]
        runs = []
        snapshot = None
        for record in self.db.execute("""
            SELECT run_id, archived, requirement_number, requirement_versions, historical, has_snapshot,
                   patch IS NOT NULL AS patch_available, patch_error
            FROM t_agent_task_run WHERE task_id=%s ORDER BY run_id
        """, (task_id,)):
            run = dict(record)
            if run.pop("has_snapshot") and run["run_id"] <= (run_id or row["run_id"]):
                snapshot = run["run_id"]
            archived = run.pop("archived")
            run.update(archived if archived else current)
            run["historical"] = bool(run["historical"])
            run["patch_available"] = bool(run["patch_available"])
            run["first_seq"] = run["last_seq"] = None
            if not run["patch_available"] and not run["patch_error"] and run["status"] != "running":
                run["patch_error"] = "本轮未保存完整补丁"
            runs.append(run)
        detail["runs"] = runs
        detail["patch_available"] = runs[-1]["patch_available"]
        detail["patch_error"] = runs[-1]["patch_error"]
        detail["steps"] = []
        for step in self.db.execute("""
            SELECT seq, run_id, tool_name, args_json, status, result_summary, exit_code, truncated
            FROM t_agent_task_step WHERE task_id=%s ORDER BY seq
        """, (task_id,)):
            item = dict(step)
            run = runs[item.pop("run_id") - 1]
            run["first_seq"] = run["first_seq"] or item["seq"]
            run["last_seq"] = item["seq"]
            item["args"] = item.pop("args_json")
            item["truncated"] = bool(item["truncated"])
            detail["steps"].append(item)
        detail["snapshot_run_id"] = snapshot
        detail["changed_files"] = [dict(item, truncated=bool(item["truncated"])) for item in self.db.execute("""
            SELECT id AS file_id, file_path, change_type, diff_text AS diff, truncated,
                   (full_diff IS NOT NULL OR (NOT truncated AND diff_text != '' AND diff_text != '二进制文件改动')) AS full_diff_available
            FROM t_agent_task_file_change
            WHERE task_id=%s AND run_id=%s ORDER BY file_order
        """, (task_id, snapshot))]
        return detail
