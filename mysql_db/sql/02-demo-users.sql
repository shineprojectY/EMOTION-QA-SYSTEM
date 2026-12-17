-- 课程联调用账号。重复执行保留已有账号的密码和角色。
INSERT INTO users (user_id, username, password_hash, role) VALUES
    ('u_stu_01', 'student', 'pbkdf2_sha256$600000$b9d065521a298a98469d7c123c0c472a$c9bb4d1c6899aa0545eca5edb5b2c40fd7515a4df3b1ff6bc0b3cb5aff0c7d27', 'student'),
    ('u_adm_01', 'admin', 'pbkdf2_sha256$600000$52f07ed5f6f53ba41e4fa273591ee647$268135e4589fdd1f3825329f75d33e32744277cc956d333b8dfa6853afdf9a75', 'admin')
ON DUPLICATE KEY UPDATE user_id = users.user_id;
