<script setup lang="ts">
export type ShelfIconName =
  | 'back'
  | 'search'
  | 'settings'
  | 'sun'
  | 'moon'
  | 'chevronLeft'
  | 'chevronRight'
  | 'close'
  | 'external'
  | 'star'
  | 'starFilled'
  | 'rotate'
  | 'plus'
  | 'minus'
  | 'play'
  | 'stop'
  | 'check'
  | 'arrange'
  | 'room'
  | 'gallery'
  | 'spine'
  | 'arc'
  | 'featured'
  | 'bookstore'
  | 'local'
  | 'cloud'
  | 'doujin'
  | 'swipe'

defineProps<{
  name: ShelfIconName
  size?: number | string
}>()
</script>

<template>
  <svg
    class="shelf-icon"
    viewBox="0 0 24 24"
    :width="size ?? 16"
    :height="size ?? 16"
    fill="none"
    stroke="currentColor"
    stroke-width="1.65"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <template v-if="name === 'back'">
      <path d="M15 18l-6-6 6-6" />
    </template>
    <template v-else-if="name === 'chevronLeft'">
      <path d="M14.5 17.5L9 12l5.5-5.5" />
    </template>
    <template v-else-if="name === 'chevronRight'">
      <path d="M9.5 6.5L15 12l-5.5 5.5" />
    </template>
    <template v-else-if="name === 'search'">
      <circle cx="11" cy="11" r="6.5" />
      <path d="M16 16l4.2 4.2" />
    </template>
    <template v-else-if="name === 'settings'">
      <path d="M4 7h9M17 7h3M4 17h3M11 17h9" />
      <circle cx="15" cy="7" r="2" />
      <circle cx="9" cy="17" r="2" />
    </template>
    <template v-else-if="name === 'sun'">
      <circle cx="12" cy="12" r="4" />
      <path
        d="M12 2.8v2.2M12 19v2.2M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M2.8 12H5M19 12h2.2M4.9 19.1l1.6-1.6M17.5 6.5l1.6-1.6"
      />
    </template>
    <template v-else-if="name === 'moon'">
      <path d="M19.5 14.5A7.8 7.8 0 0 1 9.5 4.5a7.8 7.8 0 1 0 10 10z" />
    </template>
    <template v-else-if="name === 'close'">
      <path d="M6.5 6.5l11 11M17.5 6.5l-11 11" />
    </template>
    <template v-else-if="name === 'external'">
      <path
        d="M14 5h5v5M19 5l-8.5 8.5M18 14v4.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10"
      />
    </template>
    <template v-else-if="name === 'star'">
      <path d="M12 3.6l2.6 5.2 5.7.8-4.1 4 1 5.7-5.2-2.7-5.2 2.7 1-5.7-4.1-4 5.7-.8z" />
    </template>
    <template v-else-if="name === 'starFilled'">
      <path
        fill="currentColor"
        stroke-width="1.2"
        d="M12 3.6l2.6 5.2 5.7.8-4.1 4 1 5.7-5.2-2.7-5.2 2.7 1-5.7-4.1-4 5.7-.8z"
      />
    </template>
    <template v-else-if="name === 'rotate'">
      <path d="M20 12a8 8 0 1 1-2.3-5.6L20 8.8" />
      <path d="M20 4.5v4.3h-4.3" />
    </template>
    <template v-else-if="name === 'plus'">
      <path d="M12 5.5v13M5.5 12h13" />
    </template>
    <template v-else-if="name === 'minus'">
      <path d="M5.5 12h13" />
    </template>
    <template v-else-if="name === 'play'">
      <path d="M8 5.5l10 6.5-10 6.5z" fill="currentColor" stroke-width="1.4" />
    </template>
    <template v-else-if="name === 'stop'">
      <rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="currentColor" stroke="none" />
    </template>
    <template v-else-if="name === 'check'">
      <path d="M5 12.5l4.6 4.6L19 7.6" />
    </template>
    <template v-else-if="name === 'arrange'">
      <path d="M7 4v16M7 4L4 7M7 4l3 3M17 20V4M17 20l-3-3M17 20l3-3" />
    </template>
    <template v-else-if="name === 'room'">
      <rect x="4" y="4" width="16" height="16" rx="2" />
      <path d="M4 12h16M9 4v8M15 12v8" />
    </template>
    <template v-else-if="name === 'gallery'">
      <rect x="3.5" y="6" width="5" height="12" rx="1" />
      <rect x="10" y="4.5" width="6.5" height="15" rx="1" />
      <path d="M19 7v10" />
    </template>
    <template v-else-if="name === 'spine'">
      <rect x="4" y="5" width="3.5" height="14" rx=".8" />
      <rect x="9.5" y="4" width="4" height="15" rx=".8" />
      <rect x="15.5" y="6" width="3.5" height="13" rx=".8" />
      <path d="M3 19.5h18" />
    </template>
    <template v-else-if="name === 'arc'">
      <path d="M3 16c4.8-5.2 13.2-5.2 18 0" />
      <rect x="9.2" y="5.5" width="5.6" height="8" rx="1" />
      <path d="M4.2 8.2l1.8 5.2M19.8 8.2l-1.8 5.2" />
    </template>
    <template v-else-if="name === 'featured'">
      <path d="M4 19h16" />
      <rect x="6.5" y="5" width="11" height="11" rx="1.2" />
      <path d="M9.5 19l1-3h3l1 3M12 2.5v1" />
    </template>
    <template v-else-if="name === 'bookstore'">
      <path d="M3 20.5h18M4.5 20V9.5h15V20M3 9.5h18L12 3z" />
      <path d="M8 12v5M12 12v5M16 12v5" />
    </template>
    <template v-else-if="name === 'local'">
      <path d="M5 4.5h10.5A2.5 2.5 0 0 1 18 7v12.5H7.5A2.5 2.5 0 0 0 5 22z" />
      <path d="M5 17.5h13" />
    </template>
    <template v-else-if="name === 'cloud'">
      <path d="M7.5 18h9.8a3.8 3.8 0 0 0 .5-7.6A5.2 5.2 0 0 0 7.7 9 3.6 3.6 0 0 0 7.5 18z" />
    </template>
    <template v-else-if="name === 'doujin'">
      <path d="M12 6.5C10 4.8 6.8 4.6 4 5.6v12.2c2.8-1 6-.8 8 1 2-1.8 5.2-2 8-1V5.6c-2.8-1-6-.8-8 1z" />
      <path d="M12 6.5v12.3" />
    </template>
    <template v-else-if="name === 'swipe'">
      <path d="M4 12h16M7.5 8.5L4 12l3.5 3.5M16.5 8.5L20 12l-3.5 3.5" />
    </template>
  </svg>
</template>

<style scoped>
.shelf-icon {
  display: inline-block;
  flex: none;
  vertical-align: middle;
}
</style>
