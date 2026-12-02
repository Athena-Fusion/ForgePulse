"""Conservative, offline recognition of coating-line shift observations."""
import re
from dataclasses import dataclass

# Each family maps to the same stable fault-mode IDs as the diagnosis engine.
TERMS = {
    "FM-001": ("二区温度", "二区温控", "烘箱温度", "烘温", "超温", "温漂", "温控", "温度"),
    "FM-002": ("张力", "摆辊", "松带"),
    "FM-003": ("风机", "风量", "风频", "排风", "变频器"),
    "FM-004": ("清辊", "擦辊", "辊面", "辊筒", "粘辊", "驱动电流", "机械阻力"),
    "FM-005": ("膜厚", "涂层厚度", "厚薄", "厚度"),
}
NEGATIVE = re.compile(r"(未见|并无|未再|未发现|未出现|无明显|没有|没见|没出现|没异常|不再|并未|未(?:偏|过|下降|升高|降低|波动|报警|超|发生|发现)|排除|无(?!法|规律|规则)|正常|平稳)")
UNCERTAIN = re.compile(r"疑似|怀疑|待查|待核|可能|不确定|未确认|未排除|不排除|未能排除|不能排除|无法排除|无法确认|待确认|待检查|是否|未证实|待证实|未核实|有待验证|若出现|如出现|风险|有可能")
PERSISTING = re.compile(r"未解除|未复位|未恢复|没恢复|未解决|未消除|未回稳|未消失|仍不正常|恢复失败")
RECOVERY = re.compile(r"恢复|已复位|已消除|回稳|已解决|已消失|已消退")
OBSERVED = re.compile(r"异常|故障|超温|波动|抖动|跳动|振荡|摆动|偏[高低]|过[高低]|不稳|滞后|下降|升高|降低|漂移|温漂|不足|报警|跳变|未达标|粘|污染|脏|条纹|超[限差]|断带|松带|不均|偏差|过载|突升|失稳")
ACTION = re.compile(r"检查|清辊|擦辊|更换|复位|校验|调整|换卷|换料")
TENSION_PROFILE = r"(?:横向|横幅)?张力(?:横向|横幅)?(?:分布|剖面)"
WEB_DEFECT = re.compile(r"打皱|起皱|褶皱|白点|烘裂|裂纹|划痕|断纸|断带|跑偏|"
                        + TENSION_PROFILE + r"(?:明显|持续)?(?:偏斜|不均|异常|波动)")
SURFACE_FINDING = re.compile(r"发现|可见|出现|存在|检出|观察到|仍有")
SURFACE_INSTRUCTION = re.compile(r"排查|留意|关注|检查|针对|处理|消除")
CONDITIONAL = re.compile(r"如果|假如|一旦|若|如(?:有|遇|发现|出现|检出)")
INSTRUCTION = re.compile(
    r"预防|防止|避免|(?:请|建议|务必|需要|下班需)(?:先|重点|继续)?"
    r"(?:检查|排查|核对|记录|观察|确认|关注|留意)|^(?:注意|留意|关注)(?!到)"
    r"|^(?:排查|核对|检查|记录)(?!发现|到|显示|表明|中|上|可见|确认|后发现|时发现)"
)
MISSING_MEASUREMENT = re.compile(
    r"(?:读数|采样|数据|记录)(?:缺失|缺测|未提供|未收到)|(?:无|没有|暂无)(?:有效)?(?:读数|数据|采样)(?:$|可供|可用)"
    r"|未收到.*(?:记录|数据|原件)$"
)
OUTSIDE_NORMAL = re.compile(r"(?:低于|高于|超出|偏离)(?:了)?(?:正常|常规)(?:值|范围|区间|上限|下限|水平)?")
NEGATED_EVENT = re.compile(r"(?:未收到|没收到|未触发|未报出|未上报).*报警|(?:尚未|未能|未|没有)复现")
ZERO_COUNT = re.compile(r"(?:数(?:量)?)?(?:为|是|[：:])(?:零|0)(?![.\d])")
SIGNAL_CHANGE = r"(?:持续|仍然|明显|仍|有)?(?:" + OBSERVED.pattern + ")"
LOW_READING = r"(?:偏低|过低|低于|低过|不足|下降|降低|下滑|跌破|低)"
HIGH_READING = r"(?:偏高|过高|高于|超过上限|超上限|升高|增高|过载)"
ROLLER_RESISTANCE = re.compile(r"(?:辊面|辊筒|过辊|滚筒)(?:上|有|出现|明显|存在|严重|检测到)*(?:粘|黏|脏|污染|沾料|油污)|粘辊|机械阻力(?:偏大|过大|增加|增大|升高)")


# Keep the original note in evidence. Only affirmative clauses participate in
# English keyword matching, so a mentioned alarm need not be an observed one.
_EN_HYPOTHETICAL = re.compile(r"\b(if|unless|might|may|could|possibly|suspect(?:ed)?|unconfirmed)\b", re.I)
_EN_INSTRUCTION = re.compile(r"^\s*(?:please\s+)?(?:check|inspect|monitor|verify|watch|record|investigate)\b", re.I)
_EN_NEGATIVE = re.compile(
    r"\b(?:no|none|never|without|not|normal|stable|unavailable|missing|absent|resolved|cleared|recovered)\b"
    r"|n['’]t\b", re.I,
)


_EN_CHANGE = re.compile(
    r"\b(?:alarm(?:s|ed)?|fault|abnormal|unstable|instability|oscillat\w*|fluctuat\w*|"
    r"deviat\w*|drift\w*|drop(?:ped|s)?|fell|rose|rising|increas\w*|decreas\w*|"
    r"below|above|outside|exceed\w*|uneven|buildup|overload\w*|low|high|lag\w*)\b", re.I,
)
_EN_ABNORMAL_RANGE = re.compile(r"\b(above|below|outside) (?:the )?normal\b", re.I)
_EN_PERSISTING = re.compile(r"\bnot (?:yet )?(?:stable|normal|recovered|cleared|resolved)\b", re.I)
_EN_CLAUSE = re.compile(r"\b(?:but|whereas|while)\b|,|\band (?=[\w -]{1,64} (?:rose|fell|dropped|increased|decreased)\b)", re.I)


EN_SUBJECTS = {
    "FM-001": r"temperature(?:s)?|dryer|oven|heater|thermal",
    "FM-002": r"tension|dancer",
    "FM-003": r"fan(?:s)?|airflow|air flow|exhaust",
    "FM-004": r"drive current|motor current|roller(?:s)?|mechanical resistance",
    "FM-005": r"thickness",
}
_CHINESE = re.compile(r"[\u3400-\u9fff]")


_ZONE_NUMBER = r"(?:\d+|[一二两三四五六七八九十百零〇]+)"
_EN_ZONE = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)"
_ZONE_CLAIM = re.compile(
    rf"(?:第?({_ZONE_NUMBER}(?:[、和及与]{_ZONE_NUMBER})*)[区段])"
    rf"|(?:\bzones?\s*#?\s*({_EN_ZONE}(?:(?:\s+and\s+|\s*/\s*){_EN_ZONE})*)\b)"
    r"|(?:\bZ(\d+)\b)", re.I,
)


def _only_other_zones(text: str) -> bool:
    zones = [next(part for part in match.groups() if part is not None)
             for match in _ZONE_CLAIM.finditer(text)]
    return bool(zones) and not any(
        part.strip().casefold() in {"二", "两", "two"} or re.fullmatch(r"0*2", part.strip())
        for zone in zones for part in re.split(r"[、和及与/]|\s+and\s+", zone, flags=re.I)
    )


def language_sections(note: str):
    """Preserve punctuation and join adjacent fragments from the same language."""
    fragments = re.split(r"(?<=[，,。；;！？!?\n])|(?<=\.)(?=\s|[\u3400-\u9fff])", note)
    parts = []
    chinese = None
    for part in fragments:
        if not part.strip():
            if parts:
                parts.append(part)
            continue
        current = bool(_CHINESE.search(part))
        if parts and current != chinese:
            yield chinese, "".join(parts).strip()
            parts = []
        chinese = current
        parts.append(part)
    if parts:
        yield chinese, "".join(parts).strip()


def english_findings(note: str, point_aliases: dict[str, list[str]]):
    for sentence in re.split(r"(?<=[.!?;])\s*|\n+", note):
        if sentence.endswith("?") or _EN_HYPOTHETICAL.search(sentence):
            continue
        for clause in _EN_CLAUSE.split(sentence):
            if _EN_INSTRUCTION.search(clause):
                continue
            finding = _EN_ABNORMAL_RANGE.sub(r"\1 range", clause)
            finding = _EN_PERSISTING.sub("unstable", finding)
            if _EN_NEGATIVE.search(finding) or not _EN_CHANGE.search(finding):
                continue
            for mode, subject in EN_SUBJECTS.items():
                names = [subject, *(re.escape(alias) for alias in point_aliases.get(mode, []))]
                if not re.search(r"(?<!\w)(?:" + "|".join(names) + r")(?!\w)", clause, re.I):
                    continue
                if mode == "FM-001" and _only_other_zones(clause):
                    continue
                yield mode, clause


def _low_drive_current_only(clause: str, aliases: list[str]) -> bool:
    names = "|".join(re.escape(name) for name in ("驱动电流", *aliases))
    reading = "(?:" + names + r")(?:读数|数值|明显|持续|先|一直|略|仍|\s)*"
    low = re.search(reading + LOW_READING + "|低(?:" + names + ")", clause, re.I)
    if not low or ROLLER_RESISTANCE.search(clause):
        return False
    later_high = re.match(r"(?:随后|后又|后|再|转而|又)(?:明显|曾)?" + HIGH_READING, clause[low.end():])
    return not (later_high or re.search(reading + HIGH_READING, clause, re.I))


def _handover_clauses(note: str):
    for raw in re.split(r"[，,。；;！!\n]+|(?<=[？?])|但是|但|而且", note):
        instruction = INSTRUCTION.search(raw)
        if instruction:
            # A follow-up instruction about another station must not inherit the finding.
            prefix = raw[:instruction.start()]
            conditional = CONDITIONAL.search(prefix) or prefix.lstrip().startswith("如")
            if not conditional and (OBSERVED.search(prefix) or WEB_DEFECT.search(prefix)):
                yield prefix
                raw = raw[instruction.start():]
        yield raw


def _equipment_clauses(note: str, subject: str):
    transition = re.compile(r"(?:随后|接着|后)(?=" + subject + ")", re.I)
    for clause in _handover_clauses(note):
        start = 0
        for match in transition.finditer(clause):
            prefix = clause[start:match.end()]
            if (re.search(subject, prefix, re.I) and not CONDITIONAL.search(prefix)
                    and (ACTION.search(prefix) or OBSERVED.search(prefix) or RECOVERY.search(prefix) or NEGATIVE.search(prefix))):
                yield prefix
                start = match.end()
        yield clause[start:]


@dataclass(frozen=True)
class Observation:
    text: str
    state: str
    modes: tuple[str, ...]


def recognize(note: str, point_aliases: dict[str, list[str]] | None = None) -> list[Observation]:
    result = []
    # Split contrasting equipment observations even when an operator omitted punctuation.
    terms = {mode: (*words, *(point_aliases or {}).get(mode, [])) for mode, words in TERMS.items()}
    subjects = {word for words in terms.values() for word in words} | {"面密度", "断带"}
    vocabulary = sorted(subjects, key=len, reverse=True)
    subject = "|".join(map(re.escape, vocabulary))
    clauses = re.sub(r"(正常|异常|偏高|偏低|波动|平稳|恢复|下降|升高|超限)(?:而|且)?(?=" + subject + ")", r"\1，", note)
    for raw in _equipment_clauses(clauses, subject):
        clause = raw.strip()
        if not clause or not re.search(r"[\u3400-\u9fff]", clause):
            continue
        # A cross-web profile does not measure scalar tension-loop response.
        signal_text = re.sub(TENSION_PROFILE, " ", clause)
        modes = tuple(mode for mode, words in terms.items() if any(word.casefold() in signal_text.casefold() for word in words))
        if "FM-001" in modes and _only_other_zones(clause):
            modes = tuple(mode for mode in modes if mode != "FM-001")
        surface = WEB_DEFECT.search(clause)
        if (clause.endswith(("?", "？")) or UNCERTAIN.search(clause)
                or CONDITIONAL.search(clause) or re.match(r"如(?=" + subject + ")", clause)
                or MISSING_MEASUREMENT.search(clause)):
            state = "待核验"
        elif INSTRUCTION.search(clause):
            state = "操作记录"
        elif PERSISTING.search(clause):
            state = "异常持续"
        elif RECOVERY.search(clause):
            state = "恢复记录"
        elif NEGATIVE.search(OUTSIDE_NORMAL.sub("超差", clause)) or NEGATED_EVENT.search(clause) or (surface and ZERO_COUNT.match(clause[surface.end():])):
            state = "未见异常"
        elif surface and SURFACE_INSTRUCTION.search(clause) and not SURFACE_FINDING.search(clause):
            state = "操作记录"
        elif OBSERVED.search(clause) or OUTSIDE_NORMAL.search(clause) or surface:
            state = "异常描述"
        elif ACTION.search(clause):
            state = "操作记录"
        else:
            state = "现场备注"
        if surface and state in {"异常描述", "异常持续"}:
            # A reported product defect needs a separate abnormal machine signal.
            modes = tuple(mode for mode in modes if any(
                re.search(re.escape(word) + SIGNAL_CHANGE, signal_text, re.I)
                for word in terms[mode]
            ))
        if "面密度" in clause and "FM-005" in modes and state in {"异常描述", "异常持续"}:
            # Both quantities can share a predicate, e.g. 厚度和面密度均偏低.
            thickness_change = r"(?:(?:和|与|及|、)面密度)?(?:均|都|也|同时)?" + SIGNAL_CHANGE
            if not any(re.search(re.escape(word) + thickness_change, signal_text, re.I) for word in terms["FM-005"]):
                modes = tuple(mode for mode in modes if mode != "FM-005")
        if "FM-004" in modes and _low_drive_current_only(clause, (point_aliases or {}).get("FM-004", [])):
            modes = tuple(mode for mode in modes if mode != "FM-004")
        result.append(Observation(clause, state, modes))
    return result
