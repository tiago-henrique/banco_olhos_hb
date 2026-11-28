import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

st.set_page_config(page_title="Banco de Olhos – Hospital de Base", page_icon="👁️", layout="wide")

# ---------------------------------------------------------------- tema hospitalar
AZUL_ESCURO, AZUL, TEAL = "#0B3C5D", "#0B6E99", "#1FA39A"
PALETA = [AZUL, TEAL, "#5FA8D3", "#1B4965", "#62B6CB", "#BEE9E8"]
px.defaults.template = "plotly_white"
px.defaults.color_discrete_sequence = PALETA

st.markdown(
    f"""
    <style>
    .block-container {{ padding-top: 1.5rem; max-width: 1300px; }}
    .banner {{
        background: linear-gradient(90deg, {AZUL_ESCURO} 0%, {AZUL} 100%);
        color: #fff; padding: 1.1rem 1.5rem; border-radius: 12px; margin-bottom: 1.2rem;
    }}
    .banner h1 {{ color: #fff; font-size: 1.7rem; margin: 0; padding: 0; }}
    .banner p {{ color: #D6E8F2; margin: .2rem 0 0 0; font-size: .9rem; }}
    h2, h3 {{ color: {AZUL_ESCURO}; border-left: 4px solid {TEAL}; padding-left: .6rem; }}
    [data-testid="stMetric"] {{
        background: #fff; border: 1px solid #DCE6EE; border-top: 4px solid {AZUL};
        border-radius: 10px; padding: .8rem 1rem; box-shadow: 0 1px 3px rgba(11,60,93,.08);
    }}
    [data-testid="stMetricLabel"] {{ color: #5B7184; }}
    [data-testid="stMetricValue"] {{ color: {AZUL_ESCURO}; font-weight: 700; }}
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------- campos
CAMPO_CORNEA = "pc_codigo"              # 1 registro com código = 1 córnea cadastrada
CAMPO_STATUS = "pc_status_cornea"
CAMPO_CLASSIF = "pc_classificacao"
CAMPOS_BOTAO = ["pc_preservado", "pc_priorizado", "pc_retorno_botao"]  # campos Sim/Não
ESCLERA_DIREITA = "ie_preservacao_d"
ESCLERA_ESQUERDA = "ie_preservacao_e"
VALIDADE_CORNEA = "pc_data_validade_cornea"   # validade da córnea (tecido)
VALIDADE_ESCLERA = "ie_validade_tecido"       # validade da esclera (tecido)


# ---------------------------------------------------------------- REDCap
def api(**dados):
    r = requests.post(
        st.secrets["REDCAP_URL"],
        data={"token": st.secrets["REDCAP_TOKEN"], "format": "json", "returnFormat": "json", **dados},
        timeout=90,
    )
    r.raise_for_status()
    return r.json()


def parse_choices(txt):
    out = {}
    for item in str(txt or "").split("|"):
        if "," in item:
            k, v = item.split(",", 1)
            out[k.strip()] = v.strip()
    return out


@st.cache_data(ttl=600, show_spinner="Carregando dados do REDCap...")
def carregar():
    meta = api(content="metadata")
    registros = api(content="record", type="flat", rawOrLabel="raw")
    labels, escolhas = {}, {}
    for m in meta:
        f = m["field_name"]
        labels[f] = m["field_label"]
        if m["field_type"] == "yesno":
            escolhas[f] = {"1": "Sim", "0": "Não"}
        elif m["field_type"] in ("radio", "dropdown"):
            escolhas[f] = parse_choices(m["select_choices_or_calculations"])
    df = pd.DataFrame(registros).replace("", pd.NA)
    # junta linhas de instrumentos repetitivos: 1 linha por registro
    df = df.groupby("record_id", sort=False).first().reset_index()
    return df, labels, escolhas



# ---------------------------------------------------------------- atualização automática
def assinatura():
    """Impressão digital dos dados no REDCap: muda se houver registro novo ou editado."""
    dados = api(content="record", type="flat", rawOrLabel="raw")
    return hashlib.md5(json.dumps(dados, sort_keys=True).encode()).hexdigest()


@st.fragment(run_every="60s")
def monitorar_redcap():
    nova = assinatura()
    if st.session_state.setdefault("assinatura", nova) != nova:
        st.session_state["assinatura"] = nova
        st.cache_data.clear()
        st.rerun(scope="app")


df, labels, escolhas = carregar()


def decodificar(campo):
    if campo not in df:
        return pd.Series(dtype=object)
    return df[campo].map(escolhas.get(campo, {})).fillna(df[campo]).dropna()


def contagem(campo):
    s = decodificar(campo).value_counts().rename_axis("Categoria").reset_index(name="Quantidade")
    return s


def barras(campo, titulo):
    d = contagem(campo)
    if d.empty:
        st.info("Sem dados.")
        return
    fig = px.bar(d, x="Categoria", y="Quantidade", text="Quantidade", title=titulo)
    fig.update_traces(marker_color=AZUL, textposition="outside")
    fig.update_layout(xaxis_title=None, yaxis_title=None, height=360,
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      title_font_color=AZUL_ESCURO)
    st.plotly_chart(fig, use_container_width=True)


def n_sim(campo):
    return int((df[campo] == "1").sum()) if campo in df else 0



def tabela_validade():
    hoje = pd.Timestamp(datetime.now(ZoneInfo("America/Sao_Paulo")).date())
    partes = []
    for tecido, campo in [("Córnea", VALIDADE_CORNEA), ("Esclera", VALIDADE_ESCLERA)]:
        if campo not in df:
            continue
        status = "—"
        if tecido == "Córnea" and CAMPO_STATUS in df:
            status = df[CAMPO_STATUS].map(escolhas.get(CAMPO_STATUS, {})).fillna(df[CAMPO_STATUS]).fillna("—")
        d = pd.DataFrame({
            "Registro": df["record_id"],
            "Código": df[CAMPO_CORNEA] if CAMPO_CORNEA in df else "—",
            "Tecido": tecido,
            "Status": status,
            "Validade": pd.to_datetime(df[campo], errors="coerce"),
        }).dropna(subset=["Validade"])
        partes.append(d)
    if not partes:
        return pd.DataFrame(), hoje
    t = pd.concat(partes, ignore_index=True)
    t["Dias restantes"] = (t["Validade"] - hoje).dt.days
    return t.sort_values("Dias restantes"), hoje


# ---------------------------------------------------------------- dados derivados
total_corneas = int(df[CAMPO_CORNEA].notna().sum()) if CAMPO_CORNEA in df else 0
esc_d = int(df[ESCLERA_DIREITA].notna().sum()) if ESCLERA_DIREITA in df else 0
esc_e = int(df[ESCLERA_ESQUERDA].notna().sum()) if ESCLERA_ESQUERDA in df else 0
rotulos_esc = pd.concat([decodificar(ESCLERA_DIREITA), decodificar(ESCLERA_ESQUERDA)])
esc_inteira = int(rotulos_esc.astype(str).str.contains("inteira", case=False).sum())
total_escleras = esc_d + esc_e

# ---------------------------------------------------------------- layout
st.markdown(
    '<div class="banner"><h1>👁️ Banco de Olhos – Hospital de Base</h1>'
    "<p>Painel de gestão de tecidos oculares · dados em tempo real via REDCap</p></div>",
    unsafe_allow_html=True,
)
col_t, col_b = st.columns([6, 1])
col_t.caption("Atualização automática: o painel verifica o REDCap a cada 60 segundos.")
monitorar_redcap()
if col_b.button("🔄 Atualizar"):
    st.cache_data.clear()
    st.rerun()

k1, k2 = st.columns(2)
k1.metric("Total de córneas", total_corneas)
k2.metric("Total de escleras", total_escleras)

st.subheader("⏳ Validade dos tecidos")
val, hoje = tabela_validade()
if val.empty:
    st.info("Nenhum tecido com data de validade preenchida.")
else:
    f1, f2, f3 = st.columns([1, 2, 1])
    janela = f1.slider("Alertar com até (dias)", 1, 30, 7)
    status_opcoes = sorted(val["Status"].astype(str).unique())
    status_sel = f2.multiselect("Status", status_opcoes, default=status_opcoes)
    incluir_vencidos = f3.checkbox("Incluir vencidos", value=True)

    v = val[val["Status"].astype(str).isin(status_sel)]
    alerta = v[v["Dias restantes"] <= janela]
    if not incluir_vencidos:
        alerta = alerta[alerta["Dias restantes"] >= 0]

    m1, m2 = st.columns(2)
    m1.metric("Vencidos", int((v["Dias restantes"] < 0).sum()))
    m2.metric(f"Vencem em até {janela} dias", int(v["Dias restantes"].between(0, janela).sum()))

    if alerta.empty:
        st.success("Nenhum tecido vencido ou próximo do vencimento.")
    else:
        alerta = alerta.assign(
            Situação=alerta["Dias restantes"].map(
                lambda d: "🔴 Vencido" if d < 0 else ("🟠 Vence hoje" if d == 0 else "🟡 A vencer")
            )
        )
        st.dataframe(
            alerta[["Situação", "Tecido", "Código", "Registro", "Status", "Validade", "Dias restantes"]],
            hide_index=True,
            use_container_width=True,
            column_config={"Validade": st.column_config.DateColumn("Validade", format="DD/MM/YYYY")},
        )

st.subheader("Córneas")
c1, c2 = st.columns(2)
with c1:
    barras(CAMPO_STATUS, "Córneas por status")
with c2:
    barras(CAMPO_CLASSIF, "Classificação")

st.subheader("Botão corneano")
cols = st.columns(len(CAMPOS_BOTAO))
for col, campo in zip(cols, CAMPOS_BOTAO):
    col.metric(labels.get(campo, campo), n_sim(campo))

st.subheader("Escleras")
e1, e2, e3 = st.columns(3)
e1.metric("Inteira", esc_inteira)
e2.metric("Direita", esc_d)
e3.metric("Esquerda", esc_e)
g1, g2 = st.columns(2)
with g1:
    barras(ESCLERA_DIREITA, "Esclera direita")
with g2:
    barras(ESCLERA_ESQUERDA, "Esclera esquerda")

with st.expander("Dados brutos"):
    st.dataframe(df, use_container_width=True)
