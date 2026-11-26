export type Severity = 'high' | 'medium' | 'low' | 'info'
export type Category = 'sensitive_information' | 'hardcoded_path' | 'windows_script'
export type Topic = 'installation' | 'configuration' | 'startup'
export type Notice = { code: string; message: string }

export interface Finding {
  category: Category
  severity: Severity
  certainty: 'observed' | 'suspected'
  confidence?: 'high' | 'medium' | 'low' | null
  disposition?: 'actionable' | 'review' | 'context_only'
  context?: 'documentation' | 'usage' | 'test_fixture' | 'synthetic_test' | 'rule_definition'
    | 'container' | 'platform_fallback' | 'runtime' | null
  rule_id: string
  path: string
  line: number | null
  file_type: string | null
  evidence: string
  message: string
}

export interface ProjectFile {
  path: string
  kind: string
  rule_id: string
}

export interface Completeness {
  readmes: { path: string; sections: Topic[] | null; section_evidence: Partial<Record<Topic, ('heading' | 'command')[]>> | null }[]
  dependency_manifests: ProjectFile[]
  startup_entries: ProjectFile[]
  cross_platform_files: ProjectFile[]
}

export interface Score {
  score_version: string
  total: number
  maximum: number
  grade: 'good' | 'basic' | 'improve' | 'priority' | 'provisional'
  confidence: 'static' | 'provisional'
  dimensions: { id: string; score: number; maximum: number; reasons: { code: string; kind: string; points: number; message: string }[] }[]
}

export interface RiskSummary {
  total: number
  by_severity: Record<Severity, number>
  by_category: Record<Category, number>
  by_rule: Record<string, number>
  affected_files: number
  affected_files_lower_bound: boolean
  truncated: boolean
  major_findings: Finding[]
  recommendations: { rule_id: string; severity: Severity; message: string }[]
}

export interface ScanReport {
  scan_rule_version: string
  status: 'completed' | 'partial' | 'failed'
  repository: { url: string; owner: string; name: string } | null
  commit_sha: string | null
  started_at: string
  finished_at: string
  coverage: { entries_seen: number; regular_files_seen: number; files_read: number; text_files_scanned: number; bytes_read: number; tree_complete: boolean; skipped: Record<string, number> }
  completeness: Completeness
  findings: Finding[]
  warnings: Notice[]
  error: Notice | null
  score: Score | null
  risk_summary: RiskSummary | null
  report_id: string | null
}

export interface Advice {
  summary: string
  actions: { priority: number; title: string; detail: string }[]
  preparation: string[]
  manual_checks: string[]
}
