"""仅在采集启用时暂存有界字节。预算覆盖在途、排队和写入中的请求。"""


class Budget:
    def __init__(self, limits):
        self.limits = limits
        self.count = self.size = 0

    def acquire(self, conversation_id):
        if self.count >= self.limits.model_log_queue_max_items:
            return None
        self.count += 1
        return Capture(self, conversation_id)


class Capture:
    def __init__(self, budget, conversation_id):
        self.budget = budget
        self.conversation_id = conversation_id
        self.data = [bytearray(), bytearray()]
        self.sizes = [0, 0]
        self.partial = [False, False]
        self.http_status = self.error = None
        self.stream = False
        self.used = 0

    def add(self, side, chunk):
        self.sizes[side] += len(chunk)
        if self.partial[side] or not self.budget:
            return
        room = min(self.budget.limits.model_log_max_bytes - self.used,
                   self.budget.limits.model_log_queue_max_bytes - self.budget.size)
        if len(chunk) > room:
            self.partial[side] = True
            return
        self.data[side].extend(chunk)
        self.used += len(chunk)
        self.budget.size += len(chunk)

    def release(self):
        if self.budget:
            self.budget.count -= 1
            self.budget.size -= self.used
            self.budget = None
            self.data.clear()

    def __del__(self):
        self.release()
