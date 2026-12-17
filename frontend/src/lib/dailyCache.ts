const CACHE_PREFIX = 'stockscreener_cache_v1:';

interface DailyCacheEntry<T> {
    /** Calendar day (YYYY-MM-DD) when this entry was validated/saved. */
    savedDay: string;
    /** Optional dataset version date (e.g. latest on_snapshots.date or screener created_at). */
    dataDate: string | null;
    data: T;
}

export function getLocalDayKey(): string {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, '0');
    const d = String(now.getDate()).padStart(2, '0');
    return `${y}-${m}-${d}`;
}

export function readDailyCacheEntry<T>(key: string): DailyCacheEntry<T> | null {
    try {
        const raw = window.localStorage.getItem(`${CACHE_PREFIX}${key}`);
        if (!raw) return null;
        const parsed = JSON.parse(raw) as DailyCacheEntry<T>;
        if (!parsed || typeof parsed !== 'object' || !('data' in parsed)) return null;
        return parsed;
    } catch {
        return null;
    }
}

/** Read cached payload only if it was saved/validated today (local YYYY-MM-DD). */
export function readTodayCache<T>(key: string): T | null {
    const entry = readDailyCacheEntry<T>(key);
    if (!entry) return null;
    return entry.savedDay === getLocalDayKey() ? entry.data : null;
}

export function writeDailyCache<T>(key: string, data: T, dataDate: string | null = null): void {
    try {
        const entry: DailyCacheEntry<T> = {
            savedDay: getLocalDayKey(),
            dataDate,
            data,
        };
        window.localStorage.setItem(`${CACHE_PREFIX}${key}`, JSON.stringify(entry));
    } catch {
        // Ignore storage quota or private-mode errors gracefully
    }
}

export function clearAllDailyCaches(): void {
    try {
        const keysToRemove: string[] = [];
        for (let i = 0; i < window.localStorage.length; i++) {
            const k = window.localStorage.key(i);
            if (k && k.startsWith(CACHE_PREFIX)) {
                keysToRemove.push(k);
            }
        }
        for (const k of keysToRemove) {
            window.localStorage.removeItem(k);
        }
    } catch {
        // Ignore storage access errors
    }
}
