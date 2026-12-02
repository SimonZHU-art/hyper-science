import {t} from '../locale'
import {Badge,Icon,Notice} from '../components'

const routes:Record<string,string>={direct:'同题同方法',synonym:'同义术语',prediction:'预测和指标',adjacent:'相邻学科',recent:'近期文献'}
const statuses:Record<string,string>={completed:'已检索',unavailable:'检索不可用',not_planned:'未拟定查询',budget_deferred:'本轮预算未覆盖',scope_unverified:'索引筛选范围待核'}
const matrixStates:Record<string,string>={overlap_to_verify:'可能重合，待核实',tentative_difference:'拟议差异',needs_review:'比较待复核',
  not_compared:'未逐篇比较',no_hits_in_scope:'本轮检索范围内未找到',coverage_incomplete:'检索覆盖不足'}
const increments:Record<string,string>={explanation:'解释',prediction:'预测',robustness:'鲁棒性',cost:'成本',replication:'复现',counterexample:'反例',undetermined:'增量待核'}
const task:Record<string,string>={yes:'同题',no:'问题不同',unknown:'同题性待核'}

export function PriorWork({report}:{report:any}) {
  if(!report)return null
  return <div className="prior-work">
    <Badge tone={report.state==='overlap_to_verify'?'amber':'blue'}>{t(matrixStates[report.state])}</Badge>
    <details className="utility-disclosure"><summary><Icon name="search" size={17}/>{t('检索覆盖及文献差异表')}<span>{report.matrix.length}{t('条')}</span></summary>
      <div className="disclosure-content"><ul className="study-coverage">{report.coverage.map((row:any)=><li key={row.mode}>
        <strong>{t(routes[row.mode])}</strong> · {t(statuses[row.status])}{row.min_year&&<> · {t('{0} 年以来',[row.min_year])}</>}
        <small>{row.query||t('未拟定查询')}{row.field_id&&<> · {t('索引学科 {0}',[row.field_id])}</>}</small>
        {row.query_id&&<small>{row.query_id} · {t('保留 {0} / 返回 {1}',[row.source_ids?.length??0,row.returned_count??0])} · {row.providers?.map((item:any)=>item.provider).join(' / ')}</small>}
      </li>)}</ul>
      {report.matrix.length>0&&<div className="prior-table-wrap"><table className="prior-table"><thead><tr>
        <th>{t('已有工作与读取范围')}</th><th>{t('方法与重合判断')}</th><th>{t('拟议差异与增量')}</th>
      </tr></thead><tbody>{report.matrix.map((row:any)=><tr key={row.source_id}>
        <td>{row.url?<a href={row.url} target="_blank" rel="noreferrer">{row.title}</a>:row.title}<small>{row.year||t('年份未知')} · {t(row.reading_scope==='abstract_only'?'摘要':'书目元数据')}</small></td>
        <td><Badge>{t(matrixStates[row.assessment])}</Badge>{row.same_task&&<small>{t(task[row.same_task])}</small>}{row.method&&<p>{row.method}</p>}
          {row.anchor&&<blockquote>{row.anchor.quote}<small>[{row.source_id}] {t('摘要定位')}</small></blockquote>}</td>
        <td>{row.difference&&<p>{row.difference}</p>}{row.increment&&<small>{t(increments[row.increment])}</small>}</td>
      </tr>)}</tbody></table></div>}
      {!!report.rejected.length&&<Notice>{t('{0} 条比较待补有效引文或去重',[report.rejected.length])}</Notice>}
      </div>
    </details>
  </div>
}
