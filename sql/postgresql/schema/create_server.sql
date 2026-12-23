-- REQ-000014 增量建表；保留旧 t_env_workspace 及历史项目，不自动回填。

CREATE TABLE IF NOT EXISTS t_env_server (
	id BIGSERIAL NOT NULL,
	name VARCHAR(64) NOT NULL,
	host VARCHAR(128) NOT NULL,
	port INTEGER DEFAULT '22' NOT NULL,
	account VARCHAR(64),
	credential TEXT,
	status SMALLINT DEFAULT '1' NOT NULL,
	remark VARCHAR(255),
	created_by BIGINT,
	updated_by BIGINT,
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'UTC') NOT NULL,
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT (now() AT TIME ZONE 'UTC') NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uk_sandbox_server_name UNIQUE (name),
	CONSTRAINT ck_sandbox_server_status CHECK (status IN (0,1)),
	CONSTRAINT ck_sandbox_server_port CHECK (port BETWEEN 1 AND 65535)
);

ALTER TABLE t_env_server ADD COLUMN IF NOT EXISTS cloud_provider VARCHAR(32)
    CONSTRAINT ck_sandbox_server_cloud_provider CHECK (cloud_provider IN ('腾讯云', '阿里云'));

COMMENT ON TABLE t_env_server IS '执行服务器配置';

COMMENT ON COLUMN t_env_server.id IS '服务器主键';

COMMENT ON COLUMN t_env_server.name IS '全局唯一服务器名称';

COMMENT ON COLUMN t_env_server.cloud_provider IS '云服务商';

COMMENT ON COLUMN t_env_server.host IS '主机地址';

COMMENT ON COLUMN t_env_server.port IS '连接端口';

COMMENT ON COLUMN t_env_server.account IS '连接账号';

COMMENT ON COLUMN t_env_server.credential IS '连接密码或密钥的Fernet密文，不回显';

COMMENT ON COLUMN t_env_server.status IS '1启用0停用';

COMMENT ON COLUMN t_env_server.remark IS '备注';

COMMENT ON COLUMN t_env_server.created_by IS '创建用户主键';

COMMENT ON COLUMN t_env_server.updated_by IS '最近修改用户主键';

COMMENT ON COLUMN t_env_server.created_at IS '创建时间UTC';

COMMENT ON COLUMN t_env_server.updated_at IS '最近修改时间UTC';
