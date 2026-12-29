<script setup lang="ts">
import type { AgentPetDeclaration } from '@/types/agentHost'
import CssRobotRenderer from './renderers/CssRobotRenderer.vue'
import type { AgentPetActionName, AgentPetIntent, AgentPetRendererKind } from './types'

const props = withDefaults(
  defineProps<{
    action?: AgentPetActionName | null
    intent?: AgentPetIntent
    renderer?: AgentPetRendererKind
    thinking?: boolean
    /** renderer 模式的插件形象；为空或加载完成前使用内置机器人。 */
    pet?: AgentPetDeclaration | null
    motionActive?: boolean
    /** 不渲染任何角色画面（stage 形象加载期间），入口热区和功能保持不变。 */
    concealed?: boolean
  }>(),
  {
    action: null,
    intent: 'idle',
    renderer: 'css-robot',
    thinking: false,
    pet: null,
    motionActive: true,
    concealed: false,
  },
)

const showBuiltinRenderer = computed(() => !props.concealed)
</script>

<template>
  <CssRobotRenderer
    v-if="props.renderer === 'css-robot' && showBuiltinRenderer"
    :action="props.action"
    :intent="props.intent"
    :thinking="props.thinking"
  />
</template>

