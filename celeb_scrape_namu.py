"""
NamuWiki 문서에서 MBTI 정보를 추출해 celeb_data.py를 생성합니다.

입력 방식은 2가지 중 하나를 사용합니다.

방법 A) urls.txt
  - urls.txt에 나무위키 문서 URL을 한 줄에 하나씩 넣기
    예) https://namu.wiki/w/%EC%9C%A0%ED%95%B4%EC%A7%84

방법 B) names.txt (권장)
  - names.txt에 사람 이름을 한 줄에 하나씩 넣기 (예: "BTS RM", "아이유")
  - 스크립트가 나무위키 검색 결과에서 첫 번째 문서를 골라 URL을 만든 뒤 MBTI를 추출합니다.

실행:
  python celeb_scrape_namu.py

주의:
  - 사이트 정책/robots.txt/이용약관을 확인한 뒤 사용하세요.
  - 문서 구조(class name 등)는 언제든 바뀔 수 있어, 일부는 수동 보정이 필요할 수 있습니다.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup
from difflib import SequenceMatcher


MBTI_RE = re.compile(r"\b[EI][NS][FT][PJ]\b", re.IGNORECASE)
WIKI_BASE = "https://namu.wiki"


def _clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _extract_mbti_from_table(soup: BeautifulSoup) -> str | None:
    """
    예시처럼 <strong>MBTI</strong>가 있는 행을 찾아, 같은 <tr>의 값(td)에서 MBTI를 추출.
    class 이름이 바뀌어도 동작하도록 텍스트 기반으로 탐색합니다.
    """
    strongs = soup.find_all("strong")
    for st in strongs:
        if _clean_text(st.get_text()) != "MBTI":
            continue
        tr = st.find_parent("tr")
        if not tr:
            continue

        # 같은 행의 모든 텍스트에서 MBTI 패턴 탐색
        text = _clean_text(tr.get_text(" ", strip=True))
        m = MBTI_RE.search(text)
        if m:
            return m.group(0).upper()

        # 링크 title/href 등에서도 탐색
        for a in tr.find_all("a"):
            for cand in [a.get("title"), a.get_text()]:
                if not cand:
                    continue
                mm = MBTI_RE.search(str(cand))
                if mm:
                    return mm.group(0).upper()
    return None


def _extract_name(soup: BeautifulSoup) -> str | None:
    """
    문서 제목이나 infobox 상단에서 이름을 추출.
    - <title>이 가장 안정적이라 우선 사용
    """
    title = soup.find("title")
    if title and title.get_text(strip=True):
        t = title.get_text(strip=True)
        # 보통 "유해진 - 나무위키" 형태
        for sep in (" - 나무위키", " - NamuWiki", " - 나무위키 "):
            if sep in t:
                t = t.split(sep, 1)[0]
        return _clean_text(t)
    return None


@dataclass(frozen=True)
class Celeb:
    name: str
    mbti: str
    url: str


def fetch_html(url: str, timeout_s: int = 20) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; MBTICollector/1.0; +local-script)",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    r = requests.get(url, headers=headers, timeout=timeout_s)
    r.raise_for_status()
    return r.text


def resolve_name_to_url(name: str) -> str | None:
    """
    나무위키 검색 페이지에서 첫 번째 /w/ 링크를 찾아 문서 URL로 해석합니다.
    """
    q = name.strip()
    if not q:
        return None

    # 1) 우선: 입력을 문서 제목으로 보고 직접 접근(가장 정확/빠름)
    direct = f"{WIKI_BASE}/w/{requests.utils.quote(q)}"
    try:
        r0 = requests.get(
            direct,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=15,
            allow_redirects=True,
        )
        if r0.status_code == 200:
            return direct
    except Exception:
        pass

    # 2) 폴백: 검색 결과에서 후보를 골라 접근
    url = f"{WIKI_BASE}/Search?q={requests.utils.quote(q)}"
    html = fetch_html(url)
    soup = BeautifulSoup(html, "html.parser")

    candidates: list[str] = []
    for a in soup.find_all("a", href=True):
        href = str(a.get("href"))
        if not href.startswith("/w/"):
            continue
        full = f"{WIKI_BASE}{href}"
        if full not in candidates:
            candidates.append(full)

    # 폴백: raw html에서 /w/ 패턴을 직접 탐색
    if not candidates:
        for m in re.finditer(r'href="(/w/[^"]+)"', html):
            full = f"{WIKI_BASE}{m.group(1)}"
            if full not in candidates:
                candidates.append(full)

    def bad_candidate(u: str) -> bool:
        # 템플릿/틀/쿠키/비문서성 페이지 배제
        bad_tokens = [
            "%ED%8B%80:",
            "/w/%ED%8B%80:",
            "틀:",
            "쿠키",
            "/w/%EB%B6%84%EB%A5%98:",
            "분류:",
            "/w/%ED%8C%8C%EC%9D%BC:",
            "파일:",
        ]
        return any(t in u for t in bad_tokens)

    def title_from_url(u: str) -> str:
        # https://namu.wiki/w/<TITLE>
        part = u.split("/w/", 1)[-1]
        return unquote(part)

    q_norm = _clean_text(name)
    head = q_norm.split("(", 1)[0].strip()
    paren = None
    if "(" in q_norm and ")" in q_norm:
        paren = q_norm.split("(", 1)[1].rsplit(")", 1)[0].strip() or None
    ranked = []
    for cand in candidates:
        if bad_candidate(cand):
            continue
        t = title_from_url(cand)
        t_norm = _clean_text(t)
        # 1순위: 제목이 head로 시작하는 문서(동명이인 괄호 포함) 우선
        starts = t_norm.startswith(head) if head else False
        contains_paren = bool(paren and paren in t_norm)
        sim = SequenceMatcher(None, q_norm, t_norm).ratio()
        bonus = 1.0 if starts else 0.0
        if contains_paren:
            bonus += 1.0
        # starts에 강한 우선순위를 주기 위해 bonus를 크게
        score = bonus * 10.0 + sim
        ranked.append((score, cand))
    ranked.sort(reverse=True, key=lambda x: x[0])

    # 상위 후보부터 "열리는 문서(HTTP 200)"를 선택 (MBTI 유무는 이후 단계에서 판단)
    for _, cand in ranked[:15]:
        try:
            r = requests.get(
                cand,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=15,
                allow_redirects=True,
            )
            if r.status_code == 200:
                return cand
        except Exception:
            pass
        time.sleep(0.15)

    return None


def parse_celeb(url: str, html: str) -> Celeb | None:
    soup = BeautifulSoup(html, "html.parser")
    name = _extract_name(soup) or url
    mbti = _extract_mbti_from_table(soup)
    if not mbti:
        return None
    return Celeb(name=name, mbti=mbti, url=url)


def write_celeb_data_py(out_path: Path, celebs: list[Celeb]) -> None:
    lines: list[str] = []
    lines.append("# Auto-generated by celeb_scrape_namu.py")
    lines.append("CELEB_DATA = [")
    for c in celebs:
        safe_name = c.name.replace("\\", "\\\\").replace("\"", "\\\"")
        safe_url = c.url.replace("\\", "\\\\").replace("\"", "\\\"")
        lines.append(f"  {{\"name\": \"{safe_name}\", \"mbti\": \"{c.mbti}\", \"url\": \"{safe_url}\"}},")
    lines.append("]")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    root = Path(__file__).resolve().parent
    urls_path = root / "urls.txt"
    names_path = root / "names.txt"
    out_path = root / "celeb_data.py"

    urls: list[str] = []

    if names_path.exists():
        names = [
            line.strip()
            for line in names_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        print("이름 개수:", len(names))
        for i, name in enumerate(names, start=1):
            try:
                resolved = resolve_name_to_url(name)
                if not resolved:
                    print(f"[{i}/{len(names)}] URL 해석 실패: {name}")
                    continue
                urls.append(resolved)
                print(f"[{i}/{len(names)}] URL: {name} -> {resolved}")
                time.sleep(0.4)
            except Exception as e:
                print(f"[{i}/{len(names)}] URL 해석 실패: {name} ({e})")

    if not urls and urls_path.exists():
        urls = [
            line.strip()
            for line in urls_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]

    if not urls:
        names_path.write_text("유해진\n", encoding="utf-8")
        print("names.txt를 생성했습니다. 이름을 추가한 뒤 다시 실행하세요:", names_path)
        return

    print("URL 개수:", len(urls))

    celebs: list[Celeb] = []
    failed: list[str] = []

    for i, url in enumerate(urls, start=1):
        try:
            html = fetch_html(url)
            celeb = parse_celeb(url, html)
            if celeb is None:
                failed.append(url)
            else:
                celebs.append(celeb)
                print(f"[{i}/{len(urls)}] OK  {celeb.name}  {celeb.mbti}")
        except Exception as e:
            failed.append(url)
            print(f"[{i}/{len(urls)}] FAIL {url}  ({e})")
        time.sleep(0.7)  # 과도한 요청 방지용 딜레이

    write_celeb_data_py(out_path, celebs)
    print("생성 완료:", out_path, "(", len(celebs), "명 )")
    if failed:
        (root / "failed_urls.txt").write_text("\n".join(failed) + "\n", encoding="utf-8")
        print("실패 URL 저장:", root / "failed_urls.txt", "(", len(failed), "개 )")


if __name__ == "__main__":
    main()

