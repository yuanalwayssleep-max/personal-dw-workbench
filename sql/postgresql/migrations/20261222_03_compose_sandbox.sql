-- 每个沙箱对应一个 Compose 项目，服务配置不保存环境变量值。
CREATE TABLE IF NOT EXISTS t_env_sandbox (
    id BIGSERIAL NOT NULL,
    sandbox_name VARCHAR(128) NOT NULL,
    server_id BIGINT NOT NULL,
    compose_project_name VARCHAR(128) NOT NULL,
    compose_path VARCHAR(512) NOT NULL,
    compose_content TEXT NOT NULL,
    status VARCHAR(32) NOT NULL,
    error_message TEXT,
    last_started_at TIMESTAMP WITH TIME ZONE,
    last_stopped_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    CONSTRAINT pk_env_sandbox PRIMARY KEY (id),
    CONSTRAINT uk_env_sandbox_server_name UNIQUE (server_id, sandbox_name),
    CONSTRAINT uk_env_sandbox_server_project UNIQUE (server_id, compose_project_name),
    CONSTRAINT ck_env_sandbox_status CHECK (status IN ('saving','new','starting','running','stopping','stopped','error')),
    CONSTRAINT fk_env_sandbox_server_id FOREIGN KEY(server_id) REFERENCES t_env_server (id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_env_sandbox_server_status ON t_env_sandbox (server_id, status);
CREATE INDEX IF NOT EXISTS idx_env_sandbox_creator_id ON t_env_sandbox (created_by, id);
COMMENT ON TABLE t_env_sandbox IS '沙箱环境配置及最近一次核实的运行状态';
COMMENT ON COLUMN t_env_sandbox.id IS '沙箱主键';
COMMENT ON COLUMN t_env_sandbox.sandbox_name IS '同一服务器下唯一的沙箱名称';
COMMENT ON COLUMN t_env_sandbox.server_id IS '服务器编号';
COMMENT ON COLUMN t_env_sandbox.compose_project_name IS '独立的 Compose 项目标识';
COMMENT ON COLUMN t_env_sandbox.compose_path IS '服务器配置文件路径';
COMMENT ON COLUMN t_env_sandbox.compose_content IS '脱敏的 Compose 配置快照';
COMMENT ON COLUMN t_env_sandbox.status IS 'saving 保存中、new 未启动、starting 启动中、running 运行中、stopping 停止中、stopped 已停止、error 异常';
COMMENT ON COLUMN t_env_sandbox.error_message IS '最近一次失败原因';
COMMENT ON COLUMN t_env_sandbox.last_started_at IS '最近启动时间';
COMMENT ON COLUMN t_env_sandbox.last_stopped_at IS '最近停止时间';
COMMENT ON COLUMN t_env_sandbox.created_at IS '创建时间';
COMMENT ON COLUMN t_env_sandbox.updated_at IS '修改时间';
COMMENT ON COLUMN t_env_sandbox.created_by IS '创建人';
COMMENT ON COLUMN t_env_sandbox.updated_by IS '修改人';

CREATE TABLE IF NOT EXISTS t_env_sandbox_service (
    id BIGSERIAL NOT NULL,
    sandbox_id BIGINT NOT NULL,
    service_name VARCHAR(63) NOT NULL,
    service_type VARCHAR(16) NOT NULL,
    image_id BIGINT,
    image_name VARCHAR(641) NOT NULL,
    working_dir VARCHAR(512) NOT NULL,
    command TEXT NOT NULL,
    ports JSONB NOT NULL,
    environment JSONB NOT NULL,
    volumes JSONB NOT NULL,
    sort_order INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    CONSTRAINT pk_env_sandbox_service PRIMARY KEY (id),
    CONSTRAINT uk_env_sandbox_service_name UNIQUE (sandbox_id, service_name),
    CONSTRAINT ck_env_sandbox_service_type CHECK (service_type IN ('development','normal')),
    CONSTRAINT fk_env_sandbox_service_sandbox_id FOREIGN KEY(sandbox_id) REFERENCES t_env_sandbox (id) ON DELETE CASCADE,
    CONSTRAINT fk_env_sandbox_service_image_id FOREIGN KEY(image_id) REFERENCES t_env_image (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_env_sandbox_service_image_id ON t_env_sandbox_service (image_id);
COMMENT ON TABLE t_env_sandbox_service IS '沙箱内各 Compose 服务与镜像配置';
COMMENT ON COLUMN t_env_sandbox_service.id IS '服务配置主键';
COMMENT ON COLUMN t_env_sandbox_service.sandbox_id IS '所属沙箱';
COMMENT ON COLUMN t_env_sandbox_service.service_name IS '服务名称';
COMMENT ON COLUMN t_env_sandbox_service.service_type IS 'development 开发环境、normal 普通服务';
COMMENT ON COLUMN t_env_sandbox_service.image_id IS '本机镜像清单编号，清单移除后保留名称快照';
COMMENT ON COLUMN t_env_sandbox_service.image_name IS '仓库与标签快照';
COMMENT ON COLUMN t_env_sandbox_service.working_dir IS '容器工作目录，空值沿用镜像默认值';
COMMENT ON COLUMN t_env_sandbox_service.command IS '容器启动命令，空值沿用默认值';
COMMENT ON COLUMN t_env_sandbox_service.ports IS '宿主端口与容器端口映射';
COMMENT ON COLUMN t_env_sandbox_service.environment IS '环境变量名与服务器文件中的引用，不保存明文值';
COMMENT ON COLUMN t_env_sandbox_service.volumes IS '项目内命名卷与容器挂载目录';
COMMENT ON COLUMN t_env_sandbox_service.sort_order IS '服务展示顺序';
COMMENT ON COLUMN t_env_sandbox_service.created_at IS '创建时间';
COMMENT ON COLUMN t_env_sandbox_service.updated_at IS '修改时间';
COMMENT ON COLUMN t_env_sandbox_service.created_by IS '创建人';
COMMENT ON COLUMN t_env_sandbox_service.updated_by IS '修改人';
