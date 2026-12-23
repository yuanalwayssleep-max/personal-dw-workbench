-- 启动时只补列。历史数据由 backend/migrate_environment_credentials.py 显式迁移。
ALTER TABLE t_env_workspace ADD COLUMN IF NOT EXISTS account_password_ciphertext TEXT;
ALTER TABLE t_env_db_connection ADD COLUMN IF NOT EXISTS password_ciphertext TEXT;
COMMENT ON COLUMN t_env_workspace.account_password IS '历史环境密码，迁移后置空';
COMMENT ON COLUMN t_env_workspace.account_password_ciphertext IS '环境账户密码密文，含版本，禁止回显';
COMMENT ON COLUMN t_env_db_connection.password IS '历史连接密码，迁移后置空';
COMMENT ON COLUMN t_env_db_connection.password_ciphertext IS '数据库连接密码密文，含版本，禁止回显';
