import { useEffect, useRef, useState } from "react";

import { cn } from "@/shared/lib/cn";

/**
 * Avatar with initials fallback. Preloads via `Image()` so browser-cached photos still
 * resolve on remount (DOM `onLoad` can miss when the cache hits before handlers attach).
 */
export function Avatar({
  src,
  name,
  size = 40,
  className,
  onPhotoError,
}: {
  src?: string | null;
  name?: string | null;
  size?: number;
  className?: string;
  /** Called when the image fails (e.g. expired signed URL) so the parent can refetch `/me`. */
  onPhotoError?: () => void;
}) {
  const [status, setStatus] = useState<"loading" | "loaded" | "error">(src ? "loading" : "error");
  const onPhotoErrorRef = useRef(onPhotoError);
  onPhotoErrorRef.current = onPhotoError;

  const initial = name?.trim()?.[0]?.toUpperCase() ?? "?";

  useEffect(() => {
    if (!src) {
      setStatus("error");
      return;
    }

    let active = true;
    setStatus("loading");

    const probe = new Image();
    probe.referrerPolicy = "no-referrer";

    let settled = false;
    const finish = (ok: boolean) => {
      if (!active || settled) return;
      settled = true;
      setStatus(ok ? "loaded" : "error");
      if (!ok) onPhotoErrorRef.current?.();
    };

    const checkCached = () => {
      if (probe.complete) finish(probe.naturalWidth > 0);
    };

    probe.onload = () => finish(probe.naturalWidth > 0);
    probe.onerror = () => finish(false);
    probe.src = src;

    // Cache hit: complete may be set sync or on the next microtask (before onload runs).
    checkCached();
    queueMicrotask(checkCached);

    return () => {
      active = false;
      probe.onload = null;
      probe.onerror = null;
      probe.src = "";
    };
  }, [src]);

  return (
    <div
      className={cn("relative shrink-0 overflow-hidden rounded-full bg-surface-2", className)}
      style={{ width: size, height: size }}
    >
      {status !== "loaded" && (
        <div
          className="grid size-full place-items-center bg-gradient-to-br from-primary to-voice font-extrabold text-cream"
          style={{ fontSize: Math.round(size * 0.42) }}
          aria-hidden
        >
          {initial}
        </div>
      )}
      {status === "loading" && (
        <div className="absolute inset-0 animate-pulse bg-surface-2/70" aria-hidden />
      )}
      {status === "loaded" && src && (
        <img
          src={src}
          alt=""
          referrerPolicy="no-referrer"
          className="absolute inset-0 size-full object-cover"
        />
      )}
    </div>
  );
}
