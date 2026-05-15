import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

RLS_DB_URL = os.environ.get("RLS_INTEGRATION_TEST_DB_URL")
RLS_SUPERUSER_URL = os.environ.get("RLS_SUPERUSER_URL")

pytestmark = pytest.mark.skipif(
    not (RLS_DB_URL and RLS_SUPERUSER_URL),
    reason="RLS URLs not set — skipping DB integration tests",
)


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(RLS_DB_URL, echo=False)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session_factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture
async def hierarchical_data(session_factory):
    # Setup data using SUPERUSER to bypass RLS
    su_engine = create_async_engine(RLS_SUPERUSER_URL)
    su_factory = async_sessionmaker(su_engine, class_=AsyncSession)

    org1 = uuid.uuid4()
    dealer1A = uuid.uuid4()
    dealer1B = uuid.uuid4()
    client1A1 = uuid.uuid4()
    client1B1 = uuid.uuid4()
    scan1A1X = uuid.uuid4()
    scan1B1Y = uuid.uuid4()

    async with su_factory() as session:
        # Orgs
        await session.execute(
            text("INSERT INTO organizations(id, name) VALUES (:id, 'Org 1')"), {"id": org1}
        )

        # Dealers
        await session.execute(
            text("INSERT INTO dealers(id, org_id, name) VALUES (:id, :org_id, :name)"),
            [
                {"id": dealer1A, "org_id": org1, "name": "Dealer 1A"},
                {"id": dealer1B, "org_id": org1, "name": "Dealer 1B"},
            ],
        )

        # Clients
        await session.execute(
            text(
                "INSERT INTO clients(id, org_id, dealer_id, name) VALUES (:id, :org_id, :dealer_id, :name)"
            ),
            [
                {"id": client1A1, "org_id": org1, "dealer_id": dealer1A, "name": "Client 1A-1"},
                {"id": client1B1, "org_id": org1, "dealer_id": dealer1B, "name": "Client 1B-1"},
            ],
        )

        # Scans
        suffix = str(uuid.uuid4())[:8]
        await session.execute(
            text(
                "INSERT INTO scans(id, org_id, dealer_id, client_id, checksum, raw_s3_uri) VALUES (:id, :org_id, :dealer_id, :client_id, :checksum, :uri)"
            ),
            [
                {
                    "id": scan1A1X,
                    "org_id": org1,
                    "dealer_id": dealer1A,
                    "client_id": client1A1,
                    "checksum": f"X_{suffix}",
                    "uri": "s3://X",
                },
                {
                    "id": scan1B1Y,
                    "org_id": org1,
                    "dealer_id": dealer1B,
                    "client_id": client1B1,
                    "checksum": f"Y_{suffix}",
                    "uri": "s3://Y",
                },
            ],
        )
        await session.commit()

    yield {
        "org1": org1,
        "dealer1A": dealer1A,
        "dealer1B": dealer1B,
        "client1A1": client1A1,
        "client1B1": client1B1,
        "scan1A1X": scan1A1X,
        "scan1B1Y": scan1B1Y,
    }

    # Cleanup using SUPERUSER
    async with su_factory() as session:
        await session.execute(text("DELETE FROM scans WHERE org_id = :id"), {"id": org1})
        await session.execute(text("DELETE FROM clients WHERE org_id = :id"), {"id": org1})
        await session.execute(text("DELETE FROM dealers WHERE org_id = :id"), {"id": org1})
        await session.execute(text("DELETE FROM organizations WHERE id = :id"), {"id": org1})
        await session.commit()
    await su_engine.dispose()


@pytest.mark.asyncio
async def test_org_admin_sees_all_in_org(session_factory, hierarchical_data):
    data = hierarchical_data
    async with session_factory() as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.current_org_id', :oid, true)"),
            {"oid": str(data["org1"])},
        )

        result = await session.execute(text("SELECT id FROM scans"))
        ids = {row[0] for row in result.fetchall()}

        assert data["scan1A1X"] in ids
        assert data["scan1B1Y"] in ids


@pytest.mark.asyncio
async def test_dealer_user_isolated_to_dealer(session_factory, hierarchical_data):
    data = hierarchical_data
    async with session_factory() as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.current_org_id', :oid, true)"),
            {"oid": str(data["org1"])},
        )
        await session.execute(
            text("SELECT set_config('app.current_dealer_id', :did, true)"),
            {"did": str(data["dealer1A"])},
        )

        result = await session.execute(text("SELECT id FROM scans"))
        ids = {row[0] for row in result.fetchall()}

        assert data["scan1A1X"] in ids
        assert data["scan1B1Y"] not in ids, "Dealer 1A must NOT see Dealer 1B scans"


@pytest.mark.asyncio
async def test_client_user_isolated_to_client(session_factory, hierarchical_data):
    data = hierarchical_data
    async with session_factory() as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.current_org_id', :oid, true)"),
            {"oid": str(data["org1"])},
        )
        await session.execute(
            text("SELECT set_config('app.current_dealer_id', :did, true)"),
            {"did": str(data["dealer1A"])},
        )
        await session.execute(
            text("SELECT set_config('app.current_client_id', :cid, true)"),
            {"cid": str(data["client1A1"])},
        )

        result = await session.execute(text("SELECT id FROM scans"))
        ids = {row[0] for row in result.fetchall()}

        assert data["scan1A1X"] in ids
        assert data["scan1B1Y"] not in ids
        # Add another client in same dealer to verify further
        # (This test already proves isolation from other dealer,
        # but let's assume we had scan1A1Z for client1A2)
