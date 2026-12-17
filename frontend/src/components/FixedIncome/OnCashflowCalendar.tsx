import React, { useMemo } from 'react';
import {
    Bar,
    BarChart,
    ResponsiveContainer,
    Tooltip,
    XAxis,
    YAxis,
} from 'recharts';
import type { OnCatalogItem, OnPosition } from './types';

interface OnCashflowCalendarProps {
    isAuthenticated: boolean;
    openPositions: OnPosition[];
    catalogByTicker: Record<string, OnCatalogItem>;
}

interface CashflowEvent {
    date: string;
    monthKey: string;
    ticker_d: string;
    interestUsd: number;
    amortizationUsd: number;
    totalUsd: number;
}

interface MonthlyBar {
    month: string;
    coupons: number;
    amortizations: number;
}

export const OnCashflowCalendar: React.FC<OnCashflowCalendarProps> = ({
    isAuthenticated,
    openPositions,
    catalogByTicker,
}) => {
    const todayIso = new Date().toISOString().slice(0, 10);

    const { events, monthlyBars, totalNext12m } = useMemo(() => {
        if (!isAuthenticated || openPositions.length === 0) {
            return { events: [] as CashflowEvent[], monthlyBars: [] as MonthlyBar[], totalNext12m: 0 };
        }

        const futureEvents: CashflowEvent[] = [];
        for (const pos of openPositions) {
            const cat = catalogByTicker[pos.ticker_d];
            if (!cat || !Array.isArray(cat.cashflows)) continue;
            const factor = Number(pos.nominals) / 100;
            for (const cf of cat.cashflows) {
                if (cf.date <= todayIso) continue;
                const interestUsd = factor * Number(cf.interest || 0);
                const amortizationUsd = factor * Number(cf.amortization || 0);
                const totalUsd = interestUsd + amortizationUsd;
                if (totalUsd <= 0) continue;
                futureEvents.push({
                    date: cf.date,
                    monthKey: cf.date.slice(0, 7),
                    ticker_d: pos.ticker_d,
                    interestUsd,
                    amortizationUsd,
                    totalUsd,
                });
            }
        }

        futureEvents.sort((a, b) => a.date.localeCompare(b.date));

        // Limitar barras a los próximos 12 meses con actividad
        const now = new Date();
        const cutoff = new Date(Date.UTC(now.getUTCFullYear() + 1, now.getUTCMonth(), now.getUTCDate()))
            .toISOString()
            .slice(0, 10);

        const monthMap = new Map<string, { coupons: number; amortizations: number }>();
        let sum12m = 0;

        for (const ev of futureEvents) {
            if (ev.date <= cutoff) {
                sum12m += ev.totalUsd;
                const cur = monthMap.get(ev.monthKey) || { coupons: 0, amortizations: 0 };
                cur.coupons += ev.interestUsd;
                cur.amortizations += ev.amortizationUsd;
                monthMap.set(ev.monthKey, cur);
            }
        }

        const bars: MonthlyBar[] = Array.from(monthMap.entries())
            .sort(([a], [b]) => a.localeCompare(b))
            .map(([month, vals]) => ({
                month: month.slice(2), // YY-MM
                coupons: Number(vals.coupons.toFixed(2)),
                amortizations: Number(vals.amortizations.toFixed(2)),
            }));

        return { events: futureEvents, monthlyBars: bars, totalNext12m: sum12m };
    }, [isAuthenticated, openPositions, catalogByTicker, todayIso]);

    if (!isAuthenticated || openPositions.length === 0) {
        return (
            <div className="flex flex-col items-center justify-center flex-1 p-4 text-center">
                <p className="text-xs text-slate-400">
                    {!isAuthenticated
                        ? 'Iniciá sesión para proyectar tu calendario de cobros de cupones y amortizaciones en USD.'
                        : 'Cargá al menos una posición abierta para visualizar el calendario de flujos futuros en USD.'}
                </p>
            </div>
        );
    }

    return (
        <div className="flex flex-col flex-1 min-h-0 gap-2 pt-2">
            {/* Resumen 12m + Leyenda */}
            <div className="flex items-center justify-between text-xs px-1 shrink-0">
                <div>
                    <span className="text-slate-400">Próx. 12 meses: </span>
                    <span className="font-bold text-emerald-400">
                        US$ {totalNext12m.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                    </span>
                </div>
                <div className="flex items-center gap-3 text-[10px] text-slate-400">
                    <span className="inline-flex items-center gap-1">
                        <span className="w-2 h-2 rounded-xs bg-emerald-500 inline-block" /> Cupones
                    </span>
                    <span className="inline-flex items-center gap-1">
                        <span className="w-2 h-2 rounded-xs bg-sky-400 inline-block" /> Amort.
                    </span>
                </div>
            </div>

            {/* Gráfico mensual apilado */}
            {monthlyBars.length > 0 && (
                <div className="h-32 w-full shrink-0">
                    <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={monthlyBars} margin={{ top: 4, right: 6, left: -18, bottom: 0 }}>
                            <XAxis
                                dataKey="month"
                                tick={{ fill: '#94a3b8', fontSize: 10 }}
                                axisLine={{ stroke: '#1e293b' }}
                                tickLine={false}
                            />
                            <YAxis
                                tick={{ fill: '#64748b', fontSize: 10 }}
                                axisLine={false}
                                tickLine={false}
                            />
                            <Tooltip
                                contentStyle={{
                                    backgroundColor: '#0f172a',
                                    borderColor: '#334155',
                                    borderRadius: '0.5rem',
                                    fontSize: '11px',
                                }}
                                formatter={(value: any, name: any) => [
                                    `US$ ${Number(value).toFixed(2)}`,
                                    name === 'coupons' ? 'Cupones' : 'Amortizaciones',
                                ]}
                            />
                            <Bar dataKey="coupons" stackId="a" fill="#10b981" radius={[0, 0, 0, 0]} />
                            <Bar dataKey="amortizations" stackId="a" fill="#38bdf8" radius={[3, 3, 0, 0]} />
                        </BarChart>
                    </ResponsiveContainer>
                </div>
            )}

            {/* Tabla cronológica de próximos cobros */}
            <div className="w-full overflow-x-auto flex-1 min-h-0 overflow-y-auto scrollbar-thin scrollbar-thumb-gray-700 scrollbar-track-transparent">
                <table className="w-full text-left border-collapse">
                    <thead className="sticky top-0 bg-panel z-10">
                        <tr className="border-b border-slate-800 text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                            <th className="py-1.5 pr-2">Fecha</th>
                            <th className="py-1.5 px-1.5">ON</th>
                            <th className="py-1.5 px-1.5 text-right">Cupón</th>
                            <th className="py-1.5 px-1.5 text-right">Amort.</th>
                            <th className="py-1.5 pl-1.5 text-right">Total USD</th>
                        </tr>
                    </thead>
                    <tbody>
                        {events.slice(0, 40).map((ev, idx) => (
                            <tr
                                key={`${ev.date}-${ev.ticker_d}-${idx}`}
                                className="border-b border-slate-800/40 text-xs"
                            >
                                <td className="py-1.5 pr-2 text-slate-300 whitespace-nowrap">{ev.date}</td>
                                <td className="py-1.5 px-1.5 font-semibold text-white whitespace-nowrap">
                                    {ev.ticker_d}
                                </td>
                                <td className="py-1.5 px-1.5 text-right text-emerald-400 whitespace-nowrap">
                                    {ev.interestUsd > 0 ? `$${ev.interestUsd.toFixed(2)}` : '-'}
                                </td>
                                <td className="py-1.5 px-1.5 text-right text-sky-400 whitespace-nowrap">
                                    {ev.amortizationUsd > 0 ? `$${ev.amortizationUsd.toFixed(2)}` : '-'}
                                </td>
                                <td className="py-1.5 pl-1.5 text-right font-semibold text-slate-100 whitespace-nowrap">
                                    ${ev.totalUsd.toFixed(2)}
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
        </div>
    );
};
