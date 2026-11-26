from typing import Literal

from pydantic import BaseModel

from .models import ScanResult


SCORE_VERSION = "1.1"
RUNTIMES = {"python", "node", "go", "java", "rust", "dotnet", "ruby", "php", "node_package_script"}


class Reason(BaseModel):
    code: str
    kind: Literal["evidence", "missing", "risk", "not_applicable", "coverage"]
    points: int
    message: str


class Dimension(BaseModel):
    id: str
    score: int
    maximum: int
    reasons: list[Reason]


class ReadinessScore(BaseModel):
    score_version: str = SCORE_VERSION
    total: int
    maximum: int = 100
    grade: Literal["good", "basic", "improve", "priority", "provisional"]
    confidence: Literal["static", "provisional"]
    dimensions: list[Dimension]


def dimension(id: str, maximum: int, *reasons: Reason) -> Dimension:
    # Each reason records the effective contribution after the dimension floor.
    score = 0
    applied = []
    for item in reasons:
        next_score = max(0, min(maximum, score + item.points))
        applied.append(item.model_copy(update={"points": next_score - score}))
        score = next_score
    return Dimension(id=id, score=score, maximum=maximum, reasons=applied)


def reason(code: str, kind: Literal["evidence", "missing", "risk", "not_applicable", "coverage"],
           points: int, message: str) -> Reason:
    return Reason(code=code, kind=kind, points=points, message=message)


def award(code: str, present: bool, points: int, found: str, missing: str) -> Reason:
    return reason(code, "evidence" if present else "missing", points if present else 0,
                  found if present else missing)


def score_scan(report: ScanResult) -> ReadinessScore | None:
    if report.status == "failed":
        return None

    inventory = report.completeness
    topics = {topic for readme in inventory.readmes for topic in readme.sections or []}
    partial = report.status == "partial"
    document = dimension(
        "documentation", 20,
        award("README", bool(inventory.readmes), 8, "发现 README。", "可见文件中未发现 README。"),
        award("INSTALL", "installation" in topics, 4, "发现安装线索。", "未获得安装线索。"),
        award("CONFIGURE", "configuration" in topics, 4, "发现配置线索。", "未获得配置线索。"),
        award("RUN_DOC", "startup" in topics, 4, "发现启动说明线索。", "未获得启动说明线索。"),
    )
    if inventory.dependency_manifests:
        dependency = reason("MANIFEST", "evidence", 15, "发现已识别的依赖清单或锁文件。")
    elif any(item.kind in RUNTIMES for item in inventory.startup_entries):
        dependency = reason("MANIFEST", "missing", 0, "存在运行时入口线索，未发现受支持的依赖清单。")
    else:
        dependency = reason("MANIFEST_SCOPE", "not_applicable", 15,
                            "缺少适用生态线索，按中性分处理。")
    startup = dimension(
        "startup", 20,
        award("ENTRY", bool(inventory.startup_entries), 14, "发现候选启动入口。", "未获得候选启动入口。"),
        award("RUN_GUIDE", "startup" in topics, 6, "README 提供启动说明线索。", "未获得 README 启动线索。"),
    )

    scripts = any(item.category == "windows_script" for item in report.findings)
    alternative = bool(inventory.cross_platform_files) or any(
        item.kind == "posix_shell" for item in inventory.startup_entries
    )
    path_rules = {item.rule_id for item in report.findings if item.category == "hardcoded_path"
                  and item.severity != "info" and item.disposition != "context_only"}
    portability_reasons = [reason("PLATFORM_BASE", "evidence" if alternative else "missing", 20,
                                  "发现其他平台或容器启动线索。" if alternative
                                  else "跨平台维度按可见风险评估，缺少可核对的替代入口线索。")]
    if scripts and not alternative:
        portability_reasons.append(reason("WINDOWS_ONLY_SIGNAL", "risk", -4,
                                          "发现 Windows 相关脚本，且缺少替代入口线索，需核对启动链。"))
    if path_rules:
        portability_reasons.append(reason("HOST_PATHS", "risk", -min(12, 4 * len(path_rules)),
                                          "业务语境中的绝对路径按不同规则扣分，文档和示例路径除外。"))
    elif any(item.category == "hardcoded_path" for item in report.findings):
        portability_reasons.append(reason("DOC_PATHS", "evidence", 0, "可见路径命中位于文档或示例。"))
    portability = dimension("portability", 20, *portability_reasons)

    sensitive = [item for item in report.findings if item.category == "sensitive_information"
                 and item.disposition != "context_only"]
    security_reasons = [reason("VISIBLE_SECURITY", "coverage", 25,
                               "以可见静态证据计算。规则扫描无法保证不存在敏感信息。")]
    if any(item.severity == "high" for item in sensitive):
        security_reasons.append(reason("CREDENTIAL_SIGNAL", "risk", -20,
                                       "存在高风险疑似凭据，需由维护者确认。按等级只扣一次。"))
    if any(item.severity == "medium" for item in sensitive):
        security_reasons.append(reason("TRACKED_ENV", "risk", -5,
                                       "存在入库 dotenv 事实，需确认内容与版本控制策略。"))
    if partial:
        security_reasons.append(reason("SECURITY_NOT_COVERED", "coverage", -10,
                                       "扫描覆盖不完整，最多暂缓计入 10 分安全性分值。"))
    security = dimension("security", 25, *security_reasons)

    dimensions = [document, dimension("dependencies", 15, dependency), startup, portability, security]
    total = sum(item.score for item in dimensions)
    grade = ("provisional" if partial else "good" if total >= 90 else "basic" if total >= 75
             else "improve" if total >= 60 else "priority")
    return ReadinessScore(total=total, grade=grade, confidence="provisional" if partial else "static",
                          dimensions=dimensions)
