import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { ConfirmDialog, Drawer, Modal } from "./ModalDrawer";
import {
  Badge,
  BottleVisual,
  Button,
  Card,
  EmptyState,
  FieldLabel,
  Input,
  QueryErrorState,
  Rating10Picker,
  SelectField,
  Skeleton,
  Textarea,
} from "./primitives";
import { ToastProvider, useToast } from "./Toast";

function ToastHarness() {
  const toast = useToast();
  return (
    <div>
      <button type="button" onClick={() => toast.success("저장 완료")}>
        성공
      </button>
      <button type="button" onClick={() => toast.error("오류 발생")}>
        오류
      </button>
      <button type="button" onClick={() => toast.push("안내 메시지")}>
        안내
      </button>
    </div>
  );
}

function PickerHarness() {
  const [score, setScore] = useState<number | null>(null);
  return <Rating10Picker value={score} onChange={setScore} />;
}

function Bomb(): never {
  throw new Error("boom-render");
}

describe("UI primitives, Toast, ModalDrawer, ErrorBoundary", () => {
  it("renders base primitives and handles Rating10Picker interactions", () => {
    render(
      <Card>
        <FieldLabel htmlFor="i1" hint="선택">
          라벨
        </FieldLabel>
        <Input id="i1" placeholder="입력" />
        <Textarea placeholder="메모" />
        <SelectField aria-label="선택">
          <option value="a">A</option>
        </SelectField>
        <Button variant="primary" loading>
          로딩중
        </Button>
        <Button variant="danger">삭제</Button>
        <Badge tone="accent">위스키</Badge>
        <Badge tone="success">보유</Badge>
        <Badge tone="warn">주의</Badge>
        <Badge tone="danger">위험</Badge>
        <Skeleton className="h-4" />
        <EmptyState title="비어 있음" description="설명" action={<Button>추가</Button>} />
        <PickerHarness />
      </Card>,
    );

    expect(screen.getByText("미평가")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "8" }));
    expect(screen.getByText("8 / 10")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "초기화" }));
    expect(screen.getByText("미평가")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "0" }));
    expect(screen.getByText("0 / 10")).toBeInTheDocument();
    // Clicking active score toggles back to null
    fireEvent.click(screen.getByRole("button", { name: "0" }));
    expect(screen.getByText("미평가")).toBeInTheDocument();
  });

  it("대표 이미지는 병 전체를 맞추고 내 사진은 칸을 채우며 둘 다 없으면 주종 그림을 보인다", () => {
    const { rerender } = render(
      <BottleVisual coverId="cover" categoryPath={["위스키"]} fillRatio={0.6} alt="스페이예시" />,
    );
    const img = () => screen.getByRole("img", { name: "스페이예시" });
    expect(img()).toHaveAttribute("src", "/api/v1/attachments/cover/content?size=thumb");
    expect(img()).toHaveClass("object-contain", "cover-tile");

    rerender(<BottleVisual coverId="cover" photoId="mine" alt="스페이예시" size="sm" />);
    expect(img()).toHaveAttribute("src", "/api/v1/attachments/mine/content?size=thumb");
    expect(img()).toHaveClass("object-cover");
    expect(img()).not.toHaveClass("cover-tile");

    rerender(<BottleVisual coverId={null} categoryPath={["와인"]} alt="와인병" size="lg" />);
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("shows and dismisses toasts", () => {
    render(
      <ToastProvider>
        <ToastHarness />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByText("성공"));
    fireEvent.click(screen.getByText("오류"));
    fireEvent.click(screen.getByText("안내"));
    expect(screen.getByText("저장 완료")).toBeInTheDocument();
    expect(screen.getByText("오류 발생")).toBeInTheDocument();
    expect(screen.getByText("안내 메시지")).toBeInTheDocument();

    const closeBtns = screen.getAllByLabelText("닫기");
    if (closeBtns[0]) fireEvent.click(closeBtns[0]);
    expect(screen.queryByText("저장 완료")).toBeNull();
  });

  it("renders Modal, Drawer, and ConfirmDialog and triggers callbacks", () => {
    const onConfirm = vi.fn();
    const { rerender } = render(
      <Modal open onOpenChange={vi.fn()} title="모달 제목" description="설명">
        <p>모달 본문</p>
      </Modal>,
    );
    expect(screen.getByText("모달 본문")).toBeInTheDocument();

    rerender(
      <Drawer open onOpenChange={vi.fn()} title="드로어 제목" description="드로어 설명">
        <p>드로어 본문</p>
      </Drawer>,
    );
    expect(screen.getByText("드로어 본문")).toBeInTheDocument();

    rerender(
      <ConfirmDialog
        open
        onOpenChange={vi.fn()}
        title="삭제 확인"
        description="정말 삭제할까요?"
        onConfirm={onConfirm}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "삭제" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("catches render errors in ErrorBoundary", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>,
    );
    expect(screen.getByText("잠시 문제가 생겼습니다")).toBeInTheDocument();
    expect(screen.getByText("boom-render")).toBeInTheDocument();
    spy.mockRestore();
  });

  it("renders QueryErrorState with custom error detail and retry button", () => {
    const onRetry = vi.fn();
    render(
      <QueryErrorState title="조회 실패" error={new Error("서버 연결 끊김")} onRetry={onRetry} />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("조회 실패");
    expect(screen.getByText("서버 연결 끊김")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});

describe("창 위에 뜬 알림", () => {
  it("알림을 닫아도 창은 남고, 창 밖을 누르면 창이 닫힌다", async () => {
    function Page() {
      const [open, setOpen] = useState(true);
      return (
        <Drawer open={open} onOpenChange={setOpen} title="기록">
          <ToastHarness />
        </Drawer>
      );
    }
    render(
      <ToastProvider>
        <Page />
      </ToastProvider>,
    );
    // 창이 열린 동안 body는 pointer-events: none이라 검사를 끄고 누른다.
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    await user.click(screen.getByRole("button", { name: "오류" }));
    const message = screen.getByText("오류 발생");
    await user.click(within(message.closest("output") as HTMLElement).getByLabelText("닫기"));
    expect(screen.queryByText("오류 발생")).toBeNull();
    // 바깥을 눌렀는지는 누른 다음 차례에 판정한다.
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.getByRole("dialog", { name: "기록" })).toBeInTheDocument();

    await user.click(document.body);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("창을 닫은 뒤의 키보드 초점", () => {
  function Page({ keepOpener = true }: { keepOpener?: boolean }) {
    const [open, setOpen] = useState(false);
    const [asking, setAsking] = useState(false);
    const [done, setDone] = useState(false);
    return (
      <main tabIndex={-1}>
        {!(done && !keepOpener) && (
          <button type="button" onClick={() => setOpen(true)}>
            열기
          </button>
        )}
        <Drawer open={open} onOpenChange={setOpen} title="기록">
          <button type="button" onClick={() => setAsking(true)}>
            지우기
          </button>
          <button
            type="button"
            onClick={() => {
              setDone(true);
              setOpen(false);
            }}
          >
            마치기
          </button>
        </Drawer>
        <ConfirmDialog
          open={asking}
          onOpenChange={setAsking}
          title="지울까요?"
          description="되돌릴 수 없습니다"
          onConfirm={() => setAsking(false)}
        />
      </main>
    );
  }
  function press(name: string) {
    const button = screen.getByRole("button", { name });
    button.focus();
    fireEvent.click(button);
  }

  it("연 버튼으로 돌아가고, 창 위에 뜬 확인 창은 창 안의 버튼으로 돌아간다", async () => {
    render(<Page />);
    press("열기");
    press("지우기");
    fireEvent.click(await screen.findByRole("button", { name: "취소" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "지우기" })).toHaveFocus());
    press("마치기");
    await waitFor(() => expect(screen.getByRole("button", { name: "열기" })).toHaveFocus());
  });

  it("연 버튼이 사라졌으면 본문으로 보낸다", async () => {
    render(<Page keepOpener={false} />);
    press("열기");
    press("마치기");
    await waitFor(() => expect(screen.getByRole("main")).toHaveFocus());
  });
});
