import { ErrorState, OfflineState } from "../ui";

export interface HomeScreenErrorStateProps {
  readonly mode?: "error" | "offline";
  readonly title?: string;
  readonly message: string;
  readonly onRetry?: () => void;
}

export function HomeScreenErrorState({
  mode = "error",
  title,
  message,
  onRetry,
}: HomeScreenErrorStateProps) {
  if (mode === "offline") {
    return (
      <OfflineState
        title={title ?? "Connection unavailable"}
        message={message}
        actionLabel={onRetry ? "Retry" : undefined}
        onAction={onRetry}
      />
    );
  }
  return (
    <ErrorState
      title={title ?? "Could not load section"}
      message={message}
      actionLabel={onRetry ? "Retry" : undefined}
      onAction={onRetry}
    />
  );
}
