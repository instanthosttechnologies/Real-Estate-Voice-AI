"""Database-backed, one-use recovery of disconnected platform search preferences.
Active claims never expire automatically: an orphan requires operational reconciliation.
No transaction replay, provider state, transcript restoration or automatic crash takeover.
Optional active snapshots can be consumed into a distinct fresh session; the old claim is never stolen.
"""
import hashlib
import json
import time
import uuid
from sqlalchemy import select, update, delete, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.models.voice_read_checkpoint import VoiceReadCheckpoint as Row
from app.core.security import encrypt_transcript, decrypt_transcript
from app.services.voice.recovery import ReadRecoveryStore

class SharedReadRecovery:
    def __init__(self,bind,session_id,scope,clock=time.time):
        self.bind=bind; self.scope=scope; self.clock=clock
        self.session_key=hashlib.sha256(session_id.encode()).hexdigest()
        self.scope_key=hashlib.sha256(json.dumps([str(x) if x is not None else None for x in scope]).encode()).hexdigest()
        self.owner=uuid.uuid4().hex; self.claimed=False

    def claim(self,resume):
        """Atomically claim the same session across workers; return (accepted, checkpoint)."""
        if resume and self.scope[2] is not None: return False,None
        now=int(self.clock())
        try:
            with Session(self.bind) as db:
                db.execute(delete(Row).where(Row.state=='ready',Row.expires_at<=now))
                db.execute(update(Row).where(Row.state=='active',Row.expires_at>0,Row.expires_at<=now).values(ciphertext='',expires_at=0))
                row=db.get(Row,self.session_key)
                checkpoint=None
                if row is None:
                    if resume: return False,None
                    # Never evict an active claim. Bound retained rows; fail closed if full.
                    if db.scalar(select(func.count()).select_from(Row))>=4096: return False,None
                    db.add(Row(session_key=self.session_key,scope_key=self.scope_key,owner=self.owner,state='active',expires_at=0,ciphertext=''))
                else:
                    if row.scope_key!=self.scope_key or row.state!='ready' or row.expires_at<=now: return False,None
                    if resume:
                        data=json.loads(decrypt_transcript(row.ciphertext))
                        if not isinstance(data,dict): return False,None
                        if data.get('session_key')!=self.session_key or data.get('scope_key')!=self.scope_key: return False,None
                        # Revalidate with the same bounded in-memory schema; do not trust DB contents blindly.
                        payload=data['checkpoint']; temp=ReadRecoveryStore()
                        if not temp.save('validated',self.scope,payload['requirements'],payload['turn_counter'],payload['turn_epoch'],payload.get('history'),payload.get('references')): return False,None
                        checkpoint=temp.take('validated',self.scope)
                    changed=db.execute(update(Row).where(Row.session_key==self.session_key,Row.scope_key==self.scope_key,Row.state=='ready',Row.owner==row.owner,Row.expires_at>now).values(owner=self.owner,state='active',expires_at=0,ciphertext=''))
                    if changed.rowcount!=1: return False,None
                db.commit(); self.claimed=True
                return True,checkpoint
        except (SQLAlchemyError,ValueError,TypeError,KeyError,OverflowError):
            return False,None

    def release(self,snapshot=None):
        if not self.claimed: return False
        checkpoint=None
        if snapshot is not None:
            temp=ReadRecoveryStore()
            if temp.save('validated',self.scope,*snapshot): checkpoint=temp.take('validated',self.scope)
        try:
            with Session(self.bind) as db:
                where=(Row.session_key==self.session_key,Row.scope_key==self.scope_key,Row.owner==self.owner,Row.state=='active')
                if checkpoint is None:
                    changed=db.execute(delete(Row).where(*where))
                else:
                    encoded=encrypt_transcript(json.dumps({'session_key':self.session_key,'scope_key':self.scope_key,'checkpoint':checkpoint},ensure_ascii=False))
                    changed=db.execute(update(Row).where(*where).values(state='ready',expires_at=int(self.clock())+120,ciphertext=encoded))
                db.commit();self.claimed=False
                return changed.rowcount==1
        except SQLAlchemyError: return False


    def store_active(self,snapshot):
        """Persist a verified platform read checkpoint without releasing ownership."""
        if not self.claimed or self.scope[2] is not None or self.scope[3] is not True: return False
        try:
            temp=ReadRecoveryStore()
            if not temp.save('validated',self.scope,*snapshot): return False
            checkpoint=temp.take('validated',self.scope)
            encoded=encrypt_transcript(json.dumps({'session_key':self.session_key,'scope_key':self.scope_key,'checkpoint':checkpoint},ensure_ascii=False))
            with Session(self.bind) as db:
                changed=db.execute(update(Row).where(Row.session_key==self.session_key,Row.scope_key==self.scope_key,
                    Row.owner==self.owner,Row.state=='active').values(expires_at=int(self.clock())+120,ciphertext=encoded))
                db.commit();return changed.rowcount==1
        except (SQLAlchemyError,ValueError,TypeError,KeyError,OverflowError):return False

    def claim_from_active(self,source_session_id):
        """Consume an unexpired read snapshot into a *new* independent session.
        The source may have crashed or still be alive. Never release or transfer its
        ownership, transcript or pending actions. No automatic retry or takeover.
        """
        if self.claimed or self.scope[2] is not None or self.scope[3] is not True: return False,None
        if not isinstance(source_session_id,str) or not 1<=len(source_session_id)<=255 or not source_session_id.isprintable():return False,None
        source_key=hashlib.sha256(source_session_id.encode()).hexdigest()
        if source_key==self.session_key:return False,None
        now=int(self.clock())
        try:
            with Session(self.bind) as db:
                if db.get(Row,self.session_key) is not None:return False,None
                row=db.get(Row,source_key)
                if row is None or row.scope_key!=self.scope_key or row.state!='active' or row.expires_at<=now or not row.ciphertext:return False,None
                data=json.loads(decrypt_transcript(row.ciphertext))
                if data.get('session_key')!=source_key or data.get('scope_key')!=self.scope_key:return False,None
                payload=data['checkpoint'];temp=ReadRecoveryStore()
                if not temp.save('validated',self.scope,payload['requirements'],payload['turn_counter'],payload['turn_epoch'],payload.get('history'),payload.get('references')):return False,None
                checkpoint=temp.take('validated',self.scope)
                changed=db.execute(update(Row).where(Row.session_key==source_key,Row.scope_key==self.scope_key,Row.owner==row.owner,
                    Row.state=='active',Row.expires_at>now,Row.ciphertext==row.ciphertext).values(ciphertext='',expires_at=0))
                if changed.rowcount!=1:return False,None
                db.execute(delete(Row).where(Row.state=='ready',Row.expires_at<=now))
                if db.scalar(select(func.count()).select_from(Row))>=4096:return False,None
                db.add(Row(session_key=self.session_key,scope_key=self.scope_key,owner=self.owner,state='active',expires_at=0,ciphertext=''))
                db.commit();self.claimed=True;return True,checkpoint
        except (SQLAlchemyError,ValueError,TypeError,KeyError,AttributeError,OverflowError):return False,None
