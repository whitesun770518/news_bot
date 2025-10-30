import logging
import requests
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime, timedelta
import pytz

# --- 1. [필수] 여기에 본인 정보를 입력하세요 ---
TELEGRAM_BOT_TOKEN = '8375570450:AAGvoTqlmd4RqsjLnF6XEoi3gFpm5q36Dew'
NAVER_CLIENT_ID = 'WNF9CqP_AB7zETFWAGTg'
NAVER_CLIENT_SECRET = '9YiB4k6LPr'
NEWS_CHANNEL_ID = -1003141842829
# ----------------------------------------------

# 봇 설정 정보
user_data = {
    'keyword': '이연희 의원'
}

# 로그 설정
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# 한국 시간대
KST = pytz.timezone('Asia/Seoul')


# [새 기능] 도메인에서 언론사명 추정
def guess_media_name(url):
    """URL 도메인에서 언론사명을 추정"""
    domain_map = {
        'chosun.com': '조선일보',
        'donga.com': '동아일보',
        'joongang.co.kr': '중앙일보',
        'hani.co.kr': '한겨레',
        'khan.co.kr': '경향신문',
        'segye.com': '세계일보',
        'seoul.co.kr': '서울신문',
        'hankyung.com': '한국경제',
        'mk.co.kr': '매일경제',
        'mt.co.kr': '머니투데이',
        'ytn.co.kr': 'YTN',
        'jtbc.co.kr': 'JTBC',
        'sbs.co.kr': 'SBS',
        'kbs.co.kr': 'KBS',
        'mbc.co.kr': 'MBC',
        'yonhapnews.co.kr': '연합뉴스',
        'newsis.com': '뉴시스',
        'news1.kr': '뉴스1',
        'nocutnews.co.kr': '노컷뉴스',
        'ohmynews.com': '오마이뉴스',
        'pressian.com': '프레시안',
        'edaily.co.kr': '이데일리',
        'herald.co.kr': '헤럴드경제',
        'fnnews.com': '파이낸셜뉴스',
        'sedaily.com': '서울경제',
        'asiae.co.kr': '아시아경제',
        'newspim.com': '뉴스핌',
        'etnews.com': '전자신문',
        'dt.co.kr': '디지털타임스'
    }
    
    try:
        for domain, name in domain_map.items():
            if domain in url:
                return name
    except:
        pass
    return None


# [새 기능] 네이버 API pubDate 파싱
def parse_pub_date(pub_date_str):
    """네이버 API의 pubDate를 datetime 객체로 변환
    예: 'Tue, 30 Oct 2025 14:23:00 +0900'
    """
    try:
        # RFC 2822 형식 파싱
        dt = datetime.strptime(pub_date_str, '%a, %d %b %Y %H:%M:%S %z')
        return dt.astimezone(KST)
    except Exception as e:
        logger.error(f"날짜 파싱 오류: {pub_date_str}, {e}")
        return None


# [수정됨] 네이버 뉴스 검색 함수 - 시간 필터링 기능 추가
def search_naver_news(keyword, max_count=5, time_filter_minutes=None, start_time=None, end_time=None):
    """
    네이버 API로 뉴스 검색
    
    Args:
        keyword: 검색어
        max_count: 최대 출력 개수
        time_filter_minutes: N분 이내 뉴스만 (None이면 필터 안 함)
        start_time: 시작 시간 (야간 검색용)
        end_time: 종료 시간 (야간 검색용)
    """
    logger.info(f"뉴스 검색 시작: {keyword}, 최대={max_count}, 필터={time_filter_minutes}분")
    
    url = "https://openapi.naver.com/v1/search/news.json"
    headers = {
        "X-Naver-Client-Id": NAVER_CLIENT_ID,
        "X-Naver-Client-Secret": NAVER_CLIENT_SECRET,
    }
    
    # 충분한 개수를 가져와서 필터링
    fetch_count = 100 if (time_filter_minutes or start_time) else max_count
    
    params = {
        "query": keyword,
        "display": fetch_count,
        "sort": "date",
    }
    
    try:
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        news_data = response.json()
        
        if not news_data['items']:
            logger.info(f"검색 결과 없음: {keyword}")
            return None
        
        now = datetime.now(KST)
        filtered_items = []
        
        for item in news_data['items']:
            pub_date = parse_pub_date(item['pubDate'])
            if not pub_date:
                continue
            
            # 시간 필터링
            if time_filter_minutes:
                # 30분 이내 뉴스만
                time_diff = (now - pub_date).total_seconds() / 60
                if time_diff > time_filter_minutes:
                    continue
            elif start_time and end_time:
                # 야간 검색: 특정 시간 범위
                if not (start_time <= pub_date <= end_time):
                    continue
            
            filtered_items.append({
                'title': item['title'].replace('<b>', '').replace('</b>', '').replace('&quot;', '"').replace('&apos;', "'"),
                'link': item.get('link', ''),
                'originallink': item.get('originallink', ''),
                'description': item.get('description', '').replace('<b>', '').replace('</b>', '').replace('&quot;', '"').replace('&apos;', "'"),
                'pubDate': pub_date
            })
            
            if len(filtered_items) >= max_count:
                break
        
        if not filtered_items:
            logger.info(f"필터링 후 결과 없음: {keyword}")
            return None
        
        # 메시지 생성
        message_lines = []
        
        for item in filtered_items:
            pub_time = item['pubDate'].strftime('%H:%M')
            
            # 언론사명 추정
            media_name = guess_media_name(item['originallink'] or item['link'])
            media_text = f" {media_name}" if media_name else ""
            
            # URL 우선순위: 네이버 뉴스 → 원문
            news_url = item['link'] if item['link'] else item['originallink']
            
            # 요약 50자 제한
            summary = item['description'][:50] + ('...' if len(item['description']) > 50 else '')
            
            message_lines.append(
                f"✅({pub_time}){media_text}\n"
                f"😒 {item['title']}\n"
                f"{news_url}\n"
                f"🙇 {summary}\n"
            )
        
        return "\n".join(message_lines)
        
    except requests.RequestException as e:
        logger.error(f"네이버 API 요청 오류: {e}")
        send_admin_notification(f"❌ 네이버 API 요청 오류!\n- 에러: {e}")
        return "API_ERROR"
    except Exception as e:
        logger.error(f"뉴스 검색 중 오류: {e}")
        send_admin_notification(f"❌ 뉴스 검색 오류!\n- 에러: {e}")
        return "API_ERROR"


# [기존] 관리자 알림 함수
def send_admin_notification(message_text):
    """관리자에게 알림 메시지 전송"""
    chat_id = NEWS_CHANNEL_ID
    if not chat_id:
        logger.warning(f"알림 실패: NEWS_CHANNEL_ID 미설정. (메시지: {message_text})")
        return
    
    logger.info(f"[관리자 알림] {message_text}")
    
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            'chat_id': chat_id,
            'text': f"🔔 [봇 상태 알림]\n{message_text}",
            'disable_notification': True
        }
        requests.post(url, data=payload, timeout=5)
    except Exception as e:
        logger.error(f"관리자 알림 발송 실패: {e}")


# [기존] 텔레그램 메시지 발송 함수
def send_telegram_message(text):
    """텔레그램 채널에 메시지 전송"""
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            'chat_id': NEWS_CHANNEL_ID,
            'text': text,
            'disable_web_page_preview': True
        }
        requests.post(url, data=payload)
        logger.info("메시지 발송 성공")
    except Exception as e:
        logger.error(f"메시지 발송 실패: {e}")


# [새 기능] 현재 시간이 야간 시간대인지 확인
def is_night_time():
    """22시~06시 사이인지 확인"""
    now = datetime.now(KST)
    hour = now.hour
    return hour >= 22 or hour < 6


# [수정됨] 30분마다 실행되는 스케줄 작업
def send_scheduled_news_job():
    """30분마다 실행: 야간 시간이면 건너뛰고, 아니면 최신 뉴스 검색"""
    
    keyword = user_data.get('keyword')
    
    # 야간 시간대 체크
    if is_night_time():
        logger.info("🌙 야간 시간대로 검색 건너뜀")
        return
    
    logger.info(f"⏰ 스케줄 작업 실행: {keyword}")
    
    # 30분 이내 뉴스만 검색 (최대 5개)
    message = search_naver_news(keyword, max_count=5, time_filter_minutes=30)
    
    if message is None:
        logger.info("검색 결과 없음 - 메시지 발송 안 함")
        return
    
    if message == "API_ERROR":
        return
    
    # 헤더 추가
    full_message = f"🔍 [{keyword}] 30분 주기 최신 뉴스\n\n{message}"
    send_telegram_message(full_message)


# [새 기능] 야간 뉴스 검색 (06시 첫 실행용)
def search_night_news():
    """전날 22시 ~ 오늘 06시 사이 뉴스 검색"""
    
    keyword = user_data.get('keyword')
    now = datetime.now(KST)
    
    # 전날 22시
    if now.hour >= 6:
        start_time = now.replace(hour=22, minute=0, second=0, microsecond=0) - timedelta(days=1)
    else:
        start_time = now.replace(hour=22, minute=0, second=0, microsecond=0) - timedelta(days=2)
    
    # 오늘 06시
    end_time = now.replace(hour=6, minute=0, second=0, microsecond=0)
    if now.hour < 6:
        end_time = end_time
    else:
        end_time = end_time + timedelta(days=1)
    
    logger.info(f"🌙 야간 뉴스 검색: {start_time} ~ {end_time}")
    
    message = search_naver_news(
        keyword,
        max_count=10,
        start_time=start_time,
        end_time=end_time
    )
    
    if message is None:
        logger.info("야간 뉴스 없음")
        return
    
    if message == "API_ERROR":
        return
    
    # 야간 뉴스 헤더
    full_message = f"🌙 주무시는 동안 보도된 기사가 있습니다\n🔍 [{keyword}]\n\n{message}"
    send_telegram_message(full_message)


# [텔레그램 명령어] /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """봇 시작"""
    admin_message = f"👤 /start 실행됨\n- User Chat ID: {update.effective_chat.id}"
    send_admin_notification(admin_message)
    
    await update.message.reply_text(
        "안녕하세요! 뉴스 알리미 봇입니다.\n"
        f"현재 키워드: [{user_data['keyword']}]\n\n"
        f"📢 30분마다 {NEWS_CHANNEL_ID} 채널로 뉴스를 보냅니다.\n"
        f"🌙 22시~06시는 자동 검색이 멈춥니다.\n\n"
        "명령어:\n"
        "/keyword [검색어] - 키워드 변경\n"
        "/검색 - 즉시 검색 (5개)\n"
        "/검색 [검색어] - 특정 검색어로 즉시 검색\n"
        "/msg [메시지] - 수동 메시지 전송"
    )
    
    # 즉시 1회 검색
    logger.info("/start 직후 검색")
    send_scheduled_news_job()


# [텔레그램 명령어] /keyword
async def set_keyword(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/keyword [단어]로 검색어 변경"""
    try:
        new_keyword = ' '.join(context.args)
        if not new_keyword:
            await update.message.reply_text("키워드가 비어있습니다.\n예: /keyword 인공지능")
            return
        
        user_data['keyword'] = new_keyword
        logger.info(f"키워드 변경: {new_keyword}")
        
        send_admin_notification(f"🔄 키워드 변경: [{new_keyword}]")
        await update.message.reply_text(f"✅ 키워드가 [{new_keyword}](으)로 변경되었습니다.")
        
        # 즉시 1회 검색
        logger.info("/keyword 변경 후 검색")
        send_scheduled_news_job()
        
    except (IndexError, ValueError):
        await update.message.reply_text("사용법: /keyword [검색할 단어]")


# [텔레그램 명령어] /msg
async def handle_message_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/msg [메시지]로 수동 메시지 전송"""
    try:
        message_text = ' '.join(context.args)
        if not message_text:
            await update.message.reply_text("메시지가 비어있습니다.\n예: /msg 안녕하세요")
            return
        
        final_text = f"🗣️ [수동 메시지]\n{message_text}"
        send_telegram_message(final_text)
        
        logger.info(f"수동 메시지 전송: {message_text}")
        await update.message.reply_text(f"✅ 메시지를 전송했습니다.")
        
    except Exception as e:
        logger.error(f"/msg 오류: {e}")
        await update.message.reply_text(f"❌ 오류: {e}")


# [새 명령어] /검색
async def instant_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/검색 또는 /검색 [검색어]로 즉시 검색 (시간 제한 없음, 5개)"""
    try:
        # 검색어가 주어졌으면 임시 검색, 아니면 기본 키워드 사용
        if context.args:
            search_keyword = ' '.join(context.args)
            is_temp = True
        else:
            search_keyword = user_data['keyword']
            is_temp = False
        
        await update.message.reply_text(f"🔍 [{search_keyword}] 검색 중...")
        
        # 시간 제한 없이 5개 검색
        message = search_naver_news(search_keyword, max_count=5, time_filter_minutes=None)
        
        if message is None:
            await update.message.reply_text(f"❌ [{search_keyword}] 검색 결과가 없습니다.")
            return
        
        if message == "API_ERROR":
            await update.message.reply_text("❌ API 오류가 발생했습니다.")
            return
        
        # 헤더 추가
        header = f"🔍 [{search_keyword}] 즉시 검색 결과" + (" (일회성)" if is_temp else "")
        full_message = f"{header}\n\n{message}"
        
        send_telegram_message(full_message)
        await update.message.reply_text("✅ 검색 결과를 채널로 전송했습니다.")
        
    except Exception as e:
        logger.error(f"/검색 오류: {e}")
        await update.message.reply_text(f"❌ 오류: {e}")


# [메인 함수]
def main():
    """봇 시작"""
    
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("keyword", set_keyword))
    application.add_handler(CommandHandler("msg", handle_message_command))
    application.add_handler(CommandHandler("search", instant_search))
    
    # 스케줄러 설정
    scheduler = BackgroundScheduler(timezone="Asia/Seoul")
    
    # 30분마다 실행 (야간 시간은 자동 건너뜀)
    scheduler.add_job(
        send_scheduled_news_job,
        'interval',
        seconds=1800  # 30분
    )
    
    # 매일 06시에 야간 뉴스 검색
    scheduler.add_job(
        search_night_news,
        'cron',
        hour=6,
        minute=0
    )
    
    scheduler.start()
    
    logger.info("✅ 봇 시작 (야간모드 지원)")
    send_admin_notification(
        f"✅ 봇이 시작되었습니다.\n"
        f"- 키워드: [{user_data['keyword']}]\n"
        f"- 주기: 30분 (22시~06시 제외)\n"
        f"- 야간 검색: 매일 06시"
    )
    
    application.run_polling()


if __name__ == '__main__':
    main()