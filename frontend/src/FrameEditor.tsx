import type { Condition, Entity, Frame, Translate } from './types';

interface Props { frame: Frame; readOnly: boolean; busy: boolean; t: Translate; onChange: (frame: Frame) => void; conditionName: string; onConditionNameChange: (value: string) => void }
export default function FrameEditor({ frame, readOnly, busy, t, onChange, conditionName, onConditionNameChange }: Props) {
  const roles = [['resource', '资源', 'Resource'], ['process', '过程', 'Process'], ['observable', '观察指标', 'Outcome'], ['context', '背景', 'Context']];
  function updateEntity(id: string, patch: Partial<Entity>) {
    const entities = frame.entities.map(entity => entity.id === id ? { ...entity, ...patch } : entity);
    let observables = frame.observables;
    if (patch.role_type === 'observable' && !observables.some(o => o.entity_id === id)) observables = [...observables, { entity_id: id, unit: null }];
    if (patch.role_type && patch.role_type !== 'observable') observables = observables.filter(o => o.entity_id !== id);
    onChange({ ...frame, entities, observables });
  }
  function removeEntity(id: string) {
    onChange({ ...frame, entities: frame.entities.filter(e => e.id !== id), observables: frame.observables.filter(o => o.entity_id !== id),
      relations: (frame.relations ?? []).filter(r => r.from !== id && r.to !== id) });
  }
  const conditions = frame.conditions ?? {};
  return <fieldset className="frame-fields" disabled={busy}>
    <label>{t('研究领域', 'Research field')}<input value={frame.target_field} readOnly={readOnly} onChange={e => onChange({ ...frame, target_field: e.target.value })} /></label>
    <div className="section-heading"><h3>{t('对象与观察指标', 'Objects & outcomes')}</h3>
      {!readOnly && <button className="text-button" type="button" onClick={() => onChange({ ...frame, entities: [...frame.entities, { id: `T-${crypto.randomUUID()}`, label: '', role_type: 'resource' }] })}>{t('＋ 添加对象', '+ Add object')}</button>}
    </div>
    <p className="hint">{t('你在研究什么？用什么变化判断结果？请至少标记一个观察指标。', 'What are you studying, and what change would count as an outcome? Identify at least one outcome.')}</p>
    {frame.entities.length === 0 && <p className="empty-inline">{t('先添加研究对象，再选择它在问题中的角色。', 'Add an object, then choose its role in the question.')}</p>}
    <div className="entity-list">{frame.entities.map((entity, index) => {
      const observable = frame.observables.find(o => o.entity_id === entity.id);
      return <div className="entity-row" key={entity.id}>
        <span className="row-number">{String(index + 1).padStart(2, '0')}</span>
        <label className="entity-label">{t('对象名称', 'Object label')}<input aria-label={`${t('对象', 'Object')} ${index + 1}`} value={entity.label} readOnly={readOnly} onChange={e => updateEntity(entity.id, { label: e.target.value })} /></label>
        <label>{t('角色', 'Role')}<select aria-label={`${t('角色', 'Role')} ${index + 1}`} value={entity.role_type ?? 'context'} disabled={readOnly} onChange={e => updateEntity(entity.id, { role_type: e.target.value })}>
          {roles.map(([value, zh, en]) => <option key={value} value={value}>{t(zh, en)}</option>)}
          {entity.role_type && !roles.some(([v]) => v === entity.role_type) && <option value={entity.role_type}>{entity.role_type}</option>}
        </select></label>
        {!readOnly && <button className="remove-button" type="button" aria-label={`${t('移除对象', 'Remove object')} ${index + 1}`} onClick={() => removeEntity(entity.id)}>×</button>}
        {observable && <div className="observable-detail">
          <label>{t(readOnly ? '已核对单位' : '建议单位（可留空）', readOnly ? 'Checked unit' : 'Proposed unit (optional)')}
            <input aria-label={`${t('单位', 'Unit')} ${index + 1}`} value={observable.unit ?? ''} readOnly={readOnly} placeholder={t('未知', 'Unknown')} onChange={e => onChange({ ...frame, observables: frame.observables.map(o => o.entity_id === entity.id ? { ...o, unit: e.target.value || null } : o) })} />
          </label>
          {readOnly && <div className="unit-note"><span className={`badge ${observable.unit_check?.status === 'grounded' ? 'positive' : 'caution'}`}>
            {observable.unit_check?.status === 'grounded' ? t('原文有依据', 'Grounded in question') : observable.unit_check?.status === 'conflict' ? t('单位冲突', 'Unit conflict') : t('待人工核对', 'Needs review')}
          </span>{observable.unit_check?.evidence.map((e, i) => <q key={i}>{e.quote}</q>)}</div>}
        </div>}
      </div>;
    })}</div>
    <div className="section-heading"><h3>{t('适用条件', 'Conditions')}</h3><span className="muted">{t('未知也要保留', 'Keep uncertainty visible')}</span></div>
    <p className="hint">{t('条件未经核实时选“未知”。确认框架不代表条件已被证明。', 'Choose “Unknown” until a condition has been checked. Confirming a frame does not prove its conditions.')}</p>
    {Object.entries(conditions).map(([name, value]) => <div className="condition-row" key={name}>
      <label>{name === 'independent_failures' ? t('故障相互独立', 'Independent failures') : name}
        <select aria-label={`${t('条件', 'Condition')}: ${name}`} value={value} disabled={readOnly} onChange={e => onChange({ ...frame, conditions: { ...conditions, [name]: e.target.value as Condition } })}>
          <option value="unknown">{t('未知', 'Unknown')}</option><option value="present">{t('成立', 'Present')}</option><option value="absent">{t('不成立', 'Absent')}</option>
        </select>
      </label>
      {!readOnly && <button type="button" className="remove-button" aria-label={`${t('移除条件', 'Remove condition')}: ${name}`} onClick={() => { const next = { ...conditions }; delete next[name]; onChange({ ...frame, conditions: next }); }}>×</button>}
    </div>)}
    {Object.keys(conditions).length === 0 && <p className="empty-inline">{t('尚未列出条件。没有记录，不等于没有限制。', 'No conditions recorded. This does not mean there are no limits.')}</p>}
    {!readOnly && <div className="add-condition"><label>{t('新增条件', 'New condition')}<input value={conditionName} onChange={e => onConditionNameChange(e.target.value)} placeholder={t('例如：道路中断相互独立', 'For example: independent road closures')} /></label>
      <button type="button" disabled={!conditionName.trim() || Object.hasOwn(conditions, conditionName.trim())} onClick={() => { onChange({ ...frame, conditions: { ...conditions, [conditionName.trim()]: 'unknown' } }); onConditionNameChange(''); }}>{t('添加', 'Add')}</button>
    </div>}
    {(frame.relations?.length ?? 0) > 0 && <details className="relations"><summary>{t('已保存的对象关系', 'Saved relationships')} ({frame.relations!.length})</summary><ul>{frame.relations!.map(r => <li key={r.id}>{frame.entities.find(e => e.id === r.from)?.label} → {frame.entities.find(e => e.id === r.to)?.label} {String(r.direction ?? '')}</li>)}</ul><p className="hint">{t('移除对象时，与它相连的关系也会从草稿中移除。', 'Removing an object also removes its draft relationships.')}</p></details>}
  </fieldset>;
}
