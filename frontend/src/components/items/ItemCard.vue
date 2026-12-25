<!-- Copyright (c) 2026, Ravindu Gajanayaka -->
<!-- Licensed under GPLv3. See license.txt -->

<script setup lang="ts">
import { computed } from 'vue'
import { Plus } from 'lucide-vue-next'
import { useSettingsStore } from '@/stores/settings'
import { useCurrency } from '@/composables/useCurrency'
import type { Item } from '@/types'

const props = defineProps<{
  item: Item
}>()

const emit = defineEmits<{
  select: [item: Item]
}>()

const settingsStore = useSettingsStore()
const { formatCurrency } = useCurrency()

const initials = computed(() =>
  (props.item.item_name || props.item.item_code)
    .split(/\s+/)
    .slice(0, 2)
    .map((word) => Array.from(word)[0] || '')
    .join('')
    .toUpperCase()
)
</script>

<template>
  <button
    @click="emit('select', props.item)"
    :aria-label="`Add ${props.item.item_name} to cart`"
    class="pos-card group relative flex flex-col rounded-lg overflow-hidden border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-none hover:border-blue-400 dark:hover:border-blue-500 active:scale-[0.98] transition-all duration-150 text-left"
  >
    <!-- Image -->
    <div v-if="!settingsStore.hideImages" class="relative h-24 min-h-[6rem] bg-gray-50 dark:bg-gray-700/50 flex items-center justify-center overflow-hidden">
      <img
        v-if="item.image"
        :src="item.image"
        :alt="item.item_name"
        loading="lazy"
        class="w-full h-full object-cover"
      />
      <span v-else aria-hidden="true" class="text-2xl font-semibold text-gray-400 dark:text-gray-500 select-none">{{ initials }}</span>

      <!-- Hover overlay -->
      <div class="absolute inset-0 bg-blue-600/0 group-hover:bg-blue-600/10 transition-colors duration-200 flex items-center justify-center">
        <div class="w-8 h-8 bg-white dark:bg-gray-800 rounded-full shadow-lg flex items-center justify-center opacity-0 group-hover:opacity-100 scale-75 group-hover:scale-100 transition-all duration-200">
          <Plus :size="16" class="text-blue-600 dark:text-blue-400" />
        </div>
      </div>

      <!-- Stock badge (only for stock items, not services) -->
      <span
        v-if="(item.is_stock_item || item.is_product_bundle) && item.actual_qty !== undefined"
        class="absolute top-1.5 right-1.5 text-[11px] font-bold px-1.5 py-0.5 rounded-md backdrop-blur-sm"
        :class="
          item.actual_qty > 10
            ? 'bg-green-500/90 text-white'
            : item.actual_qty > 0
              ? 'bg-amber-500/90 text-white'
              : 'bg-red-500/90 text-white'
        "
      >
        {{ item.actual_qty > 0 ? item.actual_qty : __('Out') }}
      </span>

      <!-- Bundle badge -->
      <span
        v-if="item.is_product_bundle"
        class="absolute top-1.5 left-1.5 text-[11px] font-bold px-1.5 py-0.5 rounded-md backdrop-blur-sm bg-indigo-500/90 text-white"
      >
        {{ __('Bundle') }}
      </span>
    </div>

    <!-- Item Info -->
    <div class="px-2.5 py-2 flex-1 flex flex-col min-h-[3rem]">
      <div class="text-sm font-medium text-gray-800 dark:text-gray-200 line-clamp-2 leading-snug min-h-[2.75em]">
        {{ item.item_name }}
      </div>
      <div class="mt-auto pt-1 truncate">
        <span class="text-sm font-bold text-gray-900 dark:text-gray-100">
          {{ formatCurrency(item.rate) }}
        </span>
        <span v-if="item.stock_uom" class="text-xs text-gray-400 dark:text-gray-500 ml-0.5">
          / {{ item.stock_uom }}
        </span>
      </div>
    </div>
  </button>
</template>
