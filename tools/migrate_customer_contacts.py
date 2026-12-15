"""Offline, non-destructive SQLite migration for duplicate customer contacts."""
import argparse, sqlite3, sys
from pathlib import Path

def quote(name):
    return '"'+str(name).replace('"','""')+'"'

def migrate(path, backup, apply=False):
    path=Path(path).resolve();backup=Path(backup).resolve()
    if not path.is_file(): raise RuntimeError('Existing database file required; refusing to create one.')
    if path==backup or backup.exists(): raise RuntimeError('Backup path must be new and distinct.')
    c=sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=5)
    try:
        if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise RuntimeError('Database integrity check failed.')
        cols={x[1] for x in c.execute('PRAGMA table_info(customers)')}
        if not {'id','full_name','phone','email','is_verified'}<=cols:raise RuntimeError('Unexpected customer schema.')
        remove=[]
        for idx in c.execute('PRAGMA index_list(customers)').fetchall():
            name=idx[1];columns=[x[2] for x in c.execute('PRAGMA index_info('+quote(name)+')')]
            if idx[2] and columns in (['phone'],['email']):
                if idx[3]!='c' or idx[4]:raise RuntimeError('Unexpected UNIQUE constraint or partial index; manual migration required. Nothing changed.')
                remove.append((name,columns[0]))
        if not apply:
            print('CHECK OK. Unique contact indexes to replace:',[x[0] for x in remove]);return
        backup.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(backup) as dest:c.backup(dest)
        c.execute('BEGIN EXCLUSIVE')
        try:
            tables=[n for n, in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            before={n:c.execute('SELECT COUNT(*) FROM '+quote(n)).fetchone()[0] for n in tables}
            fk_before=c.execute('PRAGMA foreign_key_check').fetchall()
            for name,col in remove:
                c.execute('DROP INDEX '+quote(name))
                c.execute('CREATE INDEX '+quote(name)+' ON customers ('+quote(col)+')')
            if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise RuntimeError('Post-change integrity failed')
            if c.execute('PRAGMA foreign_key_check').fetchall()!=fk_before:raise RuntimeError('Foreign keys changed unexpectedly')
            after={n:c.execute('SELECT COUNT(*) FROM '+quote(n)).fetchone()[0] for n in tables}
            if after!=before:raise RuntimeError('Row count changed unexpectedly')
            c.commit();print('MIGRATION OK; existing row counts preserved. Backup:',backup)
        except BaseException:
            c.rollback();raise
    finally:c.close()

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--database',required=True);ap.add_argument('--backup',required=True);ap.add_argument('--apply',action='store_true');a=ap.parse_args()
    try:migrate(a.database,a.backup,a.apply)
    except Exception as e:print('STOP:',str(e),file=sys.stderr);sys.exit(1)
