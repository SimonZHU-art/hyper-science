import {budgetFields} from '../discoveryBudget'
import {t} from '../locale'
import type {DiscoveryBudget} from '../discoveryBudget'

export function BudgetFields({value, onChange, disabled}: {
  value: DiscoveryBudget; onChange: (budget: DiscoveryBudget) => void; disabled: boolean
}) {
  return <div className="budget-fields">
    {budgetFields.map(([key, label, min, max]) => <label className="field" key={key}>
      <span>{t(label)}</span>
      <input type="number" min={min} max={max} value={value[key]} disabled={disabled}
        onChange={event => onChange({...value, [key]: Number(event.target.value)})}
        onBlur={() => onChange({...value, [key]: Math.max(min, Math.min(max, Math.trunc(value[key])))})}/>
    </label>)}
  </div>
}
