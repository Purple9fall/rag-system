"""Human-approved requirements intake. The LLM extracts evidence, Python owns units/spec."""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
import unicodedata
from dataclasses import asdict
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .eda.spec import DesignSpec, DEFAULT_DEVICE
from .eda.parameters import MMIParameters
from .eda.formulas import estimate_mmi
from .eda.constraints import FabConstraints, check_candidate
from .knowledge_agent import message_text

FieldName = Literal['device_type','split_ratio','center_wavelength_um','wavelength_span_um',
    'max_excess_loss_db','max_imbalance_db','max_insertion_loss_db','max_phase_error_deg',
    'min_return_loss_db','min_bandwidth_nm','mmi_width_um','wg_width_nm','core_index','cladding_index']
LABELS = {
 'device_type':'Loại thiết bị (hiện hỗ trợ MMI 2x2)', 'split_ratio':'Tỷ lệ chia (hiện hỗ trợ 50:50)',
 'center_wavelength_um':'Bước sóng trung tâm', 'wavelength_span_um':'Độ rộng dải khảo sát',
 'max_excess_loss_db':'EL tối đa','max_imbalance_db':'Imbalance tối đa','max_insertion_loss_db':'IL tối đa mỗi nhánh',
 'max_phase_error_deg':'Sai số pha tối đa','min_return_loss_db':'Return loss tối thiểu','min_bandwidth_nm':'Bandwidth tối thiểu chứa center',
 'mmi_width_um':'Độ rộng MMI','wg_width_nm':'Độ rộng waveguide','core_index':'Chiết suất lõi hiệu dụng 2D','cladding_index':'Chiết suất lớp bao'}
OPTIONAL = {'max_insertion_loss_db','max_phase_error_deg','min_return_loss_db','min_bandwidth_nm'}
EXAMPLE_SPEC = dict(device_type='mmi_2x2',split_ratio='50:50',center_wavelength_um=1.55,wavelength_span_um=.1,
 max_excess_loss_db=1.,max_imbalance_db=1.,max_insertion_loss_db=4.6,max_phase_error_deg=5.,
 min_return_loss_db=20.,min_bandwidth_nm=50.,mmi_width_um=4.,wg_width_nm=500.,core_index=2.85,cladding_index=1.444)
UNITS = {k:('um' if k.endswith('_um') else 'nm' if k.endswith('_nm') else 'dB' if k.endswith('_db') else 'deg' if k.endswith('_deg') else '') for k in LABELS}


def control_command(text):
    """Recognize whole-input commands across Vietnamese tone placement/NFC/NFD."""
    normalized=unicodedata.normalize('NFKD',text.casefold().replace('đ','d'))
    normalized=''.join(c for c in normalized if not unicodedata.combining(c))
    normalized=' '.join(normalized.split()).strip(' .!?')
    if normalized in {'huy','huy bo','cancel','thoat','exit','quit'}:return 'cancel'
    if normalized in {'xac nhan','confirm'}:return 'confirm'
    if normalized in {'dung de xuat','de xuat','use proposals'}:return 'proposals'
    if normalized in {'chap nhan de xuat','accept proposals'}:return 'accept_proposals'
    if normalized in {'chap nhan gia dinh','accept assumptions'}:return 'accept_assumptions'
    if normalized in {'dung mau thu','use example'}:return 'example'
    return None


def explicit_device_context(text):
    """Read unambiguous topology/ratio literals directly; never infer either from defaults."""
    facts=[]
    topology=re.search(r'(?i)\bMMI\s*(?:coupler\s*)?([0-9]+)\s*[x×✕X]\s*([0-9]+)\b',text)
    if topology:
        if topology.group(1)=='2' and topology.group(2)=='2':
            facts.append(dict(field='device_type',value='mmi_2x2',unit='',quote=topology.group()))
    ratio=re.search(r'(?<![\d.])50\s*[:/]\s*50(?![\d.])',text)
    if not ratio:ratio=re.search(r'(?i)chia\s*(?:đều|đôi)|equal\s*split',text)
    # Mixed or explicitly unequal ratios must be clarified instead of overriding with 50:50.
    ratios=re.findall(r'(?<![\d.])(\d+)\s*[:/]\s*(\d+)(?![\d.])',text)
    if ratio and all(a=='50' and b=='50' for a,b in ratios):
        facts.append(dict(field='split_ratio',value='50:50',unit='',quote=ratio.group()))
    return facts


def explicit_user_facts(text):
    """Preserve narrowly recognizable user statements, even if the LLM schema fails."""
    facts=explicit_device_context(text)
    number=r'[0-9]+(?:[.,][0-9]+)?'
    patterns={
        'center_wavelength_um':r'(?:tại|quanh|bước sóng(?: trung tâm)?(?: là)?|center(?: wavelength)?(?: is)?)\s*('+number+r')\s*(nm|[µμu]m)\b',
        'max_excess_loss_db':r'(?:\bEL|excess loss)\s*(?:tối đa|không quá|max(?:imum)?|at most|≤|<=)\s*('+number+r')\s*(dB)\b',
    }
    for field,pattern in patterns.items():
        matches=list(re.finditer(pattern,text,re.I))
        # Leave multiple alternatives to the clarification flow, never pick one silently.
        if len(matches)!=1:continue
        match=matches[0]
        facts.append(dict(field=field,value=match.group(1),unit=match.group(2),quote=match.group()))
    return facts


class Fact(BaseModel):
    model_config = ConfigDict(extra='forbid')
    field: FieldName
    value: str | None  # exact numeric substring, or device/ratio string
    unit: str = ''
    quote: str
    disabled: bool = False


class FieldQuestion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    field: FieldName
    question: str
    reasoning: str | None = None
    quote: str | None = None  # optional question metadata; never used to set spec values


class Extraction(BaseModel):
    model_config = ConfigDict(extra='forbid')
    facts: list[Fact]
    questions: list[str | FieldQuestion] = []


def json_object(text):
    if '</think>' in text: text=text.split('</think>')[-1]
    text=text.strip()
    if text.startswith('```'): text='\n'.join(text.splitlines()[1:-1])
    def unique_keys(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ValueError(f'JSON lặp khóa {key}')
            result[key]=value
        return result
    return json.loads(text,object_pairs_hook=unique_keys)


def parse_json(text):
    return Extraction.model_validate(json_object(text))


def normalize(fact: Fact, utterance: str):
    if not fact.quote.strip() or fact.quote not in utterance:
        raise ValueError('Trích dẫn phải nằm nguyên văn trong câu người dùng')
    key=fact.field
    if fact.disabled:
        if key not in OPTIONAL or not re.search(r'bỏ|không.*(cần|xét|ràng buộc)|disable|ignore|skip',fact.quote,re.I):
            raise ValueError('Chỉ bỏ chỉ tiêu tùy chọn khi người dùng nói rõ')
        return None
    if fact.value is None: raise ValueError('Thiếu giá trị')
    if key=='device_type':
        if not re.search(r'\bMMI\s*(?:coupler\s*)?2\s*[x×✕]\s*2\b',fact.quote,re.I):raise ValueError('Chỉ hỗ trợ MMI 2x2; cần xác nhận loại thiết bị')
        return 'mmi_2x2'
    if key=='split_ratio':
        if not re.search(r'50\s*[:/]\s*50|chia\s*(đều|đôi)|equal\s*split',fact.quote,re.I):raise ValueError('Chỉ hỗ trợ tỷ lệ 50:50')
        return '50:50'
    if not re.search(r'(?<![\d.,])'+re.escape(fact.value)+r'(?![\d.,])',fact.quote):raise ValueError('Số trích xuất không có trong trích dẫn')
    value=float(fact.value.replace(',','.'))
    if not math.isfinite(value):raise ValueError('Số phải hữu hạn')
    unit=fact.unit.strip().lower().replace('µ','u').replace('μ','u').replace('°','deg')
    if unit and unit not in fact.quote.lower().replace('µ','u').replace('μ','u').replace('°','deg'):
        raise ValueError('Đơn vị không có trong trích dẫn')
    if unit:
        normalized_quote=fact.quote.lower().replace('µ','u').replace('μ','u').replace('°','deg')
        if not re.search(re.escape(fact.value.lower())+r'\s*'+re.escape(unit)+r'(?![a-z])',normalized_quote):
            raise ValueError('Số và đơn vị phải đứng cùng nhau trong trích dẫn')
    target=UNITS[key]
    if target in ('um','nm'):
        factors={'nm':.001,'um':1.,'mm':1000.,'m':1e6}
        if unit not in factors:raise ValueError('Cần đơn vị độ dài rõ ràng: nm/um/µm/mm/m')
        value*=factors[unit]*(1000 if target=='nm' else 1)
    elif target=='dB':
        if unit!='db':raise ValueError('Ngưỡng loss phải có đơn vị dB')
    elif target=='deg':
        if unit in ('rad','radian'):value=math.degrees(value)
        elif unit not in ('deg','độ'):raise ValueError('Sai số pha cần độ/deg hoặc rad')
    elif unit not in ('','1'):raise ValueError('Chiết suất không có đơn vị')
    return value


def extraction_response(llm, prompt, *, progress=None, deadline=600., max_chars=100_000):
    """Consume SSE without displaying private reasoning; no automatic fallback/retry."""
    if not callable(getattr(llm, 'stream', None)):
        return message_text(llm.invoke(prompt).content)
    started=time.monotonic()
    notified=started
    parts=[]
    size=0
    stream=llm.stream(prompt)
    try:
        for chunk in stream:
            now=time.monotonic()
            if now-started > deadline:raise TimeoutError('Vượt giới hạn thời gian sinh CTKT')
            text=message_text(chunk.content)
            size+=len(text)
            if size>max_chars:raise ValueError('Response trích xuất vượt giới hạn độ dài')
            parts.append(text)
            if progress and text and (len(parts)==1 or now-notified>=15):
                progress(f'Đang nhận dữ liệu từ model ({now-started:.0f}s); chưa gửi solver...')
                notified=now
    finally:
        close=getattr(stream,'close',None)
        if close:close()
    return ''.join(parts)


class RequirementsIntake:
    def __init__(self, llm, technical=None, *, proposal_retriever=None, proposal_retriever_factory=None, agent_mode=False):
        self.agent_mode=agent_mode
        self.llm=llm
        self.proposal_retriever=proposal_retriever
        self.proposal_retriever_factory=proposal_retriever_factory
        self.pending_proposals=None
        self.proposal_history=[]
        self.technical={"num_wavelengths":21,"resolution":20,**(technical or {})}
        self.values={};self.sources={};self.turns=[];self.errors=[];self.questions=[]
        self.raw_inputs=[]
        self.field_questions={}
        self.extractions=[]
        self.format_repairs=0
        self.extraction_failure=None
        self.acknowledged_warnings=[]
        self.confirmed=False

    def submit(self, utterance, *, progress=None):
        self.confirmed=False
        command=control_command(utterance)
        if command in ('cancel','confirm'):
            raise ValueError('Lệnh điều khiển phải được xử lý trước khi gọi LLM')
        if command=='proposals':
            # Recover explicit identity facts even when a previous model omitted them.
            for text in self.raw_inputs:
                for item in explicit_user_facts(text):
                    key=item['field']
                    if key not in self.values:
                        self.values[key]=normalize(Fact(**item),text)
                        self.sources[key]={'kind':'user','quote':item['quote'],'source_value':item['value'],'source_unit':item['unit'],'extraction':'literal_context'}
            self.field_questions={k:q for k,q in self.field_questions.items() if k not in self.values}
            from .grounded_proposals import generate
            self.pending_proposals=None
            try:self.pending_proposals=generate(self,progress)
            except Exception as exc:
                from .errors import redact
                self.pending_proposals={'proposals':{},'evidence':[],'notes':['Không đề xuất được từ RAG: '+redact(exc)],'rejected':[]}
            self.proposal_history.append(self.pending_proposals)
            self.turns.append(utterance)
            return
        if command in ('accept_proposals','accept_assumptions'):
            from .grounded_proposals import fingerprint
            pending=self.pending_proposals
            bucket='proposals' if command=='accept_proposals' else 'assumptions'
            if not pending or not pending.get(bucket):raise ValueError('Chưa có '+('đề xuất RAG' if bucket=='proposals' else 'giả định')+' để chấp nhận')
            if pending['spec_hash']!=fingerprint(self.values):raise ValueError('CTKT đã thay đổi; cần truy xuất/đề xuất lại')
            for key,item in pending[bucket].items():
                if key not in self.values:
                    self.values[key]=item['value'];self.sources[key]={**item['source'],'kind':('accepted_rag_proposal' if bucket=='proposals' else 'accepted_engineering_assumption'),'acceptance':utterance}
            # Other group remains reviewable against the updated draft, without overwriting inputs.
            import copy
            self.pending_proposals=copy.deepcopy(pending)
            self.pending_proposals[bucket]={}
            self.pending_proposals['spec_hash']=fingerprint(self.values)
            self.field_questions={k:q for k,q in self.field_questions.items() if k not in self.values}
            self.turns.append(utterance)
            return
        if command=='example':
            for k,v in EXAMPLE_SPEC.items():
                if k not in self.values:
                    self.values[k]=v;self.sources[k]={'kind':'accepted_example','quote':utterance}
            self.field_questions={k:q for k,q in self.field_questions.items() if k not in self.values}
            self.turns.append(utterance)
            return
        self.raw_inputs.append(utterance)
        self.pending_proposals=None
        literal_facts={f['field']:f for f in explicit_user_facts(utterance)}
        for key,item in literal_facts.items():
            self.values[key]=normalize(Fact(**item),utterance)
            self.sources[key]={'kind':'user','quote':item['quote'],'source_value':item['value'],'source_unit':item['unit'],'extraction':'literal_context'}
        prompt=[('system',
            'Extract ONLY explicitly stated MMI requirements from the latest user message. No defaults, no guessing. '
            'Return JSON only matching schema. Each fact quote must be an exact substring; value must be the exact numeric substring '
            '(do not convert units). field names indicate target units but unit must be the source unit. '
            'Record device_type only for explicitly mentioned MMI type, split_ratio only for explicit ratio/equal split. '
            'If a sweep is given only as endpoints, ask for center and span rather than calculating them. '
            'For conflicts in one message return both facts; for unsupported requests or ambiguity put questions. Do not ask questions about absent fields: Python handles missing fields. '
            'Only fields in this schema are supported; do not claim support for tapers, other materials/stacks or other topology. '
            'disabled=true only if the user explicitly says to skip that metric. '
            'Keep quote short, include value and unit. Final answer must be JSON only. '
            'JSON format: {"facts":[{"field":"FIELD","value":"NUMBER_AS_WRITTEN","unit":"SOURCE_UNIT","quote":"EXACT_QUOTE","disabled":false}],"questions":[]}. '
            'Allowed FIELD: '+', '.join(LABELS)+
            '\nCurrent draft (context only; never repeat old facts): '+json.dumps(self.values,ensure_ascii=False)+
            '\nMissing fields: '+', '.join(self.missing)+
            '\nUnresolved questions: '+json.dumps(self.questions,ensure_ascii=False)),
            ('human',utterance)]
        # Nothing is merged if JSON itself is malformed.
        self.extraction_failure=None
        self.errors=['Chưa trích xuất thành công yêu cầu mới; hãy nhập lại hoặc hủy.']
        try:
            raw=extraction_response(self.llm,prompt,progress=progress)
            try:
                result=parse_json(raw)
            except (ValueError,TypeError) as formatting_error:
                if progress:progress('JSON chưa đúng định dạng; yêu cầu model sửa một lần, chưa gửi solver...')
                self.format_repairs+=1
                repair=[('system',
                    'Extract the original user requirements and return exactly ONE JSON object. No markdown, no duplicate keys, no drafts. '
                    'Use only explicit facts from original_user_text. Keep raw numeric strings and source units; do not convert. '
                    'quotes must be exact substrings of original_user_text. Never fill absent fields. '
                    'facts schema: {"field":"FIELD","value":"raw string","unit":"source unit","quote":"exact quote","disabled":false}. '
                    'Allowed FIELD: '+', '.join(LABELS)+'. '
                    'Use questions=[] for absent fields (Python asks those); retain string questions for unsupported/ambiguous requirements. '
                    'Output format: {"facts":[...],"questions":[]}.'),
                    ('human',json.dumps({'original_user_text':utterance,'current_draft':self.values,
                                        'invalid_response':raw[:12000],'format_error':str(formatting_error)[:500]},ensure_ascii=False))]
                # Only formatting errors trigger one repair. Transport errors never retry.
                result=parse_json(extraction_response(self.llm,repair,progress=progress))
        except Exception as exc:
            from .errors import redact, connection_hint
            hint=connection_hint(exc)
            if isinstance(exc,ValueError):
                detail='JSON/định dạng câu trả lời chưa hợp lệ sau một lần sửa. Các dữ kiện rõ đã được giữ; nhập lại phần cần sửa hoặc hủy.'
            else:detail=redact(exc)
            message=f'Trích xuất thất bại ({type(exc).__name__}): {detail} {hint} Chưa xác nhận/chưa gửi solver.'
            self.errors=[message]
            # Only JSON/schema failure is reviewable; transport/semantic errors remain blocking.
            self.extraction_failure=message if isinstance(exc,(ValueError,TypeError)) else None
            raise ValueError(message) from exc
        updates={};errors=[]
        for fact in result.facts:
            if fact.field in literal_facts:continue
            try:
                v=normalize(fact,utterance)
                if fact.field in updates and updates[fact.field][0]!=v:
                    raise ValueError('Có hai yêu cầu mâu thuẫn trong cùng câu; hãy nêu lại một giá trị')
                updates[fact.field]=(v,{'kind':'user','quote':fact.quote,'source_value':fact.value,'source_unit':fact.unit})
            except ValueError as exc:
                errors.append(f'{LABELS[fact.field]}: {exc}')
        for key,item in literal_facts.items():
            updates[key]=(normalize(Fact(**item),utterance),{'kind':'user','quote':item['quote'],'source_value':item['value'],'source_unit':item['unit'],'extraction':'literal_context'})
        self.turns.append(utterance);self.errors=errors;self.questions=[]
        self.extractions.append(result.model_dump())
        for k,(value,source) in updates.items():self.values[k]=value;self.sources[k]=source
        for question in result.questions:
            if isinstance(question,str):self.questions.append(question)
            elif question.field not in self.values:self.field_questions[question.field]=question.question
            elif question.field not in literal_facts:self.questions.append(question.question)
        self.field_questions={k:q for k,q in self.field_questions.items() if k not in self.values}

    @property
    def missing(self):
        excluded={'mmi_width_um','wg_width_nm'} if self.agent_mode else set()
        return [k for k in LABELS if k not in self.values and k not in excluded]

    def validate(self, *, reviewed=False):
        if self.missing:raise ValueError('Chưa đủ CTKT')
        reviewable=self.extraction_failure and self.errors==[self.extraction_failure]
        if self.questions or (self.errors and not (reviewed and reviewable)):
            if reviewable:raise ValueError('Đã đủ bảng CTKT; có lỗi định dạng LLM cũ. Đọc lại bảng rồi xác nhận để dùng chính các giá trị đang hiển thị; cảnh báo được lưu vào history.')
            raise ValueError('Còn câu hỏi/lỗi trích xuất cần làm rõ')
        v={**({'mmi_width_um':4.,'wg_width_nm':500.} if self.agent_mode else {}),**self.values}
        if v['device_type']!='mmi_2x2' or v['split_ratio']!='50:50':raise ValueError('Chỉ hỗ trợ MMI 2x2 chia 50:50')
        device={k:v[k] for k in ('mmi_width_um','wg_width_nm','core_index','cladding_index')}
        device.update(self.technical)
        spec=DesignSpec(**{k:v[k] for k in LABELS if k not in device and k not in ('device_type','split_ratio')},device=device,metric_scope='band',bandwidth_contains_center=True)
        est=estimate_mmi(device['mmi_width_um'],device['core_index'],v['center_wavelength_um'],device['cladding_index'],2,'paired')
        params={**spec.device,'mmi_length_um':est['mmi_length_um'],'input_offset_um':est['port_offset_um'],
                'output_offset_um':est['port_offset_um'],'wavelength_min_um':v['center_wavelength_um']-v['wavelength_span_um']/2,
                'wavelength_max_um':v['center_wavelength_um']+v['wavelength_span_um']/2}
        MMIParameters.model_validate(params)
        violations=check_candidate(params,FabConstraints())
        if violations:raise ValueError('; '.join(violations))
        return spec

    def review(self):
        lines=['## CTKT đang thu thập','','| Yêu cầu | Giá trị chuẩn hóa | Nguồn | Trích dẫn |','|---|---|---|---|']
        if self.agent_mode:
            lines.insert(1,'Geometry chưa được người dùng chỉ định là biến thiết kế. Điểm khởi đầu mặc định W=4 µm, waveguide=500 nm không phải ràng buộc cố định; agent được thay đổi trong miền hợp lệ.')
        for key,label in LABELS.items():
            value=self.values.get(key,'CHƯA CÓ')
            source=self.sources.get(key,{}).get('kind','thiếu')
            quote=self.sources.get(key,{}).get('quote','').replace('|','/').replace('\n',' ')
            lines.append(f'| {label} | {value} {UNITS[key]} | {source} | {quote} |')
        lines+=['',f'Cấu hình kỹ thuật: paired imaging, {self.technical}, PML 1 µm, port length 3.5 µm. Chiết suất 2.85 nếu chấp nhận giả định là GIẢ ĐỊNH hiệu dụng 2D, chưa được hiệu chuẩn.']
        if self.missing:
            lines+=['','Cần bổ sung: '+', '.join(LABELS[k] for k in self.missing),
                    'Nhập “đề xuất” để RAG tìm bằng chứng, xem đề xuất rồi nhập “chấp nhận đề xuất”. Không có nguồn thì xem phần GIẢ ĐỊNH kỹ thuật để duyệt riêng hoặc tự bổ sung.',
                    'Có thể dùng “dùng mẫu thử” nếu chủ động chọn cấu hình demo cố định. Các giá trị sẽ được hiển thị trong draft trước xác nhận.']
        if self.pending_proposals and (self.pending_proposals.get('proposals') or self.pending_proposals.get('assumptions') or self.missing):
            pending=self.pending_proposals
            lines+=['','## Đề xuất RAG — chưa áp dụng']
            for key,item in pending.get('proposals',{}).items():
                source=item['source']
                lines += [f"- {LABELS[key]}: {item['value']} {UNITS[key]} [{source['ref']}] {source['file_name']}, chunk {source['chunk_index']}",
                          f"  Trích dẫn: {source['quote']}",f"  Lý do/giả định: {source['rationale']}"]
            if pending.get('assumptions'):
                lines+=['','## GIẢ ĐỊNH kỹ thuật khởi đầu — KHÔNG phải số liệu từ RAG']
                for key,item in pending['assumptions'].items():
                    lines += [f"- {LABELS[key]}: {item['value']} {UNITS[key]} — {item['source']['rationale']}"]
                lines+=['Nhập “chấp nhận giả định” để áp dụng riêng nhóm này. Sau đó vẫn phải review và xác nhận CTKT.']
            lines+=['- '+note for note in pending.get('notes',[])+pending.get('rejected',[])]
            if pending.get('proposals'):lines+=['Nhập “chấp nhận đề xuất” để đưa các giá trị này vào draft; sau đó vẫn cần xác nhận CTKT.']
        lines+=['- '+x for x in self.errors+self.questions]
        # Missing fields are already listed once above; do not repeat the model's question for each one.
        if not self.missing:
            try:self.validate()
            except ValueError as exc:lines+=['','Lỗi kiểm tra: '+str(exc)]
        return '\n'.join(lines)

    def confirm(self, *, reviewed=False):
        spec=self.validate(reviewed=reviewed)
        if reviewed and self.extraction_failure and self.errors==[self.extraction_failure]:
            self.acknowledged_warnings.append({'warning':self.extraction_failure,'action':'user_confirmed_displayed_spec','values':dict(self.values)})
            self.errors=[]
            self.extraction_failure=None
        self.confirmed=True
        body={'values':dict(self.values),'sources':dict(self.sources),'turns':list(self.turns),'raw_inputs':list(self.raw_inputs),
              'confirmed_spec':asdict(spec),'confirmed':True,'extractions':list(self.extractions),'format_repairs':self.format_repairs,'proposal_history':self.proposal_history,'acknowledged_warnings':self.acknowledged_warnings}
        body['spec_sha256']=hashlib.sha256(json.dumps(asdict(spec),sort_keys=True).encode()).hexdigest()
        return spec,body


def collect_cli(llm, request, *, read=None, write=None, technical=None, proposal_retriever_factory=None, agent_mode=False):
    read=read or input
    write=write or print
    intake=RequirementsIntake(llm,technical,proposal_retriever_factory=proposal_retriever_factory,agent_mode=agent_mode)
    pending=request
    while True:
        command=control_command(pending)
        if command=='cancel':return None
        if command=='confirm':
            try:return intake.confirm(reviewed=True)
            except ValueError as exc:write(str(exc))
        elif not pending.strip():
            write('Yêu cầu đang trống; hãy nhập CTKT hoặc hủy.')
        else:
            if command=='proposals':write('Truy xuất RAG để lập đề xuất có nguồn; chưa áp dụng/chưa chạy solver.')
            elif command in ('accept_proposals','accept_assumptions','example'):write('Cập nhật draft theo lựa chọn rõ ràng của bạn; chưa chạy solver.')
            else:write('Đang trích xuất CTKT; chưa gửi job solver...')
            try:intake.submit(pending,progress=lambda text:write(text))
            except (ValueError,TypeError) as exc:
                if command in ('proposals','accept_proposals','accept_assumptions','example'):
                    write(f'Chưa áp dụng lựa chọn: {exc}')
                else:
                    if not intake.errors:intake.errors=[f'LLM trả dữ liệu không hợp lệ: {exc}']
                    intake.confirmed=False
            write(intake.review())
        try:
            pending=read('Bổ sung/sửa CTKT, “đề xuất”, “chấp nhận đề xuất”/“chấp nhận giả định”, “xác nhận” để chạy, hoặc “hủy/huỷ”: ')
        except (EOFError,KeyboardInterrupt):
            write('Đã hủy tiếp nhận CTKT; chưa tạo phiên thiết kế.')
            return None
