import React, { useEffect, useMemo, useState } from 'react';
import { Lock, LogOut, Plus, X } from 'lucide-react';
import { supabase } from '../../lib/supabase';
import { calculatePurchaseTir } from '../../lib/onMath';
import type { OnCatalogItem, OnPosition, OnRadarRow } from './types';

interface OnPositionTrackerProps {
    isAuthenticated: boolean;
    userEmail?: string | null;
    catalog: OnCatalogItem[];
    radarByTicker: Record<string, OnRadarRow>;
    positions: OnPosition[];
    quickAddBond: OnRadarRow | null;
    onClearQuickAdd: () => void;
    onPositionsChanged: () => void;
    onRequestClosePosition: (pos: OnPosition) => void;
}

const getTodayISO = () => new Date().toISOString().slice(0, 10);

export const OnPositionTracker: React.FC<OnPositionTrackerProps> = ({
    isAuthenticated,
    userEmail,
    catalog,
    radarByTicker,
    positions,
    quickAddBond,
    onClearQuickAdd,
    onPositionsChanged,
    onRequestClosePosition,
}) => {
    // Login de operador único (cuando no hay sesión)
    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [authLoading, setAuthLoading] = useState(false);
    const [authError, setAuthError] = useState<string | null>(null);

    // Sub-tabs y formulario
    const [activeTab, setActiveTab] = useState<'OPEN' | 'CLOSED'>('OPEN');
    const [showForm, setShowForm] = useState(false);
    const [tickerD, setTickerD] = useState('');
    const [nominals, setNominals] = useState('');
    const [avgPriceUsd, setAvgPriceUsd] = useState('');
    const [purchaseDate, setPurchaseDate] = useState(getTodayISO);
    const [broker, setBroker] = useState('');
    const [notes, setNotes] = useState('');
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [submitError, setSubmitError] = useState<string | null>(null);

    // Quick-Add desde el Radar
    useEffect(() => {
        if (!quickAddBond) return;
        setTickerD(quickAddBond.ticker_d);
        setAvgPriceUsd(quickAddBond.price_usd != null ? String(quickAddBond.price_usd) : '');
        setPurchaseDate(getTodayISO());
        setShowForm(true);
        setActiveTab('OPEN');
        setSubmitError(null);
    }, [quickAddBond]);

    // Default ticker si el catálogo ya cargó
    useEffect(() => {
        if (!tickerD && catalog.length > 0) {
            setTickerD(catalog[0].ticker_d);
        }
    }, [catalog, tickerD]);

    const selectedCatalog = useMemo(
        () => catalog.find((c) => c.ticker_d === tickerD) || null,
        [catalog, tickerD]
    );

    const previewPurchaseTir = useMemo(() => {
        const priceNum = Number(avgPriceUsd);
        if (!selectedCatalog || !Number.isFinite(priceNum) || priceNum <= 0 || !purchaseDate) {
            return null;
        }
        return calculatePurchaseTir(
            priceNum,
            purchaseDate,
            selectedCatalog.cashflows || [],
            selectedCatalog.coupon_rate
        );
    }, [selectedCatalog, avgPriceUsd, purchaseDate]);

    const openPositions = useMemo(
        () => positions.filter((p) => p.status === 'OPEN'),
        [positions]
    );
    const closedPositions = useMemo(
        () => positions.filter((p) => p.status === 'CLOSED'),
        [positions]
    );

    const handleLogin = async (e: React.FormEvent) => {
        e.preventDefault();
        setAuthError(null);
        setAuthLoading(true);
        try {
            const { error } = await supabase.auth.signInWithPassword({
                email: email.trim(),
                password,
            });
            if (error) {
                setAuthError(error.message);
            } else {
                setPassword('');
            }
        } catch (err: any) {
            setAuthError(err?.message || 'Error inesperado al iniciar sesión.');
        } finally {
            setAuthLoading(false);
        }
    };

    const handleLogout = async () => {
        await supabase.auth.signOut();
    };

    const handleCreatePosition = async (e: React.FormEvent) => {
        e.preventDefault();
        setSubmitError(null);

        const nomNum = Number(nominals);
        const priceNum = Number(avgPriceUsd);

        if (!tickerD) {
            setSubmitError('Seleccioná una ON del catálogo.');
            return;
        }
        if (!Number.isFinite(nomNum) || nomNum <= 0) {
            setSubmitError('Los nominales deben ser mayores a 0.');
            return;
        }
        if (!Number.isFinite(priceNum) || priceNum <= 0) {
            setSubmitError('El precio promedio USD (cada 100 VN) debe ser mayor a 0.');
            return;
        }

        setIsSubmitting(true);
        try {
            const { error } = await supabase.from('on_positions').insert({
                ticker_d: tickerD,
                nominals: Number(nomNum.toFixed(2)),
                avg_price_usd: Number(priceNum.toFixed(4)),
                purchase_date: purchaseDate,
                purchase_tir: previewPurchaseTir,
                broker: broker.trim() || null,
                status: 'OPEN',
                notes: notes.trim() || null,
            });

            if (error) {
                setSubmitError(
                    error.code === '42501'
                        ? 'Permiso denegado por RLS. Verificá tu sesión de operador.'
                        : `Error al guardar posición: ${error.message}`
                );
                return;
            }

            setNominals('');
            setAvgPriceUsd('');
            setBroker('');
            setNotes('');
            setShowForm(false);
            onClearQuickAdd();
            onPositionsChanged();
        } catch (err: any) {
            setSubmitError(err?.message || 'Error inesperado al guardar la posición.');
        } finally {
            setIsSubmitting(false);
        }
    };

    if (!isAuthenticated) {
        return (
            <div className="flex flex-col justify-center flex-1 p-3">
                <div className="flex items-center gap-2 text-slate-300 text-xs font-semibold mb-2">
                    <Lock className="w-3.5 h-3.5 text-sky-400" />
                    <span>Acceso Privado de Operador (RLS)</span>
                </div>
                <p className="text-[11px] text-slate-400 mb-3">
                    Iniciá sesión con tu cuenta de operador para ver tus tenencias de ONs, comparar TIR de compra vs. mercado y proyectar cobros.
                </p>
                <form onSubmit={handleLogin} className="space-y-2">
                    {authError && (
                        <div className="bg-rose-500/10 border border-rose-500/30 text-rose-400 text-[11px] rounded p-2">
                            {authError}
                        </div>
                    )}
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <input
                            type="email"
                            required
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            placeholder="Email de operador"
                            className="bg-slate-900 border border-slate-700 rounded-md px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-sky-500"
                        />
                        <input
                            type="password"
                            required
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            placeholder="Contraseña"
                            className="bg-slate-900 border border-slate-700 rounded-md px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-sky-500"
                        />
                    </div>
                    <button
                        type="submit"
                        disabled={authLoading}
                        className="w-full bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white text-xs font-semibold py-1.5 rounded-md transition-colors cursor-pointer"
                    >
                        {authLoading ? 'Autenticando...' : 'Desbloquear Cartera de ONs'}
                    </button>
                </form>
            </div>
        );
    }

    return (
        <div className="flex flex-col flex-1 min-h-0">
            {/* Barra de acciones / Sub-tabs */}
            <div className="flex flex-wrap items-center justify-between gap-2 py-2 border-b border-slate-800/70 shrink-0">
                <div className="inline-flex items-center gap-1">
                    <button
                        type="button"
                        onClick={() => setActiveTab('OPEN')}
                        className={`px-2 py-1 rounded text-[11px] font-semibold transition-colors cursor-pointer ${
                            activeTab === 'OPEN'
                                ? 'bg-accent/15 text-accent border border-accent/30'
                                : 'text-slate-400 hover:text-slate-200 border border-transparent'
                        }`}
                    >
                        Abiertas ({openPositions.length})
                    </button>
                    <button
                        type="button"
                        onClick={() => setActiveTab('CLOSED')}
                        className={`px-2 py-1 rounded text-[11px] font-semibold transition-colors cursor-pointer ${
                            activeTab === 'CLOSED'
                                ? 'bg-accent/15 text-accent border border-accent/30'
                                : 'text-slate-400 hover:text-slate-200 border border-transparent'
                        }`}
                    >
                        Cerradas ({closedPositions.length})
                    </button>
                </div>

                <div className="flex items-center gap-2">
                    <button
                        type="button"
                        onClick={() => {
                            if (showForm) onClearQuickAdd();
                            setShowForm((prev) => !prev);
                        }}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25 transition-colors cursor-pointer"
                    >
                        {showForm ? <X className="w-3 h-3" /> : <Plus className="w-3 h-3" />}
                        {showForm ? 'Ocultar' : 'Nueva Posición'}
                    </button>
                    <button
                        type="button"
                        onClick={handleLogout}
                        title={userEmail || 'Cerrar sesión'}
                        className="inline-flex items-center gap-1 px-1.5 py-1 rounded text-[11px] text-slate-400 hover:text-rose-400 transition-colors cursor-pointer"
                    >
                        <LogOut className="w-3.5 h-3.5" />
                    </button>
                </div>
            </div>

            {/* Formulario inline de carga */}
            {showForm && (
                <form
                    onSubmit={handleCreatePosition}
                    className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 my-2 space-y-2 shrink-0"
                >
                    {submitError && (
                        <div className="bg-rose-500/10 border border-rose-500/30 text-rose-400 text-[11px] rounded p-1.5">
                            {submitError}
                        </div>
                    )}
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                        <div>
                            <label className="block text-[10px] text-slate-400 mb-0.5">Especie (D)</label>
                            <select
                                value={tickerD}
                                onChange={(e) => setTickerD(e.target.value)}
                                className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs text-white focus:outline-none focus:border-sky-500"
                            >
                                {catalog.map((c) => (
                                    <option key={c.ticker_d} value={c.ticker_d}>
                                        {c.ticker_d} — {c.issuer.slice(0, 14)}
                                    </option>
                                ))}
                            </select>
                        </div>
                        <div>
                            <label className="block text-[10px] text-slate-400 mb-0.5">Nominales (VN)</label>
                            <input
                                type="number"
                                step="1"
                                min="1"
                                required
                                value={nominals}
                                onChange={(e) => setNominals(e.target.value)}
                                placeholder="ej. 1000"
                                className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs text-white focus:outline-none focus:border-sky-500"
                            />
                        </div>
                        <div>
                            <label className="block text-[10px] text-slate-400 mb-0.5">Precio USD (c/100)</label>
                            <input
                                type="number"
                                step="0.01"
                                min="0.01"
                                required
                                value={avgPriceUsd}
                                onChange={(e) => setAvgPriceUsd(e.target.value)}
                                placeholder="ej. 102.50"
                                className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs text-white focus:outline-none focus:border-sky-500"
                            />
                        </div>
                        <div>
                            <label className="block text-[10px] text-slate-400 mb-0.5">Fecha Compra</label>
                            <input
                                type="date"
                                required
                                value={purchaseDate}
                                onChange={(e) => setPurchaseDate(e.target.value)}
                                className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs text-white focus:outline-none focus:border-sky-500"
                            />
                        </div>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 items-end">
                        <div>
                            <label className="block text-[10px] text-slate-400 mb-0.5">Broker (opcional)</label>
                            <input
                                type="text"
                                value={broker}
                                onChange={(e) => setBroker(e.target.value)}
                                placeholder="ej. Balanz, IOL, PPI"
                                className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs text-white focus:outline-none focus:border-sky-500"
                            />
                        </div>
                        <div>
                            <label className="block text-[10px] text-slate-400 mb-0.5">Notas (opcional)</label>
                            <input
                                type="text"
                                value={notes}
                                onChange={(e) => setNotes(e.target.value)}
                                placeholder="Tesis / objetivo..."
                                className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs text-white focus:outline-none focus:border-sky-500"
                            />
                        </div>
                        <div className="flex items-center justify-between gap-2 col-span-2 sm:col-span-1">
                            <div className="text-[11px]">
                                <span className="text-slate-400 block leading-tight">TIR Compra:</span>
                                <span className="font-bold text-emerald-400">
                                    {previewPurchaseTir != null ? `${previewPurchaseTir.toFixed(2)}%` : '-'}
                                </span>
                            </div>
                            <button
                                type="submit"
                                disabled={isSubmitting}
                                className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-semibold transition-colors cursor-pointer whitespace-nowrap"
                            >
                                {isSubmitting ? 'Guardando...' : 'Guardar'}
                            </button>
                        </div>
                    </div>
                </form>
            )}

            {/* Tabla de Posiciones */}
            <div className="w-full overflow-x-auto flex-1 min-h-0 overflow-y-auto scrollbar-thin scrollbar-thumb-gray-700 scrollbar-track-transparent">
                {activeTab === 'OPEN' ? (
                    openPositions.length === 0 ? (
                        <div className="py-8 text-center text-xs text-slate-400">
                            No tenés posiciones abiertas. Usá <strong>+ Cargar</strong> desde el Radar o <strong>Nueva Posición</strong>.
                        </div>
                    ) : (
                        <table className="w-full text-left border-collapse">
                            <thead className="sticky top-0 bg-panel z-10">
                                <tr className="border-b border-slate-800 text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                                    <th className="py-2 pr-2">ON / VN</th>
                                    <th className="py-2 px-1.5 text-right">TIR Compra</th>
                                    <th className="py-2 px-1.5 text-right">TIR Mkt</th>
                                    <th className="py-2 px-1.5 text-right">Delta</th>
                                    <th className="py-2 px-1.5 text-right">Val. USD</th>
                                    <th className="py-2 pl-1.5 text-right">Acción</th>
                                </tr>
                            </thead>
                            <tbody>
                                {openPositions.map((pos) => {
                                    const market = radarByTicker[pos.ticker_d];
                                    const mktPrice = market?.price_usd ?? null;
                                    const mktTir = market?.tir ?? null;
                                    const buyTir = pos.purchase_tir;
                                    const tirDelta =
                                        mktTir != null && buyTir != null ? mktTir - buyTir : null;

                                    const currentValUsd =
                                        mktPrice != null
                                            ? (Number(pos.nominals) / 100) * mktPrice
                                            : (Number(pos.nominals) / 100) * Number(pos.avg_price_usd);
                                    const pnlPct =
                                        mktPrice != null && Number(pos.avg_price_usd) > 0
                                            ? ((mktPrice - Number(pos.avg_price_usd)) / Number(pos.avg_price_usd)) * 100
                                            : null;

                                    return (
                                        <tr
                                            key={pos.id}
                                            className="border-b border-slate-800/50 hover:bg-slate-800/30 transition-colors text-xs"
                                        >
                                            <td className="py-2 pr-2 whitespace-nowrap">
                                                <div className="font-bold text-white">{pos.ticker_d}</div>
                                                <div className="text-[10px] text-slate-400">
                                                    {Number(pos.nominals).toLocaleString('en-US')} VN
                                                    {pos.broker ? ` · ${pos.broker}` : ''}
                                                </div>
                                            </td>
                                            <td className="py-2 px-1.5 text-right whitespace-nowrap">
                                                <div className="text-slate-200 font-medium">
                                                    {buyTir != null ? `${Number(buyTir).toFixed(2)}%` : '-'}
                                                </div>
                                                <div className="text-[10px] text-slate-500">
                                                    @${Number(pos.avg_price_usd).toFixed(2)}
                                                </div>
                                            </td>
                                            <td className="py-2 px-1.5 text-right whitespace-nowrap">
                                                <div className="text-slate-200 font-medium">
                                                    {mktTir != null ? `${Number(mktTir).toFixed(2)}%` : '-'}
                                                </div>
                                                <div className="text-[10px] text-slate-500">
                                                    {mktPrice != null ? `$${mktPrice.toFixed(2)}` : '-'}
                                                </div>
                                            </td>
                                            <td className="py-2 px-1.5 text-right whitespace-nowrap">
                                                {tirDelta != null ? (
                                                    <span
                                                        className={`font-semibold ${
                                                            tirDelta < -0.25
                                                                ? 'text-emerald-400'
                                                                : tirDelta > 0.25
                                                                  ? 'text-rose-400'
                                                                  : 'text-slate-400'
                                                        }`}
                                                        title="TIR Mercado - TIR Compra (negativo = compresión de tasa / ganancia de capital)"
                                                    >
                                                        {tirDelta > 0 ? '+' : ''}
                                                        {tirDelta.toFixed(2)}%
                                                    </span>
                                                ) : (
                                                    <span className="text-slate-500">-</span>
                                                )}
                                            </td>
                                            <td className="py-2 px-1.5 text-right whitespace-nowrap">
                                                <div className="text-slate-100 font-medium">
                                                    ${currentValUsd.toLocaleString('en-US', { maximumFractionDigits: 0 })}
                                                </div>
                                                {pnlPct != null && (
                                                    <div
                                                        className={`text-[10px] font-semibold ${
                                                            pnlPct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                                                        }`}
                                                    >
                                                        {pnlPct >= 0 ? '+' : ''}
                                                        {pnlPct.toFixed(2)}%
                                                    </div>
                                                )}
                                            </td>
                                            <td className="py-2 pl-1.5 text-right whitespace-nowrap">
                                                <button
                                                    type="button"
                                                    onClick={() => onRequestClosePosition(pos)}
                                                    className="px-2 py-0.5 rounded text-[11px] font-semibold bg-rose-500/15 text-rose-300 border border-rose-500/30 hover:bg-rose-500/25 transition-colors cursor-pointer"
                                                >
                                                    Cerrar
                                                </button>
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    )
                ) : closedPositions.length === 0 ? (
                    <div className="py-8 text-center text-xs text-slate-400">
                        Todavía no hay posiciones cerradas en el historial.
                    </div>
                ) : (
                    <table className="w-full text-left border-collapse">
                        <thead className="sticky top-0 bg-panel z-10">
                            <tr className="border-b border-slate-800 text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                                <th className="py-2 pr-2">ON / VN</th>
                                <th className="py-2 px-1.5 text-right">Entrada</th>
                                <th className="py-2 px-1.5 text-right">Salida</th>
                                <th className="py-2 pl-1.5 text-right">PnL Capital</th>
                            </tr>
                        </thead>
                        <tbody>
                            {closedPositions.map((pos) => {
                                const entry = Number(pos.avg_price_usd);
                                const exit = pos.exit_price_usd != null ? Number(pos.exit_price_usd) : null;
                                const pnlUsd =
                                    exit != null ? ((exit - entry) * Number(pos.nominals)) / 100 : null;
                                const pnlPct =
                                    exit != null && entry > 0 ? ((exit - entry) / entry) * 100 : null;

                                return (
                                    <tr
                                        key={pos.id}
                                        className="border-b border-slate-800/50 text-xs text-slate-300"
                                    >
                                        <td className="py-2 pr-2 whitespace-nowrap">
                                            <div className="font-bold text-white">{pos.ticker_d}</div>
                                            <div className="text-[10px] text-slate-500">
                                                {Number(pos.nominals).toLocaleString('en-US')} VN
                                            </div>
                                        </td>
                                        <td className="py-2 px-1.5 text-right whitespace-nowrap">
                                            <div>${entry.toFixed(2)}</div>
                                            <div className="text-[10px] text-slate-500">{pos.purchase_date}</div>
                                        </td>
                                        <td className="py-2 px-1.5 text-right whitespace-nowrap">
                                            <div>{exit != null ? `$${exit.toFixed(2)}` : '-'}</div>
                                            <div className="text-[10px] text-slate-500">{pos.exit_date || '-'}</div>
                                        </td>
                                        <td className="py-2 pl-1.5 text-right whitespace-nowrap">
                                            {pnlUsd != null && pnlPct != null ? (
                                                <div
                                                    className={`font-semibold ${
                                                        pnlUsd >= 0 ? 'text-emerald-400' : 'text-rose-400'
                                                    }`}
                                                >
                                                    {pnlUsd >= 0 ? '+' : ''}${pnlUsd.toFixed(2)} (
                                                    {pnlPct >= 0 ? '+' : ''}
                                                    {pnlPct.toFixed(1)}%)
                                                </div>
                                            ) : (
                                                '-'
                                            )}
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                )}
            </div>
        </div>
    );
};
