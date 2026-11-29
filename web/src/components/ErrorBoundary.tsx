import { Component, type ErrorInfo, type ReactNode } from "react";
import { Button } from "./ui/primitives";

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  override state: State = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || "화면을 표시하지 못했습니다" };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("UI ErrorBoundary:", error, info.componentStack);
  }

  override render(): ReactNode {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen items-center justify-center bg-[var(--bg)] p-6">
          <div className="surface-card max-w-md rounded-2xl p-6 text-center">
            <h1 className="font-display text-lg font-bold">잠시 문제가 생겼습니다</h1>
            <p className="mt-2 text-sm text-[var(--ink-muted)]">{this.state.message}</p>
            <div className="mt-4 flex justify-center gap-2">
              <Button variant="primary" onClick={() => window.location.reload()}>
                새로고침
              </Button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
