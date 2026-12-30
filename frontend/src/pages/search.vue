<script setup lang="ts">
import { nativeChromeActive } from '@/native/layout'
import SearchBarDialog from '@/components/dialog/SearchBarDialog.vue'

const open = ref(true)
</script>

<template>
  <main v-if="!nativeChromeActive">
    <SearchBarDialog v-model="open" show-activator />
    <VBtn variant="text" to="/dashboard">返回首页</VBtn>
  </main>
</template>
