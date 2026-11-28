import type { SourceVersion, Translate } from './types';

export default function SourcePanel({ sources, historical, disabled, t, onToggle }: {
  sources: SourceVersion[]; historical: boolean; disabled: boolean; t: Translate; onToggle: (source: SourceVersion) => void;
}) {
  return <section className="paper source-panel" aria-labelledby="sources-heading">
    <div className="section-heading"><h2 id="sources-heading"><span className="section-index">03</span>{t('来源与阅读范围', 'Sources & reading scope')}</h2><span className="badge">{historical ? t('此版本的来源', 'Sources pinned to this version') : t('当前来源', 'Current sources')}</span></div>
    <p className="hint">{t('摘要和题录提供的证据不同。这里记录实际读到了哪里，不把题录当作全文。', 'An abstract and a bibliographic record support different claims. Keep the actual reading scope visible.')}</p>
    {!sources.length && <p className="empty-inline">{t('还没有来源。当前可用教学示例查看来源记录；文献发现将在后续加入。', 'No sources yet. The teaching example includes source records; literature discovery comes later.')}</p>}
    {sources.map(item => <article className={`source-row ${item.source.excluded ? 'excluded' : ''}`} key={item.source_id}>
      <div className="source-meta"><span>{item.external_id} · v{item.version}</span><span>{item.source.field}</span></div>
      <h3>{item.source.title}</h3>
      <div className="badge-row"><span className="badge">{item.source.reading_scope === 'abstract_only' ? t('仅摘要', 'Abstract only') : t('仅题录', 'Metadata only')}</span>
        {item.source.nature === 'synthetic_demo' && <span className="badge caution">{t('合成教学示例', 'Synthetic teaching example')}</span>}
        {item.source.excluded && <span className="badge caution">{t('已排除', 'Excluded')}</span>}
      </div>
      {item.source.reading_scope === 'abstract_only' && item.source.abstract ? <p className="source-abstract">{item.source.abstract}</p> : <p className="hint">{t('没有可读摘要，不能用来支持机制引文。', 'No readable abstract is available to support a mechanism quote.')}</p>}
      {!historical && <button className="text-button" disabled={disabled} onClick={() => onToggle(item)}>{item.source.excluded ? t('恢复纳入', 'Include again') : t('排除此来源', 'Exclude source')}</button>}
    </article>)}
    {!!sources.length && !historical && <p className="footnote">{t('排除操作会保存新的来源版本。已确认框架仍保留当时的来源；另存框架修订并确认，才会采用更新。', 'Exclusion saves a new source version. Confirmed frames keep their original sources. Save a new draft revision and confirm it to adopt updates.')}</p>}
  </section>;
}
