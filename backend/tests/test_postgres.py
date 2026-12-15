"""Requires an empty, dedicated PostgreSQL database; never use production URL."""
import os
import threading
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.db import Base
from app.models import Part, BOMLine
from app.main import save_line, LineInput

@pytest.mark.skipif(not os.getenv('TEST_POSTGRES_URL'),reason='TEST_POSTGRES_URL is not configured')
def test_concurrent_cycle():
    engine=create_engine(os.environ['TEST_POSTGRES_URL'])
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        a=Part(code='concurrent-a',name='a',supply='MAKE');b=Part(code='concurrent-b',name='b',supply='MAKE');s.add_all([a,b]);s.commit();ids=(a.id,b.id)
    barrier=threading.Barrier(2)
    def add(pair):
        with Session(engine,expire_on_commit=False) as s:
            barrier.wait()
            try: save_line(pair[0],LineInput(component_part_id=pair[1],quantity=1),s);return 'ok'
            except HTTPException as e: s.rollback();return e.status_code
    try:
        with ThreadPoolExecutor(2) as pool: assert sorted(map(str,pool.map(add,[ids,ids[::-1]])))==['400','ok']
    finally:
        with Session(engine) as s:
            for l in s.scalars(select(BOMLine).where(BOMLine.parent_part_id.in_(ids))): s.delete(l)
            s.flush()
            for p in s.scalars(select(Part).where(Part.id.in_(ids))): s.delete(p)
            s.commit()
