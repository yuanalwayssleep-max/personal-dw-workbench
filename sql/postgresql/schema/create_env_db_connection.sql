-- REQ-000028 环境数据库连接，支持在已有工作台库中单独执行。
CREATE TABLE IF NOT EXISTS t_env_db_connection (
    id BIGSERIAL PRIMARY KEY,
    env_id BIGINT NOT NULL REFERENCES t_env_workspace(id) ON DELETE RESTRICT,
    conn_name VARCHAR(128) NOT NULL,
    db_type VARCHAR(16) NOT NULL,
    host VARCHAR(255) NOT NULL,
    port INTEGER NOT NULL,
    database_name VARCHAR(128),
    username VARCHAR(128),
    password VARCHAR(255),
    password_ciphertext TEXT,
    extra_params TEXT,
    created_by VARCHAR(64) NOT NULL,
    updated_by VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uk_env_conn_name UNIQUE (env_id, conn_name),
    CONSTRAINT ck_env_db_type CHECK (db_type IN ('hive', 'spark', 'mysql', 'postgre')),
    CONSTRAINT ck_env_db_port CHECK (port BETWEEN 1 AND 65535)
);

ALTER TABLE t_env_db_connection ADD COLUMN IF NOT EXISTS password_ciphertext TEXT;

COMMENT ON TABLE t_env_db_connection IS '环境数据库连接配置';
COMMENT ON COLUMN t_env_db_connection.id IS '连接编号';
COMMENT ON COLUMN t_env_db_connection.env_id IS '所属工作环境编号';
COMMENT ON COLUMN t_env_db_connection.conn_name IS '连接名称，同一环境内唯一';
COMMENT ON COLUMN t_env_db_connection.db_type IS '数据库类型，hive、spark、mysql 或 postgre';
COMMENT ON COLUMN t_env_db_connection.host IS '主机地址';
COMMENT ON COLUMN t_env_db_connection.port IS '端口';
COMMENT ON COLUMN t_env_db_connection.database_name IS '数据库名';
COMMENT ON COLUMN t_env_db_connection.username IS '登录用户名';
COMMENT ON COLUMN t_env_db_connection.password IS '历史连接密码，迁移后置空';
COMMENT ON COLUMN t_env_db_connection.password_ciphertext IS '数据库连接密码密文，含版本，禁止回显';
COMMENT ON COLUMN t_env_db_connection.extra_params IS '附加参数原文';
COMMENT ON COLUMN t_env_db_connection.created_by IS '创建用户 ID';
COMMENT ON COLUMN t_env_db_connection.updated_by IS '最后修改用户 ID';
COMMENT ON COLUMN t_env_db_connection.created_at IS '创建时间，UTC';
COMMENT ON COLUMN t_env_db_connection.updated_at IS '最后修改时间，UTC';
