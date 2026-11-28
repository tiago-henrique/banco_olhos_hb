import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

st.set_page_config(page_title="Banco de Olhos – Hospital de Base", page_icon="👁️", layout="wide")
TZ = ZoneInfo("America/Sao_Paulo")

# ---------------------------------------------------------------- campos
CAMPO_CORNEA = "pc_codigo"              # 1 registro com código = 1 córnea cadastrada
CAMPO_STATUS = "pc_status_cornea"
CAMPO_CLASSIF = "pc_classificacao"
CAMPOS_BOTAO = ["pc_preservado", "pc_priorizado", "pc_retorno_botao"]  # campos Sim/Não
ESCLERA_DIREITA = "ie_preservacao_d"
ESCLERA_ESQUERDA = "ie_preservacao_e"
VALIDADE_CORNEA = "pc_data_validade_cornea"   # validade da córnea (tecido)
VALIDADE_ESCLERA = "ie_validade_tecido"       # validade da esclera (tecido)

# ---------------------------------------------------------------- tema hospitalar
AZUL_ESCURO, AZUL, TEAL, CINZA = "#0B3C5D", "#0B6E99", "#1FA39A", "#C9D6E2"
PALETA = [AZUL, TEAL, "#5FA8D3", "#1B4965", "#62B6CB", "#9AD1D4"]
px.defaults.template = "plotly_white"
px.defaults.color_discrete_sequence = PALETA

st.markdown(
    f"""
    <style>
    .block-container {{ padding-top: 1.2rem; max-width: 1350px; }}
    [data-testid="stSidebar"] {{ background: #fff; border-right: 1px solid #DCE6EE; }}
    .banner {{
        background: linear-gradient(100deg, {AZUL_ESCURO} 0%, {AZUL} 70%, {TEAL} 100%);
        color: #fff; padding: 1.2rem 1.6rem; border-radius: 14px; margin-bottom: 1rem;
        box-shadow: 0 4px 14px rgba(11,60,93,.18);
    }}
    .banner h1 {{ color: #fff; font-size: 1.7rem; margin: 0; padding: 0; }}
    .banner p {{ color: #D6E8F2; margin: .25rem 0 0 0; font-size: .9rem; }}
    [data-testid="stMetric"] {{
        background: #fff; border: 1px solid #DCE6EE; border-left: 5px solid {TEAL};
        border-radius: 12px; padding: .9rem 1.1rem; box-shadow: 0 1px 4px rgba(11,60,93,.08);
    }}
    [data-testid="stMetricLabel"] {{ color: #5B7184; font-size: .85rem; }}
    [data-testid="stMetricValue"] {{ color: {AZUL_ESCURO}; font-weight: 700; font-size: 2rem; }}
    [data-testid="stVerticalBlockBorderWrapper"] {{
        background: #fff; border-radius: 12px; border-color: #DCE6EE;
    }}
    button[data-baseweb="tab"] {{ font-weight: 600; }}
    h3 {{ color: {AZUL_ESCURO}; }}
    </style>
    """,
    unsafe_allow_html=True,
)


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
    df = df.groupby("record_id", sort=False).first().reset_index()  # 1 linha por registro
    return df, labels, escolhas, datetime.now(TZ)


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


df, labels, escolhas, atualizado = carregar()


# ---------------------------------------------------------------- funções
def decodificar(campo):
    if campo not in df:
        return pd.Series(dtype=object)
    return df[campo].map(escolhas.get(campo, {})).fillna(df[campo]).dropna()


def contagem(campo):
    return decodificar(campo).value_counts().rename_axis("Categoria").reset_index(name="Quantidade")


def n_resp(campo, valor):
    return int((df[campo] == valor).sum()) if campo in df else 0


def estilo(fig, titulo, altura=340):
    fig.update_layout(
        title=dict(text=titulo, font=dict(size=16, color=AZUL_ESCURO)),
        height=altura, margin=dict(t=55, b=15, l=10, r=10),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=-0.08), xaxis_title=None, yaxis_title=None,
    )
    st.plotly_chart(fig)


def donut(campo, titulo):
    with st.container(border=True):
        d = contagem(campo)
        if d.empty:
            st.caption(titulo)
            st.info("Sem dados.")
            return
        fig = px.pie(d, names="Categoria", values="Quantidade", hole=0.58)
        fig.update_traces(textinfo="value+percent", marker_line=dict(color="#fff", width=2))
        estilo(fig, titulo)


def barras(campo, titulo):
    with st.container(border=True):
        d = contagem(campo)
        if d.empty:
            st.caption(titulo)
            st.info("Sem dados.")
            return
        fig = px.bar(d, x="Categoria", y="Quantidade", text="Quantidade")
        fig.update_traces(marker_color=AZUL, textposition="outside")
        estilo(fig, titulo)


def tabela_validade():
    hoje = pd.Timestamp(datetime.now(TZ).date())
    partes = []
    for tecido, campo in [("Córnea", VALIDADE_CORNEA), ("Esclera", VALIDADE_ESCLERA)]:
        if campo not in df:
            continue
        status = "—"
        if tecido == "Córnea" and CAMPO_STATUS in df:
            status = df[CAMPO_STATUS].map(escolhas.get(CAMPO_STATUS, {})).fillna(df[CAMPO_STATUS]).fillna("—")
        partes.append(pd.DataFrame({
            "Registro": df["record_id"],
            "Código": df[CAMPO_CORNEA] if CAMPO_CORNEA in df else "—",
            "Tecido": tecido,
            "Status": status,
            "Validade": pd.to_datetime(df[campo], errors="coerce"),
        }).dropna(subset=["Validade"]))
    if not partes:
        return pd.DataFrame()
    t = pd.concat(partes, ignore_index=True)
    t["Dias restantes"] = (t["Validade"] - hoje).dt.days
    return t.sort_values("Dias restantes")


# ---------------------------------------------------------------- números
total_corneas = int(df[CAMPO_CORNEA].notna().sum()) if CAMPO_CORNEA in df else 0
esc_d = int(df[ESCLERA_DIREITA].notna().sum()) if ESCLERA_DIREITA in df else 0
esc_e = int(df[ESCLERA_ESQUERDA].notna().sum()) if ESCLERA_ESQUERDA in df else 0
rotulos_esc = pd.concat([decodificar(ESCLERA_DIREITA), decodificar(ESCLERA_ESQUERDA)])
esc_inteira = int(rotulos_esc.astype(str).str.contains("inteira", case=False).sum())
total_escleras = esc_d + esc_e

# ---------------------------------------------------------------- barra lateral
with st.sidebar:
    st.markdown("### ⚙️ Configurações")
    janela = st.slider("Alertar vencimento com até (dias)", 1, 30, 7)
    if st.button("🔄 Atualizar agora"):
        st.cache_data.clear()
        st.rerun()
    st.caption(f"Última leitura: {atualizado:%d/%m/%Y %H:%M}")
    st.caption("O painel verifica o REDCap a cada 60 segundos.")
monitorar_redcap()

val = tabela_validade()
vencidos = int((val["Dias restantes"] < 0).sum()) if not val.empty else 0
a_vencer = int(val["Dias restantes"].between(0, janela).sum()) if not val.empty else 0

# ---------------------------------------------------------------- cabeçalho e indicadores
st.markdown(
    '<div class="banner"><h1>👁️ Banco de Olhos – Hospital de Base</h1>'
    "<p>Painel de gestão de tecidos oculares · dados em tempo real via REDCap</p></div>",
    unsafe_allow_html=True,
)

k = st.columns(5)
k[0].metric("Córneas", total_corneas)
k[1].metric("Escleras", total_escleras)
k[2].metric("Botões preservados", n_resp("pc_preservado", "1"))
k[3].metric("Botões priorizados", n_resp("pc_priorizado", "1"))
k[4].metric(f"Vencem em {janela} dias", a_vencer, delta=f"{vencidos} vencido(s)" if vencidos else None,
            delta_color="inverse")

if vencidos or a_vencer:
    st.warning(f"⚠️ {a_vencer} tecido(s) vencem em até {janela} dias e {vencidos} já estão vencidos. "
               "Veja a aba **Validade**.")

# ---------------------------------------------------------------- abas
aba1, aba2, aba3, aba4 = st.tabs(["📊 Visão geral", "⚪ Escleras", "⏳ Validade", "🗂️ Dados"])

with aba1:
    c1, c2 = st.columns(2)
    with c1:
        donut(CAMPO_STATUS, "Córneas por status")
    with c2:
        donut(CAMPO_CLASSIF, "Classificação")

    c3, c4 = st.columns(2)
    with c3:
        with st.container(border=True):
            linhas = []
            for c in CAMPOS_BOTAO:
                nome = labels.get(c, c)
                linhas += [{"Campo": nome, "Resposta": "Sim", "Qtd": n_resp(c, "1")},
                           {"Campo": nome, "Resposta": "Não", "Qtd": n_resp(c, "0")}]
            fig = px.bar(pd.DataFrame(linhas), y="Campo", x="Qtd", color="Resposta", orientation="h",
                         barmode="group", text="Qtd", color_discrete_map={"Sim": AZUL, "Não": CINZA})
            estilo(fig, "Botão corneano")
    with c4:
        with st.container(border=True):
            fig = px.bar(pd.DataFrame({"Tipo": ["Inteira", "Direita", "Esquerda"],
                                       "Qtd": [esc_inteira, esc_d, esc_e]}),
                         x="Tipo", y="Qtd", text="Qtd")
            fig.update_traces(marker_color=[TEAL, AZUL, "#5FA8D3"], textposition="outside")
            estilo(fig, "Escleras")

with aba2:
    m = st.columns(4)
    m[0].metric("Total de escleras", total_escleras)
    m[1].metric("Inteira", esc_inteira)
    m[2].metric("Direita", esc_d)
    m[3].metric("Esquerda", esc_e)
    g1, g2 = st.columns(2)
    with g1:
        barras(ESCLERA_DIREITA, "Esclera direita")
    with g2:
        barras(ESCLERA_ESQUERDA, "Esclera esquerda")

with aba3:
    if val.empty:
        st.info("Nenhum tecido com data de validade preenchida.")
    else:
        f1, f2 = st.columns([3, 1])
        opcoes = sorted(val["Status"].astype(str).unique())
        sel = f1.multiselect("Status", opcoes, default=opcoes)
        incluir = f2.checkbox("Incluir vencidos", value=True)
        v = val[val["Status"].astype(str).isin(sel) & (val["Dias restantes"] <= janela)]
        if not incluir:
            v = v[v["Dias restantes"] >= 0]
        if v.empty:
            st.success("Nenhum tecido vencido ou próximo do vencimento.")
        else:
            v = v.assign(Situação=v["Dias restantes"].map(
                lambda d: "🔴 Vencido" if d < 0 else ("🟠 Vence hoje" if d == 0 else "🟡 A vencer")))
            st.dataframe(
                v[["Situação", "Tecido", "Código", "Registro", "Status", "Validade", "Dias restantes"]],
                hide_index=True,
                column_config={"Validade": st.column_config.DateColumn("Validade", format="DD/MM/YYYY")},
            )

with aba4:
    st.dataframe(df)
    st.download_button("⬇️ Baixar CSV", df.to_csv(index=False).encode("utf-8-sig"),
                       "banco_de_olhos.csv", "text/csv")
