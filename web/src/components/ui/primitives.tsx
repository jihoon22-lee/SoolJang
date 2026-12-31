import {
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type TextareaHTMLAttributes,
  useId,
  useState,
} from "react";
import { attachmentUrl } from "@/api/client";
import { type CategoryAccentKey, categoryAccentOf } from "@/format";
import { cn } from "@/lib/cn";
import { useOffline } from "@/lib/connectivity";

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
}

export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  className,
  disabled,
  children,
  type = "button",
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={cn(
        "inline-flex max-md:min-h-11 max-md:min-w-11 items-center justify-center gap-2 rounded-xl font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" && "h-8 px-3 text-xs",
        size === "md" && "h-10 px-4 text-sm",
        size === "lg" && "h-11 px-5 text-sm",
        variant === "primary" &&
          "bg-[var(--accent)] text-[var(--accent-ink)] hover:bg-[var(--accent-hover)] shadow-sm",
        variant === "secondary" &&
          "border border-[var(--border-strong)] bg-[var(--surface-raised)] text-[var(--ink)] hover:border-[var(--accent)]/60",
        variant === "ghost" &&
          "text-[var(--ink-muted)] hover:bg-[var(--surface-raised)] hover:text-[var(--ink)]",
        variant === "danger" &&
          "border border-[var(--danger)]/40 bg-[var(--danger-soft)] text-[var(--danger)] hover:bg-[var(--danger)] hover:text-white",
        className,
      )}
      {...rest}
    >
      {loading && (
        <span
          className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent"
          aria-hidden="true"
        />
      )}
      {children}
    </button>
  );
}

export function FieldLabel({
  htmlFor,
  children,
  hint,
}: {
  htmlFor?: string | undefined;
  children: ReactNode;
  hint?: string | undefined;
}) {
  return (
    <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5 break-keep">
      <label htmlFor={htmlFor} className="text-xs font-medium text-[var(--ink-muted)]">
        {children}
      </label>
      {hint && <span className="text-[11px] text-[var(--ink-muted)]/80">{hint}</span>}
    </div>
  );
}

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "h-10 max-md:min-h-11 w-full rounded-xl border border-[var(--border-strong)] bg-[var(--surface)] px-3 text-sm text-[var(--ink)] placeholder:text-[var(--ink-muted)]/60 focus:border-[var(--accent)] focus:outline-none",
        className,
      )}
      {...props}
    />
  );
}

export function Textarea({ className, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      className={cn(
        "w-full rounded-xl border border-[var(--border-strong)] bg-[var(--surface)] px-3 py-2.5 text-sm text-[var(--ink)] placeholder:text-[var(--ink-muted)]/60 focus:border-[var(--accent)] focus:outline-none",
        className,
      )}
      {...props}
    />
  );
}

export function SelectField({
  className,
  children,
  ...props
}: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "h-10 max-md:min-h-11 w-full rounded-xl border border-[var(--border-strong)] bg-[var(--surface)] px-3 text-sm text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none",
        className,
      )}
      {...props}
    >
      {children}
    </select>
  );
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cn("surface-card rounded-2xl p-4 sm:p-5", className)}>{children}</div>;
}

/** 눌러서 고르는 작은 값. 고른 상태는 색과 `aria-pressed`로 함께 알린다. */
export function Chip({
  pressed = false,
  className,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { pressed?: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      className={cn(
        "tabular-nums inline-flex min-h-11 min-w-11 items-center justify-center gap-1.5 rounded-full border px-3 text-sm transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)] disabled:opacity-50 md:min-h-9",
        pressed
          ? "border-[var(--accent)] bg-[var(--accent-soft)] font-semibold text-[var(--accent)]"
          : "border-[var(--border-strong)] text-[var(--ink)] hover:border-[var(--accent)]/60",
        className,
      )}
      {...rest}
    />
  );
}

export type BadgeTone = "default" | "accent" | "success" | "warn" | "danger";

export function Badge({
  tone = "default",
  className,
  children,
}: {
  tone?: BadgeTone;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium",
        tone === "default" && "bg-[var(--surface-raised)] text-[var(--ink-muted)]",
        tone === "accent" && "bg-[var(--accent-soft)] text-[var(--accent)]",
        tone === "success" && "bg-[var(--success-soft)] text-[var(--success)]",
        tone === "warn" && "bg-[var(--warn-soft)] text-[var(--warn)]",
        tone === "danger" && "bg-[var(--danger-soft)] text-[var(--danger)]",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-[var(--border-strong)] bg-[var(--surface)]/50 px-6 py-12 text-center">
      {icon && <div className="mb-3 text-[var(--ink-muted)]">{icon}</div>}
      <p className="font-display text-base font-bold text-[var(--ink)]">{title}</p>
      {description && (
        <p className="mt-1.5 max-w-sm text-sm break-keep text-[var(--ink-muted)]">{description}</p>
      )}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function QueryErrorState({
  title = "데이터를 불러오지 못했습니다",
  error,
  onRetry,
}: {
  title?: string;
  error?: unknown;
  onRetry?: () => void;
}) {
  const detail =
    error instanceof Error && error.message
      ? error.message
      : "네트워크 상태나 서버 연결을 확인한 뒤 다시 시도해 주세요.";
  return (
    <div
      role="alert"
      className="flex flex-col items-center justify-center rounded-2xl border border-[var(--danger)]/35 bg-[var(--danger-soft)]/50 px-6 py-10 text-center"
    >
      <p className="font-display text-base font-bold text-[var(--ink)]">{title}</p>
      <p className="mt-1.5 max-w-md text-sm text-[var(--ink-muted)]">{detail}</p>
      {onRetry && (
        <div className="mt-4">
          <Button variant="secondary" onClick={onRetry}>
            다시 시도
          </Button>
        </div>
      )}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-xl bg-[var(--surface-raised)]", className)} />;
}

/** 10점 정수 평점 피커 (0..10 + 미평가 해제) */
export function Rating10Picker({
  value,
  onChange,
  label = "평점 (10점 만점)",
}: {
  value: number | null;
  onChange: (next: number | null) => void;
  label?: string;
}) {
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between">
        <span className="text-xs font-medium text-[var(--ink-muted)]">{label}</span>
        <div className="flex items-center gap-2">
          <span className="tabular-nums text-xs font-semibold text-[var(--accent)]">
            {value === null ? "미평가" : `${value} / 10`}
          </span>
          {value !== null && (
            <button
              type="button"
              onClick={() => onChange(null)}
              className="-my-3.5 -mr-2 min-h-11 px-2 text-[11px] text-[var(--ink-muted)] underline hover:text-[var(--ink)]"
            >
              초기화
            </button>
          )}
        </div>
      </div>
      <fieldset
        className="grid grid-cols-6 gap-1.5 border-0 p-0 sm:grid-cols-11 sm:gap-1"
        aria-label={label}
      >
        {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((score) => {
          const active = value === score;
          const filled = value !== null && score > 0 && score <= value;
          return (
            <button
              key={score}
              type="button"
              aria-pressed={active}
              onClick={() => onChange(active ? null : score)}
              className={cn(
                "tabular-nums flex min-h-11 items-center justify-center rounded-lg border text-xs font-semibold transition-all sm:min-h-9",
                active
                  ? "border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-ink)] shadow-sm"
                  : filled
                    ? "border-[var(--accent)]/40 bg-[var(--accent-soft)] text-[var(--accent)]"
                    : "border-[var(--border)] bg-[var(--surface)] text-[var(--ink-muted)] hover:border-[var(--border-strong)] hover:text-[var(--ink)]",
              )}
            >
              {score}
            </button>
          );
        })}
      </fieldset>
    </div>
  );
}

const ACCENT_CSS_VAR: Record<CategoryAccentKey, string> = {
  whisky: "var(--cat-whisky)",
  wine: "var(--cat-wine)",
  sake: "var(--cat-sake)",
  beer: "var(--cat-beer)",
  traditional: "var(--cat-traditional)",
  spirits: "var(--cat-spirits)",
};

/**
 * 술의 대표 이미지 또는 내 사진, 둘 다 없으면 주종별 병 그림. 잔량 게이지를 겹칠 수 있다.
 *
 * 대표 이미지는 배경을 지운 병이라 밝은 받침 위에 병 전체가 보이게 맞춘다. 내 사진(`photoId`)은
 * 그날의 장면이므로 칸을 채워 자른다. 둘 다 주면 내 사진을 보인다.
 */
export function BottleVisual({
  coverId,
  photoId,
  categoryPath = [],
  fillRatio,
  alt,
  size = "md",
  className,
}: {
  coverId?: string | null | undefined;
  photoId?: string | null | undefined;
  categoryPath?: string[] | undefined;
  fillRatio?: number | null | undefined;
  alt: string;
  size?: "sm" | "md" | "lg";
  className?: string | undefined;
}) {
  const clipId = useId();
  const accentKey = categoryAccentOf(categoryPath);
  const accentColor = ACCENT_CSS_VAR[accentKey];
  const offline = useOffline();
  const [failed, setFailed] = useState<string | null>(null);
  const isCover = !photoId;
  const imgSrc = offline
    ? null
    : attachmentUrl(photoId ?? coverId, size === "lg" ? "medium" : "thumb");
  const hasGauge = fillRatio !== null && fillRatio !== undefined;
  const clampedFill = hasGauge ? Math.max(0.04, Math.min(1, fillRatio)) : 0.72;

  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]",
        size === "sm" && "h-14 w-14 shrink-0",
        size === "md" && "aspect-[4/3] w-full",
        size === "lg" && "aspect-[4/3] w-full sm:aspect-square",
        className,
      )}
    >
      {imgSrc && imgSrc !== failed ? (
        <img
          src={imgSrc}
          alt={alt}
          onError={() => setFailed(imgSrc)}
          loading="lazy"
          className={cn(
            "h-full w-full",
            isCover ? "cover-tile object-contain" : "object-cover",
            isCover && (size === "sm" ? "p-1" : "p-[4%]"),
            isCover && hasGauge && (size === "sm" ? "pb-3" : "pb-6"),
          )}
        />
      ) : (
        <div
          className="flex h-full w-full items-center justify-center"
          style={{
            background: `radial-gradient(circle at 50% 35%, color-mix(in srgb, ${accentColor} 22%, transparent), transparent 72%)`,
          }}
        >
          <svg
            viewBox="0 0 64 110"
            className={cn(
              "drop-shadow-sm",
              size === "sm" ? "h-10 w-6" : size === "lg" ? "h-32 w-20" : "h-24 w-14",
            )}
            aria-hidden="true"
          >
            <defs>
              <clipPath id={clipId}>
                <path d="M26 8h12v18c0 5 10 10 10 22v50a6 6 0 0 1-6 6H22a6 6 0 0 1-6-6V48c0-12 10-17 10-22V8z" />
              </clipPath>
            </defs>
            <path
              d="M26 8h12v18c0 5 10 10 10 22v50a6 6 0 0 1-6 6H22a6 6 0 0 1-6-6V48c0-12 10-17 10-22V8z"
              fill="none"
              stroke={accentColor}
              strokeOpacity="0.55"
              strokeWidth="2.5"
            />
            <rect
              x="14"
              y={104 - Math.round(62 * clampedFill)}
              width="36"
              height={Math.round(62 * clampedFill)}
              fill={accentColor}
              fillOpacity="0.48"
              clipPath={`url(#${clipId})`}
            />
            <rect x="25" y="4" width="14" height="5" rx="2" fill={accentColor} fillOpacity="0.8" />
          </svg>
        </div>
      )}
      {hasGauge && (
        <div className="absolute right-2 bottom-2 left-2 h-1.5 overflow-hidden rounded-full bg-black/45 backdrop-blur-sm">
          <div
            className="h-full rounded-full transition-all"
            style={{
              width: `${Math.round(Math.max(0, Math.min(1, fillRatio)) * 100)}%`,
              backgroundColor: accentColor,
            }}
          />
        </div>
      )}
    </div>
  );
}
