"""Offline update checks; no real AWS or SMTP calls."""
import os, sys, uuid, json, sqlite3, time, importlib.util
from pathlib import Path
import pytest
from datetime import date, timedelta
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from app.models import Base, Customer, Appointment
from app.services import booking_otp
from app.services.branded_email import otp_email_html, booking_email_html
from app.api.v1.auth import onboard_customer
from app.schemas.customer import CustomerOnboardRequest
from app.core.security import decode_access_token
from app.core.config import settings
from app.services.voice.orchestrator import VoiceSessionOrchestrator

@pytest.fixture
def db():
    engine=create_engine('sqlite:///:memory:');Base.metadata.create_all(engine)
    with Session(engine) as db:yield db
    engine.dispose()

@pytest.fixture
def mail(monkeypatch):
    sent=[]
    monkeypatch.setattr(booking_otp,'_secret',lambda:b'x'*32)
    monkeypatch.setattr(booking_otp,'limit_public_request',lambda *a:True)
    monkeypatch.setattr(booking_otp.secrets,'randbelow',lambda n:482951)
    monkeypatch.setattr(booking_otp,'_send_branded_email',lambda *args:sent.append(args))
    return sent

def test_duplicates_and_distinct_token_subjects(db,mail):
    r=CustomerOnboardRequest(full_name='Visitor One',phone='9876543210',email='visitor@example.com')
    a=onboard_customer(r,db);b=onboard_customer(r,db)
    c=onboard_customer(CustomerOnboardRequest(full_name='Another Visitor',phone=r.phone,email='different@example.com'),db)
    assert len({a.customer_id,b.customer_id,c.customer_id})==3
    assert db.scalar(select(func.count(Customer.id)))==3
    assert all(decode_access_token(x.access_token)['sub']==str(x.customer_id) and not x.is_verified for x in [a,b,c])
    assert not mail

def test_challenge_scope_expiry_and_one_time(mail):
    c=booking_otp.issue_challenge('one','Visitor','v@example.com','s','t',{'project_id':'P'})
    assert '482951' not in repr(c)
    assert c.verify(c.id,'482951','other','s')=='invalid'
    assert c.verify(c.id,'482951','one','other')=='invalid'
    assert c.verify(c.id,'000000','one','s')=='invalid'
    assert c.verify(c.id,'482951','one','s')=='verified'
    assert c.verify(c.id,'482951','one','s')=='invalid'
    c=booking_otp.issue_challenge('one','Visitor','v@example.com','s','t',{})
    c.expires_at=time.monotonic()-1
    assert c.verify(c.id,'482951','one','s')=='expired'
    c=booking_otp.issue_challenge('one','Visitor','v@example.com','s','t',{})
    for _ in range(4): assert c.verify(c.id,'000000','one','s')=='invalid'
    assert c.verify(c.id,'000000','one','s')=='locked'
    assert not c.verified

def test_html_escaping_and_no_fake_confirmation():
    html=otp_email_html('482951',minutes=5,customer_name='<script>',booking={'property_name':'Property','visit_date':'2027-01-01','visit_time':'10 AM'})
    assert '&lt;script&gt;' in html and 'not yet confirmed' in html and '482951' in html
    assert 'VIS-123' in booking_email_html({'visiting_id':'VIS-123','customer_name':'Guest','property_name':'Property','property_address':'Address'})

class FakeDriver:
    async def send_booking_notice(self,session_id,notice): self.notice=notice
    async def send_audio_chunk(self,session_id,pcm):self.pcm=pcm

@pytest.mark.asyncio
async def test_actual_booking_waits_for_valid_otp(db,mail,monkeypatch):
    monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',False)
    customer=Customer(full_name='Visitor One',phone='9876543210',email='v@example.com',is_verified=False);db.add(customer);db.commit()
    from app.services.real_estate.demo_dataset import DemoDatasetService
    dataset=DemoDatasetService.get_instance();project=dataset.get_property_details('BM-0006')
    assert project and project['project_id']=='BM-0006'
    driver=FakeDriver();o=VoiceSessionOrchestrator('session-test',driver,db,customer_id=customer.id,is_verified=False);o.is_active=True
    messages=[]
    async def emit(text):messages.append(json.loads(text))
    args={'project_id':'BM-0006','property_name':project['project_name'],'visit_date':(date.today()+timedelta(days=3)).isoformat(),'visit_time':'10:00 AM'}
    await o._execute_approved_booking('turn-1',args,emit)
    assert o._booking_otp is not None, o._approved_booking_response
    assert db.scalar(select(func.count(Appointment.id)))==0 and len(mail)==1
    challenge=o._booking_otp.id
    await o.handle_incoming_audio(b'\x01\x02');assert driver.pcm==b'\0\0'
    await o.confirm_booking_otp(challenge,'000000',emit);assert db.scalar(select(func.count(Appointment.id)))==0
    await o.confirm_booking_otp(challenge,'482951',emit)
    assert db.scalar(select(func.count(Appointment.id)))==1, messages
    booking=db.scalar(select(Appointment));assert booking.customer_id==customer.id and booking.visiting_id
    assert len(mail)==2 and booking.visiting_id in mail[1][2]
    assert '482951' not in str(messages) and '482951' not in str(o.transcript_entries)
    await o.confirm_booking_otp(challenge,'482951',emit);assert db.scalar(select(func.count(Appointment.id)))==1 and len(mail)==2

@pytest.mark.asyncio
async def test_smtp_failure_does_not_book(db,mail,monkeypatch):
    monkeypatch.setattr(settings,'DRY_RUN_TEST_MODE',False)
    customer=Customer(full_name='Visitor',phone='9876543210',email='v@example.com',is_verified=False);db.add(customer);db.commit()
    o=VoiceSessionOrchestrator('session-test',FakeDriver(),db,customer_id=customer.id);o.is_active=True
    async def emit(text):pass
    def fail(*a):raise booking_otp.OTPDeliveryError('smtp failed')
    monkeypatch.setattr(booking_otp,'issue_challenge',fail)
    monkeypatch.setattr(o,'_validate_booking_proposal',lambda args:None)
    await o._execute_approved_booking('turn-1',{'project_id':'P'},emit)
    assert o._booking_otp is None and db.scalar(select(func.count(Appointment.id)))==0

def test_migration_keeps_rows(tmp_path):
    source=Path(__file__).resolve().parents[2]/'tools/migrate_customer_contacts.py'
    spec=importlib.util.spec_from_file_location('migration',source);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    path=tmp_path/'old.sqlite';backup=tmp_path/'backup.sqlite'
    with sqlite3.connect(path) as c:
        c.executescript('CREATE TABLE customers(id TEXT PRIMARY KEY,full_name TEXT,phone TEXT,email TEXT,is_verified BOOLEAN);CREATE UNIQUE INDEX ix_customers_phone ON customers(phone);INSERT INTO customers VALUES("one","One","123456789","x@example.com",0);')
    mod.migrate(path,backup,True)
    with sqlite3.connect(path) as c:
        c.execute('INSERT INTO customers VALUES("two","Two","123456789","x@example.com",0)');assert c.execute('SELECT COUNT(*) FROM customers').fetchone()[0]==2
    with sqlite3.connect(backup) as c:assert c.execute('SELECT COUNT(*) FROM customers').fetchone()[0]==1


def test_existing_customer_email_only_and_double_click_guard(db, mail):
    from app.schemas.customer import CustomerOnboardRequest as Req
    # Create an older customer with the same email
    older = onboard_customer(Req(onboarding_mode='new', full_name='Original Owner', phone='9876543210', email='shared@example.com'), db)
    # Existing Customer email-only onboarding must NOT return older customer's PII or ID
    guest = onboard_customer(Req(onboarding_mode='existing', email='shared@example.com', submission_id='sub-1'), db)
    assert guest.customer_id != older.customer_id
    assert guest.full_name == '' and guest.phone == '' and guest.email == 'shared@example.com'
    assert not guest.is_verified
    # Accidental double-click with same submission_id returns same session without creating a 3rd DB row
    dup_click = onboard_customer(Req(onboarding_mode='existing', email='shared@example.com', submission_id='sub-1'), db)
    assert dup_click.customer_id == guest.customer_id
    assert db.scalar(select(func.count(Customer.id))) == 2
    # Intentional new submission (new submission_id) creates a new independent record
    intentional = onboard_customer(Req(onboarding_mode='existing', email='shared@example.com', submission_id='sub-2'), db)
    assert intentional.customer_id != guest.customer_id
    assert db.scalar(select(func.count(Customer.id))) == 3
    assert not mail


@pytest.mark.asyncio
async def test_existing_customer_greeting_and_booking_contact_collection(db, mail, monkeypatch):
    monkeypatch.setattr(settings, 'DRY_RUN_TEST_MODE', False)
    customer = Customer(full_name='', phone='', email='guest@example.com', is_verified=False)
    db.add(customer)
    db.commit()
    o_guest = VoiceSessionOrchestrator('sess-guest', FakeDriver(), db, customer_id=customer.id, is_verified=False)
    assert "Welcome! I'm your property assistant. How can I help you today?" in o_guest._build_system_preamble()
    assert "Welcome, " not in o_guest._build_system_preamble()

    o_named = VoiceSessionOrchestrator('sess-named', FakeDriver(), db, customer_id=customer.id, is_verified=False)
    o_named.customer_name = "Shyam"
    assert "Welcome, Shyam! I'm your property assistant. How can I help you today?" in o_named._build_system_preamble()

    from app.services.real_estate.demo_dataset import DemoDatasetService
    project = DemoDatasetService.get_instance().get_property_details('BM-0006')
    o_guest.is_active = True
    messages = []
    async def emit(text): messages.append(json.loads(text))
    visit_date = (date.today() + timedelta(days=4)).isoformat()
    # First attempt without name/phone must NOT issue OTP
    await o_guest._execute_approved_booking('turn-1', {'project_id': 'BM-0006', 'property_name': project['project_name'], 'visit_date': visit_date, 'visit_time': '10:00 AM'}, emit)
    assert o_guest._booking_otp is None and len(mail) == 0
    assert o_guest._approved_booking_response.data.get('missing_contact_details') is True
    # Provide name and phone during booking -> OTP issued with exact subject
    o_guest._approved_booking_response = None
    await o_guest._execute_approved_booking('turn-2', {'project_id': 'BM-0006', 'property_name': project['project_name'], 'visit_date': visit_date, 'visit_time': '10:00 AM', 'customer_name': 'Guest Visitor', 'contact_number': '9876501234'}, emit)
    assert o_guest._booking_otp is not None and len(mail) == 1
    assert mail[0][1] == 'Verify Your Site Visit | Brainmagic Real Estate AI'
    await o_guest.confirm_booking_otp(o_guest._booking_otp.id, '482951', emit)
    assert len(mail) == 2 and mail[1][1] == 'Site Visit Confirmed | Brainmagic Real Estate AI'
