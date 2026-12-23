-- REQ-000031 当前镜像清单及按镜像 ID 共享的层信息，不记录拉取历史。
CREATE TABLE IF NOT EXISTS t_env_image (
    id BIGSERIAL PRIMARY KEY,
    server_id BIGINT NOT NULL REFERENCES t_env_server(id) ON DELETE CASCADE,
    repository VARCHAR(512) NOT NULL,
    tag VARCHAR(128) NOT NULL,
    image_id VARCHAR(128) NOT NULL,
    size BIGINT,
    create_time TIMESTAMP WITHOUT TIME ZONE,
    update_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uk_docker_image_ref UNIQUE (server_id, repository, tag)
);
CREATE INDEX IF NOT EXISTS idx_docker_image_id ON t_env_image(image_id);
COMMENT ON TABLE t_env_image IS '服务器当前镜像清单';
COMMENT ON COLUMN t_env_image.id IS '镜像清单记录编号';
COMMENT ON COLUMN t_env_image.server_id IS '服务器编号';
COMMENT ON COLUMN t_env_image.repository IS '镜像仓库路径';
COMMENT ON COLUMN t_env_image.tag IS '镜像标签';
COMMENT ON COLUMN t_env_image.image_id IS 'Docker 完整镜像 ID';
COMMENT ON COLUMN t_env_image.size IS '镜像大小，字节';
COMMENT ON COLUMN t_env_image.create_time IS '镜像创建时间，UTC';
COMMENT ON COLUMN t_env_image.update_time IS '采集时间，UTC';

CREATE TABLE IF NOT EXISTS t_env_image_layer (
    id BIGSERIAL PRIMARY KEY,
    image_id VARCHAR(128) NOT NULL,
    layer_order INTEGER NOT NULL,
    layer_digest VARCHAR(128) NOT NULL,
    layer_size BIGINT,
    create_time TIMESTAMP WITHOUT TIME ZONE,
    update_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uk_image_layer UNIQUE (image_id, layer_order),
    CONSTRAINT ck_image_layer_order CHECK (layer_order >= 1)
);
CREATE INDEX IF NOT EXISTS idx_image_id ON t_env_image_layer(image_id);
COMMENT ON TABLE t_env_image_layer IS 'Docker 镜像层明细';
COMMENT ON COLUMN t_env_image_layer.id IS '层明细编号';
COMMENT ON COLUMN t_env_image_layer.image_id IS 'Docker 完整镜像 ID';
COMMENT ON COLUMN t_env_image_layer.layer_order IS '从基础层开始的序号，从 1 起';
COMMENT ON COLUMN t_env_image_layer.layer_digest IS 'RootFS 层摘要';
COMMENT ON COLUMN t_env_image_layer.layer_size IS '层大小，字节';
COMMENT ON COLUMN t_env_image_layer.create_time IS '层创建时间，UTC';
COMMENT ON COLUMN t_env_image_layer.update_time IS '采集时间，UTC';
