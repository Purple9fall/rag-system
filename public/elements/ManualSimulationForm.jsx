import { useState } from "react";

function clean(value) {
  if (value == null) return "—";
  if (typeof value === "boolean") return value ? "Có" : "Không";
  if (typeof value === "number") return Number.isFinite(value) ? Number(value.toPrecision(7)).toLocaleString("en-US", {maximumSignificantDigits: 7}) : "—";
  return String(value);
}
function label(key) { return key.replace(/_/g, " "); }
function ResultValue({value}) {
  if (value == null || typeof value !== "object") return <span>{clean(value)}</span>;
  if (Array.isArray(value)) {
    if (!value.length) return <span>—</span>;
    return <div className="overflow-x-auto"><table className="w-full text-sm"><tbody>{value.map((item, i) =>
      <tr key={i}><td className="border p-2 text-muted-foreground">{i + 1}</td><td className="border p-2"><ResultValue value={item}/></td></tr>
    )}</tbody></table></div>;
  }
  const entries = Object.entries(value);
  const arrays = entries.length > 0 && entries.every(([, v]) => Array.isArray(v) && v.every(x => x == null || typeof x !== "object"));
  if (arrays) return <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr>{entries.map(([k]) => <th className="border p-2" key={k}>{label(k)}</th>)}</tr></thead>
    <tbody>{Array.from({length: Math.max(0, ...entries.map(([,v]) => v.length))}, (_, i) => <tr key={i}>{entries.map(([k,v]) => <td className="border p-2 whitespace-nowrap" key={k}>{clean(v[i])}</td>)}</tr>)}</tbody></table></div>;
  return <div className="space-y-2">{entries.map(([k,v]) => typeof v === "object" && v !== null ?
    <details key={k} open><summary className="font-medium cursor-pointer py-2">{label(k)}</summary><ResultValue value={v}/></details> :
    <div key={k} className="flex justify-between gap-4 border-b py-2"><span className="text-muted-foreground">{label(k)}</span><span className="break-all text-right">{clean(v)}</span></div>
  )}</div>;
}

export default function ManualSimulationForm() {
  const [values, setValues] = useState(() => Object.fromEntries(props.rows.map(row => [row.name, row.value])));
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const disabled = sending || props.submitted;

  async function submit(event) {
    event.preventDefault();
    if (disabled) return;
    setError("");
    for (const row of props.rows) {
      if (row.kind === "boolean") continue;
      const value = Number(values[row.name]);
      if (String(values[row.name]).trim() === "" || !Number.isFinite(value) ||
          (row.kind === "integer" && !Number.isInteger(value)) ||
          (row.min != null && value < row.min) || (row.max != null && value > row.max) ||
          (row.exclusiveMin != null && value <= row.exclusiveMin)) {
        setError(`Kiểm tra giá trị: ${row.label}`);
        return;
      }
    }
    setSending(true);
    try {
      const result = await callAction({name: "run_manual", payload: {form_id: props.form_id, parameters: values}});
      if (!result.success) setError("Chưa xác nhận gửi yêu cầu. Kiểm tra trạng thái trong chat trước khi thử lại.");
    } catch {
      setError("Mất kết nối. Kiểm tra checkpoint trước khi gửi lại.");
    } finally {
      setSending(false);
    }
  }

  return (
    <div style={{width: "min(1200px, 90vw)", position: "relative", left: "50%", transform: "translateX(-50%)"}} className="grid grid-cols-1 md:grid-cols-2 gap-5 items-start">
    <form onSubmit={submit} className="w-full rounded-xl border bg-card text-card-foreground p-4 space-y-4">
      <div>
        <h2 className="text-lg font-semibold">Mô phỏng MMI 2×2</h2>
        <p className="text-sm text-muted-foreground">Điền trực tiếp vào bảng, sau đó bấm Chạy mô phỏng. Không cần nhập lệnh.</p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead><tr className="bg-muted text-left">
            <th className="border p-2">Thông số</th><th className="border p-2">Đơn vị</th><th className="border p-2">Giá trị</th>
          </tr></thead>
          <tbody>{props.rows.map(row => (
            <tr key={row.name}>
              <td className="border p-2"><label htmlFor={`mmi-${row.name}`}>{row.label.replace(/ \([^)]*\)$/, "")}</label></td>
              <td className="border p-2 whitespace-nowrap">{row.unit}</td>
              <td className="border p-2">
                {row.kind === "boolean" ? (
                  <input id={`mmi-${row.name}`} type="checkbox" checked={values[row.name]} disabled={disabled}
                    onChange={e => setValues({...values, [row.name]: e.target.checked})} />
                ) : (
                  <input id={`mmi-${row.name}`} className="w-full min-w-24 rounded border bg-background p-2 text-foreground disabled:opacity-60"
                    type="number" required step={row.kind === "integer" ? "1" : "any"}
                    min={row.min == null ? undefined : row.min} max={row.max == null ? undefined : row.max}
                    value={values[row.name]} disabled={disabled}
                    onChange={e => setValues({...values, [row.name]: e.target.value})} />
                )}
              </td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {(error || props.error) && <p role="alert" className="text-destructive whitespace-pre-wrap">{error || props.error}</p>}
      <p className="text-sm text-muted-foreground">Giá trị mẫu để thử mô hình 2D; chiết suất hiệu dụng cần được xác minh. Mỗi bảng gửi tối đa một job.</p>
      <button type="submit" disabled={disabled} className="rounded bg-primary text-primary-foreground px-4 py-2 font-medium disabled:opacity-50">
        {props.submitted ? "Đã gửi mô phỏng" : sending ? "Đang xử lý…" : "Chạy mô phỏng"}
      </button>
    </form>
    <section className="rounded-xl border bg-card text-card-foreground p-4 space-y-4 min-w-0">
      <h2 className="text-lg font-semibold">Kết quả mô phỏng</h2>
      <p className="text-sm text-muted-foreground">{({queued: "Đang xếp hàng", running: "Đang mô phỏng", waiting: "Đang chờ PC", succeeded: "Mô phỏng hoàn tất", completed: "Hoàn tất", failed: "Mô phỏng gặp lỗi", cancelled: "Đã hủy"})[props.status] || (props.submitted ? "Đang xử lý…" : "Điền bảng bên trái và bấm Chạy mô phỏng.")}</p>
      {props.error && <p role="alert" className="text-destructive whitespace-pre-wrap">{props.error}</p>}
      {(props.images || []).map(image => <figure key={image.name}><img src={image.src} alt={image.name} className="w-full rounded border"/><figcaption className="text-sm text-muted-foreground mt-1">{image.name}</figcaption></figure>)}
      {(props.documents || []).map(doc => <div key={doc.name} className="border-t pt-3"><h3 className="font-semibold mb-2">{doc.name}</h3><ResultValue value={doc.data}/></div>)}
    </section>
    </div>
  );
}
