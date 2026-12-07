import { useI18n } from 'vue-i18n'
import type { Rule } from '../api/types'
import { categoryPath } from '../lib/categories'
import { formatCurrency } from '../lib/format'
import { useAccountsStore } from '../stores/accounts'
import { useCategoriesStore } from '../stores/categories'
import { useLiabilitiesStore } from '../stores/liabilities'
import { usePayeesStore } from '../stores/payees'

export interface RuleText {
  /** "Label contains", "Label starts with"… : the words before the rule's text. */
  when: (rule: Rule) => string
  /** Its amount and account conditions, " and amount is −€214.30 and on Compte courant"; '' without. */
  extra: (rule: Rule) => string
  /** What a match sets: "Food › Groceries", "payee Carrefour", a contribution or a repayment, joined. */
  outcome: (rule: Rule) => string
}

/** How a rule reads in Categories & rules: "Label contains SALAIRE and amount is positive → Income › Salary". */
export function useRuleText(): RuleText {
  const { t, te } = useI18n()
  const categoriesStore = useCategoriesStore()
  const payeesStore = usePayeesStore()
  const accountsStore = useAccountsStore()
  const liabilitiesStore = useLiabilitiesStore()

  const accountName = (id: number) => accountsStore.accounts.find((account) => account.id === id)?.name ?? '—'

  function when(rule: Rule): string {
    return t(`rules.operator_${rule.label_operator}`)
  }

  function amountCondition(rule: Rule): string | null {
    const { amount_min: min, amount_max: max } = rule
    if (min !== null && max !== null) {
      return min === max
        ? t('rules.amountIs', { amount: formatCurrency(min) })
        : t('rules.amountBetween', { min: formatCurrency(min), max: formatCurrency(max) })
    }
    if (min !== null) return t('rules.amountFrom', { amount: formatCurrency(min) })
    if (max !== null) return t('rules.amountUpTo', { amount: formatCurrency(max) })
    return null
  }

  function extra(rule: Rule): string {
    const parts = [amountCondition(rule), rule.account_id !== null ? t('rules.onAccount', { account: accountName(rule.account_id) }) : null]
    return parts.filter((part): part is string => part !== null).map((part) => t('rules.and', { condition: part })).join('')
  }

  function outcome(rule: Rule): string {
    const parts: string[] = []
    if (rule.category_id !== null) {
      const category = categoriesStore.byId.get(rule.category_id)
      parts.push(category ? categoryPath(category, categoriesStore.byId, t, te) : '—')
    }
    if (rule.payee_id !== null) parts.push(t('rules.setsPayee', { payee: payeesStore.byId.get(rule.payee_id)?.name ?? '—' }))
    if (rule.contribution_account_id !== null) parts.push(t('allocations.contributionTo', { name: accountName(rule.contribution_account_id) }))
    if (rule.repayment_liability_id !== null) {
      const name = liabilitiesStore.liabilities.find((liability) => liability.id === rule.repayment_liability_id)?.name ?? '—'
      parts.push(t('allocations.repaymentOf', { name }))
    }
    return parts.join(' · ')
  }

  return { when, extra, outcome }
}
