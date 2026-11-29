import { useEffect, useRef, useState } from "react";

export function RawFile({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (value: string, name?: string) => void;
}) {
  const [error, setError] = useState("");
  const serial = useRef(0);
  useEffect(
    () => () => {
      serial.current++;
    },
    [],
  );
  return (
    <div className="pilot-source">
      <label>
        {label} CSV 文件
        <input
          type="file"
          accept=".csv,text/csv"
          onChange={async (e) => {
            const file = e.target.files?.[0];
            const version = ++serial.current;
            setError("");
            if (!file) return;
            onChange("", file.name);
            try {
              if (file.size > 8_000_000)
                throw new Error("单份 CSV 最大 8 MB，请按事故导出。");
              const bytes = await file.arrayBuffer();
              let body: string;
              try {
                body = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
              } catch {
                body = new TextDecoder("gb18030", { fatal: true }).decode(
                  bytes,
                );
              }
              if (version === serial.current) onChange(body, file.name);
            } catch (err) {
              if (version === serial.current)
                setError(err instanceof Error ? err.message : "读取文件失败");
            }
          }}
        />
      </label>
      <label>
        {label} CSV 内容
        <textarea
          rows={5}
          value={value}
          onChange={(e) => {
            serial.current++;
            setError("");
            onChange(e.target.value);
          }}
          placeholder="选择文件，或粘贴含表头的 CSV"
        />
      </label>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
