import asyncio
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from db_core.session import create_engine, create_session_factory
from db_core.models.auth import Organization, User
from app.core.security import get_password_hash
from app.core.config import get_settings

async def seed():
    settings = get_settings()
    engine = create_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)
    
    async with session_factory() as db:
        # Create Org
        org_id = uuid.UUID('11111111-1111-1111-1111-111111111111')
        org = await db.get(Organization, org_id)
        if not org:
            org = Organization(id=org_id, name="Test Org", is_active=True)
            db.add(org)
            await db.flush()
            
        # Create User
        user = await db.execute("SELECT * FROM users WHERE email='admin@ags.local'")
        if not user.first():
            new_user = User(
                org_id=org_id,
                email="admin@ags.local",
                hashed_password=get_password_hash("admin"),
                role="super_admin",
                is_active=True
            )
            db.add(new_user)
        await db.commit()
        print("User admin@ags.local created successfully!")
        
asyncio.run(seed())
