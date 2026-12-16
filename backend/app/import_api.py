"""Atomic folder and document batches. No BOM relationships are inferred."""
import os, secrets
from pathlib import Path
from typing import Literal
from fastapi import Depends, Form, UploadFile, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select
from .main import app, db, editor, graph_lock, fail, get, DocInput
from .models import Part, Category, Document, ChangeRequest, ChangeUpload
from . import changes

class Node(BaseModel):
    model_config=ConfigDict(extra='forbid')
    key: str=Field(min_length=1,max_length=1000)
    parent: str|None=None
    kind: Literal['category','part']
    fields: dict

class Attachment(BaseModel):
    model_config=ConfigDict(extra='forbid')
    node: str
    title: str=Field(min_length=1,max_length=300)
    kind: str=Field(min_length=1,max_length=100)
    drawing: str=''
    revision: str=''

class Batch(BaseModel):
    model_config=ConfigDict(extra='forbid')
    mode: Literal['direct','draft']='draft'
    part_id: int|None=None
    nodes: list[Node]=Field(default_factory=list,max_length=1000)
    documents: list[Attachment]=Field(default_factory=list,max_length=500)

@app.post('/catalog/import')
async def import_batch(manifest:str=Form(...), files:list[UploadFile]=[], u=Depends(editor),s=Depends(db)):
    from .main import storage
    try: data=Batch.model_validate_json(manifest)
    except ValueError as exc: raise HTTPException(422,str(exc))
    if data.mode=='direct' and u.role!='admin':raise HTTPException(403,'ثبت مستقیم فقط برای مدیر مجاز است')
    if len(files)!=len(data.documents):fail('تعداد فایل‌ها و مشخصات یکسان نیست')
    if not data.nodes and not data.part_id:fail('حداقل یک پوشه یا قطعه لازم است')
    if data.part_id and (data.nodes or not data.documents):fail('ورود اسناد قطعه باید مستقل باشد')
    paths=[]
    try:
        staged=[]; seen=set()
        for file,meta in zip(files,data.documents):
            original=Path((file.filename or '').replace('\\','/')).name
            identity=(meta.node,original.casefold())
            if identity in seen:fail('فایل تکراری در دسته؛ نام فایل را اصلاح کنید')
            seen.add(identity)
            if Path(original).suffix.lower() not in os.getenv('ALLOWED_EXTENSIONS','.pdf,.png,.jpg,.jpeg,.docx,.xlsx,.dwg,.dxf,.step,.stp,.iges,.igs').split(','):fail('پسوند مجاز نیست: '+original)
            key=secrets.token_hex(24);path=storage.path(key);paths.append(path);size=0
            with path.open('wb') as out:
                while chunk:=await file.read(65536):
                    size+=len(chunk)
                    if size>int(os.getenv('MAX_UPLOAD_BYTES','20971520')):fail('حجم فایل بیش از حد مجاز است')
                    out.write(chunk)
            staged.append(dict(key=key,original=original,size=size))
        with graph_lock(s):
            mapped={};payloads={};codes=set();siblings=set()
            for node in data.nodes:
                if node.key in mapped:fail('مسیر پوشه تکراری است')
                if node.parent and (node.parent not in mapped or mapped[node.parent][0]!='category'):fail('والد باید دسته قبلی در فهرست باشد')
                payload=changes.normalize(node.kind,{'fields':node.fields})
                fields=payload['fields']
                if node.kind=='part':
                    code=fields['code']
                    if code in codes or s.scalar(select(Part.id).where(Part.code==code)):changes.conflict('کد تکراری: '+code)
                    codes.add(code)
                else:
                    identity=(node.parent,fields['name'].strip())
                    if identity in siblings:changes.conflict('نام دسته تکراری در یک والد')
                    siblings.add(identity)
                    if not node.parent and s.scalar(select(Category.id).where(Category.name==fields['name'],Category.parent_id==fields['parent_id'])):changes.conflict('دسته موجود است؛ نام یا مسیر را اصلاح کنید')
                if node.parent:
                    if data.mode=='direct':fields['parent_id' if node.kind=='category' else 'category_id']=mapped[node.parent][1]
                    else:payload['category_request_id']=mapped[node.parent][1]
                if data.mode=='direct':
                    item=changes.validate_and_apply(s,node.kind,None,payload);mapped[node.key]=(node.kind,item.id)
                else:
                    row=ChangeRequest(entity_type=node.kind,owner_id=u.id,owner_name=u.username,payload=payload,before=None)
                    s.add(row);s.flush();changes.event(s,row,u,'draft_created');mapped[node.key]=(node.kind,row.id)
                payloads[node.key]=payload
            if data.part_id:
                get(s,Part,data.part_id)
                payload=changes.editable_payload(changes.snapshot(s,'part',data.part_id))
                if data.mode=='draft':
                    row=ChangeRequest(entity_type='part',entity_id=data.part_id,owner_id=u.id,owner_name=u.username,before=changes.snapshot(s,'part',data.part_id),payload=payload)
                    s.add(row);s.flush();changes.event(s,row,u,'draft_created');mapped['part']=('part',row.id)
                else:mapped['part']=('part',data.part_id)
                payloads['part']=payload
            before=changes.snapshot(s,'part',data.part_id) if data.part_id and data.mode=='direct' else None
            for meta,stored in zip(data.documents,staged):
                if meta.node not in mapped or mapped[meta.node][0]!='part':fail('هر سند باید به یک پوشه قطعه متصل شود')
                target=mapped[meta.node][1];info=DocInput.model_validate(meta.model_dump(exclude={'node'})).model_dump()
                if data.part_id and s.scalar(select(Document.id).where(Document.part_id==data.part_id,Document.original==stored['original'])):changes.conflict('سند هم‌نام موجود است')
                if data.mode=='direct':
                    if s.scalar(select(Document.id).where(Document.part_id==target,Document.original==stored['original'])):changes.conflict('سند هم‌نام موجود است')
                    s.add(Document(part_id=target,**info,**stored))
                else:
                    upload=ChangeUpload(request_id=target,**stored);s.add(upload);s.flush()
                    row=get(s,ChangeRequest,target)
                    row.payload={**row.payload,'documents':[*row.payload.get('documents',[]),dict(upload_id=upload.id,**info)]}
            s.flush()
            if data.mode=='direct':
                for key,(kind,id) in mapped.items():changes.direct(s,kind,id,before if data.part_id else None)
            else:
                for kind,id in mapped.values():changes.event(s,get(s,ChangeRequest,id),u,'batch_imported')
            result={'mode':data.mode,'items':[{'key':key,'kind':kind,'id':id} for key,(kind,id) in mapped.items()]}
        return result
    except BaseException:
        s.rollback()
        for path in paths:path.unlink(missing_ok=True)
        raise
