"""REQ-000028：真实鉴权与独立 PostgreSQL schema，外部 数据库驱动 调用使用可控替身。"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import settings
from sqlalchemy import inspect, select, update
from sqlalchemy.orm import Session

from app.core.database import Base, engine, get_db
from app.main import create_app
from app.modules.auth.models import AuthSession, AuthUser, Role, Permission, RolePermission, UserRole
from app.modules.company.models import Company
from app.modules.environment.database_models import EnvDbConnection as Connection
from app.modules.environment.models import WorkspaceEnvironment
from app.modules.environment.database_schemas import ConnectionTest
from app.infrastructure.database import probe
from app.modules.auth.service import token_digest

ROOT = '/api/v1/env/1/db-connections'
OTHER = '/api/v1/env/2/db-connections'
PARAMS = dict(dbType='mysql', host='db.local', port=3306, databaseName='warehouse', username='reader',
              password=' secret-test-only ', extraParams='  key=value\n another=1 \n')
BODY = dict(connName='报表库', **PARAMS)
TYPES = {'mysql': 3306, 'postgre': 5432, 'hive': 10000, 'spark': 10000}


class EnvConnectionTest(TestCase):
    def setUp(self):
        self.enterContext(patch.object(settings, 'code_dev_encryption_key', SecretStr(Fernet.generate_key().decode())))
        self.conn = engine.connect()
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.begin().rollback)
        schema = 'test_connections_' + uuid4().hex
        self.conn.exec_driver_sql(f'CREATE SCHEMA {schema}')
        self.conn.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
        Base.metadata.create_all(self.conn, tables=[model.__table__ for model in (
            AuthUser, AuthSession, Role, Permission, RolePermission, UserRole, Company, WorkspaceEnvironment, Connection)])

        def database():
            with Session(self.conn, join_transaction_mode='create_savepoint') as db:
                yield db

        app = create_app()
        app.dependency_overrides[get_db] = database
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        with Session(self.conn, join_transaction_mode='create_savepoint') as db:
            permissions = ['database.' + action for action in ('read', 'create', 'update', 'delete')]
            permissions.append('environment.delete')
            db.add(Role(code='user', name='测试用户'))
            db.add_all(Permission(code=key) for key in permissions)
            db.flush()
            db.add_all(RolePermission(role_code='user', permission=key) for key in permissions)
            db.add(Company(id=1, company_name='测试'))
            db.flush()
            for i, name in enumerate(('alice', 'bob'), 1):
                db.add(WorkspaceEnvironment(id=i, company_id=1, environment_code=name,
                                            environment_name=name, dialect='SQL'))
                db.add(AuthUser(id=i, username=name, status='active', password_hash='unused'))
                db.flush()
                db.add(AuthSession(token_hash=token_digest(name), user_id=i,
                                   expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)))
            db.commit()
        self.client.headers['Authorization'] = 'Bearer alice'

    def create(self, path=ROOT, **changes):
        res = self.client.post(path, json=BODY | changes)
        self.assertEqual(res.status_code, 201, res.text)
        self.assertNotIn('password', res.json()['data'])
        self.assertNotIn(PARAMS['password'], res.text)
        return res.json()['data']

    def rows(self, path=ROOT):
        result = self.client.get(path).json()
        self.assertEqual(result['code'], 0)
        return result['data']

    def test_all_types_crud_order_and_secret_omission(self):
        self.assertEqual(self.rows(), [])
        saved = []
        for kind, port in TYPES.items():
            item = self.create(connName=f' {kind} ', dbType=kind, port=port)
            self.assertEqual(item['connName'], kind)
            self.assertTrue(item['hasPassword'])
            self.assertEqual(item['extraParams'], PARAMS['extraParams'])
            self.assertEqual(self.rows()[0], item)
            saved.append(item)
        self.assertEqual(self.rows(), saved[::-1])
        self.conn.execute(update(Connection).values(updated_at=datetime(2025, 1, 1)))
        self.assertEqual([r['id'] for r in self.rows()], [r['id'] for r in saved[::-1]])
        self.assertEqual(self.client.delete('/api/v1/environments/1').status_code, 400)
        for item in saved:
            url = f"{ROOT}/{item['id']}"
            result = self.client.put(url, json=BODY | dict(connName=item['connName'], dbType=item['dbType'],
                                                            port=item['port'], password='', host='changed.local'))
            self.assertEqual(result.json()['data'], self.rows()[0])
            self.assertNotIn('password', result.json()['data'])
            self.assertTrue(result.json()['data']['hasPassword'])
            self.assertIsNone(self.client.delete(url).json()['data'])
            self.assertNotIn(item['id'], [row['id'] for row in self.rows()])
        self.assertEqual(self.rows(), [])

    def test_environment_scoping_and_unique_names(self):
        first = self.create()
        other = self.create(OTHER, password=None)
        self.assertFalse(other['hasPassword'])
        second = self.create(connName='归档库')
        self.assertEqual(self.rows(OTHER), [other])
        for method, path in [('POST', ROOT), ('PUT', f"{ROOT}/{second['id']}")]:
            result = self.client.request(method, path, json=BODY | {'connName': ' 报表库 '})
            self.assertEqual(result.status_code, 400)
            self.assertEqual(result.json()['detail']['fields'], {'connName': '连接名称已存在'})
        for method in ('PUT', 'DELETE'):
            response = self.client.request(method, f"{OTHER}/{first['id']}", json=BODY)
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.rows(), [second, first])
        missing = ROOT.replace('/1/', '/99/')
        for res in (self.client.get(missing), self.client.post(missing, json=BODY),
                    self.client.post(missing + '/test', json=PARAMS)):
            self.assertEqual(res.status_code, 404)

    def test_validation_never_echoes_input(self):
        for field, value in [('port', 0), ('port', 65536), ('port', '42'), ('port', True), ('port', 1.5),
                             ('host', '\t'), ('host', 'db:3306'), ('host', 'a,b'), ('host', 'user@db'),
                             ('connName', ' '), ('connName', '名' * 129), ('dbType', 'postgresql'),
                             ('password', 'x' * 256), ('extraParams', '\0'), ('databaseName', 'db;key=1')]:
            with self.subTest(field=field, value=value):
                response = self.client.post(ROOT, json=BODY | {field: value})
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()['detail']['fields'])
                self.assertNotIn(PARAMS['password'], response.text)
        self.assertEqual(self.client.post(ROOT, json={}).json()['detail']['fields'].keys(),
                         {'dbType', 'host', 'port', 'connName'})
        self.assertEqual(self.rows(), [])
        self.create(port=1, host='[::1]', password='')
        self.create(connName='B', port=65535)

    @patch('app.modules.environment.database_router.probe', return_value={'success': False, 'message': '认证失败'})
    def test_probe_uses_form_and_only_reuses_password_for_same_target(self, probe):
        def check(body, expected):
            res = self.client.post(ROOT + '/test', json=body)
            self.assertEqual(res.json()['data'], {'success': False, 'message': '认证失败'})
            self.assertEqual(probe.call_args.args[1], expected)
            self.assertNotIn(PARAMS['password'], res.text)

        check(PARAMS, PARAMS['password'])
        self.assertEqual(self.rows(), [])
        saved = self.create()
        pk = saved['id']
        form = PARAMS | dict(password='', id=pk)
        check(PARAMS | {'password': ''}, '')
        check(form, PARAMS['password'])
        plain, cipher = self.conn.execute(select(Connection.password, Connection.password_ciphertext)
                                          .where(Connection.id == pk)).one()
        self.assertIsNone(plain)
        self.assertTrue(cipher.startswith('v1:'))
        with patch.object(settings, 'code_dev_encryption_key', None):
            self.assertEqual(self.client.post(ROOT + '/test', json=form).status_code, 503)
            self.assertEqual(self.client.put(f'{ROOT}/{pk}', json=BODY).status_code, 503)
            self.assertTrue(self.rows()[0]['hasPassword'])
        check(form | {'password': 'temporary'}, 'temporary')
        for change in (dict(host='another'), dict(port=42), dict(dbType='postgre'), dict(username='another')):
            check(form | change, '')
        probe.reset_mock()
        self.assertEqual(self.client.post(OTHER + '/test', json=form).status_code, 404)
        probe.assert_not_called()
        self.assertEqual(self.rows(), [saved])
        self.client.headers['Authorization'] = 'Bearer bob'
        url = f'{ROOT}/{pk}'
        edited = BODY | dict(host='new.host', password='')
        for pwd in ('', None, 'updated'):
            result = self.client.put(url, json=edited | {'password': pwd})
            self.assertEqual(result.status_code, 200)
            self.assertNotIn('password', result.json()['data'])
            check(form | {'host': 'new.host'}, pwd or PARAMS['password'])
        del edited['password']
        self.assertEqual(self.client.put(url, json=edited).status_code, 200)
        check(form | {'host': 'new.host'}, 'updated')
        self.assertEqual(self.conn.execute(select(Connection.created_by, Connection.updated_by)).one(), ('1', '2'))

    def test_storage_failures_are_rolled_back_and_redacted(self):
        first = self.create()
        self.conn.exec_driver_sql("""CREATE FUNCTION reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'internal secret'; END $$""")
        self.conn.exec_driver_sql("""CREATE TRIGGER reject_change BEFORE INSERT OR UPDATE OR DELETE ON t_env_db_connection
                                    FOR EACH ROW EXECUTE FUNCTION reject_change()""")
        url = f"{ROOT}/{first['id']}"
        for method, path in [('POST', ROOT), ('PUT', url), ('DELETE', url)]:
            result = self.client.request(method, path, json=BODY | {'connName': 'new'})
            self.assertEqual(result.status_code, 500)
            self.assertNotIn('secret', result.text)
            self.assertEqual(self.rows(), [first])

    def test_login_required(self):
        self.client.headers.pop('Authorization')
        for root in (ROOT, OTHER):
            for method, path in [('GET', ''), ('POST', ''), ('POST', '/test'),
                                 ('PUT', '/1'), ('DELETE', '/1')]:
                self.assertEqual(self.client.request(method, root + path, json=BODY).status_code, 401)

    def test_incremental_sql_idempotent_and_compatible(self):
        directory = Path(__file__).resolve().parents[2] / 'sql/postgresql'
        sql = (directory / 'schema/create_env_db_connection.sql').read_text()
        self.assertIn(sql.strip(), (directory / 'init/schema.sql').read_text())
        Connection.__table__.drop(self.conn)
        self.conn.exec_driver_sql(sql)
        row = self.create()
        self.conn.exec_driver_sql(sql)
        self.assertEqual(self.rows(), [row])
        inspector = inspect(self.conn)
        self.assertEqual(inspector.get_unique_constraints('t_env_db_connection')[0]['name'], 'uk_env_conn_name')
        self.assertEqual({ck['name'] for ck in inspector.get_check_constraints('t_env_db_connection')},
                         {'ck_env_db_type', 'ck_env_db_port'})


class ProbeTest(TestCase):
    def test_protocol_timeouts_credentials_and_close(self):
        for kind, port in TYPES.items():
            body = ConnectionTest(**(PARAMS | {'dbType': kind, 'port': port, 'host': '::1'}))
            if kind in ('hive', 'spark'):
                with patch('thrift_sasl.TSaslClientTransport') as transport, patch('TCLIService.TCLIService.Client') as client:
                    client.return_value.OpenSession.return_value.status.statusCode = 0
                    self.assertTrue(probe.probe(body, PARAMS['password'])['success'])
                    client.return_value.CloseSession.assert_called_once()
                    transport.return_value.close.assert_called_once()
                continue
            with patch('pymysql.connect' if kind == 'mysql' else 'psycopg.connect') as connect:
                self.assertTrue(probe.probe(body, PARAMS['password'])['success'])
                args = connect.call_args.kwargs
                self.assertEqual((args['user'], args['host'], args['password'], args['connect_timeout']),
                                 ('reader', '::1', PARAMS['password'], 3))
                self.assertNotIn('extraParams', args)
                connect.return_value.close.assert_called_once()

    def test_error_redaction_and_late_close(self):
        body = ConnectionTest(**PARAMS)
        with patch('pymysql.connect', side_effect=ImportError('secret')):
            self.assertIn('驱动', probe.probe(body, '')['message'])
        with patch('pymysql.connect') as driver:
            for raw, message in [('access denied', '认证失败'), ('timed out', '连接超时'),
                                 ('Connection refused', '不可达'),
                                 ('other', '连接失败')]:
                driver.side_effect = RuntimeError(f'{raw} secret')
                result = probe.probe(body, 'secret')
                self.assertFalse(result['success'])
                self.assertIn(message, result['message'])
                self.assertNotIn('secret', result['message'])
            gate, closed = Event(), Event()
            connection = Mock()
            connection.close.side_effect = closed.set
            def delayed_connect(**_):
                gate.wait(2)
                return connection

            driver.side_effect = delayed_connect
            with patch.object(probe, 'REQUEST_TIMEOUT', 0.05):
                self.assertIn('超时', probe.probe(body, '')['message'])
            gate.set()
            self.assertTrue(closed.wait(1))
