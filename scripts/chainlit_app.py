"""Local Chainlit chat: RAG Q&A or checkpointed MMI engineering orchestration."""
from __future__ import annotations

import asyncio
from functools import lru_cache
from datetime import datetime, timezone
from queue import Empty
import time

import chainlit as cl
from chainlit.input_widget import Select, Switch

from rag.config import load_settings
from rag.ui.design_session import (DesignSession, RAG, PLAN, FULL, NO_PROFILE, NO_RUN,
                                   profiles, local_runs, redact, safe_step)
from rag.ui.design_views import progress, block, design, knowledge, evaluation


@lru_cache(maxsize=1)
def get_llm():
    from rag.generation.answer import build_llm
    settings = load_settings()
    return build_llm(settings.llm_model)


@lru_cache(maxsize=1)
def get_runtime():
    # Load retrieval models and databases only on the first actual RAG query.
    from rag.factory import build_funnel
    return build_funnel(load_settings()), get_llm()


@cl.data_layer
def disable_chainlit_persistence():
    return None


@cl.set_chat_profiles
async def chat_profiles():
    return [cl.ChatProfile(name=RAG, default=True, markdown_description="So sánh RAG, LLM only, Web only và RAG + Web; không gọi solver."),
            cl.ChatProfile(name=PLAN, markdown_description="Tìm tài liệu → đề xuất → validation. Dừng ở planned, chưa gửi PC."),
            cl.ChatProfile(name=FULL, markdown_description="Tìm tài liệu → thiết kế → Meep → đánh giá. Tối đa một job cho run.")]


def session():
    return cl.user_session.get('design_session')


def lock():
    return cl.user_session.get('operation_lock')


async def make_step(title):
    step = cl.Step(name=title, type='tool', show_input=False)
    step.start = datetime.now(timezone.utc).isoformat()
    await step.send()
    return step


def action(name, label):
    c = session().controller
    return cl.Action(name=name, label=label, payload={'run_id': c.state.run_id if c else None})


async def controls():
    d = session()
    actions = [action('probe_gemini', 'Kiểm tra Gemini'), action('probe_pc', 'Kiểm tra PC'),
               action('resume_design', 'Tiếp tục phiên')]
    s = d.snapshot()
    if s:
        if s.status == 'planned' and not s.job_id:
            actions.append(action('submit_design', 'Chạy ứng viên đã đề xuất'))
        if s.job_id and (s.job or {}).get('status') not in {'succeeded', 'failed', 'cancelled'}:
            actions.append(action('cancel_design', 'Hủy job PC'))
        actions.append(action('download_design', 'Tải báo cáo'))
    await cl.Message(content='Chọn thao tác. Resume dùng checkpoint local trong cài đặt chat.', actions=actions).send()


async def chat_settings():
    d = session()
    runs = local_runs(d.root)
    await cl.ChatSettings([
        Select(id='platform', label='Platform profile cho run mới', values=list(profiles()), initial_index=0,
               description='Không tự chọn SOI. Profile unverified chỉ dùng khảo sát 2D, chưa xác minh.'),
        Select(id='resume', label='Phiên local để tiếp tục', values=[NO_RUN, *runs], initial_index=0,
               description='Run đang gắn với chat luôn được ưu tiên; tạo chat mới để chọn run khác.'),
        Switch(id='extend', label='Khi resume: gia hạn deadline thêm 45 phút', initial=False),
    ]).send()


@cl.on_settings_update
async def settings_updated(settings):
    cl.user_session.set('design_options', settings)


@cl.on_chat_start
async def on_chat_start():
    cl.user_session.set('operation_lock', asyncio.Lock())
    cl.user_session.set('cancel_pending', False)
    cl.user_session.set('design_options', {'platform': NO_PROFILE, 'resume': NO_RUN, 'extend': False})
    cl.user_session.set('design_session', DesignSession(load_settings()))
    await chat_settings()
    mode = cl.user_session.get('chat_profile') or RAG
    intro = ('Nhập câu hỏi để nhận RAG, LLM only, Web only và RAG + Web.'
             if mode == RAG else 'Nhập yêu cầu MMI 2×2 để bắt đầu điều phối.')
    await cl.Message(content=f'**{mode}**\n\n{intro} '
                     'Có thể kiểm tra Gemini/PC ngay; mô hình và retrieval chỉ tải khi cần. '
                     'Stop dừng điều phối, không xác nhận hủy job PC.').send()
    await controls()


def check_action(a):
    s = session().snapshot()
    if a.payload.get('run_id') and (not s or a.payload['run_id'] != s.run_id):
        raise ValueError('Nút thuộc run khác. Dùng các nút mới nhất của phiên này.')


async def files_message():
    elements = []
    for name, data in session().downloads():
        if name.lower().endswith('.png'):
            elements.append(cl.Image(name=name, content=data, display='inline'))
        else:
            elements.append(cl.File(name=name, content=data, display='inline'))
    await cl.Message(content='File từ checkpoint và artifact của run hiện tại.', elements=elements).send()


async def show_result(state, steps):
    s = state.model_dump(mode='json')
    d = session()
    for key, title, body in [
        ('supervisor', 'Supervisor — CTKT', block(s['requirements']) + '\n\n' + '\n'.join(s['questions'])),
        ('knowledge', 'Knowledge Agent — bằng chứng', knowledge(s)),
        ('design', 'Design Agent — ứng viên', design(s)),
        ('evaluation', 'Evaluation — thực đo', evaluation(s)),
    ]:
        field = {'supervisor': 'requirements', 'knowledge': 'evidence', 'design': 'candidate', 'evaluation': 'evaluation'}[key]
        if not s.get(field):
            continue
        if key not in steps:
            steps[key] = await make_step(title)
        steps[key].output = redact(body, d.settings)
        steps[key].end = datetime.now(timezone.utc).isoformat()
        await steps[key].update()
    text = f"Run `{state.run_id}` · **{state.status}** · job `{state.job_id or 'chưa gửi'}`"
    if state.questions:
        text += '\n\n**Cần bổ sung:**\n' + '\n'.join('- ' + x for x in state.questions)
        text += '\n\nGửi thông tin trong tin nhắn tiếp theo để tiếp tục đúng run này.'
    if state.errors:
        text += '\n\n**Lỗi thực tế:**\n' + '\n'.join('- ' + x for x in state.errors[-3:])
    if state.artifact_errors:
        text += '\n\n**Thiếu artifact:**\n' + '\n'.join('- ' + x for x in state.artifact_errors)
    if state.status in {'waiting', 'cancelling', 'submission_unknown'}:
        text += '\n\nChưa xác nhận job PC đã hủy. Tiếp tục bằng cùng checkpoint; không gửi lại POST.'
    await cl.Message(content=redact(text, d.settings)).send()
    await files_message()
    await controls()


async def watch(execution):
    steps = {}
    started = time.monotonic()
    try:
        while True:
            while True:
                try:
                    event = execution.events.get_nowait()
                except Empty:
                    break
                row = progress(event)
                if not row:
                    continue
                key, title, body = row
                if key not in steps:
                    steps[key] = await make_step(title)
                if key == 'simulation':
                    body += f'\n\nGiao diện đã chờ: {time.monotonic() - started:.1f} s.'
                steps[key].output = redact(body, session().settings)
                await steps[key].update()
                if event['action'] == 'job_attached':
                    await cl.Message(content='Job đã được PC tiếp nhận. Stop giữ checkpoint; Hủy job PC gửi yêu cầu hủy.',
                                     actions=[action('cancel_design', 'Hủy job PC')]).send()
            if execution.done.done():
                break
            await asyncio.sleep(.15)
        for step in steps.values():
            step.end = datetime.now(timezone.utc).isoformat()
            await step.update()
        await show_result(execution.done.result(), steps)
    except asyncio.CancelledError:
        execution.stop()
        raise


async def rag_question(question):
    from rag.models import SearchFilters
    from rag.generation.answer import generate_answer, generate_llm_only_answer
    from rag.generation.combined_answer import generate_combined_answer
    from rag.generation.web_answer import generate_web_answer, search_web

    settings = session().settings
    rag_candidates = []
    web_sources = []
    try:
        async with safe_step(cl.Step(name='RAG — truy xuất tài liệu', type='tool'), settings) as step:
            funnel, llm = await asyncio.to_thread(get_runtime)
            result = await asyncio.to_thread(funnel.search, question, filters=SearchFilters())
            rag_candidates = result.candidates
            stats = result.stats
            step.output = (f'Hybrid: {stats.hybrid_hits} đoạn · trả về: {stats.returned} · '
                           f'rerank: {stats.reranked}\n\nThời gian (ms): ' + block(stats.timings_ms))
        async with safe_step(cl.Step(name='RAG — tạo câu trả lời', type='llm'), settings) as step:
            rag_answer = await asyncio.to_thread(generate_answer, llm, question, result.candidates)
            step.output = f'Dùng {len(result.candidates)} đoạn nguồn.'
        await cl.Message(content='## RAG\n' + redact(rag_answer, settings)).send()
        if result.candidates:
            sources = '\n\n'.join(
                f'[{i}] / [R{i}] `{c.file_name}` — chunk {c.chunk_index}\n\n{c.text}'
                for i, c in enumerate(result.candidates, 1)
            )
            async with safe_step(cl.Step(name='Nguồn RAG', type='retrieval'), settings) as step:
                step.output = redact(sources, settings)
    except Exception as exc:
        await cl.Message(content='## RAG\nKhông tạo được câu trả lời: '
                         + redact(f'{type(exc).__name__}: {exc}', settings)).send()

    try:
        async with safe_step(cl.Step(name='LLM only — trả lời không có tài liệu', type='llm'), settings) as step:
            llm = await asyncio.to_thread(get_llm)
            llm_answer = await asyncio.to_thread(generate_llm_only_answer, llm, question)
            step.output = 'Không dùng Knowledge Base hoặc tìm kiếm web.'
        await cl.Message(content='## LLM only\n' + redact(llm_answer, settings)).send()
    except Exception as exc:
        await cl.Message(content='## LLM only\nKhông tạo được câu trả lời: '
                         + redact(f'{type(exc).__name__}: {exc}', settings)).send()

    try:
        async with safe_step(cl.Step(name='Web — tìm nguồn', type='tool'), settings) as step:
            web_sources = await asyncio.to_thread(search_web, question)
            step.output = f'Tìm được {len(web_sources)} nguồn web.'
        if web_sources:
            async with safe_step(cl.Step(name='Web — tạo câu trả lời', type='llm'), settings) as step:
                llm = await asyncio.to_thread(get_llm)
                web_answer = await asyncio.to_thread(generate_web_answer, llm, question, web_sources)
                step.output = f'Dùng {len(web_sources)} đoạn nguồn web.'
            await cl.Message(content='## Web only\n' + redact(web_answer, settings)).send()
            web_links = '\n'.join(
                f'[W{i}] [{source.title}]({source.url})'
                for i, source in enumerate(web_sources, 1)
            )
            async with safe_step(cl.Step(name='Nguồn web', type='retrieval'), settings) as step:
                step.output = redact(web_links, settings)
        else:
            await cl.Message(content='## Web only\nKhông tìm thấy nguồn web phù hợp.').send()
    except Exception as exc:
        await cl.Message(content='## Web only\nKhông tạo được câu trả lời: '
                         + redact(f'{type(exc).__name__}: {exc}', settings)).send()

    if not rag_candidates or not web_sources:
        missing = []
        if not rag_candidates:
            missing.append('đoạn RAG')
        if not web_sources:
            missing.append('nguồn web')
        await cl.Message(content='## RAG + Web\nChưa thể kết hợp vì thiếu '
                         + ' và '.join(missing) + '.').send()
        return

    try:
        async with safe_step(cl.Step(name='RAG + Web — tổng hợp bằng chứng', type='llm'), settings) as step:
            llm = await asyncio.to_thread(get_llm)
            combined_answer = await asyncio.to_thread(
                generate_combined_answer, llm, question, rag_candidates, web_sources
            )
            step.output = (f'Dùng {len(rag_candidates)} đoạn RAG [R1]... '
                           f'và {len(web_sources)} nguồn web [W1]...')
        await cl.Message(content='## RAG + Web\n' + redact(combined_answer, settings)).send()
    except Exception as exc:
        await cl.Message(content='## RAG + Web\nKhông tạo được câu trả lời: '
                         + redact(f'{type(exc).__name__}: {exc}', settings)).send()


async def error_message(exc):
    s = session().snapshot()
    await cl.Message(content=f"Run `{s.run_id if s else 'chưa tạo'}` · "
                     + redact(f'{type(exc).__name__}: {exc}', session().settings)).send()
    await controls()


@cl.on_message
async def on_message(message: cl.Message):
    if lock().locked() or session().busy:
        await cl.Message(content='Đang có tác vụ. Không tạo run/job mới; hãy chờ hoặc dùng Stop.').send()
        return
    question = message.content.strip()
    if not question:
        return
    async with lock():
        try:
            mode = cl.user_session.get('chat_profile') or RAG
            if mode == RAG:
                await rag_question(question)
                return
            current = session().snapshot()
            if current:
                if current.status == 'needs_input':
                    ex = session().launch(answer=question, extend=cl.user_session.get('design_options').get('extend', False))
                else:
                    await cl.Message(content='Chat đã có run. Dùng Tiếp tục phiên/Chạy ứng viên, hoặc tạo chat mới cho yêu cầu khác.').send()
                    await controls()
                    return
            else:
                ex = session().start(question, mode, cl.user_session.get('design_options').get('platform', NO_PROFILE))
            await watch(ex)
        except Exception as exc:
            await error_message(exc)


async def regular_action(a, operation):
    if lock().locked() or session().busy:
        await cl.Message(content='Tác vụ đang chạy; thao tác lặp đã được bỏ qua.').send()
        return
    async with lock():
        try:
            check_action(a)
            await operation()
        except Exception as exc:
            await error_message(exc)


@cl.action_callback('probe_gemini')
async def probe_gemini(a):
    async def operation():
        from rag.orchestration.agents import probe_llm
        async with safe_step(cl.Step(name='Kiểm tra Gemini function calling', type='tool'), session().settings) as step:
            result = await probe_llm(session().settings)
            step.output = block(result)
        await cl.Message(content='Gemini đã hoàn thành probe tool calling; chưa gọi RAG hoặc PC.').send()
    await regular_action(a, operation)


@cl.action_callback('probe_pc')
async def probe_pc(a):
    # Capture settings before crossing threads: Chainlit user_session is context-local.
    settings = session().settings
    def probe():
        from rag.integrations.lumerical_tools import build_eda_client
        with build_eda_client(settings) as client:
            return {'health': client.health(), 'workflows': client.list_workflows()}
    async def operation():
        async with safe_step(cl.Step(name='Kiểm tra PC — health và workflow', type='tool'), settings) as step:
            step.output = redact(block(await asyncio.to_thread(probe)), settings)
    await regular_action(a, operation)


@cl.action_callback('submit_design')
async def submit_design(a):
    async def operation():
        execution = session().launch(operation='submit', extend=cl.user_session.get('design_options').get('extend', False))
        await a.remove()
        await watch(execution)
    await regular_action(a, operation)


@cl.action_callback('resume_design')
async def resume_design(a):
    async def operation():
        options = cl.user_session.get('design_options')
        name = None if session().controller else options.get('resume')
        await watch(session().launch(name=name, extend=options.get('extend', False)))
    await regular_action(a, operation)


@cl.action_callback('download_design')
async def download_design(a):
    await regular_action(a, files_message)


@cl.action_callback('cancel_design')
async def cancel_design(a):
    # Serialize against the original worker AND the observer before mutating its state.
    if cl.user_session.get('cancel_pending'):
        return
    cl.user_session.set('cancel_pending', True)
    try:
        check_action(a)
        session().stop()
        execution = session().execution
        if execution:
            await asyncio.shield(asyncio.wrap_future(execution.done))
        async with lock():
            await watch(session().launch(operation='cancel'))
    except Exception as exc:
        await error_message(exc)
    finally:
        cl.user_session.set('cancel_pending', False)


@cl.on_stop
async def on_stop():
    session().stop()
    await cl.Message(content='Đã yêu cầu dừng điều phối. Checkpoint sẽ giữ job ID hoặc kết quả POST chưa rõ; '
                     'chưa xác nhận hủy job PC. Chờ I/O đang chạy kết thúc trước khi resume.').send()
    await controls()


@cl.on_chat_end
async def on_chat_end():
    # Do not cancel the PC job when the browser closes. Worker drains current network I/O.
    if session():
        session().stop()
