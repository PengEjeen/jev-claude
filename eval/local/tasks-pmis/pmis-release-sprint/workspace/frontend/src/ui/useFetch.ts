import { useCallback, useEffect, useState } from "react";
import { api } from "../api";

export interface FetchState<T> { data: T | null; loading: boolean; error: string; reload: () => void }

/** GET a JSON resource; reload() refetches. A null path does nothing. */
export function useFetch<T>(path: string | null): FetchState<T> {
  const [state, setState] = useState<{ data: T | null; loading: boolean; error: string }>({ data: null, loading: path !== null, error: "" });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (path === null) return;
    let live = true;
    setState((s) => ({ ...s, loading: true, error: "" }));
    api<T>(path).then(
      (data) => live && setState({ data, loading: false, error: "" }),
      (e: Error) => live && setState({ data: null, loading: false, error: e.message || "Request failed" }),
    );
    return () => { live = false; };
  }, [path, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { ...state, reload };
}
