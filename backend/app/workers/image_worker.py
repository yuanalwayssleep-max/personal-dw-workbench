"""应用生命周期内消费 PostgreSQL 队列，不依赖浏览器连接。"""
import asyncio
import logging

from app.modules.image import service as docker_image_service
from app.modules.image.pull_queue import CONCURRENCY, Claim, PullQueue

log = logging.getLogger(__name__)


class DockerPullWorker:
    def __init__(self, sessions):
        self.queue = PullQueue(sessions)
        self.tasks = []
        self.active_pulls = set()
        self.wake = asyncio.Event()
        self.stopping = False

    def start(self):
        if self.tasks:
            return
        self.stopping = False
        self.tasks = [asyncio.create_task(self._loop(slot), name=f'docker-pull-{slot}')
                      for slot in range(1, CONCURRENCY + 1)]

    async def close(self):
        self.stopping = True
        self.wake.set()
        # 取消协程无法停止已提交给线程池的事务。让消费循环接收领取结果并完成回写。
        for job in self.active_pulls:
            job.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()

    async def _loop(self, slot):
        while not self.stopping:
            self.wake.clear()
            try:
                claim = await asyncio.to_thread(self.queue.claim, slot)
                if claim is not None:
                    if self.stopping:
                        await asyncio.to_thread(self.queue.finish, claim, None)
                        return
                    await self.run_claim(claim)
                    continue
            except Exception as exc:
                # 不记录 SQL 参数、SSH 凭据或服务器原始输出。数据库恢复后继续消费。
                log.error('镜像队列暂不可用，稍后重试 (%s)', type(exc).__name__)
            if self.stopping:
                return
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=3)
            except TimeoutError:
                pass

    async def run_claim(self, claim: Claim):
        job = asyncio.create_task(docker_image_service.execute(self.queue.sessions, claim))
        self.active_pulls.add(job)
        try:
            while not job.done():
                done, _ = await asyncio.wait({job}, timeout=10)
                if done:
                    break
                # 续约失败时在 45 秒租约到期前停止 SSH 工作，避免与接管者重叠。
                async with asyncio.timeout(10):
                    if not await asyncio.to_thread(self.queue.renew, claim):
                        return
            try:
                result = job.result()
            except Exception as exc:
                log.error('镜像拉取项 %s 执行异常 (%s)', claim.item_id, type(exc).__name__)
                result = dict(success=False, message='拉取执行失败，请稍后重试')
            await asyncio.to_thread(self.queue.finish, claim, result)
        except asyncio.CancelledError:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            await asyncio.to_thread(self.queue.finish, claim, None)
            raise
        finally:
            self.active_pulls.discard(job)
            if not job.done():
                job.cancel()
                await asyncio.gather(job, return_exceptions=True)
