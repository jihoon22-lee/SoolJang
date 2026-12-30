import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import { defineConfig } from "vitest/config";

const reportDir = process.env.SOOLJANG_TEST_REPORT_DIR;

export default defineConfig({
  plugins: [
    tailwindcss(),
    react(),
    VitePWA({
      filename: "sw.js",
      registerType: "prompt",
      injectRegister: false,
      workbox: {
        navigateFallback: "/index.html",
        navigateFallbackDenylist: [/^\/api\//],
        globPatterns: ["**/*.{js,css,html,svg,png,ico}"],
        // 네이티브 바코드 API가 없는 기기에서 스캔을 처음 쓸 때에만 대체 엔진을 받는다.
        globIgnores: ["**/vendor-barcode-*.js"],
        runtimeCaching: [
          {
            urlPattern: ({ sameOrigin, url }) =>
              sameOrigin && /^\/assets\/vendor-barcode-[\w-]+\.js$/.test(url.pathname),
            handler: "CacheFirst",
            options: { cacheName: "sooljang-barcode", expiration: { maxEntries: 2 } },
          },
        ],
      },
      manifest: {
        name: "술장 (SoolJang)",
        short_name: "술장",
        description: "개인 주류 컬렉션 기록·관리·분석·AI 소믈리에 플랫폼",
        lang: "ko",
        start_url: "/",
        display: "standalone",
        background_color: "#0F1311",
        theme_color: "#0F1311",
        icons: [
          { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
          {
            src: "/icons/icon-maskable-512.png",
            sizes: "512x512",
            type: "image/png",
            purpose: "maskable",
          },
        ],
      },
    }),
  ],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes("node_modules")) return undefined;
          // ReactDOM 공용 모듈이 지연 로드하는 Dialog 청크로 묶이지 않게 분리한다.
          if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id)) return "vendor-react";
          if (id.includes("recharts") || id.includes("d3-") || id.includes("victory-vendor")) {
            return "vendor-charts";
          }
          if (id.includes("@zxing")) {
            return "vendor-barcode";
          }
          if (id.includes("@radix-ui")) {
            return "vendor-radix";
          }
          if (id.includes("lucide-react")) {
            return "vendor-icons";
          }
          if (id.includes("@tanstack")) {
            return "vendor-query";
          }
          return undefined;
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.SOOLJANG_API_URL ?? "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
    watch: {
      usePolling: process.env.SOOLJANG_WATCH_POLLING === "1",
      interval: 300,
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./vitest.setup.ts"],
    maxWorkers: "33%",
    // 여러 화면을 한 번에 도는 통합 테스트는 부하가 있으면 기본 5초를 넘긴다.
    testTimeout: 15_000,
    ...(reportDir && {
      reporters: ["default", "json"] as const,
      outputFile: { json: `${reportDir}/vitest.json` },
    }),
    coverage: {
      provider: "v8",
      reporter: ["text", "lcov", "json-summary"],
      ...(reportDir && { reportsDirectory: `${reportDir}/coverage` }),
      include: ["src/**/*.{ts,tsx}"],
      exclude: [
        "src/**/*.test.{ts,tsx}",
        "src/main.tsx",
        "src/vite-env.d.ts",
        "src/api/schema.d.ts",
      ],
      thresholds: {
        lines: 80,
        branches: 85,
        functions: 80,
        statements: 80,
      },
    },
  },
});
