import { isRouteErrorResponse, useRouteError } from "react-router-dom";

import { Button3D } from "@/shared/ui/Button3D";

/** Fallback when a route throws — avoids the default React Router dev overlay in prod. */
export function RouteError() {
  const err = useRouteError();
  const message = isRouteErrorResponse(err)
    ? err.statusText || String(err.status)
    : err instanceof Error
      ? err.message
      : "Something went wrong";

  return (
    <div className="flex min-h-[50vh] flex-col items-center justify-center gap-4 px-6 text-center">
      <p className="font-display text-lg font-extrabold text-text">Unexpected error</p>
      <p className="max-w-sm text-sm text-text-muted">{message}</p>
      <Button3D variant="primary" onClick={() => window.location.assign("/")}>
        Reload app
      </Button3D>
    </div>
  );
}
