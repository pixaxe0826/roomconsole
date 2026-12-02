"""Independent synthetic command-to-SQLite checks; no model or audio accuracy claim."""
import asyncio

import pytest

from app.personal_agent import AgentCommandInput
from test_personal_agent import build_test_harness


AT = '2026-12-02T14:58:00+09:00'
CASES = [
    ('todo', '내일 할 일에 전구 교체 추가해 줘', '전구 교체', '2026-12-03', None),
    ('todo', '내일 할 일에 전구 교체 넣어 줘', '전구 교체', '2026-12-03', None),
    ('todo', '전구 교체 내일 해야 할 일로 넣어 줘', '전구 교체', '2026-12-03', None),
    ('todo', '모레 오후 4시에 전구 교체 할 일로 등록해 줘', '전구 교체', '2026-12-04', '16:00'),
    ('todo', '12월 7일 18:20에 전구 교체 할 일로 넣어 주세요', '전구 교체', '2026-12-07', '18:20'),
    ('calendar', '내일 오후 2시 일정에 장비 반납 추가해 줘', '장비 반납', '2026-12-03', '14:00'),
    ('calendar', '모레 16:40에 장비 반납 일정으로 등록해 줘', '장비 반납', '2026-12-04', '16:40'),
    ('calendar', '12월 8일 오전 10시 장비 반납 일정으로 넣어 줘', '장비 반납', '2026-12-08', '10:00'),
    ('calendar', '내일 오전 11시에 장비 반납 일정에 넣어 주세요', '장비 반납', '2026-12-03', '11:00'),
    ('calendar', '2026-12-09 19:30 장비 반납 일정에 추가해 줘', '장비 반납', '2026-12-09', '19:30'),
    ('food', '소비기한 알리미에 두유 2개 소비기한 12월 14일로 등록해 줘', '두유', '2026-12-14', 2),
    ('food', '두유 두 개 소비기한 12월 14일로 등록해 줘', '두유', '2026-12-14', 2),
    ('food', '두유 세 개 소비기한 내일로 추가해 줘', '두유', '2026-12-03', 3),
    ('food', '소비기한 알리미에 두유 4개 소비기한 2026-12-14 추가해 줘', '두유', '2026-12-14', 4),
    ('food', '두유 한 개 소비기한 모레로 등록해 주세요', '두유', '2026-12-04', 1),
    ('timer', '타이머 네 분', None, None, 240),
    ('timer', '타이머 45초', None, None, 45),
    ('timer', '타이머 한 분 20초', None, None, 80),
    ('timer', '3분 타이머 시작해 줘', None, None, 180),
    ('timer', '타이머 10분으로 설정해 줘', None, None, 600),
]


@pytest.fixture
def agent(tmp_path, monkeypatch):
    for key in ('OPENAI_API_KEY', 'HUB_OPENAI_API_KEY', 'HUB_LLM_API_KEY'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('HUB_AI_PROFILE', 'legacy')
    monkeypatch.setattr('app.personal_agent.utcnow', lambda: AT)
    service = build_test_harness(tmp_path, enable_cloud=False, enable_audio_cloud=False)[4]
    layout = service.store.get('layout')
    layout['widgets'].append({'id': 'p0-timer-card', 'type': 'timer', 'title': '',
                              'x': 0, 'y': 0, 'w': 2, 'h': 2, 'config': {}})
    service.store.set('layout', layout)
    return service


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 10))


def state(agent):
    with agent.store.connect() as db:
        return {table: [tuple(row) for row in db.execute(f'SELECT * FROM {table}')]
                for table in ('tasks', 'hub_food_items', 'hub_notes', 'hub_alarms', 'hub_timers')}


@pytest.mark.parametrize('domain,text,title,day,value', CASES)
def test_source_plan_approval_commit_requery_and_replay(agent, domain, text, title, day, value):
    before = state(agent)
    request = AgentCommandInput(request_id='p0-synthetic-command', text=text, mode='local_only')
    pending = run(agent.submit_command(request))
    assert pending['tier_used'] == 'tier0_local_rule'
    assert pending['plan']['steps'][0]['domain'] == domain, pending['summary_text']
    if domain == 'timer':
        assert pending['status'] == 'succeeded', pending['summary_text']
        assert len(pending['preview']['immediate_controls_executed']) == 1
        with agent.store.connect() as db:
            timer = dict(db.execute('SELECT * FROM hub_timers').fetchone())
        assert timer['duration_seconds'] == value
        done = pending
    else:
        assert pending['status'] == 'awaiting_confirmation', pending['summary_text']
        assert state(agent) == before
        payload = pending['preview']['mutations'][0]['payload']
        if domain == 'food':
            assert payload == {'name': title, 'quantity': value, 'expiry_date': day}
        else:
            assert (payload['title'], payload['date'], payload['time']) == (title, day, value)
        done = run(agent.confirm_run(pending['id'], pending['preview_sha256']))
        assert done['status'] == 'succeeded'
        assert done['receipt'] and done['execution']['mutation_count'] == 1
        if domain == 'food':
            assert [(x['name'], x['quantity'], x['expiry_date']) for x in agent.food.items()] == [(title, value, day)]
        else:
            assert [(x['title'], x['date'], x['time']) for x in agent.store.tasks()] == [(title, day, value)]
        assert run(agent.confirm_run(pending['id'], pending['preview_sha256']))['execution']['duplicate']
    after = state(agent)
    assert after != before
    assert run(agent.submit_command(request))['duplicate']
    assert state(agent) == after
    # Durable requery from a new service/SQLite connection, with no second effect.
    restarted = build_test_harness(agent.store.path.parent, enable_cloud=False, enable_audio_cloud=False)[4]
    assert restarted.get_run(done['id'])['status'] == 'succeeded'
    assert run(restarted.submit_command(request))['duplicate']
    assert state(restarted) == after
    assert agent.governor.summary()['call_count'] == 0


@pytest.mark.parametrize('text', [
    '내일 할 일에 넣어 줘', '그거 완료 처리해', '이거 끝낸 걸로 해',
    '내일 모레 할 일에 전구 교체 넣어 줘',
    '내일 오전 오후 3시 전구 교체 할 일로 넣어 줘',
    '내일 할 일에 전구 교체 넣지 말아 줘',
    '가능하면 내일 할 일에 전구 교체 넣어 줘',
    '내일 할 일에 전구 교체 넣어 주고 타이머 네 분',
    '타이머 네 분 말고 두 분', '타이머 11분', '타이머 -4분',
    '타이머 1.5분', '내일 타이머 네 분',
    '두유 두 개 소비기한 등록해 줘',
    '아니 세 개가 아니라 두 개', '방금 그거 취소해',
])
def test_ambiguous_or_negative_input_leaves_business_data_unchanged(agent, text):
    before = state(agent)
    result = run(agent.submit_command(AgentCommandInput(request_id='p0-synthetic-negative',
                                                       text=text, mode='local_only')))
    assert result['status'] == 'needs_clarification', result['summary_text']
    assert result['preview'] is None
    assert state(agent) == before
    assert agent.governor.summary()['call_count'] == 0
