import { Compass, Lock } from "lucide-react";
import { Button, EmptyState } from "@/components/ui";
import { Link } from "@/lib/nav";
import { useBid } from "@/lib/queries";

/** An address inside a business that no screen answers to. Shown inside the frame, with the two ways on. */
export function Lost() {
  const bid = useBid();
  return (
    <EmptyState
      icon={<Compass className="size-6" />}
      title="We couldn't find that page"
      body="The link may be old, or the page may have moved. Everything lists every area, and you can search it."
      action={
        <span className="flex flex-wrap justify-center gap-2">
          <Link to={`/b/${bid}/today` as string}>
            <Button>Go home</Button>
          </Link>
          <Link to={`/b/${bid}/everything` as string}>
            <Button variant="primary">Open Everything</Button>
          </Link>
        </span>
      }
    />
  );
}

/** A part of the business this person was not let into. The server refuses it too; this says it once, plainly. */
export function NotYours() {
  const bid = useBid();
  return (
    <EmptyState
      icon={<Lock className="size-6" />}
      title="This part isn't open to you"
      body="You look after some parts of this business. If you need this one too, ask the owner."
      action={
        <Link to={`/b/${bid}/today` as string}>
          <Button variant="primary">Go home</Button>
        </Link>
      }
    />
  );
}
