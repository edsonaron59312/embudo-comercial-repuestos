import os
import time
from dotenv import load_dotenv
from pyngrok import ngrok
from pyngrok.exception import PyngrokNgrokError

load_dotenv()

token = os.getenv("NGROK_AUTHTOKEN", "").strip()
domain = os.getenv("NGROK_DOMAIN", "").strip()

if token:
    try:
        ngrok.set_auth_token(token)
    except PyngrokNgrokError as exc:
        if "already set" not in str(exc).lower():
            raise

kwargs = {"domain": domain} if domain else {}
tunel = ngrok.connect(5050, "http", **kwargs)

print(f"URL publica activa: {tunel.public_url}")
print("Presiona Ctrl + C para cerrar el tunel.")

try:
    while True:
        time.sleep(60)
except KeyboardInterrupt:
    ngrok.kill()
    print("Tunel cerrado.")