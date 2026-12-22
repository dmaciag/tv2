import { useCallback, useEffect, useMemo, useState } from 'react'
import { patternApi } from '../api/patternApi'
import type { Candle } from '../types/candle'
import { isShoeTimeframe, type Pattern, type PatternLabel, type ShoeDirection } from '../types/pattern'

const SCAN_DELAY_MS = 200

const NO_PATTERNS: Pattern[] = []

interface Scan {
  candles: Candle[]
  settingsVersion: number
  patterns: Pattern[]
  error: string | null
}

/** Scans daily or weekly bars for ADX shoes whenever they or the detection settings change. */
export function usePatterns(
  candles: Candle[],
  symbol: string,
  timeframe: string,
  enabled: boolean,
  settingsVersion: number,
  direction: ShoeDirection = 'forward',
) {
  const [scan, setScan] = useState<Scan | null>(null)
  const active = enabled && isShoeTimeframe(timeframe) && candles.length > 0 && symbol !== ''

  useEffect(() => {
    if (!active) return
    let stale = false
    const finish = (patterns: Pattern[], error: string | null) =>
      !stale && setScan({ candles, settingsVersion, patterns, error })
    const timer = window.setTimeout(() => {
      patternApi
        .scan(symbol, timeframe, candles, direction)
        .then((result) => finish(result.patterns, null))
        .catch((err: Error) => finish(NO_PATTERNS, err.message))
    }, SCAN_DELAY_MS)
    return () => {
      stale = true
      window.clearTimeout(timer)
    }
  }, [active, candles, symbol, timeframe, settingsVersion, direction])

  // Boxes from other bars would be in the wrong place, so only a scan of exactly these is shown.
  const current = active && scan?.candles === candles && scan.settingsVersion === settingsVersion ? scan : null

  const relabel = useCallback((pattern: Pattern, label: PatternLabel | null, exampleId: number | null) => {
    setScan(
      (s) =>
        s && {
          ...s,
          patterns: s.patterns.map((p) =>
            p.primary_peak === pattern.primary_peak && p.symbol === pattern.symbol && p.timeframe === pattern.timeframe
              ? { ...p, label, example_id: exampleId }
              : p,
          ),
        },
    )
  }, [])

  /** Store a verdict; giving the same one again takes it back. */
  const judge = useCallback(
    async (pattern: Pattern, label: PatternLabel) => {
      if (pattern.label === label && pattern.example_id !== null) {
        await patternApi.forget(pattern.example_id)
        relabel(pattern, null, null)
      } else {
        const saved = await patternApi.judge(pattern, label)
        relabel(pattern, saved.label, saved.id)
      }
    },
    [relabel],
  )

  return useMemo(
    () => ({
      patterns: current?.patterns ?? NO_PATTERNS,
      error: current?.error ?? null,
      scanning: active && !current,
      judge,
    }),
    [current, active, judge],
  )
}
