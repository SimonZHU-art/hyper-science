import type {Source} from '../types'
import {t} from '../locale'

type Anchor={source_id:string;locator:string;quote:string;scope:'project_material'}
export type AxisDraft={application_range:string;anchors:Anchor[]}
export type FrozenAxis=AxisDraft&{
  points:{source_value:number;target_value:number;source_unit:string;target_unit:string}[];
  parameters:{scale:string;offset:string;sign:number;source_interval:string[];target_interval:string[]};
}

const emptyAnchor=():Anchor=>({source_id:'',locator:'',quote:'',scope:'project_material'})

export function AxisCalibrationEditor({draft,sources,onChange}:{draft:AxisDraft|null;sources:Source[];onChange:(value:AxisDraft|null)=>void}) {
  return <details className="utility-disclosure">
    <summary>{t('有数据依据的坐标或量表变换')}</summary>
    <label className="checkbox-label"><input type="checkbox" checked={!!draft}
      onChange={e=>onChange(e.target.checked?{application_range:'',anchors:[emptyAnchor(),emptyAnchor()]}:null)}/>
      <span>{t('绑定两条校准记录')}</span></label>
    {draft&&<>
      <p className="muted">{t('导入实际配对记录，每行一条 JSON，含来源值、目标值和各自单位。只在记录的区间和条件内评议转换。')}</p>
      <code>source_value · source_unit · target_value · target_unit</code>
      {draft.anchors.map((anchor,index)=>{
        const source=sources.find(item=>item.id===anchor.source_id)
        const chosen=source?.pages.find(page=>page.locator===anchor.locator)
        function update(next:Partial<Anchor>) {
          if(draft)onChange({...draft,anchors:draft.anchors.map((item,i)=>i===index?{...item,...next}:item)})
        }
        return <fieldset key={index}><legend>{t('校准点 {0}',[index+1])}</legend>
          <label className="field"><span>{t('来源材料')}</span><select required value={anchor.source_id}
            onChange={e=>update({source_id:e.target.value,locator:'',quote:''})}>
            <option value="">{t('选择材料')}</option>
            {sources.filter(item=>!['synthetic_demo','bibliographic_metadata'].includes(item.nature)).map(item=><option value={item.id} key={item.id}>{item.name}</option>)}
          </select></label>
          <label className="field"><span>{t('原文位置')}</span><select required value={anchor.locator}
            onChange={e=>update({locator:e.target.value,quote:''})}>
            <option value="">{t('选择位置')}</option>{source?.pages.filter(page=>page.text.trim()).map(page=><option key={page.locator}>{page.locator}</option>)}
          </select></label>
          {chosen&&<details className="utility-disclosure"><summary>{t('查看所选位置原文')}</summary><blockquote>{chosen.text}</blockquote></details>}
          <label className="field"><span>{t('配对校准原文')}</span><textarea required maxLength={4000} rows={2}
            value={anchor.quote} onChange={e=>update({quote:e.target.value})}/></label>
        </fieldset>
      })}
      <label className="field"><span>{t('局部适用区间的条件')}</span><textarea required rows={2} maxLength={1200}
        value={draft.application_range} onChange={e=>onChange({...draft,application_range:e.target.value})}/></label>
    </>}
  </details>
}
