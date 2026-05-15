import os
from sqlalchemy import create_engine, text
engine = create_engine(os.environ['DATABASE_URL'])
with engine.begin() as conn:
    conn.execute(text("INSERT INTO organizations (id, name) VALUES ('11111111-1111-1111-1111-111111111111', 'Keyence Test Org') ON CONFLICT DO NOTHING"))
print('Done!')
