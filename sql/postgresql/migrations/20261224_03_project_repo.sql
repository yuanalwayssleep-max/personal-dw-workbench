-- 新库由 ORM 创建，已有项目保持未绑定。删除仓库不会删除项目。
ALTER TABLE t_project_workspace ADD COLUMN IF NOT EXISTS repo_id BIGINT
    CONSTRAINT fk_project_workspace_repo REFERENCES t_git_repo(id) ON DELETE SET NULL;
COMMENT ON COLUMN t_project_workspace.repo_id IS '项目代码仓库，关联 t_git_repo.id，空值表示未绑定';
CREATE INDEX IF NOT EXISTS ix_project_workspace_repo_id ON t_project_workspace(repo_id);
