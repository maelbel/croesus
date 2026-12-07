import { ref, watch, type Ref } from 'vue'
import { api } from '../api/client'
import type { Transaction, Upcoming } from '../api/types'
import { addMonths, monthRange, monthTotals, transactionQueryString, type MonthTotals } from '../lib/cashflow'
import { useRecurringStore } from '../stores/recurring'

export interface AccountActivity {
  latest: Ref<Transaction[]>
  thisMonth: Ref<MonthTotals | null>
  lastMonth: Ref<MonthTotals | null>
  upcoming: Ref<Upcoming | null>
  /** The current month's first day (YYYY-MM-DD). */
  month: string
  reload: () => Promise<void>
}

const LATEST = 4
// The API's largest page: a month's transactions fit in it.
const MONTH_LIMIT = 1000

/** A cash account's activity for its details: its latest transactions, this month's and last
 * month's totals (as the Transactions tab counts them) and the next 30 days from Upcoming. Fetched
 * straight from the API, so the Transactions tab's own list isn't replaced. Only the latest
 * account's answers are kept when the selection changes quickly. */
export function useAccountActivity(accountId: Ref<number | null>): AccountActivity {
  const recurringStore = useRecurringStore()
  const now = new Date()
  const month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`

  const latest = ref<Transaction[]>([])
  const thisMonth = ref<MonthTotals | null>(null)
  const lastMonth = ref<MonthTotals | null>(null)
  const upcoming = ref<Upcoming | null>(null)
  let request = 0

  const transactions = (id: number, query: Parameters<typeof transactionQueryString>[0]) =>
    api.get<Transaction[]>(`/cashflow/transactions${transactionQueryString({ account_id: id, ...query })}`)

  async function reload() {
    const mine = ++request
    latest.value = []
    thisMonth.value = lastMonth.value = null
    upcoming.value = null
    const id = accountId.value
    if (id === null) return
    const [recent, current, previous, ahead] = await Promise.all([
      transactions(id, { limit: LATEST }),
      transactions(id, { ...monthRange(month), limit: MONTH_LIMIT }),
      transactions(id, { ...monthRange(addMonths(month, -1)), limit: MONTH_LIMIT }),
      recurringStore.fetchUpcoming(id).catch(() => null),
    ])
    if (mine !== request) return
    latest.value = recent
    thisMonth.value = monthTotals(current)
    lastMonth.value = monthTotals(previous)
    upcoming.value = ahead
  }

  watch(accountId, () => reload().catch(() => undefined), { immediate: true })

  return { latest, thisMonth, lastMonth, upcoming, month, reload }
}
