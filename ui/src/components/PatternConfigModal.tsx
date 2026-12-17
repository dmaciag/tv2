import { useEffect, useState, type FormEvent } from 'react'
import { patternApi } from '../api/patternApi'
import type { PatternConfig, PatternSettingField, PatternSettings } from '../types/pattern'
import { Modal } from './Modal'
import './PatternConfigModal.css'

const GROUPS: Record<string, string> = {
  minimums: 'Minimum scores',
  weights: 'Scoring weights',
  geometry: 'Size and end',
  climb: 'Sharp climb',
  top: 'Rounded top',
  hold: 'Stays up, above −DI',
  plateau: 'Plateau',
  smoothness: 'ADX smoothness (value that scores 0)',
  directional: '+DI and −DI',
  reference: 'Reference match',
  scan: 'Overlapping patterns',
}

const fieldId = (f: PatternSettingField) => `pattern-${f.group}-${f.key}`

interface Props {
  onSaved: () => void
  onClose: () => void
}

export function PatternConfigModal({ onSaved, onClose }: Props) {
  const [settings, setSettings] = useState<PatternSettings | null>(null)
  // Numbers are kept as typed until saved, so a half-typed one isn't rewritten.
  const [draft, setDraft] = useState<Record<string, string | boolean>>({})
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    patternApi
      .getSettings()
      .then((loaded) => {
        setSettings(loaded)
        setDraft(
          Object.fromEntries(
            loaded.fields.map((f) => {
              const value = loaded.values[f.group][f.key]
              return [fieldId(f), typeof value === 'boolean' ? value : String(value)]
            }),
          ),
        )
      })
      .catch((err: Error) => setError(err.message))
  }, [])

  function resetToDefaults() {
    if (!settings) return
    setDraft(
      Object.fromEntries(
        settings.fields.map((f) => [fieldId(f), typeof f.default === 'boolean' ? f.default : String(f.default)]),
      ),
    )
  }

  function save(e: FormEvent) {
    e.preventDefault()
    if (!settings) return
    const config: PatternConfig = {}
    for (const f of settings.fields) {
      const value = draft[fieldId(f)]
      config[f.group] = { ...config[f.group], [f.key]: typeof value === 'boolean' ? value : Number(value) }
    }
    setSaving(true)
    setError(null)
    patternApi
      .saveSettings(config)
      .then(() => {
        onSaved()
        onClose()
      })
      .catch((err: Error) => {
        setError(err.message)
        setSaving(false)
      })
  }

  const groups = [...new Set(settings?.fields.map((f) => f.group))]

  return (
    <Modal label="Pattern detection settings" onClose={onClose}>
      <form className="pattern-config" onSubmit={save}>
        <h2>Shoe detection</h2>
        <p>Heights are shares of the ADX peak's rise: 0 is the valley before it, 1 the peak. Scores run 0 to 100.</p>
        {groups.map((group) => (
          <fieldset key={group}>
            <legend>{GROUPS[group] ?? group}</legend>
            {settings!.fields
              .filter((f) => f.group === group)
              .map((f) => {
                const id = fieldId(f)
                const value = draft[id]
                return (
                  <label key={id} htmlFor={id}>
                    <span>{f.description}</span>
                    {typeof value === 'boolean' ? (
                      <input
                        id={id}
                        type="checkbox"
                        checked={value}
                        onChange={(e) => setDraft({ ...draft, [id]: e.target.checked })}
                      />
                    ) : (
                      <input
                        id={id}
                        type="number"
                        step={f.type === 'integer' ? 1 : 'any'}
                        min={f.minimum ?? undefined}
                        max={f.maximum ?? undefined}
                        required
                        value={value}
                        onChange={(e) => setDraft({ ...draft, [id]: e.target.value })}
                      />
                    )}
                  </label>
                )
              })}
          </fieldset>
        ))}
        {error && (
          <p className="pattern-config-error" role="alert">
            {settings ? 'Not saved' : 'Could not load the settings'}: {error}
          </p>
        )}
        <footer>
          <button type="button" onClick={resetToDefaults} disabled={!settings}>
            Reset to defaults
          </button>
          <button type="submit" disabled={!settings || saving}>
            {saving ? 'Saving…' : 'Save and rescan'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}
