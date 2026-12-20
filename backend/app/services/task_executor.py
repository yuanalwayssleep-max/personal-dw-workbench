"""只执行只读PostgreSQL查询或HTTP GET，不存储查询与抓取结果。"""
import httpx
import psycopg
from app.schemas.scheduled_task import validate_select


class ExecutionFailure(Exception):
    """面向用户的简短错误，不携带连接串、SQL或HTTP响应正文。"""


class TaskExecutor:
    def execute(self, task):
        if task['task_type'] == 'SQL':
            self.execute_sql(task['datasource_url'], task['sql_text'])
        else:
            self.execute_fetch(task['fetch_url'])

    def execute_sql(self, datasource_url, sql_text):
        sql_text = validate_select(sql_text)
        try:
            with psycopg.connect(datasource_url, connect_timeout=10) as connection:
                connection.execute('SET TRANSACTION READ ONLY')
                connection.execute('SET LOCAL statement_timeout = 60000')
                connection.execute(sql_text)
        except psycopg.errors.QueryCanceled:
            raise ExecutionFailure('SQL执行超时（60秒）') from None
        except psycopg.OperationalError:
            raise ExecutionFailure('数据源连接失败或连接中断') from None
        except psycopg.Error as exc:
            code = exc.sqlstate or 'unknown'
            raise ExecutionFailure(f'SQL执行失败（SQLSTATE {code}）') from None

    def execute_fetch(self, fetch_url):
        try:
            with httpx.Client(timeout=httpx.Timeout(10), follow_redirects=False) as client:
                with client.stream('GET', fetch_url) as response:
                    if not 200 <= response.status_code < 300:
                        raise ExecutionFailure(f'HTTP状态码：{response.status_code}')
                    for _ in response.iter_bytes():
                        pass
        except httpx.TimeoutException:
            raise ExecutionFailure('抓取连接或读取超时（10秒）') from None
        except httpx.HTTPError:
            raise ExecutionFailure('抓取地址无法访问') from None
