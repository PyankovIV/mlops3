from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
    AsyncSession
)

from sqlalchemy import text

from .config import settings


engine = create_async_engine(
    settings.database_url,
    pool_size=10,
    max_overflow=5,
    pool_pre_ping=True
)

SessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False
)


async def check_database():
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))

    return True


async def get_session():
    async with SessionLocal() as session:
        yield session
