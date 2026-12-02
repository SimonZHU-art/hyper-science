import {t} from '../locale'
import {Badge,Icon,Notice} from '../components'
import {stateLabel} from '../shared'
import {PriorContrastSummary} from './PriorContrast'
import {BranchContext,NegativeKind,RecordedConditions} from './RevisitBoard'

export function MigrationAssetView({asset,project}:{asset:any;project:string}){
  const r=asset.discovery.result
  const single = asset.package_scope === 'candidate'
  const label = single ? t("单候选研究包")
    : r.discovery_version?.startsWith('source_first_') ? t("来源先行跨学科") : t("旧版提案 · 学科未核")
  const contents = [
    [t("冻结的问题与结构"), t("问题 v{0} · 结构 v{1}", [asset.discovery.input.brief_version, asset.frame.version])],
    [t("来源、检索与模型回执"), single
      ? t("本包 {0} 条关联来源 · 本轮 {1} 组检索", [asset.sources.length, (r.round_counts ?? r.counts).queries])
      : t("{0} 组检索 · {1} 条来源 · {2} 次模型调用", [r.counts.queries, r.counts.sources, r.counts.model_calls])],
    [t("迁移判断与反向质疑"), single ? t("1 个候选 · 实验待执行")
      : t("{0} 个提案 · {1} 个未通过提案", [r.counts.candidates, r.rejected.length])],
  ]
  if (!single) contents.push([t("研究者决定与边界"),
    t("{0} 个候选快照，包含暂存及否决理由", [asset.candidates.length])])
  return <div className="panel asset-detail"><div className="asset-heading"><div><span className="eyebrow">MIGRATION PACKAGE / V{asset.version}</span><h3>{asset.title}</h3></div><Badge tone="blue">{label}</Badge></div><p className="asset-question">{asset.brief.question}</p><Notice>{t(asset.experiment_status==='manual_observations_recorded'
    ?"迁移研究包已保存试次观测、签署和当时的比较依据。"
    :"迁移提案已归档；实验尚未执行，科学有效性与增量待核。旧问题版本的研究包保留当时的依据。")}</Notice>{asset.note&&<p>{asset.note}</p>}
    {asset.discovery.input.revisit_branch&&<BranchContext branch={asset.discovery.input.revisit_branch}/>}
    {!!asset.mechanism_link_reviews?.length&&<details className="utility-disclosure">
      <summary>{t('随包保存的机制关联与负例')}</summary>
      {asset.mechanism_link_reviews.map((review:any)=><div className="mapping-detail" key={review.candidate_id}>
        <strong>{review.link.left.graph.title} ↔ {review.link.right.graph.title}</strong>
        <p>{t('登记的共通条件')} · {review.notice.scope}</p>
        <p>{t(review.notice.reason)}</p>
        <RecordedConditions value={review.notice.conditions}/>
        <small>{review.link.sha256}</small>
      </div>)}
    </details>}
    {!!asset.trials?.length&&<details className="utility-disclosure">
      <summary>{t('已归档试次')} · {asset.trials.length}</summary>
      {asset.trials.map((row:any)=><div key={row.id} className="mapping-detail">
        <strong>{row.admission.batch}</strong><small>{row.result?.log.target_context}</small>
        {row.result&&<p>{t('用时 {0} h · 计算 {1} h · 设备 {2} h',
          [row.result.log.elapsed_hours,row.result.log.compute_hours,row.result.log.equipment_hours])}</p>}
        <small>{row.record_sha256}</small>
      </div>)}
    </details>}
    {!!asset.negative_findings?.length&&<details className="utility-disclosure">
      <summary>{t('已归档的负结果与决定')} · {asset.negative_findings.length}</summary>
      {asset.negative_findings.map((row:any)=><div className="mapping-detail" key={row.id}>
        <NegativeKind kind={row.kind}/><p>{t(row.reason)}</p>
        <RecordedConditions value={row.conditions}/>
        {row.evidence?.quote&&<blockquote>{row.evidence.quote}<small>{row.evidence.locator}</small></blockquote>}
        {row.revisit_when&&<p>{t('重看条件')} · {row.revisit_when}</p>}
        <small>{row.sha256}</small>
      </div>)}
    </details>}
    <div className="asset-contents">{contents.map(([title,text])=><div key={title}><Icon name="archive" size={18}/><p><strong>{title}</strong><small>{text}</small></p></div>)}</div>
    {asset.candidates.map((c:any)=><div className="mapping-detail" key={c.id}><h4>{c.mechanism.title}</h4><p>{c.proposal.hypothesis}</p>
      <small>{t("研究决定：")}{t(stateLabel[c.decision] || c.decision)} · {c.decision_reason||t("尚未选择")}</small>
      <PriorContrastSummary study={c.study} reviewed={asset.selection_at_export?.rules.DN06==='met'}/></div>)}
    <div className="asset-export"><a className="button primary" href={`/api/projects/${project}/assets/${asset.id}/export`}><Icon name="download" size={17}/>{t("导出研究迁移包")}</a><small>{t("来源与检索、映射、边界、回执、判断规则、RO-Crate及离线核对脚本")}</small></div><details className="receipt-details"><summary>{t("来源与版本指纹")}</summary><code>{asset.sha256}</code>{asset.sources.map((s:any)=><p key={s.id}><a href={s.url} target="_blank" rel="noreferrer">[{s.id}] {s.title}</a><small> · {s.retrieval_scope}{t("· 全文未读")}</small></p>)}</details>
  </div>
}
