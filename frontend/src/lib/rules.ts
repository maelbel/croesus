/** A rule text suggested from a bank label: its first words, without dates, card numbers and
 * other tokens containing digits, which change from one transaction to the next. */
export function suggestRuleText(label: string, maxWords = 3): string {
  const words = label
    .trim()
    .split(/\s+/)
    .filter((word) => word && !/\d/.test(word))
  return words.slice(0, maxWords).join(' ')
}

/** Bank labels to try in the rule tester: distinct ones, uncategorized first (those a rule could
 * still sort), then the most recent, keeping the newest-first order of `transactions`. */
export function sampleLabels(
  transactions: { label: string; category_id: number | null }[],
  count = 3,
): string[] {
  const ordered = [...transactions.filter((t) => t.category_id === null), ...transactions.filter((t) => t.category_id !== null)]
  return [...new Set(ordered.map((t) => t.label.trim()).filter(Boolean))].slice(0, count)
}
