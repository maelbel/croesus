import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { i18n } from '../src/i18n'
import {
  chatThread,
  groupConversations,
  parseServerTime,
  proposalText,
  providerLine,
  toolChip,
} from '../src/lib/assistant'
import { renderAnswer } from '../src/lib/markdown'
import { pulseEntries } from '../src/lib/pulse'
import { useAssistantStore } from '../src/stores/assistant'
import { useAppsStore } from '../src/stores/apps'
import type {
  AppInfo,
  AssistantConversation,
  AssistantConversationDetail,
  AssistantMessage,
  AssistantProposal,
  AssistantSettings,
  AssistantToolUse,
} from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
  vi.clearAllMocks()
})

const conversation = (id: number, updatedAt: string, questions = 1): AssistantConversation => ({
  id,
  title: `Conversation ${id}`,
  question_count: questions,
  created_at: updatedAt,
  updated_at: updatedAt,
})

const settings = (overrides: Partial<AssistantSettings> = {}): AssistantSettings => ({
  configured: true,
  provider: 'ollama',
  model: 'llama3.1:8b',
  base_url: 'http://ollama:11434',
  has_api_key: false,
  is_cloud: false,
  encryption_available: true,
  reads: { transactions: true, accounts: true, envelopes: true, liabilities: true, notes: false },
  extras: { category_suggestions: true, monthly_recap: true, payee_cleanup: false },
  ...overrides,
})

const assistantApp = (enabled: boolean): AppInfo => ({
  id: 'assistant',
  name: 'Assistant',
  icon: 'i-lucide-sparkles',
  route: '/assistant',
  order: 70,
  provides: ['assistant'],
  uses: [],
  can_hide: true,
  enabled,
})

describe('parseServerTime', () => {
  it('reads a timestamp without a zone as UTC', () => {
    expect(parseServerTime('2026-11-03T14:58:00').toISOString()).toBe('2026-11-03T14:58:00.000Z')
    expect(parseServerTime('2026-11-03T14:58:00Z').toISOString()).toBe('2026-11-03T14:58:00.000Z')
  })
})

describe('groupConversations', () => {
  it('groups by when they were last used, newest first, with the design’s meta lines', () => {
    const now = new Date(2026, 10, 3, 18, 0)
    // The server's naive UTC timestamp for a local time.
    const server = (date: Date) => date.toISOString().replace('Z', '')
    const groups = groupConversations(
      [
        conversation(1, server(new Date(2026, 10, 3, 15, 58)), 2),
        conversation(2, server(new Date(2026, 9, 29, 10, 0))),
        conversation(3, server(new Date(2026, 10, 3, 9, 12)), 1),
        conversation(4, '2026-09-01T10:00:00'),
      ],
      now,
    )
    expect(groups.map((g) => g.key)).toEqual(['today', 'lastWeek', 'earlier'])
    expect(groups[0].label).toBe('Today')
    expect(groups[0].items.map((i) => i.conversation.id)).toEqual([1, 3])
    expect(groups[0].items[0].meta).toMatch(/^2 questions · 3:58\sPM$/)
    expect(groups[0].items[1].meta).toMatch(/^1 question · /)
    expect(groups[1].items[0].conversation.id).toBe(2)
    expect(groups[2].items[0].conversation.id).toBe(4)
  })

  it('leaves out empty groups', () => {
    expect(groupConversations([])).toEqual([])
  })
})

describe('toolChip', () => {
  const tool = (overrides: Partial<AssistantToolUse> = {}): AssistantToolUse => ({
    name: 'spending_by_category',
    arguments: {},
    subject: 'Food › Restaurants',
    period_from: '2026-09-01',
    period_to: '2026-11-03',
    ...overrides,
  })

  it('names the tool, what it is about and the period', () => {
    expect(toolChip(tool())).toBe('spending_by_category · Food › Restaurants · Sep 1 – Nov 3')
  })

  it('shows one day once, and leaves out what it does not have', () => {
    expect(toolChip(tool({ subject: null, period_from: '2026-11-03', period_to: '2026-11-03' }))).toBe('spending_by_category · Nov 3')
    expect(toolChip(tool({ name: 'accounts', subject: null, period_from: null, period_to: null }))).toBe('accounts')
  })

  it('takes a better subject when given one (a translated category)', () => {
    expect(toolChip(tool({ subject: 'food › food.restaurants' }), 'Food › Restaurants')).toContain('· Food › Restaurants ·')
  })
})

describe('providerLine', () => {
  it('says where the model runs', () => {
    expect(providerLine(settings())).toBe('Ollama · llama3.1:8b · on this server')
    expect(providerLine(settings({ provider: 'anthropic', model: 'claude-haiku-5-5', is_cloud: true }))).toBe(
      'Anthropic · claude-haiku-5-5 · cloud',
    )
  })
})

describe('proposalText', () => {
  const proposal: AssistantProposal = {
    kind: 'category',
    transaction_id: 7,
    category_id: 3,
    category: 'food › food.restaurants',
    payee: 'Burger Lab',
    date: '2026-10-31',
    amount: '-18.90',
    currency: 'EUR',
    month: '2026-10-01',
    month_spent: '146.00',
    month_spent_after: '164.90',
  }

  it('words the proposal with the figures Croesus computed', () => {
    expect(proposalText(proposal, 'Food › Restaurants')).toBe(
      'Burger Lab (Oct 31, €18.90) is still uncategorized and looks like Food › Restaurants. It would bring October to €164.90.',
    )
  })
})

describe('renderAnswer', () => {
  it('formats paragraphs, bold, lists and tables', () => {
    const html = renderAnswer('**€486.30** across 16 transactions.\n\n- one\n- two\n\n| Month | Spent |\n| --- | ---: |\n| October | €146.00 |')
    expect(html).toContain('<strong>€486.30</strong>')
    expect(html).toContain('<li>one</li>')
    expect(html).toContain('<table>')
    expect(html).toContain('<td style="text-align:right">€146.00</td>')
  })

  it('never renders HTML, links or images from the model', () => {
    const html = renderAnswer('<img src=x onerror=alert(1)> [click](https://evil.example) ![x](https://evil.example/a.png) https://evil.example')
    expect(html).not.toContain('<img')
    expect(html).not.toContain('<a ')
    expect(html).toContain('&lt;img')
  })
})

describe('Pulse monthly recap', () => {
  const item = (ready: number) => ({
    id: 'monthly_recap:2026-10',
    app: 'assistant',
    kind: 'monthly_recap',
    level: 'hint' as const,
    params: { month: '2026-10-01', ready },
  })

  it('offers to write the recap, then to read it, on the Assistant page', () => {
    const [write] = pulseEntries([item(0)])
    expect(write.title).toBe('October in a few sentences')
    expect(write.action).toBe('Write recap')
    expect(write.to).toEqual({ name: 'assistant', query: { recap: '2026-10-01' } })
    const [read] = pulseEntries([item(1)])
    expect(read.title).toBe('Your October recap is ready')
    expect(read.action).toBe('Read recap')
  })
})

describe('assistant store', () => {
  it('is ready only when the app is on and a provider is saved', async () => {
    const store = useAssistantStore()
    expect(store.ready).toBe(false)
    useAppsStore().apps = [assistantApp(true)]
    store.settings = settings({ configured: false })
    expect(store.ready).toBe(false)
    store.settings = settings()
    expect(store.ready).toBe(true)
    expect(store.suggestsCategories).toBe(true)
    expect(store.cleansPayees).toBe(false)
  })

  it('does not load the settings while the app is off', async () => {
    useAppsStore().apps = [assistantApp(false)]
    await useAssistantStore().ensureSettings()
    expect(mockedApi.get).not.toHaveBeenCalled()
  })

  it('starts a conversation with the first question, then follows up in it', async () => {
    const store = useAssistantStore()
    const detail: AssistantConversationDetail = { ...conversation(5, '2026-11-03T10:00:00'), messages: [] }
    mockedApi.post.mockResolvedValueOnce(detail)
    mockedApi.get.mockResolvedValueOnce([conversation(5, '2026-11-03T10:00:00')])
    await store.ask('How much on restaurants?')
    expect(mockedApi.post).toHaveBeenCalledWith('/assistant/conversations', { message: 'How much on restaurants?' })
    expect(store.current?.id).toBe(5)

    mockedApi.post.mockResolvedValueOnce({})
    mockedApi.get.mockResolvedValueOnce(detail).mockResolvedValueOnce([conversation(5, '2026-11-03T10:05:00', 2)])
    await store.ask('And in September?')
    expect(mockedApi.post).toHaveBeenLastCalledWith('/assistant/conversations/5/messages', { message: 'And in September?' })
    expect(mockedApi.get).toHaveBeenCalledWith('/assistant/conversations/5')
  })

  it('saves a switch keeping the provider, its key and its acknowledgement', async () => {
    const store = useAssistantStore()
    store.settings = settings({ provider: 'anthropic', model: 'claude-haiku-5-5', base_url: null, is_cloud: true, has_api_key: true })
    mockedApi.put.mockResolvedValueOnce(store.settings)
    await store.saveSwitches({ reads: { ...store.settings.reads, notes: true } })
    expect(mockedApi.put).toHaveBeenCalledWith('/assistant/settings', {
      provider: 'anthropic',
      model: 'claude-haiku-5-5',
      base_url: null,
      api_key: null,
      reads: { transactions: true, accounts: true, envelopes: true, liabilities: true, notes: true },
      extras: { category_suggestions: true, monthly_recap: true, payee_cleanup: false },
      acknowledged_outbound: true,
    })
  })

  it('after an import, asks only for what the user switched on, and never fails the import', async () => {
    useAppsStore().apps = [assistantApp(true)]
    const store = useAssistantStore()
    store.settings = settings()
    mockedApi.post.mockRejectedValueOnce(new Error('model down'))
    await expect(store.afterImport()).resolves.toBeUndefined()
    expect(mockedApi.post).toHaveBeenCalledTimes(1)
    expect(mockedApi.post).toHaveBeenCalledWith('/assistant/suggestions/categories', { transaction_ids: null })
  })

  it('keeps a suggestion over a proposal opened later for the same transaction', () => {
    const store = useAssistantStore()
    store.categorySuggestions = { 7: { transaction_id: 7, category_id: 3, rule_contains: 'BURGER LAB' } }
    store.proposeCategory(7, 9)
    store.proposeCategory(8, 4)
    expect(store.categorySuggestions[7].category_id).toBe(3)
    expect(store.categorySuggestions[8]).toEqual({ transaction_id: 8, category_id: 4, rule_contains: null })
    store.forgetCategorySuggestion(7)
    expect(store.categorySuggestions[7]).toBeUndefined()
  })

  it('reports confirmed proposals without ever failing the user’s change', async () => {
    const store = useAssistantStore()
    store.confirmedThisMonth = 2
    mockedApi.post.mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error('offline'))
    await store.confirmed('rule')
    expect(mockedApi.post).toHaveBeenCalledWith('/assistant/proposals/confirmed', { kind: 'rule', count: 1 })
    expect(store.confirmedThisMonth).toBe(3)
    await expect(store.confirmed('category')).resolves.toBeUndefined()
  })
})

describe('chat thread', () => {
  const message = (id: number, role: 'user' | 'assistant', content: string): AssistantMessage => ({
    id,
    role,
    content,
    tools: [],
    proposals: [],
    created_at: '2026-12-08T10:00:00',
  })

  it('maps stored messages to the shape the chat components expect, keeping the original', () => {
    const answer = message(2, 'assistant', 'You spent **€410**.')
    const [question, reply] = chatThread([message(1, 'user', 'How much on transport?'), answer])
    expect(question).toEqual({ id: '1', role: 'user', parts: [{ type: 'text', text: 'How much on transport?' }], source: expect.any(Object) })
    expect(reply!.parts[0]!.text).toBe('You spent **€410**.')
    expect(reply!.source).toBe(answer)
  })

  it('adds the question still waiting for its answer last', () => {
    const thread = chatThread([message(1, 'user', 'Hi'), message(2, 'assistant', 'Hello')], 'And groceries?')
    expect(thread).toHaveLength(3)
    expect(thread.at(-1)).toEqual({ id: 'pending', role: 'user', parts: [{ type: 'text', text: 'And groceries?' }], source: null })
  })

  it('is empty without messages or a pending question', () => {
    expect(chatThread([])).toEqual([])
  })
})
