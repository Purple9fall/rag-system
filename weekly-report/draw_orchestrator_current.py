"""Architecture as implemented on 2026-12-24; run with project Python."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch,FancyArrowPatch

out=Path(__file__).parent/'2026-12-24-full-orchestrator'
fig,ax=plt.subplots(figsize=(18,16));fig.patch.set_facecolor('#f4f7fb')
ax.set(xlim=(0,18),ylim=(0,16));ax.axis('off')
ink='#17324d';blue='#2463a5';green='#16786d';orange='#bc7427';muted='#5c7085'
plt.rcParams['svg.fonttype']='none'
def box(x,y,w,h,title,text='',color=blue):
 ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.02,rounding_size=.12',fc='white',ec=color,lw=1.5))
 ax.text(x+w/2,y+h-.14,title,ha='center',va='top',fontsize=12,fontweight='bold',color=color)
 if text:ax.text(x+w/2,y+h-.48,text,ha='center',va='top',fontsize=9.2,color=ink,linespacing=1.3)
def arrow(a,b,label='',dashed=False,color=muted,rad=0):
 ax.add_patch(FancyArrowPatch(a,b,arrowstyle='-|>',mutation_scale=14,lw=1.4,color=color,linestyle='--' if dashed else '-',connectionstyle=f'arc3,rad={rad}'))
 if label:ax.text((a[0]+b[0])/2,(a[1]+b[1])/2+.08,label,fontsize=9,color=color,ha='center',bbox=dict(fc='#f4f7fb',ec='none',pad=1))
ax.text(.45,15.55,'KIẾN TRÚC ORCHESTRATOR RAG – BO – MEEP',fontsize=23,fontweight='bold',color=ink)
ax.text(.45,15.15,'Theo code ngày 24/12/2026  •  LangGraph điều phối  •  Qwen cố vấn  •  BO chọn hình học  •  Python chấm metrics',fontsize=11,color=muted)
box(6,13.9,6,1,'01  NGƯỜI DÙNG / ENTRY POINT','CLI: lc_design.py  hoặc  Chainlit MMI\nCTKT tự nhiên hoặc settings được người dùng xác nhận')
box(6,12.65,6,.95,'02  REQUIREMENTS INTAKE / CONFIRM','Qwen trích JSON → Python kiểm tra đơn vị/ràng buộc\nHỏi thiếu / đề xuất RAG → duyệt → tạo DesignSession')
box(6,11.35,6,1,'03  RETRIEVE','3 truy vấn MMI → evidence có nguồn\nMột lần đầu phiên; lỗi/không có tài liệu → cảnh báo')
box(6,10,6,1.05,'04  PLAN','Công thức self-imaging → start + bounds\nGiao miền hình học; Qwen chỉ được thu hẹp bounds')
box(6,8.65,6,1.05,'05  PROPOSE','x = [L_MMI, input_offset, output_offset]\nĐiểm công thức → Sobol → GP + qLogNEI',green)
box(6,7.35,6,.95,'06  CHECK','Schema tham số + fabrication constraints\nKhông hợp lệ → ghi rejected, tính vào budget')
box(6,6.05,6,1,'07  SIMULATE','Synthetic hoặc MeepMMI2x2Simulator\nDừng chờ duyệt khi cấu hình yêu cầu',orange)
box(6,4.55,6,1.15,'08  EVALUATE','EL · imbalance · IL · phase error · return loss · BW\nCửa sổ đạt chứa 1550 nm; objective minimax\nCập nhật history + best; không dùng lượt lỗi để fit GP',green)
box(6,2.85,6,1.15,'09  WRITE REPORT / SAVE','Qwen tóm tắt (tùy chọn) + báo cáo theo dữ liệu\nhistory.json · report.md · convergence.png · best_spectra.png')
for ya,yb in [(13.9,13.6),(12.65,12.35),(11.35,11.05),(10,9.7),(8.65,8.3),(7.35,7.05),(6.05,5.7),(4.55,4)]:arrow((9,ya),(9,yb))
box(.45,11.1,4.5,1.55,'RAG RETRIEVAL FUNNEL','PostgreSQL cloud: metadata / chunks\nQdrant cloud: dense + sparse vectors\nFilter → hybrid search → rerank\nFunnelRetriever → documents + citations')
arrow((4.95,11.8),(6,11.8),'evidence')
arrow((4.95,12.55),(6,13.05),'RAG CTKT',dashed=True)
box(.45,9.1,4.5,1.45,'QWEN3.5-4B (TÙY CHỌN)','AnythingLLM qua Tailscale\nChat API dùng workspace slug\nJSON advice → Pydantic validate\nKhông tự gọi solver trong design graph')
arrow((4.95,10.25),(6,10.5),'advice',dashed=True)
box(.45,6.85,4.5,1.55,'BAYESIAN OPTIMIZATION','X chuẩn hóa [0,1]³; Y = −J\nSingleTaskGP + Standardize, float64\nqLogNEI, q=1 → ứng viên tiếp theo\nChỉ học kết quả hợp lệ của campaign',green)
arrow((4.95,8.05),(6,9.05),dashed=True,color=green)
box(.45,4.5,4.5,1.7,'NẠP TRI THỨC (LUỒNG RIÊNG)','Tài liệu → parse → chunk → embeddings\nPostgres lưu nội dung / metadata\nQdrant lưu vectors\nIngestion không chạy lại trong từng lượt BO')
arrow((.45,5.6),(.2,5.6),dashed=True)
arrow((.2,5.6),(.2,11.8),dashed=True)
arrow((.2,11.8),(.45,11.8),dashed=True)
box(13.05,8.85,4.5,1.7,'SOLVER TARGET / HTTP API','local → Mac: 127.0.0.1:8002\npc → EDA server qua Tailscale\noff → chặn kết nối mới\nSynthetic chạy trực tiếp, không qua API',orange)
box(13.05,6.35,4.5,1.85,'LUMERICAL-AUTOMATION','Job manager → Meep native/runtime\n2D FDTD hiệu dụng, Ez / ODD_Z\nInput 1 và 2 kích thích độc lập\nMỗi input: reference + MMI\nMonitor truyền, mode phức, phản xạ',orange)
arrow((15.3,8.85),(15.3,8.2))
arrow((12,6.65),(13.05,7.05),'job')
box(13.05,4.1,4.5,1.65,'ARTIFACT TỪ MEEP','T31 / T41 / T32 / T42\nS31 / S41 / S32 / S42 phức\nR11 / R22: flux sau trừ reference\nJSON + ảnh → data/processed/simulations',orange)
arrow((15.3,6.35),(15.3,5.75))
arrow((13.05,4.95),(12,5.05),'spectra')
for a,b in [((6,7.8),(5.55,7.8)),((5.55,7.8),(5.55,9)),((5.55,9),(6,9))]:arrow(a,b,color=orange)
ax.text(5.4,8.1,'rejected',rotation=90,fontsize=8,color=orange)
# Feedback routed along the gap to avoid obscuring nodes.
for a,b in [((12,4.8),(12.55,4.8)),((12.55,4.8),(12.55,9.15)),((12.55,9.15),(12,9.15))]:arrow(a,b,color=green)
ax.text(12.72,7.5,'CÒN BUDGET → ĐỀ XUẤT TIẾP',rotation=90,ha='center',fontsize=9,color=green,bbox=dict(fc='#f4f7fb',ec='none'))
ax.text(9,4.23,'Hết budget / lỗi dừng / đạt và bật stop-on-pass',ha='center',fontsize=9,color=muted,bbox=dict(fc='#f4f7fb',ec='none'))
box(13.05,2.05,4.5,1.45,'AUDIT VÀ GIỚI HẠN','Snapshot ghi sau từng node\nCheckpoint graph chỉ ở RAM\nChưa resume sau khi process chết\nThiếu metrics → lỗi, không gán số đạt')
box(.45,2.05,4.5,1.45,'CÁC PROFILE CHAT KHÁC','RAG Q&A → funnel + generation\nKnowledge Agent → search/list/read tools\nManual → nhập tham số, chạy 1 job\nĐộc lập với vòng MMI design')
ax.text(.45,1.35,'ĐƯỜNG LIỀN: luồng điều phối / dữ liệu     ĐƯỜNG ĐỨT: thành phần hỗ trợ tùy chọn',fontsize=10,color=muted)
ax.text(.45,.88,'Hiện tại: RAG hỗ trợ đề xuất CTKT và truy xuất ở đầu phiên; Qwen tư vấn và tóm tắt. LangGraph điều phối toàn vòng, không có Supervisor LLM độc lập.',fontsize=11,color=ink)
ax.text(.45,.42,'CTKT lưu trích dẫn và spec hash sau xác nhận; chiết suất hiệu dụng, design rules và solver vẫn cần hiệu chuẩn.',fontsize=10,color=muted)
out.mkdir(exist_ok=True)
for ext in ['png','svg','pdf']:fig.savefig(out/f'orchestrator-current.{ext}',dpi=170,bbox_inches='tight',facecolor=fig.get_facecolor())
plt.close(fig)
svg=(out/'orchestrator-current.svg').read_text();svg=svg[svg.index('<svg'):]
(out/'architecture.html').write_text('<!doctype html><html lang="vi"><meta charset="utf-8"><title>Orchestrator hiện tại</title><style>body{margin:0;background:#f4f7fb;font-family:system-ui}header{padding:20px}svg{width:100%;height:auto}a{color:#2463a5}</style><header><a href="orchestrator-current.svg">SVG</a> · <a href="orchestrator-current.pdf">PDF</a> · <a href="orchestrator-current.png">PNG</a> · <a href="RUNBOOK.md">Hướng dẫn chạy</a></header>'+svg+'</html>')
print(out/'architecture.html')
