import aiohttp
import sqlite3
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes
import asyncio


BOT_TOKEN = "8575474072:AAE68RXABU0PvPgmpcVTqPbhKbLBq6NfIFk"  # wpierdolic do doker kompouze

DB_PATH = "./db/telegram_subs.db" # wpierdolic do doker kompose

#ogolnie bot musi miec swoje konto jesli robimy uzytkownikow, tutaj musi miec swoje dane do logowania
# jak juz beda dzialac uzytkownicy to zrobic to konto i nwm z bazy moze zaciagac kredki?
# na razie tutaj na sztywno haslo i chuj
ALARM_PASSWORD = "admin123"

def db_connect():
    return sqlite3.connect(DB_PATH)

def init_db():
    conn = db_connect()
    cur = conn.cursor()
    
    cur.execute("CREATE TABLE IF NOT EXISTS subs (chat_id INTEGER UNIQUE NOT NULL)")
    conn.commit()
    conn.close()
    
USER_ALREADY_EXISTED = 0
USER_DIDNT_ALREADY_EXIST = 1
    
def db_add_user(chat_id):
    conn = db_connect()
    cur = conn.cursor()

    try:
        cur.execute("INSERT OR IGNORE INTO subs (chat_id) VALUES (?);", (chat_id,))
        out = None
        
        if cur.rowcount == 0:
            out = USER_ALREADY_EXISTED
        else:
            out = USER_DIDNT_ALREADY_EXIST
            
        conn.commit()
        conn.close()
        
        return out
    except Exception as e:
        print(e)
        conn.close()
        return USER_ALREADY_EXISTED
    
def db_delete_user(chat_id):
    conn = db_connect()
    cur = conn.cursor()
    
    cur.execute("DELETE FROM subs WHERE chat_id=(?);", (chat_id,))
    conn.commit()
    conn.close()
    
subs = []

def db_all_subs():
    out = []
    conn = db_connect()
    cur = conn.cursor()
    
    cur.execute("SELECT chat_id FROM subs;")
    rows = cur.fetchall()
    
    return [row[0] for row in rows] # bo fetchall zwraca [(chat_id1,), (chat_id2,) itd...]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if not args:
        await update.message.reply_text("Brak tokena. Nie możesz subskrybować.")
        return
    
    token = args[0]
    chat_id = update.effective_chat.id

    url = "http://10.35.130.120:5000/api/telegram_token_valid" # tez kontener KRUWA!!!!
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json={"token": token}, timeout=10) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if data.get("is_token_valid"):
                        did_user_exist = db_add_user(chat_id)
                        if did_user_exist == USER_ALREADY_EXISTED:
                            await update.message.reply_text("Już subskrybujesz!")
                        else:
                            subs.append(chat_id)
                            await update.message.reply_text("Subskrypcja aktywowana! ✅")
                    else:
                        await update.message.reply_text("Token nieprawidłowy ❌")
                else:
                    await update.message.reply_text("Błąd serwera - spróbuj później")
    except aiohttp.ClientError:
        await update.message.reply_text("Błąd połączenia z serwerem.")
    except Exception as e:
        print(e)
    
    print("id zasubowal:", chat_id)
    
async def stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id

    if chat_id in subs:
        subs.remove(chat_id)
        await update.message.reply_text("Odsubskrybowano!")
    else:
        await update.message.reply_text("Nie jesteś subskrybentem - nie możesz odsubskrybować")

    db_delete_user(chat_id)
        
class UzbrojRozbrojCallable:
    @staticmethod
    async def _internal_uzbroj_lub_rozbroj(update: Update, context: ContextTypes.DEFAULT_TYPE, flipflop="invalid"):
        URL_CHANGE_ALARM_STATE = "http://10.35.130.120:5001/change_alarm_state"
        chat_id = update.effective_chat.id
    
        if chat_id not in subs:
            await update.message.reply_text(f"Tylko subskrybenci mogą {'uzbroić' if flipflop else 'rozbroić'} alarm!")
            return 
    
        try:
            async with aiohttp.ClientSession() as session:  
                async with session.post(URL_CHANGE_ALARM_STATE, json={"passphrase": ALARM_PASSWORD, "state": flipflop}, timeout=10) as resp:
                    if resp.status != 200:
                        await update.message.reply_text(f"Błąd serwera - response code: {resp.status}")
                        return
            
                await update.message.reply_text(f"Pomyślnie {'uzbrojono' if flipflop else 'rozbrojono'} alarm!")
                
        except aiohttp.ClientError:
            await update.message.reply_text("Błąd połączenia z serwerem.")
        except Exception as e:
            print(e)
    
    def __init__(self, flipflop):
        self.flipflop = flipflop

    async def __call__(self, update, context):
        await UzbrojRozbrojCallable._internal_uzbroj_lub_rozbroj(update, context, flipflop=self.flipflop)

       
async def akceptuj(update: Update, context: ContextTypes.DEFAULT_TYPE): # dodac to ze jesli nie zaakceptowalo bo alarmu nie bylo to zeby bot poweidzial ale to kiedys
    URL_ALARM_ACCEPT = "http://10.35.130.120:5001/alarm_accept"
    chat_id = update.effective_chat.id
    
    if chat_id not in subs:
        await update.message.reply_text(f"Tylko subskrybenci mogą akceptować alarm!")
        return 
    
    try:
        async with aiohttp.ClientSession() as session:  
            async with session.post(URL_ALARM_ACCEPT, json={"passphrase": ALARM_PASSWORD}, timeout=10) as resp:
                if resp.status != 200:
                    await update.message.reply_text(f"Błąd serwera - response code: {resp.status}")
                    return
            
            await update.message.reply_text(f"Pomyślnie akceptowano alarm!")
                
    except aiohttp.ClientError:
        await update.message.reply_text("Błąd połączenia z serwerem.")
    except Exception as e:
        print(e)

async def send_msg_to_subs(msg, bot_obj):
    for sub in subs[:]:
        try:
            await bot_obj.send_message(chat_id=sub, text=msg)
        except telegram.error.Forbidden:
            print(f"Użytkownik {sub} zablokował bota – usuwam z subskrypcji")
            subs.remove(sub)
            db_delete_user(sub)
        except telegram.error.BadRequest as e:
            if "chat not found" in str(e):
                print(f"Chat {sub} nie istnieje – usuwam")
                subs.remove(sub)
                db_delete_user(sub)
        except Exception as e:
            print(f"Błąd wysyłania do {sub}: {e}")

    print("WYSLANO DO SUBOW")


class AlarmStatusStateListener:
    def __init__(self, state_or_status):
        self.type = state_or_status
        if state_or_status == "state":
            self.URL = "http://10.35.130.120:5001/get_alarm_state"
        elif state_or_status == "status":
            self.URL = "http://10.35.130.120:5001/get_alarm_status"
        else:
            assert False, "AlarmStatusStateListener __init__(): wrong argument"

    async def get_current(self):
        try:
            async with aiohttp.ClientSession() as session:  
                async with session.post(self.URL, json={"passphrase": ALARM_PASSWORD}, timeout=10) as resp:
                    if resp.status != 200:
                        return self.buf
                    data = await resp.json()
                    key = f"alarm_{self.type}"
                    current = data.get(key)    
                    return current
        except aiohttp.ClientError as e:
            print(e)
        return self.buf
        
    async def init(self):
        self.buf = await self.get_current()

    async def check_once(self, bot_obj):
        print("SRPAWDZA")
        new = await self.get_current()
        if self.buf != new:
            print("WESALOZ")
            msg = ""
            if self.type == "status":
                if new == True:
                    msg = "Wykryto awarię!"
                else:
                    msg = "Awaria zakończyła się!"
            elif self.type == "state":
                if new == True:
                    msg = "Uzbrojono alarm!"
                else:
                    msg = "Rozbrojono alarm!"
            else:
                assert False, "self.type != status lub state"

            await send_msg_to_subs(msg, bot_obj)
            self.buf = new



def main():
    print("poszlo1")
    init_db()
    global subs
    subs = db_all_subs() # bot dziala na tej tablicy zeby wysylac wiadomosci do subow, szybsze niz za kazdym razem wyciagac z db
    print(subs)

    state_listener = AlarmStatusStateListener("state")
    status_listener = AlarmStatusStateListener("status")

    asyncio.run(state_listener.init())
    asyncio.run(status_listener.init())
    
    try:
        app = (
            ApplicationBuilder()
            .token(BOT_TOKEN)
            .connect_timeout(10)
            .read_timeout(10)
            .write_timeout(10)
            .pool_timeout(10)
            .build()
        )

        app.job_queue.run_repeating(
            callback=lambda ctx: state_listener.check_once(ctx.bot),
            interval=10,
            first=5,
            name="state_listener"
        )

        app.job_queue.run_repeating(
            callback=lambda ctx: status_listener.check_once(ctx.bot),
            interval=10,
            first=7,
            name="status_listener"
        )
        
        app.add_handler(CommandHandler("start", start))
        app.add_handler(CommandHandler("stop", stop))
        app.add_handler(CommandHandler("uzbroj", UzbrojRozbrojCallable(True)))
        app.add_handler(CommandHandler("rozbroj", UzbrojRozbrojCallable(False)))
        app.add_handler(CommandHandler("akceptuj", akceptuj))

        app.run_polling()
    except Exception as e:
        print(e)


if __name__ == "__main__":
    main()
