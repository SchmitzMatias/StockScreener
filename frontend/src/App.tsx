import { useCallback, useEffect, useState } from 'react'
import { Session } from '@supabase/supabase-js'
import Dashboard from './components/Dashboard/Dashboard'
import { StrategyType } from './components/Dashboard/DashboardTables'
import FixedIncomeDashboard from './components/FixedIncome/FixedIncomeDashboard'
import type { FixedIncomeHeaderStats, ModuleType } from './components/FixedIncome/types'
import Header from './components/Header'
import { clearAllDailyCaches } from './lib/dailyCache'
import { supabase } from './lib/supabase'

export default function App() {
    const [activeModule, setActiveModule] = useState<ModuleType>('equities')
    const [activeStrategy, setActiveStrategy] = useState<StrategyType>('kotegawa')
    const [session, setSession] = useState<Session | null>(null)
    const [refreshNonce, setRefreshNonce] = useState<number>(0)
    const [fixedIncomeStats, setFixedIncomeStats] = useState<FixedIncomeHeaderStats>({
        mepRef: null,
        avgTir: null,
        portfolioUsd: null,
        openPositionsCount: 0,
        latestDate: null,
        isAuthenticated: false,
        isLoading: true,
    })

    // Sesión compartida de Operador Único en Supabase Auth.
    // Ignora TOKEN_REFRESHED y SIGNED_IN duplicados para el mismo user.id (evita refetches por Alt-Tab).
    useEffect(() => {
        let active = true

        supabase.auth.getSession().then(({ data }) => {
            if (!active) return
            const initial = data.session ?? null
            setSession((prev) => {
                const prevId = prev?.user?.id ?? null
                const nextId = initial?.user?.id ?? null
                if (prevId === nextId && Boolean(prev) === Boolean(initial)) return prev
                return initial
            })
        })

        const { data: authListener } = supabase.auth.onAuthStateChange((event, currentSession) => {
            if (!active) return
            setSession((prev) => {
                const prevId = prev?.user?.id ?? null
                const nextId = currentSession?.user?.id ?? null
                if (event === 'TOKEN_REFRESHED' && prevId === nextId) {
                    return prev
                }
                if (prevId === nextId && Boolean(prev) === Boolean(currentSession)) {
                    return prev
                }
                return currentSession
            })
        })

        return () => {
            active = false
            authListener.subscription.unsubscribe()
        }
    }, [])

    const handleManualRefresh = useCallback(() => {
        clearAllDailyCaches()
        setRefreshNonce((prev) => prev + 1)
    }, [])

    return (
        <div className='min-h-screen md:h-screen md:overflow-hidden flex flex-col p-3 box-border'>
            <Header
                activeModule={activeModule}
                onModuleChange={setActiveModule}
                activeStrategy={activeStrategy}
                onStrategyChange={setActiveStrategy}
                fixedIncomeStats={fixedIncomeStats}
                refreshNonce={refreshNonce}
                onManualRefresh={handleManualRefresh}
            />
            {activeModule === 'equities' ? (
                <Dashboard
                    activeStrategy={activeStrategy}
                    session={session}
                    refreshNonce={refreshNonce}
                />
            ) : (
                <FixedIncomeDashboard
                    session={session}
                    refreshNonce={refreshNonce}
                    onHeaderStatsChange={setFixedIncomeStats}
                />
            )}
        </div>
    )
}
