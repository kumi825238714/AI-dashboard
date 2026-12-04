"""Bind a local Seedance package and every export to the reviewed production versions."""
from . import dashboard_production as production, seedance_prompts
from .store import stamp


def _upstream(state, card, board_id):
    board = production._require(state, 'storyboards', board_id, card)
    script = production._approved(state, board['script_id'], card)
    if not script.get('shots') or not script.get('validation', {}).get('can_submit'):
        raise ValueError('此脚本缺少逐镜头实测或时间轴校验，请在编剧工作台修订并重新审核')
    return script, board


def review(state, card, body, role):
    if role != 'admin':
        raise PermissionError('审核分镜需要管理员权限')
    _, board = _upstream(state, card, body.get('storyboard_id'))
    approve = body.get('approve')
    if type(approve) is not bool:
        raise ValueError('分镜审核决定须为布尔值')
    new_state = 'approved' if approve else 'rejected'
    if board['state'] == new_state and board.get('reviewed_version') == board['version']:
        return
    production._history(board, state=new_state, reviewed_version=board['version'], reviewed_at=stamp(),
                        reviewer_role=role, note=body.get('note'))


def _checked_board(state, card, board_id):
    script, board = _upstream(state, card, board_id)
    if board.get('state') != 'approved' or board.get('reviewed_version') != board['version']:
        raise ValueError('分镜当前版本尚未审核通过，请由管理员核对后再生成提示词')
    return script, board


def _deliverables(package):
    return {k: package.get(k) for k in ('options','global_prompt','full_prompt','shot_prompts','postproduction',
                                         'model_parameters','segments','assets','frame_references','consistency','ready')}


def generate(c, state, card, body):
    script, board = _checked_board(state, card, body.get('storyboard_id'))
    package = seedance_prompts.build(c, script, board, body.get('options', {}))
    prompt = next((p for p in state['prompts'] if p['storyboard_id'] == board['id'] and p.get('package')), None)
    if prompt and prompt['storyboard_version'] == board['version'] and _deliverables(prompt['package']) == _deliverables(package):
        return
    topic = production._item(state, 'topics', script['topic_id'])
    if prompt is None:
        prompt = {'id': production._task(c, 'seedance_prompt', card, topic['source'], board['id'], [script['id']])}
        state['prompts'].append(prompt)
        previous_version = 0
    else:
        previous_version = prompt['version']
    pid = prompt['id']
    if previous_version == 0:
        prompt.clear()
    production._history(prompt, id=pid, script_id=script['id'], script_version=script['version'],
                        storyboard_id=board['id'], storyboard_version=board['version'], version=previous_version + 1,
                        source_version=script['source_version'], duration_seconds=script['duration_seconds'],
                        package=package, text=package['full_prompt'], state='draft')
    production._draft(c, prompt, topic['source'])


def current_package(c, state, prompt, *, enforce=False):
    """The saved edition remains immutable. Availability depends on current evidence and permissions."""
    card = state['last_input']
    script, board = _checked_board(state, card, prompt['storyboard_id'])
    if board['version'] != prompt['storyboard_version'] or script['version'] != prompt['script_version']:
        raise ValueError('上游版本已更新，请重新生成提示词')
    stored = prompt.get('package')
    if not stored:
        raise ValueError('旧提示词缺少能力及素材许可校验，请从已审分镜重新生成')
    fresh = (seedance_prompts.export if enforce else seedance_prompts.build)(c, script, board, stored['options'])
    if fresh['ready'] and _deliverables(fresh) != _deliverables(stored):
        raise ValueError('模型能力或素材清单已有变化，请保存新版提示词后重新检查')
    return fresh


def export(c, event_id, prompt_id, version):
    card = production._card(c, event_id)
    if not card['allow_script']:
        raise ValueError(card.get('gate_reason') or '上游证据失效，请重新核实')
    state, _ = production._saved(c, event_id)
    prompt = production._require(state, 'prompts', prompt_id, card)
    if prompt['version'] != version:
        raise ValueError('导出版本已过期，请重新打开当前提示词')
    package = current_package(c, state, prompt, enforce=True)
    return dict(package, prompt_id=prompt_id, version=version, script_id=prompt['script_id'],
                script_version=prompt['script_version'], storyboard_id=prompt['storyboard_id'],
                storyboard_version=prompt['storyboard_version'])
