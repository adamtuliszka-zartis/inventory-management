<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <!-- Budget Card -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.budgetTitle') }}</h3>
        </div>
        <div class="budget-body">
          <div class="budget-amount">{{ currencySymbol }}{{ budget.toLocaleString() }}</div>
          <input
            type="range"
            class="budget-slider"
            v-model.number="budget"
            :min="0"
            :max="maxBudget || 1"
            :step="sliderStep"
          />
          <div class="budget-range-labels">
            <span>{{ currencySymbol }}0</span>
            <span>{{ currencySymbol }}{{ (maxBudget || 0).toLocaleString() }}</span>
          </div>
          <p class="budget-help">{{ t('restocking.budgetHelp') }}</p>
        </div>
      </div>

      <!-- Recommendations Card -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendationsTitle') }}</h3>
        </div>

        <p class="recommendations-help">{{ t('restocking.recommendationsHelp') }}</p>

        <!-- Summary stats -->
        <div class="summary-row">
          <div class="summary-stat">
            <div class="summary-label">{{ t('restocking.recommendedSpend') }}</div>
            <div class="summary-value">{{ currencySymbol }}{{ recommendedSpend.toLocaleString() }}</div>
          </div>
          <div class="summary-stat">
            <div class="summary-label">{{ t('restocking.remainingBudget') }}</div>
            <div class="summary-value" :class="{ 'value-positive': remainingBudget >= 0, 'value-negative': remainingBudget < 0 }">
              {{ currencySymbol }}{{ remainingBudget.toLocaleString() }}
            </div>
          </div>
          <div class="summary-stat">
            <div class="summary-label">{{ t('restocking.itemsSelected') }}</div>
            <div class="summary-value">{{ recommendations.length }}</div>
          </div>
          <div class="summary-stat">
            <div class="summary-label">{{ t('restocking.maxLeadTime') }}</div>
            <div class="summary-value">{{ maxLeadTime }} {{ t('restocking.days') }}</div>
          </div>
        </div>

        <!-- Empty states -->
        <div v-if="candidates.length === 0" class="empty-state">
          {{ t('restocking.noCandidates') }}
        </div>
        <div v-else-if="recommendations.length === 0" class="empty-state">
          {{ t('restocking.noRecommendations') }}
        </div>

        <!-- Recommendations table -->
        <div v-else class="table-container">
          <table class="restock-table">
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.itemName') }}</th>
                <th>{{ t('restocking.table.demandGap') }}</th>
                <th>{{ t('restocking.table.restockQty') }}</th>
                <th>{{ t('restocking.table.unitCost') }}</th>
                <th>{{ t('restocking.table.lineTotal') }}</th>
                <th>{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recommendations" :key="item.item_sku">
                <td><strong>{{ item.item_sku }}</strong></td>
                <td>{{ item.item_name }}</td>
                <td>{{ item.gap }}</td>
                <td><strong>{{ item.quantity }}</strong></td>
                <td>{{ currencySymbol }}{{ item.unit_cost.toLocaleString() }}</td>
                <td><strong>{{ currencySymbol }}{{ item.lineTotal.toLocaleString() }}</strong></td>
                <td>{{ item.lead_time_days }} {{ t('restocking.days') }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- Place Order -->
        <div class="order-actions">
          <div v-if="successMessage" class="success-message">{{ successMessage }}</div>
          <button
            class="place-order-btn"
            :disabled="recommendations.length === 0 || submitting"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placingOrder') : t('restocking.placeOrder') }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, watch } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency } = useI18n()

    const currencySymbol = computed(() => currentCurrency.value === 'JPY' ? '¥' : '$')

    const loading = ref(true)
    const error = ref(null)
    const forecasts = ref([])
    const budget = ref(0)
    const submitting = ref(false)
    const successMessage = ref('')

    // candidates: forecasts with a positive demand gap, sorted by gap DESC
    const candidates = computed(() => {
      return forecasts.value
        .map(f => ({ ...f, gap: Math.max(0, f.forecasted_demand - f.current_demand) }))
        .filter(f => f.gap > 0)
        .sort((a, b) => b.gap - a.gap)
    })

    // maxBudget: total cost if every candidate is fully restocked
    const maxBudget = computed(() => {
      return Math.ceil(candidates.value.reduce((sum, c) => sum + c.gap * c.unit_cost, 0))
    })

    // sliderStep: round number so the slider has ~100 meaningful steps
    const sliderStep = computed(() => {
      if (maxBudget.value <= 0) return 1
      const raw = maxBudget.value / 100
      if (raw < 10) return Math.max(1, Math.round(raw))
      if (raw < 100) return Math.round(raw / 10) * 10
      if (raw < 1000) return Math.round(raw / 100) * 100
      return Math.round(raw / 1000) * 1000
    })

    // Greedy fill: iterate candidates (gap DESC), take as much as the remaining budget allows
    const recommendations = computed(() => {
      let spent = 0
      const result = []
      for (const candidate of candidates.value) {
        const fullCost = candidate.gap * candidate.unit_cost
        if (spent + fullCost <= budget.value) {
          result.push({
            item_sku: candidate.item_sku,
            item_name: candidate.item_name,
            quantity: candidate.gap,
            unit_cost: candidate.unit_cost,
            lead_time_days: candidate.lead_time_days,
            lineTotal: candidate.gap * candidate.unit_cost,
            gap: candidate.gap
          })
          spent += fullCost
        } else {
          const remainingBudgetForItem = budget.value - spent
          const partialQty = Math.floor(remainingBudgetForItem / candidate.unit_cost)
          if (partialQty >= 1) {
            result.push({
              item_sku: candidate.item_sku,
              item_name: candidate.item_name,
              quantity: partialQty,
              unit_cost: candidate.unit_cost,
              lead_time_days: candidate.lead_time_days,
              lineTotal: partialQty * candidate.unit_cost,
              gap: candidate.gap
            })
            spent += partialQty * candidate.unit_cost
          }
          // continue — a cheaper later item may still fit
        }
      }
      return result
    })

    const recommendedSpend = computed(() =>
      recommendations.value.reduce((sum, r) => sum + r.lineTotal, 0)
    )

    const remainingBudget = computed(() => budget.value - recommendedSpend.value)

    const maxLeadTime = computed(() => {
      if (recommendations.value.length === 0) return 0
      return Math.max(...recommendations.value.map(r => r.lead_time_days))
    })

    const loadForecasts = async () => {
      loading.value = true
      error.value = null
      try {
        forecasts.value = await api.getDemandForecasts()
      } catch (err) {
        error.value = t('common.error') + ': ' + err.message
        console.error(err)
      } finally {
        loading.value = false
      }
    }

    // Initialise budget to midpoint once forecasts are loaded
    watch(maxBudget, (val) => {
      if (budget.value === 0 && val > 0) {
        budget.value = Math.round(val / 2)
      }
    }, { immediate: true })

    const placeOrder = async () => {
      if (recommendations.value.length === 0 || submitting.value) return
      submitting.value = true
      successMessage.value = ''
      try {
        const payload = {
          budget: budget.value,
          items: recommendations.value.map(r => ({
            item_sku: r.item_sku,
            item_name: r.item_name,
            quantity: r.quantity,
            unit_cost: r.unit_cost,
            lead_time_days: r.lead_time_days
          }))
        }
        const result = await api.createRestockingOrder(payload)
        successMessage.value = t('restocking.orderSubmitted', { orderNumber: result.order_number })
        setTimeout(() => { successMessage.value = '' }, 8000)
      } catch (err) {
        error.value = t('common.error') + ': ' + err.message
        console.error(err)
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadForecasts)

    return {
      t,
      currencySymbol,
      loading,
      error,
      forecasts,
      budget,
      submitting,
      successMessage,
      candidates,
      maxBudget,
      sliderStep,
      recommendations,
      recommendedSpend,
      remainingBudget,
      maxLeadTime,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-body {
  padding: 0.5rem 0;
}

.budget-amount {
  font-size: 2.5rem;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.03em;
  margin-bottom: 1.25rem;
}

.budget-slider {
  -webkit-appearance: none;
  appearance: none;
  width: 100%;
  height: 6px;
  border-radius: 3px;
  background: #e2e8f0;
  outline: none;
  cursor: pointer;
  accent-color: #2563eb;
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #2563eb;
  cursor: pointer;
  border: 2px solid #ffffff;
  box-shadow: 0 0 0 2px #2563eb;
  transition: box-shadow 0.15s ease;
}

.budget-slider::-webkit-slider-thumb:hover {
  box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.2);
}

.budget-slider::-moz-range-thumb {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #2563eb;
  cursor: pointer;
  border: 2px solid #ffffff;
  box-shadow: 0 0 0 2px #2563eb;
}

.budget-range-labels {
  display: flex;
  justify-content: space-between;
  font-size: 0.75rem;
  color: #64748b;
  margin-top: 0.375rem;
  margin-bottom: 0.75rem;
}

.budget-help {
  font-size: 0.875rem;
  color: #64748b;
  margin-top: 0.25rem;
}

.recommendations-help {
  font-size: 0.875rem;
  color: #64748b;
  margin-bottom: 1.25rem;
}

.summary-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 1rem;
  margin-bottom: 1.5rem;
  padding: 1rem;
  background: #f8fafc;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
}

.summary-stat {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.summary-label {
  font-size: 0.75rem;
  font-weight: 600;
  color: #475569;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.summary-value {
  font-size: 1.375rem;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.02em;
}

.value-positive {
  color: #059669;
}

.value-negative {
  color: #dc2626;
}

.empty-state {
  padding: 2rem;
  text-align: center;
  color: #64748b;
  font-size: 0.938rem;
  background: #f8fafc;
  border-radius: 8px;
  border: 1px dashed #cbd5e1;
  margin-bottom: 1rem;
}

.restock-table {
  width: 100%;
  border-collapse: collapse;
}

.order-actions {
  display: flex;
  align-items: center;
  gap: 1rem;
  margin-top: 1.5rem;
  padding-top: 1.25rem;
  border-top: 1px solid #e2e8f0;
}

.place-order-btn {
  padding: 0.625rem 1.5rem;
  background: #2563eb;
  color: #ffffff;
  font-size: 0.938rem;
  font-weight: 600;
  border: none;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s ease, opacity 0.15s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: #1d4ed8;
}

.place-order-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.success-message {
  font-size: 0.875rem;
  font-weight: 500;
  color: #065f46;
  background: #d1fae5;
  border: 1px solid #a7f3d0;
  border-radius: 6px;
  padding: 0.5rem 1rem;
  flex: 1;
}
</style>
