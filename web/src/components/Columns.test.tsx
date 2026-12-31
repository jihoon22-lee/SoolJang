import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { Columns } from "./Columns";

it("가장 큰 값에 맞춰 막대 높이를 정하고, 0은 그리지 않는다", () => {
  const items = [4, 1, 0].map((value, i) => ({ key: `${i}`, value, tip: `${value}병` }));
  const { container } = render(<Columns items={items} className="h-10" />);
  const heights = [...container.querySelectorAll("[style]")].map((bar) =>
    bar.getAttribute("style"),
  );
  expect(heights).toEqual(["height: max(2px, 100%);", "height: max(2px, 25%);"]);
  // 올려 두면 보이는 글은 막대가 없는 칸에도 있다.
  for (const tip of ["4병", "1병", "0병"]) expect(container).toHaveTextContent(tip);
});

it("이름을 줄 때만 그 막대 아래에 적는다", () => {
  const items = ["1월", undefined, "3월"].map((tick, i) => ({
    key: `${i}`,
    value: 1,
    tip: "",
    tick,
  }));
  const { container, rerender } = render(<Columns items={items} />);
  const row = () => container.firstElementChild?.children[1];
  expect([...(row()?.children ?? [])].map((slot) => slot.textContent)).toEqual(["1월", "", "3월"]);
  rerender(<Columns items={items.map(({ tick: _, ...item }) => item)} />);
  expect(row()).toBeUndefined();
});

it("모두 0이면 막대 없이 축만 남긴다", () => {
  const { container } = render(<Columns items={[{ key: "a", value: 0, tip: "0종" }]} />);
  expect(container.querySelector("[style]")).toBeNull();
});
