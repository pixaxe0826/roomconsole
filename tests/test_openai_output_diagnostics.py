"""Provider-failure reproduction with a fake transport and exact usage accounting."""
import asyncio
import json

import pytest

from app.openai_gateway import OpenAIGatewayError, structured_response_diagnostics
from benchmarks.agent_gateway import RunBudget
from test_agent_benchmark_gateway import call, gateway as benchmark_gateway
from test_personal_agent import build_test_harness
from app.personal_agent import AgentCommandInput


def gateway(tmp_path, budget, **kwargs):
    gw = benchmark_gateway(tmp_path, budget, **kwargs)
    # Match the requested model to this file's synthetic provider responses.
    gw.governor.set_policy(gw.governor.policy().model_copy(update={
        'fast_model': 'gpt-6.1-sol', 'deep_model': 'gpt-6.1-sol'}))
    return gw


def response(finish='length', content='', reasoning=4096, *, refusal=None, usage=True):
    body = {'model': 'gpt-6.1-sol', 'choices': [{'finish_reason': finish,
            'message': {'content': content, 'refusal': refusal}}]}
    if usage:
        body['usage'] = {'prompt_tokens': 120, 'completion_tokens': 4096,
                         'completion_tokens_details': {'reasoning_tokens': reasoning}}
    return body


@pytest.mark.parametrize('effort', ['low', 'medium', 'high'])
@pytest.mark.parametrize('requested', [450, 600])
def test_b026_wire_limit_reasoning_exhaustion_settlement_and_no_retry(tmp_path, effort, requested):
    budget = RunBudget('1', 5)
    gw = gateway(tmp_path, budget, response=response())
    gw.governor.set_policy(gw.governor.policy().model_copy(update={
        'fast_model': 'gpt-6.1-sol', 'deep_model': 'gpt-6.1-sol', 'reasoning_effort': effort}))
    args = dict(request_id='synthetic-b026', category='agent_fast', system_prompt='Synthetic.',
                user_text='Synthetic source.', schema_name='synthetic', schema={'type': 'object'},
                at_iso='2026-12-02T00:00:00+09:00', max_output_tokens=requested)
    with pytest.raises(OpenAIGatewayError) as failed:
        asyncio.run(gw.generate_structured(**args))
    assert failed.value.code == 'incomplete_output'
    diagnostic = failed.value.diagnostics
    assert diagnostic['failure_reason'] == 'reasoning_budget_exhausted'
    assert diagnostic['requested_output_tokens'] == requested
    assert diagnostic['effective_output_tokens'] == 4096
    assert diagnostic['completion_tokens'] == diagnostic['reasoning_tokens'] == 4096
    wire = gw.attempts[0]['request_payload']
    assert (wire['max_completion_tokens'], wire['reasoning_effort']) == (4096, effort)
    assert 'max_tokens' not in wire
    assert gw.attempts[0]['usage']['completion_tokens'] == 4096
    assert gw.attempts[0]['response_diagnostics'] == diagnostic
    assert budget.stop_reason == 'provider_incomplete_output'
    assert budget.snapshot()['spent_microdollars'] > 0
    assert budget.snapshot()['unknown_microdollars'] == 0
    with pytest.raises(OpenAIGatewayError):
        asyncio.run(gw.generate_structured(**args))
    assert budget.snapshot()['dispatched_calls'] == 1


@pytest.mark.parametrize('body,code,reason', [
    (response('stop', ''), 'empty_output', 'empty_output'),
    (response('length', '{"ok":true}', 3000), 'incomplete_output', 'output_token_limit'),
    (response('stop', 'broken JSON'), 'invalid_json', 'invalid_json'),
    (response('stop', '', refusal='UNTRUSTED_REFUSAL'), 'model_refusal', 'model_refusal'),
    (response('content_filter', ''), 'model_refusal', 'model_refusal'),
    (response('tool_calls', '[]'), 'incomplete_output', 'incomplete_output'),
])
def test_distinct_failure_classes_preserve_cost_and_never_return_partial_json(tmp_path, body, code, reason):
    budget = RunBudget('1', 2)
    gw = gateway(tmp_path, budget, response=body)
    with pytest.raises(OpenAIGatewayError) as failed:
        asyncio.run(call(gw))
    assert failed.value.code == code
    assert failed.value.diagnostics['failure_reason'] == reason
    assert budget.snapshot()['spent_microdollars'] > 0
    assert budget.snapshot()['unknown_microdollars'] == 0
    assert budget.snapshot()['dispatched_calls'] == 1
    assert 'UNTRUSTED_REFUSAL' not in json.dumps(failed.value.diagnostics)


def test_mismatched_response_model_keeps_cost_unknown(tmp_path):
    budget = RunBudget('1', 2)
    gw = benchmark_gateway(tmp_path, budget, response=response())
    with pytest.raises(OpenAIGatewayError) as failed:
        asyncio.run(call(gw))
    assert failed.value.code == 'incomplete_output'
    assert budget.snapshot()['spent_microdollars'] == 0
    assert budget.snapshot()['unknown_microdollars'] > 0
    assert budget.snapshot()['dispatched_calls'] == 1


def test_missing_usage_keeps_cost_unknown_and_does_not_infer_reasoning(tmp_path):
    budget = RunBudget('1', 2)
    gw = gateway(tmp_path, budget, response=response(usage=False))
    with pytest.raises(OpenAIGatewayError) as failed:
        asyncio.run(call(gw))
    assert failed.value.diagnostics['failure_reason'] == 'output_token_limit'
    assert failed.value.diagnostics['reasoning_tokens'] is None
    assert budget.snapshot()['unknown_microdollars'] > 0
    assert budget.snapshot()['spent_microdollars'] == 0


def test_untrusted_finish_metadata_is_bounded():
    body = response({'untrusted': 'not-a-finish-reason'}, 'PRIVATE_MODEL_TEXT')
    diagnostic = structured_response_diagnostics(body, requested_limit=450, effective_limit=4096,
                                                reasoning_effort='high')
    assert diagnostic['finish_reason'] == 'other'
    assert 'PRIVATE_MODEL_TEXT' not in json.dumps(diagnostic)


def test_agent_failure_visible_without_mutation_or_duplicate_charge(tmp_path, monkeypatch):
    monkeypatch.setattr('app.personal_agent.utcnow', lambda: '2026-12-02T00:00:00+09:00')
    calls = []
    async def fake(*args):
        calls.append(True)
        return response()
    agent = build_test_harness(tmp_path, transport=fake, api_key='synthetic-test-key')[4]
    request = AgentCommandInput(request_id='synthetic-failed-plan', text='내일 할 일에 창틀 청소 추가해 줘', mode='fast')
    result = asyncio.run(agent.submit_command(request))
    # A source-exact fallback may prepare a preview, but must not execute a write.
    assert result['status'] in {'needs_clarification', 'awaiting_confirmation'}
    assert result['timestamps']['planner_error'] == 'incomplete_output'
    assert agent.store.tasks() == []
    assert result['cost_known'] and result['cost_microdollars'] > 0
    assert asyncio.run(agent.submit_command(request))['duplicate']
    assert len(calls) == 1 and agent.store.tasks() == []
