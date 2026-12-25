"""Remote smoke test: POST /chat with a dummy token -> must be HTTP 200 JSON {reply, source_ids} < 20 s
(the account read fails with 401, so the reply is the graceful no-account answer). Also shows /health
and /version.   python app/eval/remote_smoke.py --url https://<domain>/chat"""
import argparse, json, sys, time, urllib.request

ap = argparse.ArgumentParser(); ap.add_argument("--url", required=True); a = ap.parse_args()
base = a.url.rsplit("/chat", 1)[0]
for path in ("/health", "/version"):
    try:
        print(path, urllib.request.urlopen(base + path, timeout=15).read().decode()[:300])
    except Exception as e:
        print(path, "FAILED", e)
body = json.dumps({"session_id": "smoke", "request_id": f"r{int(time.time())}", "message": "Salam",
                   "account_token": "dummy-token-smoke"}).encode()
req = urllib.request.Request(a.url, body, {"Content-Type": "application/json"})
t = time.monotonic()
try:
    with urllib.request.urlopen(req, timeout=20) as r:
        code, data = r.status, json.loads(r.read())
except Exception as e:
    print("POST /chat FAILED", e); sys.exit(1)
dt = time.monotonic() - t
ok = code == 200 and isinstance(data.get("reply"), str) and isinstance(data.get("source_ids"), list) and dt < 20
print(f"POST /chat -> {code} in {dt:.2f}s: {json.dumps(data, ensure_ascii=False)[:200]}")
print("PASS" if ok else "FAIL", "(full speed needs < 3 s)" if ok and dt >= 3 else "")
sys.exit(0 if ok else 1)
