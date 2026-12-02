import {t} from '../locale'
import {Badge,Notice} from '../components'
import type {Source} from '../types'

export type PriorPublication={id:string;title:string;identifier?:string;doi?:string}
export type PriorContrastDraft={prior_source_id:string;relation:'same_method'|'distinct';increment:string;prior_method:string;
  research_difference:string;remaining_question:string;prediction_index:number|null;version_note?:string;
  evidence:{source_id:string;locator:string;quote:string;scope:'project_material';
    publication_identity?:{edition_identifier:string;related_version:boolean}}}
const categories:Record<string,string>={explanation:'解释',prediction:'预测',robustness:'鲁棒性',cost:'成本',replication:'复现',counterexample:'反例'}
const routes:Record<string,string>={direct:'同题同方法',synonym:'同义术语',prediction:'预测和指标',adjacent:'相邻学科',recent:'近期文献'}
const states:Record<string,string>={documented_difference:'已有原文对照，待评议',documented_overlap:'已记录同题同方法重合',
  needs_evidence:'差异待补证',evidence_unavailable:'对照证据不可用',baseline_not_tested:'已有方法尚未作为对照验证',
  same_method:'同题同方法',testable_difference:'有可区分的对照'}
const emptyDraft=():PriorContrastDraft=>({prior_source_id:'',relation:'distinct',increment:'prediction',prior_method:'',
  research_difference:'',remaining_question:'',prediction_index:null,evidence:{source_id:'',locator:'',quote:'',scope:'project_material'}})

export function PriorContrastSummary({study,reviewed}:{study:any;reviewed:boolean}) {
  const result=study?.increment_comparison
  if(!result)return null
  const comparisons=study.plan.prior_contrasts as PriorContrastDraft[]
  return <details className="utility-disclosure"><summary>{t('已有工作原文对照')}
    <span>{t(reviewed?'当前差异已评议':states[result.state])}</span></summary>
    <div className="disclosure-content">
      {!!result.missing_routes.length&&<Notice>{t('需补检索范围')} · {result.missing_routes.map((mode:string)=>t(routes[mode])).join(' · ')}</Notice>}
      {!!result.unresolved_overlaps.length&&<Notice>{t('仍有拟议重合需要逐篇核查')} · {result.unresolved_overlaps.join(' · ')}</Notice>}
      {comparisons.map((row,index)=><div className="mapping-detail" key={row.prior_source_id}>
        <Badge>{t(states[result.rows[index].status])}</Badge> <strong>{row.prior_source_id}</strong>
        <p>{t('已有方法')} · {row.prior_method}</p><p>{t('差异及预期影响')} · {row.research_difference}</p>
        <p>{t('下一项待验证的问题')} · {row.remaining_question}</p>
        {row.evidence.publication_identity&&<p>{t('所引正文标识')} · {row.evidence.publication_identity.edition_identifier}</p>}
        {row.evidence.publication_identity?.related_version&&<p>{t('关联版本核对')} · {row.version_note}</p>}
        <blockquote>{row.evidence.quote}<small>{row.evidence.locator}{row.prediction_index!==null&&' · '+t('预测 {0}',[row.prediction_index+1])}</small></blockquote>
      </div>)}
    </div>
  </details>
}

export function PriorContrastEditor({rows,publications,materials,predictions,onChange}:{rows:PriorContrastDraft[];
  publications:PriorPublication[];materials:Source[];predictions:{observable:string;control:string}[];onChange:(rows:PriorContrastDraft[])=>void}) {
  const originals=materials.filter(file=>file.nature==='open_access_fulltext'||(file.nature==='user_provided'&&file.mime==='application/pdf'))
  return <details className="utility-disclosure"><summary>{t('登记已有工作原文对照')} <span>{rows.length}</span></summary>
    <p>{t('从差异表选一篇工作，再选择对应的有效正文。上传 PDF 时，首页应显示题名及出版标识。')}</p>
    {rows.map((row,index)=>{
      const edit=(fields:Partial<PriorContrastDraft>)=>onChange(rows.map((value,i)=>i===index?{...value,...fields}:value))
      const source=originals.find(file=>file.id===row.evidence.source_id)
      const work=publications.find(item=>item.id===row.prior_source_id)
      const pages=source?.pages.filter(page=>page.text.trim())||[]
      return <fieldset key={index}><legend>{t('文献对照 {0}',[index+1])}</legend>
        <label className="field"><span>{t('已有工作')}</span><select required value={row.prior_source_id} onChange={e=>edit({prior_source_id:e.target.value})}>
          <option value="">{t('选择已有工作')}</option>{publications.filter(item=>item.id===row.prior_source_id||!rows.some(other=>other.prior_source_id===item.id))
            .map(item=><option key={item.id} value={item.id}>{item.title}</option>)}</select>
          {work&&<small>{work.identifier||work.doi}</small>}</label>
        <label className="field"><span>{t('方法对照结果')}</span><select value={row.relation} onChange={e=>edit(e.target.value==='same_method'
          ?{relation:'same_method',increment:'undetermined',prediction_index:null}:{relation:'distinct',increment:'prediction'})}>
          <option value="distinct">{t('记录待验证的差异')}</option><option value="same_method">{t('同题同方法')}</option></select></label>
        {row.relation==='distinct'&&<>
          <label className="field"><span>{t('增量类型')}</span><select value={row.increment} onChange={e=>edit({increment:e.target.value})}>
            {Object.entries(categories).map(([key,label])=><option key={key} value={key}>{t(label)}</option>)}</select></label>
          <label className="field"><span>{t('用已有方法作为对照的预测')}</span><select required value={row.prediction_index??''} onChange={e=>{
            const position=e.target.value===''?null:Number(e.target.value)
            edit({prediction_index:position,prior_method:position===null?'':predictions[position].control})
          }}><option value="">{t('选择预测')}</option>{predictions.map((prediction,i)=><option key={i} value={i}>
            {t('预测 {0}',[i+1])} · {prediction.observable||t('观测量')}</option>)}</select></label>
        </>}
        {([['prior_method','已有方法'],['research_difference','差异及预期影响'],['remaining_question','下一项待验证的问题']] as const).map(([key,label])=>
          <label className="field" key={key}><span>{t(label)}</span><textarea required rows={2} value={row[key]} onChange={e=>edit({[key]:e.target.value})}/></label>)}
        <label className="field"><span>{t('正文材料')}</span><select required value={row.evidence.source_id} onChange={e=>edit({
          evidence:{...row.evidence,source_id:e.target.value,locator:'',quote:''}})}>
          <option value="">{t('选择材料')}</option>{originals.map(file=><option key={file.id} value={file.id}>{file.name}</option>)}</select></label>
        <label className="field"><span>{t('关联版本核对')}</span><textarea rows={2} maxLength={1200}
          value={row.version_note||''} onChange={e=>edit({version_note:e.target.value})}/>
          <small>{t('引用预印本或其他关联版本时，填写已核对的方法及适用范围。')}</small></label>
        <label className="field"><span>{t('原文位置')}</span><select required value={row.evidence.locator} onChange={e=>edit({
          evidence:{...row.evidence,locator:e.target.value,quote:''}})}>
          <option value="">{t('选择位置')}</option>{pages.map(page=><option key={page.locator}>{page.locator}</option>)}</select></label>
        {row.evidence.locator&&<details className="utility-disclosure"><summary>{t('查看所选位置原文')}</summary>
          <blockquote>{pages.find(page=>page.locator===row.evidence.locator)?.text}</blockquote></details>}
        <label className="field"><span>{t('原文引文')}</span><textarea required rows={2} value={row.evidence.quote}
          onChange={e=>edit({evidence:{...row.evidence,quote:e.target.value}})}/></label>
        <button type="button" className="button ghost small" onClick={()=>onChange(rows.filter((_,i)=>i!==index))}>{t('移除文献对照')}</button>
      </fieldset>
    })}
    <button type="button" className="button secondary small" disabled={rows.length>=Math.min(12,publications.length)}
      onClick={()=>onChange([...rows,emptyDraft()])}>{t('添加文献对照')}</button>
  </details>
}
