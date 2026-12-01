export const budgetFields = [
  ['native_budget', '机制池上限', 1, 80],
  ['candidate_budget', '深入评估方向上限', 1, 40],
  ['recommendation_budget', '优先推荐上限', 1, 12],
  ['exploration_rounds', '探索轮数上限', 1, 6],
  ['model_call_budget', '模型调用总上限', 4, 64],
  ['repair_budget', '格式修复次数上限', 0, 8],
  ['query_budget', '检索次数上限', 8, 60],
  ['source_budget', '文献记录上限', 12, 300],
] as const

export type DiscoveryBudget = Record<(typeof budgetFields)[number][0], number>

// Compatibility defaults for workspaces still running an older local service.
export const defaultBudget: DiscoveryBudget = {
  native_budget: 20, candidate_budget: 8, recommendation_budget: 3, exploration_rounds: 3, model_call_budget: 28,
  repair_budget: 3, query_budget: 40, source_budget: 120,
}

export function validBudget(budget: DiscoveryBudget) {
  return budgetFields.every(([key, , min, max]) => Number.isInteger(budget[key]) && budget[key] >= min && budget[key] <= max)
}
