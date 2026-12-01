import {t} from './locale'
import type { ReactNode } from 'react'
import { useState } from 'react'

import {
  Archive, ArrowDown, ArrowLeft, ArrowRight, BookOpen, Check, ChevronDown, ChevronLeft, ChevronRight,
  CircleAlert, CircleHelp, Clock3, Download, ExternalLink, FileText, FlaskConical, FolderOpen,
  GitFork, Layers3, Link2, ListFilter, Menu, Network, Pencil, Plus, RotateCw, Search, ShieldCheck,
  SlidersHorizontal, Square, Upload, X, type LucideIcon,
} from 'lucide-react'

const icons: Record<string, LucideIcon> = {
  archive: Archive, arrow: ArrowRight, back: ArrowLeft, down: ArrowDown, check: Check,
  chevron: ChevronDown, previous: ChevronLeft, next: ChevronRight, info: CircleHelp, alert: CircleAlert,
  clock: Clock3, download: Download, external: ExternalLink, file: FileText, flask: FlaskConical,
  folder: FolderOpen, fork: GitFork, layers: Layers3, link: Link2, filter: ListFilter, menu: Menu,
  network: Network, edit: Pencil, plus: Plus, search: Search, shield: ShieldCheck, settings: SlidersHorizontal,
  stop: Square, upload: Upload, close: X, book: BookOpen, repeat: RotateCw,
}

export function Icon({ name, size = 20, className = '' }: { name: string; size?: number; className?: string }) {
  const Glyph = icons[name] ?? Layers3
  return <Glyph size={size} strokeWidth={1.75} className={className} aria-hidden="true" />
}

export function IconButton({ icon, label, onClick, disabled, className = '' }: {
  icon: string; label: string; onClick: () => void; disabled?: boolean; className?: string
}) {
  return <button type="button" className={`icon-button ${className}`} aria-label={label} title={label}
    onClick={onClick} disabled={disabled}><Icon name={icon} size={18}/></button>
}

export function Badge({ children, tone = 'neutral' }: { children: ReactNode; tone?: string }) {
  return <span className={'badge ' + tone}>{children}</span>
}

export function Empty({ icon = 'layers', title, children }: { icon?: string; title: string; children: ReactNode }) {
  return <div className="empty"><span className="empty-icon"><Icon name={icon} size={28} /></span><h3>{title}</h3><div>{children}</div></div>
}

export function Notice({ children, tone = 'info' }: { children: ReactNode; tone?: string }) {
  return <div className={'notice ' + tone}><Icon name={tone === 'success' ? 'check' : 'info'} size={18} /><div>{children}</div></div>
}

export function SectionTitle({ title, description, action }: { eyebrow: string; title: string; description?: string; action?: ReactNode }) {
  return <div className="section-heading"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</div>
}


export function ResultChart({ points, xName = t("驱动量"), yName = t("通量") }: { points: any[]; xName?: string; yName?: string }) {
  const [holdoutOnly, setHoldoutOnly] = useState(false)
  const data = holdoutOnly ? points.filter(p => p.partition === 'holdout') : points
  if (!data.length) return null
  const w = 760, h = 290, pad = { l: 68, r: 25, t: 20, b: 47 }
  const xs = data.map(p => p.drive), ys = data.flatMap(p => [p.observed, p.prediction, p.baseline])
  const xmin = Math.min(...xs), xmax = Math.max(...xs), ymin = Math.min(0, ...ys), ymax = Math.max(...ys)
  const x = (v: number) => pad.l + (v - xmin) / (xmax - xmin || 1) * (w - pad.l - pad.r)
  const y = (v: number) => h - pad.b - (v - ymin) / (ymax - ymin || 1) * (h - pad.t - pad.b)
  const line = (key: string) => data.map(p => `${x(p.drive)},${y(p[key])}`).join(' ')
  return <div className="chart"><div className="chart-toolbar"><strong>{t("观测与预测")}</strong><div className="segmented"><button className={!holdoutOnly ? 'active' : ''} onClick={() => setHoldoutOnly(false)}>{t("全部数据")}</button><button className={holdoutOnly ? 'active' : ''} onClick={() => setHoldoutOnly(true)}>{t("仅留出段")}</button></div></div>
    <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={t("观测值、候选预测与基线在驱动量上的比较曲线")}>
      {Array.from({ length: 5 }, (_, i) => { const v = ymin + (ymax - ymin) * i / 4; return <g key={i}><line x1={pad.l} x2={w - pad.r} y1={y(v)} y2={y(v)} stroke="#e8edf0" /><text x={pad.l - 12} y={y(v) + 4} textAnchor="end" fill="#82909d" fontSize="11">{v.toPrecision(3)}</text></g> })}
      <polyline points={line('baseline')} fill="none" stroke="#b3bcc5" strokeWidth="2" strokeDasharray="6 5" />
      <polyline points={line('prediction')} fill="none" stroke="#187c70" strokeWidth="2.5" />
      {data.map((p, i) => <circle key={i} cx={x(p.drive)} cy={y(p.observed)} r={p.partition === 'holdout' ? 4 : 3} fill={p.partition === 'holdout' ? '#dd9b41' : '#405b76'}><title>{`${xName}: ${p.drive}; ${yName}: ${p.observed}; ${p.partition === 'holdout' ? t("留出") : t("训练")}`}</title></circle>)}
      <text x={pad.l} y={h - 14} fill="#82909d" fontSize="11">{xmin.toPrecision(3)}</text><text x={w - pad.r} y={h - 14} textAnchor="end" fill="#82909d" fontSize="11">{xmax.toPrecision(3)}</text>
      <text x={w / 2} y={h - 10} textAnchor="middle" fill="#657586" fontSize="12">{xName}</text>
    </svg><div className="chart-legend"><span><i style={{ background: '#405b76' }} />{t("训练观测")}</span><span><i style={{ background: '#dd9b41' }} />{t("留出观测")}</span><span><i style={{ background: '#187c70' }} />{t("候选预测")}</span><span><i style={{ background: '#b3bcc5' }} />{t("基线")}</span></div>
  </div>
}
