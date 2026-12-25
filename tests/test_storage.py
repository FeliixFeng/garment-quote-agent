from __future__ import annotations
from pathlib import Path
import json, shutil, sqlite3
import pytest
from garment_quote_agent.rules import evaluate_advice, load_rules
from garment_quote_agent.storage import CaseConflict, confirm_case, create_case, get_case, get_report, initialize, record_attempt

RULES=load_rules()

def obs(quality='clear', defects=(), summary='清晰可见。'):
    return {'quality':quality,'summary':summary,'defects':list(defects)}

def defect(kind='stain',severity='major',zone='primary'):
    return {'type':kind,'severity':severity,'zone':zone,'description':'可见异常'}

def test_new_database_preserves_old_archive(tmp_path):
    legacy=tmp_path/'app.db'
    with sqlite3.connect(legacy) as db:
        db.execute('CREATE TABLE consultations (user_text TEXT)')
        db.execute("INSERT INTO consultations VALUES ('历史消费顾问记录')")
    before=legacy.read_bytes()
    target=tmp_path/'inspection.db'
    initialize(target)
    assert target.is_file() and legacy.read_bytes()==before
    case=create_case(RULES,'A',target)
    assert case['case_no'].startswith('ZJ-') and case['status']=='collecting'
    with sqlite3.connect(target) as db:
        tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {'inspections','evidence','reports'}.issubset(tables)


def test_evidence_and_receipt_are_durable_and_archived_snapshot_frozen(tmp_path):
    target=tmp_path/'inspection.db'; initialize(target)
    case=create_case(RULES,'A',target)
    meta={'note':'已核对外观','original_name':'front.png','stored_name':'fake-name.png','mime':'image/png','size_bytes':10,'sha256':'a'*64,'observation_model':'mock'}
    updated, aid=record_attempt(case['id'],'front',obs(defects=[defect()]),ruleset=RULES,metadata=meta,garment_id='A',path=target)
    assert updated['status']=='collecting' and updated['advice']['rule_ids']==['EVI-01']
    assert updated['advice']['can_confirm'] is False
    with pytest.raises(CaseConflict): confirm_case(case['id'],decision='release',confirmer='质检员',reason='不完整',path=target)
    updated,bid=record_attempt(case['id'],'back',obs(),ruleset=RULES,metadata=meta|{'stored_name':'second.png'},garment_id='A',path=target)
    assert updated['status']=='awaiting_confirmation' and updated['advice']['advice']=='rework'
    assert updated['advice']['rule_ids']==['STAIN-01']
    assert len(updated['evidence'])==2
    result=confirm_case(case['id'],decision='rework',confirmer='李质检',reason='前胸污渍明显，送返修。',path=target)
    number=result['report_no']; first=get_report(number,path=target)
    assert first['status']=='archived' and first['actual_decision']=='rework'
    assert first['confirmation']['changed_from_advice'] is False
    assert first['archived_at'] and first['advice']['rule_ids']==['STAIN-01']
    with pytest.raises(CaseConflict): confirm_case(case['id'],decision='release',confirmer='另一人',reason='改写',path=target)
    with pytest.raises(CaseConflict):
        record_attempt(case['id'],'front',obs(),ruleset=RULES,metadata=meta,garment_id='A',path=target)
    assert get_report(number,path=target)==first
    count=get_case(case['id'],path=target)['evidence']
    assert [e['stored_name'] for e in count]==['fake-name.png','second.png']


def test_schema_guards_human_reason_and_status(tmp_path):
    target=tmp_path/'inspection.db'; initialize(target)
    case=create_case(RULES,'A',target)
    meta={'stored_name':'x.png','original_name':'x.png','mime':'image/png','size_bytes':10,'sha256':'x'}
    # A clear first view that already reports a stain still yields only coverage advice.
    c,_=record_attempt(case['id'],'front',obs(defects=[defect()]),ruleset=RULES,metadata=meta,garment_id='A',path=target)
    assert c['advice']['advice']=='awaiting_evidence' and not c['advice']['can_confirm']
    assert 'EVI-01' in c['advice']['rule_ids']
    with pytest.raises(CaseConflict): record_attempt(case['id'],'front',obs(),ruleset=RULES,metadata=meta,garment_id='A',path=target)
    c,_=record_attempt(case['id'],'back',obs(defects=[defect('loose_thread', 'minor','secondary')]),ruleset=RULES,metadata=meta,garment_id='A',path=target)
    assert c['advice']['advice']=='rework' and {'STAIN-01','THREAD-01'}.issubset(c['advice']['rule_ids'])
    for decision in ('downgrade','release'):
        with pytest.raises(ValueError): confirm_case(case['id'],decision=decision,confirmer='质检员',reason='',path=target)
    with pytest.raises(ValueError): confirm_case(case['id'],decision='rework',confirmer='',reason='有理由',path=target)
    with pytest.raises(ValueError): confirm_case(case['id'],decision='scrap',confirmer='质检员',reason='有理由',path=target)
    done=confirm_case(case['id'],decision='release',confirmer='周质检',reason='现场复看认定为光影，实际无该缺陷。',path=target)
    report=get_report(done['report_no'],path=target)
    assert report['confirmation']['changed_from_advice'] is True and report['actual_decision']=='release'
    assert report['confirmation']['reason'].startswith('现场复看')


def test_manual_review_cannot_confirm_or_append_and_bad_attempt_retained(tmp_path):
    target=tmp_path/'inspection.db'; initialize(target)
    case=create_case(RULES,'A',target)
    meta={'stored_name':'x.png','original_name':'x.png','mime':'image/jpeg','size_bytes':10,'sha256':'x'}
    # A blurry photo is kept as an attempt, but its defects are not usable evidence.
    blurry={'quality':'blurry','summary':'正面失焦','defects':[]}
    c,_=record_attempt(case['id'],'front',blurry,ruleset=RULES,metadata=meta,garment_id='A',path=target)
    assert c['evidence'][0]['defects']==[] and c['advice']['advice']=='awaiting_evidence'
    assert 'IMG-01' in c['advice']['rule_ids']
    with pytest.raises(CaseConflict): confirm_case(case['id'],decision='rework',confirmer='质检员',reason='强行出单',path=target)
    # Retry the same view with a clear photo, then submit another blurry one for back.
    meta2=meta|{'stored_name':'y.png'}
    c,_=record_attempt(case['id'],'front',obs(),ruleset=RULES,metadata=meta2,garment_id='A',path=target)
    assert len(c['evidence'])==2 and c['status']=='collecting'
    c,_=record_attempt(case['id'],'back',{'quality':'partial','summary':'背面未拍全','defects':[]},ruleset=RULES,metadata=meta2,garment_id='A',path=target)
    assert c['status']=='collecting' and c['advice']['advice']=='awaiting_evidence'
    assert len(c['evidence'])==3 and c['advice']['missing_views']==['back']
    with pytest.raises(CaseConflict): confirm_case(case['id'],decision='release',confirmer='质检员',reason='不完整',path=target)
    # back clear with unclassifiable other -> manual review gate, never confirmable
    c,_=record_attempt(case['id'],'back',obs(defects=[defect('other','minor','primary')]),ruleset=RULES,metadata=meta2|{'stored_name':'z.png'},garment_id='A',path=target)
    assert c['status']=='manual_review' and c['advice']['advice']=='manual_review' and c['advice']['can_confirm'] is False
    with pytest.raises(CaseConflict): confirm_case(case['id'],decision='rework',confirmer='周质检',reason='强行出单',path=target)
    with pytest.raises(CaseConflict): record_attempt(case['id'],'front',obs(),ruleset=RULES,metadata=meta,garment_id='A',path=target)


def test_down_grade_approval_required_even_when_adopting(tmp_path):
    target=tmp_path/'inspection.db'; initialize(target)
    case=create_case(RULES,'A',target)
    meta={'stored_name':'x.png','original_name':'x.png','mime':'image/png','size_bytes':10,'sha256':'x'}
    record_attempt(case['id'],'front',obs(),ruleset=RULES,metadata=meta,garment_id='A',path=target)
    c,_=record_attempt(case['id'],'back',obs(defects=[defect('stain','minor','secondary')]),ruleset=RULES,metadata=meta,garment_id='A',path=target)
    assert c['advice']['advice']=='downgrade' and c['advice']['rule_ids']==['DOWN-01']
    with pytest.raises(ValueError): confirm_case(case['id'],decision='downgrade',confirmer='周质检',reason=' ',path=target)
    done=confirm_case(case['id'],decision='downgrade',confirmer='周质检',reason='质量负责人已批准该件作为员工内购接收。',path=target)
    r=get_report(done['report_no'],path=target)
    assert r['confirmation']['changed_from_advice'] is False and r['actual_decision']=='downgrade'
    assert '员工内购' in r['confirmation']['reason']
