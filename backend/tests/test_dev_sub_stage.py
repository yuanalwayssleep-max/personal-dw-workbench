"""旧五节点下线后不再参与任务展示和交付，保留历史数据。使用隔离 PostgreSQL schema。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase

from fastapi import HTTPException
from app.modules.workbench.schemas import DevelopmentCreate
from app.modules.workbench.service import DevelopmentWorkbench
from app.core.deployment import initialize_workbench
from tests.workbench_postgres import isolated_schema


class HistoricalStagesTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.config = SimpleNamespace(workbench_schema=isolated_schema(self),
                                      development_root=Path(self.enterContext(TemporaryDirectory())))
        self.owner = 'alice'

        initialize_workbench(self.config.workbench_schema)
        self.open()
        self.key = self.create()

    def open(self):
        self.tasks = DevelopmentWorkbench(self.config)
        self.addAsyncCleanup(self.tasks.close)

    def create(self):
        body = DevelopmentCreate(name='测试任务', repo_id=1, dev_server_id=1, requirement='原始需求')
        repo = SimpleNamespace(id=1, repo_url='https://example.invalid/repo', default_branch='main')
        return self.tasks.create(self.owner, body, repo, dev_server_name='dev')['id']

    def seed_history(self):
        with self.tasks.db.transaction():
            self.tasks.db.execute("""INSERT INTO t_dev_sub_stage
                (task_id,parent_node_code,node_code,name,sort_no,output_hint,prompt_text,status,
                 current_version_no,create_time,update_time)
                VALUES (%s,'development','dev_delivery','成果交付',5,'提示','提示',2,2,'old','old')""", (self.key,))
            self.tasks.db.execute("""INSERT INTO t_dev_sub_stage_version
                (task_id,node_code,version_no,content,create_time)
                VALUES (%s,'dev_delivery',1,'第一版','old'), (%s,'dev_delivery',2,'历史交付','old')""",
                (self.key, self.key))

    async def test_new_task_and_restart_do_not_create_legacy_records(self):
        await self.tasks.close()
        self.open()
        self.assertNotIn('sub_stages', self.tasks.get(self.owner, self.key)['stages'][1])
        self.assertEqual(self.tasks.db.execute('SELECT count(*) FROM t_dev_sub_stage').fetchone()[0], 0)

    async def test_history_survives_restart_and_reset_and_is_read_only(self):
        self.seed_history()
        await self.tasks.close()
        self.open()
        task = self.tasks._get(self.owner, self.key)
        self.tasks._save(task, reset_development=True)
        self.assertNotIn('sub_stages', self.tasks.get(self.owner, self.key)['stages'][1])
        with self.assertRaises(HTTPException) as rejected:
            self.tasks._development_output(task)
        self.assertEqual(rejected.exception.status_code, 409)
        self.assertEqual(self.tasks.db.execute(
            'SELECT content FROM t_dev_sub_stage_version ORDER BY version_no').fetchall(),
            [('第一版',), ('历史交付',)])
        self.assertEqual(self.tasks.db.execute('SELECT count(*) FROM t_dev_sub_stage_version').fetchone()[0], 2)
        self.assertEqual(self.tasks.db.execute('SELECT count(*) FROM t_dev_sub_stage_generation_log').fetchone()[0], 0)
        self.assertEqual(self.tasks.get(self.owner, self.key)['revision'], task['revision'])
