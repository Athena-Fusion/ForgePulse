import { useState } from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { emptyProfile } from "../lib/pilot";
import { ReferenceInput, type ReferenceDraft } from "./ReferenceRun";

function Input({ rehearsal }: { rehearsal: boolean }) {
  const [draft, setDraft] = useState<ReferenceDraft | null>(null);
  return (
    <ReferenceInput
      draft={draft}
      onChange={setDraft}
      profile={{
        ...emptyProfile(),
        line: "一线",
        station: "一区",
        recipe: "甲",
      }}
      rehearsal={rehearsal}
    />
  );
}

it("only offers synthetic readings for a rehearsal and makes comparison optional", () => {
  render(<Input rehearsal={false} />);
  expect(screen.queryByText("填入演练参考段")).not.toBeInTheDocument();
  fireEvent.click(screen.getByText("添加参考段"));
  expect(screen.getByLabelText("参考产线")).toHaveValue("一线");
  expect(screen.getByLabelText("参考审核人")).toHaveValue("");
  fireEvent.click(screen.getByText("移除本次参考段"));
  expect(screen.queryByLabelText("参考审核人")).not.toBeInTheDocument();
});

it("requires fresh review when the reference CSV or its source changes", () => {
  render(<Input rehearsal={true} />);
  fireEvent.click(screen.getByText("填入演练参考段"));
  const approval =
    screen.getByLabelText("已核对参考来源、工况、归属及采样单位");
  expect(approval).not.toBeChecked();
  fireEvent.click(approval);
  fireEvent.change(screen.getByLabelText("历史参考 CSV 内容"), {
    target: { value: "时间,温度" },
  });
  expect(approval).not.toBeChecked();
  fireEvent.click(approval);
  fireEvent.change(screen.getByLabelText("参考审核人"), {
    target: { value: "复核人" },
  });
  expect(approval).not.toBeChecked();
});

it("ignores a pending file read after its reference was removed and recreated", async () => {
  render(<Input rehearsal={true} />);
  fireEvent.click(screen.getByText("填入演练参考段"));
  let resolve: (value: ArrayBuffer) => void = () => {};
  const file = {
    name: "较早.csv",
    size: 20,
    arrayBuffer: () =>
      new Promise<ArrayBuffer>((done) => {
        resolve = done;
      }),
  };
  fireEvent.change(screen.getByLabelText("历史参考 CSV 文件"), {
    target: { files: [file] },
  });
  expect(screen.getByLabelText("历史参考 CSV 内容")).toHaveValue("");
  fireEvent.click(screen.getByText("移除本次参考段"));
  fireEvent.click(screen.getByText("添加参考段"));
  await act(async () => resolve(new Uint8Array([65]).buffer));
  expect(screen.getByLabelText("历史参考 CSV 内容")).toHaveValue("");
});
