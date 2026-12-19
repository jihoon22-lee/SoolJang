import { registerSW } from "virtual:pwa-register";
import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { App } from "@/App";
import { clearLegacyCache, createQueryClient } from "@/api/queryClient";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { ToastProvider } from "@/components/ui/Toast";
import { setPendingUpdate } from "@/lib/swUpdate";
import { ThemeProvider } from "@/lib/theme";
import "@/styles/index.css";

const updateSW = registerSW({
  immediate: true,
  onNeedRefresh() {
    setPendingUpdate((reload) => updateSW(reload));
  },
});

clearLegacyCache();
onlineManager.setOnline(navigator.onLine);
const queryClient = createQueryClient();

const container = document.getElementById("root");
if (!container) {
  throw new Error("#root 요소를 찾을 수 없습니다");
}

createRoot(container).render(
  <StrictMode>
    <ErrorBoundary>
      <ThemeProvider>
        <QueryClientProvider client={queryClient}>
          <ToastProvider>
            <BrowserRouter>
              <App />
            </BrowserRouter>
          </ToastProvider>
        </QueryClientProvider>
      </ThemeProvider>
    </ErrorBoundary>
  </StrictMode>,
);
