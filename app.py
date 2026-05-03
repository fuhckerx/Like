from flask import Flask, request, jsonify
import asyncio
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from google.protobuf.json_format import MessageToJson
import binascii
import aiohttp
import requests
import json
import like_pb2
import like_count_pb2
import uid_generator_pb2
import time
from collections import defaultdict
from datetime import datetime
import random
import os
import urllib.parse

app = Flask(__name__)

# ━━━━━━━━━━━━━━━━━━━━━━━━━
#   CONFIG
# ━━━━━━━━━━━━━━━━━━━━━━━━━
API_KEY   = "FUHX"  
KEY_LIMIT = 15
tracker   = defaultdict(lambda: [0, time.time()])
liked_cache = defaultdict(set)

def get_today_midnight_timestamp():
    now = datetime.now()
    return datetime(now.year, now.month, now.day).timestamp()

# ━━━━━━━━━━━━━━━━━━━━━━━━━
#   LOAD ACCOUNTS
# ━━━━━━━━━━━━━━━━━━━━━━━━━
def load_accounts(server_name):
    try:
        if server_name == "IND":
            filename = "account_ind.txt"
        elif server_name in {"BR", "US", "SAC", "NA"}:
            filename = "account_br.txt"
        else:
            filename = "account_bd.txt"

        if not os.path.exists(filename):
            print(f"⚠️ {filename} not found, trying account_ind.txt")
            filename = "account_ind.txt"
            if not os.path.exists(filename):
                print("❌ No account file found")
                return []

        accounts = []
        print(f"📂 Loading: {filename} for server {server_name}")
        with open(filename, "r") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                if ':' in line:
                    parts = line.split(':', 1)
                    uid, password = parts[0].strip(), parts[1].strip()
                    if uid and password:
                        accounts.append({"uid": uid, "password": password})

        print(f"✅ {len(accounts)} accounts loaded for {server_name}")
        return accounts
    except Exception as e:
        print(f"❌ Error: {e}")
        return []

# ━━━━━━━━━━━━━━━━━━━━━━━━━
#   TOKEN GENERATION
# ━━━━━━━━━━━━━━━━━━━━━━━━━
async def generate_jwt_token(uid, password):
    try:
        encoded_password = urllib.parse.quote(password)
        url = f"http://157.15.98.85:25565/generate-jwt?uid={uid}&password={encoded_password}"
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=24)) as response:
                if response.status == 200:
                    data = await response.json()
                    if isinstance(data, dict):
                        return data.get('jwt_token') or data.get('token')
        return None
    except:
        return None

# ━━━━━━━━━━━━━━━━━━━━━━━━━
#   ENCRYPTION + PROTOBUF
# ━━━━━━━━━━━━━━━━━━━━━━━━━
def encrypt_message(plaintext):
    key = b'Yg&tc%DEuh6%Zc^8'
    iv  = b'6oyZDr22E3ychjM%'
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return binascii.hexlify(cipher.encrypt(pad(plaintext, AES.block_size))).decode('utf-8')

def create_protobuf_message(user_id, region):
    message = like_pb2.like()
    message.uid    = int(user_id)
    message.region = region
    return message.SerializeToString()

def enc(uid):
    message = uid_generator_pb2.uid_generator()
    message.krishna_   = int(uid)
    message.teamXdarks = 1
    return encrypt_message(message.SerializeToString())

def decode_protobuf(binary):
    try:
        items = like_count_pb2.Info()
        items.ParseFromString(binary)
        return items
    except:
        return None

# ━━━━━━━━━━━━━━━━━━━━━━━━━
#   PLAYER INFO
# ━━━━━━━━━━━━━━━━━━━━━━━━━
def get_player_info(encrypted_uid, server_name, token):
    if server_name == "IND":
        url = "https://client.ind.freefiremobile.com/GetPlayerPersonalShow"
    elif server_name in {"BR", "US", "SAC", "NA"}:
        url = "https://client.us.freefiremobile.com/GetPlayerPersonalShow"
    else:
        url = "https://clientbp.ggpolarbear.com/GetPlayerPersonalShow"

    edata   = bytes.fromhex(encrypted_uid)
    headers = {
        'User-Agent'    : "Dalvik/2.1.0 (Linux; U; Android 9; ASUS_Z01QD Build/PI)",
        'Authorization' : f"Bearer {token}",
        'Content-Type'  : "application/x-www-form-urlencoded",
        'X-GA'          : "v1 1",
        'ReleaseVersion': "OB53"
    }
    try:
        response = requests.post(url, data=edata, headers=headers, verify=False, timeout=30)
        print(f"[INFO] GetPlayerPersonalShow → {response.status_code}, {len(response.content)} bytes")
        result = decode_protobuf(response.content)
        if not result:
            print(f"[WARN] Decode failed. Raw: {response.content[:80]}")
        return result
    except Exception as e:
        print(f"[ERROR] get_player_info: {e}")
        return None

# ━━━━━━━━━━━━━━━━━━━━━━━━━
#   SEND LIKE
# ━━━━━━━━━━━━━━━━━━━━━━━━━
async def send_like(encrypted_uid, token, url):
    try:
        edata   = bytes.fromhex(encrypted_uid)
        headers = {
            'User-Agent'    : "Dalvik/2.1.0 (Linux; U; Android 9; ASUS_Z01QD Build/PI)",
            'Authorization' : f"Bearer {token}",
            'Content-Type'  : "application/x-www-form-urlencoded",
            'X-GA'          : "v1 1",
            'ReleaseVersion': "OB53"
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(url, data=edata, headers=headers,
                                    timeout=aiohttp.ClientTimeout(total=10), ssl=False) as response:
                return response.status
    except:
        return 500

async def process_account(target_uid, encrypted_uid, account, url, semaphore):
    async with semaphore:
        token = await generate_jwt_token(account['uid'], account['password'])
        if not token:
            return 500, account['uid']
        status = await send_like(encrypted_uid, token, url)
        if status == 200:
            liked_cache[target_uid].add(account['uid'])
        return status, account['uid']

async def send_all_likes(target_uid, server_name, url):
    protobuf_message = create_protobuf_message(target_uid, server_name)
    encrypted_uid    = encrypt_message(protobuf_message)
    accounts         = load_accounts(server_name)

    if not accounts:
        return {'success': 0, 'failed': 0, 'total': 0, 'already_liked': 0}

    already_liked  = liked_cache.get(target_uid, set())
    fresh_accounts = [acc for acc in accounts if acc['uid'] not in already_liked]

    print(f"📊 Total: {len(accounts)}, Fresh: {len(fresh_accounts)}, Already liked: {len(already_liked)}")

    if not fresh_accounts:
        return {'success': 0, 'failed': 0, 'total': len(accounts),
                'already_liked': len(already_liked), 'fresh_used': 0}

    random.shuffle(fresh_accounts)
    semaphore = asyncio.Semaphore(25)
    tasks     = [process_account(target_uid, encrypted_uid, acc, url, semaphore)
                 for acc in fresh_accounts[:2000]]
    results   = await asyncio.gather(*tasks, return_exceptions=True)

    successful = sum(1 for r in results if isinstance(r, tuple) and r[0] == 200)
    failed     = sum(1 for r in results if isinstance(r, tuple) and r[0] != 200)

    return {'success': successful, 'failed': failed, 'total': len(accounts),
            'already_liked': len(already_liked), 'fresh_used': len(fresh_accounts[:2000])}

# ━━━━━━━━━━━━━━━━━━━━━━━━━
#   ROUTES
# ━━━━━━━━━━━━━━━━━━━━━━━━━
@app.route('/like', methods=['GET'])
def handle_requests():
    uid         = request.args.get("uid")
    server_name = request.args.get("server_name", "").upper()
    key         = request.args.get("key")
    client_ip   = request.remote_addr

    if key != API_KEY:
        return jsonify({"error": "Invalid or missing API key 🔑"}), 403

    if not uid or not server_name:
        return jsonify({"error": "UID and server_name are required"}), 400

    valid_servers = ["IND", "BR", "US", "SAC", "NA", "BD", "RU"]
    if server_name not in valid_servers:
        return jsonify({"error": f"Invalid server. Use: {valid_servers}"}), 400

    accounts = load_accounts(server_name)
    if not accounts:
        accounts = load_accounts("IND")
        if not accounts:
            return jsonify({"error": f"No accounts found for server {server_name}"}), 500

    # Daily limit
    today_midnight = get_today_midnight_timestamp()
    count, last_reset = tracker[client_ip]
    if last_reset < today_midnight:
        tracker[client_ip] = [0, time.time()]
        count = 0
    if count >= KEY_LIMIT:
        return jsonify({"error": "Daily limit reached", "remains": f"(0/{KEY_LIMIT})"}), 429

    # Generate token
    check_token = None
    for account in accounts[:5]:
        check_token = asyncio.run(generate_jwt_token(account['uid'], account['password']))
        if check_token:
            print(f"✅ Token OK with UID: {account['uid']}")
            break

    if not check_token:
        return jsonify({"error": "Token generation failed"}), 500

    encrypted_uid = enc(uid)

    # Before
    before = get_player_info(encrypted_uid, server_name, check_token)
    if before is None:
        return jsonify({"error": "Invalid UID or server", "status": 0}), 200

    try:
        before_data  = json.loads(MessageToJson(before))
        before_like  = int(before_data['AccountInfo'].get('Likes', 0))
    except:
        return jsonify({"error": "Data parsing failed", "status": 0}), 200

    # Like URL
    if server_name == "IND":
        like_url = "https://client.ind.freefiremobile.com/LikeProfile"
    elif server_name in {"BR", "US", "SAC", "NA"}:
        like_url = "https://client.us.freefiremobile.com/LikeProfile"
    else:
        like_url = "https://clientbp.ggpolarbear.com/LikeProfile"

    asyncio.run(send_all_likes(uid, server_name, like_url))

    # After
    after = get_player_info(encrypted_uid, server_name, check_token)
    if after is None:
        return jsonify({"error": "Could not verify likes after command", "status": 0}), 200

    try:
        after_data  = json.loads(MessageToJson(after))
        after_like  = int(after_data['AccountInfo']['Likes'])
        player_id   = int(after_data['AccountInfo']['UID'])
        player_name = str(after_data['AccountInfo']['PlayerNickname'])
        like_given  = after_like - before_like
        status      = 1 if like_given != 0 else 2

        if like_given > 0:
            tracker[client_ip][0] += 1
            count += 1

        remains = KEY_LIMIT - count

        return jsonify({
            "LikesGivenByAPI"   : like_given,
            "LikesafterCommand" : after_like,
            "LikesbeforeCommand": before_like,
            "PlayerNickname"    : player_name,
            "UID"               : player_id,
            "status"            : status,
            "remains"           : f"({remains}/{KEY_LIMIT})"
        })
    except Exception as e:
        return jsonify({"error": str(e), "status": 0}), 500

@app.route('/reset-cache', methods=['GET'])
def reset_cache():
    key = request.args.get("key")
    if key != API_KEY:
        return jsonify({"error": "Invalid key"}), 403
    liked_cache.clear()
    return jsonify({"message": "Cache cleared ✅"})

@app.route('/')
def home():
    return jsonify({"status": "online", "message": "⚡ SHAWON Like API is running!"})

if __name__ == '__main__':
    print("⚡ FUHX Like API starting...")
    print("📁 Account files: account_bd.txt / account_ind.txt / account_br.txt")
    app.run(host='0.0.0.0', port=5001, debug=False, use_reloader=False)
