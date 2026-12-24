"""Local domain-only F2 decisions. No classification network requests."""
import csv
import ipaddress
from dataclasses import dataclass
from pathlib import Path

from publicsuffix2 import PublicSuffixList

from shared.contracts.policy import CategoryRule, DomainCategory, RuleAction


DATA = Path(__file__).with_name("dns_data")
_DOH_DOMAINS_CACHE = None


def _load_doh_domains():
    global _DOH_DOMAINS_CACHE
    if _DOH_DOMAINS_CACHE is None:
        with (DATA / "doh.txt").open(encoding="utf-8") as source:
            _DOH_DOMAINS_CACHE = frozenset(
                line.strip() for line in source if line.strip() and not line.startswith("#")
            )
    return _DOH_DOMAINS_CACHE


def hostname(value, *, allow_underscore=False):
    """DNS names only: never accept a URL, port, IP or empty label.

    When allow_underscore=True (used strictly for wire CNAME/DNAME targets),
    underscore-bearing DNS labels such as CDN aliases (_edge.cdn.example)
    are accepted while still rejecting malformed labels and IP literals.
    """
    value = value.rstrip(".").encode("idna").decode("ascii").lower()
    labels = value.split(".")
    allowed_chars = "abcdefghijklmnopqrstuvwxyz0123456789-_" if allow_underscore else "abcdefghijklmnopqrstuvwxyz0123456789-"
    if len(value) > 253 or any(
        not label or len(label) > 63
        or (not label[0].isalnum() and not (allow_underscore and label[0] == "_"))
        or (not label[-1].isalnum() and not (allow_underscore and label[-1] == "_"))
        or any(c not in allowed_chars for c in label)
        for label in labels
    ):
        raise ValueError("invalid hostname")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return value
    raise ValueError("IP literal is not a domain")


def matches(name, suffix):
    return name == suffix or name.endswith("." + suffix)


class DomainTable:
    def __init__(self):
        with (DATA / "public_suffix_list.dat").open(encoding="utf-8") as source:
            self.psl = PublicSuffixList(source)
        with (DATA / "categories.csv").open(encoding="utf-8", newline="") as source:
            rows = list(csv.DictReader(source))
        self.categories = {hostname(row["domain"]): DomainCategory(row["category"]) for row in rows}
        if len(self.categories) != len(rows):
            raise ValueError("duplicate classification entry")
        if any(category == DomainCategory.AGE_INAPPROPRIATE and not name.endswith('.example')
               for name, category in self.categories.items()):
            raise ValueError('age-inappropriate test entries must use reserved .example domains')

    def registrable(self, name):
        name = hostname(name)
        # PSL implicit '*' handles reserved .example/.test too. Single labels
        # and public suffixes have no registrable domain and are never logged.
        suffix = self.psl.get_tld(name)
        if name == suffix or "." not in name:
            return None
        return ".".join(name.split(".")[-(suffix.count(".") + 2):])

    def category(self, name):
        return next((self.categories[suffix] for suffix in suffixes(name)
                     if suffix in self.categories), DomainCategory.UNCLASSIFIED)


def suffixes(name):
    labels = name.split(".")
    return (".".join(labels[i:]) for i in range(len(labels)))


def defaults_6_11():
    """Entertainment: 30 minutes/day; caller supplies trusted consumed seconds.

    DNS queries never increment usage. Signed effective policies may set a
    different explicit allowance. 'ask' refuses until a new policy grants access.
    """
    return tuple(CategoryRule(category=category,
        action=RuleAction.BLOCK if category == DomainCategory.AGE_INAPPROPRIATE else
               RuleAction.ASK if category in {DomainCategory.SOCIAL, DomainCategory.GAMES} else RuleAction.ALLOW,
        daily_limit_seconds=1800 if category == DomainCategory.ENTERTAINMENT else None)
        for category in DomainCategory)


@dataclass(frozen=True)
class DomainDecision:
    blocked: bool
    reason: str
    author: str = "Phụ huynh"
    exempt: bool = False


# Explicit installation safety destinations, extended by parent-controlled
# school/emergency provisioning, never by the child's ordinary allow rules.
PERMANENT_SAFE = frozenset({"tongdai111.vn", "moet.gov.vn", "bocongan.gov.vn"})


class DomainFilter:
    def __init__(self, policy, *, school_portals, used_seconds, emergency_domains=(), table=None):
        self.policy = policy  # host verifies signature, binding and expiry first
        self.table = table or DomainTable()
        if not school_portals:
            raise ValueError("provision school safety destinations first")
        self.safe = PERMANENT_SAFE | frozenset(map(hostname, (*school_portals,
            *emergency_domains, *policy.nt6_allowlist.school_portals)))
        self.rules = {rule.domain: rule for rule in policy.domain_rules}
        self.categories = {rule.category: rule for rule in policy.category_rules}
        self.used_seconds = used_seconds
        self.search = {}
        for mapping in policy.safesearch:
            for name in mapping.query_domains:
                if name in self.search:
                    raise ValueError("duplicate SafeSearch query domain")
                self.search[name] = mapping.cname
        self.doh = _load_doh_domains()

    def decision(self, name, *, allow_underscore=False):
        name = hostname(name, allow_underscore=allow_underscore)
        if any(matches(name, safe) for safe in self.safe):
            return DomainDecision(False, "Điểm đến an toàn NT6", exempt=True)
        if any(matches(name, endpoint) for endpoint in self.doh):
            return DomainDecision(True, "DNS-over-HTTPS không được hỗ trợ khi lọc DNS đang bật", "Cài đặt an toàn")
        rule = next(
            (self.rules[s] for s in suffixes(name)
             if s in self.rules and (s == name or self.rules[s].include_subdomains)),
            None,
        )
        category = rule.category if rule else self.table.category(name)
        effective = rule or self.categories[category]
        if effective.action in {RuleAction.BLOCK, RuleAction.ASK}:
            return DomainDecision(True, "Cần phụ huynh cho phép" if effective.action == RuleAction.ASK else "Bị chặn theo nhóm tuổi/quy tắc")
        if effective.daily_limit_seconds is not None and self.used_seconds(category, rule.domain if rule else None) >= effective.daily_limit_seconds:
            return DomainDecision(True, "Đã hết thời gian cho nhóm/trang này hôm nay")
        return DomainDecision(False, "Được phép")
