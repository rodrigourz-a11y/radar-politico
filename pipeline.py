import os
import time
import requests
import pymysql
import pandas as pd
from datetime import datetime

APIFY_TOKEN = os.getenv("APIFY_TOKEN")
DB_HOST = os.getenv("DB_HOST")
DB_PORT = int(os.getenv("DB_PORT") or 4000)
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_NAME = os.getenv("DB_NAME")

TARGET_HANDLES = [
    "concejal1_lg", "concejal2_lg", "concejal3_lg", "concejal4_lg",
    "concejal5_lg", "concejal6_lg", "concejal7_lg", "concejal8_lg",
    "prospecto1_lg", "prospecto2_lg",
    "alcalde_nunoa", "alcalde_providencia", "alcalde_santiago", "alcalde_maipu"
]

def run_apify_scraper():
    print("🚀 Iniciando extracción con Apify...")
    payload = {
        "startUrls": [{"url": f"https://www.instagram.com/{handle}/"} for handle in TARGET_HANDLES],
        "resultsType": "posts",
        "resultsLimit": 12,
        "searchType": "hashtag",
        "expandImgUrls": False
    }
    headers = {"Authorization": f"Bearer {APIFY_TOKEN}"}
    
    res = requests.post("https://api.apify.com/v2/acts/apify~instagram-scraper/runs", json=payload, headers=headers)
    if res.status_code != 201:
        raise Exception(f"Error al iniciar Apify: {res.text}")
    
    run_id = res.json()["data"]["id"]
    dataset_id = res.json()["data"]["defaultDatasetId"]
    
    while True:
        status = requests.get(f"https://api.apify.com/v2/actor-runs/{run_id}", headers=headers).json()["data"]["status"]
        if status in ["SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"]:
            break
        print(f"⏳ Esperando... Estado: {status}")
        time.sleep(10)
        
    if status != "SUCCEEDED":
        raise Exception(f"El scraper falló: {status}")

    items = requests.get(f"https://api.apify.com/v2/datasets/{dataset_id}/items", headers=headers).json()
    print(f"✅ Extracción completa. {len(items)} registros obtenidos.")
    return items

def process_and_calculate(raw_data):
    df = pd.DataFrame(raw_data)
    if df.empty:
        print("⚠️ No se obtuvieron datos de Apify.")
        return []

    # 🔍 DEBUG: Imprimir estructura real de los datos
    print(f"🔍 Columnas reales de Apify: {list(df.columns)}")
    print(f"🔍 Primer registro: {df.iloc[0].to_dict()}")

    analytics = []
    for handle in TARGET_HANDLES:
        # Buscar columna de usuario dinámicamente
        user_col = next((c for c in df.columns if 'username' in c.lower() or 'owner' in c.lower()), None)
        if not user_col:
            print(f"⚠️ No se encontró columna de usuario para {handle}")
            continue
            
        handle_posts = df[df[user_col] == handle]
        if handle_posts.empty:
            print(f"⚠️ No hay datos para {handle}")
            continue
            
        profile_info = handle_posts.iloc[0]
        
        # Buscar seguidores dinámicamente
        followers = 0
        for col in ['ownerFollowers', 'followers', 'followersCount']:
            if col in profile_info:
                val = profile_info[col]
                followers = val.get('count', 0) if isinstance(val, dict) else val
                break
        
        # Calcular engagement
        if followers > 0:
            likes_col = next((c for c in ['likes', 'likesCount', 'likeCount'] if c in df.columns), None)
            comments_col = next((c for c in ['comments', 'commentsCount', 'commentCount'] if c in df.columns), None)
            
            avg_likes = handle_posts[likes_col].mean() if likes_col else 0
            avg_comments = handle_posts[comments_col].mean() if comments_col else 0
            engagement_rate = ((avg_likes + avg_comments) / followers) * 100
        else:
            engagement_rate = 0.0
            
        is_spike = 1 if engagement_rate > 5.0 else 0
        
        # Buscar URL del post
        url_col = next((c for c in ['url', 'postUrl', 'shortcodeUrl'] if c in df.columns), None)
        likes_col = next((c for c in ['likes', 'likesCount'] if c in df.columns), None)
        comments_col = next((c for c in ['comments', 'commentsCount'] if c in df.columns), None)
        time_col = next((c for c in ['timestamp', 'datetime', 'date'] if c in df.columns), None)
        
        posts_list = []
        for _, p in handle_posts.iterrows():
            posts_list.append({
                'url': p.get(url_col, '') if url_col else '',
                'likes': p.get(likes_col, 0) if likes_col else 0,
                'comments': p.get(comments_col, 0) if comments_col else 0,
                'timestamp': p.get(time_col, None) if time_col else None
            })

        analytics.append({
            "handle": handle,
            "followers": followers,
            "engagement_rate": round(engagement_rate, 4),
            "is_spike": is_spike,
            "posts": posts_list
        })
    return analytics

def upsert_to_mysql(analytics_data):
    conn = pymysql.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD, database=DB_NAME)
    cur = conn.cursor()
    today = datetime.now().date()
    
    for data in analytics_data:
        cur.execute("SELECT id FROM politicians WHERE instagram_handle = %s", (data['handle'],))
        result = cur.fetchone()
        if not result:
            continue
        politician_id = result[0]
        
        cur.execute("""
        INSERT INTO social_metrics (politician_id, platform, metric_date, followers_count, engagement_rate, is_activity_spike)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE followers_count=VALUES(followers_count), engagement_rate=VALUES(engagement_rate), is_activity_spike=VALUES(is_activity_spike);
        """, (politician_id, 'Instagram', today, data['followers'], data['engagement_rate'], data['is_spike']))
        
        for p in data['posts']:
            if p.get('url'):
                cur.execute("""
                INSERT IGNORE INTO politician_posts (politician_id, platform, post_url, post_date, likes_count, comments_count)
                VALUES (%s, %s, %s, %s, %s, %s);
                """, (politician_id, 'Instagram', p['url'], p['timestamp'], p['likes'], p['comments']))

    conn.commit()
    cur.close()
    conn.close()
    print("💾 Base de datos actualizada con datos REALES.")

if __name__ == "__main__":
    raw_data = run_apify_scraper()
    analytics = process_and_calculate(raw_data)
    upsert_to_mysql(analytics)