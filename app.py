import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

st.set_page_config(page_title="Banco de Olhos – Hospital de Base", page_icon="", layout="wide")
TZ = ZoneInfo("America/Sao_Paulo")

CAMPO_CORNEA = "pc_codigo"
CAMPO_STATUS = "pc_status_cornea"
CAMPO_CLASSIF = "pc_classificacao"
CAMPOS_BOTAO = ["pc_preservado", "pc_priorizado", "pc_retorno_botao"]
DATA_ZERO_CORNEA = "pc_data_preservacao"
DATA_ZERO_ESCLERA = "ie_data_preservacao"

# Escleras: até 3 por lado. O campo de "Não preservada" só guarda o valor "0" (nome muda no slot 2).
# (lado, sufixo do slot, campo "Não preservada")
ESCLERA_SLOTS = [
    ("D", "", "ie_preservacao_d"),
    ("D", "1", "ie_preservacao_d1"),
    ("D", "2", "ie_nao_preservada_d2"),
    ("E", "", "ie_preservacao_e"),
    ("E", "1", "ie_preservacao_e1"),
    ("E", "2", "ie_nao_preservada_e2"),
]
# Campos que, se preenchidos, indicam que o slot existe (prefixo ie_ e sufixo do slot são adicionados).
ESCLERA_CAMPOS_SLOT = [
    "destino", "data_transplante", "ficha_utilizacao", "data_devolucao", "ficha_devolucao",
    "saiu_bo", "destino_pos_devolucao", "data_descarte", "motivo_descarte", "especifique_outros",
]
# Esclera com data de transplante ou de descarte já foi finalizada.
ESCLERA_CAMPOS_FINAL = ["data_transplante", "data_descarte"]
EXCLUIR_FINALIZADAS = True  # True = escleras transplantadas/descartadas saem da lista de validade

# Retirada / equipe de transplante por lado da córnea (D = direita, E = esquerda).
# A ordem importa: se houve regresso e nova retirada (receptor 2), vale o mais recente.
CAMPOS_RETIRADA = {
    "D": ["pc_data_retirada_receptor_cd", "pc_data_retirada_cd"],
    "E": ["pc_data_retirada_receptor_ce", "pc_data_retirada_ce"],
}
CAMPOS_EQUIPE_TX = {
    "D": ["pc_instituicao_equipe_tx_receptor_2_cd", "pc_instituicao_equipe_tx_cd"],
    "E": ["pc_instituicao_equipe_tx_receptor_2_ce", "pc_instituicao_equipe_tx_ce"],
}
DIAS_VERDE = 10
DIAS_AMARELO = 14
# Tecidos com este status (texto parcial, sem diferenciar maiúsculas) saem da lista de validade.
STATUS_OCULTAR = "Aguarda descrição"

AZUL_ESCURO, AZUL, TEAL, CINZA = "#0B3C5D", "#0B6E99", "#1FA39A", "#C9D6E2"
PALETA = [AZUL, TEAL, "#5FA8D3", "#1B4965", "#62B6CB", "#9AD1D4"]
px.defaults.template = "plotly_white"
px.defaults.color_discrete_sequence = PALETA

st.markdown(
    f"""
    <style>
    .block-container {{ padding-top: 6rem; padding-bottom: 1rem; max-width: 1500px; }}
    [data-testid="stSidebar"] {{ background: #fff; border-right: 1px solid #DCE6EE; }}
    .banner {{
        background: linear-gradient(100deg, {AZUL_ESCURO} 0%, {AZUL} 70%, {TEAL} 100%);
        color: #fff; padding: .9rem 1.5rem; border-radius: 14px; margin-bottom: .8rem;
        box-shadow: 0 4px 14px rgba(11,60,93,.18);
    }}
    .banner h1 {{ color: #fff; font-size: 1.7rem; margin-top: 5px; margin: 0; padding: 0; }}
    .banner p {{ color: #D6E8F2; margin: .25rem 0 0 0; font-size: .9rem; }}
    [data-testid="stMetric"] {{
        background: #fff; border: 1px solid #DCE6EE; border-left: 5px solid {TEAL};
        border-radius: 12px; padding: .7rem 1rem; box-shadow: 0 1px 4px rgba(11,60,93,.08);
        min-height: 105px;
    }}
    [data-testid="stMetricLabel"] {{ color: #5B7184; font-size: .85rem; }}
    [data-testid="stMetricValue"] {{ color: {AZUL_ESCURO}; font-weight: 700; font-size: 1.9rem; }}
    [data-testid="stVerticalBlockBorderWrapper"] {{
        background: #fff; border-radius: 12px; border-color: #DCE6EE;
    }}
    button[data-baseweb="tab"] {{ font-weight: 600; }}
    h3 {{ color: {AZUL_ESCURO}; }}
    .footer {{ width: 100%; margin-bottom: 0px; }}
    .author {{ color: #336699; text-align: center; }}
    </style>
    """,
    unsafe_allow_html=True,
)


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
    df = df.groupby("record_id", sort=False).first().reset_index()
    return df, labels, escolhas, datetime.now(TZ)


def assinatura():
    """Impressão digital dos dados no REDCap: muda se houver registro novo ou editado."""
    dados = api(content="record", type="flat", rawOrLabel="raw")
    return hashlib.md5(json.dumps(dados, sort_keys=True).encode()).hexdigest()


@st.fragment(run_every="60s")
def monitorar_redcap(slot):
    """Verifica o REDCap a cada 60s e escreve o horário no placeholder da sidebar."""
    agora = datetime.now(TZ)
    try:
        nova = assinatura()
    except Exception as e:
        slot.caption(f"⚠️ Falha na verificação ({agora:%H:%M:%S}): {e}")
        return
    slot.caption(f"Última verificação: {agora:%d/%m/%Y %H:%M:%S}")
    anterior = st.session_state.get("assinatura")
    st.session_state["assinatura"] = nova
    if anterior is not None and anterior != nova:
        st.cache_data.clear()
        st.rerun(scope="app")


df, labels, escolhas, atualizado = carregar()


def data_referencia(base):
    """Data que define o mês do registro: preservação da córnea; se vazia, a da esclera."""
    datas = [pd.to_datetime(base[c], errors="coerce")
             for c in (DATA_ZERO_CORNEA, DATA_ZERO_ESCLERA) if c in base]
    if not datas:
        return pd.Series(pd.NaT, index=base.index)
    ref = datas[0]
    for d in datas[1:]:
        ref = ref.fillna(d)
    return ref


TODOS = "Todos os registros"
ref_data = data_referencia(df)
meses = sorted(ref_data.dropna().dt.to_period("M").unique(), reverse=True)

with st.sidebar:
    st.markdown("### Período")
    periodo = st.selectbox("Exibir dados de", [TODOS] + [m.strftime("%m/%Y") for m in meses])

if periodo != TODOS:
    df = df[ref_data.dt.strftime("%m/%Y") == periodo].reset_index(drop=True)

with st.sidebar:
    st.caption(f"{len(df)} registro(s) exibido(s)")


def decodificar(campo):
    if campo not in df:
        return pd.Series(dtype=object)
    return df[campo].map(escolhas.get(campo, {})).fillna(df[campo]).dropna()


def contagem(campo):
    return decodificar(campo).value_counts().rename_axis("Categoria").reset_index(name="Quantidade")


def n_resp(campo, valor):
    return int((df[campo] == valor).sum()) if campo in df else 0


def estilo(fig, titulo, altura=290):
    fig.update_layout(
        title=dict(text=titulo, font=dict(size=16, color=AZUL_ESCURO)),
        height=altura, margin=dict(t=50, b=10, l=10, r=10),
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


def primeiro_valor(campos):
    """Primeiro campo preenchido da lista, linha a linha."""
    serie = pd.Series(pd.NA, index=df.index, dtype=object)
    for c in campos:
        if c in df:
            serie = serie.fillna(df[c])
    return serie


def juntar_lados(direita, esquerda):
    """Une direito/esquerdo numa célula: valor único se iguais, senão 'D: … · E: …'."""
    textos = []
    for d, e in zip(direita, esquerda):
        d_ok, e_ok = pd.notna(d), pd.notna(e)
        if d_ok and e_ok:
            textos.append(str(d) if d == e else f"D: {d} · E: {e}")
        elif d_ok:
            textos.append(f"D: {d}")
        elif e_ok:
            textos.append(f"E: {e}")
        else:
            textos.append("—")
    return pd.Series(textos, index=df.index)


def retirada_e_equipe_cornea():
    """Data da retirada e Instituição / Equipe Tx das córneas (lados D e E combinados)."""
    datas = {l: pd.to_datetime(primeiro_valor(CAMPOS_RETIRADA[l]), errors="coerce")
                .dt.strftime("%d/%m/%Y") for l in "DE"}
    equipes = {l: primeiro_valor(CAMPOS_EQUIPE_TX[l]).map(
                   lambda x: x.strip() if isinstance(x, str) and x.strip() else pd.NA)
               for l in "DE"}
    return juntar_lados(datas["D"], datas["E"]), juntar_lados(equipes["D"], equipes["E"])


def escleras():
    """Uma linha por esclera existente (registro x slot).

    Regras:
    - O campo 'Não preservada' só guarda "0": quando marcado, a esclera NÃO foi preservada.
    - Slots principais (D e E): existem quando há data de preservação, salvo se marcados 'Não preservada'.
    - Slots extras (1 e 2): só existem se algum campo do slot estiver preenchido.
    """
    vazio = pd.Series(False, index=df.index)
    tem_data = (pd.to_datetime(df[DATA_ZERO_ESCLERA], errors="coerce").notna()
                if DATA_ZERO_ESCLERA in df else vazio)
    partes = []
    for lado, n, flag in ESCLERA_SLOTS:
        suf = f"{lado.lower()}{n}"
        campos = [f"ie_{c}_{suf}" for c in ESCLERA_CAMPOS_SLOT if f"ie_{c}_{suf}" in df]
        finais = [f"ie_{c}_{suf}" for c in ESCLERA_CAMPOS_FINAL if f"ie_{c}_{suf}" in df]
        tem_dado = df[campos].notna().any(axis=1) if campos else vazio
        finalizada = df[finais].notna().any(axis=1) if finais else vazio
        nao_pres = (df[flag] == "0") if flag in df else vazio
        existe = tem_data if n == "" else vazio
        partes.append(pd.DataFrame({
            "Registro": df["record_id"],
            "Lado": lado,
            "Slot": f"{lado}{n}",
            "Preservada": (~nao_pres) & (tem_dado | existe),
            "Não preservada": nao_pres,
            "Finalizada": finalizada,
        }))
    return pd.concat(partes, ignore_index=True)


def tabela_validade(esc):
    hoje = pd.Timestamp(datetime.now(TZ).date())
    partes = []
    if DATA_ZERO_CORNEA in df:
        status, classif = "—", "—"
        if CAMPO_STATUS in df:
            status = df[CAMPO_STATUS].map(escolhas.get(CAMPO_STATUS, {})).fillna(df[CAMPO_STATUS]).fillna("—")
        if CAMPO_CLASSIF in df:
            classif = df[CAMPO_CLASSIF].map(escolhas.get(CAMPO_CLASSIF, {})).fillna(df[CAMPO_CLASSIF]).fillna("—")
        partes.append(pd.DataFrame({
            "Registro": df["record_id"],
            "Código": df[CAMPO_CORNEA] if CAMPO_CORNEA in df else "—",
            "Tecido": "Córnea",
            "Status": status,
            "Classificação": classif,
            "Data da preservação": pd.to_datetime(df[DATA_ZERO_CORNEA], errors="coerce"),
        }).dropna(subset=["Data da preservação"]))

    if DATA_ZERO_ESCLERA in df:
        info = df[["record_id"]].assign(
            Código=df[CAMPO_CORNEA] if CAMPO_CORNEA in df else "—",
            Data=pd.to_datetime(df[DATA_ZERO_ESCLERA], errors="coerce"),
        )
        e = esc[esc["Preservada"]]
        if EXCLUIR_FINALIZADAS:
            e = e[~e["Finalizada"]]
        e = e.merge(info, left_on="Registro", right_on="record_id", how="left")
        if not e.empty:
            partes.append(pd.DataFrame({
                "Registro": e["Registro"],
                "Código": e["Código"].fillna("—"),
                "Tecido": "Esclera " + e["Slot"],
                "Status": "—",
                "Classificação": "—",
                "Data da preservação": e["Data"],
            }).dropna(subset=["Data da preservação"]))

    if not partes:
        return pd.DataFrame()
    t = pd.concat(partes, ignore_index=True)
    # Tecidos aguardando prescrição saem da lista (e dos contadores de atenção/vencidos)
    aguardando = t["Status"].astype(str).str.contains(STATUS_OCULTAR, case=False, na=False)
    t = t[~aguardando]
    if t.empty:
        return pd.DataFrame()
    t["Dias"] = (hoje - t["Data da preservação"]).dt.days.clip(lower=0)
    t["Data de vencimento"] = t["Data da preservação"] + pd.Timedelta(days=DIAS_AMARELO)
    return t.sort_values("Dias", ascending=False)


total_corneas = int(df[CAMPO_CORNEA].notna().sum()) if CAMPO_CORNEA in df else 0
esc = escleras()
esc_ok = esc[esc["Preservada"]]
esc_d = int((esc_ok["Lado"] == "D").sum())
esc_e = int((esc_ok["Lado"] == "E").sum())
total_escleras = esc_d + esc_e

with st.sidebar:
    st.markdown("### Configurações")
    if st.button("Atualizar agora"):
        st.cache_data.clear()
        st.rerun()
    st.caption(f"Última atualização dos dados: {atualizado:%d/%m/%Y %H:%M:%S}")
    slot_verificacao = st.empty()
    st.caption("O painel verifica o REDCap a cada 60 segundos.")
    with st.expander("Diagnóstico da esclera"):
        st.write("Por slot: preservadas / não preservadas / finalizadas")
        resumo = esc.groupby("Slot")[["Preservada", "Não preservada", "Finalizada"]].sum().astype(int)
        st.dataframe(resumo)
        faltando = [c for _, _, c in ESCLERA_SLOTS if c not in df.columns]
        if faltando or DATA_ZERO_ESCLERA not in df:
            st.warning(f"Campos ausentes na API: {faltando + ([DATA_ZERO_ESCLERA] if DATA_ZERO_ESCLERA not in df else [])}")
monitorar_redcap(slot_verificacao)

val = tabela_validade(esc)
vencidos = int((val["Dias"] > DIAS_AMARELO).sum()) if not val.empty else 0
em_atencao = int(val["Dias"].between(DIAS_VERDE + 1, DIAS_AMARELO).sum()) if not val.empty else 0

subtitulo_periodo = "todos os registros" if periodo == TODOS else f"período: {periodo}"
st.markdown(
    '<div class="banner"><h1> Banco de Olhos – Hospital de Base</h1>'
    f"<p>Painel de gestão de tecidos oculares · dados em tempo real via REDCap · {subtitulo_periodo}",
    unsafe_allow_html=True,
)

k = st.columns(6)
k[0].metric("Córneas", total_corneas)
k[1].metric("Escleras", total_escleras)
k[2].metric("Botões preservados", n_resp("pc_preservado", "1"))
k[3].metric("Botões priorizados", n_resp("pc_priorizado", "1"))
k[4].metric(f"Em atenção (dia {DIAS_VERDE + 1} a {DIAS_AMARELO})", em_atencao)
k[5].metric(f"Vencidos (acima de {DIAS_AMARELO} dias)", vencidos)


def situacao(d):
    if d > DIAS_AMARELO:
        return "🔴 Vencido"
    return "🟡 Atenção" if d > DIAS_VERDE else "🟢 No prazo"


def cor_linha(row):
    d = row["Dias"]
    if d > DIAS_AMARELO:
        c = "background-color:#FFF;color:#842029"
    elif d > DIAS_VERDE:
        c = "background-color:#FFF;color:#664D03"
    else:
        c = "background-color: #FFF; color: #0F5132"
    return [c] * len(row)


with st.container(border=True):
    st.markdown("##### Tecidos por dias desde a preservação")
    st.caption(f"🟢 dia 0 ao {DIAS_VERDE} · 🟡 dia {DIAS_VERDE + 1} ao {DIAS_AMARELO} · "
               f"🔴 acima de {DIAS_AMARELO} dias (vencido)")
    if val.empty:
        st.info("Nenhum tecido com data de preservação preenchida.")
    else:
        v = val.assign(Situação=val["Dias"].map(situacao))
        v = v[["Situação", "Tecido", "Código", "Registro", "Status", "Classificação", "Data da preservação", "Dias", "Data de vencimento"]]
        st.dataframe(
            v.style.apply(cor_linha, axis=1),
            hide_index=True, height=200,
            column_config={
                "Data da preservação": st.column_config.DateColumn("Data da preservação", format="DD/MM/YYYY"),
                "Data de vencimento": st.column_config.DateColumn("Data de vencimento", format="DD/MM/YYYY"),
            },
        )

with st.container(border=True):
    st.markdown("##### Retirada e equipe de transplante (córneas)")
    st.caption("D = córnea direita · E = córnea esquerda. Em caso de regresso, vale a retirada mais recente.")
    retirada, equipe = retirada_e_equipe_cornea()
    ret = pd.DataFrame({
        "Código": df[CAMPO_CORNEA] if CAMPO_CORNEA in df else "—",
        "Registro": df["record_id"],
        "Data da retirada": retirada,
        "Instituição / Equipe Tx": equipe,
    })
    ret = ret[(ret["Data da retirada"] != "—") | (ret["Instituição / Equipe Tx"] != "—")]
    if ret.empty:
        st.info("Nenhuma córnea com data de retirada ou equipe de transplante preenchida.")
    else:
        st.dataframe(ret.sort_values("Código"), hide_index=True, height=200)

g1, g2, g3, g4 = st.columns(4)
with g1:
    donut(CAMPO_STATUS, "Córneas por status")
with g2:
    donut(CAMPO_CLASSIF, "Classificação")
with g3:
    with st.container(border=True):
        linhas = []
        for c in CAMPOS_BOTAO:
            nome = labels.get(c, c)
            linhas += [{"Campo": nome, "Resposta": "Sim", "Qtd": n_resp(c, "1")},
                       {"Campo": nome, "Resposta": "Não", "Qtd": n_resp(c, "0")}]
        fig = px.bar(pd.DataFrame(linhas), y="Campo", x="Qtd", color="Resposta", orientation="h",
                     barmode="group", text="Qtd", color_discrete_map={"Sim": AZUL, "Não": CINZA})
        estilo(fig, "Botão corneano")
with g4:
    with st.container(border=True):
        fig = px.bar(pd.DataFrame({"Tipo": ["Direita", "Esquerda"], "Qtd": [esc_d, esc_e]}),
                     x="Tipo", y="Qtd", text="Qtd")
        fig.update_traces(marker_color=[AZUL, "#5FA8D3"], textposition="outside")
        estilo(fig, "Escleras")

st.markdown(
    '<div class="footer"><p class="author">Desenvolvido por: Tiago Henrique - versão: 1.02</p></div>',
    unsafe_allow_html=True,
)
