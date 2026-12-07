import { onScopeDispose, ref, watch, type Ref } from 'vue'
import type { RuleTestResult } from '../api/types'

export interface LabelTester {
  label: Ref<string>
  /** What the rules would do with `label`; null while it's empty or couldn't be tested. */
  result: Ref<RuleTestResult | null>
  /** Test the current label again now, e.g. after the rules changed. */
  retest: () => Promise<void>
}

/** Tests a bank label against the rules as it's typed: once typing pauses for `delay` ms, and
 * only the latest answer is kept when an older request comes back late. */
export function useLabelTester(test: (label: string) => Promise<RuleTestResult>, delay = 250): LabelTester {
  const label = ref('')
  const result = ref<RuleTestResult | null>(null)
  let timer: ReturnType<typeof setTimeout> | undefined
  let latest = 0

  async function retest() {
    clearTimeout(timer)
    const request = ++latest
    const text = label.value.trim()
    const answer = text ? await test(text).catch(() => null) : null
    if (request === latest) result.value = answer
  }

  watch(label, () => {
    clearTimeout(timer)
    timer = setTimeout(retest, delay)
  })
  onScopeDispose(() => clearTimeout(timer))

  return { label, result, retest }
}
