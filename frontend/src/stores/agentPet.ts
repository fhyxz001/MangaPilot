import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import type { AgentPetDeclaration, AgentPetSelection } from '@/types/agentHost'

// 插件已删：Agent 形象恒为内置机器人。保留原导出签名，Agent 组件无需改调用方式。
export const AGENT_PET_API_VERSION = 1
export const AGENT_PET_USER_CONFIG_KEY = 'AgentPet'
export const AGENT_PET_SYSTEM_SETTING_KEY = 'AI_AGENT_PET'
export const AGENT_PET_BUILTIN = 'builtin'
export const AGENT_PET_RESOLVE_WAIT = 0
export const AGENT_PET_FOCUS_REFRESH_INTERVAL = 30_000

export function getAgentPetId(pet: { plugin_id: string; key: string }) {
  return `${pet.plugin_id}:${pet.key}`
}

export function resolveAgentPetPreviewUrl(value: unknown): string | null {
  return typeof value === 'string' && /^(https?:|data:)/i.test(value.trim()) ? value.trim() : null
}

export function normalizeAgentPetDeclarations(_value: unknown): AgentPetDeclaration[] {
  return []
}

export function normalizeAgentPetSelection(value: unknown): AgentPetSelection {
  return value === AGENT_PET_BUILTIN ? AGENT_PET_BUILTIN : null
}

export interface AgentPetResolution {
  pet: AgentPetDeclaration | null
  fallbackReason?: string
  requestedId?: string
}

export function resolveAgentPet(
  _declarations: AgentPetDeclaration[],
  _userSelection: AgentPetSelection,
  _adminDefault: unknown,
  _failedIds: ReadonlySet<string> = new Set(),
): AgentPetResolution {
  return { pet: null }
}

export async function fetchAgentPetDeclarations(): Promise<AgentPetDeclaration[]> {
  return []
}

export function hasAgentPetDeclarationChanged(
  _previous: AgentPetDeclaration | undefined,
  _next: AgentPetDeclaration,
): boolean {
  return false
}

export function primeAgentPetFromCache(): void {}

export const useAgentPetStore = defineStore('agentPet', () => {
  const declarations = ref<AgentPetDeclaration[]>([])
  const userSelection = ref<AgentPetSelection>(AGENT_PET_BUILTIN)
  const ready = ref(true)
  const resolving = computed(() => false)
  const effectivePet = computed<AgentPetDeclaration | null>(() => null)
  async function setUserSelection(selection: AgentPetSelection) {
    userSelection.value = normalizeAgentPetSelection(selection)
  }
  function markFailed(_pet: AgentPetDeclaration, _reason: string, _detail?: unknown) {}
  async function start() {}
  function stop() {}
  return { declarations, userSelection, ready, resolving, effectivePet, setUserSelection, markFailed, start, stop }
})
