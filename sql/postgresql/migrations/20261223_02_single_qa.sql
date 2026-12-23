-- 不自动合并或删除历史会话。持锁后再检查，避免迁移期间新建重复会话。
LOCK TABLE t_qa_conversation IN SHARE ROW EXCLUSIVE MODE;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM t_qa_conversation GROUP BY user_id HAVING count(*) > 1) THEN
        RAISE EXCEPTION '存在同一用户的多个问答会话，请先确认历史会话处理方案';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 't_qa_conversation'::regclass
                   AND conname = 'uq_qa_conversation_user' AND contype = 'u') THEN
        ALTER TABLE t_qa_conversation ADD CONSTRAINT uq_qa_conversation_user UNIQUE (user_id);
    END IF;
END $$;
