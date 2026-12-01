export interface Brief { title: string; question: string; goal: string; baseline: string; constraints: string }
export interface Variable { role: string; name: string; unit: string; scale: number }
export interface ApplicabilityCondition { key: string; value: 'present'|'absent'|'unknown'; reason: string }
export type FrameRole = 'structure'|'component'|'process'|'state'|'parameter'|'observable'|'unknown'
export type FrameDirection = 'promotes'|'inhibits'|'associates'|'unknown'
export interface FrameReviewItem {
  id: string; kind: 'entity'|'variable'|'relation'|'resource'|'feedback'|'time_scale'|'space_scale'|'constraint'|'goal'|'baseline'|'observable';
  label: string; basis: 'assumption'|'unknown'|'question'|'material'; unit: string;
  evidence?: {source_id: string; locator: string; quote: string} | null;
  question_quote?:string|null;
  conflict_with?: string | null;
  target_term?:string|null;
  target_type?:FrameRole|null;
  target_aliases?:string[];
  target_relation?:{from_item:string;to_item:string;direction:FrameDirection}|null;
}
export interface Frame {
  kind?: 'linear_transport'|'open_problem'; entities?:string[]; relations?:string[]; observables?:string[];
  id?: string; version?: number; confirmed?: boolean;
  domain: string; variables: Variable[]; relationship: string;
  linearity: string; steady: string; parameter_fixed: string;
  assumptions: string; unknowns: string[];
  review_items?: FrameReviewItem[];
  applicability?: ApplicabilityCondition[];
}
export interface TopicDraft {
  id: string;
  brief: Omit<Brief, 'question'> | null;
  frame: (Frame & {kind:'open_problem'; entities:string[]; relations:string[]; observables:string[]}) | null;
  checks: Record<'brief' | 'frame', {status:'ready_for_review' | 'needs_edit'; issues:string[]}>;
  grounding?:{brief?:{focus_quote:string}};
}
export interface TopicAdoption {
  brief_draft_id?: string;
  frame_draft_id?: string;
}
export interface SourceSpan {
  locator:string; text:string; reading_scope?:string; formula_label?:string;
  table_row?:{
    label:string; caption:string; row:number; columns:string[]; values:string[]; notes_locator:string|null;
  };
}
export interface PdfTablePage {
  page:number;
  draft?:{sha256:string;tables:{number:number;cells:(string|null)[][]}[]};
  reviews:{seq:number;label:string;draft_number:number|null}[];
}
export interface Source {
  id: string; name: string; mime: string; sha256: string; rights: string; nature: string;
  pages: SourceSpan[]; gaps: string[];
  ocr_pages?: {page:number;draft:{text:string;sha256:string;lines:{confidence:number}[]};reviewed?:{locator:string;text:string}}[];
  pdf_tables?:PdfTablePage[];
  dataset: { count: number; preview: { drive: number; flow: number }[] } | null;
  metadata: Record<string, any>;
}
export interface Candidate {
  negative_match?:{finding_id:string;candidate_id:string;reason:string;revisit_when:string};
  condition_state?:{version:number;status:string;rules:BoundaryRuleResult[]};
  negative_state_key?:string|null;
  linked_negative_state_key?:string|null;
  linked_negative_repeat?:LinkedNegativeReview;
  trial_state_key?:string|null;
  trial_counts?:{registered:number;completed:number};
  transfer_version?:number; transfer_sha256?:string; transfer_state_key?:string|null; transfer_assessment?:any; composition?:any;
  prior_work?:any; study?:any; study_revision?:number;
  possible_negative_repeat?:{finding_id:string;candidate_id:string;reason:string;revisit_when:string;match?:'semantic_review';
    source_relation?:'same_publication'|'linked_publication_versions';finding_kind?:string};
  origin?:string; discovery_id?:string; native_mechanism?:any; target_profile?:any; proposal?:any; judgment?:any; challenge?:any; priority?:number;
  id: string; frame_id: string; mechanism: Record<string, any>;
  mapping: { role: string; source_name: string; target_name: string; source_unit: string; target_unit: string }[];
  gates: { formal_status: string; judgment_status: string; results: Record<string, string>; gaps: string[] };
  decision: string; decision_reason: string; revisit_when?: string; source_relation: string;
  increment: { status: string; statement: string }; recommended_prediction: string; recommended_refutation: string;
  model_advice?: { model:string; mapping_rationale:string; hypothesis:string; key_risks:string[]; prediction:string; refutation:string; novelty_caveat:string };
}
export interface LinkedNegativeReview {
  prior_card:string;prior_source_key:string;scope:string;reason:string;
  scope_kind?:'composition'|'calibration'|'method';current_component_id?:string;prior_component_id?:string;
  revisit_when:string;conditions?:string|string[]|Record<string,unknown>;
}
export interface BoundaryRuleResult {
  id:string;label:string;status:string;reason:string;minimum_evidence:string;
  required?:'present'|'absent'|number[];observed?:'present'|'absent'|number;unit?:string;observation_reason?:string;
  evidence?:{source_name:string;locator:string};
}
export interface Run {
  id: string; state: string; plan_id: string; created: number;
  result: Record<string, any> | null; attempts: Record<string, any>[];
  meter: Record<string, any>; events: Record<string, any>[];
}
export interface DiscoveryRoundSummary {
  id: string; frame_id: string; frame_version: number; state: string; created: number;
  revisit_task_id?:string|null;
}
export interface RevisitBranch {
  task_id:string; original_candidate_id:string; original_discovery_id:string|null; original_title:string;
  original_frame_version:number; frame_version:number; reason:string; sha256:string;
  evidence:{source_id:string;locator:string}|null;
}
export interface Detail {
  discoveries?:any[];
  discovery_history?:DiscoveryRoundSummary[];
  project: Brief & { id: string; created: number; updated: number };
  frame: Frame; candidates: Candidate[]; sources: Source[];
  plans: Record<string, any>[]; runs: Run[]; assets: Record<string, any>[];
  events: { kind: string; detail: string; created: number }[];
}
