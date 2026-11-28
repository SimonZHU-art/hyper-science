export type Language = 'zh' | 'en';
export type Translate = (zh: string, en: string) => string;
export type Condition = 'present' | 'absent' | 'unknown';
export interface Entity { id: string; label: string; role_type?: string | null; [key: string]: unknown }
export interface Observable {
  entity_id: string; unit: string | null;
  unit_check?: { status: string; evidence: { quote: string }[] };
  [key: string]: unknown;
}
export interface Frame {
  target_field: string; entities: Entity[]; observables: Observable[];
  conditions?: Record<string, Condition>;
  relations?: { id: string; from: string; to: string; [key: string]: unknown }[];
  [key: string]: unknown;
}
export interface TopicSummary { topic_id: string; title: string; original_question: string; created_at: string }
export interface SourceReference { source_id: string; external_id: string; version: number }
export interface SourceVersion extends SourceReference {
  content_sha256: string; created_at: string;
  source: { id: string; title: string; field: string; reading_scope: string; abstract?: string | null; excluded?: boolean; nature?: string; [key: string]: unknown };
}
export interface ConfirmedVersion { version: number; draft_revision: number; confirmed_by: string; confirmed_at: string }
export interface Topic extends TopicSummary {
  frame_id: string; brief: Record<string, unknown>;
  draft: { revision: number; frame: Frame };
  confirmed_versions: ConfirmedVersion[]; current_sources: SourceReference[];
}
export interface Snapshot extends ConfirmedVersion {
  topic_id: string; frame_id: string; original_question: string;
  frame: Frame; sources: SourceVersion[];
}
