import asyncio
import uuid
from sqlalchemy import select
from db_core.session import create_engine, create_session_factory
from db_core.models.auth import Organization, User
from app.core.security import hash_password
from app.core.config import get_settings

async def seed():
    settings = get_settings()
    # auth-service settings use asyncpg, which is correct for migrations and seeding here
    engine = create_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)
    
    org_id = uuid.UUID('11111111-1111-1111-1111-111111111111')
    email = "user@ags.com"
    
    async with session_factory() as session:
        # Create Org if missing
        org = await session.get(Organization, org_id)
        if not org:
            org = Organization(id=org_id, name="Test Organization")
            session.add(org)
            await session.flush()
        
        # Create/Update User
        stmt = select(User).where(User.email == email)
        result = await session.execute(stmt)
        user = result.scalar_one_or_none()
        
        pw_hash = hash_password("strongpassword123")
        
        if not user:
            user = User(org_id=org_id, email=email, password_hash=pw_hash, role="super_admin", is_active=True)
            session.add(user)
        else:
            user.password_hash = pw_hash
            user.role = "super_admin"
            user.is_active = True
            
        await session.commit()
        print(f"SUCCESS: User {email} seeded for Org {org_id}")

if __name__ == '__main__':
    asyncio.run(seed())
