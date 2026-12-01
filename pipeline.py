import os
import time
import requests
import pymysql
import pandas as pd
from datetime import datetime

# --- CONFIGURACIÓN (Lee desde Variables de Entorno de GitHub) ---
APIFY_TOKEN = os.getenv("APIFY_TOKEN")
DB_HOST = os.getenv("DB_HOST")
DB_PORT = int(os.getenv("DB_PORT", 4000))
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_NAME = os.getenv("DB_NAME")

# Lista de perfiles reales (Asegúrate que los handles coincidan con los de tu tabla 'politicians')
TARGET_HANDLES = [
    "concejal1_lg", "concejal2_lg", "concejal3_lg", "concejal4_lg",
    "concejal5_lg", "concejal6_lg", "concejal7_lg", "concejal8_lg",
    "prospecto1_lg", "prospecto2_lg",
    "alcalde_nunoa", "alcalde_providencia", "alcalde_santiago", "alcalde_maipu"
]

def run_apify_scraper():
    """Llama a la API de Apify para extraer datos de Instagram."""
    print("🚀 Iniciando extracción con Apify...")
    
    payload = {
        "startUrls": [{"url": f"https://www.instagram.com/{handle}/"} for handle in TARGET_HANDLES],
        "resultsType": "posts",
        "resultsLimit": 12,
        "searchType": "hashtag",
        "expandImgUrls": False
    }

    headers = {"Authorization": f"Bearer {APIFY_TOKEN}"}
    
    # 1. Iniciar el Run
    res = requests.post("https://api.apify.com/v2/acts/apify~instagram-scraper/runs", json=payload, headers=headers)
    if res.status_code != 201:
        raise Exception(f"Error al iniciar Apify: {res.text}")
    
    run_id = res.json()["data"]["id"]
    dataset_id = res.json()["data"]["defaultDatasetId"]
    
    # 2. Esperar a que termine (Polling)
    while True:
        status = requests.get(f"https://api.apify.com/v2/actor-runs/{run_id}", headers=headers).json()["data"]["status"]
        if status in ["SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"]:
            break
        print(f"⏳ Esperando... Estado: {status}")
        time.sleep(10)
        
    if status != "SUCCEEDED":
        raise Exception(f"El scraper falló: {status}")

    # 3. Obtener resultados
    items = requests.get(f"https://api.apify.com/v2/datasets/{dataset_id}/items", headers=headers).json()
    print(f"✅ Extracción completa. {len(items)} registros obtenidos.")
    return items

def process_and_calculate(raw_data):
    """Calcula Engagement Rate y detecta picos."""
    df = pd.DataFrame(raw_data)
    analytics = []
    
    for handle in TARGET_HANDLES:
        handle_posts = df[df['ownerUsername'] == handle]
        
        if handle_posts.empty:
            print(f"⚠️ No se encontraron datos para {handle}")
            continue
            
        profile_info = handle_posts.iloc[0]
        followers = profile_info.get('ownerFollowers', 0)
        
        if followers > 0:
            avg_likes = handle_posts['likes'].mean() if 'likes' in handle_posts.columns else 0
            avg_comments = handle_posts['comments'].mean() if 'comments' in handle_posts.columns else 0
            engagement_rate = ((avg_likes + avg_comments) / followers) * 100
        else:
            engagement_rate = 0.0
            
        is_spike = 1 if engagement_rate > 5.0 else 0
        
        analytics.append({
            "handle": handle,
            "followers": followers,
            "engagement_rate": round(engagement_rate, 4),
            "is_spike": is_spike,
            "posts": handle_posts.to_dict('records')
        })
        
    return analytics

def upsert_to_mysql(analytics_data):
    """Guarda los datos en TiDB Cloud."""
    conn = pymysql.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD, database=DB_NAME)
    cur = conn.cursor()
    today = datetime.now().date()
    
    for data in analytics_data:
        cur.execute("SELECT id FROM politicians WHERE instagram_handle = %s", (data['handle'],))
        result = cur.fetchone()
        if not result:
            print(f"⚠️ Político no encontrado en BD: {data['handle']}")
            continue
        politician_id = result[0]
        
        sql_metrics = """
        INSERT INTO social_metrics (politician_id, platform, metric_date, followers_count, engagement_rate, is_activity_spike)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE 
            followers_count = VALUES(followers_count),
            engagement_rate = VALUES(engagement_rate),
            is_activity_spike = VALUES(is_activity_spike);
        """
        cur.execute(sql_metrics, (politician_id, 'Instagram', today, data['followers'], data['engagement_rate'], data['is_spike']))
        
        for p in data['posts']:
            if p.get('url'):
                sql_post = """
                INSERT IGNORE INTO politician_posts (politician_id, platform, post_url, post_date, likes_count, comments_count)
                VALUES (%s, %s, %s, %s, %s, %s);
                """
                cur.execute(sql_post, (
                    politician_id, 'Instagram', p.get('url'), p.get('timestamp'), 
                    p.get('likes', 0), p.get('comments', 0)
                ))

    conn.commit()
    cur.close()
    conn.close()
    print("💾 Base de datos actualizada con datos REALES.")

if __name__ == "__main__":
    raw_data = run_apify_scraper()
    analytics = process_and_calculate(raw_data)
    upsert_to_mysql(analytics)