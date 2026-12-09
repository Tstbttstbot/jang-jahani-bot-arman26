import os, time, json, sqlite3, logging, hmac
from datetime import datetime
import requests

TOKEN = os.getenv('RUBIKA_BOT_TOKEN', '').strip()
if not TOKEN:
    raise SystemExit('Set RUBIKA_BOT_TOKEN in your hosting environment.')
API = f'https://botapi.rubika.ir/v3/{TOKEN}'
DB = os.getenv('DB_PATH', 'world_war.db')
OWNER_SETUP_CODE = os.getenv('OWNER_SETUP_CODE', '').strip()
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')

COUNTRIES = [
'ایران','ترکیه','عراق','عربستان','امارات','قطر','کویت','عمان','پاکستان','هند',
'چین','ژاپن','کره جنوبی','اندونزی','مالزی','تایلند','ویتنام','فیلیپین','استرالیا','نیوزیلند',
'روسیه','اوکراین','آلمان','فرانسه','ایتالیا','اسپانیا','پرتغال','هلند','بلژیک','سوئیس',
'سوئد','نروژ','فنلاند','لهستان','یونان','مصر','مراکش','الجزایر','آفریقای جنوبی','نیجریه',
'کنیا','اتیوپی','کانادا','آمریکا','مکزیک','برزیل','آرژانتین','شیلی','کلمبیا','پرو'
]
BUILDINGS = {
 'نانوایی': {'cost': 500, 'deposit': 250, 'base': 0.08, 'pop': 2},
 'شرکت': {'cost': 1200, 'deposit': 600, 'base': 0.20, 'pop': 4},
 'کارخانه': {'cost': 2000, 'deposit': 1000, 'base': 0.35, 'pop': 5},
 'بانک': {'cost': 2500, 'deposit': 1250, 'base': 0.42, 'pop': 3},
 'پلیس': {'cost': 900, 'deposit': 450, 'base': 0.10, 'pop': 2},
 'مدرسه': {'cost': 1100, 'deposit': 550, 'base': 0.13, 'pop': 6},
 'بیمارستان': {'cost': 1600, 'deposit': 800, 'base': 0.18, 'pop': 7},
}

def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
    c.execute('''CREATE TABLE IF NOT EXISTS players(user_id TEXT PRIMARY KEY, chat_id TEXT, country TEXT UNIQUE, coins REAL DEFAULT 10000, population INTEGER DEFAULT 1000, last_tick REAL, public_message TEXT DEFAULT '')''')
    c.execute('''CREATE TABLE IF NOT EXISTS buildings(user_id TEXT, name TEXT, level INTEGER DEFAULT 1, active INTEGER DEFAULT 0, PRIMARY KEY(user_id,name))''')
    c.execute('''CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS owner(singleton INTEGER PRIMARY KEY CHECK(singleton=1), user_id TEXT NOT NULL, chat_id TEXT NOT NULL, created_at REAL NOT NULL)''')
    c.commit(); return c

def api(method, payload):
    r=requests.post(f'{API}/{method}', json=payload, timeout=35); r.raise_for_status(); data=r.json()
    if data.get('status') not in (None, 'OK'):
        raise RuntimeError(str(data))
    return data.get('data', data)

def send(chat_id, text, keyboard=None):
    payload={'chat_id':str(chat_id),'text':text}
    if keyboard: payload['chat_keypad']=keyboard; payload['chat_keypad_type']='New'
    api('sendMessage', payload)

def keypad(rows):
    return {'rows':[{'buttons':[{'button_id':b,'button_text':b,'type':'Simple'} for b in row]} for row in rows], 'resize_keyboard':True, 'on_time_keyboard':False}
MAIN=keypad([['🏳 انتخاب کشور','🏛 مدیریت کشور'],['💰 اقتصاد من','🏗 ساختمان‌ها'],['📊 رتبه‌بندی','📣 پیام کشوری'],['👑 پنل مالک'],['ℹ راهنما']])

def get_text(update):
    msg=update.get('message') or update.get('new_message') or update.get('edited_message') or {}
    text=msg.get('text') or msg.get('message') or ''
    chat=msg.get('chat_id') or (msg.get('chat') or {}).get('chat_id')
    sender=msg.get('sender_id') or msg.get('user_id') or (msg.get('author') or {}).get('user_id') or (msg.get('sender') or {}).get('user_id')
    return str(chat or ''), str(sender or chat or ''), str(text).strip()

def tick(c, user):
    now=time.time(); row=c.execute('SELECT * FROM players WHERE user_id=?',(user,)).fetchone()
    if not row: return
    elapsed=max(0,min(now-(row['last_tick'] or now),86400))
    income=0.001
    for b in c.execute('SELECT name,level,active FROM buildings WHERE user_id=?',(user,)):
        if b['active']:
            spec=BUILDINGS[b['name']]; income += spec['base']*b['level']
    coins=row['coins']+elapsed*income
    c.execute('UPDATE players SET coins=?,last_tick=? WHERE user_id=?',(coins,now,user))
    c.commit()

def player(c,user):
    tick(c,user)
    return c.execute('SELECT * FROM players WHERE user_id=?',(user,)).fetchone()

def choose_country(c,chat,user):
    used={r['country'] for r in c.execute('SELECT country FROM players WHERE country IS NOT NULL')}
    available=[x for x in COUNTRIES if x not in used]
    if not available: send(chat,'همه کشورها انتخاب شده‌اند.',MAIN); return
    rows=[available[i:i+2] for i in range(0,min(len(available),20),2)]
    # Full list is paged as text commands to keep the keypad manageable.
    send(chat,'کشورت را انتخاب کن. نام یکی از کشورها را دقیقاً ارسال کن:\n'+'، '.join(available), keypad([['بازگشت']]))
    c.execute("INSERT OR REPLACE INTO meta(k,v) VALUES(?,?)",('select:'+user,'1')); c.commit()

def handle(chat,user,text):
    c=db()
    # ثبت مالک فقط یک‌بار انجام می‌شود؛ شناسه مالک در دیتابیس قفل می‌شود.
    owner=c.execute('SELECT user_id FROM owner WHERE singleton=1').fetchone()
    if text.startswith('ثبت مالک '):
        supplied=text[len('ثبت مالک '):].strip()
        if owner:
            send(chat,'⛔ مالک اصلی قبلاً ثبت شده و امکان تغییر آن وجود ندارد.')
            return
        if not OWNER_SETUP_CODE:
            send(chat,'ثبت مالک هنوز از تنظیمات امن سرور فعال نشده است. مدیر سرور باید OWNER_SETUP_CODE را تنظیم کند.')
            return
        if not hmac.compare_digest(supplied, OWNER_SETUP_CODE):
            send(chat,'❌ کد ثبت مالک نادرست است.')
            return
        c.execute('INSERT INTO owner(singleton,user_id,chat_id,created_at) VALUES(1,?,?,?)',(user,chat,time.time()))
        c.commit()
        logging.warning('Primary owner registered: user_id=%s', user)
        send(chat,'👑 حساب تو به‌عنوان مالک اصلی ثبت شد. این ثبت دائمی است و از طریق ربات قابل انتقال نیست.',MAIN)
        return
    p=player(c,user)
    if text in ('/start','شروع'):
        send(chat,'🌍 به بازی جنگ جهانی خوش آمدی!\nبرای شروع یک کشور انتخاب کن. هر کشور فقط یک مالک دارد.\nسرمایه آغازین: ۱۰٬۰۰۰ سکه',MAIN); return
    if text=='🏳 انتخاب کشور' or (not p and text=='انتخاب کشور'):
        choose_country(c,chat,user); return
    selecting=c.execute('SELECT v FROM meta WHERE k=?',('select:'+user,)).fetchone()
    if selecting and text in COUNTRIES:
        taken=c.execute('SELECT 1 FROM players WHERE country=?',(text,)).fetchone()
        if taken: send(chat,'این کشور قبلاً انتخاب شده؛ کشور دیگری انتخاب کن.'); return
        c.execute('INSERT OR REPLACE INTO players(user_id,chat_id,country,coins,population,last_tick) VALUES(?,?,?,?,?,?)',(user,chat,text,10000,1000,time.time()))
        c.execute('DELETE FROM meta WHERE k=?',('select:'+user,)); c.commit()
        send(chat,f'✅ کشور {text} برای همیشه به حساب تو اختصاص یافت.\nسرمایه: ۱۰٬۰۰۰ سکه\nجمعیت: ۱٬۰۰۰ نفر',MAIN); return
    if text=='👑 پنل مالک':
        owner=c.execute('SELECT user_id FROM owner WHERE singleton=1').fetchone()
        if not owner or owner['user_id'] != user:
            send(chat,'⛔ این بخش فقط برای مالک اصلی است.',MAIN)
            return
        total=c.execute('SELECT COUNT(*) AS n FROM players').fetchone()['n']
        countries=c.execute('SELECT COUNT(*) AS n FROM players WHERE country IS NOT NULL').fetchone()['n']
        send(chat,f'👑 پنل مالک اصلی\nشناسه مالک: {user}\nتعداد بازیکنان: {total}\nکشورهای انتخاب‌شده: {countries}\n\nمالک اصلی در این نسخه قابل تغییر یا حذف از طریق ربات نیست.',MAIN)
        return
    if text=='ℹ راهنما':
        send(chat,'راهنما:\n۱) یک کشور انتخاب کن؛ کشورها قابل انتخاب مجدد نیستند.\n۲) از ساختمان‌ها، هرکدام را بخری و برای فعال‌سازی بودجه بگذاری.\n۳) ساختمان فعال درآمد و رشد جمعیت ایجاد می‌کند.\n۴) درآمد پایه کشور ۰٫۰۰۱ سکه در ثانیه است.\n۵) پیام کشوری برای همه بازیکنان ارسال می‌شود.\nاین نسخه روی اقتصاد، دیپلماسی و رقابت امتیازی تمرکز دارد؛ جنگ‌افزار و شبیه‌سازی حمله ندارد.',MAIN); return
    if not p:
        send(chat,'اول /start را بزن و یک کشور انتخاب کن.',MAIN); return
    if text in ('🏛 مدیریت کشور','💰 اقتصاد من'):
        p=player(c,user); income=0.001
        active=[]
        for b in c.execute('SELECT name,level,active FROM buildings WHERE user_id=?',(user,)):
            if b['active']: income += BUILDINGS[b['name']]['base']*b['level']; active.append(f"{b['name']} سطح {b['level']}")
        send(chat,f"🏛 مدیریت {p['country']}\n💰 سکه: {p['coins']:.3f}\n👥 جمعیت: {p['population']:,}\n📈 درآمد: {income:.3f} سکه/ثانیه\n🏗 فعال: {', '.join(active) if active else 'هیچ‌کدام'}",MAIN); return
    if text=='🏗 ساختمان‌ها':
        lines=['🏗 ساختمان‌ها (خرید با ارسال نام ساختمان):']
        for n,s in BUILDINGS.items(): lines.append(f"{n}: خرید {s['cost']}، بودجه فعال‌سازی {s['deposit']} سکه، درآمد پایه {s['base']}/ثانیه")
        send(chat,'\n'.join(lines)); return
    if text in BUILDINGS:
        s=BUILDINGS[text]; own=c.execute('SELECT * FROM buildings WHERE user_id=? AND name=?',(user,text)).fetchone()
        if not own:
            if p['coins']<s['cost']: send(chat,'سکه کافی نداری.'); return
            c.execute('UPDATE players SET coins=coins-? WHERE user_id=?',(s['cost'],user))
            c.execute('INSERT INTO buildings(user_id,name,level,active) VALUES(?,?,1,0)',(user,text)); c.commit()
            send(chat,f'ساختمان {text} خریداری شد. برای فعال‌سازی، «فعال‌سازی {text}» را بفرست.'); return
        send(chat,f'{text} سطح {own["level"]} است. برای ارتقا «ارتقا {text}» و برای فعال‌سازی «فعال‌سازی {text}» را بفرست.'); return
    if text.startswith('فعال‌سازی '):
        name=text.replace('فعال‌سازی ','',1); s=BUILDINGS.get(name); own=c.execute('SELECT * FROM buildings WHERE user_id=? AND name=?',(user,name)).fetchone()
        if not s or not own: send(chat,'اول این ساختمان را بخر.'); return
        if own['active']: send(chat,'این ساختمان فعال است.'); return
        p=player(c,user)
        if p['coins']<s['deposit']: send(chat,'سکه کافی برای بودجه فعالیت نداری.'); return
        c.execute('UPDATE players SET coins=coins-? WHERE user_id=?',(s['deposit'],user)); c.execute('UPDATE buildings SET active=1 WHERE user_id=? AND name=?',(user,name)); c.execute('UPDATE players SET population=population+? WHERE user_id=?',(s['pop'],user)); c.commit()
        send(chat,f'✅ {name} فعال شد؛ درآمد کشور و رشد جمعیت افزایش یافت.',MAIN); return
    if text.startswith('ارتقا '):
        name=text.replace('ارتقا ','',1); own=c.execute('SELECT * FROM buildings WHERE user_id=? AND name=?',(user,name)).fetchone()
        if not own: send(chat,'این ساختمان را نداری.'); return
        cost=BUILDINGS[name]['cost']*own['level']
        p=player(c,user)
        if p['coins']<cost: send(chat,f'برای ارتقا {cost} سکه لازم داری.'); return
        c.execute('UPDATE players SET coins=coins-? WHERE user_id=?',(cost,user)); c.execute('UPDATE buildings SET level=level+1 WHERE user_id=? AND name=?',(user,name)); c.commit()
        send(chat,f'ارتقای {name} انجام شد. هزینه: {cost} سکه.'); return
    if text=='📊 رتبه‌بندی':
        rows=c.execute('SELECT country,coins,population FROM players ORDER BY coins DESC LIMIT 10').fetchall()
        send(chat,'🏆 رتبه‌بندی بر اساس سکه:\n'+'\n'.join(f"{i+1}. {r['country']} — {r['coins']:.2f} سکه | جمعیت {r['population']:,}" for i,r in enumerate(rows)) if rows else 'هنوز بازیکنی ثبت نشده.'); return
    if text=='📣 پیام کشوری':
        c.execute('INSERT OR REPLACE INTO meta(k,v) VALUES(?,?)',('broadcast:'+user,'1')); c.commit(); send(chat,'متن پیام کشوری را در پیام بعدی بفرست.'); return
    if c.execute('SELECT 1 FROM meta WHERE k=?',('broadcast:'+user,)).fetchone():
        c.execute('DELETE FROM meta WHERE k=?',('broadcast:'+user,)); c.commit()
        rows=c.execute('SELECT chat_id,country FROM players WHERE user_id<>?',(user,)).fetchall()
        sent=0
        for r in rows:
            try: send(r['chat_id'],f"📣 پیام از کشور {p['country']}:\n{text}"); sent+=1
            except Exception: logging.exception('broadcast failed')
        send(chat,f'پیام برای {sent} کشور ارسال شد.',MAIN); return
    send(chat,'از دکمه‌های منو استفاده کن.',MAIN)

def main():
    offset=None
    logging.info('World Strategy bot starting')
    while True:
        try:
            payload={'limit':100}
            if offset: payload['offset_id']=offset
            data=api('getUpdates',payload)
            updates=data.get('updates',[]) if isinstance(data,dict) else []
            for u in updates:
                chat,user,text=get_text(u)
                if chat and text:
                    try: handle(chat,user,text)
                    except Exception: logging.exception('update handling failed')
            offset=data.get('next_offset_id',offset) if isinstance(data,dict) else offset
            time.sleep(1)
        except Exception:
            logging.exception('polling error'); time.sleep(5)

if __name__=='__main__': main()
