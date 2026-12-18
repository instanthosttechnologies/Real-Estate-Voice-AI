"""Amazon-only Bedrock inference. No local provider, downloads or implicit fallback."""
import json
import re
from app.core.config import settings

REASONING_MODELS=frozenset({"amazon.nova-2-lite-v1:0", "us.amazon.nova-2-lite-v1:0", "eu.amazon.nova-2-lite-v1:0", "jp.amazon.nova-2-lite-v1:0", "global.amazon.nova-2-lite-v1:0", "amazon.nova-lite-v1:0"})
EMBEDDING_MODEL="amazon.nova-2-multimodal-embeddings-v1:0"
EMBEDDING_DIMENSION=256

def approved_reasoning_model(model):
    return isinstance(model,str) and model in REASONING_MODELS

def check_live():
    if settings.DISABLE_AWS_ACCESS or settings.DRY_RUN_TEST_MODE or settings.USE_MOCK_VOICE or not settings.LIVE_TEST_APPROVED:
        raise ValueError("Bedrock inference not approved in this runtime.")

def bedrock_client(region):
    check_live()
    if not isinstance(region,str) or not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-\d",region):
        raise ValueError("Approved AWS region required.")
    import boto3
    from botocore.config import Config
    # Explicit AWS endpoint prevents environment-provided custom endpoint substitution.
    session=boto3.Session(profile_name=settings.AWS_PROFILE,region_name=region)
    return session.client("bedrock-runtime",region_name=region,endpoint_url=f"https://bedrock-runtime.{region}.amazonaws.com",config=Config(connect_timeout=2,read_timeout=10,retries={"total_max_attempts":1},ignore_configured_endpoint_urls=True))

def amazon_model(model,instruction,data):
    if not settings.COMPANY_AWS_MODEL_AGENTS_ENABLED or not approved_reasoning_model(model):
        raise ValueError("Approved Amazon Nova reasoning required.")
    check_live()
    try:
        client=bedrock_client(settings.COMPANY_AWS_REASONING_REGION or settings.AWS_REGION)
        response=client.converse(modelId=model,system=[{"text":instruction}],messages=[{"role":"user","content":[{"text":json.dumps(data,ensure_ascii=False)}]}],inferenceConfig={"temperature":0,"maxTokens":160})
        blocks=response["output"]["message"]["content"]
        if response.get("stopReason")!="end_turn" or len(blocks)!=1 or set(blocks[0])!={"text"}:raise ValueError("Incomplete or unexpected model output.")
        content=blocks[0]["text"]
        if not isinstance(content,str) or len(content)>2048:raise ValueError("Invalid model response.")
        result=json.loads(content)
        if not isinstance(result,dict):raise ValueError("Invalid model response.")
        return result
    except Exception as exc:
        raise ValueError("Amazon model response unavailable or invalid.") from exc

def embed_text(text,purpose):
    if not settings.COMPANY_SEMANTIC_SEARCH_ENABLED or purpose not in ("GENERIC_INDEX","TEXT_RETRIEVAL") or not isinstance(text,str) or not 1<=len(text)<=3000:
        raise ValueError("Approved bounded Amazon embedding required.")
    check_live()
    try:
        client=bedrock_client(settings.COMPANY_AWS_EMBEDDING_REGION or settings.AWS_REGION)
        request={"schemaVersion":"nova-multimodal-embed-v1","taskType":"SINGLE_EMBEDDING","singleEmbeddingParams":{"embeddingPurpose":purpose,"embeddingDimension":EMBEDDING_DIMENSION,"text":{"truncationMode":"NONE","value":text}}}
        response=client.invoke_model(modelId=EMBEDDING_MODEL,body=json.dumps(request),accept="application/json",contentType="application/json")
        body=response["body"]
        try: raw=body.read(65537)
        finally: body.close()
        if len(raw)>65536:raise ValueError("Embedding response too large.")
        items=json.loads(raw)["embeddings"]
        if len(items)!=1 or items[0]["embeddingType"]!="TEXT" or "truncatedCharLength" in items[0]:raise ValueError("Incomplete embedding.")
        vector=items[0]["embedding"]
        if not isinstance(vector,list) or len(vector)!=EMBEDDING_DIMENSION:raise ValueError("Wrong embedding dimension.")
        from app.services.dataset.semantic_vectors import unit
        return unit(vector)
    except Exception as exc:
        raise ValueError("Amazon embedding unavailable or invalid.") from exc
