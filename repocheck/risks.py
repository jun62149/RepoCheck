from collections import Counter

from pydantic import BaseModel

from .models import Finding, ScanResult


SEVERITY = {"high": 0, "medium": 1, "low": 2, "info": 3}
CATEGORY = {"sensitive_information": 0, "hardcoded_path": 1, "windows_script": 2}
ADVICE = {
    "SEC005": "确认 dotenv 是否应入库，提交无敏感值的模板，并由部署环境注入配置。",
    "SEC004": "人工确认私钥标记。若存在实际私钥，撤销并轮换，再检查历史提交。",
    "WIN001": "核对启动步骤是否依赖该脚本，补充 POSIX、容器或跨平台运行方式。",
}
CREDENTIAL_ADVICE = "人工确认疑似凭据。若有效，先撤销或轮换，再迁移到秘密管理或环境变量。"


class Recommendation(BaseModel):
    rule_id: str
    severity: str
    message: str


class RiskSummary(BaseModel):
    total: int
    by_severity: dict[str, int]
    by_category: dict[str, int]
    by_rule: dict[str, int]
    affected_files: int
    affected_files_lower_bound: bool
    truncated: bool
    major_findings: list[Finding]
    recommendations: list[Recommendation]


def recommendation(item: Finding) -> str:
    if item.rule_id in ADVICE:
        return ADVICE[item.rule_id]
    if item.category == "sensitive_information":
        if item.disposition == "context_only":
            return "保留格式匹配作为上下文线索。核对样例、规则或测试数据的用途。"
        if item.severity == "low":
            return "核对该字面量是否承担凭据用途。确认后再采取凭据处置措施。"
        return CREDENTIAL_ADVICE
    if item.severity == "info":
        return "核对该路径是否为示例、模拟值或已约定的运行环境路径。"
    return "将主机绝对路径改为相对路径、配置值或环境变量，并在目标平台复核。"


def summarize_risks(report: ScanResult) -> RiskSummary | None:
    if report.status == "failed":
        return None
    findings = sorted(report.findings, key=lambda item: (
        SEVERITY[item.severity], CATEGORY[item.category], item.rule_id, item.path,
        item.line or 0, item.evidence, item.file_type or "", item.certainty, item.message,
    ))
    counts = Counter(item.rule_id for item in findings)
    actions: dict[str, Recommendation] = {}
    for item in findings:
        actions.setdefault(item.rule_id, Recommendation(rule_id=item.rule_id, severity=item.severity,
                                                        message=recommendation(item)))
    paths = {item.path for item in findings}
    truncated = bool(report.coverage.skipped.get("finding_limit"))
    return RiskSummary(
        total=len(findings),
        by_severity={key: sum(item.severity == key for item in findings) for key in SEVERITY},
        by_category={key: sum(item.category == key for item in findings) for key in CATEGORY},
        by_rule=dict(sorted(counts.items())),
        affected_files=len(paths),
        affected_files_lower_bound=report.status == "partial" or truncated or any(
            path == "[REDACTED]" or path.endswith("…") or "�" in path for path in paths
        ),
        truncated=truncated, major_findings=findings[:6], recommendations=list(actions.values()),
    )
