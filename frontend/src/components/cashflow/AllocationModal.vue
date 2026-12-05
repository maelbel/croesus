<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Transaction } from '../../api/types'
import { useAccountsStore } from '../../stores/accounts'
import { useLiabilitiesStore } from '../../stores/liabilities'
import { useCashflowStore } from '../../stores/cashflow'
import { isCashAccount } from '../../lib/cashflow'
import { errorMessage } from '../../lib/errors'

// Say where a debit went: into one of your investment accounts (a contribution, never spending)
// or to a loan (a repayment, which lowers its balance).
export type AllocationKind = 'contribution' | 'repayment'

const props = defineProps<{ transaction: Transaction | null; kind: AllocationKind }>()
const emit = defineEmits<{ close: [] }>()

const { t } = useI18n()
const toast = useToast()
const accountsStore = useAccountsStore()
const liabilitiesStore = useLiabilitiesStore()
const cashflowStore = useCashflowStore()

const target = ref<number | undefined>(undefined)
const saving = ref(false)

const options = computed(() =>
  props.kind === 'contribution'
    ? accountsStore.accounts.filter((a) => !isCashAccount(a.type)).map((a) => ({ label: a.name, value: a.id }))
    : liabilitiesStore.liabilities.map((l) => ({ label: l.name, value: l.id })),
)

watch(
  () => props.transaction,
  () => (target.value = undefined),
)

async function save() {
  if (!props.transaction || target.value === undefined) return
  saving.value = true
  try {
    if (props.kind === 'contribution') await cashflowStore.setContribution(props.transaction, target.value)
    else await cashflowStore.setRepayment(props.transaction, target.value)
    emit('close')
  } catch (error) {
    toast.add({ title: t('allocations.saveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <UModal
    :open="transaction !== null"
    :title="kind === 'contribution' ? t('allocations.contributionTitle') : t('allocations.repaymentTitle')"
    :description="kind === 'contribution' ? t('allocations.contributionDescription') : t('allocations.repaymentDescription')"
    @update:open="!$event && emit('close')"
  >
    <template #body>
      <p v-if="!options.length" class="text-sm text-muted">
        {{ kind === 'contribution' ? t('allocations.noInvestmentAccount') : t('allocations.noLoan') }}
      </p>
      <form v-else class="flex gap-2" @submit.prevent="save">
        <USelectMenu v-model="target" :items="options" value-key="value" :placeholder="t('allocations.pick')" class="flex-1" />
        <UButton type="submit" :loading="saving" :disabled="target === undefined">{{ t('common.save') }}</UButton>
      </form>
    </template>
  </UModal>
</template>
