import { computed, ref } from 'vue'
import type { RuleCreate, Transaction } from '../api/types'
import { suggestRuleText } from '../lib/rules'
import { useAssistantStore } from '../stores/assistant'
import { useCashflowStore } from '../stores/cashflow'
import { useCategoriesStore } from '../stores/categories'

export interface RuleOffer {
  /** Where the category comes from: the Assistant's proposal, or the user's own pick. */
  source: 'assistant' | 'manual'
  transactionId: number
  categoryId: number
  /** The text the rule would look for in labels. */
  text: string
}

/** The rule an offer makes: label contains its text → its category, on any account and amount. */
function containsRule(offer: RuleOffer): RuleCreate {
  return {
    label_operator: 'contains',
    label_value: offer.text,
    category_id: offer.categoryId,
    payee_id: null,
    contribution_account_id: null,
    repayment_liability_id: null,
    amount_min: null,
    amount_max: null,
    account_id: null,
    enabled: true,
  }
}

/** "Make it a rule?" for the transaction open in the panel, offered when:
 * - the Assistant proposes a category for it while it's uncategorized, or
 * - the user just picked a category by hand for an uncategorized transaction no rule matches.
 * Picking the category always goes through `pick`, so the second case can be noticed. */
export function useRuleOffer(transaction: () => Transaction | null) {
  const assistant = useAssistantStore()
  const cashflowStore = useCashflowStore()
  const categoriesStore = useCategoriesStore()

  // The user's own pick, for the transaction it was made on.
  const picked = ref<{ transactionId: number; categoryId: number } | null>(null)

  const offer = computed<RuleOffer | null>(() => {
    const tx = transaction()
    if (!tx) return null
    const text = suggestRuleText(tx.label_clean)
    const proposal = tx.category_id === null ? assistant.categorySuggestions[tx.id] : undefined
    if (proposal) {
      const proposed = proposal.rule_contains ?? text
      return proposed ? { source: 'assistant', transactionId: tx.id, categoryId: proposal.category_id, text: proposed } : null
    }
    if (picked.value?.transactionId === tx.id && tx.category_id === picked.value.categoryId && text) {
      return { source: 'manual', transactionId: tx.id, categoryId: picked.value.categoryId, text }
    }
    return null
  })

  /** Set the category by hand; offer a rule when it was uncategorized and no rule matches it. */
  async function pick(categoryId: number | null) {
    const tx = transaction()
    if (!tx) return
    const wasUncategorized = tx.category_id === null
    picked.value = null
    await cashflowStore.categorize([tx.id], categoryId)
    if (!wasUncategorized || categoryId === null) return
    const match = await categoriesStore.testLabel(tx.label_clean, tx.amount, tx.account_id)
    if (match.category_id === null) picked.value = { transactionId: tx.id, categoryId }
  }

  /** Keep the category for this transaction only. */
  async function justThisOne() {
    const current = offer.value
    if (!current) return
    if (current.source === 'assistant') {
      await cashflowStore.categorize([current.transactionId], current.categoryId)
      assistant.forgetCategorySuggestion(current.transactionId)
      assistant.confirmed('category')
    }
    picked.value = null
  }

  /** Create the rule (tried after the others) and apply it to past transactions. Returns how many
   * transactions the rules then changed. */
  async function createRule(): Promise<number> {
    const current = offer.value
    if (!current) return 0
    if (current.source === 'assistant') await cashflowStore.categorize([current.transactionId], current.categoryId)
    await categoriesStore.createRule(containsRule(current))
    const changed = await categoriesStore.applyRules()
    await cashflowStore.refreshAfterCategorizing()
    if (current.source === 'assistant') {
      assistant.forgetCategorySuggestion(current.transactionId)
      assistant.confirmed('category')
      assistant.confirmed('rule')
    }
    picked.value = null
    return changed
  }

  /** How many past transactions the offered rule would also sort (the one it's made from left out). */
  function preview(current: RuleOffer): Promise<number> {
    return categoriesStore.previewRule(containsRule(current), current.transactionId)
  }

  return { offer, pick, justThisOne, createRule, preview }
}
