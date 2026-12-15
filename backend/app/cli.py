import argparse, getpass, os
from sqlalchemy import select
from .db import Session
from .models import User
from .demo import seed_demo
from .main import password_hash
def main():
    parser=argparse.ArgumentParser(); parser.add_argument('command',choices=['admin','seed','demo-order']); parser.add_argument('--username',default='admin'); args=parser.parse_args()
    if args.command=='demo-order':
        from .demo import seed_demo_order
        with Session() as s:
            seed_demo_order(s,args.username)
        return
    with Session.begin() as s:
        if args.command=='admin':
            password=getpass.getpass('Password (10+ characters): ')
            if len(password)<10: raise SystemExit('Password too short')
            u=s.scalar(select(User).where(User.username==args.username))
            if u: u.password=password_hash(password); u.role='admin'
            else: s.add(User(username=args.username,password=password_hash(password),role='admin'))
        else:
            seed_demo(s, os.getenv('STORAGE_PATH','./storage'))
if __name__=='__main__': main()
