"""Chainlit UI for the LangChain knowledge agent, LangGraph loop and manual Meep."""
from __future__ import annotations
import os
import httpx
import asyncio
import base64
import json
from functools import lru_cache
from pathlib import Path
from queue import Empty, Queue
from uuid import uuid4

import chainlit as cl
from chainlit.input_widget import Select, Slider, Switch

from rag.config import load_settings
from rag.orchestration.config import load_lc_settings
from rag.orchestration.errors import redact as clean
from rag.orchestration.eda.spec import DesignSpec
from rag.orchestration.requirements import RequirementsIntake, EXAMPLE_SPEC, LABELS, control_command
from rag.orchestration.eda.simulators import MeepMMI2x2Simulator, SyntheticMMISimulator
from rag.orchestration.retriever import FunnelRetriever, NullRetriever
from rag.orchestration.eda.optimizer import OptimizerConfig
from rag.orchestration.session import DesignSession, RAG, KNOWLEDGE, PLAN, FULL
from rag.ui.manual_simulation import MANUAL, form_rows, parse_form

WAFER = "Phân tích lỗi wafer"
@lru_cache(maxsize=1)
def get_funnel():
    from rag.factory import build_funnel
    return build_funnel(load_settings())


@cl.data_layer
def disable_chainlit_persistence():
    return None


@cl.set_chat_profiles
async def chat_profiles():
    return [cl.ChatProfile(name=RAG, default=True, markdown_description='Hỏi đáp từ phễu RAG.'),
            cl.ChatProfile(name=KNOWLEDGE, markdown_description='LangChain agent tìm và đọc tài liệu qua tool.'),
            cl.ChatProfile(name=PLAN, markdown_description='LangGraph tìm kiến thức, ước lượng và kiểm tra ứng viên.'),
            cl.ChatProfile(name=FULL, markdown_description='LangGraph lặp mô phỏng và tối ưu theo CTKT.'),
            cl.ChatProfile(name=MANUAL, markdown_description='Nhập tham số trực tiếp, chạy Meep và xem kết quả.'),
            cl.ChatProfile(name=WAFER,markdown_description="Phát hiện, phân loại và giải thích lỗi trên ảnh wafer bằng PatchCore, ResNet50 và RAG.")]


def mode():
    return cl.user_session.get('chat_profile') or RAG


async def send_error(exc):
    await cl.Message(content=clean(f'{type(exc).__name__}: {exc}')).send()


async def run_blocking(fn, *args):
    # Keep the session lock until the worker really finishes if the UI cancels waiting.
    task = asyncio.create_task(asyncio.to_thread(fn, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.gather(task, return_exceptions=True)
        raise


@cl.on_settings_update
async def settings_updated(settings):
    cl.user_session.set('design_options', settings)
    cl.user_session.set('intake', None)
    cl.user_session.set('spec_token', None)


@cl.on_chat_start
async def on_chat_start():
    cl.user_session.set('operation_lock', asyncio.Lock())
    cl.user_session.set('thread_id', uuid4().hex)
    if mode() == WAFER:
        uploaded_files = await cl.AskFileMessage(
            content=(
                "**Wafer Defect Analysis**\n\n"
                "Vui lòng tải lên ảnh wafer để bắt đầu phân tích."
            ),
            accept=["image/png", "image/jpeg", "image/bmp"],
            max_size_mb=20,
            timeout=300,
        ).send()

        if not uploaded_files:
            await cl.Message(content="Chưa nhận được ảnh wafer.").send()
            return

        uploaded_file = uploaded_files[0]
        cl.user_session.set("wafer_image_path", uploaded_file.path)
        cl.user_session.set("wafer_image_name", uploaded_file.name)

        await cl.Message(
            content=(
                f"Đã nhận ảnh **{uploaded_file.name}**.\n\n"
                "Bạn có thể đặt câu hỏi để phân tích ảnh wafer này."
            )
        ).send()
        return
    if mode() == MANUAL:
        element = cl.CustomElement(name='ManualSimulationForm', props={
            'form_id': uuid4().hex, 'rows': form_rows(), 'submitted': False, 'error': ''})
        cl.user_session.set('manual_form', element)
        await cl.Message(content='Điền bảng thông số rồi bấm **Chạy mô phỏng**.', elements=[element]).send()
        return
    if mode() in (PLAN, FULL):
        lc = load_lc_settings()
        options = await cl.ChatSettings([
            Select(id='backend', label='Simulator', values=['synthetic', 'meep'], initial_index=0),
            Select(id='optimizer', label='Optimizer', values=['bayes', 'random'], initial_index=0),
            Select(id='metric_scope', label='Đánh giá phổ', values=['band', 'center'], initial_index=0),
            Slider(id='initial_points', label='Số điểm khởi tạo BO', initial=4, min=2, max=12, step=1),
            Slider(id='max_iterations', label='Số lượt tối đa', initial=min(40, lc.max_iterations), min=1, max=40, step=1),
            Slider(id='max_el', label='Excess loss tối đa (dB)', initial=1, min=0, max=5, step=0.1),
            Slider(id='max_imb', label='Imbalance tối đa (dB)', initial=1, min=0, max=5, step=0.1),
            Slider(id='max_il', label='IL tối đa mỗi nhánh (dB)', initial=4.6, min=3.01, max=10, step=.1),
            Slider(id='max_phase', label='Sai số quadrature tối đa (độ)', initial=5, min=1, max=90, step=1),
            Slider(id='min_rl', label='Return loss tối thiểu (dB)', initial=20, min=1, max=50, step=1),
            Slider(id='num_wavelengths', label='Số mẫu phổ', initial=21, min=3, max=101, step=2),
            Slider(id='min_bw', label='Băng thông tối thiểu (nm), 0 = bỏ qua', initial=50, min=0, max=100, step=5),
            Slider(id='center', label='Bước sóng trung tâm (µm)', initial=1.55, min=0.5, max=2.0, step=0.01),
            Slider(id='span', label='Dải quét (µm)', initial=0.1, min=0.01, max=0.3, step=0.01),
            Slider(id='width', label='Chiều rộng MMI (µm)', initial=4, min=1.2, max=20, step=0.1),
            Slider(id='core_index', label='Chiết suất lõi hiệu dụng 2D (giả định)', initial=2.85, min=1.1, max=5.0, step=0.01),
            Slider(id='cladding_index', label='Chiết suất lớp bao', initial=1.444, min=1.0, max=4.0, step=0.001),
            Slider(id='wg_width', label='Độ rộng waveguide (nm)', initial=500, min=200, max=2000, step=10),
            Switch(id='retrieval', label='Truy xuất RAG', initial=True),
            Switch(id='llm', label='LLM cố vấn biên tìm kiếm', initial=False),
        ]).send()
        cl.user_session.set('design_options', options or {})
        await cl.Message(content='Nhập CTKT bằng ngôn ngữ tự nhiên trong chat để trích xuất, bổ sung và xác nhận trước khi chạy. Hoặc dùng nút để duyệt CTKT từ settings. '
                         'Synthetic dùng dữ liệu tổng hợp. Meep chạy theo profile local/PC và cần duyệt từng ứng viên.',
                         actions=[cl.Action(name='start_design', label='Duyệt CTKT từ settings', payload={})]).send()
        return
    await cl.Message(content=f'**{mode()}** — Nhập câu hỏi về PIC.').send()


def build_design(options, plan, confirmed_spec=None, requirements=None):
    lc = load_lc_settings()
    backend = options.get('backend', 'synthetic')
    spec = DesignSpec(max_excess_loss_db=options.get('max_el', 1), max_imbalance_db=options.get('max_imb', 1),
                      max_insertion_loss_db=options.get('max_il',4.6), max_phase_error_deg=options.get('max_phase',5), min_return_loss_db=options.get('min_rl',20),
                      metric_scope=options.get('metric_scope', 'band'), min_bandwidth_nm=options.get('min_bw') or None, center_wavelength_um=options.get('center', 1.55),
                      wavelength_span_um=options.get('span', .1), device={
                          'num_wavelengths': int(options.get('num_wavelengths',21)), 'mmi_width_um': options.get('width', 4), 'wg_width_nm': options.get('wg_width', 500),
                          'core_index': options.get('core_index', 2.85), 'cladding_index': options.get('cladding_index', 1.444)})
    if confirmed_spec is not None: spec=confirmed_spec
    retriever = NullRetriever()
    if options.get('retrieval', True):
        retriever = FunnelRetriever(funnel=get_funnel(), k=lc.top_k)
    llm = None
    if options.get('llm'):
        from rag.orchestration.llm import build_chat_model
        llm = build_chat_model(lc)
    simulator = MeepMMI2x2Simulator(load_settings()) if backend == 'meep' else SyntheticMMISimulator()
    return DesignSession(spec, requirements=requirements, retriever=retriever, simulator=simulator, llm=llm,
                         max_iterations=int(options.get('max_iterations', lc.max_iterations)),
                         stop_on_pass=False, pause_before_simulation=plan or backend == 'meep',
                         optimizer=OptimizerConfig(options.get('optimizer', 'bayes'), int(options.get('initial_points', 4))))


async def show_artifacts(paths):
    elements = []
    for item in paths:
        path = Path(item)
        if not path.is_file():
            continue
        if path.suffix == '.png':
            elements.append(cl.Image(name=path.name, content=path.read_bytes(), display='inline'))
        elif path.suffix in ('.json', '.md'):
            elements.append(cl.File(name=path.name, content=path.read_bytes(), display='inline'))
    if elements:
        await cl.Message(content='Báo cáo và artifact', elements=elements).send()


async def advance_design(design):
    queue = Queue()
    task = asyncio.create_task(run_blocking(design.advance, lambda node, data: queue.put((node, data))))
    titles = {'retrieve': 'Truy xuất tri thức', 'plan': 'Ước lượng và biên tìm kiếm', 'propose': 'Đề xuất ứng viên',
              'check': 'Kiểm tra tham số', 'simulate': 'Mô phỏng', 'evaluate': 'Đánh giá CTKT', 'write_report': 'Báo cáo'}
    try:
        while not task.done() or not queue.empty():
            try:
                node, data = queue.get_nowait()
            except Empty:
                await asyncio.sleep(.1)
                continue
            async with cl.Step(name=titles.get(node, node), type='tool') as step:
                step.output = clean(json.dumps(data, ensure_ascii=False, default=str, indent=2))[:18000]
        state = await task
    except asyncio.CancelledError:
        await asyncio.gather(task, return_exceptions=True)
        raise
    if design.pending_simulation():
        token = uuid4().hex
        cl.user_session.set('approval_token', token)
        candidate = state['candidate']
        table = '\n'.join(f'| {key} | {value} |' for key, value in candidate.items())
        await cl.Message(content=f"Ứng viên lượt {state['iteration'] + 1} — {design.simulator.name}\n\n| Tham số | Giá trị |\n|---|---|\n{table}",
                         actions=[cl.Action(name='approve_design', label='Chạy ứng viên', payload={'token': token}),
                                  cl.Action(name='stop_design', label='Dừng vòng lặp', payload={'token': token})]).send()
    else:
        await cl.Message(content=clean(state['report'])).send()
    if design.folder:
        await show_artifacts([design.folder / 'history.json', design.folder / 'report.md'])
    if not design.pending_simulation() and state.get('best'):
        await show_artifacts((state['best'].get('meta') or {}).get('local_artifacts', []))


async def present_intake(intake):
    token = uuid4().hex
    cl.user_session.set('spec_token', token)
    actions=[]
    try:
        intake.validate(reviewed=True)
        actions=[cl.Action(name='confirm_spec', label='Xác nhận CTKT và bắt đầu', payload={'token':token})]
    except ValueError:
        pass
    options=cl.user_session.get('design_options') or {}
    runtime={k:options.get(k) for k in ('backend','max_iterations','initial_points','optimizer','retrieval','llm')}
    await cl.Message(content=intake.review()+'\n\nCấu hình phiên: '+clean(json.dumps(runtime,ensure_ascii=False))+'\n\nNhập bổ sung/sửa; “đề xuất” để tìm RAG; “chấp nhận đề xuất” sau khi xem nguồn, “chấp nhận giả định” cho cấu hình khởi đầu không có nguồn; “dùng mẫu thử” chỉ để demo; hoặc “hủy”.',actions=actions).send()


async def intake_message(text):
    if cl.user_session.get('design'):
        await cl.Message(content='Phiên đã bắt đầu; tạo chat mới để đổi CTKT.').send()
        return
    if control_command(text)=='cancel':
        cl.user_session.set('spec_token',None)
        cl.user_session.set('intake',None)
        await cl.Message(content='Đã hủy CTKT, chưa gửi job mới.').send()
        return
    if control_command(text)=='confirm':
        await cl.Message(content='Xem lại bảng CTKT và bấm nút Xác nhận CTKT và bắt đầu. Nếu chưa có nút, cần bổ sung phần thiếu trước.').send()
        return
    cl.user_session.set('spec_token',None)
    intake=cl.user_session.get('intake')
    if intake is None:
        from rag.orchestration.llm import build_chat_model
        options=cl.user_session.get('design_options') or {}
        intake=RequirementsIntake(build_chat_model(),technical={'num_wavelengths':int(options.get('num_wavelengths',21)),'resolution':20},
            proposal_retriever_factory=(lambda:FunnelRetriever(funnel=get_funnel(),k=load_lc_settings().top_k)) if options.get('retrieval',True) else None)
        cl.user_session.set('intake',intake)
    if intake.llm is None:
        from rag.orchestration.llm import build_chat_model
        intake.llm=build_chat_model()
    try:
        async with cl.Step(name='Trích xuất và kiểm tra CTKT', type='llm') as step:
            await run_blocking(intake.submit,text)
            step.output='Đã nhận CTKT; xem bảng review trước khi xác nhận.'
    except ValueError as exc:
        if control_command(text) in ('proposals','accept_proposals','accept_assumptions','example'):
            await cl.Message(content='Chưa áp dụng lựa chọn: '+clean(exc)).send()
        else:
            if not intake.errors:intake.errors=['LLM trả CTKT không hợp lệ: '+clean(exc)]
    await present_intake(intake)


@cl.action_callback('start_design')
async def start_design(action):
    lock=cl.user_session.get('operation_lock')
    if lock.locked():return
    async with lock:
        if cl.user_session.get('design'):return
        options=cl.user_session.get('design_options') or {}
        intake=RequirementsIntake(None,technical={'num_wavelengths':int(options.get('num_wavelengths',21)),'resolution':20},
            proposal_retriever_factory=(lambda:FunnelRetriever(funnel=get_funnel(),k=load_lc_settings().top_k)) if options.get('retrieval',True) else None)
        mapping={'max_excess_loss_db':'max_el','max_imbalance_db':'max_imb','max_insertion_loss_db':'max_il',
                 'max_phase_error_deg':'max_phase','min_return_loss_db':'min_rl','min_bandwidth_nm':'min_bw',
                 'center_wavelength_um':'center','wavelength_span_um':'span','mmi_width_um':'width',
                 'wg_width_nm':'wg_width','core_index':'core_index','cladding_index':'cladding_index'}
        intake.values=dict(EXAMPLE_SPEC)
        for field,option in mapping.items():
            if option in options:intake.values[field]=options[option]
        if intake.values['min_bandwidth_nm']==0:intake.values['min_bandwidth_nm']=None
        intake.sources={k:{'kind':'settings_review','quote':'Người dùng chọn duyệt settings'} for k in LABELS}
        # Model is loaded only if the user subsequently edits the draft in text.
        cl.user_session.set('intake',intake)
        await present_intake(intake)


@cl.action_callback('confirm_spec')
async def confirm_spec(action):
    lock=cl.user_session.get('operation_lock')
    if lock.locked():return
    async with lock:
        intake=cl.user_session.get('intake')
        expected=cl.user_session.get('spec_token')
        if not expected or not intake or cl.user_session.get('design') or action.payload.get('token')!=expected:return
        cl.user_session.set('spec_token',None)
        try:
            spec,receipt=intake.confirm(reviewed=True)
            options=cl.user_session.get('design_options') or {}
            design=await run_blocking(build_design,options,mode()==PLAN,spec,receipt)
            cl.user_session.set('design',design)
            await advance_design(design)
        except Exception as exc:
            await send_error(exc)


@cl.action_callback('approve_design')
async def approve_design(action):
    lock = cl.user_session.get('operation_lock')
    if lock.locked():
        return
    async with lock:
        design = cl.user_session.get('design')
        if not design or action.payload.get('token') != cl.user_session.get('approval_token') or not design.pending_simulation():
            return
        cl.user_session.set('approval_token', None)
        try:
            await advance_design(design)
        except Exception as exc:
            await send_error(exc)


@cl.action_callback('stop_design')
async def stop_design(action):
    lock = cl.user_session.get('operation_lock')
    if lock.locked():
        return
    async with lock:
        design = cl.user_session.get('design')
        if design and action.payload.get('token') == cl.user_session.get('approval_token') and design.pending_simulation():
            cl.user_session.set('approval_token', None)
            state = design.stop()
            await cl.Message(content=state['report']).send()
            await show_artifacts([design.folder / 'history.json', design.folder / 'report.md'])


@cl.action_callback('run_manual')
async def run_manual(action):
    lock = cl.user_session.get('operation_lock')
    if lock.locked():
        return
    async with lock:
        element = cl.user_session.get('manual_form')
        if not element or element.props['submitted'] or element.props['form_id'] != action.payload.get('form_id'):
            return
        try:
            params = parse_form(action.payload.get('parameters', {}))
        except (ValueError, TypeError) as exc:
            element.props['error'] = clean(exc)
            await element.update()
            return
        element.props.update(submitted=True, status='waiting', error='')
        await element.update()
        try:
            from rag.integrations.meep_tools import run_meep_mmi_2x2
            from functools import partial
            job = await run_blocking(partial(run_meep_mmi_2x2, **params))
            element.props['status'] = job.get('status', 'failed')
            element.props['error'] = clean(job.get('error') or '')
            documents, images = [], []
            paths = job.get('local_artifacts', [])
            if job.get('result') is not None:
                documents.append({'name': 'Kết quả solver', 'data': job['result']})
            for item in paths:
                path = Path(item)
                if path.suffix == '.png' and path.is_file():
                    images.append({'name': path.name, 'src': 'data:image/png;base64,' + base64.b64encode(path.read_bytes()).decode()})
                elif path.suffix == '.json' and path.is_file():
                    documents.append({'name': path.name, 'data': json.loads(path.read_text())})
            element.props.update(documents=documents, images=images)
            await show_artifacts(paths)
        except Exception as exc:
            element.props.update(status='failed', error=clean(exc))
        await element.update()


def knowledge_answer(question):
    from langgraph.checkpoint.memory import InMemorySaver
    from rag.orchestration.knowledge_agent import ask, build_knowledge_agent
    from rag.orchestration.llm import build_chat_model
    from rag.orchestration.toolbox import KnowledgeToolBox
    from rag.orchestration.tools import build_knowledge_tools
    toolbox = cl.user_session.get('toolbox')
    agent = cl.user_session.get('knowledge_agent')
    if agent is None:
        toolbox = KnowledgeToolBox(get_funnel())
        agent = build_knowledge_agent(build_chat_model(), build_knowledge_tools(toolbox), InMemorySaver())
        cl.user_session.set('toolbox', toolbox)
        cl.user_session.set('knowledge_agent', agent)
    return ask(agent, question, cl.user_session.get('thread_id'), toolbox)


async def analyze_wafer(image_path: str, question: str, image_name: str | None = None):
    """
    Send wafer image and question to FastAPI.
    """
    api_url = os.getenv(
        "WAFER_API_URL",
        "http://127.0.0.1:8001"
    ).rstrip("/")

    with open(image_path, "rb") as image_file:
        files = {
            "file": (
                image_name or Path(image_path).name,
                image_file,
                "application/octet-stream",
            )
        }

        data = {
            "question": question,
        }

        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                response = await client.post(
                    f"{api_url}/api/wafer/ask",
                    files=files,
                    data=data,
                )
        except httpx.RequestError as exc:
            raise RuntimeError(
                f"Không gọi được Wafer API tại {api_url}: {type(exc).__name__}: {exc}"
            ) from exc

    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:2000]
        raise RuntimeError(
            f"Wafer API trả về HTTP {exc.response.status_code}: {detail}"
        ) from exc

    return response.json()

async def present_wafer_result(result):
    prediction = result["prediction"]
    regions = prediction.get("regions", [])

    status = prediction.get("status", "unknown")
    image_score = prediction.get("image_anomaly_score", 0)

    # Prediction summary
    summary = [
        "## Wafer Defect Detection",
        f"**Image:** {prediction.get('image_id')}",
        f"**Status:** {status}",
        f"**Image anomaly score:** {image_score:.5f}",
        f"**Detected regions:** {len(regions)}",
    ]

    if regions:
        summary.extend([
            "",
            "### Detected Defects",
            "| Region | Defect type | Anomaly score | Confidence | Bounding box |",
            "|---|---|---:|---:|---|",
        ])

        for region in regions:
            summary.append(
                f"| {region['region_id']} "
                f"| {region['defect_name']} "
                f"| {region['anomaly_score']:.5f} "
                f"| {region['classification_confidence']:.2%} "
                f"| {region['bbox']} |"
            )

    if prediction.get("message"):
        summary.extend(["", prediction["message"]])

    elements = []
    overlay = prediction.get("overlay_png")
    if overlay:
        summary.extend(["", "Heatmap bất thường (đỏ là điểm cao), số trên box khớp cột Region."])
        elements.append(cl.Image(name="wafer_overlay.png", content=base64.b64decode(overlay),
                                 display="inline", size="large"))

    await cl.Message(content="\n".join(summary), elements=elements).send()

    if not regions:
        return

    # LLM answer
    await cl.Message(
        content="## Technical Analysis\n\n" + result["answer"]
    ).send()

    # Retrieved sources
    sources = result.get("sources", [])

    if sources:
        source_text = ["## Retrieved Documents"]

        for index, source in enumerate(sources, 1):
            source_text.append(
                f"**[{index}] {source['file_name']}**\n\n"
                f"{source['text'][:1200]}\n"
            )

        await cl.Message(
            content="\n".join(source_text)
        ).send()

    # Retrieval statistics
    stats = result.get("stats", {})
    if not stats:
        return

    await cl.Message(
        content=(
            "### Retrieval Statistics\n"
            f"- Documents returned: {stats.get('returned')}\n"
            f"- Hybrid hits: {stats.get('hybrid_hits')}\n"
            f"- Reranked: {stats.get('reranked')}\n"
            f"- Retrieval time: "
            f"{stats.get('timings_ms', {}).get('hybrid', 0):.1f} ms\n"
        )
    ).send()

@cl.on_message
async def on_message(message):
    lock = cl.user_session.get('operation_lock')
    if lock.locked():
        return
    async with lock:
        try:
            if mode() == WAFER:
                # Ảnh đính kèm theo tin nhắn thay cho ảnh đang dùng.
                images = [e for e in (message.elements or [])
                          if e.path and (e.mime or "").startswith("image/")]
                if images:
                    cl.user_session.set("wafer_image_path", images[-1].path)
                    cl.user_session.set("wafer_image_name", images[-1].name)

                image_path = cl.user_session.get("wafer_image_path")

                if not image_path or not Path(image_path).is_file():
                    await cl.Message(
                    content="Không tìm thấy ảnh wafer của phiên này. "
                    "Vui lòng tạo phiên mới và upload ảnh."
                    ).send()
                    return

                async with cl.Step(
                name="PatchCore + ResNet50 + RAG",
                type="tool"
                ) as step:
                    step.output = "Đang phân tích ảnh wafer và truy xuất tài liệu..."

                    result = await analyze_wafer(
                        image_path,
                        message.content.strip() or "Phân tích lỗi trên ảnh wafer này.",
                        cl.user_session.get("wafer_image_name"),
                    )

                    step.output = "Hoàn thành phân tích wafer."

                await present_wafer_result(result)
                return
            if mode() in (PLAN, FULL):
                await intake_message(message.content)
            elif mode() == MANUAL:
                await cl.Message(content='Dùng bảng tham số hoặc cài đặt CTKT và nút chạy của chế độ này.').send()
            elif mode() == KNOWLEDGE:
                answer = await run_blocking(knowledge_answer, message.content)
                async with cl.Step(name='Công cụ LangChain', type='tool') as step:
                    step.output = clean(json.dumps(answer['tool_calls'], ensure_ascii=False))
                sources = '\n'.join(f"[{s['ref']}] {s['file_name']} — chunk {s['chunk_index']}" for s in answer['cited'])
                await cl.Message(content=clean(answer['text'] + ('\n\n**Nguồn**\n' + sources if sources else ''))).send()
            else:
                from rag.generation.answer import build_llm, generate_answer
                async with cl.Step(name='Truy xuất tài liệu', type='retrieval') as step:
                    result = await run_blocking(lambda: get_funnel().search(message.content))
                    step.output = f'{len(result.candidates)} đoạn sau hybrid/rerank.'
                async with cl.Step(name='Sinh câu trả lời', type='llm'):
                    answer = await run_blocking(lambda: generate_answer(build_llm(load_settings().llm_model), message.content, result.candidates))
                sources = '\n'.join(f'[{i}] {c.file_name} — chunk {c.chunk_index}' for i, c in enumerate(result.candidates, 1))
                await cl.Message(content=clean(answer + '\n\n**Nguồn**\n' + sources)).send()
        except Exception as exc:
            await send_error(exc)
