import {useId} from 'react'
import {Icon} from '../components'
import {t} from '../locale'
import type {ApplicabilityCondition} from '../types'
import {conditionLabels} from '../applicability'

export function ConditionFields({conditions, onChange, mechanism=false}: {
  conditions: ApplicabilityCondition[]; onChange: (value: ApplicabilityCondition[])=>void; mechanism?: boolean;
}) {
  const suggestions = useId()
  return <details className="frame-review condition-fields">
    <summary>{t(mechanism?'迁移必要前提':'当前课题可用条件')}</summary>
    <p className="muted">{t(mechanism?'与课题用相同的前提标识。只有值明确冲突时才排除。':'记录你已核对的条件。如果暂时无法确定，选择未知。')}</p>
    <datalist id={suggestions}>{Object.entries(conditionLabels).map(([key,label])=><option value={key} key={key}>{t(label)}</option>)}</datalist>
    {conditions.map((condition,index)=><div className="frame-review-row" key={index}>
      <div className="form-grid">
        <label className="field"><span>{t('前提标识')}</span><input list={suggestions} value={condition.key} maxLength={48}
          placeholder="controlled_intervention" onChange={e=>onChange(conditions.map((item,i)=>i===index?{...item,key:e.target.value}:item))}/></label>
        <label className="field"><span>{t(mechanism?'所需条件':'条件状态')}</span><select value={condition.value}
          onChange={e=>onChange(conditions.map((item,i)=>i===index?{...item,value:e.target.value as ApplicabilityCondition['value']}:item))}>
          <option value="unknown">{t('待明确')}</option><option value="present">{t('具备')}</option><option value="absent">{t('不具备')}</option>
        </select></label>
      </div>
      <label className="field"><span>{t('依据')}</span><input value={condition.reason} maxLength={600}
        onChange={e=>onChange(conditions.map((item,i)=>i===index?{...item,reason:e.target.value}:item))}/></label>
      <button type="button" className="button ghost small" aria-label={t('移除第 {0} 项',[index+1])}
        onClick={()=>onChange(conditions.filter((_,i)=>i!==index))}>{t('移除')}</button>
    </div>)}
    <button type="button" className="button secondary small" disabled={conditions.length>=16}
      onClick={()=>onChange([...conditions,{key:'',value:'unknown',reason:''}])}><Icon name="plus" size={15}/>{t('添加前提')}</button>
  </details>
}
