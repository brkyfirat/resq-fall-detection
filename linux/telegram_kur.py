"""
ResQ - Telegram kurulumu (kartta bir kez calistirilir)

    python3 ~/resq/telegram_kur.py

Token'i sorar (yazarken/yapistirirken ekranda GORUNMEZ), bota yazan kisi ve gruplari bulur,
test mesaji gonderir ve ~/resq/.env dosyasini yazar. ROOM ve diger ayarlar korunur.
"""
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")


def api(token, method, **params):
    data = urllib.parse.urlencode(params).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/{method}",
                                    data=data, timeout=15) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as e:
        try:
            desc = json.load(e).get("description", "")
        except Exception:
            desc = ""
        raise RuntimeError(f"Telegram hatasi {e.code}: {desc}") from None
    except OSError as e:
        raise RuntimeError(f"Internete baglanilamadi ({type(e).__name__})") from None


def find_chats(updates):
    chats = {}
    for u in updates:
        for key in ("message", "channel_post", "my_chat_member"):
            c = u.get(key, {}).get("chat")
            if c:
                name = c.get("title") or " ".join(
                    x for x in (c.get("first_name"), c.get("last_name")) if x)
                chats[c["id"]] = f"{name or '?'} ({'kisi' if c['type'] == 'private' else 'grup'})"
        new_id = u.get("message", {}).get("migrate_to_chat_id")
        if new_id:      # grup supergruba donustu: eski ID artik gecersiz
            chats.pop(u["message"]["chat"]["id"], None)
            chats.setdefault(new_id, "grup")
    return chats


def write_env(path, values):
    lines = open(path, encoding="utf-8").read().splitlines() if os.path.exists(path) else []
    lines = [x for x in lines if x.split("=", 1)[0].strip() not in values]
    lines += [f"{k}={v}" for k, v in values.items()]
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def main():
    print("=== ResQ Telegram kurulumu ===")
    token = getpass.getpass("Bot token'ini yapistirin (ekranda gorunmez) ve Enter'a basin: ").strip()
    if not re.fullmatch(r"\d+:[\w-]{30,}", token):
        sys.exit("Bu bir token'a benzemiyor. BotFather'in verdigi 123456:ABC... metnini kopyalayin.")
    try:
        me = api(token, "getMe")
        print(f"Bot bulundu: @{me['username']}")
        while True:
            chats = find_chats(api(token, "getUpdates"))
            if chats:
                break
            input(f"Henuz kimse yazmamis. Telegram'da @{me['username']} botuna /start yazip Enter'a basin...")
        ids = list(chats)
        for i, c in enumerate(ids, 1):
            print(f"  {i}) {chats[c]}")
        chosen = ids
        if len(ids) > 1:
            ans = input("Kimlere gitsin? (orn. 1 ya da 1,3 - hepsi icin bos birakin): ").strip()
            if ans:
                chosen = [ids[int(x) - 1] for x in ans.split(",") if 1 <= int(x) <= len(ids)]
        if not chosen:
            sys.exit("Alici secilmedi.")
        for c in chosen:
            api(token, "sendMessage", chat_id=c,
                text="ResQ: Telegram bildirimleri kuruldu. Acil durumda buraya mesaj gelecek.")
        write_env(ENV, {"TELEGRAM_TOKEN": token, "TELEGRAM_CHAT_ID": ",".join(map(str, chosen))})
    except (RuntimeError, ValueError) as e:
        sys.exit(f"HATA: {e}")
    print("Test mesaji gonderildi ve ayarlar kaydedildi.")


if __name__ == "__main__":
    main()
