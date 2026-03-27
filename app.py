"""
Streamlit 대시보드: 이름으로 본인을 선택하면 비슷한 사람 / 정반대 사람을 추천합니다.
데이터: data.json (프로젝트 루트)
"""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

try:
    # `celeb_scrape_namu.py`가 생성/갱신하는 파일
    from celeb_data import CELEB_DATA  # type: ignore
except Exception:
    CELEB_DATA = []

# --- 키 (JSON과 동일해야 함) ---
K_SCHEDULE = "7시 출근 16시 퇴근 VS\n11시 출근 20시 퇴근"
K_SEASON = "평생 겨울 vs 평생 여름"
K_NAENG = "물냉면  VS 비빔냉면"
K_STORE = "평생 한곳만 이용할 수 있다면?\ngs25 vs cu"
K_BOK = "물복 VS 딱복"
CHOICE_KEYS = [K_SCHEDULE, K_SEASON, K_NAENG, K_STORE, K_BOK]

K_TRIP = "갔었던 여행지 중 최고의 국내 여행지는?"
K_BR = "내가 좋아하는 베스킨라빈스 최애 맛은?"
K_FOOD = "가장 좋아하는 음식은?"

CHOICE_LABELS = {
    K_SCHEDULE: "출퇴근 선호",
    K_SEASON: "겨울 vs 여름",
    K_NAENG: "물냉 vs 비빔냉면",
    K_STORE: "GS25 vs CU",
    K_BOK: "물복 vs 딱복",
}

SENTINEL_PICK = "— 본인을 선택하세요 —"
PAGE_SIMILAR = "비슷한 사람 대시보드!"
PAGE_OPPOSITE = "정반대 사람 대시보드!"
PAGE_CELEB = "MBTI 같은 연예인 대시보드"
DISCLAIMER = "개인정보 무단 사용 죄송합니다."


def load_records() -> list[dict[str, Any]]:
    path = Path(__file__).resolve().parent / "data.json"
    if not path.exists():
        st.error("`data.json` 파일이 같은 폴더에 없습니다.")
        st.stop()
    return json.loads(path.read_text(encoding="utf-8"))


def squash_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip())


def normalize_mbti(raw: Any) -> str:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return ""
    s = str(raw).strip().upper().replace(" ", "")
    if len(s) == 4 and s.isalpha():
        return s
    return s


def mbti_similarity(a: Any, b: Any) -> int:
    """
    0~4: MBTI 4글자 중 같은 글자 개수(자릿수별).
    예) INFJ vs INTJ => 3
    """
    aa = normalize_mbti(a)
    bb = normalize_mbti(b)
    if len(aa) != 4 or len(bb) != 4:
        return 0
    return sum(1 for i in range(4) if aa[i] == bb[i])


def normalize_schedule(raw: Any) -> str:
    if not raw:
        return ""
    s = re.sub(r"\s+", "", str(raw))
    if "11시" in s or "20시" in s:
        return "11-20"
    if "7시" in s or "16시" in s:
        return "7-16"
    return s


def normalize_season(raw: Any) -> str:
    if not raw:
        return ""
    s = squash_ws(str(raw))
    if "여름" in s:
        return "여름"
    if "겨울" in s:
        return "겨울"
    return s


def normalize_naeng(raw: Any) -> str:
    if not raw:
        return ""
    s = squash_ws(str(raw).lower())
    if "비냉" in s or "비빔" in s:
        return "비빔냉면"
    if "물냉" in s or s == "물냉면":
        return "물냉면"
    return squash_ws(str(raw))


def normalize_store(raw: Any) -> str:
    if not raw:
        return ""
    s = str(raw).strip()
    if "/" in s:
        s = s.split("/")[0].strip()
    s = s.upper().replace(" ", "")
    if "GS25" in s or s == "GS":
        return "GS25"
    if "CU" in s:
        return "CU"
    return s


def normalize_bok(raw: Any) -> str:
    if not raw:
        return ""
    s = squash_ws(str(raw))
    if "물딱" in s:
        return "물딱복"
    if "물복" in s and "딱복" not in s.replace("물딱복", ""):
        return "물복"
    if "딱복" in s:
        return "딱복"
    return s


def normalize_br31_alias(raw: Any) -> str:
    if not raw:
        return ""
    s = squash_ws(str(raw).lower())
    aliases = {
        "mother is alien": "엄마는외계인",
        "엄마는 외계인": "엄마는외계인",
        "쿠앤크": "쿠키앤크림",
        "쿠키앤크림": "쿠키앤크림",
        "체리 주빌레": "체리쥬빌레",
        "체리쥬빌레": "체리쥬빌레",
        "체리뷰빌레": "체리쥬빌레",
        "레인보우 샤베트": "레인보우샤베트",
        "레인보우샤베트": "레인보우샤베트",
    }
    for k, v in aliases.items():
        if k in s or s == k.replace(" ", ""):
            return v
    return re.sub(r"\s+", "", s)


def choice_normalized(key: str, raw: Any) -> str:
    if key == K_SCHEDULE:
        return normalize_schedule(raw)
    if key == K_SEASON:
        return normalize_season(raw)
    if key == K_NAENG:
        return normalize_naeng(raw)
    if key == K_STORE:
        return normalize_store(raw)
    if key == K_BOK:
        return normalize_bok(raw)
    return squash_ws(str(raw)) if raw else ""


def region_bucket(loc: Any) -> str | None:
    if not loc or not str(loc).strip():
        return None
    s = str(loc)
    pairs = [
        ("서울", "서울"),
        ("송파", "서울"),
        ("왕십리", "서울"),
        ("서초", "서울"),
        ("분당", "경기"),
        ("성남", "경기"),
        ("시흥", "경기"),
        ("양평", "경기"),
        ("경기", "경기"),
        ("인천", "인천"),
        ("송도", "인천"),
        ("연수", "인천"),
        ("포항", "포항"),
        ("경북", "경북"),
        ("광양", "광양"),
        ("전남", "광양"),
        ("전라남도", "광양"),
        ("광주", "광주"),
        ("대전", "대전"),
        ("부산", "부산"),
        ("제주", "제주"),
        ("강원", "강원"),
        ("경남", "경남"),
        ("통영", "경남"),
        ("거제", "경남"),
        ("여수", "전남"),
        ("목포", "전남"),
        ("울릉", "울릉"),
    ]
    for needle, bucket in pairs:
        if needle in s:
            return bucket
    return "기타"


def is_low_signal_text(s: str) -> bool:
    t = s.strip()
    if not t or t in ("?", "..", "…"):
        return True
    return False


def text_score(a: Any, b: Any, br31: bool = False) -> float:
    sa = squash_ws(str(a)) if a is not None else ""
    sb = squash_ws(str(b)) if b is not None else ""
    if br31:
        sa = normalize_br31_alias(sa) or sa
        sb = normalize_br31_alias(sb) or sb
    if is_low_signal_text(sa) or is_low_signal_text(sb):
        return 0.0
    if sa == sb:
        return 1.0
    return SequenceMatcher(None, sa, sb).ratio()


def default_weights() -> dict[str, float]:
    w: dict[str, float] = {k: 2.0 for k in CHOICE_KEYS}
    w["mbti"] = 2.0
    w["분반"] = 0.0
    w["취미"] = 1.5
    w["관심사"] = 1.5
    w["사는 곳"] = 1.0
    w[K_TRIP] = 1.0
    w[K_FOOD] = 1.0
    w[K_BR] = 1.0
    w["TMI"] = 0.5
    return w


def preset_weights(name: str) -> dict[str, float]:
    w = default_weights()
    if name == "선택형 중심":
        for k in CHOICE_KEYS:
            w[k] = 3.0
        for key in ("mbti", "취미", "관심사", "사는 곳", K_TRIP, K_FOOD, K_BR, "TMI"):
            w[key] = w.get(key, 0) * 0.65
    return w


def max_score(weights: dict[str, float], me: dict[str, Any]) -> float:
    total = 0.0
    for k in CHOICE_KEYS:
        total += weights.get(k, 0)
    total += weights["mbti"]
    if weights.get("분반", 0):
        total += weights["분반"]
    total += weights["취미"]
    total += weights["관심사"]
    total += weights["사는 곳"]
    total += weights[K_TRIP]
    total += weights[K_FOOD]
    total += weights[K_BR]
    total += weights["TMI"]
    return total


def compare(
    me: dict[str, Any],
    other: dict[str, Any],
    weights: dict[str, float],
) -> tuple[float, dict[str, Any]]:
    breakdown: dict[str, Any] = {"choices": [], "rows": []}
    score = 0.0

    for ck in CHOICE_KEYS:
        w = weights.get(ck, 0)
        a = choice_normalized(ck, me.get(ck))
        b = choice_normalized(ck, other.get(ck))
        match = bool(a and b and a == b)
        gained = w if match else 0.0
        score += gained
        breakdown["choices"].append(
            {
                "key": ck,
                "label": CHOICE_LABELS.get(ck, ck),
                "me": me.get(ck, ""),
                "other": other.get(ck, ""),
                "match": match,
                "score": gained,
                "max": w,
            }
        )
        breakdown["rows"].append(
            {
                "항목": CHOICE_LABELS.get(ck, ck),
                "나": me.get(ck, "—"),
                "상대": other.get(ck, "—"),
                "일치": "✓" if match else "",
                "점수": f"{gained:g}/{w:g}",
            }
        )

    w_m = weights["mbti"]
    ma = normalize_mbti(me.get("MBTI"))
    mb = normalize_mbti(other.get("MBTI"))
    m_match = bool(ma and mb and ma == mb)
    score += w_m if m_match else 0
    breakdown["rows"].append(
        {
            "항목": "MBTI",
            "나": me.get("MBTI", "—"),
            "상대": other.get("MBTI", "—"),
            "일치": "✓" if m_match else "",
            "점수": f"{(w_m if m_match else 0):g}/{w_m:g}",
        }
    )

    w_div = weights.get("분반", 0)
    if w_div:
        match = me.get("분반") == other.get("분반")
        score += w_div if match else 0
        breakdown["rows"].append(
            {
                "항목": "분반",
                "나": me.get("분반", "—"),
                "상대": other.get("분반", "—"),
                "일치": "✓" if match else "",
                "점수": f"{(w_div if match else 0):g}/{w_div:g}",
            }
        )

    def add_text_row(label: str, field: str, weight: float, br31: bool = False) -> None:
        nonlocal score
        ts = text_score(me.get(field), other.get(field), br31=br31)
        gained = weight * ts
        score += gained
        breakdown["rows"].append(
            {
                "항목": label,
                "나": me.get(field, "—") or "—",
                "상대": other.get(field, "—") or "—",
                "일치": f"{ts:.0%}",
                "점수": f"{gained:.2f}/{weight:g}",
            }
        )

    add_text_row("취미", "취미", weights["취미"])
    add_text_row("관심사", "관심사", weights["관심사"])

    w_loc = weights["사는 곳"]
    ra = region_bucket(me.get("사는 곳"))
    rb = region_bucket(other.get("사는 곳"))
    loc_match = ra and rb and ra == rb
    loc_gain = w_loc if loc_match else 0.0
    score += loc_gain
    breakdown["rows"].append(
        {
            "항목": "사는 곳(권역)",
            "나": f"{me.get('사는 곳', '—')} ({ra or '—'})",
            "상대": f"{other.get('사는 곳', '—')} ({rb or '—'})",
            "일치": "✓" if loc_match else "",
            "점수": f"{loc_gain:g}/{w_loc:g}",
        }
    )

    add_text_row("국내 여행지", K_TRIP, weights[K_TRIP])
    add_text_row("좋아하는 음식", K_FOOD, weights[K_FOOD])
    w_br = weights[K_BR]
    if me.get(K_BR) is None and other.get(K_BR) is None:
        breakdown["rows"].append(
            {
                "항목": "베라 최애",
                "나": "—",
                "상대": "—",
                "일치": "—",
                "점수": f"0/{w_br:g} (둘 다 없음)",
            }
        )
    elif me.get(K_BR) is None or other.get(K_BR) is None:
        breakdown["rows"].append(
            {
                "항목": "베라 최애",
                "나": me.get(K_BR, "—"),
                "상대": other.get(K_BR, "—"),
                "일치": "—",
                "점수": f"0/{w_br:g} (한쪽 없음)",
            }
        )
    else:
        add_text_row("베라 최애", K_BR, w_br, br31=True)

    add_text_row("TMI", "TMI", weights["TMI"])

    choice_matches = sum(1 for c in breakdown["choices"] if c["match"])
    breakdown["choice_matches"] = choice_matches
    return score, breakdown


def person_label(p: dict[str, Any]) -> str:
    name = p.get("이름", "")
    job = p.get("소속 / 직무", "")
    sid = p.get("순번", "")
    return f"{name} ({job}) [#{sid}]"


def render_profile(me: dict[str, Any]) -> None:
    c1, c2, c3 = st.columns([2, 1, 1])
    with c1:
        st.subheader("내 프로필")
        st.write(f"**{me.get('이름')}** · {me.get('소속 / 직무', '')}")
    with c2:
        st.metric("MBTI", me.get("MBTI", "—"))
    with c3:
        st.metric("분반", me.get("분반", "—"))

    badges = " · ".join(str(me.get(k, "—")) for k in CHOICE_KEYS)
    st.write("**선택형 요약:**", badges)
    st.write(
        "**사는 곳:**",
        me.get("사는 곳", "—"),
        f"_(권역: {region_bucket(me.get('사는 곳')) or '—'})_",
    )


def build_scored(
    me: dict[str, Any],
    records: list[dict[str, Any]],
    weights: dict[str, float],
    div_filter: list[str],
    reg_filter: list[str],
) -> list[tuple[float, dict[str, Any], dict[str, Any]]]:
    my_id = me["순번"]
    others = [r for r in records if r["순번"] != my_id]
    if div_filter:
        others = [r for r in others if r.get("분반") in div_filter]
    if reg_filter:
        others = [r for r in others if region_bucket(r.get("사는 곳")) in reg_filter]

    scored: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
    for o in others:
        s, br = compare(me, o, weights)
        scored.append((s, o, br))
    return scored


def render_celeb_dashboard(me: dict[str, Any], top_n: int) -> None:
    st.subheader("나랑 같은 MBTI 연예인)")
    st.caption("연예인 MBTI 데이터는 별도 데이터셋(예: 나무위키)에서 수집해 사용할 수 있습니다.")

    me_mbti = normalize_mbti(me.get("MBTI"))
    if not me_mbti:
        st.warning("내 MBTI 값이 비어있어서 연예인 매칭을 할 수 없습니다.")
        return

    if not CELEB_DATA:
        st.info(
            "연예인 데이터가 아직 없습니다. 먼저 `urls.txt`에 나무위키 URL들을 넣고 "
            "`python celeb_scrape_namu.py`를 실행해 `celeb_data.py`를 생성하세요."
        )
        return

    rows: list[dict[str, Any]] = []
    for c in CELEB_DATA:
        c_mbti = normalize_mbti(c.get("mbti"))
        if not c_mbti:
            continue
        sim = mbti_similarity(me_mbti, c_mbti)  # 0~4
        rows.append(
            {
                "연예인": c.get("name", ""),
                "MBTI": c_mbti,
                "유사도(글자 일치)": f"{sim}/4",
                "링크": c.get("url", ""),
                "_sim": sim,
            }
        )

    if not rows:
        st.info("연예인 데이터에서 MBTI를 찾지 못했습니다.")
        return

    rows.sort(key=lambda r: (-r["_sim"], r["연예인"]))
    top = rows[:top_n]
    df = pd.DataFrame([{k: v for k, v in r.items() if not k.startswith("_")} for r in top])
    st.dataframe(df, use_container_width=True, hide_index=True)


def main() -> None:
    st.set_page_config(page_title="비슷한 사람 대시보드!", layout="wide")

    records = load_records()
    by_id = {r["순번"]: r for r in records}
    all_labels = [person_label(r) for r in records]
    label_to_id = {person_label(r): r["순번"] for r in records}

    with st.sidebar:
        st.header("설정")
        page = st.radio(
            "페이지",
            [PAGE_SIMILAR, PAGE_OPPOSITE, PAGE_CELEB],
            horizontal=False,
        )

        q = st.text_input("이름 검색", placeholder="예: 김지수")
        filtered = records
        if q.strip():
            qq = q.strip().lower()
            filtered = [r for r in records if qq in str(r.get("이름", "")).lower()]

        if not filtered:
            st.warning("검색 결과가 없습니다. 이름을 바꿔 보세요.")
            candidates = all_labels
        else:
            candidates = [person_label(r) for r in filtered]

        select_options = [SENTINEL_PICK] + candidates
        pick = st.selectbox(
            "본인 선택 (소속으로 구분)",
            select_options,
            index=0,
        )
        ready = pick != SENTINEL_PICK
        me: dict[str, Any] | None = by_id[label_to_id[pick]] if ready else None

        top_n = 5
        preset = "기본"
        div_filter: list[str] = []
        reg_filter: list[str] = []
        weights = default_weights()

        if ready:
            top_n = st.slider("추천 인원 Top N", 3, 15, 5)
            preset = st.radio("가중치 프리셋", ["기본", "선택형 중심"], horizontal=True)
            weights = preset_weights(preset) if preset == "선택형 중심" else default_weights()

            divisions = sorted({r.get("분반") for r in records if r.get("분반")})
            div_filter = st.multiselect("분반 필터 (비우면 전체)", divisions, default=[])
            regions = sorted(
                {region_bucket(r.get("사는 곳")) for r in records if region_bucket(r.get("사는 곳"))}
            )
            reg_filter = st.multiselect(
                "권역 필터 (비우면 전체)",
                [x for x in regions if x],
                default=[],
            )
        else:
            st.caption("본인을 선택하면 필터·추천 설정이 표시됩니다.")

        st.divider()
        st.caption("기획: `streamlit-matching-dashboard-plan.md`")

    # --- 메인 (선택 전: 제목·문구만) ---
    if page == PAGE_SIMILAR:
        st.title(PAGE_SIMILAR)
    elif page == PAGE_OPPOSITE:
        st.title(PAGE_OPPOSITE)
    else:
        st.title(PAGE_CELEB)
    st.caption(DISCLAIMER)

    if not ready:
        st.info("사이드바에서 **본인을 선택**하면 프로필·추천·차트가 표시됩니다.")
        st.stop()

    assert me is not None

    render_profile(me)

    denom = max_score(weights, me)
    scored = build_scored(me, records, weights, div_filter, reg_filter)

    if page == PAGE_SIMILAR:
        scored.sort(
            key=lambda x: (
                -x[0],
                -x[2]["choice_matches"],
                -1 if normalize_mbti(me.get("MBTI")) == normalize_mbti(x[1].get("MBTI")) else 0,
                x[1].get("이름", ""),
            )
        )
        top = scored[:top_n]

        st.subheader("추천 매칭 (비슷한 사람)")
        if not top:
            st.info("필터 조건에 맞는 다른 사람이 없습니다.")
            st.stop()

        for rank, (s, o, br) in enumerate(top, start=1):
            pct = 100.0 * s / denom if denom else 0.0
            with st.expander(
                f"{rank}. {o.get('이름')} — 유사도 **{pct:.1f}%** · 선택형 일치 **{br['choice_matches']}/5**",
                expanded=(rank <= 3),
            ):
                st.write(f"**소속 / 직무:** {o.get('소속 / 직무', '')}")
                st.write(f"**MBTI:** {o.get('MBTI', '—')} · **분반:** {o.get('분반', '—')}")
                same = [c["label"] for c in br["choices"] if c["match"]]
                diff = [c["label"] for c in br["choices"] if not c["match"]]
                st.write("**같은 선택형:**", ", ".join(same) if same else "—")
                st.write("**다른 선택형:**", ", ".join(diff) if diff else "—")
                st.dataframe(pd.DataFrame(br["rows"]), use_container_width=True, hide_index=True)

    else:
        if page == PAGE_CELEB:
            render_celeb_dashboard(me, top_n=top_n)
            st.stop()

        # 정반대: 유사도 낮은 순, 동점 시 선택형 불일치 많은 순
        scored.sort(
            key=lambda x: (
                x[0],
                x[2]["choice_matches"],
                1 if normalize_mbti(me.get("MBTI")) == normalize_mbti(x[1].get("MBTI")) else 0,
                x[1].get("이름", ""),
            )
        )
        top = scored[:top_n]

        st.subheader("추천 매칭 (정반대 사람)")
        st.caption("유사도가 **낮을수록** 취향·프로필이 덜 비슷한 사람입니다.")

        if not top:
            st.info("필터 조건에 맞는 다른 사람이 없습니다.")
            st.stop()

        for rank, (s, o, br) in enumerate(top, start=1):
            pct = 100.0 * s / denom if denom else 0.0
            mismatch = 5 - br["choice_matches"]
            with st.expander(
                f"{rank}. {o.get('이름')} — 유사도 **{pct:.1f}%** · 선택형 불일치 **{mismatch}/5**",
                expanded=(rank <= 3),
            ):
                st.write(f"**소속 / 직무:** {o.get('소속 / 직무', '')}")
                st.write(f"**MBTI:** {o.get('MBTI', '—')} · **분반:** {o.get('분반', '—')}")
                same = [c["label"] for c in br["choices"] if c["match"]]
                diff = [c["label"] for c in br["choices"] if not c["match"]]
                st.write("**같은 선택형:**", ", ".join(same) if same else "—")
                st.write("**다른 선택형:**", ", ".join(diff) if diff else "—")
                st.dataframe(pd.DataFrame(br["rows"]), use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
