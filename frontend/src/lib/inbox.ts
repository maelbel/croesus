/** A rule text suggested from a bank label: its first words, without dates, card numbers and
 * other tokens containing digits, which change from one transaction to the next. */
export function suggestRuleText(label: string, maxWords = 3): string {
  const words = label
    .trim()
    .split(/\s+/)
    .filter((word) => word && !/\d/.test(word))
  return words.slice(0, maxWords).join(' ')
}

/** The next row to focus after the current one was categorized and removed from the list. */
export function nextIndex(current: number, remaining: number): number {
  if (remaining === 0) return 0
  return Math.min(current, remaining - 1)
}
