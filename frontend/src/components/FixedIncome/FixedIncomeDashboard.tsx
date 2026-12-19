import React, { ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Session } from '@supabase/supabase-js';
import {
    readDailyCacheEntry,
    readTodayCache,
    writeDailyCache,
} from '../../lib/dailyCache';
import { supabase } from '../../lib/supabase';
import { OnRadarTable } from './OnRadarTable';
import { OnPositionTracker } from './OnPositionTracker';
import { OnCashflowCalendar } from './OnCashflowCalendar';
import { CloseOnPositionModal } from './CloseOnPositionModal';
import type {
    FixedIncomeHeaderStats,
    OnCatalogItem,
    OnPosition,
    OnRadarFilterSummary,
    OnRadarRow,
    OnSnapshot,
} from './types';

interface FiMarketCachePayload {
    catalog: OnCatalogItem[];
    snapshots: OnSnapshot[];
    latestDate: string | null;
}

const FI_MARKET_CACHE_KEY = 'fi_market_v2';

// Caché en memoria por sesión para on_positions (se invalida solo en mutaciones, logout o Actualizar manual)
const positionsSessionCache = new Map<string, OnPosition[]>();

interface PanelCardProps {
    title: string;
    subtitle?: string;
    icon: string;
    children: ReactNode;
    className?: string;
}

const PanelCard = ({ title, subtitle, icon, children, className = '' }: PanelCardProps) => (
    <div
        className={`flex flex-col bg-panel border border-slate-800 rounded-lg p-2.5 md:min-h-0 md:overflow-hidden ${className}`}
    >
        <div className="flex border-b border-slate-700/50 pb-2 items-center gap-2 shrink-0">
            <span>{icon}</span>
            <div className="min-w-0">
                <h2 className="font-semibold text-sm leading-tight">{title}</h2>
                {subtitle && <p className="text-[11px] text-slate-400 truncate">{subtitle}</p>}
            </div>
        </div>
        <div className="flex-1 min-h-0 flex flex-col md:overflow-hidden">{children}</div>
    </div>
);

interface FixedIncomeDashboardProps {
    session: Session | null;
    onHeaderStatsChange?: (stats: FixedIncomeHeaderStats) => void;
}

export default function FixedIncomeDashboard({
    session,
    onHeaderStatsChange,
}: FixedIncomeDashboardProps) {
    const [catalog, setCatalog] = useState<OnCatalogItem[]>([]);
    const [snapshots, setSnapshots] = useState<OnSnapshot[]>([]);
    const [latestDate, setLatestDate] = useState<string | null>(null);
    const [positions, setPositions] = useState<OnPosition[]>([]);
    const [isLoading, setIsLoading] = useState<boolean>(true);
    const [errorMsg, setErrorMsg] = useState<string | null>(null);

    const [quickAddBond, setQuickAddBond] = useState<OnRadarRow | null>(null);
    const [closingPosition, setClosingPosition] = useState<OnPosition | null>(null);
    const [filterSummary, setFilterSummary] = useState<OnRadarFilterSummary | null>(null);

    const handleFilterSummaryChange = useCallback((next: OnRadarFilterSummary) => {
        setFilterSummary((prev) => {
            if (
                prev &&
                prev.avgTir === next.avgTir &&
                prev.filteredCount === next.filteredCount &&
                prev.totalCount === next.totalCount &&
                prev.isFiltered === next.isFiltered
            ) {
                return prev;
            }
            return next;
        });
    }, []);

    const isMountedRef = useRef(true);
    // Primitivo estable: evita re-fetches cuando Supabase emite TOKEN_REFRESHED / foco de ventana
    const userId = session?.user?.id ?? null;
    const isAuthenticated = Boolean(userId);

    useEffect(() => {
        isMountedRef.current = true;
        return () => {
            isMountedRef.current = false;
        };
    }, []);

    // 1. Carga de datos de mercado (on_catalog + último snapshot) con caché diario + validación liviana
    const fetchMarketData = useCallback(async (forceRefresh = false) => {
        if (!forceRefresh) {
            const todayCached = readTodayCache<FiMarketCachePayload>(FI_MARKET_CACHE_KEY);
            if (todayCached && todayCached.catalog.length > 0) {
                setCatalog(todayCached.catalog);
                setSnapshots(todayCached.snapshots);
                setLatestDate(todayCached.latestDate);
                setErrorMsg(null);
                setIsLoading(false);
                return;
            }
        }

        setIsLoading(true);
        setErrorMsg(null);

        try {
            // Validación liviana (1 fila): si la última fecha en BD coincide con la caché previa, evitar bajar tablas completas
            const latestDateRes = await supabase
                .from('on_snapshots')
                .select('date')
                .order('date', { ascending: false })
                .limit(1)
                .maybeSingle();

            if (latestDateRes.error) {
                throw new Error(`on_snapshots: ${latestDateRes.error.message}`);
            }

            const snapDate = (latestDateRes.data as { date?: string } | null)?.date ?? null;

            if (!forceRefresh && snapDate) {
                const prevEntry = readDailyCacheEntry<FiMarketCachePayload>(FI_MARKET_CACHE_KEY);
                if (
                    prevEntry &&
                    prevEntry.dataDate === snapDate &&
                    prevEntry.data.catalog.length > 0
                ) {
                    writeDailyCache(FI_MARKET_CACHE_KEY, prevEntry.data, snapDate);
                    if (!isMountedRef.current) return;
                    setCatalog(prevEntry.data.catalog);
                    setSnapshots(prevEntry.data.snapshots);
                    setLatestDate(prevEntry.data.latestDate);
                    setIsLoading(false);
                    return;
                }
            }

            const [catalogRes, snapsRes] = await Promise.all([
                supabase
                    .from('on_catalog')
                    .select('*')
                    .eq('is_active', true)
                    .order('ticker_d', { ascending: true }),
                snapDate
                    ? supabase.from('on_snapshots').select('*').eq('date', snapDate)
                    : Promise.resolve({ data: [], error: null }),
            ]);

            if (catalogRes.error) {
                throw new Error(`on_catalog: ${catalogRes.error.message}`);
            }
            if (snapsRes.error) {
                throw new Error(`on_snapshots(${snapDate}): ${snapsRes.error.message}`);
            }

            if (!isMountedRef.current) return;

            const nextCatalog = (catalogRes.data || []) as OnCatalogItem[];
            const nextSnapshots = (snapsRes.data || []) as OnSnapshot[];

            setCatalog(nextCatalog);
            setLatestDate(snapDate);
            setSnapshots(nextSnapshots);

            if (nextCatalog.length > 0) {
                writeDailyCache<FiMarketCachePayload>(
                    FI_MARKET_CACHE_KEY,
                    { catalog: nextCatalog, snapshots: nextSnapshots, latestDate: snapDate },
                    snapDate
                );
            }
        } catch (err: any) {
            console.error('[FixedIncomeDashboard] Error cargando datos de Supabase:', err);
            if (isMountedRef.current) {
                setErrorMsg(err?.message || 'Error al conectar con Supabase');
            }
        } finally {
            if (isMountedRef.current) {
                setIsLoading(false);
            }
        }
    }, []);

    // 2. Carga de posiciones personales: solo por userId (1 vez por sesión) o tras mutaciones/Actualizar
    const fetchPositions = useCallback(
        async (forceRefresh = false) => {
            if (!userId) {
                setPositions([]);
                setQuickAddBond(null);
                setClosingPosition(null);
                return;
            }

            if (!forceRefresh) {
                const cached = positionsSessionCache.get(userId);
                if (cached) {
                    setPositions(cached);
                    return;
                }
            }

            try {
                const { data, error } = await supabase
                    .from('on_positions')
                    .select('*')
                    .order('purchase_date', { ascending: false });

                if (error) {
                    throw new Error(`on_positions: ${error.message}`);
                }

                if (!isMountedRef.current) return;
                const typed = (data || []) as OnPosition[];
                positionsSessionCache.set(userId, typed);
                setPositions(typed);
            } catch (err: any) {
                console.error('[FixedIncomeDashboard] Error cargando posiciones:', err);
                if (isMountedRef.current) {
                    setErrorMsg(err?.message || 'Error al cargar posiciones de ONs');
                }
            }
        },
        [userId]
    );

    useEffect(() => {
        fetchMarketData();
    }, [fetchMarketData]);

    useEffect(() => {
        fetchPositions();
    }, [fetchPositions]);

    const handlePositionsMutated = useCallback(() => {
        if (userId) positionsSessionCache.delete(userId);
        fetchPositions(true);
    }, [userId, fetchPositions]);

    const catalogByTicker = useMemo(() => {
        const map: Record<string, OnCatalogItem> = {};
        for (const item of catalog) {
            map[item.ticker_d] = item;
        }
        return map;
    }, [catalog]);

    const radarRows: OnRadarRow[] = useMemo(() => {
        const snapByTicker: Record<string, OnSnapshot> = {};
        for (const s of snapshots) {
            snapByTicker[s.ticker_d] = s;
        }
        return catalog.map((cat) => {
            const snap = snapByTicker[cat.ticker_d];
            const cashflows = Array.isArray(cat.cashflows) ? cat.cashflows : [];
            const amortPayments = cashflows.filter((cf) => Number(cf.amortization) > 0);
            const amortization_type: 'BULLET' | 'AMORTIZING' =
                amortPayments.length <= 1 ? 'BULLET' : 'AMORTIZING';
            return {
                ticker_d: cat.ticker_d,
                ticker_o: cat.ticker_o,
                issuer: cat.issuer,
                sector: cat.sector,
                law: cat.law,
                issue_date: cat.issue_date ?? null,
                maturity_date: cat.maturity_date,
                coupon_rate: Number(cat.coupon_rate),
                coupon_frequency: cat.coupon_frequency || 'SEMIANNUAL',
                amortization_type,
                cashflows,
                snapshot_date: snap?.date ?? null,
                price_usd: snap?.price_usd != null ? Number(snap.price_usd) : null,
                price_ars: snap?.price_ars != null ? Number(snap.price_ars) : null,
                implied_mep: snap?.implied_mep != null ? Number(snap.implied_mep) : null,
                mep_ref: snap?.mep_ref != null ? Number(snap.mep_ref) : null,
                tir: snap?.tir != null ? Number(snap.tir) : null,
                parity: snap?.parity != null ? Number(snap.parity) : null,
                accrued_interest: snap?.accrued_interest != null ? Number(snap.accrued_interest) : null,
                residual_value: snap?.residual_value != null ? Number(snap.residual_value) : null,
                technical_value: snap?.technical_value != null ? Number(snap.technical_value) : null,
                modified_duration: snap?.modified_duration != null ? Number(snap.modified_duration) : null,
                volume: snap?.volume != null ? Number(snap.volume) : null,
                q_op: snap?.q_op != null ? Number(snap.q_op) : null,
                pct_change: snap?.pct_change != null ? Number(snap.pct_change) : null,
                next_payment_date: snap?.next_payment_date ?? null,
            };
        });
    }, [catalog, snapshots]);

    const radarByTicker = useMemo(() => {
        const map: Record<string, OnRadarRow> = {};
        for (const row of radarRows) {
            map[row.ticker_d] = row;
        }
        return map;
    }, [radarRows]);

    const openPositions = useMemo(
        () => positions.filter((p) => p.status === 'OPEN'),
        [positions]
    );

    // Reportar KPIs al Header contextual
    useEffect(() => {
        if (!onHeaderStatsChange) return;

        const firstMep = radarRows.find((r) => r.mep_ref != null)?.mep_ref ?? null;
        const fallbackValidTirs = radarRows
            .map((r) => r.tir)
            .filter((t): t is number => t != null && Number.isFinite(t) && t > 0 && t <= 40);
        const fallbackAvgTir =
            fallbackValidTirs.length > 0
                ? fallbackValidTirs.reduce((sum, v) => sum + v, 0) / fallbackValidTirs.length
                : null;

        const avgTir = filterSummary ? filterSummary.avgTir : fallbackAvgTir;

        let portfolioUsd: number | null = null;
        if (isAuthenticated) {
            portfolioUsd = openPositions.reduce((sum, pos) => {
                const mkt = radarByTicker[pos.ticker_d]?.price_usd;
                const px = mkt != null ? mkt : Number(pos.avg_price_usd);
                return sum + (Number(pos.nominals) / 100) * px;
            }, 0);
        }

        onHeaderStatsChange({
            mepRef: firstMep,
            avgTir,
            portfolioUsd,
            openPositionsCount: openPositions.length,
            latestDate,
            isAuthenticated,
            isLoading,
            isFiltered: filterSummary?.isFiltered ?? false,
            filteredCount: filterSummary?.filteredCount ?? radarRows.length,
            totalCount: filterSummary?.totalCount ?? radarRows.length,
        });
    }, [
        onHeaderStatsChange,
        radarRows,
        radarByTicker,
        filterSummary,
        openPositions,
        latestDate,
        isAuthenticated,
        isLoading,
    ]);

    const showEmptySetupNotice = !isLoading && !errorMsg && catalog.length === 0;

    return (
        <div className="flex flex-col gap-3 md:flex-1 md:min-h-0 md:overflow-hidden">
            {errorMsg && (
                <div className="bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs rounded-lg p-2.5 shrink-0">
                    Error de sincronización con Supabase (Renta Fija): {errorMsg}. Si todavía no aplicaste{' '}
                    <code className="font-mono">backend/fixed_income/schema.sql</code>, ejecutalo en el SQL Editor de Supabase.
                </div>
            )}

            {showEmptySetupNotice && (
                <div className="bg-sky-500/10 border border-sky-500/30 text-sky-300 text-xs rounded-lg p-2.5 shrink-0">
                    Las tablas de Renta Fija están vacías. Ejecutá{' '}
                    <code className="font-mono">python -m fixed_income.on_loader</code> en <code className="font-mono">backend/</code> para poblar el catálogo y el primer snapshot diario.
                </div>
            )}

            {/* Cockpit widescreen en 2 columnas: 7/12 Radar a la izquierda, 5/12 Tracker + Calendario a la derecha */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 md:flex-1 md:min-h-0 md:overflow-hidden">
                <div className="lg:col-span-7 flex flex-col md:h-full md:min-h-0 md:overflow-hidden">
                    <PanelCard
                        title="Radar de Mercado — ONs Argentinas"
                        subtitle={
                            latestDate
                                ? `Snapshot BYMA ${latestDate} · Precios sucios c/100 VN · Liquidación T+1`
                                : 'Catálogo curado de Obligaciones Negociables líquidas'
                        }
                        icon="📡"
                        className="flex-1 min-h-0"
                    >
                        <OnRadarTable
                            rows={radarRows}
                            isLoading={isLoading}
                            isAuthenticated={isAuthenticated}
                            onQuickAdd={isAuthenticated ? (row) => setQuickAddBond(row) : undefined}
                            onFilterSummaryChange={handleFilterSummaryChange}
                        />
                    </PanelCard>
                </div>

                <div className="lg:col-span-5 flex flex-col gap-3 md:h-full md:min-h-0 md:overflow-hidden">
                    <PanelCard
                        title="Tracker de Posiciones (ONs)"
                        subtitle="TIR Compra vs. TIR Mercado · Señales de rotación"
                        icon="💼"
                        className="md:flex-1 md:min-h-0"
                    >
                        <OnPositionTracker
                            isAuthenticated={isAuthenticated}
                            userEmail={session?.user?.email}
                            catalog={catalog}
                            radarByTicker={radarByTicker}
                            positions={positions}
                            quickAddBond={quickAddBond}
                            onClearQuickAdd={() => setQuickAddBond(null)}
                            onPositionsChanged={handlePositionsMutated}
                            onRequestClosePosition={(pos) => setClosingPosition(pos)}
                        />
                    </PanelCard>

                    <PanelCard
                        title="Calendario de Pagos (USD)"
                        subtitle="Cupones y amortizaciones proyectadas de posiciones abiertas"
                        icon="📅"
                        className="md:flex-1 md:min-h-0"
                    >
                        <OnCashflowCalendar
                            isAuthenticated={isAuthenticated}
                            openPositions={openPositions}
                            catalogByTicker={catalogByTicker}
                        />
                    </PanelCard>
                </div>
            </div>

            <CloseOnPositionModal
                position={closingPosition}
                currentPriceUsd={
                    closingPosition ? radarByTicker[closingPosition.ticker_d]?.price_usd : null
                }
                onClose={() => setClosingPosition(null)}
                onClosed={handlePositionsMutated}
            />
        </div>
    );
}
