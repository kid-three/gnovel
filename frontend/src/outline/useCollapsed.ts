import { useCallback, useState } from 'react';

/** Which outline items are collapsed, remembered per project in localStorage.
 * Keys look like "c12" (chapter), "s34" (scene) or "unsorted". */
export function useCollapsed(projectId: number) {
  const storageKey = `outline-collapsed-${projectId}`;
  const [collapsed, setCollapsed] = useState<Set<string>>(() => {
    try {
      return new Set(JSON.parse(localStorage.getItem(storageKey) ?? '[]') as string[]);
    } catch {
      return new Set();
    }
  });

  const save = useCallback(
    (next: Set<string>) => {
      setCollapsed(next);
      localStorage.setItem(storageKey, JSON.stringify([...next]));
    },
    [storageKey],
  );

  const toggle = useCallback(
    (key: string) => {
      const next = new Set(collapsed);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      save(next);
    },
    [collapsed, save],
  );

  return {
    isCollapsed: (key: string) => collapsed.has(key),
    toggle,
    /** Replace the whole set (for "Titles only" and "Expand all"). */
    setAll: (keys: string[]) => save(new Set(keys)),
  };
}
