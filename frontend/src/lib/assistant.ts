import type {
  AssistantConversation,
  AssistantMessage,
  AssistantProposal,
  AssistantProvider,
  AssistantSettings,
  AssistantToolUse,
} from '../api/types'
import { i18n } from '../i18n'
import { formatCurrency, formatDayMonth, formatMonth, intlLocale } from './format'

const t = (key: string, values: Record<string, unknown> = {}) => i18n.global.t(key, values)
const tc = (key: string, count: number, values: Record<string, unknown> = {}) =>
  i18n.global.t(key, { count, ...values }, count)

/** The server's timestamps are UTC without a zone: read them as such. */
export function parseServerTime(value: string): Date {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : `${value}Z`)
}

function localDay(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

const DAY_MS = 24 * 60 * 60 * 1000

export type ConversationGroupKey = 'today' | 'lastWeek' | 'earlier'

export interface ConversationListItem {
  conversation: AssistantConversation
  /** "2 questions · 15:58" today, the day otherwise ("Wed 29 Oct"). */
  meta: string
}

export interface ConversationGroup {
  key: ConversationGroupKey
  label: string
  items: ConversationListItem[]
}

/** Conversations by when they were last used, newest first, as in the list on the left. */
export function groupConversations(conversations: AssistantConversation[], now: Date = new Date()): ConversationGroup[] {
  const today = localDay(now)
  const time = new Intl.DateTimeFormat(intlLocale(), { hour: 'numeric', minute: '2-digit' })
  const day = new Intl.DateTimeFormat(intlLocale(), { weekday: 'short', day: 'numeric', month: 'short' })
  const groups: Record<ConversationGroupKey, ConversationListItem[]> = { today: [], lastWeek: [], earlier: [] }
  const sorted = [...conversations].sort((a, b) => b.updated_at.localeCompare(a.updated_at))
  for (const conversation of sorted) {
    const used = parseServerTime(conversation.updated_at)
    if (localDay(used) === today) {
      const questions = tc('assistant.questionCount', conversation.question_count)
      groups.today.push({ conversation, meta: `${questions} · ${time.format(used)}` })
    } else {
      const key: ConversationGroupKey = now.getTime() - used.getTime() < 7 * DAY_MS ? 'lastWeek' : 'earlier'
      groups[key].push({ conversation, meta: day.format(used) })
    }
  }
  return (['today', 'lastWeek', 'earlier'] as const)
    .filter((key) => groups[key].length > 0)
    .map((key) => ({ key, label: t(`assistant.group.${key}`), items: groups[key] }))
}

/** Where a figure comes from, as the chip under an answer shows it:
 * "spending_by_category · Food › Restaurants · 1 Sep – 3 Nov". `subject` replaces the server's
 * (e.g. a category's translated name). */
export function toolChip(tool: AssistantToolUse, subject: string | null = tool.subject): string {
  const parts = [tool.name]
  if (subject) parts.push(subject)
  if (tool.period_from && tool.period_to) {
    parts.push(
      tool.period_from === tool.period_to
        ? formatDayMonth(tool.period_from)
        : `${formatDayMonth(tool.period_from)} – ${formatDayMonth(tool.period_to)}`,
    )
  }
  return parts.join(' · ')
}

export const PROVIDERS: AssistantProvider[] = ['ollama', 'openai_compatible', 'anthropic']

/** What each provider starts with when picked in the settings (the design's examples). */
export const PROVIDER_DEFAULTS: Record<AssistantProvider, { baseUrl: string; model: string }> = {
  ollama: { baseUrl: 'http://ollama:11434', model: 'llama3.1:8b' },
  openai_compatible: { baseUrl: 'https://api.mistral.ai/v1', model: 'mistral-small-latest' },
  anthropic: { baseUrl: '', model: 'claude-haiku-5-5' },
}

export function providerName(provider: AssistantProvider): string {
  return t(`assistant.provider.${provider}.short`)
}

/** "Ollama · llama3.1:8b · on this server" */
export function providerLine(settings: Pick<AssistantSettings, 'provider' | 'model' | 'is_cloud'>): string {
  return [providerName(settings.provider), settings.model, t(settings.is_cloud ? 'assistant.cloud' : 'assistant.onThisServer')].join(' · ')
}

/** "Burger Lab (31 Oct, €18.90) is still uncategorized and looks like Food › Restaurants.
 * It would bring October to €164.90." */
export function proposalText(proposal: AssistantProposal, category: string = proposal.category): string {
  return t('assistant.proposal.category', {
    payee: proposal.payee,
    date: formatDayMonth(proposal.date),
    amount: formatCurrency(proposal.amount.replace(/^-/, ''), proposal.currency),
    category,
    month: formatMonth(proposal.month),
    total: formatCurrency(proposal.month_spent_after, proposal.currency),
  })
}

/** A message in the shape Nuxt UI's chat components expect (the AI SDK's), with the stored one
 * kept alongside so an answer can still show its sources and proposals. */
export interface ChatThreadMessage {
  id: string
  role: 'user' | 'assistant'
  parts: { type: 'text'; text: string }[]
  source: AssistantMessage | null
}

/** The conversation for the chat components, the question still waiting for its answer last. */
export function chatThread(messages: AssistantMessage[], pending: string | null = null): ChatThreadMessage[] {
  const thread: ChatThreadMessage[] = messages.map((message) => ({
    id: String(message.id),
    role: message.role,
    parts: [{ type: 'text', text: message.content }],
    source: message,
  }))
  if (pending !== null) thread.push({ id: 'pending', role: 'user', parts: [{ type: 'text', text: pending }], source: null })
  return thread
}
