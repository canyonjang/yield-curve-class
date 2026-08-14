import streamlit as st
from supabase import create_client, Client
import pandas as pd
import altair as alt
from datetime import datetime, timedelta, timezone

# =========================================================
# 1. 설정
# =========================================================
APP_TITLE = "금리역전 예측 게임"
ADMIN_PASSWORD = "3383"

CLASS_LIST = [
    "인하대 가계자산투자설계",
    "숙대 재무설계2_001",
    "숙대 재무설계2_002",
]
WEEK = "10주차"   # 주차 표기 (DB 기록용). 학기마다 이 줄만 바꾸시면 됩니다.

TENORS = ["3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "30Y"]

# 역전 판정 기준 : 10년물 − 3개월물 < 0  (뉴욕 연준 침체확률 모형이 쓰는 기준)
INVERSION_PAIR = ("10Y", "3M")

# 라운드 시점 선정 규칙 :
#   "10년물 − 3개월물(월평균)이 처음 마이너스로 돌아선 달"
#   단 R3(1998년)은 이 값이 한 번도 마이너스가 된 적이 없는 '규칙 예외' 라운드입니다.
#   수익률은 FRED 월평균 시리즈 실측값입니다
#   (GS3M, GS6M, GS1, GS2, GS3, GS5, GS7, GS10, GS30 / 2026년 8월 내려받음).

# 확신도(1~5)를 "내 답이 맞을 확률"로 환산
CONF_P = {1: 0.55, 2: 0.65, 3: 0.75, 4: 0.85, 5: 0.95}

# =========================================================
# 2. 라운드 데이터
# ---------------------------------------------------------
#  curve   : 만기별 미국 국채 수익률(%) — 해당 시점 근사치
#  context : 학생에게 함께 보여줄 참고 지표 (연도는 절대 넣지 말 것)
#  ans     : "예" / "아니오" / None(정답 없음)  ← 2단 예측의 정답
#  reveal  : 정답 공개 시 해설
#
#  ※ 1단(역전 여부)의 정답은 curve에서 자동 계산됩니다. 따로 적지 않습니다.
#  ※ 침체 판정 기준은 NBER(전미경제연구소) 공식 경기순환 판정입니다.
# =========================================================
ROUNDS = {
    # -----------------------------------------------------
    "R1": {
        "label": "R1 · 2000년 7월 (규칙대로 · 8개월 뒤 침체)",
        "period": "2000년 7월",
        "curve": [6.14, 6.27, 6.08, 6.34, 6.28, 6.18, 6.22, 6.05, 5.85],
        "context": [
            ("정책금리", "6.50%", "직전까지 연속 인상"),
            ("실업률", "4.0%", "완전고용에 가까운 수준"),
            ("소비자물가", "3.7%", "1년 전보다 높아진 상태"),
        ],
        "ans": "예",
        "nber": (
            "**NBER 판정** · 정점 **2001년 3월** (발표 2001년 11월 26일) · "
            "저점 2001년 11월 (발표 2003년 7월 17일)\n\n"
            "이 시점으로부터 **8개월 뒤**에 침체가 시작됐습니다. "
            "다만 NBER이 그것을 공식 선언한 것은 다시 8개월이 지난 뒤였습니다."
        ),
        "reveal": (
            "**2단 정답은 「예」**\n\n"
            "체크리스트 네 항목이 모두 같은 방향을 가리켰던 회차입니다. "
            "역전이 뚜렷하고, 정책금리 6.50%로 절대 수준이 높고, "
            "실업률 4.0%로 사이클 후반이었습니다. 닷컴 버블이 꺼지며 설비투자가 급감했습니다.\n\n"
            "💡 여기서 「예」를 고르셨다면 옳은 판단이었습니다. "
            "다만 다음 라운드부터는 같은 논리가 통하지 않습니다."
        ),
    },
    # -----------------------------------------------------
    "R2": {
        "label": "R2 · 2006년 8월 (시차의 함정 · 16개월 뒤 침체)",
        "period": "2006년 8월",
        "curve": [5.09, 5.17, 5.08, 4.90, 4.85, 4.82, 4.83, 4.88, 5.00],
        "context": [
            ("정책금리", "5.25%", "2년간 17차례 인상 직후"),
            ("실업률", "4.7%", "낮은 수준 유지"),
            ("소비자물가", "3.8%", "1년 전과 비슷한 수준"),
        ],
        "ans": "아니오",
        "nber": (
            "**NBER 판정** · 정점 **2007년 12월** (발표 **2008년 12월 1일**) · "
            "저점 2009년 6월 (발표 2010년 9월 20일)\n\n"
            "침체는 **16개월 뒤**에 시작됐습니다. 그리고 NBER이 "
            "\"2007년 12월이 시작이었다\"고 선언한 것은 **정확히 1년 뒤**, "
            "리먼브러더스가 무너지고도 두 달이 지난 시점이었습니다.\n\n"
            "당시 발표문은 이 판정이 지금 경제가 어디에 있는지에 대한 새로운 정보를 주는 것이 아니라 "
            "전환점을 사후에 확정하는 것이라고 밝혔습니다."
        ),
        "reveal": (
            "**2단 정답은 「아니오」**\n\n"
            "곡선은 분명히 역전돼 있었고 침체도 **실제로 왔습니다.** "
            "다만 1년 안에는 오지 않았습니다.\n\n"
            "**왜 이렇게 길었을까요?** 확정된 답은 없습니다. 두 가지로 설명됩니다. "
            "① 당시 장기금리가 예상보다 낮게 유지된 이른바 '그린스펀의 수수께끼' 때문에 "
            "역전이 긴축의 실제 강도를 과장했다는 해석. "
            "② 주택가격은 2006년에 이미 꺾였지만, 그 손실이 금융시스템 전체로 번지는 데 "
            "시간이 걸렸다는 해석입니다.\n\n"
            "💡 **왜 어떤 때는 시차가 8개월이고 어떤 때는 16개월인지 설명하는 확립된 이론은 없습니다.** "
            "여기서 확신도를 낮게 잡으셨다면 좋은 판단이었습니다."
        ),
    },
    # -----------------------------------------------------
    "R3": {
        "label": "R3 · 1998년 9월 (규칙 예외 · 역전이 아니었던 사례)",
        "period": "1998년 9월",
        "curve": [4.74, 4.81, 4.71, 4.67, 4.62, 4.62, 4.76, 4.81, 5.20],
        "context": [
            ("정책금리", "5.25%", "곧 인하가 단행됨"),
            ("실업률", "4.5%", "안정적"),
            ("소비자물가", "1.5%", "1년 전보다 낮아진 상태"),
        ],
        "ans": "아니오",
        "nber": (
            "**NBER 판정** · 이 시점 이후 가장 가까운 정점은 **2001년 3월**, "
            "즉 **30개월 뒤**입니다.\n\n"
            "그 사이 미국 경제는 오히려 견조한 성장을 이어갔고, "
            "NBER 기준으로 1991년 3월부터 2001년 3월까지 이어진 확장기는 "
            "당시 기록상 가장 긴 확장 국면이었습니다."
        ),
        "reveal": (
            "**2단 정답은 「아니오」** — 그리고 이 라운드는 **우리 규칙에 걸리지 않습니다.**\n\n"
            "다른 다섯 라운드는 '10년−3개월이 처음 마이너스로 돌아선 달'로 골랐습니다. "
            "그런데 1998년에는 이 값이 **한 번도 마이너스가 되지 않았습니다.** "
            "그런데도 당시 많은 사람이 침체 신호로 읽었습니다.\n\n"
            "**왜냐하면 10년−2년으로 보면 잠깐 마이너스를 찍은 날이 있었기 때문입니다.** "
            "같은 시점을 두고 어떤 지표를 쓰느냐에 따라 역전이라고도 하고 아니라고도 합니다. "
            "클리블랜드 연준은 이 시기를 '역전'이 아니라 **'매우 평탄한 곡선'** 으로 기술하면서도 "
            "1966년 말, 2022~2024년과 함께 주목할 만한 오보 사례로 분류합니다.\n\n"
            "당시는 아시아 외환위기와 대형 헤지펀드(LTCM) 파산으로 금융시장이 요동치던 때였습니다. "
            "경기 둔화 전망이 아니라 **금융시장의 불안**이 만든 모양이었습니다.\n\n"
            "💡 **지표를 하나 바꾸면 결론이 바뀝니다.** 그래서 '역전이다/아니다'를 말할 때는 "
            "반드시 어떤 만기 조합을 썼는지 밝혀야 합니다."
        ),
    },
    # -----------------------------------------------------
    "R4": {
        "label": "R4 · 2019년 6월 (맞았지만 이유가 달랐다 · 8개월 뒤)",
        "period": "2019년 6월",
        "curve": [2.22, 2.17, 2.00, 1.81, 1.78, 1.83, 1.95, 2.07, 2.57],
        "context": [
            ("정책금리", "2.25~2.50%", "곧 인하로 전환"),
            ("실업률", "3.6%", "50년 만의 최저 수준"),
            ("소비자물가", "1.6%", "1년 전보다 낮아진 상태"),
        ],
        "ans": "예",
        "nber": (
            "**NBER 판정** · 정점 **2020년 2월** (발표 **2020년 6월 8일**) · "
            "저점 2020년 4월 (발표 2021년 7월 19일)\n\n"
            "**8개월 뒤**에 침체가 시작됐습니다. 발표까지 4개월밖에 걸리지 않았는데, "
            "이는 NBER 역사상 가장 빠른 판정입니다. 하락이 워낙 급격해 의심의 여지가 없었기 때문입니다. "
            "2020년 4월 저점까지 단 2개월로, 기록상 가장 짧은 침체이기도 합니다."
        ),
        "reveal": (
            "**2단 정답은 「예」** — 기록상 곡선은 또 한 번 적중했습니다.\n\n"
            "**그런데 침체의 원인이 무엇이었습니까?** 팬데믹이었습니다. "
            "채권시장이 감염병 대유행을 예측했을 리는 없습니다.\n\n"
            "체크리스트로 보면 오히려 「아니오」 쪽이었습니다. "
            "정책금리가 2%대로 절대 수준이 낮았고 물가도 1.6%로 낮아, "
            "긴축이 경기를 짓누르는 국면이 아니었기 때문입니다.\n\n"
            "**곡선 모양도 눈여겨보십시오.** 10년−3개월은 마이너스인데 10년−2년은 플러스입니다. "
            "3개월물은 정책금리에 묶여 높고, 2년물은 이미 인하를 앞당겨 반영해 내려왔기 때문입니다. "
            "30년물이 홀로 높은 것은 기간프리미엄 때문입니다.\n\n"
            "💡 **적중과 예측은 다릅니다.** 신호가 맞아떨어졌다고 해서 "
            "그 신호가 원인을 알고 있었다는 뜻은 아닙니다."
        ),
    },
    # -----------------------------------------------------
    "R5": {
        "label": "R5 · 2022년 11월 (역대 최장 역전 · 침체 없음)",
        "period": "2022년 11월",
        "curve": [4.32, 4.61, 4.73, 4.50, 4.34, 4.06, 3.99, 3.89, 4.00],
        "context": [
            ("정책금리", "3.75~4.00%", "가파른 인상이 진행 중"),
            ("실업률", "3.6%", "역사적 저점 부근"),
            ("소비자물가", "7.1%", "정점 9%대에서 내려오는 중"),
        ],
        "ans": "아니오",
        "nber": (
            "**NBER 판정** · **없습니다.**\n\n"
            "이 시점 이후 오늘까지 NBER이 판정한 침체는 한 번도 없습니다. "
            "역전은 여기서 시작해 **2024년 11월까지 25개월간** 이어졌고, "
            "2023년 5월에는 10년−3개월이 월평균 −1.74%p까지 벌어져 "
            "1980년대 초 이후 가장 깊었습니다.\n\n"
            "즉 **가장 길고 가장 깊었던 신호가 아무 일도 예고하지 못했습니다.**"
        ),
        "reveal": (
            "**2단 정답은 「아니오」**\n\n"
            "**왜 침체가 오지 않았을까요?** 이것도 논쟁 중이며 이렇게 설명됩니다. "
            "① 이민 유입으로 노동공급이 늘어 임금 압력 없이 고용이 유지됐다. "
            "② 가계가 저금리 고정 모기지에 묶여 있어 금리인상의 타격이 예전보다 작았다. "
            "③ 물가 상승이 공급망 요인에서 온 것이라 수요를 꺾지 않고도 잡혔다.\n\n"
            "**어느 하나로 정리되지 않았고, 정리되지 않았다는 사실 자체가 이 라운드의 교훈입니다.**\n\n"
            "💡 이 사건 이후 '역전은 반드시 침체를 부른다'는 문장을 그대로 쓰기 어려워졌습니다. "
            "교과서가 지금 이 순간에도 고쳐 쓰이고 있다는 뜻입니다."
        ),
    },
    # -----------------------------------------------------
    # ★ 현재 라운드 — 수업 당일 수치로 갱신하시면 좋습니다 (FRED T10Y3M 등)
    "R6": {
        "label": "R6 · 현재 (2026년 7월 · 정답 없음)",
        "period": "2026년 7월 (현재)",
        "curve": [3.87, 4.00, 4.05, 4.22, 4.26, 4.33, 4.46, 4.60, 5.10],
        "context": [
            ("10년−3개월", "+0.73%p", "플러스 유지"),
            ("정책금리", "3%대 후반", "인하 사이클 이후 안정"),
            # ↓ 수업 전 최신 물가 수치로 갱신하시면 좋습니다
            ("소비자물가", "수업 전 갱신", "방향도 함께 적어주세요"),
        ],
        "ans": None,
        "nber": (
            "**NBER 판정** · **아직 없습니다.**\n\n"
            "그리고 라운드 2에서 보셨듯, 설령 지금 침체가 진행 중이라 해도 "
            "NBER이 그것을 확정하기까지는 보통 **4개월에서 1년**이 걸립니다.\n\n"
            "즉 **지금이 침체인지조차 우리는 실시간으로 알 수 없습니다.**"
        ),
        "reveal": (
            "**정답은 아직 없습니다**\n\n"
            "곡선은 우상향으로 돌아왔습니다. 그렇다면 이제 안심해도 될까요?\n\n"
            "**역사는 그 반대를 말합니다.** 침체는 역전이 한창일 때가 아니라 "
            "**역전이 풀린 직후**에 시작된 경우가 많았습니다. "
            "2007년에는 역전 해소 6개월 뒤, 2001년에는 불과 몇 달 뒤에 침체가 시작됐습니다.\n\n"
            "**그리고 이번에는 깨끗하게 풀리지도 않았습니다.** "
            "2022년 11월에 시작된 역전은 2024년 11월까지 25개월간 이어졌는데, "
            "그 뒤에도 2025년 3~4월과 6~8월에 0 근처에서 다시 마이너스로 내려갔습니다. "
            "확실하게 플러스를 유지한 것은 2025년 9월부터입니다.\n\n"
            "다만 직전 역전은 이미 오보로 끝났습니다. "
            "뉴욕 연준 모형의 12개월 내 침체 확률은 최근 20% 남짓입니다.\n\n"
            "💡 여러분은 방금 **결과를 모른 채** 판단했습니다. "
            "앞의 다섯 라운드와 유일하게 다른 점이자, 실제 투자자가 늘 놓이는 자리입니다."
        ),
    },
}

ANSWERS = ["예", "아니오"]
# =========================================================


st.set_page_config(page_title=APP_TITLE, layout="wide")


@st.cache_resource
def init_connection() -> Client:
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


try:
    supabase = init_connection()
except Exception:
    st.error("수파베이스 연결 설정(Secrets)이 필요합니다.")
    st.stop()


# ---------------------------------------------------------
# 계산 함수
# ---------------------------------------------------------
def spread(curve, a, b):
    return curve[TENORS.index(a)] - curve[TENORS.index(b)]


def is_inverted(curve):
    """1단 정답 — 10년물이 3개월물보다 낮으면 역전"""
    return spread(curve, *INVERSION_PAIR) < 0


def read_answer(curve):
    return "예" if is_inverted(curve) else "아니오"


def calib_score(correct, confidence):
    """확신도를 반영한 보정 점수 (0~100).
    맞히면 100*(1-(1-p)^2), 틀리면 100*(1-p^2).
    확신 있게 틀리면 크게 깎이고, 조심스럽게 틀리면 거의 깎이지 않음."""
    p = CONF_P.get(confidence, 0.75)
    loss = (1 - p) ** 2 if correct else p ** 2
    return int(round(100 * (1 - loss)))


def read_session():
    try:
        r = supabase.table("yc_session").select("*").eq("id", 1).execute()
        if r.data:
            return r.data[0]
    except Exception:
        pass
    return {"class_name": None, "week": None, "phase": "waiting", "round_key": None}


def write_session(class_name, phase, round_key):
    supabase.table("yc_session").upsert({
        "id": 1, "class_name": class_name, "week": WEEK,
        "phase": phase, "round_key": round_key,
        "updated_at": datetime.now(timezone(timedelta(hours=9))).isoformat(),
    }, on_conflict="id").execute()


def curve_chart(curve, height=360):
    df = pd.DataFrame({"만기": TENORS, "수익률": curve})
    base = alt.Chart(df).encode(
        x=alt.X("만기:N", sort=TENORS, title="만기"),
        y=alt.Y("수익률:Q", title="수익률 (%)",
                scale=alt.Scale(zero=False, padding=20)),
    )
    line = base.mark_line(color="#A3182E", strokeWidth=3)
    pts = base.mark_point(color="#A3182E", size=90, filled=True)
    lbl = base.mark_text(dy=-16, fontSize=11, color="#222222").encode(
        text=alt.Text("수익률:Q", format=".2f"))
    return (line + pts + lbl).properties(height=height)


def render_round(rd, show_spread=True):
    st.altair_chart(curve_chart(rd["curve"]), use_container_width=True)
    if show_spread:
        s2 = spread(rd["curve"], "10Y", "2Y")
        s3 = spread(rd["curve"], "10Y", "3M")
        c1, c2 = st.columns(2)
        c1.metric("10년 − 2년", f"{s2:+.2f}%p")
        c2.metric("10년 − 3개월", f"{s3:+.2f}%p")
    cols = st.columns(len(rd["context"]))
    for col, (t, v, n) in zip(cols, rd["context"]):
        col.metric(t, v)
        col.caption(n)


CHECKLIST = """
**판단 체크리스트** — 아래 네 가지를 순서대로 확인하십시오.

1. **진짜 역전인가, 그냥 평탄한가?** 이 실습은 10년 − 3개월을 기준으로 삼습니다.
   같은 곡선이라도 10년 − 2년으로 보면 답이 달라질 수 있으니, 두 값을 모두 확인하십시오.
2. **역전의 폭이 얼마나 깊은가?** −0.05%p와 −1.5%p는 같은 '역전'이라도 무게가 다릅니다.
3. **정책금리 수준이 높은가?** 아래 참고 지표에 나옵니다. 같은 역전이라도 정책금리가
   5%대일 때와 2%대일 때는 경제를 짓누르는 힘이 다릅니다.
4. **물가와 실업률은 어떤 상태인가?** 참고 지표의 설명줄에 방향이 적혀 있습니다.
   물가가 오르는 중이면 긴축이 더 갈 수 있고, 꺾이는 중이면 곧 완화로 돌아설 수 있습니다.
   실업률이 매우 낮다면 이미 사이클 후반일 가능성이 큽니다.
"""


# ---------------------------------------------------------
# 세션 스테이트
# ---------------------------------------------------------
defaults = {
    "sname": "", "sid": "", "my_class": "", "my_week": "",
    "stage": "login", "phase": None,
    "sess_class": None, "sess_week": None, "sess_round": None,
    "voted_round": None, "my_read": None, "my_pred": None, "my_conf": None,
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v


def refresh_phase():
    s = read_session()
    st.session_state.phase = s.get("phase", "waiting")
    st.session_state.sess_class = s.get("class_name")
    st.session_state.sess_week = s.get("week")
    st.session_state.sess_round = s.get("round_key")


st.title(f"📉 {APP_TITLE}")

tab1, tab2 = st.tabs(["🗳️ 참여 (학생)", "🔐 교수 관리"])


# =====================================================================
# TAB 1 · 학생
# =====================================================================
with tab1:
    if st.session_state.phase is None:
        refresh_phase()

    phase = st.session_state.phase
    sess_class = st.session_state.sess_class
    sess_week = st.session_state.sess_week
    sess_round = st.session_state.sess_round

    # ---------- 교수 설정 전 ----------
    if st.session_state.stage == "login" and (phase == "waiting" or not sess_class):
        st.info("⏳ 교수님의 설정이 끝날 때까지 기다리세요.")
        if st.button("🔄 새로고침", type="primary"):
            refresh_phase()
            st.rerun()

    # ---------- 로그인 ----------
    elif st.session_state.stage == "login":
        st.success(f"**{sess_class}** · {sess_week} 수업이 열렸습니다.")
        c1, c2 = st.columns(2)
        name = c1.text_input("이름")
        sid = c2.text_input("학번")
        if st.button("로그인", type="primary"):
            if not name or not sid:
                st.error("이름과 학번을 모두 입력해 주세요.")
            else:
                try:
                    supabase.table("yc_students").upsert({
                        "subject": sess_class, "week": sess_week,
                        "student_id": sid, "student_name": name,
                    }, on_conflict="subject,week,student_id").execute()
                except Exception:
                    pass
                st.session_state.sname = name
                st.session_state.sid = sid
                st.session_state.my_class = sess_class
                st.session_state.my_week = sess_week
                st.session_state.stage = "in"
                st.rerun()

    # ---------- 참여 중 ----------
    else:
        st.caption(f"🎓 {st.session_state.sname}님 | {st.session_state.my_class} · {st.session_state.my_week}")
        rd = ROUNDS.get(sess_round) if sess_round else None

        # (1) 대기
        if phase in ("lobby", "waiting") or rd is None:
            st.warning("⏳ 교수님이 라운드를 열 때까지 기다려주세요.")
            with st.expander("📋 판단 체크리스트 (미리 읽어두세요)", expanded=True):
                st.markdown(CHECKLIST)
                st.caption("여섯 라운드 중 다섯은 '10년−3개월이 처음 마이너스로 돌아선 달'로 골랐습니다. "
                           "하나는 이 규칙에 걸리지 않는 예외입니다. 어느 것인지 찾아보십시오.")
            if st.button("🔄 새로고침", type="primary", key="rf_lobby"):
                refresh_phase()
                st.rerun()

        # (2) 투표
        elif phase == "voting":
            if st.session_state.voted_round == sess_round:
                st.success("✅ 제출 완료. 교수님이 결과를 공개할 때까지 기다려주세요.")
                if st.button("🔄 새로고침", type="primary", key="rf_voted"):
                    refresh_phase()
                    st.rerun()
            else:
                st.markdown("### 📉 어느 시점의 미국 국채 수익률 곡선입니다")
                st.caption("연도는 공개하지 않습니다. 곡선의 모양과 아래 지표만 보고 판단하십시오.")
                render_round(rd)

                with st.expander("📋 판단 체크리스트"):
                    st.markdown(CHECKLIST)

                st.divider()

                with st.form(f"vote_{sess_round}"):
                    st.markdown("#### 1단계 · 이 곡선은 **역전** 상태입니까?")
                    st.caption("10년물이 3개월물보다 낮으면 역전입니다. 정답이 분명한 문항입니다.")
                    a_read = st.radio("역전 여부", ANSWERS, horizontal=True,
                                      label_visibility="collapsed")

                    st.markdown("#### 2단계 · 이 시점으로부터 **1년 안에** 침체가 시작되었을까요?")
                    st.caption("침체 여부는 NBER(전미경제연구소)의 공식 판정을 기준으로 합니다.")
                    a_pred = st.radio("침체 예측", ANSWERS, horizontal=True,
                                      label_visibility="collapsed")

                    conf = st.slider("2단계 답에 얼마나 확신하십니까?", 1, 5, 3,
                                     help="확신 있게 틀리면 점수가 크게 깎입니다. "
                                          "모를 때는 낮게 잡는 것이 유리합니다.")
                    reason = st.text_input("한 줄 근거 (선택)", max_chars=60,
                                           placeholder="예: 물가가 꺾이는 중이라 곧 완화로 돌아설 듯")

                    if st.form_submit_button("답 제출", type="primary"):
                        s_read = 1 if a_read == read_answer(rd["curve"]) else 0
                        s_pred = (None if rd["ans"] is None
                                  else calib_score(a_pred == rd["ans"], conf))
                        try:
                            supabase.table("yc_votes").upsert({
                                "subject": st.session_state.my_class,
                                "week": st.session_state.my_week,
                                "round_key": sess_round,
                                "student_id": st.session_state.sid,
                                "student_name": st.session_state.sname,
                                "answer_read": a_read, "answer_pred": a_pred,
                                "confidence": conf, "reason": reason or None,
                                "score_read": s_read, "score_pred": s_pred,
                            }, on_conflict="subject,week,round_key,student_id").execute()
                        except Exception:
                            pass
                        st.session_state.voted_round = sess_round
                        st.session_state.my_read = a_read
                        st.session_state.my_pred = a_pred
                        st.session_state.my_conf = conf
                        st.rerun()

        # (3) 정답 공개
        elif phase == "reveal":
            st.markdown(f"## 📅 방금 보신 곡선은 **{rd['period']}** 입니다")
            st.divider()

            correct_read = read_answer(rd["curve"])
            my_read = st.session_state.get("my_read")
            my_pred = st.session_state.get("my_pred")
            my_conf = st.session_state.get("my_conf")

            st.markdown("### 1단계 · 곡선 읽기")
            c1, c2 = st.columns(2)
            if my_read:
                c1.metric("나의 답", my_read)
            c2.metric("정답", correct_read)
            if my_read == correct_read:
                st.success("✅ 곡선을 정확히 읽으셨습니다.")
            elif my_read:
                s3 = spread(rd["curve"], "10Y", "3M")
                st.warning(f"10년 − 3개월 = {s3:+.2f}%p 이므로 정답은 「{correct_read}」입니다.")

            st.divider()
            st.markdown("### 2단계 · 침체 예측")

            if rd["ans"] is None:
                st.info("이 라운드는 정답이 없습니다.")
                if my_pred:
                    st.metric("나의 답", f"{my_pred} (확신도 {my_conf})")
            else:
                c1, c2, c3 = st.columns(3)
                if my_pred:
                    c1.metric("나의 답", f"{my_pred}")
                    c1.caption(f"확신도 {my_conf}")
                c2.metric("실제", rd["ans"])
                if my_pred:
                    sc = calib_score(my_pred == rd["ans"], my_conf)
                    c3.metric("보정 점수", f"{sc}점")
                    if my_pred == rd["ans"]:
                        st.success("🎯 맞히셨습니다."
                                   + (" 확신도까지 높아 만점에 가깝습니다." if my_conf >= 4 else ""))
                    else:
                        if my_conf >= 4:
                            st.warning("빗나갔고 확신도까지 높아 점수가 크게 깎였습니다. "
                                       "모를 때 모른다고 표시하는 것도 실력입니다.")
                        else:
                            st.info("빗나갔지만 확신도를 낮게 잡으셔서 손실이 작습니다. "
                                    "좋은 보정입니다.")

            st.markdown(rd["reveal"])
            with st.expander("🏛️ NBER 공식 판정 보기", expanded=True):
                st.markdown(rd["nber"])
            st.divider()
            if st.button("🔄 다음 라운드 확인", type="primary", key="rf_reveal"):
                refresh_phase()
                st.rerun()


# =====================================================================
# TAB 2 · 교수 관리
# =====================================================================
with tab2:
    pw = st.text_input("교수 비밀번호", type="password")

    if pw == ADMIN_PASSWORD:
        st.success("관리자 모드 활성화")
        cur = read_session()
        cur_class = cur.get("class_name")
        cur_phase, cur_round = cur.get("phase", "waiting"), cur.get("round_key")

        labels = {"waiting": "⚪ 설정 전", "lobby": "🟡 로그인 받는 중",
                  "voting": "🔵 투표 진행 중", "reveal": "🟢 정답 공개됨"}
        st.caption("현재 상태 : " + labels.get(cur_phase, cur_phase)
                   + (f"  ·  {cur_class}" if cur_class else "")
                   + (f"  ·  {cur_round}" if cur_round else ""))
        st.divider()

        # ---------- 1. 과목 설정 ----------
        st.subheader("1️⃣ 과목 설정")
        c1, c2 = st.columns([3.4, 1.6])
        sel_class = c1.selectbox("과목", CLASS_LIST,
                                 index=CLASS_LIST.index(cur_class) if cur_class in CLASS_LIST else 0)
        c2.write("")
        c2.write("")
        if c2.button("📢 이 과목으로 열기", use_container_width=True):
            write_session(sel_class, "lobby", None)
            st.rerun()

        st.divider()

        if not cur_class:
            st.info("먼저 과목을 설정해주세요.")
        else:
            # ---------- 2. 로그인 현황 ----------
            st.subheader("2️⃣ 로그인 현황")
            if st.button("🔄 로그인 학생 수 새로고침"):
                try:
                    r = supabase.table("yc_students").select("student_id")\
                        .eq("subject", cur_class).eq("week", WEEK).execute()
                    st.session_state.n_logged = len(r.data)
                except Exception:
                    st.session_state.n_logged = None
            n = st.session_state.get("n_logged")
            st.metric("현재 로그인 학생 수", f"{n}명" if n is not None else "— 버튼을 눌러주세요")
            st.caption("자동 갱신은 하지 않습니다.")

            st.divider()

            # ---------- 3. 라운드 진행 ----------
            st.subheader("3️⃣ 라운드 진행")
            st.caption("🖥️ 이 화면은 교실에 띄워도 됩니다. 시점과 정답은 감춰져 있습니다.")

            keys = list(ROUNDS.keys())
            sel_round = st.selectbox(
                "라운드 선택", keys,
                index=keys.index(cur_round) if cur_round in keys else 0,
                format_func=lambda k: f"라운드 {keys.index(k) + 1}"
            )
            rsel = ROUNDS[sel_round]

            b1, b2 = st.columns(2)
            if b1.button("🗳️ 투표 시작", type="primary", use_container_width=True):
                write_session(cur_class, "voting", sel_round)
                st.success("투표가 열렸습니다. 학생들에게 새로고침을 안내해주세요.")
                st.rerun()
            if b2.button("📢 정답 공개", use_container_width=True):
                write_session(cur_class, "reveal", sel_round)
                st.rerun()

            # 정답·시점은 명시적으로 켤 때만 보이도록
            if st.checkbox("🔒 시점과 정답 보기 — 교실 화면에 띄우지 마세요"):
                st.warning(
                    f"**{rsel['period']}**  ·  "
                    f"1단 정답 : **{read_answer(rsel['curve'])}**  ·  "
                    + ("2단 정답 : **없음**" if rsel["ans"] is None
                       else f"2단 정답 : **{rsel['ans']}**")
                )
                with st.expander("해설 전문 보기"):
                    render_round(rsel)
                    st.markdown("---")
                    st.markdown(rsel["reveal"])
                    st.markdown("---")
                    st.markdown(rsel["nber"])

            st.divider()

            # ---------- 4. 결과 ----------
            st.subheader("4️⃣ 결과 보기")
            if st.button("📊 결과 불러오기", type="primary"):
                st.session_state.show_res = True

            if st.session_state.get("show_res"):
                try:
                    ls = supabase.table("yc_students").select("student_id")\
                        .eq("subject", cur_class).eq("week", WEEK).execute()
                    n_login = len(ls.data)
                except Exception:
                    n_login = 0
                try:
                    vs = supabase.table("yc_votes").select("*")\
                        .eq("subject", cur_class).eq("week", WEEK).execute()
                    allv = pd.DataFrame(vs.data)
                except Exception:
                    allv = pd.DataFrame()

                view_round = cur_round or sel_round
                cv = allv[allv["round_key"] == view_round] if not allv.empty else pd.DataFrame()

                m1, m2, m3 = st.columns(3)
                m1.metric("로그인 학생 수", f"{n_login}명")
                m2.metric("이번 라운드 응답", f"{len(cv)}명")
                m3.metric("참여율", f"{len(cv)/n_login*100:.0f}%" if n_login else "—")

                if cv.empty:
                    st.info("아직 응답이 없습니다.")
                else:
                    rd = ROUNDS[view_round]
                    correct_read = read_answer(rd["curve"])

                    # --- 1단 ---
                    st.markdown("#### 1단계 · 곡선 읽기")
                    ok_read = int(cv["score_read"].fillna(0).sum())
                    k1, k2 = st.columns(2)
                    k1.metric("정답", correct_read)
                    k2.metric("적중", f"{ok_read}/{len(cv)}명 ({ok_read/len(cv)*100:.0f}%)")
                    st.caption("이 문항의 적중률이 높다면 학생들이 곡선을 읽을 줄 안다는 뜻입니다.")

                    st.divider()

                    # --- 2단 ---
                    st.markdown("#### 2단계 · 침체 예측")
                    dist = cv["answer_pred"].value_counts().reindex(ANSWERS).fillna(0).reset_index()
                    dist.columns = ["답", "인원수"]
                    ch = alt.Chart(dist).mark_bar(size=90).encode(
                        x=alt.X("답:N", sort=ANSWERS, title=None),
                        y=alt.Y("인원수:Q", title="인원수(명)"),
                        color=alt.Color("답:N", scale=alt.Scale(
                            domain=ANSWERS, range=["#A3182E", "#2F4B7C"]), legend=None)
                    ).properties(height=320)
                    st.altair_chart(ch, use_container_width=True)

                    if rd["ans"] is not None:
                        hit = (cv["answer_pred"] == rd["ans"]).sum()
                        avg = cv["score_pred"].dropna().mean()
                        p1, p2, p3 = st.columns(3)
                        p1.metric("실제", rd["ans"])
                        p2.metric("적중", f"{hit}/{len(cv)}명 ({hit/len(cv)*100:.0f}%)")
                        p3.metric("반 평균 보정점수", f"{avg:.0f}점" if pd.notna(avg) else "—")

                        # 확신도별 적중률 — 자기과신 확인
                        tmp = cv.copy()
                        tmp["맞음"] = (tmp["answer_pred"] == rd["ans"]).astype(int)
                        byc = tmp.groupby("confidence").agg(
                            응답수=("맞음", "count"),
                            적중률=("맞음", "mean"),
                            평균점수=("score_pred", "mean"),
                        ).reset_index()
                        byc["적중률"] = (byc["적중률"] * 100).round(0)
                        byc["평균점수"] = byc["평균점수"].round(0)
                        byc.columns = ["확신도", "응답수", "적중률(%)", "평균 보정점수"]
                        st.markdown("##### 확신도별 적중률 — 자신 있을수록 잘 맞혔을까?")
                        st.dataframe(byc, use_container_width=True, hide_index=True)
                        st.caption("확신도가 올라가는데 적중률이 따라 오르지 않는다면, "
                                   "그것이 바로 자기과신입니다.")
                    else:
                        st.info("이 라운드는 정답이 없어 채점하지 않습니다.")

                    reasons = cv[cv["reason"].notna()]["reason"].tolist()
                    if reasons:
                        with st.expander(f"💬 학생들이 적은 근거 ({len(reasons)}개)"):
                            for t in reasons:
                                st.markdown(f"- {t}")

                    st.divider()

                    # --- 전체 라운드 요약 ---
                    if not allv.empty:
                        with st.expander("🏆 학생별 누적 성적"):
                            summ = allv.groupby(["student_id", "student_name"]).agg(
                                읽기점수=("score_read", "sum"),
                                예측평균=("score_pred", "mean"),
                            ).reset_index()
                            summ["예측평균"] = summ["예측평균"].round(0)
                            summ.columns = ["학번", "이름", "읽기 정답수", "예측 평균점수"]
                            st.dataframe(summ.sort_values("예측 평균점수", ascending=False),
                                         use_container_width=True, hide_index=True)

                        with st.expander("📈 라운드별 적중률 한눈에 보기"):
                            rows = []
                            for k, v in ROUNDS.items():
                                sub = allv[allv["round_key"] == k]
                                if sub.empty:
                                    continue
                                r_ok = sub["score_read"].fillna(0).mean() * 100
                                if v["ans"] is None:
                                    p_ok, p_sc = None, None
                                else:
                                    p_ok = (sub["answer_pred"] == v["ans"]).mean() * 100
                                    p_sc = sub["score_pred"].dropna().mean()
                                rows.append({
                                    "라운드": k, "응답수": len(sub),
                                    "읽기 적중률(%)": round(r_ok),
                                    "예측 적중률(%)": "—" if p_ok is None else round(p_ok),
                                    "예측 평균점수": "—" if p_sc is None else round(p_sc),
                                })
                            if rows:
                                st.dataframe(pd.DataFrame(rows),
                                             use_container_width=True, hide_index=True)
                                st.caption("읽기 적중률은 높은데 예측 적중률이 50% 근처라면, "
                                           "그것이 오늘의 결론입니다.")

                    st.download_button(
                        "📥 원자료 CSV",
                        data=allv.to_csv(index=False).encode("utf-8-sig"),
                        file_name=f"{cur_class}_{WEEK}_금리역전.csv",
                        mime="text/csv"
                    )

            st.divider()

            # ---------- 5. 정리 ----------
            st.subheader("5️⃣ 수업 종료 및 기록 관리")

            e1, e2 = st.columns(2)
            with e1:
                st.markdown("**수업 종료**")
                st.caption("학생 화면이 대기 상태로 돌아갑니다. 기록은 그대로 남습니다.")
                if st.button("⏹️ 수업 종료 (대기 상태로)", use_container_width=True):
                    write_session(None, "waiting", None)
                    st.session_state.show_res = False
                    st.session_state.n_logged = None
                    st.rerun()

            with e2:
                st.markdown("**응답 기록 삭제**")
                st.caption(f"[{cur_class}]의 투표와 로그인 기록을 모두 지웁니다. "
                           "리허설 후 정리하거나 같은 과목을 다시 진행할 때 쓰세요.")
                with st.expander("🗑️ 삭제하기"):
                    st.error("되돌릴 수 없습니다. 필요하면 먼저 CSV를 내려받으세요.")
                    confirm = st.text_input("삭제하려면 아래에 **삭제**라고 입력하세요",
                                            key="del_confirm")
                    if st.button("영구 삭제 실행", type="primary",
                                 disabled=(confirm != "삭제"), use_container_width=True):
                        try:
                            supabase.table("yc_votes").delete()\
                                .eq("subject", cur_class).eq("week", WEEK).execute()
                            supabase.table("yc_students").delete()\
                                .eq("subject", cur_class).eq("week", WEEK).execute()
                            st.session_state.show_res = False
                            st.session_state.n_logged = None
                            st.success(f"[{cur_class}]의 기록을 모두 삭제했습니다.")
                        except Exception as e:
                            st.error(f"삭제 실패: {e}")

                st.caption("※ 학생 기기에서도 다시 참여하려면 브라우저를 새로고침해야 합니다.")

    elif pw:
        st.error("비밀번호 불일치")
