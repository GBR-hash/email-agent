import aiomysql
import uuid
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel

# ========================================
# 1. 配置部分 - 请根据你的实际情况修改
# ========================================
DB_CONFIG = {
    "host": "localhost",  # 数据库地址
    "user": "root",  # 数据库用户名
    "password": "1234",  # 数据库密码
    "db": "lc-db",  # 数据库名 (请确保该数据库已创建)
    "charset": "utf8mb4",
    "autocommit": True  # 建议开启自动提交
}


# ========================================
# 2. Pydantic 模型 (保持不变)
# ========================================
class SessionCreate(BaseModel):
    """创建会话的请求模型"""
    user_id: str
    biz_type: str
    name: str


class SessionResponse(BaseModel):
    """会话响应模型"""
    thread_id: str
    user_id: str
    biz_type: str
    name: str
    created_at: str
    updated_at: str


# ========================================
# 3. 数据库连接与初始化 (修复导入和资源管理)
# ========================================
async def get_db_connection():
    """获取 MySQL 异步数据库连接"""
    return await aiomysql.connect(**DB_CONFIG)


async def init_db():
    """
    初始化数据库，创建 sessions 表。
    注意：在 MySQL 中，我们通常指定字符集为 utf8mb4 以支持 emoji。
    """
    conn = await get_db_connection()
    cursor = await conn.cursor()
    create_table_query = """
                         CREATE TABLE IF NOT EXISTS sessions \
                         ( \
                             thread_id \
                             VARCHAR \
                         ( \
                             36 \
                         ) PRIMARY KEY,
                             user_id VARCHAR \
                         ( \
                             255 \
                         ) NOT NULL,
                             biz_type VARCHAR \
                         ( \
                             255 \
                         ) NOT NULL,
                             name TEXT NOT NULL,
                             created_at DATETIME NOT NULL,
                             updated_at DATETIME NOT NULL,
                             INDEX idx_user_id \
                         ( \
                             user_id \
                         ),
                             INDEX idx_updated_at \
                         ( \
                             updated_at \
                         )
                             ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4; \
                         """
    try:
        await cursor.execute(create_table_query)
        print(" 数据库表初始化成功")
    except Exception as e:
        print(f" 数据库初始化失败: {e}")
    finally:
        await cursor.close()
        conn.close()


# ========================================
# 4. CRUD 操作 (修复语法，优化为使用上下文管理器)
# ========================================
async def create_session(session: SessionCreate) -> SessionResponse:
    """创建新会话"""
    conn = await get_db_connection()
    # 使用上下文管理器自动处理游标和连接的关闭
    async with conn.cursor() as cursor:
        thread_id = str(uuid.uuid4())
        now = datetime.now()
        insert_query = """
                       INSERT INTO sessions (thread_id, user_id, biz_type, name, created_at, updated_at)
                       VALUES (%s, %s, %s, %s, %s, %s) \
                       """
        try:
            await cursor.execute(insert_query, (
                thread_id,
                session.user_id,
                session.biz_type,
                session.name,
                now,
                now
            ))
            # 如果 autocommit=False，需要手动 commit
            if not conn.autocommit:
                await conn.commit()
        except Exception as e:
            await conn.rollback()
            raise e

    # 手动关闭连接
    conn.close()

    return SessionResponse(
        thread_id=thread_id,
        user_id=session.user_id,
        biz_type=session.biz_type,
        name=session.name,
        created_at=now.isoformat(),
        updated_at=now.isoformat()
    )


async def get_sessions(user_id: Optional[str] = None, biz_type: Optional[str] = None) -> List[SessionResponse]:
    """查询会话列表，支持按 user_id 和 biz_type 筛选"""
    conn = await get_db_connection()
    async with conn.cursor() as cursor:
        # 构建查询
        query = "SELECT thread_id, user_id, biz_type, name, created_at, updated_at FROM sessions"
        params = []
        conditions = []

        if user_id:
            conditions.append("user_id = %s")
            params.append(user_id)
        if biz_type:
            conditions.append("biz_type = %s")
            params.append(biz_type)

        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY updated_at DESC"

        try:
            await cursor.execute(query, params)
            rows = await cursor.fetchall()
        except Exception as e:
            print(f" 查询数据库出错: {e}")
            rows = []
        finally:
            # 确保连接关闭
            conn.close()

    # 转换结果
    sessions = []
    for row in rows:
        sessions.append(SessionResponse(
            thread_id=row[0],
            user_id=row[1],
            biz_type=row[2],
            name=row[3],
            created_at=row[4].isoformat() if hasattr(row[4], 'isoformat') else str(row[4]),
            updated_at=row[5].isoformat() if hasattr(row[5], 'isoformat') else str(row[5])
        ))
    return sessions


async def delete_session(thread_id: str) -> bool:
    """删除会话"""
    conn = await get_db_connection()
    async with conn.cursor() as cursor:
        delete_query = "DELETE FROM sessions WHERE thread_id = %s"
        try:
            await cursor.execute(delete_query, (thread_id,))
            if not conn.autocommit:
                await conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            await conn.rollback()
            print(f" 删除会话出错: {e}")
            return False
        finally:
            conn.close()