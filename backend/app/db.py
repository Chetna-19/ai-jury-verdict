import os, uuid
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
engine=create_engine(os.getenv('DATABASE_URL','postgresql+psycopg://jury:jury@postgres/jury'),pool_pre_ping=True)
Session=sessionmaker(engine)
def uid(): return str(uuid.uuid4())
def query(sql, **params):
    with engine.begin() as c:
        r=c.execute(text(sql),params)
        return [dict(x) for x in r.mappings()] if r.returns_rows else []
def one(sql, **params):
    rows=query(sql,**params); return rows[0] if rows else None
def init():
    with engine.begin() as c:
        for s in open(__import__('pathlib').Path(__file__).with_name('schema.sql')).read().split(';'):
            if s.strip(): c.execute(text(s))
