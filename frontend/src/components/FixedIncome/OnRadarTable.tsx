import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
    ArrowDown,
    ArrowUp,
    ArrowUpDown,
    Info,
    Plus,
    RotateCcw,
    Search,
    SlidersHorizontal,
    X,
} from 'lucide-react';
import type { OnRadarFilterSummary, OnRadarRow } from './types';

type SortKey = 'tir' | 'parity' | 'modified_duration' | 'volume' | 'next_payment_date' | 'ticker_d';
type LawFilter = 'ALL' | 'NY' | 'ARG';
type AmortFilter = 'ALL' | 'BULLET' | 'AMORTIZING';

interface OnRadarTableProps {
    rows: OnRadarRow[];
    isLoading: boolean;
    isAuthenticated: boolean;
    onQuickAdd?: (row: OnRadarRow) => void;
    onFilterSummaryChange?: (summary: OnRadarFilterSummary) => void;
}

const parseOptionalNumber = (raw: string): number | null => {
    const trimmed = raw.trim().replace(',', '.');
    if (!trimmed) return null;
    const num = Number(trimmed);
    return Number.isFinite(num) ? num : null;
};

const MONTHS_ES = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'];

const fmtNum = (val: number | null | undefined, decimals = 2) =>
    val != null && Number.isFinite(val) ? val.toFixed(decimals) : '-';

const fmtCompactVol = (val: number | null | undefined) => {
    if (val == null || !Number.isFinite(val)) return '-';
    if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(2)}M`;
    if (val >= 1_000) return `${(val / 1_000).toFixed(1)}k`;
    return val.toFixed(0);
};

const fmtShortMaturity = (isoDate: string): string => {
    const match = /^(\d{4})-(\d{2})/.exec(isoDate || '');
    if (!match) return isoDate || '—';
    const yearShort = match[1].slice(2);
    const monthIdx = Number(match[2]) - 1;
    const monthLabel = MONTHS_ES[monthIdx] || match[2];
    return `${monthLabel}-${yearShort}`;
};

const fmtFrequency = (freq?: string): string => {
    const upper = (freq || '').toUpperCase();
    if (upper === 'QUARTERLY') return 'Trimestral';
    if (upper === 'ANNUAL') return 'Anual';
    if (upper === 'MONTHLY') return 'Mensual';
    return 'Semestral';
};

const getAmortizationScheme = (row: OnRadarRow): string => {
    const amortPayments = (row.cashflows || []).filter((cf) => Number(cf.amortization) > 0);
    if (amortPayments.length <= 1) return 'Bullet (al vencimiento)';
    return `Amortizable (${amortPayments.length} cuotas)`;
};

interface PopoverState {
    row: OnRadarRow;
    top: number;
    left: number;
}

export const OnRadarTable: React.FC<OnRadarTableProps> = ({
    rows,
    isLoading,
    isAuthenticated,
    onQuickAdd,
    onFilterSummaryChange,
}) => {
    const [lawFilter, setLawFilter] = useState<LawFilter>('ALL');
    const [searchQuery, setSearchQuery] = useState('');
    const [sectorFilter, setSectorFilter] = useState<string>('ALL');
    const [amortFilter, setAmortFilter] = useState<AmortFilter>('ALL');
    const [minTir, setMinTir] = useState<string>('');
    const [maxParity, setMaxParity] = useState<string>('');
    const [maxMaturityYear, setMaxMaturityYear] = useState<string>('ALL');
    const [maxDuration, setMaxDuration] = useState<string>('');
    const [minVolume, setMinVolume] = useState<string>('');
    const [minOps, setMinOps] = useState<string>('');
    const [showAdvancedFilters, setShowAdvancedFilters] = useState<boolean>(false);

    const [sortKey, setSortKey] = useState<SortKey>('tir');
    const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
    const [activePopover, setActivePopover] = useState<PopoverState | null>(null);

    const popoverRef = useRef<HTMLDivElement | null>(null);
    const todayIso = useMemo(() => new Date().toISOString().slice(0, 10), []);

    const availableSectors = useMemo(() => {
        const set = new Set<string>();
        for (const r of rows) {
            if (r.sector && r.sector.trim()) set.add(r.sector.trim());
        }
        return Array.from(set).sort((a, b) => a.localeCompare(b));
    }, [rows]);

    const availableMaturityYears = useMemo(() => {
        const set = new Set<number>();
        for (const r of rows) {
            const yr = Number((r.maturity_date || '').slice(0, 4));
            if (Number.isFinite(yr) && yr >= 2026) set.add(yr);
        }
        return Array.from(set).sort((a, b) => a - b);
    }, [rows]);

    const advancedActiveCount = useMemo(() => {
        let count = 0;
        if (parseOptionalNumber(minTir) != null) count++;
        if (parseOptionalNumber(maxParity) != null) count++;
        if (maxMaturityYear !== 'ALL') count++;
        if (parseOptionalNumber(maxDuration) != null) count++;
        if (parseOptionalNumber(minVolume) != null) count++;
        if (parseOptionalNumber(minOps) != null) count++;
        if (sectorFilter !== 'ALL') count++;
        if (amortFilter !== 'ALL') count++;
        return count;
    }, [minTir, maxParity, maxMaturityYear, maxDuration, minVolume, minOps, sectorFilter, amortFilter]);

    const hasAnyFilter = lawFilter !== 'ALL' || searchQuery.trim() !== '' || advancedActiveCount > 0;

    const clearAllFilters = () => {
        setLawFilter('ALL');
        setSearchQuery('');
        setSectorFilter('ALL');
        setAmortFilter('ALL');
        setMinTir('');
        setMaxParity('');
        setMaxMaturityYear('ALL');
        setMaxDuration('');
        setMinVolume('');
        setMinOps('');
    };

    // Presets de 1 click (reflejan y modifican los filtros reales)
    const isTargetZoneActive = lawFilter === 'NY' && parseOptionalNumber(minTir) === 6.5;
    const isBelowParActive = parseOptionalNumber(maxParity) === 100;
    const isShortTermActive = maxMaturityYear === '2028';
    const isHighLiqActive = parseOptionalNumber(minVolume) === 100000;

    const toggleTargetZone = () => {
        if (isTargetZoneActive) {
            setLawFilter('ALL');
            setMinTir('');
        } else {
            setLawFilter('NY');
            setMinTir('6.5');
        }
    };

    const toggleBelowPar = () => {
        setMaxParity(isBelowParActive ? '' : '100');
    };

    const toggleShortTerm = () => {
        setMaxMaturityYear(isShortTermActive ? 'ALL' : '2028');
    };

    const toggleHighLiq = () => {
        setMinVolume(isHighLiqActive ? '' : '100000');
    };

    // Cerrar popover al hacer click afuera o presionar Escape
    useEffect(() => {
        if (!activePopover) return;

        const handlePointerDown = (e: MouseEvent) => {
            const target = e.target as HTMLElement | null;
            if (popoverRef.current?.contains(target)) return;
            if (target?.closest('[data-on-info-trigger="true"]')) return;
            setActivePopover(null);
        };

        const handleKeyDown = (e: KeyboardEvent) => {
            if (e.key === 'Escape') setActivePopover(null);
        };

        const handleResize = () => setActivePopover(null);

        document.addEventListener('mousedown', handlePointerDown);
        document.addEventListener('keydown', handleKeyDown);
        window.addEventListener('resize', handleResize);
        return () => {
            document.removeEventListener('mousedown', handlePointerDown);
            document.removeEventListener('keydown', handleKeyDown);
            window.removeEventListener('resize', handleResize);
        };
    }, [activePopover]);

    const openPopoverForRow = (row: OnRadarRow, triggerEl: HTMLElement) => {
        if (activePopover?.row.ticker_d === row.ticker_d) {
            setActivePopover(null);
            return;
        }
        const rect = triggerEl.getBoundingClientRect();
        const popoverWidth = 340;
        const popoverHeight = 310;
        const margin = 12;

        let left = rect.right + 8;
        if (left + popoverWidth > window.innerWidth - margin) {
            left = Math.max(margin, rect.left - popoverWidth - 8);
        }
        if (left + popoverWidth > window.innerWidth - margin) {
            left = Math.max(margin, window.innerWidth - popoverWidth - margin);
        }

        let top = rect.top - 8;
        if (top + popoverHeight > window.innerHeight - margin) {
            top = Math.max(margin, window.innerHeight - popoverHeight - margin);
        }

        setActivePopover({ row, top, left });
    };

    const handleSort = (key: SortKey) => {
        if (sortKey === key) {
            setSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'));
        } else {
            setSortKey(key);
            setSortDir(key === 'next_payment_date' || key === 'parity' || key === 'ticker_d' ? 'asc' : 'desc');
        }
    };

    const filteredAndSorted = useMemo(() => {
        const q = searchQuery.trim().toLowerCase();
        const minTirVal = parseOptionalNumber(minTir);
        const maxParityVal = parseOptionalNumber(maxParity);
        const maxMatYearVal = maxMaturityYear !== 'ALL' ? Number(maxMaturityYear) : null;
        const maxDurVal = parseOptionalNumber(maxDuration);
        const minVolVal = parseOptionalNumber(minVolume);
        const minOpsVal = parseOptionalNumber(minOps);

        const filtered = rows.filter((r) => {
            if (lawFilter !== 'ALL' && r.law !== lawFilter) return false;
            if (sectorFilter !== 'ALL' && (r.sector || '').trim() !== sectorFilter) return false;
            if (amortFilter !== 'ALL' && r.amortization_type !== amortFilter) return false;
            if (minTirVal != null && (r.tir == null || r.tir < minTirVal)) return false;
            if (maxParityVal != null && (r.parity == null || r.parity > maxParityVal)) return false;
            if (maxMatYearVal != null) {
                const yr = Number((r.maturity_date || '').slice(0, 4));
                if (!Number.isFinite(yr) || yr > maxMatYearVal) return false;
            }
            if (maxDurVal != null && (r.modified_duration == null || r.modified_duration > maxDurVal)) {
                return false;
            }
            if (minVolVal != null && (r.volume == null || r.volume < minVolVal)) return false;
            if (minOpsVal != null && (r.q_op == null || r.q_op < minOpsVal)) return false;
            if (q) {
                const hay = `${r.ticker_d} ${r.ticker_o ?? ''} ${r.issuer} ${r.sector ?? ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });

        return [...filtered].sort((a, b) => {
            const mult = sortDir === 'asc' ? 1 : -1;
            if (sortKey === 'ticker_d') {
                return a.ticker_d.localeCompare(b.ticker_d) * mult;
            }
            if (sortKey === 'next_payment_date') {
                const da = a.next_payment_date || '9999-12-31';
                const db = b.next_payment_date || '9999-12-31';
                return da.localeCompare(db) * mult;
            }
            const va = a[sortKey];
            const vb = b[sortKey];
            if (va == null && vb == null) return 0;
            if (va == null) return 1;
            if (vb == null) return -1;
            return (Number(va) - Number(vb)) * mult;
        });
    }, [
        rows,
        lawFilter,
        sectorFilter,
        amortFilter,
        minTir,
        maxParity,
        maxMaturityYear,
        maxDuration,
        minVolume,
        minOps,
        searchQuery,
        sortKey,
        sortDir,
    ]);

    // Reportar resumen filtrado al Dashboard para actualizar TIR Prom. Radar en el Header
    useEffect(() => {
        if (!onFilterSummaryChange) return;
        const validTirs = filteredAndSorted
            .map((r) => r.tir)
            .filter((t): t is number => t != null && Number.isFinite(t) && t > 0 && t <= 40);
        const avgTir =
            validTirs.length > 0
                ? validTirs.reduce((sum, v) => sum + v, 0) / validTirs.length
                : null;
        onFilterSummaryChange({
            avgTir,
            filteredCount: filteredAndSorted.length,
            totalCount: rows.length,
            isFiltered: hasAnyFilter,
        });
    }, [filteredAndSorted, rows.length, hasAnyFilter, onFilterSummaryChange]);

    const SortIcon = ({ col }: { col: SortKey }) => {
        if (sortKey !== col) return <ArrowUpDown className="w-3 h-3 opacity-40 inline ml-0.5" />;
        return sortDir === 'asc' ? (
            <ArrowUp className="w-3 h-3 text-accent inline ml-0.5" />
        ) : (
            <ArrowDown className="w-3 h-3 text-accent inline ml-0.5" />
        );
    };

    const renderTechnicalSheetPopover = () => {
        if (!activePopover) return null;
        const { row, top, left } = activePopover;
        const next3Flows = (row.cashflows || [])
            .filter((cf) => cf.date > todayIso)
            .slice(0, 3);
        const vrDisplay =
            row.residual_value != null
                ? `${fmtNum(row.residual_value, 2)}%`
                : `${fmtNum(
                      (row.cashflows || [])
                          .filter((cf) => cf.date > todayIso)
                          .reduce((acc, cf) => acc + Number(cf.amortization || 0), 0),
                      2
                  )}%`;

        return createPortal(
            <div
                ref={popoverRef}
                role="dialog"
                aria-label={`Ficha técnica ${row.ticker_d}`}
                style={{ top: `${top}px`, left: `${left}px` }}
                className="fixed z-50 w-[340px] max-w-[calc(100vw-24px)] bg-[#0f172a] border border-slate-700 rounded-xl shadow-2xl p-3 text-xs text-slate-200"
            >
                <div className="flex items-start justify-between gap-2 pb-2 border-b border-slate-800">
                    <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                            <span className="font-bold text-sm text-white">{row.ticker_d}</span>
                            {row.ticker_o && (
                                <span className="text-[10px] text-slate-400 font-mono">({row.ticker_o})</span>
                            )}
                            <span
                                className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                                    row.law === 'NY'
                                        ? 'bg-sky-500/15 text-sky-300 border border-sky-500/30'
                                        : 'bg-slate-700/40 text-slate-300 border border-slate-600/40'
                                }`}
                            >
                                Ley {row.law}
                            </span>
                        </div>
                        <p className="text-[11px] text-slate-400 truncate mt-0.5">{row.issuer}</p>
                    </div>
                    <button
                        type="button"
                        onClick={() => setActivePopover(null)}
                        className="text-slate-400 hover:text-white transition-colors cursor-pointer p-0.5"
                        aria-label="Cerrar ficha técnica"
                    >
                        <X className="w-3.5 h-3.5" />
                    </button>
                </div>

                {/* Datos técnicos */}
                <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 py-2.5 border-b border-slate-800 text-[11px]">
                    <div>
                        <span className="text-slate-500 block text-[10px]">Emisión</span>
                        <span className="text-slate-200 font-medium">{row.issue_date || '—'}</span>
                    </div>
                    <div>
                        <span className="text-slate-500 block text-[10px]">Vencimiento</span>
                        <span className="text-sky-300 font-semibold">{row.maturity_date}</span>
                    </div>
                    <div>
                        <span className="text-slate-500 block text-[10px]">Valor Residual</span>
                        <span className="text-slate-200 font-medium">{vrDisplay}</span>
                    </div>
                    <div>
                        <span className="text-slate-500 block text-[10px]">Esquema</span>
                        <span className="text-slate-200 font-medium">{getAmortizationScheme(row)}</span>
                    </div>
                    <div>
                        <span className="text-slate-500 block text-[10px]">Cupón TNA</span>
                        <span className="text-emerald-400 font-semibold">{fmtNum(row.coupon_rate, 3)}%</span>
                    </div>
                    <div>
                        <span className="text-slate-500 block text-[10px]">Frecuencia</span>
                        <span className="text-slate-200 font-medium">{fmtFrequency(row.coupon_frequency)}</span>
                    </div>
                </div>

                {/* Próximos 3 flujos futuros */}
                <div className="pt-2">
                    <div className="text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1.5">
                        Próximos 3 flujos (c/100 VN)
                    </div>
                    {next3Flows.length === 0 ? (
                        <div className="text-[11px] text-slate-500 py-1">Sin flujos futuros pendientes.</div>
                    ) : (
                        <table className="w-full text-left border-collapse text-[11px]">
                            <thead>
                                <tr className="text-[10px] text-slate-500 border-b border-slate-800">
                                    <th className="py-1 font-semibold">Fecha</th>
                                    <th className="py-1 text-right font-semibold">Interés</th>
                                    <th className="py-1 text-right font-semibold">Amort.</th>
                                    <th className="py-1 text-right font-semibold">Total</th>
                                </tr>
                            </thead>
                            <tbody>
                                {next3Flows.map((cf) => {
                                    const total = Number(cf.interest || 0) + Number(cf.amortization || 0);
                                    return (
                                        <tr key={cf.date} className="border-b border-slate-800/50 last:border-0">
                                            <td className="py-1 text-slate-300 font-mono">{cf.date}</td>
                                            <td className="py-1 text-right text-emerald-400">
                                                {fmtNum(cf.interest, 3)}
                                            </td>
                                            <td className="py-1 text-right text-sky-400">
                                                {Number(cf.amortization) > 0 ? fmtNum(cf.amortization, 2) : '—'}
                                            </td>
                                            <td className="py-1 text-right font-semibold text-white">
                                                {fmtNum(total, 3)}
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    )}
                </div>
            </div>,
            document.body
        );
    };

    return (
        <div className="flex flex-col flex-1 min-h-0">
            {/* Barra de filtros Nivel 1: Ley + Buscador + Toggle Avanzados + Limpiar */}
            <div className="flex flex-col gap-1.5 py-2 border-b border-slate-800/70 shrink-0">
                <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="inline-flex items-center gap-1 rounded-md bg-slate-900/80 border border-slate-800 p-0.5">
                        {(['ALL', 'NY', 'ARG'] as LawFilter[]).map((law) => (
                            <button
                                key={law}
                                type="button"
                                onClick={() => setLawFilter(law)}
                                className={`px-2 py-0.5 text-[11px] font-semibold rounded transition-colors cursor-pointer ${
                                    lawFilter === law
                                        ? 'bg-sky-500/20 text-sky-300 border border-sky-500/40'
                                        : 'text-slate-400 hover:text-slate-200 border border-transparent'
                                }`}
                            >
                                {law === 'ALL' ? `Todas (${rows.length})` : `Ley ${law}`}
                            </button>
                        ))}
                    </div>

                    <div className="flex items-center gap-1.5 flex-1 justify-end min-w-[180px]">
                        <div className="relative flex-1 max-w-xs min-w-[140px]">
                            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                            <input
                                type="text"
                                value={searchQuery}
                                onChange={(e) => setSearchQuery(e.target.value)}
                                placeholder="Buscar ticker, emisor o sector..."
                                className="w-full bg-slate-900/80 border border-slate-700/80 rounded-md pl-8 pr-2.5 py-1 text-xs text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-sky-500/60"
                            />
                        </div>

                        <button
                            type="button"
                            onClick={() => setShowAdvancedFilters((prev) => !prev)}
                            className={`inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-semibold border transition-colors cursor-pointer whitespace-nowrap ${
                                showAdvancedFilters || advancedActiveCount > 0
                                    ? 'bg-sky-500/15 text-sky-300 border-sky-500/40'
                                    : 'bg-slate-900/80 text-slate-300 border-slate-700/80 hover:border-slate-600'
                            }`}
                        >
                            <SlidersHorizontal className="w-3 h-3" />
                            <span>Filtros</span>
                            {advancedActiveCount > 0 && (
                                <span className="px-1 py-0.2 rounded-full text-[10px] bg-sky-500/30 text-sky-200">
                                    {advancedActiveCount}
                                </span>
                            )}
                        </button>

                        {hasAnyFilter && (
                            <button
                                type="button"
                                onClick={clearAllFilters}
                                title="Limpiar todos los filtros"
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-semibold bg-rose-500/10 text-rose-300 border border-rose-500/30 hover:bg-rose-500/20 transition-colors cursor-pointer whitespace-nowrap"
                            >
                                <RotateCcw className="w-3 h-3" />
                                <span className="hidden sm:inline">Limpiar</span>
                            </button>
                        )}
                    </div>
                </div>

                {/* Nivel 2A: Presets de 1 click + Contador de coincidencias */}
                <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 overflow-x-auto scrollbar-none py-0.5">
                        <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 shrink-0">
                            Presets:
                        </span>
                        <button
                            type="button"
                            onClick={toggleTargetZone}
                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border transition-colors cursor-pointer whitespace-nowrap ${
                                isTargetZoneActive
                                    ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                                    : 'bg-slate-900/70 text-slate-400 border-slate-700/70 hover:text-slate-200'
                            }`}
                        >
                            Zona Objetivo (TIR ≥ 6.5% · NY)
                        </button>
                        <button
                            type="button"
                            onClick={toggleBelowPar}
                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border transition-colors cursor-pointer whitespace-nowrap ${
                                isBelowParActive
                                    ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                                    : 'bg-slate-900/70 text-slate-400 border-slate-700/70 hover:text-slate-200'
                            }`}
                        >
                            Bajo la par (&lt;100%)
                        </button>
                        <button
                            type="button"
                            onClick={toggleShortTerm}
                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border transition-colors cursor-pointer whitespace-nowrap ${
                                isShortTermActive
                                    ? 'bg-sky-500/20 text-sky-300 border-sky-500/40'
                                    : 'bg-slate-900/70 text-slate-400 border-slate-700/70 hover:text-slate-200'
                            }`}
                        >
                            Cortas (≤ 2028)
                        </button>
                        <button
                            type="button"
                            onClick={toggleHighLiq}
                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border transition-colors cursor-pointer whitespace-nowrap ${
                                isHighLiqActive
                                    ? 'bg-sky-500/20 text-sky-300 border-sky-500/40'
                                    : 'bg-slate-900/70 text-slate-400 border-slate-700/70 hover:text-slate-200'
                            }`}
                        >
                            Alta Liquidez (Vol ≥ 100k)
                        </button>
                    </div>

                    <div className="text-[11px] text-slate-400 whitespace-nowrap shrink-0">
                        Mostrando <span className="font-semibold text-slate-200">{filteredAndSorted.length}</span> de{' '}
                        <span className="font-semibold text-slate-200">{rows.length}</span> ONs
                    </div>
                </div>

                {/* Nivel 2B: Panel colapsable de filtros avanzados */}
                {showAdvancedFilters && (
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2 mt-0.5 border-t border-slate-800/70">
                        <label className="flex flex-col gap-0.5 text-[10px] text-slate-400">
                            <span>TIR mín (%)</span>
                            <input
                                type="number"
                                step="0.5"
                                value={minTir}
                                onChange={(e) => setMinTir(e.target.value)}
                                placeholder="ej. 6.5"
                                className="bg-slate-900/90 border border-slate-700/80 rounded px-2 py-1 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-sky-500/60"
                            />
                        </label>

                        <label className="flex flex-col gap-0.5 text-[10px] text-slate-400">
                            <span>Paridad máx (%)</span>
                            <input
                                type="number"
                                step="1"
                                value={maxParity}
                                onChange={(e) => setMaxParity(e.target.value)}
                                placeholder="ej. 105"
                                className="bg-slate-900/90 border border-slate-700/80 rounded px-2 py-1 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-sky-500/60"
                            />
                        </label>

                        <label className="flex flex-col gap-0.5 text-[10px] text-slate-400">
                            <span>Vto hasta (año)</span>
                            <select
                                value={maxMaturityYear}
                                onChange={(e) => setMaxMaturityYear(e.target.value)}
                                className="bg-slate-900/90 border border-slate-700/80 rounded px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-sky-500/60"
                            >
                                <option value="ALL">Todos</option>
                                {availableMaturityYears.map((yr) => (
                                    <option key={yr} value={String(yr)}>
                                        Hasta {yr}
                                    </option>
                                ))}
                            </select>
                        </label>

                        <label className="flex flex-col gap-0.5 text-[10px] text-slate-400">
                            <span>Mod. Dur máx</span>
                            <input
                                type="number"
                                step="0.5"
                                value={maxDuration}
                                onChange={(e) => setMaxDuration(e.target.value)}
                                placeholder="ej. 5.0"
                                className="bg-slate-900/90 border border-slate-700/80 rounded px-2 py-1 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-sky-500/60"
                            />
                        </label>

                        <label className="flex flex-col gap-0.5 text-[10px] text-slate-400">
                            <span>Volumen mín (VN)</span>
                            <input
                                type="number"
                                step="10000"
                                value={minVolume}
                                onChange={(e) => setMinVolume(e.target.value)}
                                placeholder="ej. 50000"
                                className="bg-slate-900/90 border border-slate-700/80 rounded px-2 py-1 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-sky-500/60"
                            />
                        </label>

                        <label className="flex flex-col gap-0.5 text-[10px] text-slate-400">
                            <span>Ops mín</span>
                            <input
                                type="number"
                                step="5"
                                value={minOps}
                                onChange={(e) => setMinOps(e.target.value)}
                                placeholder="ej. 20"
                                className="bg-slate-900/90 border border-slate-700/80 rounded px-2 py-1 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-sky-500/60"
                            />
                        </label>

                        <label className="flex flex-col gap-0.5 text-[10px] text-slate-400">
                            <span>Sector</span>
                            <select
                                value={sectorFilter}
                                onChange={(e) => setSectorFilter(e.target.value)}
                                className="bg-slate-900/90 border border-slate-700/80 rounded px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-sky-500/60"
                            >
                                <option value="ALL">Todos</option>
                                {availableSectors.map((sec) => (
                                    <option key={sec} value={sec}>
                                        {sec}
                                    </option>
                                ))}
                            </select>
                        </label>

                        <label className="flex flex-col gap-0.5 text-[10px] text-slate-400">
                            <span>Amortización</span>
                            <select
                                value={amortFilter}
                                onChange={(e) => setAmortFilter(e.target.value as AmortFilter)}
                                className="bg-slate-900/90 border border-slate-700/80 rounded px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-sky-500/60"
                            >
                                <option value="ALL">Todas</option>
                                <option value="BULLET">Bullet</option>
                                <option value="AMORTIZING">Amortizable</option>
                            </select>
                        </label>
                    </div>
                )}
            </div>

            {/* Tabla scrollable (acotada en mobile para no empujar Tracker/Calendario) */}
            <div
                onScroll={() => activePopover && setActivePopover(null)}
                className="w-full overflow-x-auto flex-1 min-h-0 max-h-[70vh] md:max-h-none overflow-y-auto scrollbar-thin scrollbar-thumb-gray-700 scrollbar-track-transparent"
            >
                {isLoading ? (
                    <div className="py-10 text-center text-xs text-slate-400">
                        Cargando radar de Obligaciones Negociables...
                    </div>
                ) : filteredAndSorted.length === 0 ? (
                    <div className="py-10 text-center text-xs text-slate-400">
                        No hay ONs que coincidan con el filtro actual.
                    </div>
                ) : (
                    <table className="w-full text-left border-collapse">
                        <thead className="sticky top-0 bg-panel z-10">
                            <tr className="border-b border-slate-800 text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                                <th className="py-2 pr-2 cursor-pointer select-none" onClick={() => handleSort('ticker_d')}>
                                    Ticker <SortIcon col="ticker_d" />
                                </th>
                                <th className="py-2 px-2">Emisor</th>
                                <th className="py-2 px-1.5 text-center">Ley</th>
                                <th className="py-2 px-2 text-right">Precio USD</th>
                                <th className="py-2 px-2 text-right">MEP Impl.</th>
                                <th className="py-2 px-2 text-right cursor-pointer select-none" onClick={() => handleSort('tir')}>
                                    TIR % <SortIcon col="tir" />
                                </th>
                                <th className="py-2 px-2 text-right cursor-pointer select-none" onClick={() => handleSort('parity')}>
                                    Paridad <SortIcon col="parity" />
                                </th>
                                <th className="py-2 px-2 text-right">Int. Corr.</th>
                                <th className="py-2 px-2 text-right cursor-pointer select-none" onClick={() => handleSort('modified_duration')}>
                                    Mod. Dur <SortIcon col="modified_duration" />
                                </th>
                                <th className="py-2 px-2 text-right cursor-pointer select-none" onClick={() => handleSort('next_payment_date')}>
                                    Próx. Pago <SortIcon col="next_payment_date" />
                                </th>
                                <th className="py-2 px-2 text-right cursor-pointer select-none" onClick={() => handleSort('volume')}>
                                    Volumen <SortIcon col="volume" />
                                </th>
                                {isAuthenticated && onQuickAdd && (
                                    <th className="py-2 pl-2 text-right">Acción</th>
                                )}
                            </tr>
                        </thead>
                        <tbody>
                            {filteredAndSorted.map((row) => {
                                const isPopoverOpen = activePopover?.row.ticker_d === row.ticker_d;
                                const tirColor =
                                    row.tir == null
                                        ? 'text-slate-500'
                                        : row.tir >= 8
                                          ? 'text-emerald-400 font-semibold'
                                          : row.tir < 0
                                            ? 'text-rose-400 font-semibold'
                                            : 'text-slate-200 font-semibold';
                                const parityColor =
                                    row.parity == null
                                        ? 'text-slate-500'
                                        : row.parity < 98
                                          ? 'text-emerald-400'
                                          : row.parity > 105
                                            ? 'text-amber-300'
                                            : 'text-slate-300';

                                return (
                                    <tr
                                        key={row.ticker_d}
                                        className="border-b border-slate-800/50 hover:bg-slate-800/30 transition-colors text-xs"
                                    >
                                        <td className="py-2 pr-2 whitespace-nowrap">
                                            <div className="flex items-center gap-1">
                                                <button
                                                    type="button"
                                                    data-on-info-trigger="true"
                                                    onClick={(e) => openPopoverForRow(row, e.currentTarget)}
                                                    title="Ver ficha técnica y próximos 3 flujos"
                                                    className={`inline-flex items-center gap-1 font-bold transition-colors cursor-pointer ${
                                                        isPopoverOpen ? 'text-sky-300' : 'text-white hover:text-sky-300'
                                                    }`}
                                                >
                                                    <span>{row.ticker_d}</span>
                                                    <Info className="w-3 h-3 text-slate-400 hover:text-sky-300" />
                                                </button>
                                            </div>
                                            <div className="text-[10px] text-slate-400">
                                                Cupón {fmtNum(row.coupon_rate, 2)}%
                                                {row.residual_value != null && row.residual_value < 99.9
                                                    ? ` · VR ${fmtNum(row.residual_value, 0)}`
                                                    : ''}
                                            </div>
                                        </td>
                                        <td className="py-2 px-2 max-w-[200px]">
                                            <div className="text-slate-100 font-medium truncate" title={row.issuer}>
                                                {row.issuer}
                                            </div>
                                            <div className="flex items-center gap-1.5 mt-0.5">
                                                <span className="text-[10px] text-slate-400 truncate">
                                                    {row.sector || '-'}
                                                </span>
                                                <span
                                                    title={`Vencimiento: ${row.maturity_date}`}
                                                    className="shrink-0 px-1.5 py-0.2 rounded text-[10px] font-semibold bg-slate-800/90 text-slate-200 border border-slate-700/80"
                                                >
                                                    Vto {fmtShortMaturity(row.maturity_date)}
                                                </span>
                                            </div>
                                        </td>
                                        <td className="py-2 px-1.5 text-center">
                                            <span
                                                className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                                                    row.law === 'NY'
                                                        ? 'bg-sky-500/15 text-sky-300 border border-sky-500/30'
                                                        : 'bg-slate-700/40 text-slate-300 border border-slate-600/40'
                                                }`}
                                            >
                                                {row.law}
                                            </span>
                                        </td>
                                        <td className="py-2 px-2 text-right whitespace-nowrap">
                                            <div className="text-slate-100 font-medium">
                                                {row.price_usd != null ? `$${fmtNum(row.price_usd, 2)}` : '-'}
                                            </div>
                                            {row.pct_change != null && (
                                                <div
                                                    className={`text-[10px] ${
                                                        row.pct_change > 0
                                                            ? 'text-emerald-400'
                                                            : row.pct_change < 0
                                                              ? 'text-rose-400'
                                                              : 'text-slate-500'
                                                    }`}
                                                >
                                                    {row.pct_change > 0 ? '+' : ''}
                                                    {fmtNum(row.pct_change, 2)}%
                                                </div>
                                            )}
                                        </td>
                                        <td className="py-2 px-2 text-right text-slate-300 whitespace-nowrap">
                                            {row.implied_mep != null ? `$${fmtNum(row.implied_mep, 0)}` : '-'}
                                        </td>
                                        <td className={`py-2 px-2 text-right whitespace-nowrap ${tirColor}`}>
                                            {row.tir != null ? `${fmtNum(row.tir, 2)}%` : '-'}
                                        </td>
                                        <td className={`py-2 px-2 text-right whitespace-nowrap ${parityColor}`}>
                                            {row.parity != null ? `${fmtNum(row.parity, 2)}%` : '-'}
                                        </td>
                                        <td className="py-2 px-2 text-right text-slate-400 whitespace-nowrap">
                                            {row.accrued_interest != null ? fmtNum(row.accrued_interest, 2) : '-'}
                                        </td>
                                        <td className="py-2 px-2 text-right text-slate-300 whitespace-nowrap">
                                            {row.modified_duration != null ? fmtNum(row.modified_duration, 2) : '-'}
                                        </td>
                                        <td className="py-2 px-2 text-right text-slate-300 whitespace-nowrap">
                                            {row.next_payment_date || '-'}
                                        </td>
                                        <td className="py-2 px-2 text-right text-slate-400 whitespace-nowrap">
                                            <div>{fmtCompactVol(row.volume)}</div>
                                            {row.q_op != null && (
                                                <div className="text-[10px] text-slate-500">{row.q_op} ops</div>
                                            )}
                                        </td>
                                        {isAuthenticated && onQuickAdd && (
                                            <td className="py-2 pl-2 text-right whitespace-nowrap">
                                                <button
                                                    type="button"
                                                    onClick={() => onQuickAdd(row)}
                                                    className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25 transition-colors cursor-pointer"
                                                >
                                                    <Plus className="w-3 h-3" />
                                                    Cargar
                                                </button>
                                            </td>
                                        )}
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                )}
            </div>

            {renderTechnicalSheetPopover()}
        </div>
    );
};
