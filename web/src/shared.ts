import {getLanguage, t} from './locale'
import type { Brief, Candidate, Frame, FrameDirection, FrameRole } from './types'
export const STEPS=['课题定义','问题结构','迁移候选','验证工作台','研究资产']
export const DOMAIN_LABEL:Record<string,string>={hydraulic:'流体 / 线性输送',electrical:'电路 / 线性传输',generic:'通用线性传输',unknown:'领域尚未确定'}
export const frameRoleLabels:Record<FrameRole,string> = {
  structure:'结构',component:'组成部分',process:'过程',state:'状态',parameter:'参数',observable:'观测量',unknown:'待辨别',
}
export const frameDirections:Record<FrameDirection,string> = {promotes:'促进',inhibits:'抑制',associates:'关联',unknown:'方向待核'}
export const EMPTY_BRIEF:Brief={title:'',question:'',goal:'',baseline:'',constraints:''}
export const EXAMPLE:Brief={title:'语言模型局部受扰后的功能维持',question:'为什么移除语言模型的单个注意力头后，任务表现可能没有明显下降？希望主动寻找其他学科的机制，比较不同解释并提出可检验的实验。',goal:'获得有出处、有边界和竞争预测的跨领域研究候选。',baseline:'单组件消融与输出分数比较；已有工作重合情况待检索。',constraints:'先使用小型开放权重模型；时间和算力有限，实际实验另行确认。'}
export const date=(timestamp:number)=>new Date(timestamp*1000).toLocaleString(getLanguage(),{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})
export function retryMessage(until?:number) {
  if(until===undefined||until<=Date.now()/1000)return ''
  const time=new Date(until*1000)
  if(!Number.isFinite(time.getTime()))return ''
  return t('可在 {0} 后重试',[time.toLocaleString(getLanguage(),{
    month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',
  })])
}
export const num=(v:number|null|undefined)=>v==null?t("未定义"):Number(v).toPrecision(4)
export const frameBody=(f:Frame)=>Object.fromEntries(Object.entries(f).filter(([k])=>!['id','version','confirmed'].includes(k)))
export const matchesCandidateAsset=(asset:Record<string,any>, candidate:Candidate)=>asset.candidate_id===candidate.id&&
  (asset.transfer_state_key||null)===(candidate.transfer_state_key||null)&&
  (asset.trial_state_key||null)===(candidate.trial_state_key||null)&&
  (asset.negative_state_key||null)===(candidate.negative_state_key||null)&&
  (asset.linked_negative_state_key||null)===(candidate.linked_negative_state_key||null)

export const stateLabel: Record<string, string> = { met: '形式满足', not_met: '不满足', unknown: '待补证',
  queued: '排队中', running: '验证中', completed: '已完成', failed: '执行失败', cancelled: '已取消', denied: '权限已撤销',
  adopt: '已选择', park: '已暂存', reject: '已否决', needs_evidence: '需补证', undecided: '待选择' }
