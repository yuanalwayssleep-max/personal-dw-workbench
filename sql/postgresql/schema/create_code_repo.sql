-- 代码仓库与知识笔记来源映射。依赖已有 t_kb_note 表，可重复执行。
BEGIN;
CREATE TABLE IF NOT EXISTS t_git_repo (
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
CREATE TABLE IF NOT EXISTS t_git_repo_note_rel (
    note_id INTEGER PRIMARY KEY REFERENCES t_kb_note(id) ON DELETE CASCADE,
    repo_id BIGINT NOT NULL REFERENCES t_git_repo(id) ON DELETE CASCADE,
    file_path VARCHAR(2048) NOT NULL,
    CONSTRAINT uq_code_repo_note_path UNIQUE(repo_id, file_path)
);
CREATE INDEX IF NOT EXISTS ix_code_repo_note_repo ON t_git_repo_note_rel(repo_id);
ALTER TABLE t_git_repo ADD COLUMN IF NOT EXISTS access_token TEXT;
COMMENT ON COLUMN t_git_repo.access_token IS '仓库GitHub访问凭据的Fernet密文，不通过接口回显';
COMMENT ON TABLE t_git_repo IS '代码仓库知识库登记信息';
COMMENT ON COLUMN t_git_repo.id IS '仓库主键';
COMMENT ON COLUMN t_git_repo.repo_url IS '规范化的HTTP或HTTPS仓库地址，全局唯一';
COMMENT ON COLUMN t_git_repo.project_desc IS '项目描述';
COMMENT ON COLUMN t_git_repo.default_branch IS '同步分支，默认main';
COMMENT ON COLUMN t_git_repo.sync_status IS '同步状态：WAITING待同步、SYNCING同步中、SUCCESS成功、FAILED失败';
COMMENT ON COLUMN t_git_repo.fail_reason IS '失败原因，不保存仓库凭据或原始命令输出';
COMMENT ON COLUMN t_git_repo.last_sync_time IS '最近同步成功时间，UTC';
COMMENT ON COLUMN t_git_repo.created_time IS '登记时间，UTC';
COMMENT ON COLUMN t_git_repo.updated_time IS '最近修改时间，UTC';
COMMENT ON TABLE t_git_repo_note_rel IS '仓库与知识笔记来源映射，用于重同步替换及删除清理';
COMMENT ON COLUMN t_git_repo_note_rel.note_id IS '知识笔记主键';
COMMENT ON COLUMN t_git_repo_note_rel.repo_id IS '来源仓库主键';
COMMENT ON COLUMN t_git_repo_note_rel.file_path IS '源码相对路径，空串表示仓库元数据条目';
COMMIT;
