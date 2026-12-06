"""后端：本地 HTTP API + 状态组装 + 业务动作。

一个进程、一条写路径：
    HTTP ──► actions（业务）──► Store（唯一写者，原子写 JSON）
所有前端（主界面、桌宠、提醒窗、Edge fallback）都通过同一条 HTTP 接口读写，
序列化加一把锁，保证不会两个进程同时写 data.json。
"""
