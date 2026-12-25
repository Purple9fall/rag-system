"""Campaign figures generated from the persisted measurements."""
def plot_campaign(state, folder):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt
    rows=[h for h in state.get('history',[]) if h.get('status')=='ok']
    if not rows:return
    fig,ax=plt.subplots(figsize=(8,4))
    values=[h['objective'] for h in rows]; best=[]
    for v in values:best.append(min(v,best[-1]) if best else v)
    ax.plot([h['iteration'] for h in rows],values,'o-',label='Objective')
    ax.plot([h['iteration'] for h in rows],best,label='Best so far')
    ax.axhline(1,color='green',linestyle='--',label='Feasibility threshold')
    ax.set(xlabel='Trial',ylabel='Normalized objective');ax.legend();fig.tight_layout()
    fig.savefig(folder/'convergence.png',dpi=150);plt.close(fig)
    best=state.get('best')
    if not best:return
    sp=best['metrics'].get('spectrum',{});wls=sp.get('wavelengths_um',[])
    keys=['excess_loss_db','imbalance_db','insertion_loss_db','phase_error_deg','return_loss_db']
    fig,axes=plt.subplots(3,2,figsize=(10,10));spec=state['spec']
    limits=['max_excess_loss_db','max_imbalance_db','max_insertion_loss_db','max_phase_error_deg','min_return_loss_db']
    for ax,key,limit in zip(axes.flat,keys,limits):
        if key in sp:ax.plot([w*1000 for w in wls],sp[key])
        if spec.get(limit) is not None:ax.axhline(spec[limit],color='red',linestyle='--')
        ax.set(title=key,xlabel='Wavelength (nm)');ax.grid(alpha=.2)
    axes.flat[-1].axis('off');fig.tight_layout();fig.savefig(folder/'best_spectra.png',dpi=150);plt.close(fig)


def attach_solver_figures(state, folder):
    """Copy actual solver PNG artifacts into the campaign; never synthesize field maps."""
    from pathlib import Path
    import shutil
    folder=Path(folder)
    rows=state.get('history',[])
    is_synthetic=(state.get('run_metadata') or {}).get('simulator')=='synthetic' or any(
        (h.get('meta') or {}).get('synthetic') for h in rows)
    if is_synthetic:
        return '\n## Trường điện từ / waveform\n\nPhiên này dùng **synthetic**, không giải trường Maxwell nên không có bản đồ Ez. Các phổ/metrics là dữ liệu tổng hợp để thử loop; muốn có ảnh trường phải chạy backend `meep`.\n'
    if (state.get('run_metadata') or {}).get('simulator')!='meep':return ''
    entries=[]
    best_iteration=(state.get('best') or {}).get('iteration')
    for row in rows:
        if row.get('status')!='ok':continue
        meta=row.get('meta') or {}
        paths=[Path(p) for p in meta.get('local_artifacts',[]) if Path(p).suffix.lower()=='.png']
        # Older histories may only record artifact_dir.
        if not paths and meta.get('artifact_dir'):
            paths=[Path(meta['artifact_dir'])/'mmi_2x2_results.png']
        for index,source in enumerate(paths):
            if not source.is_file():continue
            relative=Path('solver_figures')/f"trial_{row['iteration']:03d}_{index}_{source.name}"
            target=folder/relative;target.parent.mkdir(parents=True,exist_ok=True)
            if source.resolve()!=target.resolve():shutil.copy2(source,target)
            title=f"Lượt {row['iteration']+1}"+(' — thiết kế tốt nhất trong phiên' if row['iteration']==best_iteration else '')
            entries.append((row['iteration']!=best_iteration,title,relative.as_posix(),meta.get('job_id')))
    if not entries:
        return '\n## Trường điện từ / waveform\n\nChưa có ảnh trường Meep tải về trong các lượt thành công. Kiểm tra `meta.local_artifacts`, tùy chọn `save_plot` và artifact trên solver server. Không tạo ảnh trường từ các metric vô hướng.\n'
    lines=['','## Trường điện từ và phổ từ Meep','',
           'Ảnh gốc do solver xuất (trường Ez chuẩn hóa và phổ truyền); ảnh sáng hơn không tự đồng nghĩa đạt spec.']
    for _,title,path,job_id in sorted(entries):
        lines+=['',f'### {title}',f'Job: `{job_id}`','',f'![{title}]({path})']
    return '\n'.join(lines)+'\n'
