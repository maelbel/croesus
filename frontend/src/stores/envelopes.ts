import { defineStore } from 'pinia'
import { api } from '../api/client'
import { createCrudStore } from '../composables/useCrudStore'
import type { Envelope, EnvelopeCreate, EnvelopeUpdate, Transaction } from '../api/types'

export const useEnvelopesStore = defineStore('envelopes', () => {
  const { items: envelopes, loading, fetchAll, create, update, remove } = createCrudStore<
    Envelope,
    EnvelopeCreate,
    EnvelopeUpdate
  >('/envelopes')

  /** This month's transactions in an envelope's categories: what filled it. */
  function fetchTransactions(id: number) {
    return api.get<Transaction[]>(`/envelopes/${id}/transactions`)
  }

  /** What an envelope spent each of the last `months` months, oldest first. */
  function fetchHistory(id: number, months = 3) {
    return api.get<{ month: string; spent: string }[]>(`/envelopes/${id}/history?months=${months}`)
  }

  return { envelopes, loading, fetchAll, create, update, remove, fetchTransactions, fetchHistory }
})
