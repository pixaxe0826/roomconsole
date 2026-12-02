"""Synchronous source/gate checks, distinct from the asynchronous execution suite."""
import json

import pytest

from app.openai_gateway import structured_response_diagnostics
from test_openai_output_diagnostics import response
from test_p0_command_reliability import CASES, AT
from test_personal_agent import build_test_harness


@pytest.mark.parametrize('domain,text,title,day,value', CASES)
def test_exact_source_fields_without_cloud_or_execution(tmp_path, domain, text, title, day, value):
    agent = build_test_harness(tmp_path, enable_cloud=False, enable_audio_cloud=False)[4]
    plan = agent._try_tier0_plan(text, AT, 'Asia/Seoul')
    assert plan and plan['intent_type'] == 'action_plan', plan
    assert len(plan['steps']) == 1
    step = plan['steps'][0]
    assert step['domain'] == domain
    if domain == 'timer':
        assert step['duration_seconds'] == value
    elif domain == 'food':
        assert (step['title'], step['expiry_date'], step['quantity']) == (title, day, value)
    else:
        assert (step['title'], step['date'], step['time']) == (title, day, value)
    assert agent.store.tasks() == [] and agent.food.items() == []
    assert agent.governor.summary()['call_count'] == 0


@pytest.mark.parametrize('effort', ['low', 'medium', 'high'])
@pytest.mark.parametrize('requested', [450, 600])
def test_governor_explains_requested_versus_effective_output_bound(tmp_path, effort, requested):
    agent = build_test_harness(tmp_path)[4]
    agent.governor.set_policy(agent.governor.policy().model_copy(update={'reasoning_effort': effort}))
    decision = agent.governor.gate('agent_fast', requested_model='gpt-6.1-sol', max_output_tokens=requested)
    assert decision.max_output_tokens == 4096
    assert decision.reasoning_effort == effort
    diagnostic = structured_response_diagnostics(response(), requested_limit=requested,
        effective_limit=decision.max_output_tokens, reasoning_effort=decision.reasoning_effort)
    assert diagnostic['failure_reason'] == 'reasoning_budget_exhausted'
    assert diagnostic['requested_output_tokens'] == requested
    assert diagnostic['effective_output_tokens'] == 4096
    assert diagnostic['completion_tokens'] == diagnostic['reasoning_tokens'] == 4096


@pytest.mark.parametrize('body,reason', [
    (response('stop', ''), 'empty_output'),
    (response('length', '{"ok":true}', 3000), 'output_token_limit'),
    (response('stop', '', refusal='PRIVATE_REFUSAL'), 'model_refusal'),
    (response('content_filter', ''), 'model_refusal'),
    (response('tool_calls', '[]'), 'incomplete_output'),
    (response(usage=False), 'output_token_limit'),
    (response({'invalid': 'UNTRUSTED_METADATA'}, 'PRIVATE_BODY'), 'incomplete_output'),
])
def test_safe_diagnostic_reasons_do_not_disclose_provider_text(body, reason):
    diagnostic = structured_response_diagnostics(body, requested_limit=450, effective_limit=4096,
                                                reasoning_effort='high')
    assert diagnostic['failure_reason'] == reason
    serialized = json.dumps(diagnostic)
    assert all(secret not in serialized for secret in ('PRIVATE_REFUSAL', 'PRIVATE_BODY', 'UNTRUSTED_METADATA'))
