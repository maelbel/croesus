import type { Envelope } from '../api/types'

export type EnvelopeStatusKey = 'unfunded' | 'funded' | 'empty' | 'filling' | 'overspent'

export const ENVELOPE_STATUS_COLOR: Record<EnvelopeStatusKey, 'neutral' | 'primary' | 'rust'> = {
  unfunded: 'neutral',
  funded: 'primary',
  empty: 'neutral',
  filling: 'neutral',
  overspent: 'rust',
}

type Amounts = Pick<Envelope, 'target_amount' | 'current_amount'>

/** How full the envelope is, between 0 and 1 (an overspent envelope is empty, not negative). */
export function fillRatio({ target_amount, current_amount }: Amounts): number {
  const target = Number(target_amount)
  if (!target_amount || target === 0) return 0
  return Math.min(1, Math.max(0, Number(current_amount) / target))
}

/** A linked envelope below zero has spent more than its target this month. */
export function envelopeStatus(envelope: Amounts): EnvelopeStatusKey {
  const current = Number(envelope.current_amount)
  if (current < 0) return 'overspent'
  if (!envelope.target_amount || Number(envelope.target_amount) === 0) return 'unfunded'
  if (fillRatio(envelope) >= 1) return 'funded'
  if (current === 0) return 'empty'
  return 'filling'
}

/** The locale key of a status label, e.g. "envelopes.statusOverspent". */
export function envelopeStatusLabelKey(key: EnvelopeStatusKey): string {
  return `envelopes.status${key.charAt(0).toUpperCase()}${key.slice(1)}`
}

/** What to send for an envelope form: once categories fill the envelope, its amount is derived on
 * the server and must not be sent (the API refuses a typed amount for a linked envelope). */
export function envelopePayload<T extends { category_ids?: number[]; current_amount?: string }>(form: T): T {
  if (!form.category_ids?.length) return form
  const payload = { ...form }
  delete payload.current_amount
  return payload
}
