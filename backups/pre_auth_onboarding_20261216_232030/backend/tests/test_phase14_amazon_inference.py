"""Offline Bedrock contract tests; never contact AWS."""
import io,json
import pytest
from app.core.config import settings
from app.services.agent import amazon_inference as ai,model_review
from app.services.dataset import semantic_vectors as sv
from test_phase14_core_collaboration import portal,BODY
from test_phase14_company_advisor import accounts
from test_phase14_company_visits import visit_portal

@pytest.fixture
def enabled(monkeypatch):
    for k,v in {'COMPANY_AWS_MODEL_AGENTS_ENABLED':True,'COMPANY_SEMANTIC_SEARCH_ENABLED':True,'DISABLE_AWS_ACCESS':False,'DRY_RUN_TEST_MODE':False,'USE_MOCK_VOICE':False,'LIVE_TEST_APPROVED':True}.items():monkeypatch.setattr(settings,k,v)

@pytest.mark.parametrize('flag,value',[('DISABLE_AWS_ACCESS',True),('DRY_RUN_TEST_MODE',True),('USE_MOCK_VOICE',True),('LIVE_TEST_APPROVED',False)])
def test_both_providers_refuse_unapproved_inference(enabled,monkeypatch,flag,value):
    monkeypatch.setattr(settings,flag,value)
    monkeypatch.setattr(ai,'bedrock_client',lambda *_:pytest.fail('Unexpected client'))
    with pytest.raises(ValueError):ai.amazon_model('amazon.nova-2-lite-v1:0','test',{})
    with pytest.raises(ValueError):ai.embed_text('flat','GENERIC_INDEX')

@pytest.mark.parametrize('model',['qwen3:4b','anthropic.claude','https://example.com/model','arn:aws:bedrock:custom',''])
def test_non_amazon_model_refused(enabled,monkeypatch,model):
    monkeypatch.setattr(ai,'bedrock_client',lambda *_:pytest.fail('Unexpected client'))
    with pytest.raises(ValueError):ai.amazon_model(model,'test',{})

@pytest.mark.parametrize('purpose',['GENERIC_INDEX','TEXT_RETRIEVAL'])
def test_nova_embeddings_request_response(enabled,monkeypatch,purpose):
    class Fake:
        def invoke_model(self,**kw):
            assert kw['modelId']==ai.EMBEDDING_MODEL and kw['contentType']=='application/json'
            body=json.loads(kw['body']);assert body=={'schemaVersion':'nova-multimodal-embed-v1','taskType':'SINGLE_EMBEDDING','singleEmbeddingParams':{'embeddingPurpose':purpose,'embeddingDimension':256,'text':{'truncationMode':'NONE','value':'flat Bangalore'}}}
            return {'body':io.BytesIO(json.dumps({'embeddings':[{'embeddingType':'TEXT','embedding':[2.]+[0.]*255}]}).encode())}
    monkeypatch.setattr(ai,'bedrock_client',lambda region:Fake())
    assert ai.embed_text('flat Bangalore',purpose)==[1.]+[0.]*255

@pytest.mark.parametrize('bad',[{'embeddingType':'IMAGE','embedding':[1.]*256},{'embeddingType':'TEXT','embedding':[1.]*255},{'embeddingType':'TEXT','embedding':[0.]*256},{'embeddingType':'TEXT','embedding':[float('nan')]*256},{'embeddingType':'TEXT','embedding':[1.]*256,'truncatedCharLength':2}])
def test_invalid_embedding_rejected(enabled,monkeypatch,bad):
    class Fake:
        def invoke_model(self,**kw):return {'body':io.BytesIO(json.dumps({'embeddings':[bad]}).encode())}
    monkeypatch.setattr(ai,'bedrock_client',lambda region:Fake())
    with pytest.raises(ValueError):ai.embed_text('flat','TEXT_RETRIEVAL')

def test_provider_revision_is_amazon_and_modes_distinct(enabled,monkeypatch):
    calls=[]
    monkeypatch.setattr(sv,'embed_text',lambda t,p:calls.append((t,p)) or [1.]+[0.]*255)
    p=sv.get_provider();p.encode(['index']);p.encode(['query'],purpose='TEXT_RETRIEVAL')
    assert p.revision.startswith(ai.EMBEDDING_MODEL) and calls==[('index','GENERIC_INDEX'),('query','TEXT_RETRIEVAL')]

def test_same_nova_model_two_roles(portal):
    db,co,*_=portal;calls=[]
    def provider(m,instruction,data):
        calls.append((m,instruction,data));return {'query':'Bengaluru apartment'} if len(calls)==1 else {'approved':True}
    result=model_review.collaborate(db,co[0].id,'flat Bangalore',BODY['filters'],planner='amazon.nova-2-lite-v1:0',reviewer='amazon.nova-2-lite-v1:0',provider=provider)
    assert result['found'] and len(calls)==2 and calls[0][1]!=calls[1][1]

@pytest.mark.parametrize('stop',['max_tokens','tool_use','content_filtered'])
def test_reasoning_incomplete_output_rejected(enabled,monkeypatch,stop):
    class Fake:
        def converse(self,**kw):return {'stopReason':stop,'output':{'message':{'content':[{'text':'{"approved":true}'}]}}}
    monkeypatch.setattr(ai,'bedrock_client',lambda region:Fake())
    with pytest.raises(ValueError):ai.amazon_model('amazon.nova-2-lite-v1:0','review',{})
