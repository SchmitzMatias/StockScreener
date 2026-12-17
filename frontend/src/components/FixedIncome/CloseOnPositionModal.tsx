import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { supabase } from '../../lib/supabase';
import type { OnPosition } from './types';

interface CloseOnPositionModalProps {
    position: OnPosition | null;
    currentPriceUsd?: number | null;
    onClose: () => void;
    onClosed: () => void;
}

const getTodayISO = () => new Date().toISOString().slice(0, 10);

export const CloseOnPositionModal: React.FC<CloseOnPositionModalProps> = ({
    position,
    currentPriceUsd,
    onClose,
    onClosed,
}) => {
    const [exitPrice, setExitPrice] = useState('');
    const [exitDate, setExitDate] = useState(getTodayISO);
    const [notes, setNotes] = useState('');
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [errorMsg, setErrorMsg] = useState<string | null>(null);

    useEffect(() => {
        if (!position) return;
        setExitPrice(currentPriceUsd != null ? String(currentPriceUsd) : '');
        setExitDate(getTodayISO());
        setNotes(position.notes || '');
        setErrorMsg(null);
    }, [position, currentPriceUsd]);

    if (!position) return null;

    const entryPrice = Number(position.avg_price_usd);
    const exitPriceNum = Number(exitPrice);
    const nominals = Number(position.nominals);
    const hasValidPreview =
        exitPrice.trim() !== '' &&
        Number.isFinite(exitPriceNum) &&
        exitPriceNum > 0 &&
        Number.isFinite(entryPrice) &&
        entryPrice > 0;

    const previewPnlPct = hasValidPreview ? ((exitPriceNum - entryPrice) / entryPrice) * 100 : null;
    const previewPnlUsd = hasValidPreview ? ((exitPriceNum - entryPrice) * nominals) / 100 : null;

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setErrorMsg(null);

        if (!Number.isFinite(exitPriceNum) || exitPriceNum <= 0) {
            setErrorMsg('El precio de venta USD (cada 100 VN) debe ser mayor a 0.');
            return;
        }
        if (!exitDate) {
            setErrorMsg('La fecha de cierre es obligatoria.');
            return;
        }

        setIsSubmitting(true);
        try {
            const { error } = await supabase
                .from('on_positions')
                .update({
                    status: 'CLOSED',
                    exit_date: exitDate,
                    exit_price_usd: Number(exitPriceNum.toFixed(4)),
                    notes: notes.trim() || null,
                    updated_at: new Date().toISOString(),
                })
                .eq('id', position.id);

            if (error) {
                setErrorMsg(
                    error.code === '42501'
                        ? 'Permiso denegado por RLS en Supabase. Verificá tu sesión de operador.'
                        : `Error al cerrar la posición: ${error.message}`
                );
                return;
            }

            onClosed();
            onClose();
        } catch (err: any) {
            setErrorMsg(err?.message || 'Error inesperado al cerrar la posición.');
        } finally {
            setIsSubmitting(false);
        }
    };

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-xs p-4">
            <div className="w-full max-w-md bg-panel border border-slate-700 rounded-xl shadow-2xl overflow-hidden">
                <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
                    <div>
                        <h3 className="text-sm font-bold text-white">
                            Cerrar Posición — {position.ticker_d}
                        </h3>
                        <p className="text-[11px] text-slate-400">
                            {nominals.toLocaleString('en-US')} VN · Entrada ${entryPrice.toFixed(2)} USD
                        </p>
                    </div>
                    <button
                        type="button"
                        onClick={onClose}
                        className="text-slate-400 hover:text-white transition-colors cursor-pointer"
                        aria-label="Cerrar modal"
                    >
                        <X className="w-4 h-4" />
                    </button>
                </div>

                <form onSubmit={handleSubmit} className="p-4 space-y-3">
                    {errorMsg && (
                        <div className="bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs rounded-md p-2">
                            {errorMsg}
                        </div>
                    )}

                    <div className="grid grid-cols-2 gap-3">
                        <div>
                            <label className="block text-[11px] text-slate-400 mb-1">
                                Precio Venta USD (c/100 VN)
                            </label>
                            <input
                                type="number"
                                step="0.01"
                                min="0.01"
                                required
                                value={exitPrice}
                                onChange={(e) => setExitPrice(e.target.value)}
                                placeholder="ej. 105.50"
                                className="w-full bg-slate-900 border border-slate-700 rounded-md px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-sky-500"
                            />
                        </div>
                        <div>
                            <label className="block text-[11px] text-slate-400 mb-1">Fecha Cierre</label>
                            <input
                                type="date"
                                required
                                value={exitDate}
                                onChange={(e) => setExitDate(e.target.value)}
                                className="w-full bg-slate-900 border border-slate-700 rounded-md px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-sky-500"
                            />
                        </div>
                    </div>

                    {hasValidPreview && previewPnlPct != null && previewPnlUsd != null && (
                        <div className="flex items-center justify-between bg-slate-900/80 border border-slate-800 rounded-md px-3 py-2 text-xs">
                            <span className="text-slate-400">Resultado estimado (capital):</span>
                            <span
                                className={`font-bold ${
                                    previewPnlUsd >= 0 ? 'text-emerald-400' : 'text-rose-400'
                                }`}
                            >
                                {previewPnlUsd >= 0 ? '+' : ''}US$ {previewPnlUsd.toFixed(2)} (
                                {previewPnlPct >= 0 ? '+' : ''}
                                {previewPnlPct.toFixed(2)}%)
                            </span>
                        </div>
                    )}

                    <div>
                        <label className="block text-[11px] text-slate-400 mb-1">Notas (opcional)</label>
                        <textarea
                            rows={2}
                            value={notes}
                            onChange={(e) => setNotes(e.target.value)}
                            placeholder="Motivo de rotación o salida..."
                            className="w-full bg-slate-900 border border-slate-700 rounded-md px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-sky-500 resize-none"
                        />
                    </div>

                    <div className="flex justify-end gap-2 pt-2">
                        <button
                            type="button"
                            onClick={onClose}
                            className="px-3 py-1.5 rounded-md text-xs font-semibold text-slate-300 bg-slate-800 hover:bg-slate-700 transition-colors cursor-pointer"
                        >
                            Cancelar
                        </button>
                        <button
                            type="submit"
                            disabled={isSubmitting}
                            className="px-3 py-1.5 rounded-md text-xs font-semibold text-white bg-rose-600 hover:bg-rose-500 disabled:opacity-50 transition-colors cursor-pointer"
                        >
                            {isSubmitting ? 'Cerrando...' : 'Confirmar Cierre'}
                        </button>
                    </div>
                </form>
            </div>
        </div>
    );
};
