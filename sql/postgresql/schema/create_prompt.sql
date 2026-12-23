-- 原地改名，保留数据、外键和序列。新旧表并存时拒绝猜测数据来源。
DO $rename$
BEGIN
    IF EXISTS (SELECT FROM pg_class WHERE relnamespace=current_schema()::regnamespace AND relname='t_prompt') THEN
        -- 热重载可能在旧表升级前已按新模型建立空表。只处理结构相同且无数据的空壳。
        IF EXISTS (SELECT FROM pg_class WHERE relnamespace=current_schema()::regnamespace AND relname='t_agent_prompt') THEN
            LOCK TABLE t_prompt, t_agent_prompt IN ACCESS EXCLUSIVE MODE;
            IF EXISTS (SELECT FROM t_agent_prompt) OR
               (SELECT array_agg((attname,atttypid,atttypmod) ORDER BY attnum) FROM pg_attribute
                WHERE attrelid='t_prompt'::regclass AND attnum>0 AND NOT attisdropped)
               IS DISTINCT FROM
               (SELECT array_agg((attname,atttypid,atttypmod) ORDER BY attnum) FROM pg_attribute
                WHERE attrelid='t_agent_prompt'::regclass AND attnum>0 AND NOT attisdropped) THEN
                RAISE EXCEPTION '提示词新旧表同时存在且无法安全合并，已停止';
            END IF;
            DROP TABLE t_agent_prompt RESTRICT;
        END IF;
        ALTER TABLE t_prompt RENAME TO t_agent_prompt;
        IF EXISTS (SELECT FROM pg_index WHERE indrelid='t_agent_prompt'::regclass
                   AND indexrelid=to_regclass('idx_create_time')) THEN
            ALTER INDEX idx_create_time RENAME TO ix_agent_prompt_create_time;
        END IF;
    END IF;
END $rename$;

-- 系统设置提示词
CREATE TABLE IF NOT EXISTS t_agent_prompt (
    id BIGSERIAL PRIMARY KEY,
    cat_l1_id VARCHAR(64) NOT NULL,
    cat_l1_name VARCHAR(128) NOT NULL,
    cat_l2_id VARCHAR(64) NOT NULL,
    cat_l2_name VARCHAR(128) NOT NULL,
    content VARCHAR(5000) NOT NULL,
    create_by VARCHAR(64) NOT NULL,
    create_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    update_time TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT ck_prompt_content_not_blank CHECK (btrim(content) <> '')
);
CREATE INDEX IF NOT EXISTS ix_agent_prompt_create_time ON t_agent_prompt (create_time);

COMMENT ON TABLE t_agent_prompt IS '系统设置提示词';
COMMENT ON COLUMN t_agent_prompt.id IS '提示词编号';
COMMENT ON COLUMN t_agent_prompt.cat_l1_id IS '工作台一级节点编码';
COMMENT ON COLUMN t_agent_prompt.cat_l1_name IS '一级分类名称快照';
COMMENT ON COLUMN t_agent_prompt.cat_l2_id IS '工作台二级节点编码';
COMMENT ON COLUMN t_agent_prompt.cat_l2_name IS '二级分类名称快照';
COMMENT ON COLUMN t_agent_prompt.content IS '提示词正文';
COMMENT ON COLUMN t_agent_prompt.create_by IS '创建用户 ID';
COMMENT ON COLUMN t_agent_prompt.create_time IS '创建时间，UTC';
COMMENT ON COLUMN t_agent_prompt.update_time IS '修改时间，UTC';
