<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { TableColumn, TableRow } from '@nuxt/ui'
import { ASSET_CLASSES, assetClassLabel, type Account, type Asset, type AssetCreate, type AssetUpdate } from '../../api/types'
import { useAssetsStore } from '../../stores/assets'
import { useCrudForm } from '../../composables/useCrudForm'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { deltaColorClass, formatCurrency, formatDate, formatSignedCurrency } from '../../lib/format'
import { hasLivePrice } from '../../lib/accounts'
import { canImportBrokerFiles } from '../../lib/positionImport'
import { importPage } from '../../lib/importHub'
import { canChange } from '../../lib/sharing'
import EllipsisMenu from '../EllipsisMenu.vue'
import PositionImportsList from './positionImport/PositionImportsList.vue'
import DerivedHoldingsModal from './DerivedHoldingsModal.vue'
import { useConfirm } from '../../composables/useConfirm'
import { errorMessage } from '../../lib/errors'
import { useDerivedHoldingsStore } from '../../stores/derivedHoldings'

// An account's holdings, edited at the end of its details (closed by default): add, edit, remove,
// refresh prices, and for an investment account, import them from a broker's file (with that
// account's past imports), or compute them from its operations ledger. While they're computed, only
// a holding's name, symbol, ISIN and class can be edited. The value they give the account is
// summarized above, as the artboard draws it.
const props = defineProps<{ account: Account }>()

const { t } = useI18n()
const toast = useToast()
const assetsStore = useAssetsStore()

const open = ref(false)
const derivedStore = useDerivedHoldingsStore()
const confirm = useConfirm()
/** Holdings computed from the account's operations: their quantity, cost and existence are the ledger's. */
const derived = computed(() => props.account.holdings_from_operations)
/** Another member's shared account (#206) is only read: no form, menu, import or price refresh. */
const editable = computed(() => canChange(props.account))
const reviewing = ref(false)

async function stopDeriving() {
  if (!(await confirm(t('derivedHoldings.disableConfirm'), { confirmLabel: t('derivedHoldings.disable') }))) return
  try {
    await derivedStore.disable(props.account.id)
  } catch (error) {
    toast.add({ title: t('derivedHoldings.disableFailed'), description: errorMessage(error), color: 'rust' })
  }
}
const assets = computed(() => assetsStore.forAccount(props.account.id))

const costBasis = (asset: Asset) => Number(asset.quantity) * Number(asset.unit_cost)
/** Where the price shown comes from: the market, a broker's positions file, or the cost. */
function priceTooltip(asset: Asset): string {
  if (asset.price_updated_at) return t('accountDetail.livePriceAsOf', { date: formatDate(asset.price_updated_at) })
  return asset.current_price !== null ? t('accountDetail.filePrice') : t('accountDetail.noLivePriceYet')
}
/** The live price once fetched (or a broker file's until then), else the cost price. */
const currentPrice = (asset: Asset) => (asset.current_price !== null ? Number(asset.current_price) : Number(asset.unit_cost))
const marketValue = (asset: Asset) => Number(asset.quantity) * currentPrice(asset)
const unrealizedGain = (asset: Asset) => (asset.current_price !== null ? marketValue(asset) - costBasis(asset) : null)

const totalMarketValue = computed(() => assets.value.reduce((sum, asset) => sum + marketValue(asset), 0))
const weightPct = (asset: Asset) => (totalMarketValue.value > 0 ? marketValue(asset) / totalMarketValue.value : 0)
const totalUnrealizedGain = computed(() => {
  const priced = assets.value.filter((asset) => asset.current_price !== null)
  return priced.length ? priced.reduce((sum, asset) => sum + (unrealizedGain(asset) ?? 0), 0) : null
})
// Biggest holdings first.
const sortedAssets = computed(() => [...assets.value].sort((a, b) => marketValue(b) - marketValue(a)))

const assetClassOptions = computed(() => ASSET_CLASSES.map((value) => ({ label: assetClassLabel(value), value })))

type AssetFormValues = Omit<AssetCreate, 'account_id'>
const form = useCrudForm<Asset, AssetFormValues, AssetUpdate>({
  entityKey: 'holding',
  createDefaults: () => ({ name: '', symbol: null, isin: null, asset_class: 'stock', quantity: '', unit_cost: '' }),
  toFormValues: (asset) => ({
    name: asset.name,
    symbol: asset.symbol,
    isin: asset.isin,
    asset_class: asset.asset_class,
    quantity: asset.quantity,
    unit_cost: asset.unit_cost,
  }),
  create: (payload) => assetsStore.create({ ...payload, isin: payload.isin || null, account_id: props.account.id }),
  update: (id, payload) => assetsStore.update(id, { ...payload, isin: payload.isin || null }),
})
watch(() => props.account.id, () => form.openCreate())

const remove = useDeleteAction('holding')
function menu(asset: Asset) {
  const edit = { label: t('common.edit'), icon: 'i-lucide-pencil', onSelect: () => form.openEdit(asset) }
  if (derived.value) return [edit]
  return [
    edit,
    {
      label: t('common.remove'),
      icon: 'i-lucide-trash-2',
      color: 'rust' as const,
      onSelect: () => remove(t('accountDetail.removeHoldingConfirm', { name: asset.name }), () => assetsStore.remove(asset.id)),
    },
  ]
}

async function refreshPrices() {
  const result = await assetsStore.refreshPrices()
  if (result.failed.length > 0) {
    toast.add({
      title: t('accountDetail.refreshFailedTitle', { symbols: result.failed.join(', ') }),
      description: result.updated.length > 0 ? t('accountDetail.refreshFailedOthersUpdated', result.updated.length) : undefined,
      color: 'rust',
    })
  } else if (result.updated.length > 0) {
    toast.add({ title: t('accountDetail.refreshSuccessTitle', result.updated.length), color: 'primary' })
  }
}

const columns = computed<TableColumn<Asset>[]>(() => [
  { accessorKey: 'name', header: t('accountDetail.columnHolding'), footer: '' },
  { accessorKey: 'quantity', header: t('accountDetail.columnQty'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
  { id: 'price', header: t('accountDetail.columnPrice'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
  { id: 'marketValue', header: t('accountDetail.columnValue'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } }, footer: '' },
  { id: 'actions', header: '', meta: { class: { td: 'text-right whitespace-nowrap' } } },
])
</script>

<template>
  <section class="border-t border-default pt-4">
    <button
      type="button"
      class="flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 text-left"
      :aria-expanded="open"
      @click="open = !open"
    >
      <span class="text-[15px] font-extrabold">{{ t('accounts.holdingsTitle', { count: assets.length }, assets.length) }}</span>
      <UIcon name="i-lucide-chevron-down" class="size-4 text-muted transition-transform" :class="open ? 'rotate-180' : ''" aria-hidden="true" />
    </button>

    <div v-if="open" class="flex flex-col gap-3.5 pt-2">
      <div v-if="editable && canImportBrokerFiles(account) && derived" class="flex flex-wrap items-center justify-between gap-2" data-derived>
        <p class="text-[13px] text-muted">{{ t('derivedHoldings.onHint') }}</p>
        <UButton variant="outline" color="neutral" icon="i-lucide-unlink" class="min-h-11 rounded-full px-4 font-bold" :loading="derivedStore.busy" @click="stopDeriving">
          {{ t('derivedHoldings.disable') }}
        </UButton>
      </div>
      <template v-else-if="editable && canImportBrokerFiles(account)">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <p class="text-[13px] text-muted">{{ t('positionImport.entryHint') }}</p>
          <UButton
            :to="importPage({ account: account.id, kind: 'positions' })"
            variant="outline"
            color="neutral"
            icon="i-lucide-file-up"
            class="min-h-11 rounded-full px-4 font-bold"
          >
            {{ t('positionImport.entry') }}
          </UButton>
        </div>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <p class="text-[13px] text-muted">{{ t('derivedHoldings.entryHint') }}</p>
          <UButton variant="outline" color="neutral" icon="i-lucide-calculator" class="min-h-11 rounded-full px-4 font-bold" @click="reviewing = true">
            {{ t('derivedHoldings.entry') }}
          </UButton>
        </div>
        <DerivedHoldingsModal :account="account" :open="reviewing" @close="reviewing = false" />
      </template>
      <UForm v-if="editable && (!derived || form.state.isEditing)" class="neu-inset flex flex-wrap items-end gap-3 p-4" @submit="form.submit()">
        <UFormField :label="t('accountDetail.fieldHoldingName')">
          <UInput v-model="form.state.form.name" :placeholder="t('accountDetail.fieldHoldingNamePlaceholder')" />
        </UFormField>
        <UFormField class="w-32">
          <template #label>
            <span class="inline-flex items-center gap-1">
              {{ t('accountDetail.fieldSymbol') }}
              <UTooltip :text="t('accountDetail.fieldSymbolTooltip')">
                <UIcon name="i-lucide-info" class="text-muted" />
              </UTooltip>
            </span>
          </template>
          <UInput v-model="form.state.form.symbol" :placeholder="t('accountDetail.fieldSymbolPlaceholder')" class="w-full" />
        </UFormField>
        <UFormField :label="t('accountDetail.fieldIsin')" class="w-40">
          <UInput v-model="form.state.form.isin" :placeholder="t('accountDetail.fieldIsinPlaceholder')" class="w-full font-mono" />
        </UFormField>
        <UFormField :label="t('accountDetail.fieldClass')">
          <USelect v-model="form.state.form.asset_class" :items="assetClassOptions" class="w-36" />
        </UFormField>
        <UFormField :label="t('accountDetail.fieldQuantity')">
          <UInput v-model="form.state.form.quantity" :disabled="derived" type="number" :placeholder="t('accountDetail.fieldQuantityPlaceholder')" class="w-24" />
        </UFormField>
        <UFormField :label="t('accountDetail.fieldUnitCost')">
          <UInput v-model="form.state.form.unit_cost" :disabled="derived" type="number" :placeholder="t('accountDetail.fieldUnitCostPlaceholder')" class="w-28" />
        </UFormField>
        <UButton type="submit" :loading="form.state.submitting">{{ form.state.isEditing ? t('common.save') : t('common.add') }}</UButton>
        <UButton v-if="form.state.isEditing" variant="ghost" color="neutral" @click="form.openCreate()">{{ t('common.cancel') }}</UButton>
      </UForm>

      <div v-if="assets.length" class="overflow-x-auto">
        <UTable :data="sortedAssets" :columns="columns">
          <template #name-cell="{ row }: { row: TableRow<Asset> }">
            <div class="flex flex-col gap-0.5">
              <span class="text-[15px] font-semibold whitespace-nowrap">{{ row.original.name }}</span>
              <span class="text-sm text-muted">
                {{ assetClassLabel(row.original.asset_class) }}<template v-if="row.original.symbol"> · {{ row.original.symbol }}</template>
              </span>
              <span v-if="assets.length > 1" class="text-xs text-muted">{{ t('accountDetail.weightPct', { pct: Math.round(weightPct(row.original) * 100) }) }}</span>
            </div>
          </template>
          <template #name-footer>
            <span class="text-sm text-muted">
              {{ t('accountDetail.holdingsFooter', assets.length) }}
              <template v-if="totalUnrealizedGain !== null">
                · <span :class="deltaColorClass(totalUnrealizedGain)">{{ formatSignedCurrency(totalUnrealizedGain, account.currency) }}</span>
                {{ t('accountDetail.unrealizedSuffix') }}
              </template>
            </span>
          </template>
          <template #quantity-cell="{ row }: { row: TableRow<Asset> }">
            <span class="text-sm whitespace-nowrap text-muted">{{ row.original.quantity }}</span>
          </template>
          <template #price-cell="{ row }: { row: TableRow<Asset> }">
            <UTooltip :text="priceTooltip(row.original)">
              <span class="inline-flex items-center gap-1 text-sm whitespace-nowrap text-muted">
                {{ formatCurrency(currentPrice(row.original), account.currency) }}
                <UIcon v-if="hasLivePrice(row.original)" name="i-lucide-radio" class="text-primary" />
              </span>
            </UTooltip>
          </template>
          <template #marketValue-cell="{ row }: { row: TableRow<Asset> }">
            <div class="text-[15px] font-semibold">{{ formatCurrency(marketValue(row.original), account.currency) }}</div>
            <div v-if="unrealizedGain(row.original) !== null" class="text-xs" :class="deltaColorClass(unrealizedGain(row.original))">
              {{ formatSignedCurrency(unrealizedGain(row.original) ?? 0, account.currency) }}
            </div>
          </template>
          <template #marketValue-footer>
            <span class="text-sm font-semibold whitespace-nowrap">{{ formatCurrency(totalMarketValue, account.currency) }}</span>
          </template>
          <template #actions-header>
            <div v-if="editable && assets.some((asset) => asset.symbol)" class="flex justify-end">
              <UButton
                variant="ghost"
                color="neutral"
                size="xs"
                icon="i-lucide-refresh-cw"
                :loading="assetsStore.refreshingPrices"
                :disabled="assetsStore.refreshingPrices"
                @click="refreshPrices"
              >
                {{ assetsStore.refreshingPrices ? t('accountDetail.refreshing') : t('accountDetail.refresh') }}
              </UButton>
            </div>
          </template>
          <template #actions-cell="{ row }: { row: TableRow<Asset> }">
            <EllipsisMenu v-if="editable" :items="menu(row.original)" size="xs" />
          </template>
        </UTable>
      </div>
      <p v-else class="text-sm text-muted">{{ t('accountDetail.emptyHoldingsDescription') }}</p>

      <PositionImportsList v-if="editable && canImportBrokerFiles(account) && !derived" :account="account" />
    </div>
  </section>
</template>
