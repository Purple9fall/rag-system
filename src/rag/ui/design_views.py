"""Render only public contracts, retrieved evidence and measured solver output."""
import json


def block(value):
    return '```json\n' + json.dumps(value, ensure_ascii=False, indent=2) + '\n```'


def cell(value):
    return str(value).replace('|', '\\|').replace('\n', ' ')


def table(headers, rows):
    return '\n'.join(['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |',
                      *['| ' + ' | '.join(cell(x) for x in row) + ' |' for row in rows]])


def design(state):
    candidate = state.get('candidate') or {}
    origins = candidate.get('origins') or {}
    profiles = [state.get('profile') or {}, state.get('simulation_profile') or {}]
    req = state.get('requirements') or {}
    fixed = {**{k: req[k] for k in ('wavelength_min_um', 'wavelength_max_um') if req.get(k) is not None},
             **req.get('fixed_parameters', {})}
    rows = []
    for key, value in (state.get('parameters') or candidate.get('parameters') or {}).items():
        origin = origins.get(key)
        if origin is None:
            origin = {}
            for profile in profiles:
                if profile.get('parameters', {}).get(key) == value and key in profile.get('parameters', {}):
                    origin = {'kind': 'profile', 'explanation': profile.get('id', 'profile đã chọn')}
            if key in fixed and fixed[key] == value:
                origin = {'kind': 'user', 'explanation': 'CTKT đã ghi nhận'}
        unit = 'µm' if key.endswith('_um') else ('nm' if key.endswith('_nm') else '—')
        rows.append([key, value, unit, origin.get('kind', '?'),
                     ', '.join(origin.get('evidence_ids', [])), origin.get('explanation', '')])
    return (f"**{candidate.get('platform', '?')} · {candidate.get('polarization', '?')}**\n\n"
            + table(['Tham số', 'Giá trị', 'Đơn vị', 'Nguồn gốc', 'Bằng chứng', 'Lý do'], rows)
            + '\n\n**Giả định:**\n' + '\n'.join('- ' + x for x in candidate.get('assumptions', [])))


def knowledge(state):
    out = []
    queries = state.get('retrieval_queries') or []
    if queries:
        out.append('**Truy vấn đã thực hiện:**\n' + '\n'.join(f'{i}. {q}' for i, q in enumerate(queries, 1)))
    out.append((state.get('knowledge') or {}).get('summary', 'Đang tìm tài liệu…'))
    for e in state.get('evidence') or []:
        out += [f"**{e['evidence_id']}** · {e['file_name']} · chunk {e['chunk_index']} · {e['content_scope']}",
                f"DOI: {e.get('doi') or '—'} · URL: {e.get('url') or '—'}", e['text']]
    return '\n\n'.join(out)


def evaluation(state):
    e = state.get('evaluation') or {}
    checks = e.get('checks') or []
    names = {'pass': 'Đạt tại điểm đã lấy mẫu', 'fail': 'Chưa đạt', 'not_evaluated': 'Chưa đánh giá được'}
    content = f"**Kết luận:** {e.get('design_verdict', 'not_evaluated')}\n\n"
    content += table(['Cổng', 'Chỉ tiêu', 'Giới hạn', 'Thực đo', 'Đánh giá'],
                     [[c['input'], c['metric'], c['limit'], c['measured'], names.get(c['status'], c['status'])]
                      for c in checks])
    content += '\n\n' + '\n'.join('- ' + x for x in e.get('warnings', []))
    if state.get('explanation'):
        content += '\n\n' + state['explanation']
    return content


def progress(event):
    """Return step key/title/body; omit internal model tool arguments/reasoning."""
    a, s = event['action'], event.get('state') or {}
    if a in {'supervisor_started', 'requirements_recorded', 'needs_input', 'user_information_added'}:
        return 'supervisor', 'Supervisor — CTKT', block(s.get('requirements')) + '\n\n' + '\n'.join(s.get('questions') or [])
    if a in {'retrieval_started', 'retrieval_finished', 'knowledge_finished'}:
        return 'knowledge', 'Knowledge Agent — nguồn và bằng chứng', knowledge(s)
    if a in {'candidate_validated', 'validation_failed'}:
        return 'validation', 'Validation', (event.get('error') or 'Cấu hình đã qua validation bằng code.')
    if a == 'specialist_started':
        roles = {'KnowledgeAgent': ('knowledge', 'Knowledge Agent'), 'DesignAgent': ('design', 'Design Agent'),
                 'EvaluationAgent': ('evaluation', 'Evaluation Agent')}
        key, title = roles[event['role']]
        return key, title, 'Đang gọi agent…'
    if a == 'specialist_finished' and event.get('role') == 'DesignAgent':
        # Candidate is saved after this role event; candidate_recorded contains the output.
        return None
    if a == 'candidate_recorded':
        return 'design', 'Design Agent — ứng viên', design(s)
    if a in {'simulation_started', 'submit_intent', 'job_attached', 'job_updated', 'cancel_requested'}:
        job = s.get('job') or {}
        return 'simulation', 'Simulation — Meep trên PC', (
            f"Job: `{s.get('job_id') or 'chưa nhận ID'}`\n\n"
            f"Trạng thái PC: **{job.get('status', 'chưa có phản hồi trạng thái')}**\n\n"
            f"Thời gian PC báo: {job.get('duration_seconds', 'chưa trả về')} s\n\n"
            f"Cập nhật: {event['time']}")
    if a in {'metrics_computed', 'evaluation_finished'}:
        return 'evaluation', 'Evaluation — chỉ số thực đo', evaluation(s)
    if a in {'step_failed', 'specialist_failed', 'coordination_stopped'}:
        return 'status', 'Trạng thái điều phối', event.get('error') or (
            'Đã dừng điều phối/chờ ở giao diện. Chưa xác nhận hủy job PC; checkpoint được giữ.')
    return None
