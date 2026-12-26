import { useEffect, useState } from "react";

/** Words typed into a search box, and the same words once the person pauses (that is what is searched for). */
export function useTyped(): [string, (v: string) => void, string] {
  const [typed, setTyped] = useState("");
  const [settled, setSettled] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setSettled(typed.trim()), 300);
    return () => clearTimeout(t);
  }, [typed]);
  return [typed, setTyped, settled];
}
