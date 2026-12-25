from __future__ import annotations
from dataclasses import replace
from pathlib import Path
import pytest
from garment_quote_agent import services
from garment_quote_agent.config import settings

@pytest.fixture(autouse=True)
def reset():
    services._reset_health_cache()
    yield
    services._reset_health_cache()

def test_probe_success_and_cache(monkeypatch):
    calls=[]
    async def ping():
        calls.append('chat'); return '连接正常'
    async def embed(texts):
        calls.append(texts); return [[.1,.2,.3]]
    monkeypatch.setattr(services,'_ping_chat',ping)
    monkeypatch.setattr(services,'embed_texts',embed)
    import asyncio
    async def run():
        a=await services.health_check(); b=await services.health_check(); return a,b
    a,b=asyncio.run(run())
    assert a['chat'] and a['embedding'] and a['embedding_dimensions']==3
    assert a['cached'] is False and b['cached'] is True
    assert len(calls)==2

def test_unconfigured_key_not_sent(monkeypatch):
    import asyncio
    async def no_ping(): raise AssertionError('must not ping without key')
    async def embed(texts): return [[1.0]]
    monkeypatch.setattr(services,'settings',replace(settings,ark_api_key=''))
    monkeypatch.setattr(services,'_ping_chat',no_ping)
    monkeypatch.setattr(services,'embed_texts',embed)
    result=asyncio.run(services.health_check())
    assert result['chat_status']=='unconfigured' and result['embedding'] is True
    assert 'api_key' not in str(result).lower()

def test_failures_are_independent(monkeypatch):
    import asyncio
    async def ping(): raise services.ModelServiceError('模型请求失败：TimeoutError')
    async def embed(texts): return [[1.0]]
    monkeypatch.setattr(services,'_ping_chat',ping)
    monkeypatch.setattr(services,'embed_texts',embed)
    result=asyncio.run(services.health_check())
    assert result['chat_status']=='unreachable' and result['embedding_status']=='reachable'
    assert result['chat_error']=='模型请求失败：TimeoutError'

def test_clamp_and_labels_cover_contract():
    from garment_quote_agent.rules import evaluate_advice, load_rules
    r=load_rules()
    adv=evaluate_advice(r,[])
    assert adv['advice']=='awaiting_evidence' and adv['missing_views']==['front','back'] and not adv['can_confirm']
