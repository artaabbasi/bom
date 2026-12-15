from decimal import Decimal
from io import BytesIO
from openpyxl import load_workbook
import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from app.db import Base
from app.models import Part, BOMLine, Document, Category
from app.demo import seed_demo, PARTS, LINES, ROOT
from app.bom import calculate


def test_demo_persistence_shared_materials_and_documents(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'demo.db'))
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    with sessions.begin() as s:
        assert seed_demo(s, tmp_path/'storage')
    with sessions.begin() as s:
        assert not seed_demo(s, tmp_path/'storage')
        assert s.scalar(select(func.count()).select_from(Part)) == len(PARTS)
        assert s.scalar(select(func.count()).select_from(BOMLine)) == len(LINES)
        parts = {p.id:p for p in s.scalars(select(Part))}
        root = next(p for p in parts.values() if p.code == ROOT)
        report = calculate(parts, list(s.scalars(select(BOMLine))), root.id, Decimal(10))
        assert not report['incomplete']
        totals = {r['code']:r['total'] for r in report['totals']}
        for suffix, need in {'200':'30','RM01':'29.8','RM02':'9.6','RM03':'6.2','P04':'40',
                             'F01':'160','F03':'320','F04':'60','F06':'120','P11':'3.5'}.items():
            assert abs(totals['ES12-DEMO-'+suffix]-Decimal(need)) < Decimal('0.000000000001')
        docs = list(s.scalars(select(Document)))
        assert len(docs) == 2
        for doc in docs:
            content = (tmp_path/'storage'/doc.key).read_bytes()
            assert len(content) == doc.size
            if doc.original.endswith('.xlsx'):
                assert load_workbook(BytesIO(content)).sheetnames == ['راهنما و منابع','فهرست اقلام','روابط BOM']
            else: assert content.startswith(b'%PDF')
    engine.dispose()


@pytest.mark.parametrize('existing', ['part','category'])
def test_demo_refuses_to_change_other_catalogs(tmp_path, existing):
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    with sessions.begin() as s:
        if existing == 'part': s.add(Part(code='CUSTOMER-PART',name='existing'))
        else: s.add(Category(name='existing'))
    with sessions.begin() as s:
        with pytest.raises(ValueError): seed_demo(s, tmp_path/'storage')
        assert s.scalar(select(func.count()).select_from(Part)) == (1 if existing == 'part' else 0)
        assert s.scalar(select(func.count()).select_from(Category)) == (1 if existing == 'category' else 0)
    engine.dispose()
