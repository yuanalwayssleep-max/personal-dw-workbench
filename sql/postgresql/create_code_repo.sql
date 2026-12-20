-- 代码仓库与知识笔记来源映射。依赖已有 knowledge_note 表，可重复执行。
BEGIN;
CREATE TABLE IF NOT EXISTS code_repo (
    id BIGSERIAL PRIMARY KEY,
    repo_url VARCHAR(512) NOT NULL,
    project_desc VARCHAR(1024) NOT NULL,
    default_branch VARCHAR(128) NOT NULL DEFAULT 'main',
    sync_status VARCHAR(16) NOT NULL DEFAULT 'WAITING',
    fail_reason VARCHAR(512),
    last_sync_time TIMESTAMP WITHOUT TIME ZONE,
    created_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uq_code_repo_url UNIQUE (repo_url),
    CONSTRAINT ck_code_repo_sync_status CHECK (sync_status IN ('WAITING','SYNCING','SUCCESS','FAILED'))
);
CREATE TABLE IF NOT EXISTS code_repo_note (
    note_id INTEGER PRIMARY KEY REFERENCES knowledge_note(id) ON DELETE CASCADE,
    repo_id BIGINT NOT NULL REFERENCES code_repo(id) ON DELETE CASCADE,
    file_path VARCHAR(2048) NOT NULL,
    CONSTRAINT uq_code_repo_note_path UNIQUE(repo_id, file_path)
);
CREATE INDEX IF NOT EXISTS ix_code_repo_note_repo ON code_repo_note(repo_id);
COMMENT ON TABLE code_repo IS '代码仓库知识库登记信息';
COMMENT ON COLUMN code_repo.id IS '仓库主键';
COMMENT ON COLUMN code_repo.repo_url IS '规范化的HTTP或HTTPS仓库地址，全局唯一';
COMMENT ON COLUMN code_repo.project_desc IS '项目描述';
COMMENT ON COLUMN code_repo.default_branch IS '同步分支，默认main';
COMMENT ON COLUMN code_repo.sync_status IS '同步状态：WAITING待同步、SYNCING同步中、SUCCESS成功、FAILED失败';
COMMENT ON COLUMN code_repo.fail_reason IS '失败原因，不保存仓库凭据或原始命令输出';
COMMENT ON COLUMN code_repo.last_sync_time IS '最近同步成功时间，UTC';
COMMENT ON COLUMN code_repo.created_time IS '登记时间，UTC';
COMMENT ON COLUMN code_repo.updated_time IS '最近修改时间，UTC';
COMMENT ON TABLE code_repo_note IS '仓库与知识笔记来源映射，用于重同步替换及删除清理';
COMMENT ON COLUMN code_repo_note.note_id IS '知识笔记主键';
COMMENT ON COLUMN code_repo_note.repo_id IS '来源仓库主键';
COMMENT ON COLUMN code_repo_note.file_path IS '源码相对路径，空串表示仓库元数据条目';
COMMIT;
