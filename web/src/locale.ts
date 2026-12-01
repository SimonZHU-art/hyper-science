import {english} from './messages.en'

export type Language = 'zh-CN' | 'en'
const key = 'hs-interface-language'
let current: Language = localStorage.getItem(key) === 'en' ? 'en' : 'zh-CN'
updateDocument()

export function getLanguage() {
  return current
}

export function setLanguage(language: Language) {
  current = language
  updateDocument()
  localStorage.setItem(key, language)
}

function updateDocument() {
  document.documentElement.lang = current
  document.title = 'Hyper Science · ' + t('科研工作台')
}

export function t(message: string, args: unknown[] = []) {
  const template = current === 'en' && Object.hasOwn(english, message) ? english[message] : message
  return args.length ? template.replace(/\{(\d+)\}/g, (part, index) => Number(index) < args.length
    ? String(args[Number(index)] ?? '') : part) : template
}
