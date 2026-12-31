import { EmptyState } from "../ui";

export interface HomeScreenEmptyStateProps {
  readonly title: string;
  readonly message: string;
  readonly note?: string | null;
  readonly actionLabel?: string;
  readonly onAction?: () => void;
}

export function HomeScreenEmptyState({
  title,
  message,
  note,
  actionLabel,
  onAction,
}: HomeScreenEmptyStateProps) {
  return (
    <EmptyState
      title={title}
      message={note ? `${message} ${note}` : message}
      actionLabel={actionLabel}
      onAction={onAction}
    />
  );
}
