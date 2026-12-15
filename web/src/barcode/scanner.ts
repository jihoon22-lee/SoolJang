/**
 * 바코드 스캐너 추상화.
 *
 * 네이티브 `BarcodeDetector` 를 우선 쓰고, 지원하지 않는 브라우저(Firefox·데스크톱
 * Safari 등)는 `@zxing/browser` 로 폴백한다(`docs/plan.md` Task 16 산출물).
 *
 * 카메라·`BarcodeDetector` 는 실제 하드웨어가 있어야 동작해 이 저장소의 자동화 테스트
 * 환경(jsdom)에서는 검증할 수 없다 — 그래서 이 파일은 최대한 얇게 유지하고, UI 쪽은
 * `startScanning` 을 주입받는 구조로 만들어 감지 **이후** 로직(조회·저장)만 자동
 * 테스트로 검증한다.
 */

export interface ScannerController {
  stop(): void;
}

export type BarcodeDetectedHandler = (rawValue: string) => void;

//: EAN-13·EAN-8·UPC-A·UPC-E — `application/barcodes.py` 가 다루는 형식과 맞춘다.
const SUPPORTED_FORMATS = ["ean_13", "ean_8", "upc_a", "upc_e"];

export function isNativeBarcodeDetectorSupported(): boolean {
  return typeof window !== "undefined" && typeof window.BarcodeDetector !== "undefined";
}

/** 비디오 엘리먼트에 후면 카메라를 붙이고 지속적으로 바코드를 감지한다. */
export async function startScanning(
  video: HTMLVideoElement,
  onDetect: BarcodeDetectedHandler,
): Promise<ScannerController> {
  if (isNativeBarcodeDetectorSupported()) {
    return startNativeScanning(video, onDetect);
  }
  return startZXingScanning(video, onDetect);
}

const DETECT_INTERVAL_MS = 180;

async function startNativeScanning(
  video: HTMLVideoElement,
  onDetect: BarcodeDetectedHandler,
): Promise<ScannerController> {
  const stream = await navigator.mediaDevices.getUserMedia({
    video: { facingMode: "environment" },
  });
  let stopped = false;
  let timerId: number | null = null;
  function release(): void {
    stopped = true;
    if (timerId !== null) {
      window.clearTimeout(timerId);
      timerId = null;
    }
    for (const track of stream.getTracks()) track.stop();
    video.srcObject = null;
  }

  let detector: InstanceType<NonNullable<typeof window.BarcodeDetector>>;
  try {
    video.srcObject = stream;
    await video.play();
    const BarcodeDetectorCtor = window.BarcodeDetector;
    if (!BarcodeDetectorCtor) {
      throw new Error("이 브라우저는 BarcodeDetector 를 지원하지 않습니다");
    }
    detector = new BarcodeDetectorCtor({ formats: SUPPORTED_FORMATS });
  } catch (error) {
    release();
    throw error;
  }

  const tick = async () => {
    if (stopped) return;
    try {
      const codes = await detector.detect(video);
      if (stopped) return;
      const first = codes[0];
      if (first?.rawValue) {
        release();
        onDetect(first.rawValue);
        return;
      }
    } catch {
      // 프레임 하나를 못 읽은 것은 무시하고 다음 주기에 재시도한다.
    }
    if (!stopped) {
      timerId = window.setTimeout(() => void tick(), DETECT_INTERVAL_MS);
    }
  };
  void tick();

  return { stop: release };
}

async function startZXingScanning(
  video: HTMLVideoElement,
  onDetect: BarcodeDetectedHandler,
): Promise<ScannerController> {
  const { BrowserMultiFormatReader } = await import("@zxing/browser");
  const reader = new BrowserMultiFormatReader();
  let stopped = false;
  const controls = await reader.decodeFromConstraints(
    { video: { facingMode: "environment" } },
    video,
    (result, _error, activeControls) => {
      if (stopped) {
        activeControls.stop();
        return;
      }
      if (result) {
        stopped = true;
        activeControls.stop();
        onDetect(result.getText());
      }
    },
  );
  return {
    stop: () => {
      if (stopped) return;
      stopped = true;
      controls.stop();
    },
  };
}
