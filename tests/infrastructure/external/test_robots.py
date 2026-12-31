"""robots.txt 판정이 RFC 9309 의 규칙 선택·경로 일치와 같은지 검증한다."""

import time

import pytest

from sooljang.infrastructure.external.robots import RobotsRules

AGENT = "example-fetch"


def allowed(robots: str, path: str) -> bool:
    return RobotsRules.parse(robots, AGENT).allows(path)


@pytest.mark.parametrize(
    ("rules", "path", "expected"),
    [
        ("", "/any", True),
        ("Disallow:", "/any", True),
        ("Disallow: /", "/any", False),
        ("Disallow: /data", "/data/bottle.jpg", False),
        ("Disallow: /data", "/shop/data", True),
        # 가장 긴 규칙이 이기고, 같은 길이면 허용한다.
        ("Allow: /p\nDisallow: /", "/page", True),
        ("Allow: /folder\nDisallow: /folder", "/folder/page", True),
        ("Allow: /page\nDisallow: /*.htm", "/page.htm", False),
        ("Allow: /page\nDisallow: /*.ph", "/page.php5", True),
        ("Allow: /$\nDisallow: /", "/", True),
        ("Allow: /$\nDisallow: /", "/page.htm", False),
        # 와일드카드와 끝 표시
        ("Disallow: /*.gif$", "/a/b.gif", False),
        ("Disallow: /*.gif$", "/a/b.gif?size=1", True),
        ("Disallow: /fish*", "/fish.html", False),
        ("Disallow: /*/private/*/x", "/a/private/b/c/x1", False),
        ("Disallow: /a*b*c$", "/a-b-c", False),
        ("Disallow: /a*b*c$", "/a-b-c-d", True),
        ("Disallow: /*aba$", "/ab", True),
        ("Disallow: /ab*ba$", "/aba", True),
        # 경로는 대소문자를 구분하고, 퍼센트 표기는 같은 글자로 본다.
        ("Disallow: /Data", "/data", True),
        ("Disallow: /%ED%95%9C", "/한글", False),
        ("Disallow: /한", "/%ed%95%9c%EA%B8%80", False),
        ("Disallow: /*?view=", "/a?view=1", False),
    ],
)
def test_the_most_specific_rule_decides(rules: str, path: str, expected: bool) -> None:
    assert allowed(f"User-agent: *\n{rules}\n", path) is expected


def test_own_group_replaces_the_wildcard_group_and_repeated_groups_are_merged() -> None:
    robots = """
    Disallow: /ignored-before-any-group
    User-agent: *
    Disallow: /

    User-agent: other
    User-agent: EXAMPLE-FETCH   # 여러 이름이 한 묶음을 나눠 쓴다
    Disallow: /private
    Sitemap: https://shop.example/sitemap.xml

    User-agent: example-fetch
    Disallow: /draft
    """
    assert allowed(robots, "/bottle.jpg")
    assert allowed(robots, "/ignored-before-any-group")
    assert not allowed(robots, "/private/a")
    assert not allowed(robots, "/draft/a")


def test_crawl_delay_takes_the_longest_valid_value() -> None:
    robots = "\ufeffUser-agent: *\nCrawl-delay: 2\nCrawl-delay: soon\nCrawl-delay: 5\n"
    assert RobotsRules.parse(robots, AGENT).crawl_delay == 5
    assert RobotsRules.parse("User-agent: *\nCrawl-delay: nan\n", AGENT).crawl_delay is None
    assert RobotsRules.parse("User-agent: *\nCrawl-delay: -3\n", AGENT).crawl_delay is None
    assert RobotsRules.parse("User-agent: *\nDisallow: /a\n", AGENT).crawl_delay is None


def test_hostile_wildcards_do_not_stall_the_server() -> None:
    rules = RobotsRules.parse("User-agent: *\nDisallow: /" + "*a" * 200 + "$\n", AGENT)
    started = time.perf_counter()
    assert rules.allows("/" + "a" * 1900 + "b")
    assert time.perf_counter() - started < 0.5
