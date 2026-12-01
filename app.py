import os

import pandas as pd
import plotly.express as px
import pymysql
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

st.set_page_config(
    page_title="Radar Político",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
        .block-container { padding-top: 2rem; padding-bottom: 3rem; }
        [data-testid="stMetric"] {
            background: linear-gradient(135deg, #ffffff 0%, #f4f7fb 100%);
            border: 1px solid #e5eaf2; border-radius: 14px;
            padding: 1rem 1.1rem; box-shadow: 0 4px 14px rgba(15, 23, 42, 0.06);
        }
        [data-testid="stMetricLabel"] { color: #64748b; }
        [data-testid="stMetricValue"] { color: #0f172a; }
        h1 { letter-spacing: -0.03em; }
        .section-caption { color: #64748b; margin-top: -0.5rem; }
    </style>
    """, unsafe_allow_html=True
)


@st.cache_resource
def connect_db():
    return pymysql.connect(
        host=os.getenv("DB_HOST"), port=int(os.getenv("DB_PORT", 4000)),
        user=os.getenv("DB_USER"), password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"), cursorclass=pymysql.cursors.DictCursor,
    )


def load_data():
    conn = connect_db()
    try:
        query = """
            SELECT sm.*, p.name, p.role, p.commune, p.political_leaning, p.instagram_handle
            FROM social_metrics sm
            JOIN politicians p ON sm.politician_id = p.id
            WHERE sm.platform = 'Instagram'
            ORDER BY sm.metric_date ASC
        """
        df = pd.read_sql(query, conn)
        return df
    except Exception as e:
        st.error(f"Error al cargar datos: {e}")
        return pd.DataFrame()
    finally:
        try:
            conn.close()
        except:
            pass  # Ignorar si ya estaba cerrada


df = load_data()
st.title("📊 Radar Político")
st.markdown("Monitoreo automatizado de redes sociales para gestión estratégica.")

if df.empty:
    st.info("No hay métricas disponibles para mostrar.")
    st.stop()

st.sidebar.header("🔎 Filtros de búsqueda")
st.sidebar.caption("Refina la vista usando los atributos de cada perfil.")
roles = ["Todos"] + sorted(df["role"].dropna().unique().tolist())
communes = ["Todas"] + sorted(df["commune"].dropna().unique().tolist())
leanings = ["Todas"] + sorted(df["political_leaning"].dropna().unique().tolist())
selected_role = st.sidebar.selectbox("Rol", roles)
selected_commune = st.sidebar.selectbox("Comuna", communes)
selected_leaning = st.sidebar.selectbox("Tendencia", leanings)

filtered_df = df.copy()
if selected_role != "Todos":
    filtered_df = filtered_df[filtered_df["role"] == selected_role]
if selected_commune != "Todas":
    filtered_df = filtered_df[filtered_df["commune"] == selected_commune]
if selected_leaning != "Todas":
    filtered_df = filtered_df[filtered_df["political_leaning"] == selected_leaning]

if filtered_df.empty:
    st.warning("No hay resultados para los filtros seleccionados.")
    st.stop()

col1, col2, col3 = st.columns(3)
with col1:
    latest_followers = filtered_df.sort_values("metric_date").groupby("name")["followers_count"].last().sum()
    st.metric("Seguidores totales", f"{latest_followers:,.0f}")
with col2:
    st.metric("Engagement promedio", f"{filtered_df['engagement_rate'].mean():.2f}%")
with col3:
    st.metric("Picos de actividad", f"{int(filtered_df['is_activity_spike'].sum())} 🚨")

st.markdown("---")
st.subheader("📈 Crecimiento de seguidores")
st.markdown('<p class="section-caption">Evolución histórica por perfil seleccionado</p>', unsafe_allow_html=True)
fig_followers = px.line(filtered_df, x="metric_date", y="followers_count", color="name", markers=True, title="Evolución semanal de seguidores")
fig_followers.update_layout(xaxis_title="Fecha", yaxis_title="Seguidores", height=400, legend_title="Perfil")
st.plotly_chart(fig_followers, use_container_width=True)

st.subheader("💡 Comparativa de engagement")
st.markdown('<p class="section-caption">Las barras rojas indican picos de actividad</p>', unsafe_allow_html=True)
fig_engagement = px.bar(filtered_df, x="name", y="engagement_rate", color="is_activity_spike", color_discrete_map={0: "#1f77b4", 1: "#d62728"}, title="Engagement por político", barmode="group")
fig_engagement.update_layout(xaxis_title="Político", yaxis_title="Engagement (%)", height=350)
st.plotly_chart(fig_engagement, use_container_width=True)

st.subheader("🔍 Detalle de métricas semanales")
display_cols = ["metric_date", "name", "role", "commune", "followers_count", "engagement_rate", "is_activity_spike"]
st.dataframe(filtered_df[display_cols].sort_values(by=["metric_date", "followers_count"], ascending=[False, False]), use_container_width=True, hide_index=True)
