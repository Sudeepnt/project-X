import { Button } from "@/components/ui";

/** "Show more" under a list of cards, read with useList. */
export function MoreButton({ list }: { list: { hasMore: boolean; more: () => unknown; loadingMore: boolean } }) {
  if (!list.hasMore) return null;
  return (
    <div className="py-3 text-center">
      <Button variant="ghost" size="sm" loading={list.loadingMore} onClick={() => list.more()}>
        Show more
      </Button>
    </div>
  );
}
